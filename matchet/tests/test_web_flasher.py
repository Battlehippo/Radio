"""The web flasher (docs/plans/web-flasher.md): the downloads page served locally, the NanoVNA a simulated
bootloader behind a fake navigator.usb (tests/web/fake-usb.js). Runs in Chromium and WebKit; WebKit has no
WebUSB of its own, so the fake stands in for it there too."""

import hashlib
import json
import shutil
import threading
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest
from playwright.sync_api import Page, expect

HERE = Path(__file__).parent
WEB = HERE.parent / "web"
FAKE_USB = (HERE / "web" / "fake-usb.js").read_text()
START, SIZE, PROGRAM = 0x08000000, 128 * 1024, 96 * 1024


def firmware(words=b"Matchet NanoVNA. Platform: STM32F072xB", size=20_001):
    """A made-up program: a stack pointer in RAM, the chip's name, filler. Odd-sized on purpose: flash is
    written in halfwords, so the last byte is padded."""
    data = bytearray((i * 11) % 249 for i in range(size))
    data[0:4] = (0x20000800).to_bytes(4, "little")
    data[64:64 + len(words)] = words
    return bytes(data)


FIRMWARE = firmware()
RELEASE = {
    "version": "0.1.0-beta.99", "page": "https://github.com/Battlehippo/Radio/releases/tag/matchet-v0.1.0-beta.99",
    "downloads": {s: f"https://github.com/Battlehippo/Radio/releases/download/matchet-v0.1.0-beta.99/matchet-{s}"
                  for s in ("macOS", "Windows", "Linux")},
    "firmware": {"file": "firmware/matchet-H.bin", "sha256": hashlib.sha256(FIRMWARE).hexdigest(),
                 "version": "test build", "size": len(FIRMWARE)},
}


@pytest.fixture(scope="module")
def site(tmp_path_factory):
    root = tmp_path_factory.mktemp("site")
    shutil.copytree(WEB, root, dirs_exist_ok=True)
    (root / "firmware").mkdir()
    (root / "firmware" / "matchet-H.bin").write_bytes(FIRMWARE)
    (root / "release.json").write_text(json.dumps(RELEASE))
    (root / "framed.html").write_text('<!DOCTYPE html><title>framed</title><iframe src="index.html"></iframe>')
    server = ThreadingHTTPServer(("127.0.0.1", 0), partial(_Quiet, directory=str(root)))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_address[1]}/"
    server.shutdown()


