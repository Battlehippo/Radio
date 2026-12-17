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
- Calibration ranges (user, 2026-12-14), one per slot: HF 1.7-56 MHz, VHF 78-232 MHz, UHF 410-482 MHz,
  LoRa/33cm 874-956 MHz, and one band (the preset's own sweep). Split from the first idea (VHF/UHF
  together, airband/marine on their own) so each range keeps its 101 points dense: 2m gets about 7.
  ADS-B and 23cm use the one-band slot.
- **Which range and slot (user 2026-12-17):** a band's Calibrate always calibrates that band's own sweep,
  and first asks which slot to save it in: each slot with what it holds ("Slot 3: 140-150 MHz", "Slot 2:
  empty"), the one offered being the slot that already holds this band's, else the first empty, else slot 5.
  The four wide ranges are in Settings > Calibrate a range, each saved in its own slot; Cancel or done there
  returns to Settings.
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

### On the NanoVNA (user 2026-12-15: "wire up calibration"; before the choke and through-loss tests)

The screens above were built and tested on the PC; the firmware never gave them their functions, so
Calibrate was hidden on the unit. Now:

7. **Measuring** a step sweeps the range in 101 points with NanoVNA-D's own `cal_collect` (what its menus
   and the `cal` command use). OPEN starts a new calibration (`cal reset`); the sweeping stops while the
   wizard is open.
8. **Wrong part, from raw readings:** raw (uncalibrated) readings aren't on a known scale, so the checks
   compare the standards with each other, not with fixed numbers (judgement, checked on the unit):
   - SHORT: if it's within 25% of the OPEN's own size of the OPEN, "reads like an OPEN".
   - LOAD: an ideal load reads halfway between OPEN and SHORT; if it's further from halfway than 60% of
     half their distance, it reads like whichever of the two it's nearer.
   - THRU: if what arrives at PORT 2 is under 5% of the OPEN/SHORT half-distance, "nothing arrives at
     PORT 2". OPEN itself has nothing to compare with: taken as it reads.
   A swapped OPEN and SHORT can't be told apart this way.
9. **THRU, optional, step 4:** after LOAD, "Step 4 of 4, optional": a short cable from PORT 1 to PORT 2,
   "for port 2 tests", with Measure, Skip and Cancel. Skip saves without it; a THRU that wasn't taken
   (nothing arrived) is never used.
10. **Saving** works out the calibration (NanoVNA-D's `cal_done`) and saves it to the range's slot
    (`caldata_save`: the calibration area only, never the program or settings). Before measuring, the
    range screen says what that slot holds now ("Slot 2 now: 1.8-30 MHz" or "Slot 2 is empty"), since saving
    replaces it.
11. **Cancel** loads back the slot that was in use. If the calibration in use wasn't from a slot (made
    over USB and not saved), it can't be brought back; the step screen says so before the first Measure.
    With no slot to go back to, there's no calibration until a sweep picks one (criterion 12).
12. **Sweeps use the best calibration:** an unsaved one stays while it covers the sweep (made over USB,
    or just now); otherwise the saved slot whose calibration covers the sweep, the narrowest if several
    do; with none, the one in use stays. A slot saved without a calibration doesn't count.
14. **A save is read back:** the slot's flash is compared with what was meant to be written (NanoVNA-D
    doesn't check); a difference says "Not saved" and puts the previous calibration back.
13. The step and done screens fit (simulator), and their updates don't flash (redraw test).

## Tune Mode: acceptance criteria (user chose "both", 2026-12-14)

For trimming an antenna: the preset's band sweeps over and over, each sweep updating the screen.

1. **Opens** from a preset's detail screen (Tune), sweeping the preset's range with the NanoVNA's points.
2. **The dip, big:** the lowest SWR of the sweep in a large bold font (Atkinson Hyperlegible Bold), and
   the frequency it's at.
3. **Which way to trim:** the dip below the band says the antenna is long (shorten it), above says it's
   short (lengthen it), inside says it's in the band. The band is the preset's own edges, not the sweep's
   margins.
4. **A cursor:** the SWR at one frequency, moved a sweep point at a time with the jog (left/right),
   starting at the band's middle. Press, or tapping Back, leaves.
5. **Bad readings** (nothing attached, SWR off the scale, not a number) show "above 10" or "no reading",
   never a wrong number; a sweep that doesn't finish leaves the last good one on the screen.
