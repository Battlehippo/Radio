# Plan: the next phase (prove it, then UX, then features)

Status: order chosen by the user 2026-12-16: phase 1, then 2, then 3. Items marked **(my call)** are mine,
open to veto; **(user)** is still to decide.

## Why this order

Much of Matchet was built against simulators and judgement thresholds and has never met the real unit:
the calibration wizard's raw checks (25%/60%/5%), the choke and through-loss ratings, the 2:1 bandwidth,
an install from the Firmware tab, NanoVNA-Saver against Matchet's firmware, the balun tests, a cable of
known length. Each new feature adds to that pile, so it gets cleared first. The handheld has 2,476 bytes
of flash left (fork 909d73d), so handheld features wait on room.

## Phase 1: prove it on hardware, then release 0.1.0

### 1a. Hardware check script

Status 2026-12-16: criteria 1, 3, 4, 5 built and passing on the unit (fork 8a8b682 plus the simulator's
new `home-full-N` shots); criterion 2 waits for the bench session (a 50 ohm load on PORT 1). Built narrower than
criterion 3 says **(my call)**: the walk covers only screens that show things (Home, Settings, the Bands list),
never a button that sweeps, calibrates, saves or enters DFU, and it checks each screen before tapping on it
(a tap that missed on Settings would start touch calibration). Comparison is pixel-exact, battery ignored.

Extends `tests/test_hardware.py` (still skipped unless `MATCHET_HARDWARE=1`, still asks for the NanoVNA
by USB ID) and adds `tests/test_hardware_screens.py`.

1. **Commands:** every command the app sends answers on Matchet's firmware (version, info, sweep, scan,
   frequencies, data, cal status), and the sweep settings are put back after a scan (existing tests,
   run against Matchet's build as well as stock).
2. **Calibration applies:** with a 50 ohm load on PORT 1 after a calibration made on the unit, a scan
   reads SWR under 1.1 across the calibrated range **(my call: 1.1 is loose on purpose; the measured
   value gets recorded and the limit tightened to it)**.
3. **Screens:** `capture` reads each handheld screen reached by `touch`/`release` and compares it with the
   simulator's picture of the same state: same text, positions within 1 px. Differences are written as
   images to `output/hardware-check/` for a look.
4. **Safety (T1, T2):** `capture`, `touch` and `release` live in the hardware test's own allowlist, never in
   the app's `ALLOWED` (commands.py stays read-and-sweep only). Touch coordinates are whole numbers inside
   the screen; anything else is refused before it's sent. No test sends save, saveconfig, clearconfig,
   power or reset (a test checks the test's allowlist for that).
5. **Unplugged or wrong device:** the script stops with a plain message, not a traceback; a port that isn't
   a NanoVNA is never opened (existing rule, tested again here).

### 1b. Bench session with known references

A written checklist, results recorded in this file, each threshold that proves wrong changed to the
measured value with the date.

| Reference | Expect | Checks |
|---|---|---|
| 50 ohm load | SWR under 1.1, R near 50, X near 0 | calibration, cal wizard "reads like" limits |
| Open, short | each read as itself; swapped standards caught | cal wizard wrong-part detection |
| Kit thru (PORT 1 to PORT 2) | loss near 0 dB | THRU step, through loss direct |
| Coax of known length | length within 2% **(my call)** with the right VF | cable check, distance to fault |
| Two identical transformers back to back | the app's and the handheld's loss agree within 0.1 dB | Loss back to back |
| Resistor on a transformer | rated as the app rates it | Test transformer |
| EFHW on 40 m | the flat SWR seen before | antenna sweep, 2:1 bandwidth |

### 1c. Release checklist for 0.1.0 (not a pre-release)

1. One install from the app's Firmware tab (backup made first, restore tested).
2. DFU from Matchet's Settings > Firmware update; then the DFU steps in flasher.py updated to say whether
   it's safe.
3. Windows hand test of the new beta (find, sweep, Firmware tab).
4. NanoVNA-Saver against Matchet's firmware: connects and sweeps, or the README says it doesn't.
5. Phase 1a passes on the unit; phase 1b's table is filled in.

## Phase 2: UX by task, not by pixel

The 2026-12-15 review (ui-review.md) fixed layout and look. This one follows the jobs.

### 2a. Exploratory session on failure modes

Charter: "break the link and the inputs; see what the user is told." Each bad message becomes a failing
test, then a fix.

- Unplug mid-sweep, mid-Live, mid-calibration, mid-backup (Firmware tab).
- Wrong port picked; port held by another program; two copies of the app.
- No calibration, or one that doesn't cover the sweep.
- .s1p files: empty, wrong columns, huge, non-ASCII name, frequencies out of order (abuse cases).
- Live left running for an hour (memory, the restricted-band notice still shown).

Criterion: every case ends in a message that says what happened and what to do, the app stays usable,
and the NanoVNA's sweep settings are put back.

### 2b. First run: plugged in, now what?

1. With no NanoVNA: one line saying how to connect, not an empty page.
2. With a NanoVNA and no calibration covering the band: a nudge to Calibrate, with a link to the tab; the
   sweep still runs.
3. After the first sweep: the headline readout says what to do next (it already gives the verdict;
   check it for each tab).

First step: check what of this the app already does (not checked yet).

### 2c. The learning layer

1. Each jargon term (SWR, return loss, impedance, R + jX, velocity factor, S11, S21, balun, choke) gets a
   plain definition the first time it shows on a page, in the app and the README.
2. **Same words on both:** a test compares the handheld's strings (shared with the app where both show
   the same thing: verdicts, shorten/lengthen, ratings) so they can't drift.

### 2d. Accessibility

1. Every control reachable and usable by keyboard only (page test with Playwright's keyboard).
2. Charts have a text alternative (the headline and the band table already say it; the SVGs get a title).
3. SWR colors checked for colorblindness and contrast (WCAG AA, as the 3:1 amber was).

## Phase 3: features

**(user)** Pick when phase 2 is done:

- **Before/after compare** (multiband-and-compare.md part B, deferred 2026-12-06): sweep, trim, sweep
  again, see both. .s1p save and open are built.
- **Trim estimate** on the desktop, like the handheld's Tune: "shorten about X cm" from the antenna's
  length (entered) and the dip, length change about length x (dip / target - 1). Good only near
  resonance; says so.
- **Handheld room first:** measure the firmware's symbols (handheld-ui.md "Making room", step 1) before any
  new handheld feature.

## Housekeeping

- `src/dipstick.egg-info` and `src/smith_talk.egg-info` are leftovers from the old names (noted, not
  deleted).
