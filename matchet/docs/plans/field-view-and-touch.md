# Field view, SWR zones, and touch everywhere (handheld)

Asked for 2026-12-19. Firmware in Battlehippo/NanoVNA-D, branch matchet-1.2.46, `matchet/`.

## SWR zones (all handheld screens)

User: "at 3:1 most tuners will handle that but anything like 4:1 or more should show red".

| Color | SWR as shown (2 decimals) |
|---|---|
| Green | under 1.50 |
| Yellow | 1.50 to 3.99 |
| Red | 4.00 and over, and off the scale (">10") |

One function, `swr_zone` (ui/tune.c), used by the Chart's shaded zones, its best-SWR line and big number,
Antenna Check's rows and the Field view. It rounds as `format_swr` does, so a reading shown as "4.00" is
never yellow (the desktop app's rule, test_report.py). Before: 1.5 and 3, written out in four places.

## Field view

For tuning outdoors: the whole screen one color, the SWR big in the middle.

1. A **Field** button on a band's Chart, in the bottom row (Back, Smith, antenna type, Field; four 55-px
   buttons). Not on Home's charts over any range ("the band you're on"). The top right was tried on paper:
   "NOAA weather", "Restricted" and a button need 245 px of 240.
2. The SWR **at the Chart's cursor** (the frequency you'll operate on; it starts mid-band), in the 56-px
   digits, centered; **GOOD**, **CLOSE** or **HIGH** under it (user chose the word, for color blindness);
   the band and cursor frequency at the top, to the kHz as the Chart's cursor line.
3. Black text on all three colors (white is hard to read on yellow and green in sun).
4. Live: the band keeps sweeping; an update repaints only the lines that changed, or the whole screen when the
   color changes (no flicker).
5. A press or a tap anywhere goes back to the Chart, Field still focused and the cursor where it was. Turning
   the jog does nothing (a knob nudged in a pocket mustn't leave it). "Tap to go back" at the bottom.
6. No sweep yet: black, "Sweeping...". No reading: black, "No reading". Nothing attached: red, ">10", HIGH.
7. A restricted band keeps its notice line.
8. Not done, said when agreed: marking a reading "old" after a failed sweep. The firmware hands the controls
   only finished sweeps (matchet_sweep_done), so a failure isn't seen; the last reading stays, as on the Chart.

## Touch everywhere

User: "navigate everything from the touch screen as well as the jog". The jog alone already worked everywhere
(handheld-ui.md foundation criterion 3). Found by reading controls.c, three things only the jog did:

1. **The band list scrolled only with the jog** (a tap opens the row): bands from 2m on couldn't be reached by
   touch. Now "More above" and "More below" rows (an arrow and the words) page the list; the highlight moves to
   the first band shown, so the jog carries on from there. They replace the title line's arrows.
2. **The Chart's cursor moved only with the jog.** A tap on or near the SWR graph (8 px around it) moves it to
   the nearest swept point and gives the jog back to the cursor. Not on the Smith chart: a spot there isn't a
   frequency.
3. **Home's chart setup: a tap stepped Start and Stop up only.** Each value row has - and + at its right end
   (30-px zones); a tap elsewhere on a row only lights it, for the jog. The value moved left (x 56) so
   "2699.999 MHz", the longest, clears the - (the simulator found the first layout overlapping).

4. **A number pad for Start and Stop** (asked the same day: "where a freq is set can a number pad for input be
   added?"). The only frequencies typed on the handheld are Home's chart's Start and Stop; a band's frequencies
   come from its preset. A tap on Start's or Stop's value opens the pad (the label only lights the row; - and +
   still step). In **MHz only** (user's choice): 7.074, 146.52, 0.0006 for 600 Hz. Up to 4 digits before the
   point and 6 after (1 Hz), one point, no leading zeros; Del, Cancel and OK. OK refuses, saying why, a value
   outside 600 Hz to 2700 MHz, a Start not at least 1 kHz under Stop (or a Stop over Start), and nothing typed;
   the setting is unchanged until OK accepts it. The jog works it too: turn to a key, press to type it.

Options that cycle (coax, ratio, resistor) already reach every choice by tapping (they wrap).

## Tests

make -C matchet test: test_tune (zones at 1.49, 1.494, 1.495, 1.50, 3.99, 3.996, 4.00), test_chart (3.5 now
yellow, zone shading, tap moves the cursor), test_field (new), test_controls (every preset by touch alone),
test_sim (More rows), test_sweep (- and +, longest values, the pad's typing rules and checks, by touch and by jog). The simulator draws the Field view and Field
button for every preset (make -C matchet sim).
