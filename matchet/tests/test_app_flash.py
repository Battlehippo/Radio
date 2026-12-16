"""The app's Firmware tab, Python side (docs/plans/firmware-and-flasher.md, "The app's Firmware tab").

The same Flasher as `matchet flash`, through the app's API: a fake DFU installer (fakes.FakeDfu), a fake
file chooser and a fake NanoVNA for the version afterwards. Nothing here touches USB."""

import hashlib

import pytest
from fakes import FakeDfu, FakeLink, stock_memory
from test_app_files import Chooser
from test_flasher_file import H4_PLATFORM, program

from matchet.app import Api
from matchet.device import DeviceError, NanoVNA
from matchet.flasher import DFU_STEPS, FLASH_SIZE

FIRMWARE = program()
SHA = hashlib.sha256(FIRMWARE).hexdigest()


def nano_answering(port):
    return NanoVNA(FakeLink({b"version": b"version\r\n1.2.46\r\nch> "}))


class Confirm:
    """The window's yes/no dialog: answers `yes`, remembers what it was asked."""

    def __init__(self, yes=True):
        self.yes, self.asked = yes, []

    def __call__(self, title, message):
        self.asked.append((title, message))
        return self.yes


def flash_api(tmp_path, *answers, dfu=None, connect=nano_answering, confirm=None):
    """An Api whose dialogs answer `answers` in turn; `dfu` is what open_dfu finds (None: nothing)."""
    opened = []

    def open_dfu():
        opened.append("dfu")
        if dfu is None:
            from matchet.flasher import DfuError
            raise DfuError("No NanoVNA in DFU mode found. Check the USB cable, and that the screen is white.")
        return dfu

    api = Api(connect=connect, choose_file=Chooser(*answers), open_dfu=open_dfu, confirm=confirm or Confirm(),
              backups_dir=tmp_path / "backups", pause=lambda seconds: None)
    return api, opened


def firmware_file(tmp_path, data=FIRMWARE, name="matchet-h.bin"):
    path = tmp_path / name
    path.write_bytes(data)
    return str(path)


# --- 1. The tab's text ---------------------------------------------------------------------------------

def test_the_tab_gets_the_same_steps_as_the_command(tmp_path):
    api, _ = flash_api(tmp_path)
    info = api.firmware_info()
    assert info["ok"] is True and info["steps"] == DFU_STEPS and isinstance(info["windows"], bool)


# --- 2. Choosing a file: every check before anything else --------------------------------------------------

def test_a_good_file_is_shown_with_its_size_and_checksum(tmp_path):
    api, opened = flash_api(tmp_path, firmware_file(tmp_path))
    answer = api.firmware_choose()
    assert answer == {"ok": True, "file": {"name": "matchet-h.bin", "size": len(FIRMWARE), "sha256": SHA, "listed": None}}
    assert api._choose_file.asked[0][0] == "firmware" and opened == []  # no USB yet


@pytest.mark.parametrize("data, says", [
    (b"", "empty"),
    (program(text=H4_PLATFORM), "NanoVNA-H4"),
    (program(size=96 * 1024 + 4), "overwrite your calibration"),
    (b"\x00" * 2048, "doesn't start like a NanoVNA-H program"),
])
def test_a_refused_file_says_why_and_cant_be_installed(tmp_path, data, says):
    api, opened = flash_api(tmp_path, firmware_file(tmp_path, data))
    answer = api.firmware_choose()
    assert answer["ok"] is False and says in answer["error"]
    assert answer["file"]["name"] == "matchet-h.bin"  # still shown: which file was refused
    assert api.firmware_install("", True)["ok"] is False and opened == []


