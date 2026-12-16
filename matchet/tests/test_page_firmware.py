"""The Firmware tab on the page (docs/plans/firmware-and-flasher.md, "The app's Firmware tab"), against
the fake Python in test_page.py: which buttons are on at each step, and what it says.

Playwright notes: `window.__hold` keeps a call from answering until the test releases it, so the page
can be checked mid-install, much as Robot Framework would wait on a slow keyword."""

from playwright.sync_api import Page, expect
from test_page import FAKE_API, PAGE, app  # noqa: F401


def firmware_tab(app):
    app.get_by_role("tab", name="Firmware").click()


def choose(app):
    app.get_by_role("button", name="Choose file").click()
    expect(app.locator("#fw-file")).to_contain_text("matchet-h.bin")


def test_the_tab_shows_the_dfu_steps(app: Page):  # noqa: F811
    firmware_tab(app)
    expect(app.locator("#fw-steps")).to_have_text("Put the NanoVNA in DFU mode")
    expect(app.locator("#fw-windows")).to_be_hidden()


def test_on_windows_it_says_a_driver_may_be_needed(page: Page):
    page.add_init_script(FAKE_API + "window.__windows = true;")
    page.goto(PAGE)
    firmware_tab(page)
    expect(page.locator("#fw-windows")).to_be_visible()


def test_install_waits_for_a_good_file_and_its_source(app: Page):  # noqa: F811
    firmware_tab(app)
    install = app.get_by_role("button", name="Install")
    expect(install).to_be_disabled()
    choose(app)
    expect(app.locator("#fw-file")).to_contain_text("88,480 bytes")
    expect(app.locator("#fw-file")).to_contain_text("588aa1cc")
    expect(install).to_be_disabled()  # the source isn't vouched for yet
    app.get_by_label("I know where this file came from").check()
    expect(install).to_be_enabled()
    app.get_by_label("I know where this file came from").uncheck()
    app.get_by_label("Release SHA-256").fill("ab" * 32)
    expect(install).to_be_enabled()  # the release's checksum is enough


def test_the_releases_checksum_beside_the_file_fills_itself_in(app: Page):  # noqa: F811
    # Python found the file's line in the SHA256SUMS.txt beside it (user 2026-12-16): nothing to paste
    app.evaluate('window.__fwChoose = {ok: true, file: {name: "matchet-h.bin", size: 88480, '
                 'sha256: "588aa1cc", listed: "588aa1cc"}}')
    firmware_tab(app)
    choose(app)
    expect(app.get_by_label("Release SHA-256")).to_have_value("588aa1cc")
    expect(app.locator("#fw-file")).to_contain_text("matches the release's SHA256SUMS.txt")
    expect(app.get_by_role("button", name="Install")).to_be_enabled()  # no tick needed


def test_with_no_list_beside_it_the_field_says_where_the_checksum_is(app: Page):  # noqa: F811
    firmware_tab(app)
    choose(app)  # the fake's file has no listed checksum
    expect(app.get_by_label("Release SHA-256")).to_have_value("")
    expect(app.locator("#fw-file")).not_to_contain_text("matches")
    expect(app.locator("#fw-sha-hint")).to_contain_text("SHA256SUMS.txt")
    expect(app.locator("#fw-sha-hint")).to_contain_text("same folder")


def test_on_the_firmware_tab_no_nanovna_is_expected_in_dfu_mode(app: Page):  # noqa: F811
    # User 2026-12-16: in DFU mode the status said "No NanoVNA found" while Restore found it
    app.evaluate('window.__nanovna = {connected: false, text: "No NanoVNA found. Is it plugged in and switched on?"}')
    connection = app.get_by_role("status", name="NanoVNA")
    expect(connection).to_have_text("No NanoVNA found. Is it plugged in and switched on?")
    firmware_tab(app)
    expect(connection).to_have_text("No NanoVNA in normal mode. In DFU mode (white screen) that's expected: "
                                     "Install and Restore find it there.")
    app.get_by_role("tab", name="Antenna").click()
    expect(connection).to_have_text("No NanoVNA found. Is it plugged in and switched on?")


def test_on_the_firmware_tab_a_connected_nanovna_still_says_so(app: Page):  # noqa: F811
    firmware_tab(app)
    expect(app.get_by_role("status", name="NanoVNA")).to_have_text("NanoVNA connected (/dev/cu.usbmodem401)")


