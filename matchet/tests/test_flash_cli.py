"""`matchet flash`: install, back up only, restore. End to end with a fake DFU installer and a
fake NanoVNA (docs/plans/firmware-and-flasher.md, criteria 1, 3, 4, 8-11; plan test point 4)."""

import pytest
from fakes import FakeDfu, FakeLink, stock_memory
from test_flasher_file import H4_PLATFORM, program

from matchet.cli import main
from matchet.device import NanoVNA

FIRMWARE = program()


@pytest.fixture(autouse=True)
def enter_pressed(monkeypatch):
    """The command waits for Enter once the NanoVNA is in DFU mode; record each prompt."""
    prompts = []
    monkeypatch.setattr("builtins.input", lambda prompt="": prompts.append(prompt) or "")
    return prompts


@pytest.fixture
def firmware_file(tmp_path):
    path = tmp_path / "matchet-h.bin"
    path.write_bytes(FIRMWARE)
    return path


def run(capsys, argv, dfu=None, version=b"version\r\n1.2.46\r\nch> "):
    """Run `matchet flash ...` with `dfu` as the DFU installer and a NanoVNA answering `version`."""
    opened = []

    def open_dfu():
        opened.append("dfu")
        return dfu if dfu is not None else FakeDfu()

    def connect(port):
        return NanoVNA(FakeLink({b"version": version}))

    code = main(["flash", *argv], connect=connect, open_dfu=open_dfu)
    out, err = capsys.readouterr()
    return code, out, err, opened


def test_installing_a_good_file_backs_up_installs_and_says_where_the_backup_is(capsys, tmp_path, firmware_file):
    dfu = FakeDfu()
    code, out, err, _ = run(capsys, [str(firmware_file), "--backups", str(tmp_path / "backups")], dfu)
    assert code == 0, err
    assert bytes(dfu.memory[:len(FIRMWARE)]) == FIRMWARE
    (backup,) = (tmp_path / "backups").glob("*.bin")
    assert str(backup) in out and "Installed" in out


@pytest.mark.parametrize("data, says", [
    (b"", "empty"),
    (program(text=H4_PLATFORM), "H4"),
])
def test_a_bad_file_is_refused_before_dfu_is_opened(capsys, tmp_path, data, says):
    bad = tmp_path / "bad.bin"
    bad.write_bytes(data)
    code, out, err, opened = run(capsys, [str(bad), "--backups", str(tmp_path / "backups")])
    assert code == 2 and says in err and opened == []
    assert "DFU" not in out   # not asked to put the NanoVNA in DFU mode for a file that won't install


def test_a_missing_file_is_a_clear_error(capsys, tmp_path):
    code, out, err, opened = run(capsys, [str(tmp_path / "nope.bin")])
    assert code == 2 and "nope.bin" in err and opened == []


def test_it_says_how_to_enter_dfu_mode_and_waits_before_opening_it(capsys, tmp_path, firmware_file, enter_pressed):
    code, out, err, opened = run(capsys, [str(firmware_file), "--backups", str(tmp_path / "b")])
    assert code == 0
    assert "hold the jog switch" in out and "screen goes white" in out
    assert "Settings, then Firmware update" in out  # Matchet's own firmware has a way in from its menu
    assert "Not from the NanoVNA's menu" not in out  # true only of other firmware: it says so now
    assert len(enter_pressed) == 1 and opened == ["dfu"]


@pytest.mark.parametrize("stop", [KeyboardInterrupt, EOFError])
def test_stopping_at_the_dfu_prompt_changes_nothing(capsys, tmp_path, firmware_file, monkeypatch, stop):
    def stopped(prompt=""):
        raise stop
    monkeypatch.setattr("builtins.input", stopped)
    code, out, err, opened = run(capsys, [str(firmware_file), "--backups", str(tmp_path / "b")])
    assert code == 2 and "Nothing was changed" in err and opened == []