def test_a_file_too_big_to_be_firmware_is_not_read_whole(tmp_path, monkeypatch):
    path = tmp_path / "huge.bin"
    path.write_bytes(b"\x00" * (FLASH_SIZE * 4))
    monkeypatch.setattr("pathlib.Path.read_bytes", lambda self: pytest.fail("read the whole file"))
    api, _ = flash_api(tmp_path, str(path))
    answer = api.firmware_choose()
    assert answer["ok"] is False and "overwrite your calibration" in answer["error"]


def test_only_bin_files(tmp_path):
    api, _ = flash_api(tmp_path, firmware_file(tmp_path, name="matchet-h.dfu"))
    answer = api.firmware_choose()
    assert answer["ok"] is False and ".bin" in answer["error"]


def test_a_missing_file(tmp_path):
    api, _ = flash_api(tmp_path, str(tmp_path / "gone.bin"))
    assert "Couldn't open" in api.firmware_choose()["error"]


# --- The release's SHA256SUMS.txt beside the file (user 2026-12-16: where would anyone get the checksum?) ---

def sums(tmp_path, text, name="SHA256SUMS.txt"):
    (tmp_path / name).write_bytes(text if isinstance(text, bytes) else text.encode())


@pytest.mark.parametrize("line", [f"{SHA}  matchet-h.bin\n", f"{SHA.upper()} *matchet-h.bin\r\n"])
def test_the_releases_checksum_beside_the_file_is_found(tmp_path, line):
    # sha256sum's text and binary lines; uppercase hex too. The other lines are for other files.
    sums(tmp_path, "0" * 64 + "  matchet-macOS.dmg\n" + line + "1" * 64 + "  matchet-Windows-Setup.exe\n")
    api, _ = flash_api(tmp_path, firmware_file(tmp_path))
    answer = api.firmware_choose()
    assert answer["ok"] is True and answer["file"]["listed"] == SHA


@pytest.mark.parametrize("text", [
    "",                                          # empty
    "0" * 64 + "  matchet-macOS.dmg\n",           # lists other files only
    "not a checksum list\n",                     # nothing in its form
    f"{SHA}  matchet-h.bin.old\n",                # a name that only starts the same
    f"{SHA[:63]}  matchet-h.bin\n",               # one hex digit short
])
def test_nothing_listed_for_it_leaves_the_checksum_to_the_user(tmp_path, text):
    sums(tmp_path, text)
    api, _ = flash_api(tmp_path, firmware_file(tmp_path))
    answer = api.firmware_choose()
    assert answer["ok"] is True and answer["file"]["listed"] is None


def test_no_list_beside_it(tmp_path):
    api, _ = flash_api(tmp_path, firmware_file(tmp_path))
    assert api.firmware_choose()["file"]["listed"] is None


def test_a_file_that_doesnt_match_its_listed_checksum_is_refused(tmp_path):
    sums(tmp_path, "ab" * 32 + "  matchet-h.bin\n")
    api, opened = flash_api(tmp_path, firmware_file(tmp_path))
    answer = api.firmware_choose()
    assert answer["ok"] is False and "doesn't match" in answer["error"] and "download it again" in answer["error"]
    assert answer["file"]["name"] == "matchet-h.bin"
    assert api.firmware_install(SHA, True)["ok"] is False and opened == []  # never installable


def test_a_file_listed_twice_differently_is_refused(tmp_path):
    sums(tmp_path, f"{SHA}  matchet-h.bin\n" + "ab" * 32 + "  matchet-h.bin\n")
    api, _ = flash_api(tmp_path, firmware_file(tmp_path))
    answer = api.firmware_choose()
    assert answer["ok"] is False and "twice" in answer["error"]


@pytest.mark.parametrize("data", [b"\xff\xfe" + "x".encode("utf-16-le") * 10, b"\x00" * 70_000])
def test_a_list_that_isnt_text_or_is_huge_is_refused_not_trusted(tmp_path, data):
    sums(tmp_path, data)
    api, _ = flash_api(tmp_path, firmware_file(tmp_path))
    answer = api.firmware_choose()
    assert answer["ok"] is False and "SHA256SUMS.txt" in answer["error"]


