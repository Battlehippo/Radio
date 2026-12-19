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
| 50 ohm load | SWR under 1.02 (was 1.1) | calibration applies; **done 2026-12-16**, below |
| Open, short | each read as itself; swapped standards caught | cal wizard wrong-part detection |
| Kit thru (PORT 1 to PORT 2) | loss within 0.1 dB (user) | THRU step, through loss direct; **done 2026-12-16**, below |
| Coax of known length | length within 2% **(my call)** with the right VF | cable check, distance to fault; **done 2026-12-16** (RG-316), below |
| Two identical transformers back to back | the app's and the handheld's loss agree within 0.1 dB | Loss back to back; **waiting for parts** (a second identical balun, wire to join the outputs), 2026-12-16 |
| Resistor on a transformer | rated as the app rates it | Test transformer; **waiting for parts** (a 47-51 ohm resistor, short leads, across the output), 2026-12-16 |
| EFHW on 40 m | the flat SWR seen before | antenna sweep, 2:1 bandwidth |

#### Results

**Load recheck on the new HF calibration (with thru), 2026-12-16.** Worst SWR 1.00034 (35.4 MHz) over
1.7-56 MHz, as good as the one-port calibration's (1.0002-1.0004); `MATCHET_LOAD=1` passes 3 of 3. It first
failed (SWR 1.036 at 136.7 MHz): the load and thru tests swept the unit's current range, and the cable check
had left that at 1-136.7 MHz, past the calibration. Both now sweep the HF slot's range (BENCH_RANGE).

