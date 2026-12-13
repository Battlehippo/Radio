"""Installing, backing up and restoring, against a fake DFU installer (no hardware):
docs/plans/firmware-and-flasher.md, criteria 2-9."""

import hashlib
from datetime import datetime

import pytest
from fakes import CAL_START, FakeDfu, stock_memory
from test_flasher_file import program

from matchet.flasher import FirmwareError, FlashError, Flasher

FIRMWARE = program()  # a valid NanoVNA-H file, 95,528 bytes
# stock_memory()'s SHA-256, from `shasum -a 256` (2026-12-13), not from the code under test.
STOCK_SHA256 = "88d4903a1349ef8345047d4e723f1cd324f7ad906c457a9404ff931976b1a776"


def test_install_puts_the_firmware_at_the_start_of_flash(tmp_path):
    dfu = FakeDfu()
    Flasher(dfu).install(FIRMWARE, backup_dir=tmp_path)
    assert bytes(dfu.memory[:len(FIRMWARE)]) == FIRMWARE


@pytest.mark.parametrize("size", [95528, 98304])  # a real build; one filling the whole 96 KB
def test_install_never_touches_the_calibration_area(tmp_path, size):
    dfu = FakeDfu()
    Flasher(dfu).install(program(size=size), backup_dir=tmp_path)
    assert dfu.memory[CAL_START - FakeDfu.START:] == stock_memory()[CAL_START - FakeDfu.START:]
    assert not [c for c in dfu.log if c[0] in ("erase_page", "write") and c[1] >= CAL_START]


def at_noon():
    return datetime(2026, 12, 13, 12, 0, 0)


def test_install_saves_a_full_backup_before_erasing_anything(tmp_path):
    dfu = FakeDfu()
    Flasher(dfu, now=at_noon).install(FIRMWARE, backup_dir=tmp_path)

    backup = tmp_path / "nanovna-h-backup-2026-12-13-120000.bin"
    assert backup.read_bytes() == stock_memory()   # all 128 KB, as they were
    first_erase = next(i for i, c in enumerate(dfu.log) if c[0] == "erase_page")
    assert all(c[0] != "write" for c in dfu.log[:first_erase])
    assert ("read", 0x08000000, 128 * 1024) in dfu.log[:first_erase]


def test_the_backup_has_its_sha256_beside_it_in_shasum_format(tmp_path):
    Flasher(FakeDfu(), now=at_noon).install(FIRMWARE, backup_dir=tmp_path)
    # stock_memory()'s SHA-256 from `shasum -a 256`, not from the code under test.
    assert (tmp_path / "nanovna-h-backup-2026-12-13-120000.bin.sha256").read_text() == (
        f"{STOCK_SHA256}  nanovna-h-backup-2026-12-13-120000.bin\n")


def erased_or_written(dfu):
    return [c for c in dfu.log if c[0] in ("erase_page", "write")]


def test_if_the_backup_read_fails_nothing_is_written(tmp_path):
    dfu = FakeDfu(fail_on=("read", 1))
    with pytest.raises(FlashError, match="Nothing was changed"):
        Flasher(dfu).install(FIRMWARE, backup_dir=tmp_path)
    assert erased_or_written(dfu) == [] and dfu.memory == stock_memory()


class ShortReadDfu(FakeDfu):
    def read(self, address, length):
        return super().read(address, length)[:-1]   # one byte missing


def test_if_the_backup_comes_back_short_nothing_is_written(tmp_path):
    dfu = ShortReadDfu()
    with pytest.raises(FlashError, match="Nothing was changed"):
        Flasher(dfu).install(FIRMWARE, backup_dir=tmp_path)
    assert erased_or_written(dfu) == [] and list(tmp_path.iterdir()) == []


def test_a_second_backup_in_the_same_second_never_overwrites_the_first(tmp_path):
    dfu = FakeDfu()
    flasher = Flasher(dfu, now=at_noon)
    first = flasher.backup(tmp_path)
    flasher.install(FIRMWARE, backup_dir=tmp_path)   # backs up again, same second
    assert first.read_bytes() == stock_memory()
    assert len(list(tmp_path.glob("*.bin"))) == 2


def test_a_bad_firmware_file_is_refused_before_any_usb_traffic(tmp_path):
    dfu = FakeDfu()
    with pytest.raises(FirmwareError):
        Flasher(dfu).install(b"", backup_dir=tmp_path)
    assert dfu.log == [] and list(tmp_path.iterdir()) == []


@pytest.mark.parametrize("layout", [
    "@Internal Flash  /0x08000000/128*002Kg",                  # an H4's 256 KB (STM32F303)
    "@Internal Flash  /0x08000000/032*002Kg",                  # 64 KB: a smaller chip
    "@Option Bytes  /0x1FFFF800/01*016 e",                     # option bytes, not flash
    "@Internal Flash  /0x00000000/064*002Kg",                  # flash somewhere else
    "",                                                        # nothing at all
])
def test_a_device_that_isnt_a_nanovna_h_is_refused_before_reading_or_writing(tmp_path, layout):
    dfu = FakeDfu(layout=layout)
    with pytest.raises(FlashError, match="isn't a NanoVNA-H in DFU mode"):
        Flasher(dfu).install(FIRMWARE, backup_dir=tmp_path)
    assert [c[0] for c in dfu.log] == ["memory_layout"] and list(tmp_path.iterdir()) == []