def test_a_huge_list_is_not_read_whole(tmp_path, monkeypatch):
    sums(tmp_path, f"{SHA}  matchet-h.bin\n" + "#" * 1_000_000)
    monkeypatch.setattr("pathlib.Path.read_bytes", lambda self: pytest.fail("read the whole file"))
    monkeypatch.setattr("pathlib.Path.read_text", lambda self, *a, **k: pytest.fail("read the whole file"))
    api, _ = flash_api(tmp_path, firmware_file(tmp_path))
    assert api.firmware_choose()["ok"] is False


def test_choosing_cancelled_keeps_nothing(tmp_path):
    api, _ = flash_api(tmp_path, None)
    assert api.firmware_choose() == {"ok": True, "file": None}
    assert "Choose a firmware file" in api.firmware_install("", True)["error"]


def test_cancelling_a_new_choice_keeps_the_file_chosen_before(tmp_path):
    api, _ = flash_api(tmp_path, firmware_file(tmp_path), None, dfu=FakeDfu())
    api.firmware_choose()
    api.firmware_choose()  # cancelled
    assert api.firmware_install("", True)["ok"] is True


def test_a_refused_file_replaces_a_good_one(tmp_path):
    api, opened = flash_api(tmp_path, firmware_file(tmp_path), firmware_file(tmp_path, b"", "bad.bin"),
                            dfu=FakeDfu())
    api.firmware_choose()
    api.firmware_choose()
    assert api.firmware_install("", True)["ok"] is False and opened == []


# --- 3. The file's source ----------------------------------------------------------------------------------

def test_install_needs_the_tick_or_the_release_checksum(tmp_path):
    api, opened = flash_api(tmp_path, firmware_file(tmp_path), dfu=FakeDfu())
    api.firmware_choose()
    answer = api.firmware_install("", False)
    assert answer["ok"] is False and "where this file came from" in answer["error"] and opened == []
    assert api.firmware_install(SHA, False)["ok"] is True  # the release's checksum is enough


@pytest.mark.parametrize("tick", ["true", 1, None])
def test_only_a_real_tick_counts(tmp_path, tick):
    api, opened = flash_api(tmp_path, firmware_file(tmp_path), dfu=FakeDfu())
    api.firmware_choose()
    assert api.firmware_install("", tick)["ok"] is False and opened == []


@pytest.mark.parametrize("sha, says", [("0" * 64, "doesn't match"), ("xyz", "64 hex digits"), (5, "64 hex digits")])
def test_a_wrong_checksum_is_refused_before_usb(tmp_path, sha, says):
    api, opened = flash_api(tmp_path, firmware_file(tmp_path), dfu=FakeDfu())
    api.firmware_choose()
    answer = api.firmware_install(sha, True)
    assert answer["ok"] is False and says in answer["error"] and opened == []


def test_the_checksum_may_have_spaces_and_capitals(tmp_path):
    api, _ = flash_api(tmp_path, firmware_file(tmp_path), dfu=FakeDfu())
    api.firmware_choose()
    assert api.firmware_install(f"  {SHA.upper()}\n", False)["ok"] is True


# --- 5, 7. Installing ----------------------------------------------------------------------------------------

def test_install_backs_up_writes_and_says_what_runs_now(tmp_path):
    dfu = FakeDfu()
    api, _ = flash_api(tmp_path, firmware_file(tmp_path), dfu=dfu)
    api.firmware_choose()
    answer = api.firmware_install("", True)
    assert answer["ok"] is True, answer
    assert answer["installed"] == "matchet-h.bin" and answer["running"] == "Now running firmware 1.2.46."
    backup = tmp_path / "backups" / answer["backup"].split("/")[-1]
    assert backup.read_bytes() == stock_memory()  # what was on it before
    assert bytes(dfu.memory[:len(FIRMWARE)]) == FIRMWARE
    assert bytes(dfu.memory[96 * 1024:]) == stock_memory()[96 * 1024:]  # calibration kept


