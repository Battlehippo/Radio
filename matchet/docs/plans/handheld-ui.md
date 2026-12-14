# Plan: Matchet's handheld screens on the NanoVNA-H

Step 3 of [firmware-and-flasher.md](firmware-and-flasher.md). The firmware is the user's NanoVNA-D fork
(Battlehippo/NanoVNA-D, branch `matchet-1.2.46`, GPL-3.0).

## Decisions (user, 2026-12-14)

- Matchet's own interface, in the spirit of DipStick-H (portrait, ports on top, big readouts, a
  calibration wizard, band presets), not a port of its code. Specific GPL pieces may be reused with credit.
- Screens, in order: calibration wizard, Tune Mode, charts, Antenna Check.
- The unit has an SD card slot. Calibrations (changed 2026-12-14, with the restricted-band rule gone)
  are **ranges in flash**, DipStick-style: HF all bands, VHF/UHF, LoRa 915, airband/marine, or one band,
  in the 5 flash slots; no SD card needed. The flasher's rule (never write the calibration area) holds.
- Presets and notices: `presets.py` and `restricted.py` (see firmware-and-flasher.md, Decisions).
- Space comes from replacing NanoVNA-D's own interface: of a 94.6 KB build, ui.c is 16.6 KB, plot.c
  10.8 KB, measure.c 5.9 KB and vna_browser.c 1.7 KB (GCC 8 build, measured 2026-12-14).

## Foundation: acceptance criteria

1. **Simulator:** the screen code also builds for a PC. A program drives every screen and path with
   simulated jog, touch and measurements, and saves 240 x 320 screenshots. CI runs it and fails if any
   text overlaps other text or runs off the screen; the screenshots are kept as a CI artifact.
2. **Screens from plain data:** each screen is drawn from a data model with no hardware calls, so the
   simulator and the tests drive the same code the NanoVNA runs.
3. **Controls:** jog left/right/press and touch do the same things; every screen works with the jog alone
   (touch can be uncalibrated).
4. **Portrait, ports on top,** with touch mapped to match.
5. **Readable text:** a proportional font from generated bitmaps (Atkinson Hyperlegible, SIL Open Font
   License 1.1, with its notice). Readouts like SWR are large.
6. **Fits:** H.bin stays within the 96 KB program area (CI already fails past it) and CI prints the
   bytes left on every build.
7. **Computer mode kept:** every USB serial command the Matchet app uses still works; a script checks
   them against a real NanoVNA after each install.
8. **Restricted-band notice:** a preset or typed range that touches a 47 CFR 15.205(a) band shows a
   one-line notice and is never refused. The check is one C function generated from `restricted.py`,
   tested on the PC with the same cases (`tests/restricted_cases.json`) as the app's Python check.

## Calibration wizard: acceptance criteria

1. Opens on the range for the band in use; the user can pick another range or preset.
2. One step per screen: an arrow points at PORT 1 (CH0), then OPEN, SHORT, LOAD, each measured when the
   user presses the jog or taps.
3. **Wrong part:** if a step reads like another standard (an OPEN when SHORT was asked for, or nothing
   attached), it says which, and doesn't take the measurement.
4. **Saved and labeled:** the result is saved to a flash slot named for its range; the preset list
   shows which presets a saved calibration covers.
5. **Cancel** at any step leaves the previous calibration as it was.
6. Simulator paths: every step, each wrong-part case, cancel, and saving.

## Seams to test at (confirmed by the user 2026-12-14)

1. **Screen model to pixels** (simulator): what's on screen for a given state; catches layout and text
   overlap; misses real-LCD timing.
2. **Wizard state machine** (PC unit tests): step order, wrong-part detection on recorded open/short/load
   readings, cancel; misses the real measurement.
3. **Restricted-band check** (C on the PC, cases shared with Python): edges, inside, straddling, below
   and above the table; misses nothing the C function does.
4. **Hardware check** (script over serial after install): app commands still answer, a calibration made
   on the unit applies; misses screen look.