**Coax, 2026-12-16.** 50 ft of RG-316 (the user's length, connector to connector), far end open, on PORT 1;
the HF calibration with thru (1.7-56 MHz). RG-316 added to the handheld for this (fork 9a9b7b7, VF 0.69).
App (`matchet cable --vf 0.69 --max-length 100ft`, 1-136.7 MHz): 49.1 ft (14.97 m), open; given 50 ft it
works out VF 0.70; one-way loss 0.96 / 1.32 / 1.93 / 2.51 dB at 7 / 14 / 28 / 50 MHz; one echo, the far end.
Handheld (Cable check, RG-316, longest 100 ft): 49.1 ft, 14.97 m, open; loss 0.95 / 1.31 / 1.93 / 2.50 dB.
Pass: 1.8% short, inside 2% but near it. Likely why, unchecked: RG-316 sheets often say 0.695, and the
sweep runs past the calibration's 56 MHz (the NanoVNA reuses its top-end correction there).

**Thru, 2026-12-16.** New HF calibration from the handheld wizard, all four steps (open, short, load, thru
cable PORT 1 to PORT 2), saved to slot 1 (1.7-56 MHz, 101 points; it replaced slot 1's one-port calibration;
status `load Es Er Et cal'ed`). The same cable as the THRU step. Over USB, 3 sweeps: worst through loss
0.0038, 0.0042, 0.0048 dB (a fourth, in the test: 0.007 dB). The handheld's Test balun > Loss direct: 0.01 dB
on every band 160 m to 6 m. Limit 0.1 dB (user): `MATCHET_THRU=1` in test_hardware.py, checked to fail at
0.001 dB. Like the load, this proves the THRU step applies, not that it's accurate.

**50 ohm load, 2026-12-16.** The unit's own one-port calibration (status `load Es Er cal'ed`; 1.5-30 MHz,
101 points), the same load as the calibration's, on PORT 1. Swept as found, then reseated finger-tight three
times. Worst SWR: 1.0004, 1.0002, 1.00040 (1.500 MHz), 1.00026 (2.070 MHz); return loss 73.9 dB or better;
R 49.98-50.01 ohms, X within 0.01. Limit set to SWR 1.02 (return loss 40 dB, about 50 times the worst;
user agreed): `MATCHET_LOAD=1` in test_hardware.py. This proves the calibration applies, not that it's
accurate: it was taught this load is 50 ohms. Accuracy comes from references the calibration never saw
(coax of known length, resistor). The calibration wizard's "reads like" limits still need wrong standards
on purpose (open as load, and so on).

**Calibration wizard, wrong parts on purpose, 2026-12-16** (40m only, cancelled at step 3: nothing saved;
slot 1 came back). Raw (uncalibrated) readings on this unit: load |0.0038|, open 0.652 at -1.5 deg.

| Step | Part on PORT 1 | Wizard | Right? |
|---|---|---|---|
| 1 OPEN | LOAD | accepted | no: step 1 checks nothing (cal_check.c: "nothing to compare with") |
| 2 SHORT | OPEN | accepted | no: compared with step 1's "open", really the load |
| 3 LOAD | SHORT, loose (read as an open) | "reads like a SHORT" | caught, wrong name, same cause |

A loose SHORT (center pin not seated) reads as an open with about 3.3 pF (11.6 k ohms at 1.5 MHz, 221 - j1642
at 30 MHz with slot 1); screwed on fully, 0.05 ohms. Fixes proposed, not built: step 1 refuses a raw reading
under 0.2 ("reads like a LOAD"; 50x the load, 1/3 the open, one unit only: unverified on others); step 2
refuses one under half the open's (a load at step 2 is accepted today by reading the code; not tried on the
unit); the wrong-part message adds "screw it on fully".

**Built instead (fork 863f3ae), scale-free:** at step 2, an "open" under 30% of the short's reflection means
step 1 had a LOAD: back to step 1, "Step 1 read like a LOAD". **On the unit, 2026-12-16 (6c2c72a, HF):**
LOAD at step 1, SHORT at step 2: back to Step 1 of 4, with "Step 1 read like a LOAD" on screen (read by the
user; amber, so the screen check's `capture rle` can't see it); Cancel kept slot 1 (load Es Er cal'ed,
1.5-30 MHz). Not tried on the unit: a load at step 2, the second line of the message.

**Freeze, 2026-12-16:** after cancelling the wizard, the third USB scan (1.5-30 MHz, 101 points, OPEN on
PORT 1) never finished: the screen froze on the 40m detail screen and USB stopped answering; a power cycle
brought it back with slot 1. Not yet reproduced; to diagnose.

**Diagnosed in part, 2026-12-16 (NanoVNA-D's, not Matchet's):** the USB command `capture` (the full
153,600-byte screen) locks the NanoVNA up within 1 to 24 tries: the transfer stops partway, USB goes silent
and the jog does nothing; unplugging the cable doesn't bring it back (it isn't even seen as a USB device),
only a power cycle does. Stock NanoVNA-D 1.2.46, built from the same source, does the same (try 24). Still
locked up with each change: capture on the sweep thread only (no `CMD_RUN_IN_UI`), 2 s between captures,
64-byte writes, 1-row screen reads. Never locked up: `capture rle` x200 (reads the whole screen the same
way, sends a few bytes a row), `data 0` + `frequencies` x700 (about 2.6 MB of text). Left: the USB code
(ChibiOS/NanoVNA-D) under a long, fast binary send; finding it needs a debugger (ST-Link on SWD). No PC
test can reach it; the repro is a script (repeat `capture` from Home, fails within about 30 s). The
morning's freeze was during a `scan`, not a capture: same lockup or not, unknown. The Matchet app never
sends `capture`; NanoVNA-Saver's screenshot does. `capture rle` can't replace it in the screen test: it
keeps only NanoVNA-D's 32 palette colors, and 23 of Matchet's 25 aren't among them.

### 1c. Release checklist for 0.1.0 (not a pre-release)

1. One install from the app's Firmware tab (backup made first, restore tested).
   **Hand test 2026-12-16 (user, macOS):** beta.24's release firmware installed from the tab, backup first.
   Found and fixed: where to get the SHA-256 (now read from SHA256SUMS.txt beside the file); Restore opened
   in the last folder, and the firmware was picked as a backup (now opens in the backups folder, and a
   non-backup says where they are). Restore wrote correctly, but the wrong backups were picked: 55 named only
   by date, and a restore rolls back calibration and settings too, unannounced (a Dec 13 factory backup,
   then an older CI build); `matchet flash --restore` put 094155 back. While in DFU the window's status says
   "No NanoVNA found", while the tab finds it. Both fixed (Radio 2b33133: Restore says what a backup holds
   and asks; the tab's status expects DFU mode); the user checked the screens, nothing installed.
   **Rerun 2026-12-16 10:53-10:55:** install of beta.24 and two restores through the tab, all written
   correctly; the restores picked the oldest backups again ("the latest" at the top of the macOS dialog,
   which sorts by name). Fixed (f3cd6ae): the confirmation says when a backup isn't the newest, and names
   it. `matchet flash --restore` put 105305 back. Seeing that warning in the app: **waived 2026-12-16
   (user)**, not critical for 0.1.0 (its wording is pinned by tests).
2. DFU from Matchet's Settings > Firmware update; then the DFU steps in flasher.py updated to say whether
   it's safe. **Passed 2026-12-16 (user):** asks first, white screen, Backup only read it, back to Home;
   and every DFU trip of the rerun above. flasher.py's DFU_STEPS already give it for Matchet's firmware.
3. Windows hand test of the new beta (find, sweep, Firmware tab). **Waived 2026-12-16 (user):** Windows can
   ship without a hand test; CI builds it, opens its window and runs its self-test.
4. NanoVNA-Saver against Matchet's firmware: connects and sweeps, or the README says it doesn't.
   **Passed 2026-12-16 (user, macOS):** NanoVNA-Saver 0.7.3 (source of its v0.7.3 tag; no Mac build)
   connected and swept 1.7-56 MHz with the 50 ohm load: Smith dot in the center. It names the unit
   "NanoVNA" ("Board: NanoVNA" in info, as stock NanoVNA-D on this unit). Its Screenshot wasn't pressed:
   it sends the raw `capture` that locks up the NanoVNA (upstream, see upstream-capture-hang.md).
5. Phase 1a passes on the unit; phase 1b's table is filled in.
   **2026-12-16 (user):** 0.1.0 ships without the EFHW row (antenna not at hand) and the balun rows (parts
   not arrived); they're measurements, not features, and are added in a later release.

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

**2026-12-16, the cases that need no hands (with the fake NanoVNA):**
- Unplugged mid-sweep, cable, bands, install, capture: already tested. Added: calibration (says it's
  unfinished, asks for the same step again) and the three balun checks. Found and fixed: every scan's unplug
  message said "disconnected" twice ("Couldn't put the NanoVNA's sweep back (The NanoVNA disconnected…)");
  now once, then "if it stayed on, set it by hand: …".
- Port held by another program: already tested; the message now names NanoVNA-Saver first (it works with
  Matchet's firmware, so it's the likely one).
- .s1p files: already tested (24 refused cases, too big, too many points). Found and fixed: a file's name is
  shown in the report, and a name may hold a line break (forging a line of its own) or a right-to-left
  override (showing reversed): both, and other control characters, now show as "?", opening and saving.
- Live: an error stops it and says why (already tested).
- **Still needs the unit and you:** a real unplug mid-Live and mid-calibration in the app; two copies of the
  app at once; Live left an hour; the Live lockup (the nonstop "NanoVNA Shell" stream).

**2026-12-17, with the unit (fw a868e0f, slot 1 HF with thru), app on macOS:**
- Unplug mid-Live (between passes, it seems): Live stopped and said "No NanoVNA found…"; replugged, Live
  ran again without a restart. Fixed (test-first): the error now starts "Live stopped:" (the button turning
  back was easy to miss), and the app's not-found message no longer lists the Mac's own serial ports
  (debug-console, wlan-debug, Bluetooth-Incoming-Port: the list is for the command's --port).
- Unplug mid-calibration (before step 2, unit on its battery): "disconnected … calibration is unfinished: try
  this step again…"; replugged, step 2 went on to the load. Right, because the unit kept step 1. Read
  with `cal` afterward: the unit held `open short`, uncalibrated, with no sign of it on the handheld's Home
  (not fixed: a handheld change; flash is tight).
- Found reading the code: switched off and on between steps, the unit forgets them and reloads slot 1, and
  NanoVNA-D's `cal done` accepts what's left without a word (main.c cal_done), so the wizard would have
  finished a calibration of new and old parts. Fixed (test-first): before each step after the open, `cal`
  alone; missing steps or "cal'ed" means "The NanoVNA no longer holds this calibration's earlier steps … Start
  again with the open standard." and the page goes back to step 1. **On the unit:** cable out, switched off
  and on, cable in, Measure load: refused, back to step 1, unit on slot 1 (`load Es Er Et cal'ed`, 1.7-56 MHz).
- The switch resets the unit with the USB cable plugged in too (a 7-7.3 MHz sweep came back 1.7-56 MHz), so
  "switch the NanoVNA off and on" stays. Unexplained: one earlier try kept step 1 through an off and on
  (`open short` at 7-7.3 MHz afterward); probably the order of presses, not checked.
- Unplug mid-Live pass: "Live stopped: Couldn't put the NanoVNA's sweep back (The NanoVNA disconnected …);
  set it by hand: 1.7 to 56 MHz, 101 points": the put-back's form, so the scan had finished (or failed in a
  way not taken for an unplug; not told apart). Fixed (test-first): a disconnect at the put-back now reads
  like one mid-scan: "The NanoVNA disconnected …" first and once, then "Its sweep wasn't put back: if it
  stayed on, set it by hand: …". Not seen on the unit again (the moment is too narrow to aim at).