class CorruptingDfu(FakeDfu):
    def write(self, address, data):
        super().write(address, data[:-1] + bytes([data[-1] ^ 0x01]))   # last byte off by one bit


def test_a_write_that_reads_back_different_is_reported_with_what_to_do(tmp_path):
    dfu = CorruptingDfu()
    with pytest.raises(FlashError, match="Install failed.*safe.*install again or restore"):
        Flasher(dfu).install(FIRMWARE, backup_dir=tmp_path)
    assert ("leave",) not in dfu.log   # stays in DFU, ready for another try


def test_after_a_good_install_it_reads_back_then_leaves_dfu(tmp_path):
    dfu = FakeDfu()
    Flasher(dfu).install(FIRMWARE, backup_dir=tmp_path)
    assert dfu.log[-2:] == [("read", 0x08000000, len(FIRMWARE)), ("leave",)]


@pytest.mark.parametrize("fail_on", [("erase_page", 1), ("erase_page", 20), ("write", 1), ("read", 2)])
def test_unplugged_mid_install_says_its_safe_and_keeps_the_backup(tmp_path, fail_on):
    dfu = FakeDfu(fail_on=fail_on)   # ("read", 2): the read-back, after writing
    with pytest.raises(FlashError, match="Install failed.*safe"):
        Flasher(dfu, now=at_noon).install(FIRMWARE, backup_dir=tmp_path)
    assert (tmp_path / "nanovna-h-backup-2026-12-13-120000.bin").read_bytes() == stock_memory()


def test_unplugged_before_anything_is_read_says_nothing_changed(tmp_path):
    dfu = FakeDfu(fail_on=("memory_layout", 1))
    with pytest.raises(FlashError, match="Nothing was changed"):
        Flasher(dfu).install(FIRMWARE, backup_dir=tmp_path)


# --- restoring a backup (criterion 9) ---------------------------------------------------------

def a_backup(tmp_path):
    """A backup of the stock NanoVNA, as the flasher saves it."""
    return Flasher(FakeDfu(), now=at_noon).backup(tmp_path)


def at_one():
    return datetime(2026, 12, 13, 13, 0, 0)


def test_restore_puts_back_all_128_kb_including_the_calibration(tmp_path):
    backup = a_backup(tmp_path)
    dfu = FakeDfu(memory=program(size=128 * 1024))   # something else installed since
    Flasher(dfu, now=at_one).restore(backup, backup_dir=tmp_path)
    assert dfu.memory == stock_memory()
    assert dfu.log[-1] == ("leave",)


def test_restore_first_backs_up_whats_on_the_nanovna_now(tmp_path):
    backup = a_backup(tmp_path)
    now = program(size=128 * 1024)
    Flasher(FakeDfu(memory=now), now=at_one).restore(backup, backup_dir=tmp_path)
    assert (tmp_path / "nanovna-h-backup-2026-12-13-130000.bin").read_bytes() == now


def damage(backup):
    data = bytearray(backup.read_bytes())
    data[5000] ^= 0xFF
    backup.write_bytes(bytes(data))


def drop_checksum(backup):
    backup.with_name(backup.name + ".sha256").unlink()


def cut_short(backup):
    """Shorter, with a checksum file that matches: only the size check can catch it."""
    data = backup.read_bytes()[:-2048]
    backup.write_bytes(data)
    backup.with_name(backup.name + ".sha256").write_text(f"{hashlib.sha256(data).hexdigest()}  {backup.name}\n")


def blank_checksum(backup):
    backup.with_name(backup.name + ".sha256").write_text("   \n")


def empty_checksum(backup):
    backup.with_name(backup.name + ".sha256").write_text("")


@pytest.mark.parametrize("spoil, says", [
    (damage, "checksum"),
    (blank_checksum, "checksum"),
    (empty_checksum, "checksum"),
    (drop_checksum, "checksum file"),
    (cut_short, "131,072"),
])
def test_restore_refuses_a_spoiled_backup_before_any_usb_traffic(tmp_path, spoil, says):
    backup = a_backup(tmp_path)
    spoil(backup)
    dfu = FakeDfu(memory=program(size=128 * 1024))
    with pytest.raises(FlashError, match=says):
        Flasher(dfu, now=at_one).restore(backup, backup_dir=tmp_path)
    assert dfu.log == []


def test_a_missing_backup_folder_is_created(tmp_path):
    folder = tmp_path / "Matchet" / "backups"
    Flasher(FakeDfu()).install(FIRMWARE, backup_dir=folder)
    assert len(list(folder.glob("*.bin"))) == 1


def test_a_backup_folder_that_cant_be_written_stops_the_install(tmp_path):
    blocker = tmp_path / "not-a-folder"
    blocker.write_text("a file where the folder should be")
    dfu = FakeDfu()
    with pytest.raises(FlashError, match="Nothing was changed"):
        Flasher(dfu).install(FIRMWARE, backup_dir=blocker)
    assert erased_or_written(dfu) == []
