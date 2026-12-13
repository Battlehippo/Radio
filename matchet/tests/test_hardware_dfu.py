"""The real NanoVNA-H in DFU mode: READ ONLY. What the simulated bootloader can't show: the real USB,
the chip's memory description, and the memory layout of the firmware on it (plan criteria 2, 3, 5).

Nothing here erases or writes: the device is wrapped so that any erase or write fails the test
before reaching USB. To run, put the NanoVNA in DFU mode (switch off, hold the jog switch in, switch
on, let go: the screen goes white), then:

    MATCHET_DFU=1 .venv/bin/python -m pytest tests/test_hardware_dfu.py -v

The backup it takes is kept in Documents/Matchet/NanoVNA backups, like `matchet flash --backup-only`.
"""

import os
from pathlib import Path

import pytest

from matchet.flasher import FLASH_SIZE, FLASH_START, PROGRAM_SIZE, Flasher, flash_size

pytestmark = pytest.mark.skipif(os.environ.get("MATCHET_DFU") != "1",
                                reason="set MATCHET_DFU=1 with the NanoVNA in DFU mode")

BACKUPS = Path.home() / "Documents" / "Matchet" / "NanoVNA backups"


class ReadOnly:
    """Passes reads through; any erase or write fails the test before it reaches USB."""

    def __init__(self, device):
        self.device = device

    def memory_layout(self):
        return self.device.memory_layout()

    def read(self, address, length):
        return self.device.read(address, length)

    def erase_page(self, address):
        pytest.fail(f"a read-only test tried to erase {address:#x}")

    def write(self, address, data):
        pytest.fail(f"a read-only test tried to write {address:#x}")

    def leave(self):
        pytest.fail("a read-only test tried to leave DFU mode")


@pytest.fixture(scope="module")
def dfu():
    from matchet.usb_dfu import open_dfu
    return ReadOnly(open_dfu())


@pytest.fixture(scope="module")
def backup(dfu):
    return Flasher(dfu).backup(BACKUPS)


def test_its_memory_description_is_128_kb_of_flash_at_0x08000000(dfu):
    layout = dfu.memory_layout()
    print(f"\nDFU memory description: {layout!r}")   # plan criterion 2: record the real string
    assert flash_size(layout) == FLASH_SIZE


def test_the_backup_is_all_128_kb_with_its_checksum(backup):
    assert backup.stat().st_size == FLASH_SIZE
    assert Path(f"{backup}.sha256").exists()
    print(f"\nBackup: {backup}")


def test_the_firmware_on_it_starts_like_a_nanovna_h_program(backup):
    data = backup.read_bytes()
    stack, start = int.from_bytes(data[:4], "little"), int.from_bytes(data[4:8], "little")
    print(f"\nstack {stack:#x}, start {start:#x}")
    assert 0x20000000 < stack <= 0x20004000 and FLASH_START <= start < FLASH_START + PROGRAM_SIZE and start % 2
    assert b"STM32F072" in data[:PROGRAM_SIZE]



def test_any_saved_calibration_sits_where_nanovna_d_keeps_it(backup):
    """Criterion 5's layout on this unit: 5 slots of 6 KB from 0x08018000, each empty (0xFF) or starting
    with NanoVNA-D's PROPERTIES_MAGIC 0x434f4e54 (nanovna.h). The user's unit had all 5 saved
    (1.5, 49, 140, 420 and 890 MHz starts) when first read, 2026-12-13."""
    data = backup.read_bytes()
    for n in range(5):
        slot = data[0x18000 + n * 0x1800:0x18000 + (n + 1) * 0x1800]
        if slot != b"\xff" * len(slot):
            start_hz = int.from_bytes(slot[4:8], "little")
            print(f"\ncalibration slot {n}: sweep starts {start_hz / 1e6:g} MHz")
            assert int.from_bytes(slot[:4], "little") == 0x434F4E54, f"slot {n} doesn't start with the magic"