- Two copies of the app: Live in one, Sweep in the other: both ran, nothing said (each opens the port only
  for a sweep, under an exclusive lock, so they took turns). With the port held by a script for 45 s, Sweep
  said "Another program is using the NanoVNA (/dev/cu.usbmodem4001). Close it (NanoVNA-Saver, another
  Matchet window or the matchet command) and try again." Pass.
- Live for an hour (Airband, 50 ohm load on PORT 1): stopped after about 14 min with "Live stopped: The
  NanoVNA keeps sending without stopping (its shell seems stuck); switch it off and on, then try again."
  **The Live lockup, caught live:** with nothing sent, the unit streamed about 450 KB/s, an exact 25-byte
  repeat of `\r\nNanoVNA Shell\r\n` `ch> ` `ch> `: one turn of main()'s shell loop (main.c 3483-3504: banner,
  prompt, read fails, prompt, read fails, "not connected", again), about 18,000 turns a second, so its
  200 ms and 1 s sleeps aren't happening. The screen and touch/jog kept working (the UI side was fine).
  NanoVNA-D's (seen on the factory firmware 2026-11-16 too); needs a debugger (ST-Link on SWD) like the
  capture lockup. Matchet's handling is right (stops, says switch off and on).
- **Memory, same run:** the app's Python side flat (about 131 MB); its web view grew about 7 MB a minute
  (44 to 144 MB in 14 min of Live) and dropped a little when Live stopped. **Found, not fixed (user,
  2026-12-17).** With the fake NanoVNA in the real window: the page's element count flat (475); growth even
  with the page's drawing off; a fake Live of 30 min went 38 to 429 MB without leveling. Straight through
  WKWebView, 40,000 runs each: the same script +8 MB; a different script each time +111 MB (about 2.8 KB
  each, never freed); the same script eval'ing a different string +7 MB; callAsyncJavaScript with a fixed
  body and the script as data +5 MB. pywebview hands every answer over as a new script, so a patch sent
  them through callAsyncJavaScript: pywebview's script shape went from +153 MB to +15 MB, but through the
  whole bridge the patched app grew more (126-172 MB per 20,000 calls, against 31-117 unpatched), cause
  unknown. Dropped (copy in the session's scratchpad only). Kept: README Known limits (about 7 MB a minute
  of Live on a Mac; quitting frees it) and a canary window test (tests/window_leak_probe.py; fails when the
  growth is gone, so the README line can go). Windows and Linux not measured. A report to pywebview: not
  sent (user's call).

### 2b. First run: plugged in, now what?

1. With no NanoVNA: one line saying how to connect, not an empty page.
2. With a NanoVNA and no calibration covering the band: a nudge to Calibrate, with a link to the tab; the
   sweep still runs.
3. After the first sweep: the headline readout says what to do next (it already gives the verdict;
   check it for each tab).

**2026-12-16:** 1 and 2 built earlier the same day (Getting started; the calibration warning with
Calibrate). 3 checked on every tab with good and bad results: the Antenna tab says what to do (trim, or
none); the cable check gives its length. Gaps: a weak or fair
choke, a transformer above 2:1 everywhere, and any through loss (numbers only, no verdict) didn't say what to
do next. **Fixed the same day** (wording agreed with the user, test-first): a fair or weak choke says to add
turns or use a ferrite mix made for those bands (Palomar, RFI Tips, Tricks & Techniques); a transformer
above 2:1 lists what to check before the windings (the resistor for the ratio, Ratio, the connections; no
compensation-capacitor advice, the sources disagree); through loss gives the worst band in watts at a
typical 100 W (no source gives a limit in dB). 2b done.

### 2c. The learning layer

**Check yourself removed (user, 2026-12-16):** the questions under each result, their setting and their
module. Old settings files with "quiz" and "quiz_open" still load; the keys drop at the next save.

**Done 2026-12-16:** (1) glossary.py holds each term's plain meaning; the README's "The words" (near the
top, before the terms are used in detail) and each tab's folded "Words used here" (filled from Python) say it
word for word; a page test, with the real reports, checks every term a tab shows is in its box (mutation
checked). (2) test_same_words.py reads the handheld's C source (in CI the fork at firmware-commit.txt) and
checks the choke's limits and words and Shorten/Lengthen match; a changed copy goes red, and CI fails
rather than skips without it.

1. Each jargon term (SWR, return loss, impedance, R + jX, velocity factor, S11, S21, balun, choke) gets a
   plain definition the first time it shows on a page, in the app and the README.
2. **Same words on both:** a test compares the handheld's strings (shared with the app where both show
   the same thing: verdicts, shorten/lengthen, ratings) so they can't drift.