6. **Restricted band:** one line of notice when the sweep touches one, never a refusal.
7. Simulator paths: dip below, in and above the band; cursor at both ends; bad readings; the notice.

## Charts: acceptance criteria (user chose SWR + Smith, 2026-12-14)

1. **Opens** from a preset's detail screen, sweeping the preset's range over and over, as Tune Mode.
   Each chart has its own button there (user, 2026-12-15): "SWR chart" opens the SWR graph, "Smith chart"
   the Smith chart; the switch on the chart stays. The detail screen's jog order: Back, Tune, SWR chart,
   Smith chart, Calibrate (Calibrate full width on a third row above the charts). Antenna Check's rows
   still open the SWR graph.
2. **SWR graph:** the sweep across, SWR 1 to 5 up (higher clipped at the top), grid lines at SWR 1.5, 2
   and 3 with their labels, and the band's own edges marked.
3. **Smith chart:** the outer circle, the resistance line, the r = 1 circle (50 ohm), and the SWR 2 circle;
   readings outside the circle are drawn on its edge.
4. **A cursor** on either chart, moved a sweep point at a time with the jog, starting mid-band; under the
   chart its frequency, SWR and impedance (R + jX ohm).
5. **Switching and leaving with the jog alone:** press moves the focus from the cursor to the buttons
   (Back, and SWR/Smith to switch), where left/right pick and press acts; touch works on the buttons.
6. **No flashing:** each sweep erases the old trace and draws the new one; nothing clears the screen.
   Tested as Tune Mode is: an update ends up pixel for pixel as a full redraw.
7. **Bad readings:** a point that isn't a number is left out; none at all says "No reading"; a sweep
   that doesn't finish leaves the last good one.
8. **Restricted band:** one line of notice, never a refusal.
9. **Fits the NanoVNA's RAM:** the readings are kept once (complex S11, from which SWR and impedance are
   worked out on the PC-tested side), and Tune Mode and Charts share the memory for what's on the screen.
10. Simulator paths: both charts, cursor at both ends, the focus on each button, bad readings, the notice.
11. **Quick-glance look** (user, 2026-12-14, after a 2 m duck read SWR 8.5 everywhere, a flat line on the
    fixed 1 to 5 scale):
    - The scale's top fits the band's highest SWR: 3, 5, 10 or 25. It goes up at once and down only under
      80% of the next step down, so a reading on a boundary doesn't make it jump.
    - Zones behind the graph: green under 1.5, yellow to 3, red above. Erasing the trace paints the zones
      back.
    - A headline: the best SWR big, in its zone's color, with where it is (to the kHz).
    - The band's edges are labeled under the graph; the trace is 2 px thick; the cursor's frequency is to
      the kHz.
    - The title is the preset's name; a restricted band says "Restricted band" beside it.
12. **Refined on the NanoVNA** (user, 2026-12-14):
    - "Best SWR at 148.254 MHz" is a line of its own above the big value (wide values ran into it).
    - The SWR graph spans the band, its edges at the graph's sides; the margins are swept but not drawn,
      and the trace is cut exactly at the edges.
    - Beside the big value, which way to trim and about how much: "Shorten" or "Lengthen" and "about
      1.5%" (|dip - band middle| / middle: resonance rises as an antenna shortens, roughly in proportion);
      "In the band"; "past the sweep" when the lowest point is the sweep's first or last; "Check the
      antenna" when nothing reads under 10.
    - The cursor stays in the band; under the graph, its frequency (to the kHz) and SWR. No impedance.
    - The trim amount follows an antenna type picked per preset with a third button on Chart (Dipole,
      Vertical, EFHW, Other; Dipole first; kept until power-off, no flash writes). A full-size quarter-wave
      element is about 234 / f(MHz) ft, so the trim is about 2808 x |1/middle - 1/dip| in per element:
      "16.7 in/leg" for a dipole, the same for a vertical, twice for an EFHW; Other (loaded, coiled) shows
      the percent. Feet from 100 in. The widest value beside the longest line stays on screen (tested).
    - NanoVNA-D builds with -ffast-math: no NaN or infinity in the screens' code; bad readings are
      checked by their bits; the tests also run against the screens built that way (fast-math-test).

## Antenna Check: acceptance criteria (user chose "every band at once", 2026-12-14)

