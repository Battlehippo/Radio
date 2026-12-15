# Plan: Matchet firmware for the NanoVNA, and a flasher

Status: direction chosen by the user 2026-12-13; flasher acceptance criteria drafted 2026-12-13, not yet
approved. Items marked **(my call)** are mine, open to veto; **(verify)** is not yet checked against the
device or the source.

## Why

HamRadioDude's DipStick firmware (GPL-3.0, built on DiSlord's NanoVNA-D) turns a NanoVNA into a
handheld antenna analyzer. Matchet should do the same, do it better, and keep the computer link: with
the NanoVNA plugged in, the app does what the small screen can't.

## Decisions (user, 2026-12-13)

- First target: the 2.8" NanoVNA-H (STM32F072xB, 128 KB flash, as the user's unit reports). H4 later.
- Base: a fork of NanoVNA-D, not of DipStick-H (its port has about 1.4 KB of code space left, per its
  README). Features the computer does better are compiled out to make room.
- The firmware lives in its own folder under GPL-3.0 (it's derived from GPL code). The app stays MIT: the
  two are separate programs that talk over USB.
- The USB serial commands Matchet uses today stay. New ones may be added for the app.
- Presets (changed by the user 2026-12-14; supersedes the 2026-12-13 "no restricted bands" rule): any
  frequency may be swept, in the firmware and the app. Presets are the ham bands (60 m as the
  5330.5-5406.4 kHz band of 97.303(h)(3)), LoRa 915 (Meshtastic/MeshCore), airband, ADS-B, marine VHF,
  NOAA weather, CB, MURS, GMRS/FRS and FM broadcast: `presets.py`, which the firmware's table is
  generated from. A sweep touching a 47 CFR 15.205(a) restricted band gets a notice, never a refusal
  (`restricted.py`, edges included). Off the ham bands the NanoVNA is an unlicensed transmitter
  (Part 15); the user accepted that. Matchet's own automated hardware tests still never sweep into an
  antenna outside the ham bands.

## Steps

1. Flasher: back up, check, install, restore stock (this file's criteria below).
2. Firmware v0: unmodified NanoVNA-D built in CI, flashed and restored with the flasher.
3. Handheld screens: guided calibration, band check with trim advice, SWR at a glance.
4. Computer side: new commands and app features built on them.

## Flasher: acceptance criteria

The STM32's DFU mode (its built-in USB installer, USB ID 0483:df11) lives in ROM and can't be erased, so
a failed install is always recoverable by installing again. The real risks are losing the calibration and
installing the wrong board's file.

1. **Entering DFU:** the flasher tells the user to switch off, hold the jog switch in, switch on and let go
   (the screen goes white). It never sends `reset dfu` (the DipStick-H README says entering DFU from the
   firmware hangs the H) and never needs the serial port. It waits for Enter; `--in-dfu` skips the wait
   when the NanoVNA is already in DFU mode. With no keyboard (stdin not a terminal, as in Claude Code's `!`)
   it stops, says why and points to `--in-dfu` (found 2026-12-13: it had just said "Stopped").
2. **Finding the device:** only USB ID 0483:df11. It reads the DFU memory description and goes on only if
   it shows internal flash at 0x08000000 of 128 KB. The user's unit reports `@Internal Flash  /0x08000000/064*0002Kg` (hand test 2026-12-13). It came up in DFU mode in state dfuERROR (status 0x0A) and refused every command until cleared, so the flasher first clears an error or aborts a half-done transfer, as dfu-util does at start.
   Anything else: "This isn't a NanoVNA-H in DFU mode", nothing written.
3. **Backup first, always:** before any write, the whole 128 KB is read and saved as
   `nanovna-h-backup-<date-time>.bin` with its SHA-256 beside it, in a folder the user can see. If the
   backup fails or comes back the wrong size, nothing is written.
4. **Checking the file:** a file is installed only if all hold, else a clear refusal and nothing written:
   - size above 0 and at most 96 KB, the program area (larger would overwrite the calibration, see 5);
   - its first two words look like an STM32F072 program: stack pointer inside the F072's 16 KB of RAM
     (0x20000000-0x20004000) and reset address inside the file, odd (Thumb code). Verified 2026-12-13 in
     NanoVNA-D's `NANOVNA_STM32_F072/STM32F072xB.ld` (ram0 16k, flash0 96k);
   - it names the H's chip: the text `STM32F072` (the platform `info` prints) is in the file and
     `STM32F303` (the H4's) is not. The stack check alone can't tell them apart: NanoVNA-D v1.2.46's H and
     H4 files both start with stack 0x20000100 (checked 2026-12-13);
   - a Matchet firmware release: its SHA-256 matches the release's SHA256SUMS.txt. A file from elsewhere
     (stock NanoVNA-D, the user's backup) needs the user to confirm its source.
5. **Calibration kept:** the flasher writes only the program area, 0x08000000-0x08017FFF (96 KB), and never
   the last 32 KB, 0x08018000-0x0801FFFF, where NanoVNA-D keeps its settings (2 KB) and 5 calibration slots
   (6 KB each). From NanoVNA-D's `hardware.h` (SAVE_CONFIG_ADDR, SAVE_PROP_CONFIG_ADDR) and the F072 linker
   file's flash7, read 2026-12-13 on master; confirmed on the user's unit (1.2.43) 2026-12-13: all 5 slots hold calibrations starting with
   PROPERTIES_MAGIC 0x434f4e54 (sweeps from 1.5, 49, 140, 420 and 890 MHz); the settings page is blank. Flash pages are 2 KB (FLASH_PAGESIZE 0x800).
6. **Never:** option bytes (the chip's protection settings), read-out protection, or a full chip erase.
7. **Write, then verify:** after writing, the flasher reads the area back and compares. A mismatch:
   "Install failed. Your NanoVNA is safe: install again or restore the backup."
8. **Unplugged or interrupted:** a clear message, the same "install again or restore" advice, and the backup
   untouched.
9. **Restore:** one action reinstalls a backup taken by the flasher (whole 128 KB, checked against its
   SHA-256 first).
10. **After:** it leaves DFU so the NanoVNA starts, then reads `version` over serial to show what's running.
11. **Both places:** a `matchet flash` command and an app screen, with the same checks and messages.

## The app's Firmware tab: acceptance criteria (user asked 2026-12-15; approved and built the same day)

Criterion 11's app screen. The same flasher code as `matchet flash` (flasher.py, usb_dfu.py), the same
checks and messages; only the steps around it differ. Items marked **(my call)** are open to veto.

1. **A Firmware tab** beside Antenna, Cable, Balun and Calibrate **(my call)**, with the DFU steps (the same
   text as the command's) and what the flasher does: backup first, the calibrations kept.
2. **Choose file…** opens the window's own dialog (.bin only). Python reads the file (at most 128 KB read)
   and shows its name, size, SHA-256 and the result of every check in criterion 4 **before** anything else
   can happen. A refused file says why and Install stays off.
3. **The file's source:** an optional box for the release's published SHA-256 (as `--sha256`); if filled it
   must match. With it empty, Install needs a tick: "I know where this file came from" **(my call: no
   download of release sums; the app stays offline)**.
4. **The page never names a path.** Python keeps the chosen file and backup between calls; the page only
   says "install the chosen file". A page that isn't Matchet's own gets nothing (as every call).
5. **Install** looks for the NanoVNA in DFU mode (USB 0483:df11 only, never the serial port, never `reset
   dfu`). None found: "No NanoVNA in DFU mode found" with the steps; nothing written.
6. **While it runs:** one step at a time on screen (backing up, writing, checking, restarting), every other
   control off (the one-NanoVNA lock, so no sweep can start), and "Don't unplug the NanoVNA or close
   Matchet". No Stop button: a write can't be stopped safely halfway **(my call)**.
7. **After:** "Installed <file>", the backup's place, and the version the NanoVNA reports over USB.
8. **When it fails:** the command's message, the backup's place, and a **Restore this backup** button.
9. **Backup only** and **Restore a backup…** (any backup the flasher saved, checked against its .sha256).
10. **Windows:** the DFU device may need a WinUSB driver there (unverified, see Open); until checked, the
    tab says so on Windows instead of failing silently.
11. Tests: the API with the fake DFU device and a fake file chooser (every refusal, the source tick, a
    failed write with its backup, restore, no path from the page, a foreign page); the page with the fake
    Python (buttons on and off at each step, the messages). Then one install on the user's NanoVNA.

## Security (OWASP IoT Top 10)

- I4, lack of a secure update mechanism: checks 3-4 and 7 (backup, integrity, read-back), plus the release
  attestations already used for app downloads.
- Input from files and USB is checked before use (sizes, addresses, the DFU description); a bad file or a
  wrong device can't reach a write.

## Tests to write first

A fake DFU device in tests (no hardware): wrong USB ID; a wrong memory description; a backup that fails or
is short; files that are empty, too big, an H4 file, a random file, a release file with a wrong checksum;
a write that reads back different; unplugging mid-write; restore of a backup with a wrong checksum; the
settings area never written; option bytes never touched. Then one run on the user's NanoVNA, only with the
backup taken and checked first.

## Open

- **(my call)** How the flasher talks USB: Python with pyusb and a bundled libusb, so no separate tool to
  install. The alternative is calling `dfu-util`.
- **(verify)** Windows may need a driver (WinUSB) for the DFU device; to check before promising Windows.