def test_no_nanovna_in_dfu_mode_writes_nothing(tmp_path):
    api, opened = flash_api(tmp_path, firmware_file(tmp_path), dfu=None)
    api.firmware_choose()
    answer = api.firmware_install("", True)
    assert answer["ok"] is False and "No NanoVNA in DFU mode found" in answer["error"]
    assert "Nothing was changed" in answer["error"] and answer.get("backup") is None and opened == ["dfu"]
    assert not (tmp_path / "backups").exists()


def test_it_comes_back_slowly_or_not_at_all(tmp_path):
    def not_back(port):
        raise DeviceError("No NanoVNA found.")
    api, _ = flash_api(tmp_path, firmware_file(tmp_path), dfu=FakeDfu(), connect=not_back)
    api.firmware_choose()
    answer = api.firmware_install("", True)
    assert answer["ok"] is True and "didn't come back over USB" in answer["running"]


def test_steps_are_reported_while_it_runs(tmp_path):
    seen = []

    class Watching(FakeDfu):
        def _call(self, op, *args):
            seen.append(api.firmware_step()["step"])
            super()._call(op, *args)

    api, _ = flash_api(tmp_path, firmware_file(tmp_path), dfu=Watching())
    api.firmware_choose()
    assert api.firmware_step() == {"step": ""}
    api.firmware_install("", True)
    shown = list(dict.fromkeys(seen))
    assert shown == ["Backing up the NanoVNA…", "Writing the new firmware…", "Checking what was written…",
                     "Restarting the NanoVNA…"]
    assert api.firmware_step() == {"step": ""}  # done


def test_nothing_else_runs_during_an_install(tmp_path):
    results = []

    class Sweeping(FakeDfu):
        def write(self, address, data):
            results.append(api.sweep("40m", "", 101))
            super().write(address, data)

    api, _ = flash_api(tmp_path, firmware_file(tmp_path), dfu=Sweeping())
    api.firmware_choose()
    assert api.firmware_install("", True)["ok"] is True
    assert results[0]["ok"] is False and "already running" in results[0]["error"]


# --- 8. When it fails ----------------------------------------------------------------------------------------

def test_a_failed_write_gives_the_backup_and_restores_it(tmp_path):
    dfu = FakeDfu(fail_on=("write", 1))
    api, _ = flash_api(tmp_path, firmware_file(tmp_path), dfu=dfu)
    api.firmware_choose()
    answer = api.firmware_install("", True)
    assert answer["ok"] is False and "Install failed" in answer["error"]
    assert answer["backup"].endswith(".bin") and answer["can_restore"] is True
    dfu.fail_on = None
    restored = api.firmware_restore_last()
    assert restored["ok"] is True and bytes(dfu.memory) == stock_memory()


def test_restore_last_with_nothing_failed(tmp_path):
    api, _ = flash_api(tmp_path)
    assert "no failed install" in api.firmware_restore_last()["error"]


# --- 9. Backup only, restore a backup ----------------------------------------------------------------------

def test_backup_only_writes_nothing(tmp_path):
    dfu = FakeDfu()
    api, _ = flash_api(tmp_path, dfu=dfu)
    answer = api.firmware_backup()
    assert answer["ok"] is True and answer["backup"].endswith(".bin")
    assert [op for op, *_ in dfu.log if op in ("erase_page", "write")] == []


def test_restore_a_chosen_backup(tmp_path):
    dfu = FakeDfu()
    api, _ = flash_api(tmp_path, dfu=dfu)
    first = api.firmware_backup()["backup"]
    dfu.memory[:4] = b"\x00\x01\x02\x03"  # something else installed since
    api._choose_file = Chooser(first)
    answer = api.firmware_restore()
    assert answer["ok"] is True and answer["restored"] == first.split("/")[-1]
    assert bytes(dfu.memory) == stock_memory() and answer["running"].startswith("Now running")


