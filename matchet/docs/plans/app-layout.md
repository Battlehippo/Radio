# Plan: the desktop app's new layout

The Matchet app (pywebview: `app.py`, `ui/index.html`, `ui/app.js`) gets quick selections like the
NanoVNA's handheld screens ([handheld-ui.md](handheld-ui.md)), plus an optional view that looks like the
NanoVNA's stock screen.

## Decisions (user, 2026-12-14)

- Quick selections for bands and tools, in the spirit of the handheld screens.
- Keep the stock sweep and Smith chart: there's value in reading them. They're an **option**, shown
  **alongside** the quick selections, not instead of them.
- That view **looks like the NanoVNA's stock screen** (NanoVNA-D 1.2.46, the user's fork).

## Layout

Three columns; the third only when the NanoVNA view is on.

1. **Quick selections** (left): preset groups from `presets.py` as buttons: Ham HF, Ham VHF/UHF, LoRa,
   Aircraft, Marine, Weather, Personal radio, Broadcast; a frequency box for anything else; then the
   tools: Antenna (today's Antenna tab), Cable, Balun, Calibrate. Picking a preset sweeps it.
2. **Result** (middle): what today's tabs show: big SWR, the tune advice, More detail, Matchet's own
   SWR and Smith plots. A sweep touching a 47 CFR 15.205 band shows the one-line notice here.
3. **NanoVNA view** (right, optional): a "Show NanoVNA screen" switch, remembered between runs.

## The NanoVNA view: what "looks like stock" means

Taken from the fork's source, not from memory:

- **Screen:** black background, white text, grey grid (`nanovna.h` LCD_BG/FG/GRID_COLOR: 0,0,0 /
  255,255,255 / 128,128,128); 8 rows (`NGRIDY 8`, 29 px each); vertical lines at round frequencies,
  every 1, 2 or 5 x 10^n Hz, the largest step giving at least 4 divisions (`plot.c` update_grid); drawn
  at the screen's 4:3 shape (320 x 240; plot area 300 x 232), scaled up to fit the column.
- **Four traces, the stock defaults** (`main.c` default traces, `nanovna.h` trace colors):
  1. S11 LOGMAG, yellow (255,255,0), 10 dB per division, 0 dB on the second line from the top
     (refpos 7 of 8, counted from the bottom).
  2. S21 LOGMAG, cyan (0,255,255), 10 dB per division, 0 dB on the same line.
  3. S11 SMITH, green (0,255,0): the unit circle fills the plot height (radius 116 px), centered.
  4. S21 PHASE, magenta (255,0,255), 90 degrees per division, reference at the middle line.
- **Text where the NanoVNA puts it:** each trace's name and value at the marker across the top
  (e.g. `CH0 LOGMAG 10dB/ -14.2dB`), the marker's frequency, and start / center / stop frequency
  along the bottom.
- **A marker:** one, at the point nearest the click, moved with the arrow keys too.
- **S21 without a thru calibration** is drawn anyway, as the NanoVNA would, with a small note that
  S21 needs a thru calibration to mean anything.

## Acceptance criteria

1. Each preset button sweeps its `sweep_range()`; the frequency box sweeps 3% each side of a frequency
   in no preset; nothing is refused for its frequency.
2. The notice shows for any sweep that touches a restricted band, never blocks it.
3. One sweep feeds both the result and the NanoVNA view (frequency, S11 and S21 together: scan mask 7),
   so they always show the same data.
4. The switch shows and hides the NanoVNA view without sweeping again; the choice is remembered.
5. The view's colors, grid, scales and text positions match the list above.
6. The marker: a click picks the nearest point; Left/Right move it one point; its readout matches the
   data at that point.
7. Keyboard and screen-reader use as today's tabs: every button reachable by Tab, the switch is a real
   checkbox, the view has a text alternative (the marker readout).
8. Errors as today: no NanoVNA, a sweep that fails, a frequency that isn't a number: a one-line message,
   nothing half-drawn.
9. Sweeping again is a button. No continuous sweeping in this step (each sweep transmits; a live mode
   would be its own decision).

## Seams to test at (confirmed by the user, 2026-12-14)

1. **The view model** (Python, pytest): sweep readings in, what to draw out: each trace's points in
   screen coordinates, scales, the text at the top and bottom, the marker readout. Expected values
   worked by hand from small made-up sweeps. Catches wrong math and wrong scales; misses the look.
2. **The page** (pytest-playwright, the app's existing browser tests): presets and tools are buttons,
   the switch shows and hides the view, the marker moves with the keys, the notice appears, errors
   show. Catches wiring and accessibility; misses pixel-level look.
3. **The app API** (pytest, like `test_app_api.py`): a preset or frequency in, the sweep range and
   notice out, nothing sent to the NanoVNA for bad input.
4. **A look check by eye**: a screenshot of the view next to a photo of the NanoVNA on the same sweep,
   once, by the user. Done 2026-12-14: the app's view on a 40 m sweep next to the NanoVNA "looks about
   the same" (user).

## Open

- **(user)** Continuous sweeping for the NanoVNA view later, like the real screen? It transmits all
  the time it's on.
- **(user)** Trace choices (as the NanoVNA's DISPLAY menu allows) or just the four stock traces? The
  four, to start.
