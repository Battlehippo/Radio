"""Installing firmware on a 2.8" NanoVNA-H (docs/plans/firmware-and-flasher.md)."""

import hashlib
import re
import time
from datetime import datetime
from pathlib import Path

from matchet.device import DeviceError

# Shown by `matchet flash` and the app's Firmware tab alike.
DFU_STEPS = """Put the NanoVNA in DFU mode (its built-in installer), connected to this computer by USB.
Running Matchet's firmware: Settings, then Firmware update, then Enter. The screen goes white.
Any firmware:
  1. Switch it off. Connect it to this computer by USB.
  2. Push in and hold the jog switch, then switch the NanoVNA on.
  3. Let go of the jog switch. The screen goes white: that's DFU mode.
(With other firmware use the jog switch, not its menu: on the 2.8" NanoVNA-H that can hang it.)"""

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


FLASH_SIZE = 128 * 1024
PAGE_SIZE = 2048  # FLASH_PAGESIZE 0x800 in NanoVNA-D's hardware.h


class DfuError(Exception):
    """The DFU installer didn't answer or went away (unplugged)."""


def flash_size(layout: str) -> int | None:
    """Bytes of flash at 0x08000000 in a DfuSe memory description such as
    "@Internal Flash  /0x08000000/064*002Kg" (64 sectors of 2 KB); None if it doesn't describe that."""
    m = re.fullmatch(r"@[^/]*/0x0*8000000/((?:\d+\*\d+[ KM][a-g],?)+)", layout.strip())
    if not m:
        return None
    unit = {" ": 1, "K": 1024, "M": 1024 * 1024}
    return sum(int(n) * int(size) * unit[u]
               for n, size, u in re.findall(r"(\d+)\*(\d+)([ KM])[a-g]", m.group(1)))


# DFU mode is in the chip's ROM: a failed install can't stop it from starting DFU again.
_FAILED = "Install failed. Your NanoVNA is safe: install again or restore the backup."


class FlashError(Exception):
    """Backing up, installing or restoring didn't work; the message says what state the NanoVNA is in.
    `backup` is the backup saved before it failed, if there was one."""

    backup = None


def check_backup(backup_file) -> bytes:
    """A backup this flasher saved, intact: its .sha256 matches and it's all 128 KB (criterion 9).
    Returns its bytes; refuses with FlashError before any USB traffic."""
    backup_file = Path(backup_file)
    data = backup_file.read_bytes()
    checksum_file = backup_file.with_name(backup_file.name + ".sha256")
    try:
        published = (checksum_file.read_text().split() or [""])[0].lower()   # "<sha256>  <name>"
    except FileNotFoundError:
        raise FlashError(f"There's no checksum file ({checksum_file.name}) beside the backup, so it can't "
                         "be checked. Nothing was changed.") from None
    if hashlib.sha256(data).hexdigest() != published:
        raise FlashError("The backup doesn't match its checksum: it's damaged or was changed. Nothing "
                         "was changed.")
    if len(data) != FLASH_SIZE:
        raise FlashError(f"The backup is {len(data):,} bytes, not the {FLASH_SIZE:,} a NanoVNA-H backup "
                         "has. Nothing was changed.")
    return data


_VERSION = re.compile(rb"Version: ([0-9][0-9.]{0,15})")
_BUILT = re.compile(rb"Build Time: ([A-Z][a-z]{2}) +([0-9]{1,2}) ([0-9]{4}) - ([0-9]{2}:[0-9]{2})")
_SAVED = re.compile(r"nanovna-h-backup-([0-9]{4})-([0-9]{2})-([0-9]{2})-([0-9]{2})([0-9]{2})[0-9]{2}\.bin")
_MONTHS = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()


def describe_backup(data: bytes, name: str) -> str:
    """What putting this backup back means, from the firmware's own text in it and the date in its name
    (user 2026-12-16: 55 backups named by date, and the factory one got restored by mistake)."""
    program = data[:PROGRAM_SIZE]
    if b"Matchet" in program:
        firmware = "Matchet"
    elif b"Copyright NanoVNA.com" in program:
        firmware = "the original NanoVNA.com firmware"
    elif b"@DiSlord" in program:
        firmware = "NanoVNA-D"
    else:
        firmware = "firmware Matchet can't name"
    if version := _VERSION.search(program):
        firmware += " " + version[1].decode("ascii")
    if built := _BUILT.search(program):
        month, day, year, time_of_day = (part.decode("ascii") for part in built.groups())
        firmware += f", built {month} {int(day)} {year} {time_of_day}"
    saved = f", saved {saved_on(name)}," if saved_on(name) else ""
    return (f"This backup{saved} holds {firmware}. Its calibrations and settings replace the ones on the "
            "NanoVNA now, which is backed up first.")


def saved_on(name: str) -> str:
    """When a backup was saved, from its name ("Dec 16 2026 at 10:54"), or "" for a name not the flasher's."""
    when = _SAVED.fullmatch(name)
    if not when or not 1 <= int(when[2]) <= 12:
        return ""
    year, month, day, hour, minute = when.groups()
    return f"{_MONTHS[int(month) - 1]} {int(day)} {year} at {hour}:{minute}"


