# Plan: see through the coax, matching network, .s1p files, NanoVNA view traces

Status: user asked 2026-12-14 ("continue with all"). Items marked **(my call)** are mine, open to veto.
Already done before this plan: the tuner verdict (`report.tuner_need`, typical-gear thresholds approved
2026-11-17) and continuous sweeping for the NanoVNA view (Live repeats the sweep and redraws it).
Nothing here sends anything new to the NanoVNA: the same sweeps, the same no-antenna gates.

## A. See through the coax

Built 2026-12-14 (feedline.py, app tick box, dashed plot line).

You measure at the radio end; the coax's loss hides part of the antenna's mismatch, so SWR there looks
better than at the antenna. With the coax's length, velocity factor and loss, the reflection can be
turned back to the antenna's end:

    S11 at the antenna = S11 measured x 10^(loss dB / 10) x e^(+j 4 pi f length / (VF c))

(loss: one way, so the round trip is twice it in dB; 20 log10 of the round trip's amplitude.)
Total coax loss with a mismatch, ARRL Antenna Book (chapter "Transmission Lines"):

    loss dB = 10 log10( (a^2 - |G|^2) / (a (1 - |G|^2)) ),  a = 10^(matched loss dB / 10), G at the antenna

1. **From the last cable check** (open or shorted far end: length and VF known, loss at 7/14/28/50 MHz):
   the app keeps it in memory only, not between runs **(my call: a coax can be swapped)**. A tick box on
   the antenna sweep, "See through the coax", enabled only once a usable cable check is in.
2. Loss between the checked frequencies: straight line in sqrt(frequency) (coax loss is mostly
   conductor loss, which grows as sqrt(f)); outside them, the nearest one scaled by sqrt(f ratio).
3. The Tune section gets: SWR at the antenna at the target and what the radio end reads; the coax's loss
   there matched and with this SWR, and the share of power that reaches the antenna.
4. If removing the coax gives |S11| above 1.05 anywhere (more back than sent): say the coax figures look
   off for this sweep (re-check the coax), and draw nothing for those points.
5. The SWR plot shows the antenna end as a second, dashed line, with a key.
6. A cable check with no far end found (matched) or no loss inside its sweep: the box stays off, saying why.
7. Tests: the formulas against hand-worked numbers (1 dB matched loss, SWR 3 at the antenna: 1.50 dB
   total, SWR 2.32 at the radio); a synthetic antenna behind a synthetic coax comes back as itself.

## B. Matching network (L-network)

Built 2026-12-14 (match.py, end of More detail). Found while building: "low-pass" needs a capacitor across
too (a coil in series with a coil across isn't); when one part alone reaches SWR 1.02 the other is left
out and the option says "one part is enough" (else a 1e10 uH coil was listed); a tie marks no "widest";
a 2:1 stretch reaching a sweep edge says "at least"; under 1 ohm of resistance gets no network.

Two parts (a coil and a capacitor) that make one impedance look like 50 ohms at one frequency
(Pozar, Microwave Engineering, 4th ed., section 5.1).

1. Worked at the target frequency, on the impedance Matchet reports: the antenna's own when "See through
   the coax" is on (a network at the feedpoint), else the radio end's (where a tuner would sit). It says which.
2. Every real solution, up to four, each as parts in order from the coax: "1.23 uH in series, then 330 pF
   across the antenna". Values to 3 significant digits.
3. Each solution's SWR across the sweep with those fixed parts, and its 2:1 width; the widest is marked
   "widest 2:1". Low-pass ones (series coil, capacitor across) say they also cut harmonics.
4. Flags: a capacitor under 5 pF ("about stray capacitance") or a coil under 0.05 uH ("about a lead's
   own inductance") **(my call)**. A line on power: at 100 W, the parts see hundreds of volts and amps
   flowing: rate them for it.
5. SWR at the target already 1.2 or under: "no network needed" and no parts **(my call)**.
6. Shown under More detail. Tests: Pozar's example 5.1 (200 - j100 ohms on 100 ohms at 500 MHz: 0.92 pF
   and 38.8 nH, or 46.1 nH and 2.61 pF), and each solution brings the load to 50 ohms when put back.

## C. Save and open .s1p (Touchstone)

Built 2026-12-14 (touchstone.py; app open_sweep/save_sweep; page buttons "Open file…" and "Save file…",
not "… sweep": Playwright's name match is a substring, so "Sweep" would have matched three buttons).
Changed from below: a file whose middle is in no band opens as "<middle> MHz" (the newer rule: no
frequency refused), not refused. A file's report leaves out the calibration lines and says the file
can't tell how that NanoVNA was calibrated. Also refused: Touchstone 2, Y/Z/H/G parameters, over 100 GHz,
non-UTF-8 files, a name not ending in .s1p. Not yet tried in the real window's dialogs.

1. "Save sweep" writes the last band sweep as Touchstone 1.1: `# Hz S RI R 50`, one line per point.
2. "Open sweep" reads a .s1p and shows it as a result, as if swept: report, plots, no NanoVNA view.
   The band: the one the sweep's middle frequency is in; none: refused, naming the range.
3. Reading accepts what other tools write: `!` comments, units Hz/kHz/MHz/GHz, formats RI/MA/DB, R any
   positive number (only 50 is accepted; others are refused, saying why) **(my call)**.
4. Refused, each with a clear error: over 1 MB; over 10,001 points; under 2; frequencies not rising;
   not a number; NaN/inf; |S11| over 1.05; two option lines; a line with the wrong column count; .s2p.
   Text only: the file's content is never run or shown as HTML.
5. Files via the window's own open/save dialogs; nothing else is read or written.

## D. NanoVNA view: trace choices

Built 2026-12-15 (stock_screen.py FORMATS/check_traces; Api.set_traces; settings "traces"; page "NanoVNA
traces" menus, shown with the view). From the firmware source: SWR's 1.0 sits on the bottom line (refpos
shifted one unit), |S| over 0.99 is infinite SWR, infinity prints as "∞ " then the symbol ("∞ Ω"), an
infinite value draws on the top edge, and the Smith circles are drawn only with a SMITH trace. Choosing
S21 turns off the formats it can't show; a format it can't show becomes LOGMAG. Colors stay with the
trace number. Not yet compared side by side with the real NanoVNA for a non-stock trace.

1. Each of the four traces can be set like the NanoVNA's DISPLAY menu: channel S11 or S21, and a format
   from LOGMAG, PHASE, SMITH, SWR, LINEAR, REAL, IMAG, R, X, |Z|, or OFF **(my call: the common ones;
   S21 only with LOGMAG, PHASE, SMITH, LINEAR, REAL, IMAG, as the firmware's S11_AND_S21_TYPE_MASK)**.
2. Scales, reference lines, labels and value formats as the fork's `plot.c` trace_info_list (e.g. SWR
   0.25 per division from the bottom line, label "SWR 250m/"). Default: the four stock traces.
3. Changing a trace redraws from the last sweep without sweeping; the choice is remembered between runs.
4. Refused: an unknown format, an S11-only format on S21, a trace number outside 1-4.