def test_a_failed_install_says_its_safe_and_where_the_backup_is(capsys, tmp_path, firmware_file):
    dfu = FakeDfu(fail_on=("write", 1))   # unplugged as the firmware is written
    code, out, err, _ = run(capsys, [str(firmware_file), "--backups", str(tmp_path / "b")], dfu)
    (backup,) = (tmp_path / "b").glob("*.bin")
    assert code == 2 and "Install failed" in err and "safe" in err
    assert str(backup) in err and f"matchet flash --restore {backup}" in err


def a_saved_backup(tmp_path):
    from matchet.flasher import Flasher
    return Flasher(FakeDfu()).backup(tmp_path / "earlier")


def test_restore_puts_a_backup_back_after_backing_up_whats_there_now(capsys, tmp_path):
    backup = a_saved_backup(tmp_path)
    dfu = FakeDfu(memory=program(size=128 * 1024))
    code, out, err, _ = run(capsys, ["--restore", str(backup), "--backups", str(tmp_path / "b")], dfu)
    assert code == 0, err
    assert dfu.memory == stock_memory() and "Restored" in out
    (before,) = (tmp_path / "b").glob("*.bin")
    assert str(before) in out


def test_backup_only_saves_a_backup_and_writes_nothing(capsys, tmp_path):
    dfu = FakeDfu()
    code, out, err, _ = run(capsys, ["--backup-only", "--backups", str(tmp_path / "b")], dfu)
    (backup,) = (tmp_path / "b").glob("*.bin")
    assert code == 0 and str(backup) in out
    assert [c for c in dfu.log if c[0] in ("erase_page", "write")] == []


@pytest.mark.parametrize("argv", [
    [],                                              # nothing to do
    ["fw.bin", "--restore", "x.bin"],                # two things at once
    ["--backup-only", "--restore", "x.bin"],
])
def test_exactly_one_of_file_restore_or_backup_only(capsys, argv):
    with pytest.raises(SystemExit) as stop:
        run(capsys, argv)
    assert stop.value.code == 2


def test_a_damaged_backup_is_refused_before_dfu_is_opened(capsys, tmp_path, enter_pressed):
    backup = a_saved_backup(tmp_path)
    data = backup.read_bytes()
    backup.write_bytes(bytes([data[0] ^ 0xFF]) + data[1:])   # one byte changed
    code, out, err, opened = run(capsys, ["--restore", str(backup)])
    assert code == 2 and "checksum" in err and opened == [] and enter_pressed == []


def test_backups_go_to_a_visible_documents_folder_by_default(capsys, tmp_path, monkeypatch, firmware_file):
    monkeypatch.setenv("HOME", str(tmp_path / "home"))           # macOS and Linux
    monkeypatch.setenv("USERPROFILE", str(tmp_path / "home"))    # Windows
    code, out, err, _ = run(capsys, [str(firmware_file)])
    (backup,) = (tmp_path / "home" / "Documents" / "Matchet" / "NanoVNA backups").glob("*.bin")
    assert code == 0 and str(backup) in out


def test_after_installing_it_shows_the_version_now_running(capsys, tmp_path, firmware_file):
    code, out, err, _ = run(capsys, [str(firmware_file), "--backups", str(tmp_path / "b")])
    assert code == 0 and "Now running firmware 1.2.46" in out


def test_if_the_nanovna_doesnt_come_back_the_install_still_counts_and_says_what_to_do(
        capsys, tmp_path, firmware_file, monkeypatch):
    from matchet import cli
    from matchet.device import DeviceError
    monkeypatch.setattr(cli, "_pause", lambda seconds: None)

    def not_back(port):
        raise DeviceError("No NanoVNA found.")
    code = main(["flash", str(firmware_file), "--backups", str(tmp_path / "b")],
                connect=not_back, open_dfu=FakeDfu)
    out, err = capsys.readouterr()
    assert code == 0 and "Installed" in out and "switch it off and on" in out