def newer_backup(name: str, folder) -> str | None:
    """The newest backup in `folder` by the time in its name, if it's newer than `name`'s; else None.
    (The macOS dialog sorts by name, so the oldest is at the top, where the newest is looked for.)"""
    if not saved_on(name):
        return None
    try:
        names = [p.name for p in Path(folder).iterdir() if saved_on(p.name)]
    except OSError:
        return None
    newest = max(names, default=name)  # the names hold the time, year first: the largest is the newest
    return newest if newest > name else None


class Flasher:
    """Installs, backs up and restores through `dfu`: anything with memory_layout(), read(address,
    length), erase_page(address), write(address, data) and leave(). There's deliberately nothing for
    option bytes or a whole-chip erase (criterion 6)."""

    def __init__(self, dfu, now=datetime.now, step=None):
        self.dfu = dfu
        self.now = now
        self.step = step or (lambda text: None)  # told each stage as it starts (the app shows it)

    def _check_device(self) -> None:
        """Go on only with the F072's 128 KB of flash at 0x08000000 (criterion 2)."""
        try:
            layout = self.dfu.memory_layout()
        except DfuError as e:
            raise FlashError(f"Couldn't reach the NanoVNA ({e}). Nothing was changed: check the cable, "
                             "put it in DFU mode and try again.") from e
        if flash_size(layout) != FLASH_SIZE:
            raise FlashError("This isn't a NanoVNA-H in DFU mode (its memory doesn't match). Nothing was "
                             "changed.")

    def backup(self, backup_dir) -> Path:
        """Save all 128 KB (program, settings, calibration) with its SHA-256 beside it (criterion 3)."""
        self.step("Backing up the NanoVNA…")
        self._check_device()
        try:
            data = self.dfu.read(FLASH_START, FLASH_SIZE)
        except DfuError as e:
            raise FlashError(f"Couldn't back up the NanoVNA ({e}). Nothing was changed: check the cable "
                             "and try again.") from e
        if len(data) != FLASH_SIZE:
            raise FlashError(f"The backup came back {len(data):,} bytes, not {FLASH_SIZE:,}. Nothing was "
                             "changed: try again.")
        try:
            Path(backup_dir).mkdir(parents=True, exist_ok=True)
            path = self._new_backup_file(Path(backup_dir), data)
            Path(f"{path}.sha256").write_text(f"{hashlib.sha256(data).hexdigest()}  {path.name}\n")
        except OSError as e:
            raise FlashError(f"Couldn't save the backup in {backup_dir} ({e.strerror}). Nothing was "
                             "changed: pick another folder.") from e
        return path

    def _new_backup_file(self, folder: Path, data: bytes) -> Path:
        """Write `data` to a new file, never over an older backup (it may hold the only stock copy)."""
        stem = f"nanovna-h-backup-{self.now():%Y-%m-%d-%H%M%S}"
        for n in range(1, 100):
            path = folder / (f"{stem}.bin" if n == 1 else f"{stem}-{n}.bin")
            try:
                with open(path, "xb") as f:   # "x": fails if the file exists
                    f.write(data)
                return path
            except FileExistsError:
                continue
        raise FlashError(f"Too many backups named {stem} in {folder}. Nothing was changed.")

    def install(self, firmware: bytes, backup_dir, expected_sha256: str | None = None) -> Path:
        check_firmware(firmware, expected_sha256)   # before any USB traffic
        backup = self.backup(backup_dir)
        try:
            self._write_flash(firmware, "the new firmware")
        except FlashError as error:
            error.backup = backup   # so the message can say where it is (criterion 8)
            raise
        return backup

    def restore(self, backup_file, backup_dir) -> Path:
        """Put back a backup the flasher saved: all 128 KB, settings and calibration too (criterion 9)."""
        data = check_backup(backup_file)
        before = self.backup(backup_dir)   # what's on the NanoVNA now may hold a newer calibration
        try:
            self._write_flash(data, "the backup")
        except FlashError as error:
            error.backup = before
            raise
        return before

    def _write_flash(self, data: bytes, what: str) -> None:
        """Erase the pages `data` covers, write it from the start of flash, read it back, then leave DFU."""
        try:
            self.step(f"Writing {what}…")
            for page in range(FLASH_START, FLASH_START + len(data), PAGE_SIZE):
                self.dfu.erase_page(page)
            self.dfu.write(FLASH_START, data)
            self.step("Checking what was written…")
            written = self.dfu.read(FLASH_START, len(data))
        except DfuError as e:   # unplugged or switched off partway (criterion 8)
            raise FlashError(f"{_FAILED} ({e})") from e
        except KeyboardInterrupt:   # Ctrl-C partway: the same state as unplugging
            raise FlashError(f"Stopped partway. {_FAILED}") from None
        if written != data:   # criterion 7
            raise FlashError(_FAILED)
        self.step("Restarting the NanoVNA…")
        self.dfu.leave()


def running_now(connect, pause=time.sleep, tries=5) -> str:
    """Criterion 10: once out of DFU mode the NanoVNA restarts and comes back as a serial port, which
    takes a moment: ask it for its version."""
    for attempt in range(tries):
        try:
            nano = connect(None)
            try:
                return f"Now running firmware {nano.ask('version')[0]}."
            finally:
                nano.close()
        except DeviceError:
            if attempt < tries - 1:
                pause(1)
    return "The NanoVNA didn't come back over USB: switch it off and on, then check its version."