def test_a_damaged_backup_is_refused_before_usb(tmp_path):
    api, opened = flash_api(tmp_path, dfu=FakeDfu())
    first = api.firmware_backup()["backup"]
    data = bytearray(open(first, "rb").read())
    data[0] ^= 0xFF  # one byte changed, whatever it was
    open(first, "wb").write(bytes(data))
    opened.clear()
    api._choose_file = Chooser(first)
    answer = api.firmware_restore()
    assert answer["ok"] is False and "doesn't match its checksum" in answer["error"] and opened == []


def test_a_file_that_isnt_a_backup_says_where_the_backups_are(tmp_path):
    # User 2026-12-16: the firmware was picked in Restore; the message spoke of a missing checksum file
    api, opened = flash_api(tmp_path, firmware_file(tmp_path, name="matchet-firmware-H.bin"), dfu=FakeDfu())
    answer = api.firmware_restore()
    assert answer["ok"] is False and opened == []
    assert "matchet-firmware-H.bin isn't a backup" in answer["error"]
    assert str(tmp_path / "backups") in answer["error"] and "nanovna-h-backup-" in answer["error"]
    assert "Nothing was changed" in answer["error"]


# --- Saying what a backup holds before putting it back (user 2026-12-16: 55 backups named by date; a Dec 13
# one put the factory firmware and its calibration back, unannounced) ----------------------------------------

def backup_holding(folder, name, program_text: bytes):
    """A backup file as the flasher saves one (128 KB and its .sha256), with this text in its program."""
    folder.mkdir(parents=True, exist_ok=True)
    data = bytearray(stock_memory())
    data[1000:1000 + len(program_text)] = program_text
    path = folder / name
    path.write_bytes(bytes(data))
    (folder / (name + ".sha256")).write_text(f"{hashlib.sha256(bytes(data)).hexdigest()}  {name}\n")
    return str(path)


MATCHET = b"Matchet\0Version: 1.2.46 [p:101, IF:12k]\0Build Time: Dec 16 2026 - 09:23:40\0"
FACTORY = b"2019-2025 Copyright NanoVNA.com\0Version: 1.2.43 [p:101]\0Build Time: Feb 19 2025 - 21:36:54\0"
NANOVNA_D = b"Copyright @DiSlord (based on @edy555 source)\0Version: 1.2.46 [p:101]\0Build Time: Aug 17 2025 - 20:37:13\0"


@pytest.mark.parametrize("text, says", [
    (MATCHET, "Matchet 1.2.46, built Dec 16 2026 09:23"),
    (FACTORY, "the original NanoVNA.com firmware 1.2.43, built Feb 19 2025 21:36"),
    (NANOVNA_D, "NanoVNA-D 1.2.46, built Aug 17 2025 20:37"),
    (b"", "firmware Matchet can't name"),
])
def test_restore_says_what_the_backup_holds_and_asks(tmp_path, text, says):
    dfu, confirm = FakeDfu(), Confirm()
    path = backup_holding(tmp_path / "backups", "nanovna-h-backup-2026-12-13-152217.bin", text)
    api, _ = flash_api(tmp_path, path, dfu=dfu, confirm=confirm)
    assert api.firmware_restore()["ok"] is True
    [(title, message)] = confirm.asked
    assert says in message
    assert message.startswith("This backup, saved Dec 13 2026 at 15:22, holds ")
    assert "calibrations and settings" in message and "backed up first" in message