1. **Opens** from two rows at the top of the preset list: "Check HF bands" (160, 80, 60, 40, 30, 20, 17,
   15, 12 and 10m) and "Check VHF/UHF" (6m, 2m, 1.25m, 70cm). The jog reaches them up from the first preset.
2. **Sweeps each band's preset in turn**, one finished sweep each, and fills its row as it goes: the
   band, then "..." waiting or "Sweeping" for the one under way.
3. **A row's verdict:** the best SWR inside the band, in its zone's color (green under 1.5, yellow to 3,
   red above); "dip below" or "dip above" when the sweep's lowest point is outside the band and the band's
   best is 1.5 or more (a good band has nothing to trim: found in the simulator, a flat 1.20 said "dip below"); ">10" when
   nothing reads under 10; "No reading" when nothing reads at all. Never a number from an unfinished sweep.
4. **Then:** the jog moves over the rows and the buttons (Back, Again); a row pressed or tapped opens that
   band's Chart; Again sweeps the set again; Back goes to the list.
5. **No flashing:** only the rows that changed redraw; an update ends up pixel for pixel as a full
   redraw (tested). Each row is remembered in a few bytes, not as text: RAM is short.
6. **Restricted bands:** none of the two sets' sweeps touch one (checked against the generated 15.205(a)
   table, 2026-12-14), so there's no notice to show; a set that touches one would need Chart's line.
7. **On the air:** each band gets one sweep at the NanoVNA's test level; after the last it keeps sweeping
   that band, as Tune and Chart do, until the screen is left.
8. Simulator paths: both sets waiting, part done, done with every verdict, each row and button focused.

## Transformer test: acceptance criteria (user 2026-12-14: ratio, then the ideal or a common resistor)

The app's test (balun.py, transformer_report): an unun or voltage balun with a resistor on its output,
PORT 1 on its input; SWR at the sweep point nearest each band's middle, 160 m to 6 m.

1. **Opens** from a third row at the top of the list, "Test transformer", under the two check rows. With
   no sweeps (ops->tune NULL) none of the three rows show: a function left NULL hides what needs it.
2. **Setup:** the ratio (1:1, 4:1, 9:1, 49:1) and the resistor, each cycled by a press: the ideal 50 x ratio
   first, then common values near it (1:1: 47, 51; 4:1: 180, 220; 9:1: 430, 470; 49:1: 2200, 2400, 2700).
   The screen says to take the antenna wire off and put the resistor on the output. No restricted-band
   lines (user 2026-12-14: no antenna is on, so not needed). Focus starts on the ratio, not Start.