def test_a_refused_file_says_why_and_install_stays_off(app: Page):  # noqa: F811
    app.evaluate('window.__fwChoose = {ok: false, error: "This firmware is for the 4\\" NanoVNA-H4", '
                 'file: {name: "h4.bin", size: 100, sha256: "ff"}}')
    firmware_tab(app)
    app.get_by_role("button", name="Choose file").click()
    expect(app.locator("#error")).to_contain_text("NanoVNA-H4")
    expect(app.locator("#fw-file")).to_contain_text("h4.bin")
    app.get_by_label("I know where this file came from").check()
    expect(app.get_by_role("button", name="Install")).to_be_disabled()


def test_while_installing_everything_is_off_and_the_step_shows(app: Page):  # noqa: F811
    firmware_tab(app)
    choose(app)
    app.get_by_label("I know where this file came from").check()
    app.evaluate("window.__hold = true; window.__fwStep = 'Writing the new firmware…'")
    app.get_by_role("button", name="Install").click()
    expect(app.locator("#fw-step")).to_contain_text("Writing the new firmware…")
    expect(app.locator("#fw-step")).to_contain_text("Don't unplug the NanoVNA or close Matchet")
    for name in ("Install", "Choose file", "Backup only", "Restore a backup"):
        expect(app.get_by_role("button", name=name)).to_be_disabled()
    expect(app.get_by_role("tab", name="Antenna")).to_be_disabled()
    app.evaluate("window.__release()")
    expect(app.locator("#fw-result")).to_contain_text("Installed matchet-h.bin")
    expect(app.locator("#fw-result")).to_contain_text("Now running firmware 1.2.46.")
    expect(app.locator("#fw-result")).to_contain_text("nanovna-h-backup-1.bin")
    expect(app.locator("#fw-step")).to_have_text("")
    expect(app.get_by_role("tab", name="Antenna")).to_be_enabled()
    assert app.evaluate("window.__fwInstalls") == [["", True]]


def test_a_failed_install_offers_its_backup(app: Page):  # noqa: F811
    app.evaluate('window.__fwAnswer = {ok: false, error: "Install failed. Your NanoVNA is safe: install again or '
                 'restore the backup.", backup: "/b/nanovna-h-backup-1.bin", can_restore: true}')
    firmware_tab(app)
    choose(app)
    app.get_by_label("I know where this file came from").check()
    app.get_by_role("button", name="Install").click()
    expect(app.locator("#error")).to_contain_text("Install failed")
    expect(app.locator("#fw-result")).to_contain_text("nanovna-h-backup-1.bin")
    restore = app.get_by_role("button", name="Restore this backup")
    expect(restore).to_be_visible()
    restore.click()
    expect(app.locator("#fw-result")).to_contain_text("Now running firmware 1.2.43.")
    expect(restore).to_be_hidden()
    assert app.evaluate("window.__fwRestoreLast") == 1


def test_backup_only_and_restore(app: Page):  # noqa: F811
    firmware_tab(app)
    app.get_by_role("button", name="Backup only").click()
    expect(app.locator("#fw-result")).to_contain_text("nanovna-h-backup-2.bin")
    app.get_by_role("button", name="Restore a backup").click()
    expect(app.locator("#fw-result")).to_contain_text("Restored nanovna-h-backup-1.bin")


def test_cancelled_dialogs_change_nothing(app: Page):  # noqa: F811
    firmware_tab(app)
    choose(app)
    app.evaluate("window.__fwChoose = {ok: true, file: null}; window.__fwRestore = {ok: true, restored: null}")
    app.get_by_role("button", name="Choose file").click()
    expect(app.locator("#fw-file")).to_contain_text("matchet-h.bin")  # still the file chosen before
    app.get_by_role("button", name="Restore a backup").click()
    expect(app.locator("#fw-result")).to_have_text("")
    expect(app.locator("#error")).to_have_text("")


def test_the_nanovna_view_switch_isnt_offered_on_the_firmware_tab(app: Page):  # noqa: F811
    firmware_tab(app)
    expect(app.get_by_label("Show NanoVNA screen")).to_be_hidden()
    app.get_by_role("tab", name="Antenna").click()
    expect(app.get_by_label("Show NanoVNA screen")).to_be_visible()
