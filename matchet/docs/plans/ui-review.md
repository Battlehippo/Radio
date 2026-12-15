# Plan: fixes from the UI review (2026-12-15)

A review of both interfaces (desktop screenshots at 1100 x 900 and 480 x 600; the handheld's simulator
screens). The user asked to fix every finding (2026-12-15) and chose: **PORT 1 / PORT 2** everywhere (what the
case says), **two columns** on the desktop, and the **system font** kept.

## Desktop: acceptance criteria

1. **The result beside the controls:** at the app's default window (1100 px wide, about 1085 inside) the
   tools and the result are side by side, so a sweep's answer shows without scrolling. The NanoVNA screen
   gets a third column only when there's room for it; on a narrow window (the 480 px minimum) one column,
   as now. Cause found: the one-column rule started at 1100 px, the default width.
2. **The headline readout:** a report's first line (its answer, such as "40m: best match SWR 1.00 at 7.153
   MHz (excellent)") is shown large, above the rest of the report, in the body font. The rest stays monospace:
   the band-by-band reports line up in columns.
3. **DFU steps match Matchet's firmware:** the Firmware tab's steps add Matchet's own route (Settings, then
   Firmware update) and keep the jog-at-power-on route, which works with any firmware. "Not from the menu"
   applies to other firmware (the stock menu can hang the 2.8" H), and says so.
4. **The form lines up:** checkboxes sit in the field column, not under the labels; drop-downs are as wide
   as their longest choice (not the whole column); a note belongs to the field above it (indented under it,
   smaller); the band groups have a plain title and no browser groove border.
5. **Button weight:** one filled main action per form (Sweep, Check cable, Test, Measure, Install); the
   others (Live, Open file, Save file, Backup only, Restore) outlined. Disabled buttons are grey, not a paler
   blue, so they can't be mistaken for enabled ones.
6. **No empty gap:** the status line takes no room while it's empty.
7. **Small fixes:** the 3:1 amber passes WCAG AA on the panel (4.5:1, measured 4.24:1 before); the Smith
   chart's "open" label isn't cut off at the right edge.
8. **PORT 1 / PORT 2:** every word the app shows (page, reports, CLI, errors) says PORT 1 and PORT 2, not
   CH0 and CH1. The serial commands and code names stay as NanoVNA-D has them.
9. Page tests cover 1, 2, 5 (disabled look), 6 and 8; the screenshots are looked at again at both sizes.

## Handheld: acceptance criteria

1. **PORT 1 / PORT 2** on every screen: "PORT 1 (CH0)" becomes "PORT 1".
2. **Frequencies to the kHz:** ranges, the dip and cursor frequencies show at most 3 decimals in MHz
   (20.363-22.087 MHz), rounded to the nearest kHz.
3. **Check all bands says what to do:** "dip below" becomes "shorten", "dip above" "lengthen", as Tune Mode.
4. **The band list shows there's more:** a small arrow at the bottom when presets continue below, at the
   top when there are some above.
5. **Smaller:** Tune's title is "15m Tune" (was "15m: Tune"); the cursor line on Tune and the charts reads
   "Cursor 22.087 MHz: SWR >10" (unlabeled, it read like a second answer). Built differently from the first
   draft, for room:
   - The chart's title stays the band name: it shares its line with "Restricted band", and
     "NOAA weather Chart" beside it is 263 px on a 240 px screen. Calibration titles name a range
     ("40m only", "HF"), not a band, and keep it.
   - The antenna button keeps the type alone: it is 74 px wide and "Ant: Dipole" is 77. The README says
     what it does instead.
6. Fits: H.bin stays inside 96 KB (2,800 bytes free before; 95,828 bytes after, 2,476 free); the
   simulator and redraw tests pass, and every preset's widest cursor line fits.