def test_an_older_backup_says_which_is_newest(tmp_path):
    # User 2026-12-16: picked "the latest" at the top of the dialog, which sorts by name: the oldest
    folder = tmp_path / "backups"
    old = backup_holding(folder, "nanovna-h-backup-2026-12-13-152217.bin", FACTORY)
    backup_holding(folder, "nanovna-h-backup-2026-12-16-094155.bin", MATCHET)
    backup_holding(folder, "nanovna-h-backup-2026-12-16-105455.bin", MATCHET)
    (folder / "notes.bin").write_bytes(b"x")  # not a backup's name: never the newest
    confirm = Confirm()
    api, _ = flash_api(tmp_path, old, dfu=FakeDfu(), confirm=confirm)
    api.firmware_restore()
    [(_, message)] = confirm.asked
    assert message.startswith("This isn't your newest backup. The newest is nanovna-h-backup-2026-12-16-105455.bin, "
                              "saved Dec 16 2026 at 10:54. ")
    assert "the original NanoVNA.com firmware 1.2.43" in message


def test_the_newest_backup_has_no_warning(tmp_path):
    folder = tmp_path / "backups"
    backup_holding(folder, "nanovna-h-backup-2026-12-13-152217.bin", FACTORY)
    newest = backup_holding(folder, "nanovna-h-backup-2026-12-16-105455.bin", MATCHET)
    confirm = Confirm()
    api, _ = flash_api(tmp_path, newest, dfu=FakeDfu(), confirm=confirm)
    api.firmware_restore()
    assert confirm.asked[0][1].startswith("This backup, saved Dec 16 2026 at 10:54")


def test_saying_no_writes_nothing(tmp_path):
    dfu = FakeDfu()
    path = backup_holding(tmp_path / "backups", "nanovna-h-backup-2026-12-13-152217.bin", FACTORY)
    api, opened = flash_api(tmp_path, path, dfu=dfu, confirm=Confirm(yes=False))
    assert api.firmware_restore() == {"ok": True, "restored": None}
    assert opened == [] and [op for op, *_ in dfu.log if op in ("erase_page", "write")] == []


def test_a_damaged_backup_is_refused_before_asking(tmp_path):
    path = backup_holding(tmp_path / "backups", "nanovna-h-backup-2026-12-13-152217.bin", FACTORY)
    open(path, "r+b").write(b"\xff")  # its first byte changed: no longer matches its .sha256
    confirm = Confirm()
    api, _ = flash_api(tmp_path, path, dfu=FakeDfu(), confirm=confirm)
    assert "doesn't match its checksum" in api.firmware_restore()["error"] and confirm.asked == []


def test_a_backup_renamed_still_says_what_it_holds(tmp_path):
    path = backup_holding(tmp_path / "backups", "my-backup.bin", MATCHET)
    confirm = Confirm()
    api, _ = flash_api(tmp_path, path, dfu=FakeDfu(), confirm=confirm)
    api.firmware_restore()
    [(_, message)] = confirm.asked
    assert "Matchet 1.2.46" in message and "saved" not in message  # no date to read from its name


def test_restore_cancelled(tmp_path):
    api, opened = flash_api(tmp_path, None, dfu=FakeDfu())
    assert api.firmware_restore() == {"ok": True, "restored": None} and opened == []


# --- 4. The page never names a path; a foreign page gets nothing ---------------------------------------------

def test_no_call_takes_a_path(tmp_path):
    api, _ = flash_api(tmp_path, firmware_file(tmp_path), dfu=FakeDfu())
    api.firmware_choose()
    with pytest.raises(TypeError):
        api.firmware_install("", True, "/etc/passwd")  # there's no third argument to give one
    with pytest.raises(TypeError):
        api.firmware_restore("/tmp/x.bin")


def test_a_foreign_page_gets_nothing(tmp_path):
    api, opened = flash_api(tmp_path, firmware_file(tmp_path), dfu=FakeDfu())
    api._current_url = lambda: "http://127.0.0.1:8000/evil.html"
    for answer in (api.firmware_choose(), api.firmware_install("", True), api.firmware_backup(),
                   api.firmware_restore(), api.firmware_restore_last()):
        assert answer["ok"] is False
    assert opened == [] and api._choose_file.asked == []