def test_a_release_file_is_installed_when_it_matches_its_published_sha256(capsys, tmp_path, firmware_file):
    from test_flasher_file import PROGRAM_SHA256
    code, out, err, _ = run(capsys, [str(firmware_file), "--sha256", PROGRAM_SHA256, "--backups", str(tmp_path / "b")])
    assert code == 0, err


@pytest.mark.parametrize("given, says", [
    ("0" * 64, "checksum doesn't match"),   # well-formed, wrong
    ("abc123", "isn't a SHA-256"),          # too short
    ("g" * 64, "isn't a SHA-256"),          # not hex
])
def test_a_wrong_or_malformed_sha256_is_refused_before_dfu(capsys, tmp_path, firmware_file, given, says):
    code, out, err, opened = run(capsys, [str(firmware_file), "--sha256", given])
    assert code == 2 and says in err and opened == []


@pytest.mark.parametrize("argv", [["--backup-only", "--sha256", "0" * 64], ["--restore", "x.bin", "--sha256", "0" * 64]])
def test_sha256_without_a_firmware_file_is_a_usage_error(capsys, argv):
    with pytest.raises(SystemExit) as stop:
        run(capsys, argv)
    assert stop.value.code == 2 and "--sha256" in capsys.readouterr().err


def test_ctrl_c_partway_through_installing_says_its_safe_and_where_the_backup_is(capsys, tmp_path, firmware_file):
    class CtrlCWhileWriting(FakeDfu):
        def write(self, address, data):
            raise KeyboardInterrupt
    code, out, err, _ = run(capsys, [str(firmware_file), "--backups", str(tmp_path / "b")], CtrlCWhileWriting())
    (backup,) = (tmp_path / "b").glob("*.bin")
    assert code == 2 and "safe" in err and f"matchet flash --restore {backup}" in err


def test_no_nanovna_in_dfu_mode_is_a_clear_error_that_changed_nothing(capsys, tmp_path, firmware_file):
    from matchet.flasher import DfuError

    def none_found():
        raise DfuError("No NanoVNA in DFU mode found. Check the USB cable, and that the screen is white.")
    code = main(["flash", str(firmware_file), "--backups", str(tmp_path / "b")], open_dfu=none_found)
    err = capsys.readouterr().err
    assert code == 2 and "No NanoVNA in DFU mode" in err and "Nothing was changed" in err


# --- no keyboard to press Enter on (found 2026-12-13: Claude Code's `!` runs a command without one) ---

def test_in_dfu_goes_straight_on_without_waiting_for_enter(capsys, tmp_path, firmware_file, enter_pressed):
    dfu = FakeDfu()
    code, out, err, opened = run(capsys, [str(firmware_file), "--in-dfu", "--backups", str(tmp_path / "b")], dfu)
    assert code == 0, err
    assert enter_pressed == [] and opened == ["dfu"] and bytes(dfu.memory[:len(FIRMWARE)]) == FIRMWARE


class FakeStdin:
    def __init__(self, tty):
        self.tty = tty

    def isatty(self):
        return self.tty


def no_more_input(prompt=""):
    raise EOFError


def test_with_no_keyboard_it_says_why_it_stopped_and_how_to_go_on(capsys, tmp_path, firmware_file, monkeypatch):
    monkeypatch.setattr("builtins.input", no_more_input)
    monkeypatch.setattr("sys.stdin", FakeStdin(tty=False))
    code, out, err, opened = run(capsys, [str(firmware_file), "--backups", str(tmp_path / "b")])
    assert code == 2 and opened == []
    assert "no keyboard" in err.lower() and "--in-dfu" in err and "Nothing was changed" in err


def test_ctrl_d_at_a_real_terminal_is_just_stopped(capsys, tmp_path, firmware_file, monkeypatch):
    monkeypatch.setattr("builtins.input", no_more_input)
    monkeypatch.setattr("sys.stdin", FakeStdin(tty=True))
    code, out, err, opened = run(capsys, [str(firmware_file), "--backups", str(tmp_path / "b")])
    assert code == 2 and "Stopped. Nothing was changed." in err and "--in-dfu" not in err
