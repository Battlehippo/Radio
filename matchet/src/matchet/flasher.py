"""Installing firmware on a 2.8" NanoVNA-H (docs/plans/firmware-and-flasher.md)."""

import hashlib

# The STM32F072's 128 KB of flash: the program gets the first 96 KB; NanoVNA-D keeps its settings and
# calibration in the last 32 KB (hardware.h SAVE_CONFIG_ADDR / SAVE_PROP_CONFIG_ADDR, and flash0/flash7
# in NANOVNA_STM32_F072/STM32F072xB.ld; read 2026-12-13).
PROGRAM_SIZE = 96 * 1024
FLASH_START = 0x08000000
# 16 KB of RAM (ram0 in the same .ld). A program's first word is where its stack starts: inside RAM.
RAM_START, RAM_END = 0x20000000, 0x20000000 + 16 * 1024


class FirmwareError(Exception):
    """A firmware file that mustn't be installed; the message says why."""


def check_firmware(data: bytes, expected_sha256: str | None = None) -> None:
    """Refuse a file that isn't a program for the NanoVNA-H, before anything is written (criterion 4)."""
    if not data:
        raise FirmwareError("The firmware file is empty. Download it again.")
    # A Matchet release: the SHA-256 from its SHA256SUMS.txt.
    if expected_sha256 is not None and hashlib.sha256(data).hexdigest() != expected_sha256.lower():
        raise FirmwareError("The file's checksum doesn't match the release's: it's damaged or not the "
                            "released file. Download it again.")
    if len(data) > PROGRAM_SIZE:
        raise FirmwareError(
            f"The file is {len(data):,} bytes, more than the NanoVNA-H's {PROGRAM_SIZE:,}-byte program area: "
            "installing it would overwrite your calibration. Is it for another model?")
    stack = int.from_bytes(data[:4], "little")
    # The second word is where it starts running: inside the file, and odd (the STM32 runs Thumb code).
    start = int.from_bytes(data[4:8], "little")
    if not (RAM_START < stack <= RAM_END and FLASH_START <= start < FLASH_START + len(data) and start % 2):
        raise FirmwareError(
            "This file doesn't start like a NanoVNA-H program. If it's a .dfu or .hex file, pick the .bin.")
    # Every NanoVNA-D build holds the platform text its `info` command prints.
    if b"STM32F303" in data:
        raise FirmwareError("This firmware is for the 4\" NanoVNA-H4 (STM32F303 chip), not the 2.8\" NanoVNA-H.")
    if b"STM32F072" not in data:
        raise FirmwareError("This file isn't NanoVNA-H firmware: it doesn't name the H's STM32F072 chip.")