### 2d. Accessibility

1. Every control reachable and usable by keyboard only (page test with Playwright's keyboard).
2. Charts have a text alternative (the headline and the band table already say it; the SVGs get a title).
3. SWR colors checked for colorblindness and contrast (WCAG AA, as the 3:1 amber was).

Done 2026-12-16 (tests/test_page_a11y.py, test_plots.py, test_contrast.py):
1. Tab reaches every control on every tab with a focus outline, in Chromium (Windows' window) and WebKit with
   Option-Tab (macOS's own rule: plain Tab moves between text fields only, unless System Settings > Keyboard
   > Keyboard navigation is on). Already true; now pinned (two mutations go red).
2. Each chart is one picture (role="img") whose <title> says its answer: "40m: SWR from 7.000 to 7.300 MHz,
   lowest 1.0 at 7.150 MHz"; the Smith and echo charts likewise.
3. WCAG 2.2 contrast in light, dark and the saved plots: text 4.5:1, lines and dots 3:1. Only the saved
   plots' Smith circles failed (#999, 2.85:1; now #888, 3.5:1). Color is never the only cue: labeled lines,
   one dot, and the report writes the 2:1 and 3:1 ranges the shading shows.

## Phase 3: features

**(user 2026-12-17)** Phase 3 became cleanup first; the features below wait for later.

**Done 2026-12-17, cleanup (0.1.2):** a task walk-through (every tab, light and dark, simulated NanoVNA)
found 9 things, all fixed test-first: report text flows as paragraphs in the app (the CLI's lines unchanged)
with table rows kept in columns; several bands fold each band's section under its headline, charts in a
grid; the calibration warning one line with "Why?" folded; band boxes never part from their names; the
NanoVNA screen box only on the Antenna tab; Smith labels haloed; bandwidths over 1 MHz in MHz; the
calibration step large in the result column.

**Done 2026-12-17, a command line's look (user):** the app always dark (no light mode), monospace
(Menlo, Consolas, DejaVu Sans Mono), neon green #39ff14 for what you press, what's chosen and the trace,
cyan for "good", amber 3:1, red best match; every color WCAG AA on both backgrounds (test_contrast.py).
Saved chart files stay on white with their old colors (neon green can't be read on white). The handheld:
selection neon green with black text, buttons dark green, charts cyan (no blue); Home's title says
"Matchet 0.1.2" (the release passes MATCHET_VERSION; other builds "dev"). A band's Calibrate calibrates its own sweep, into a slot you choose (each shown with what it holds); the wide ranges are in Settings. Fork 3035860, built for the
unit 2026-12-17.

Pick when phase 2 is done:

- **Before/after compare** (multiband-and-compare.md part B, deferred 2026-12-06): sweep, trim, sweep
  again, see both. .s1p save and open are built.
  **Built 2026-12-17, test-first, not yet tried on an antenna:** compare.py (the move, best SWR and 2:1 width
  before and now, over the shared range); the reference dashed on both charts with a key; `matchet BAND
  --compare FILE` (checked before connecting); every command-line band sweep also saves its `.s1p`; the app's
  Keep as reference and Clear reference (memory only; another band's sweep drops it; works during Live).
  Choices made while building (my call): a move of one step or less is "no measurable change" (the best point
  moving to its neighbor is within what the sweep can tell). The file is read with the same checks as Open
  file (touchstone.py: RI, MA and dB, up to 1 MB and 10,001 points, which NanoVNA-Saver's files need), not
  the stricter list in part B's criteria 6 and 7 (RI only, 256 KB, 1,001 points), so one file reader serves
  both. Left: sweep, trim and sweep again on a real antenna.
- **Trim estimate** on the desktop, like the handheld's Tune: "shorten about X cm" from the antenna's
  length (entered) and the dip, length change about length x (dip / target - 1). Good only near
  resonance; says so.
  **Found already built (checked 2026-12-17):** report.py `_trim` and `_how_much` turn the "Antenna length"
  field (or a rule-of-thumb length by antenna type) into inches and cm, per end on a dipole, "at least" at a
  band edge, and none for a fixed antenna, a flat SWR or an end-fed's higher band; tested in test_report.py.
- **Handheld room first:** measure the firmware's symbols (handheld-ui.md "Making room", step 1) before any
  new handheld feature.
  **Measured 2026-12-17** (fork 3035860, version 0.1.2, the build on the unit; from H.map and `nm --size-sort`):
  89,168 of 98,304 bytes, **9,136 left**. By file: screens.c about 25.2 KB (chart_view alone 3.4 KB,
  draw_chart_view 1.5 KB, draw_transformer_view 1.7 KB, the cable and echo views 1 KB each), NanoVNA-D's
  main.c 11.5 KB (sweep and USB commands), controls.c 5.4 KB, the two fonts 4.1 and 4.0 KB, cable.c 2.9 KB,
  input.c 2.7 KB, vna_math 2.6 KB, the printf 2.3 KB, software floating point about 3 KB (the STM32F072 has
  no FPU, so it can't go). Nothing unused: the linker drops unused functions, and tune.c is the Chart's
  maths. Biggest places to save if a feature needs room: chart_view's 3.4 KB, then the big font (kept,
  user 2026-12-16).

## Making room (user, 2026-12-16, pulled ahead of phase 3)

Done, test-first where behavior changed (fork, uncommitted at writing): Tune removed (the band's Chart shows
all it did, plus the graph); one Chart button on Home and on a band (its switch gives Smith; reverses the
2026-12-15 choice of separate buttons); one set of text helpers (ui/text.c, four copies before; all 958
simulator screens byte-identical after). USB commands left out of the Matchet build: NanoVNA-D's screen
setup (trace, marker, edelay, s21offset, measure, refresh, transform, smooth, color, threshold), touchcal and
touchtest, time, dump, usart, usart_cfg, scan_bin, config. Kept: everything the app, NanoVNA-Saver 0.7.3
(read from its source: info, help, version, sweep, resume, scan, frequencies, data, cal, bandwidth,
capture), the hardware check and the flasher send; power, freq, offset, tcxo, vbat_offset; and save,
recall, saveconfig, clearconfig (user: keep). Kept the big font (digits only). Savings: from CI.

## Later: the handheld's memory (noted 2026-12-19, not started)

**(user 2026-12-19)** A future phase; nothing built yet. Measured on fork 3e43d82 (the 0.2.1 firmware),
built locally with the fork's `.toolchain` (same size as CI, 93,240 bytes):

- Flash: 93,240 of 98,304 bytes, **5,064 left**. RAM: 16,176 of 16,384 bytes assigned when built; the
  other 208 are an unused heap (`CH_CFG_USE_HEAP` is FALSE). Matchet's own RAM is about 2.3 KB; the rest
  is NanoVNA-D's (calibration 4.2 KB, LCD buffer 4 KB, measurements 1.6 KB, sweep thread stack 1 KB).

1. **Measure the stack first.** Matchet's screens run in the sweep thread (`waThread1`, 1,024 bytes).
   Largest frames from `-fstack-usage`: `chart_view` 312, `controls_event`, `text_fitted` and `sweep` 152,
   `ui_process` 112, several nested in one chain. Never measured with Matchet's screens (NanoVNA-D's note
   in main.c: main thread 472 of 512 with its own screens). `CH_DBG_ENABLE_STACK_CHECK` halts the chip on
   an overflow, which looks like the unreproduced freeze of 2026-12-16 (a guess, unverified). How: a test
   build with `ENABLE_THREADS_COMMAND` (main.c:66; stacks are pre-filled, so `threads` shows the deepest
   use), visit every screen, read what's left. The 208 spare bytes could grow a stack that's short.
2. **`-Os` on Matchet's own files only**, about 5,858 bytes back (per object file, before the linker drops
   unused code, so approximate). `-Os` on everything saves 9,144 bytes but may slow NanoVNA-D's
   timing-sensitive sweep and DSP code, so it stays `-O2`. `-Os` changes stack frames: measure the stack
   again after.

Tried and ruled out: no `-falign-functions=16` (0 bytes saved); the fonts (big font kept, user
2026-12-16); `printf` and software floating point (no FPU).

## Housekeeping

- `src/dipstick.egg-info` and `src/smith_talk.egg-info` (leftovers from the old names): removed
  2026-12-16 with the 0.1.1 cleanup.