3. **Nothing sweeps before Start** (the app's no_antenna gate, T5): the setup screen asks for no sweep.
4. **Result, live:** every finished 1.8-54 MHz sweep (101 points) updates 10 bands (160 m to 6 m, no 60 m: as the app), each the
   point nearest its middle: green at SWR 2 or under (the app's MATCHED), red above, ">10", "--" with no
   reading. A summary: "SWR 2 or under: n of 10"; "Nothing on the output?" when every point is over 10.
5. **Notes, as the app's report:** "A perfect one reads x.xx" when the resistor isn't ideal (1.005 or more);
   at 1000 ohms or more, short leads (stray picofarads matter on 10 m).
6. **Leaving stops the sweep:** Back on the result pauses sweeping (pause_sweep), so a wide sweep never
   carries on after the antenna goes back on; every screen that sweeps resumes it when it starts.
7. **No flashing:** only changed cells redraw; an update ends up as a full redraw (tested).
8. Simulator paths: list row, setup with each ratio and resistor, result waiting, good, mixed, nothing.

## Home screen and knob-style options (user 2026-12-14, after trying the transformer test)

The tool rows at the top of the list are replaced (user: "group all bands into one button that has a menu,
and then buttons for the other options"; chose one column of big buttons, and tilt changes a value).

1. **Power on: Home,** titled "Matchet", one column of full-width buttons: Bands, Check all bands, Test
   transformer (later tools join the column). Without sweeps (ops->tune NULL) only Bands. Focus on Bands.
2. **The jog on Home** moves the highlight (left up, right down; stops at the ends); press or tap opens.
3. **Bands** opens the preset list, now with a Back row above 160m (reached by tilting up); the selection
   starts on the preset used last (160m at first). Back returns to Home on Bands. No tool rows in the list.
4. **Check all bands** opens a menu: HF bands, VHF/UHF, Back. The check's Back returns to this menu on its
   set; the menu's Back to Home on Check all bands.
5. **Test transformer** opens the setup; its Back returns to Home on Test transformer.
6. **Knob-style options (transformer setup):** tilting on Ratio or Resistor changes its value (both ways,
   wrapping; a new ratio starts on its ideal resistor); press moves Ratio, then Resistor, then Start. On the
   buttons tilting moves between Back and Start, and left past Back returns to Ratio. A tap on an option
   steps it forward. Start still needs its own press: nothing sweeps before.
7. Simulator paths: Home (with and without sweeps), each button focused, the check menu, the list's Back row.

## Repainting without a flash (user 2026-12-15)

User, after the hold-to-repeat: "when scrolling the screen is flashing". Cause: the list, the menus and the
setups blanked the whole screen and drew it again on every step (the LCD shows the black between); the
charts erased and redrew the whole trace when only the cursor moved.

1. Stepping on the same screen repaints only what changed, each part over its own background: the
   list's rows, Home's and the check's buttons, a setup's rows, notes and buttons. Never the whole screen.
2. What's on the LCD after is exactly what a whole redraw draws (checked pixel for pixel, every step).
3. The charts: the cursor moving alone erases only its old square; the trace and the grid stay. The
   cursor's text keeps its unchanged first letters; only the digits that changed are rewritten.
4. Anything else that drew on the LCD (touch calibration, the touch test, the computer's) still makes the
   next draw whole, and so does another screen.
5. **The rest of the jog's screens too** (user chose it 2026-12-15): a band's detail (its buttons), the
   calibration ranges (rows and the range below them) and a calibration step (its buttons, and the
   "reads like" lines when they change).

## Battery and power-on (user 2026-12-15)

1. **Battery on Home's title line**, at the right: an outline that fills in 9 steps from 3.2 V to 4.1 V,
   and the voltage to a tenth ("3.9 V"); under 3.3 V both in the warning color. NanoVNA-D's own numbers
   (plot.c BATTERY_BOTTOM_LEVEL, _TOP_LEVEL, _WARNING_LEVEL) and its reading (adc_vbat_read, with the
   unit's vbat_offset). A unit that can't measure it (adc_vbat_read -1): nothing shown, no guess.
2. It redraws only when the tenths change (no flicker from the reading's noise), and only Home shows it.
3. **Power-on:** Matchet's icon (the app's: the stepped dip into the orange match) and its name for about
   a second, drawn from its shapes, not stored as a picture (a picture is 2 KB or more of the ~5 KB left).
   Then Home.

## Holding the jog tilted repeats (user 2026-12-15)

User: "if you hold the tilt on jog it continues to scroll instead of having to tilt and untilt".

1. A tilt steps once at once, as now. Held 400 ms, it steps again, then every 80 ms until let go
   **(my call: 12 steps a second; the stock NanoVNA's 30 ms is for its frequency entry, too fast for a
   list you read)**. Every screen: lists, setups, the cursor.
2. Letting go stops it at once; tilting the other way starts over (no repeat until it's held 400 ms).
3. A press of the jog's button never repeats.
4. Nothing blocks while held: USB commands and the touch panel still answer (NanoVNA-D's own repeat
   waits in a loop for the release; Matchet's input runs on the sweep thread with the USB commands).
5. Held a long time (minutes), it keeps going: no counter overflows (ChibiOS's ST2MS does after ~43 s at
   100 kHz ticks).
6. **Faster long holds** (user 2026-12-15): held 2 s, it steps every 40 ms (25 a second) **(my call: 40, not
   30, because the timer that wakes the loop runs every 20 ms, so 30 would really be 40)**. Letting go
   or tilting the other way starts over at the slow pace.

## Home's SWR chart and Smith chart: any range, as the stock NanoVNA (user 2026-12-15)

User: keep the band buttons, and put SWR and Smith buttons on Home too "so Matchet can retain some of the
stock functionality of a NanoVNA". Chose: a Start/Stop setup like the stock STIMULUS menu; the cursor
shows frequency, SWR and R + jX.

1. **Home** gets two buttons after Cable check: SWR chart, Smith chart (six in all; the buttons get shorter
   so all six fit, nothing scrolls). Each opens the sweep setup.
2. **Sweep setup** (knob-style, as the transformer's): Start, Stop and Step. Tilting on Start or Stop moves
   it to the next whole Step (50 kHz up a 1 MHz Step is 1 MHz, then 2 MHz), so values stay round and show
   exactly; tilting on Step picks 1 kHz, 10 kHz, 100 kHz, 1 MHz, 10 MHz or 100 MHz **(my call)**. Press moves Start,
   Stop, Step, then the buttons (Back, Chart); a tap on an option steps it forward. Nothing sweeps before
   Chart is pressed.
3. **Limits:** the firmware's own, 600 Hz to 2.7 GHz (nanovna.h FREQUENCY_MIN/MAX; checked equal at build
   time); Start stays at least 1 kHz under Stop; tilting past a limit stops there. Above 300 MHz the H
   measures on harmonics (FREQUENCY_THRESHOLD): one line says readings there are weaker and noisier.
   Nothing is refused (the 12-14 rule); a range touching a 15.205 restricted band shows the notice line.
4. **Remembered until power-off,** no flash writes. First time: 50 kHz to 900 MHz, NanoVNA-D's own default
   (main.c), Step 1 MHz **(my call)**.
5. **The chart:** the same SWR graph and Smith chart as a band's, sweeping Start to Stop, the switch kept.
   The title is the range; the graph spans the whole sweep, its ends labeled; one line gives the best SWR and
   where. No trim advice and no antenna-type button: there's no band to trim toward. A restricted range's
   notice is the bottom line.
6. **The cursor,** at the top where a band's big value is (the stock NanoVNA's marker spot; the whole
   reading is 280 px, wider than the 240 px screen, so it takes two lines **(my call)**): its frequency (to
   the kHz, or Hz under 1 MHz), then its SWR and R + jX ohm ("over 9999 ohm" past that). The jog moves it
   over the whole sweep.
7. **Back** from the chart returns to the setup on Chart; Back from the setup returns Home on the button
   that opened it.
8. Simulator paths: Home with six buttons, the setup (each option focused, a limit hit, the harmonics
   line, a restricted range), both charts with the cursor line. The band charts are unchanged (their
   tests stay as they are).

## Settings: touch calibration and firmware update mode (user 2026-12-15)

Brightness was offered, then dropped: NanoVNA-D enables it only on the 4" H4 (nanovna.h, `__LCD_BRIGHTNESS__`
for the F303); the 2.8" H's backlight has no control.

1. **Home's last button is Settings,** below Smith chart (Bands, then Settings, without sweeps). Seven
   buttons fit without scrolling and stay at least 30 px tall. Without either NanoVNA function there's no
   Settings button.
2. **Settings:** Calibrate a range (2026-12-17), Touch calibration, Firmware update, Back (focus on the first). Back returns to Home on
   Settings.
3. **Touch calibration:** NanoVNA-D's own two crosses (the firmware's `touchcal` code), then the result is
   saved to the settings area, as NanoVNA-D's Config, Save does (never the calibration slots or the
   program). It comes back to Settings. The jog works whatever the touch does, so a bad calibration is
   fixed by running it again with the jog.
4. **Firmware update asks first:** a screen saying what happens (the NanoVNA waits for the Matchet app's
   Firmware tab; power off and on to leave) with Back (focused) and
   Enter. Only Enter calls the DFU entry; Back, a tap elsewhere, or left/right never do.
5. **Failure behavior:** with the touch panel dead, Settings and both actions still work with the jog;
   a function the firmware doesn't give (NULL) hides its button.
6. Simulator paths: Home with seven buttons, Settings, the DFU question with each button lit.
7. **Found on the unit (user 2026-12-15): a tap on Touch calibration ruined it.** Matchet acts on a touch
   as it lands, so the finger was still down when the first cross showed, and its lift was taken as that
   cross's touch; the saved result sent every later tap elsewhere. Now the calibration waits for that
   finger to lift (NanoVNA-D's menus wait too), and a result that can't be right isn't kept: each reading
   in 0..4095 and the second cross at least 1000 counts past the first both ways (NanoVNA-D's 2.8" default
   is 530, 795, 3460, 3350). Not kept, it says "Touch calibration not kept" and the old one stays.

## The SD card: left out unless asked for (user 2026-12-15)

"Maximize space on the device and not have to use the SD card slot unless the user wants to." Code takes
flash whether it runs or not, so Matchet's build leaves NanoVNA-D's SD card support (FatFs, screenshots
and firmware dumps to the card, config.ini at power-on, the sd_* USB commands) out; `MATCHET_SD=1` puts it
back. Measured 2026-12-15: 86,692 bytes without it (11,612 free), 94,672 with it (3,632 free, the same
bytes as before the switch). The stock build (no MATCHET_UI) is unchanged. CI builds both Matchet ways.
Since calibration (2026-12-15) the SD build doesn't fit (1,064 bytes over); CI says so as a warning, as
the linker makes no file (its first version failed instead).
This answers the Open question under "Making room".

## 2:1 bandwidth on the SWR graph (user 2026-12-15)

1. **The span:** around the best SWR point, the points next to it that read 2.0 or less, and between the
   last one and the next point over 2.0 the frequency where a straight line between them crosses 2.0.
   No 2:1 span when the best SWR is over 2.0 or there's no reading. A point that isn't a reading ends the
   span there, as the sweep's end does.
2. **On the graph:** a green bar under the graph (between its bottom line and the edge labels) from one end
   of the span to the other, cropped to the graph. Redrawn only when it moves (no flash; an update ends
   up as a full redraw, tested).
3. **In words,** centered between the edge labels: "2:1 288 kHz" (kHz under 1 MHz, else MHz to 3 places).
   A span that reaches the sweep's end (or a bad point) gets a "+" ("2:1 288+ kHz"): it's at least that.
   A band chart whose span covers the whole band says "2:1 whole band". When the words don't fit between
   the edge labels (a long Home range), only the bar.
4. **Only the SWR graph:** the Smith chart doesn't show it (no frequency axis).
5. Expected values: worked out by hand for synthetic sweeps (a V with known crossings, flat under 2,
   over 2 everywhere, a bad point inside the span, the span at the sweep's ends).
6. Simulator paths: band chart with a span, with the whole band, none; Home chart with a span.

## Cable check: acceptance criteria (user 2026-12-14: coax list only; distance to fault after)

The app's check (cable.py, cable_report): with the far end open or shorted, a line fitted to the echo's
phase gives the delay, so the length at a known velocity factor; where it starts gives open or short.

1. **Opens from Home,** a fourth button "Cable check" (with sweeps only).
2. **Setup, knob style** like the transformer's: the coax and the longest cable expected (25, 50, 100,
   200 ft). The coax list with datasheet velocity factors (read 2026-12-14): RG-58 and RG-213 0.66 (solid
   polyethylene, 1/sqrt(2.25)); RG-8X Belden 9258 0.82 (Belden's sheets; other brands' RG-8X can be near
   0.78); LMR-240 0.84 and LMR-400 0.85 (Times Microwave sheets; some copies say 0.83 and 0.84). RG-316 0.69 added last (user, 2026-12-16; solid PTFE, 1/sqrt(2.1), the app's value). The screen
   says to take the antenna off and leave the far end open or shorted; no restricted-band lines (as the
   transformer's). Nothing sweeps before Start; Back on the result pauses sweeping.
3. **The sweep, as the app's sweep_for:** 1 MHz up, 101 points, the step 0.8 x VF x c / (4 x longest), the
   stop at most 200 MHz.
4. **Result, live,** as the app's analyze: the length in feet (big) and meters; the far end open or short;
   one-way loss (half the return loss) at 7, 14, 28 and 50 MHz; "No echo from the far end" when |S11| at
   the first point is under 0.5 (no length); "Rough" when the phase is more than 0.2 rad RMS off a line;
   "Couldn't measure: longer than <longest>?" when the phase turns the wrong way, with no far end shown
   (the app still names one there, but the phase has wrapped, so it means nothing: noted 2026-12-14).
5. Expected numbers come from the app's cable.py on the same synthetic sweeps (tested both builds).
6. No flashing: only changed lines redraw; an update ends up as a full redraw (tested).
7. Simulator paths: Home with four buttons, the setup with each coax and length, the result for open,
   short, no echo, rough and too long.

## Distance to fault: acceptance criteria (2026-12-14; inside the cable check, as the app: no second sweep)

The app's fault.py: the sweep's S11, Hann-windowed, turned back by 4 pi f d / (VF c) and summed, gives the
echo from distance d (an inverse Fourier transform, band-pass mode).

1. **The cable result gets a second button,** Echoes, beside Back: tilting moves between them, press acts.
   On the echo view it reads Length and switches back. Back still stops the sweep.
2. **The echo view:** echo level (0 to -60 dB) against distance (0 to the longest picked, in feet), one
   pixel column per distance (200), from the same sweep; up to 5 echoes listed biggest first, each a
   local peak at most 25 dB under the biggest and above -45 dB (the app's rules), as "32.9 ft -1.0 dB far
   end". Labels as the app: far end within the resolution of the measured length, near end within it of
   0, else partway. The resolution (VF x c / span) on the title line.
3. **No new RAM for the plot:** the cable check keeps its last sweep in the S11 buffer Tune and Chart use;
   the plot and echoes are worked out when drawn, into the screens' shared buffer. A sine and cosine per
   distance, then a rotation per point (the F072 has no floating-point unit): time on the unit to be
   measured.
4. **Expected values from the app's fault.py** with its grid set to 200 points, on the same synthetic
   sweeps: distances exact, levels within 0.2 dB (single precision here).
5. **No flashing:** only changed columns and lines redraw; an update ends up as a full redraw (tested).
6. Simulator paths: echoes for open, short, a fault partway, a load with a fault, no reading.

## Choke and through loss: acceptance criteria (user 2026-12-15: folded into the transformer test; no THRU warns, never refuses)

The app's tests (balun.py analyze_choke, analyze_loss; report.py choke_report, loss_report): S21 from PORT 1
to PORT 2 over the transformer test's 1.8-54 MHz sweep, read at the point nearest each band's middle.
NanoVNA-D already sweeps both ports every time (main.c get_sweep_mask), so `measured[1]` holds S21: no new
sweep, and no second 101-point array (the 10 band points and the "nothing arrives" check are read straight
from it).

1. **One Home button, "Test balun"** (was "Test transformer"). Its setup gets a first option, **What**:
   Transformer, Choke, Loss direct, Loss back to back. Tilting on What changes it, as Ratio does; Ratio and
   Resistor show only for Transformer. Start sweeps; nothing sweeps before (T5), as now.
2. **The wiring, in words, on the setup** for the choke and loss tests (the app's hints, shortened):
   choke: input terminals joined to PORT 1's center, output terminals joined to PORT 2's center, the two
   ports' shells joined, short wires; loss direct: input to PORT 1, output to PORT 2; back to back: two
   identical transformers joined high side to high side, one to each port. Plus "Antenna off".
3. **The THRU line:** when the calibration in use has no THRU (CALSTAT_THRU), isn't switched on, or doesn't
   cover 1.8-54 MHz, the setup says so in red ("No THRU calibration: numbers could be far off. Calibrate HF
   with step 4 (THRU).") and the result's summary line is replaced by "No THRU cal: may be far off" (one
   column of 10 bands leaves no room for a second line). The test still runs (user's call).
4. **Choke result, live:** 10 bands (160 m to 6 m, no 60 m, as the transformer's), each with R in ohms and
   its rating, colored: weak (|Z| under 500) red, fair yellow, good (R 1,000 up) and plenty (R 5,000 up)
   green. Under 1 dB through loss: "under 12", "none" in red (beneath); over 40 dB: "over 10k", "beyond" in
   green. Z = 100 x (1 - S21) / S21. A summary line: "Good or better: n of 10" (good, plenty, beyond).
5. **Loss result, live:** each band's loss in dB to 2 places (halved, "each", back to back); "~0" from 0 down
   to 0.1 dB of gain; "gain?" in red past that (recheck the THRU); "over 40" (20 each back to back) when
   almost nothing arrives. A summary line: "Most x.xx dB on <band>" over the bands that read cleanly.
6. **Nothing arrives:** every point over 40 dB down (or unread) reads "Nothing at PORT 2? Check wiring", not
   a perfect choke or a huge loss (the app's error). Past the app: it refuses the whole sweep when |S21| is
   over 1.05; live, only that band reads "gain?".
7. **Expected values from the app:** the same synthetic S21 sweeps through balun.py and the C code give the
   same ratings and statuses, R within 1 ohm or 0.1%, loss within 0.01 dB (single precision).
8. **Unchanged:** the transformer test's screens and numbers (its existing tests still pass); leaving the
   result pauses the sweep; no flashing (an update ends up as a full redraw, tested).
9. Simulator paths: setup with each What (and THRU line on and off), choke result with every rating, loss
   direct and back to back with ~0, gain?, over 40, and nothing arrives.

## Next on the handheld (user 2026-12-14, in this order after the transformer test)

Cable check (length or velocity factor from a coax list, far end, loss); distance to fault (each distance
computed alone, the 5 strongest echoes kept: no 401-point array); 2:1 bandwidth on Chart; choke and
through loss (port 2: after the calibration wizard gains a thru step and measures on the device).

## Seams to test at (confirmed by the user 2026-12-14)

1. **Screen model to pixels** (simulator): what's on screen for a given state; catches layout and text
   overlap; misses real-LCD timing.
2. **Wizard state machine** (PC unit tests): step order, wrong-part detection on recorded open/short/load
   readings, cancel; misses the real measurement.
3. **Restricted-band check** (C on the PC, cases shared with Python): edges, inside, straddling, below
   and above the table; misses nothing the C function does.
4. **Hardware check** (script over serial after install): app commands still answer, a calibration made
   on the unit applies; misses screen look.

## Making room: replacing NanoVNA-D's interface (planned 2026-12-14)

Matchet's screens need flash that NanoVNA-D's own interface uses today (3,728 bytes free in a 94,576-byte
build). Found by reading the fork (main.c, ui.c, plot.c, nanovna.h, README), not yet measured per symbol:

- **What goes:** `ui.c` (menus, lever modes, the SD file browser `vna_modules/vna_browser.c`), `plot.c` with
  `measure.c` (traces, grid, markers, on-screen measurements, which it #includes), and the fonts only they use
  (`fonts/*.c`). Matchet's `matchet/ui/` takes their place.
- **What stays, moved out of `ui.c`:** the jog-button and touch drivers (ui.c lines ~240-720: btn_check,
  touch_init, touch_position, touch calibration), credited to DiSlord, into `matchet/firmware/input.c`.
- **What main.c calls and gets instead** (a shim, `matchet/firmware/shim.c`): ui_init, ui_process
  (buttons and touch in, Matchet's ui_event), draw_all and request_to_redraw (Matchet redraws when its
  state changes), plot_init, update_grid, plot_set_measure_mode, plot_get_measure_channels,
  get_trace_typename, ui_message_box, ui_touch_cal_exec, ui_touch_draw_test, and ui_enter_dfu.
- **USB commands:** every command the Matchet app sends (version, info, sweep, scan, frequencies, data, cal)
  and `reset dfu` keep working. `capture` (an LCD screenshot) and `touch`/`release` (a press from the
  computer) stay: they let a script see and drive Matchet's screens on the real unit. Commands that only
  set up NanoVNA-D's screen (trace, marker, measure, refresh, color) answer that they aren't available.
- **A build switch,** `MATCHET_UI=1`: CI builds both the stock interface and Matchet's, so the stock build
  keeps its byte-for-byte check and the Matchet build reports its own bytes left.

### Risk: getting back to DFU mode

On the 2.8" H, DFU mode is reached from NanoVNA-D's menu (Config, DFU) or by opening the case to jumper
BOOT0 (fork README; pressing the jog at power-on is the H4 only). Matchet's build removes that menu, so:
`reset dfu` over USB must work in it (checked first, on the unit, after every install), and Matchet's
screens get their own DFU entry before the build is installed for everyday use. The flasher backs up
before every write, so a restore is always possible once in DFU mode.

### Steps

1. **Measure:** CI lists the largest symbols per file (arm-none-eabi-nm --size-sort), so the savings are
   numbers, not estimates.
2. **Build switch and shim:** `MATCHET_UI=1` links without ui.c, plot.c and their fonts; the shim draws
   Matchet's preset list. CI shows bytes left. No hardware.
3. **LCD backend, portrait, input:** gfx_fill on the LCD, rotated with ports on top; jog and touch into
   ui_event, touch mapped to portrait. Needs the unit.
4. **Install and check:** `reset dfu` first, then the app's commands (a script, foundation criterion 7),
   then the screens by eye. Restore the backup if anything fails.

### Open

- **(user, decided 2026-12-15)** NanoVNA-D's SD card support: left out of Matchet's build unless built with
  `MATCHET_SD=1` (see "The SD card: left out unless asked for").