class _Quiet(SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass


def open_page(page: Page, site: str, usb=True, **setup) -> Page:
    if usb:
        page.add_init_script(f"window.__dfuSetup = {json.dumps(setup)};\n{FAKE_USB}")
    else:  # Chromium has WebUSB of its own: take it away
        page.add_init_script("Object.defineProperty(Navigator.prototype, 'usb', {get: () => undefined});")
    page.goto(site)
    expect(page.locator("#fw-sha")).to_have_text(RELEASE["firmware"]["sha256"])
    return page


def dfu(page: Page, field: str):
    return page.evaluate(f"window.__dfu.{field}")


def memory(page: Page) -> bytes:
    return bytes(page.evaluate("Array.from(window.__dfu.memory)"))


def nothing_written(page: Page):
    assert dfu(page, "erased") == [] and dfu(page, "forbidden") == [] and dfu(page, "jumpedTo") is None


def connect(page: Page):
    page.locator("#accept").check()
    page.locator("#connect").click()


def back_up(page: Page) -> bytes:
    """Accept the risks, connect, and return the backup the browser saved."""
    page.locator("#accept").check()
    with page.expect_download() as saved:
        page.locator("#connect").click()
    return Path(saved.value.path()).read_bytes(), saved.value.suggested_filename


# --- criteria 1 and 9: the browser, and nothing before the risks are accepted -----------------------------

def test_without_webusb_it_says_so_and_offers_no_install(page: Page, site):
    open_page(page, site, usb=False)
    expect(page.locator("#no-webusb")).to_be_visible()
    expect(page.locator("#no-webusb")).to_contain_text("Chrome or Edge")
    expect(page.locator("#flasher")).to_be_hidden()
    expect(page.locator("#dl-macOS")).to_have_attribute("href", RELEASE["downloads"]["macOS"])


def test_every_warning_is_shown_and_nothing_runs_before_the_risks_are_accepted(page: Page, site):
    open_page(page, site)
    risks = page.locator("#risks")
    for words in ("at your own risk", "Unofficial firmware", "No warranty", "GPL version 3", "void",
                  "stop your NanoVNA from starting", "Only the 2.8\" NanoVNA-H", "Don't unplug",
                  "Keep the backup file", "Never connect a radio"):
        expect(risks).to_contain_text(words)
    expect(page.locator("#connect")).to_be_disabled()
    expect(page.locator("#install")).to_be_disabled()
    page.locator("#accept").check()
    expect(page.locator("#connect")).to_be_enabled()
    page.locator("#accept").uncheck()
    expect(page.locator("#connect")).to_be_disabled()
    assert dfu(page, "picks") == []


# --- the happy path: criteria 2, 4, 6 ---------------------------------------------------------------------

def test_it_backs_up_everything_then_installs_only_the_program(page: Page, site):
    open_page(page, site)
    before = memory(page)
    backup, name = back_up(page)
    assert dfu(page, "picks") == [{"filters": [{"vendorId": 0x0483, "productId": 0xDF11}]}]
    assert backup == before and len(backup) == SIZE                      # all 128 KB, calibration too
    assert name.startswith("nanovna-h-backup-") and name.endswith(".bin")
    expect(page.locator("#backup-sha")).to_have_text(hashlib.sha256(before).hexdigest())
    nothing_written(page)                                                 # backing up writes nothing
    expect(page.locator("#install")).to_be_disabled()                     # until the file is said saved
    page.locator("#saved").check()
    page.locator("#install").click()
    expect(page.locator("#status")).to_have_text("Done. The NanoVNA restarts with Matchet's firmware.")
    after = memory(page)
    assert after[:len(FIRMWARE)] == FIRMWARE                              # installed and read back
    assert after[PROGRAM:] == before[PROGRAM:]                            # settings and calibration kept
    pages = -(-len(FIRMWARE) // 2048)
    assert dfu(page, "erased") == [i * 2048 for i in range(pages)]       # only the program's pages
    assert dfu(page, "forbidden") == [] and dfu(page, "jumpedTo") == START + 4
    expect(page.locator("#error")).to_be_empty()


def test_a_nanovna_that_starts_in_dfu_error_is_cleared_first(page: Page, site):
    open_page(page, site, state=10, errorStatus=0x0A)   # as the real unit did (hand test 2026-12-13)
    backup, _ = back_up(page)
    assert len(backup) == SIZE


def test_cancelling_the_browsers_list_writes_nothing(page: Page, site):
    open_page(page, site, pick=False)
    connect(page)
    expect(page.locator("#error")).to_have_text("No device was picked. Nothing was written.")
    nothing_written(page)


# --- criteria 2 and 3: what's connected --------------------------------------------------------------------

@pytest.mark.parametrize("setup, says", [
    ({"name": "@Internal Flash  /0x08000000/128*002Kg"}, "isn't a 2.8\" NanoVNA-H in DFU mode"),  # 256 KB: H4
    ({"name": "@Option Bytes  /0x1FFFF800/01*016 e"}, "isn't a 2.8\" NanoVNA-H in DFU mode"),
    ({"kind": "h4"}, "4\" NanoVNA-H4"),
    ({"kind": "blank"}, "blank"),
    ({"kind": "other"}, "isn't NanoVNA firmware"),
], ids=["256 KB chip", "not flash", "H4 firmware", "blank", "other F072 firmware"])
def test_anything_but_a_nanovna_h_is_refused_with_nothing_written(page: Page, site, setup, says):
    open_page(page, site, **setup)
    before = memory(page)
    connect(page)
    expect(page.locator("#error")).to_contain_text(says)
    expect(page.locator("#error")).to_contain_text("Nothing was written")
    nothing_written(page)
    assert memory(page) == before
    expect(page.locator("#backup")).to_be_hidden()
    expect(page.locator("#install")).to_be_disabled()


def test_a_blank_chip_points_to_the_desktop_app(page: Page, site):
    open_page(page, site, kind="blank")
    connect(page)
    expect(page.locator("#error")).to_contain_text("Matchet desktop app")


# --- criterion 5: the firmware file, before any USB traffic -------------------------------------------------

@pytest.mark.parametrize("change, says", [
    ({"sha256": "0" * 64}, "doesn't match its published SHA-256"),
], ids=["wrong hash"])
def test_a_firmware_file_that_fails_its_checks_never_reaches_usb(page: Page, site, change, says):
    release = json.loads(json.dumps(RELEASE))
    release["firmware"].update(change)
    open_page_with(page, site, release)
    connect(page)
    expect(page.locator("#error")).to_contain_text(says)
    assert dfu(page, "picks") == [] and dfu(page, "transfers") == 0


@pytest.mark.parametrize("data, says", [
    (firmware(words=b"NanoVNA. Platform: STM32F303xC"), "4\" NanoVNA-H4"),
    (firmware(words=b"NanoVNA. Platform: none"), "STM32F072"),
    (firmware(size=96 * 1024 + 2), "96 KB"),
    (b"\x00" * 64 + firmware()[64:], "doesn't start like"),
], ids=["H4 file", "no chip named", "too big", "no stack pointer"])
def test_a_wrong_firmware_file_is_refused_before_usb(page: Page, site, data, says):
    release = json.loads(json.dumps(RELEASE))
    release["firmware"]["sha256"] = hashlib.sha256(data).hexdigest()
    page.route("**/firmware/matchet-H.bin", lambda route: route.fulfill(body=data))
    open_page_with(page, site, release)
    connect(page)
    expect(page.locator("#error")).to_contain_text(says)
    assert dfu(page, "picks") == [] and dfu(page, "transfers") == 0


def open_page_with(page: Page, site, release):
    page.route("**/release.json", lambda route: route.fulfill(json=release))
    page.add_init_script(f"window.__dfuSetup = {{}};\n{FAKE_USB}")
    page.goto(site)
    expect(page.locator("#fw-sha")).to_have_text(release["firmware"]["sha256"])


# --- criterion 7: failing partway ---------------------------------------------------------------------------

def installing(page: Page, site, **setup):
    open_page(page, site, **setup)
    back_up(page)
    page.locator("#saved").check()
    page.locator("#install").click()


def test_unplugged_partway_it_says_how_to_recover_and_can_try_again(page: Page, site):
    open_page(page, site)
    back_up(page)
    page.evaluate("window.__dfu.unplugAt = window.__dfu.transfers + 40")   # partway through the write
    page.locator("#saved").check()
    page.locator("#install").click()
    error = page.locator("#error")
    expect(error).to_contain_text("Installing stopped partway")
    expect(error).to_contain_text("put it back in DFU mode")
    expect(error).to_contain_text("backup file puts everything back")
    expect(page.locator("#backup-link")).to_be_visible()                  # the backup is still offered
    page.evaluate("window.__dfu.unplugAt = 0")                            # back in DFU mode, plugged in
    expect(page.locator("#install")).to_be_enabled()
    page.locator("#install").click()
    expect(page.locator("#status")).to_have_text("Done. The NanoVNA restarts with Matchet's firmware.")
    assert len(dfu(page, "picks")) == 2                                   # picked again for the retry
    assert memory(page)[:len(FIRMWARE)] == FIRMWARE


def test_a_retry_refuses_a_different_board_with_nothing_written(page: Page, site):
    """Security review 2026-12-15: after a failure partway the firmware check can't run (the program is half
    written), so the retry must find the same chip: its USB serial number, from the chip's unique ID."""
    open_page(page, site)
    back_up(page)
    page.evaluate("window.__dfu.unplugAt = window.__dfu.transfers + 40")
    page.locator("#saved").check()
    page.locator("#install").click()
    expect(page.locator("#error")).to_contain_text("Installing stopped partway")
    page.evaluate("window.__dfu.unplugAt = 0; window.__dfu.serial = 'OTHERBOARD01'")
    erased = len(dfu(page, "erased"))
    before = memory(page)
    page.locator("#install").click()
    expect(page.locator("#error")).to_contain_text("isn't the NanoVNA this page backed up")
    expect(page.locator("#error")).to_contain_text("Nothing was written")
    assert len(dfu(page, "erased")) == erased and memory(page) == before and dfu(page, "jumpedTo") is None


@pytest.mark.parametrize("serial", ["", None], ids=["empty", "none"])
def test_a_nanovna_with_no_serial_number_still_installs_but_cant_retry(page: Page, site, serial):
    """No serial at all: it installs (the firmware check confirmed it), but a retry can't be matched."""
    open_page(page, site, serial=serial)
    back_up(page)
    page.evaluate("window.__dfu.unplugAt = window.__dfu.transfers + 40")
    page.locator("#saved").check()
    page.locator("#install").click()
    expect(page.locator("#error")).to_contain_text("Installing stopped partway")
    page.evaluate("window.__dfu.unplugAt = 0")
    page.locator("#install").click()
    expect(page.locator("#error")).to_contain_text("isn't the NanoVNA this page backed up")


def test_a_read_back_that_differs_is_a_failure(page: Page, site):
    installing(page, site, corruptWrites=True)
    expect(page.locator("#error")).to_contain_text("doesn't read back the same")
    assert dfu(page, "jumpedTo") is None                                  # not restarted on bad firmware


def test_an_error_status_from_the_chip_is_a_failure(page: Page, site):
    open_page(page, site)
    back_up(page)
    page.evaluate("window.__dfu.statusAfter[window.__dfu.dnloads + 3] = 3")   # errWRITE on a write
    page.locator("#saved").check()
    page.locator("#install").click()
    expect(page.locator("#error")).to_contain_text("a write failed")


# --- criterion 8: messages are text; one run at a time; no outside scripts ----------------------------------

def test_a_usb_error_message_is_shown_as_text_never_markup(page: Page, site):
    open_page(page, site, unplugAt=3, unplugMessage="<img src=x onerror=window.__pwned=1>")
    connect(page)
    expect(page.locator("#error")).to_contain_text("<img src=x onerror=window.__pwned=1>")
    assert page.evaluate("window.__pwned") is None
    assert page.locator("#error img").count() == 0


def test_one_run_at_a_time(page: Page, site):
    open_page(page, site, delayMs=20)   # a slow USB link, so the run can be watched
    connect(page)
    expect(page.locator("#status")).to_have_text("Reading the NanoVNA…")
    expect(page.locator("#connect")).to_be_disabled()
    expect(page.locator("#install")).to_be_disabled()
    page.locator("#connect").click(force=True)  # a click on the disabled button does nothing
    expect(page.locator("#saved-row")).to_be_visible(timeout=30_000)
    assert len(dfu(page, "picks")) == 1


def test_inside_a_frame_the_page_refuses_to_run(page: Page, site):
    """Clickjacking (another site showing this page in a hidden frame to steer clicks): GitHub Pages can't
    send a frame-ancestors header, so the page checks for itself (security review 2026-12-15)."""
    page.add_init_script(f"window.__dfuSetup = {{}};\n{FAKE_USB}")
    page.goto(site + "framed.html")
    frame = page.frame_locator("iframe")
    expect(frame.locator("#framed")).to_be_visible()
    expect(frame.locator("#flasher")).to_be_hidden()


def test_only_links_to_the_repository_are_taken_from_the_release_details(page: Page, site):
    release = json.loads(json.dumps(RELEASE))
    release["downloads"]["macOS"] = "javascript:alert(1)"
    release["downloads"]["Windows"] = "https://example.org/matchet.exe"
    release["page"] = "https://github.com.example.org/Battlehippo/Radio/releases"
    release["downloads"]["Linux"] = "https://github.com/Battlehippo/Radio/releases/download/x/matchet-Linux.tar.gz"
    open_page_with(page, site, release)
    for system in ("macOS", "Windows"):
        expect(page.locator(f"#dl-{system}")).to_have_attribute("href", "https://github.com/Battlehippo/Radio/releases")
    expect(page.locator("#release-page")).to_have_attribute("href", "https://github.com/Battlehippo/Radio/releases")
    expect(page.locator("#dl-Linux")).to_have_attribute("href", release["downloads"]["Linux"])


def test_the_page_loads_only_its_own_scripts_and_styles():
    html = (WEB / "index.html").read_text()
    assert "script-src 'self'" in html and "default-src 'none'" in html
    assert '<script type="module" src="page.js">' in html and "<script>" not in html
    assert "http" not in "".join(line for line in html.splitlines() if "<script" in line or "<link" in line)


def test_the_pages_deploy_ships_every_file_of_the_site():
    """matchet-pages.yml copies the site file by file: one added to matchet/web must be added there too."""
    workflow = (HERE.parent.parent / ".github" / "workflows" / "matchet-pages.yml").read_text()
    copy = next(line for line in workflow.splitlines() if "cp matchet/web/" in line)
    for f in WEB.iterdir():
        assert f"matchet/web/{f.name}" in copy, f"{f.name} isn't deployed"
