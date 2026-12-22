# Release 0.1.0: what's new

**Published 2026-12-16 20:15Z** (tag matchet-v0.1.0 at d317d68, firmware a868e0f). Kept as the record.

Paste above the workflow's "Download and install" when the draft release is made (matchet-release.yml
says to add "What's new" by hand). Changes since beta.24. Drafted 2026-12-16; update if more lands.

---

## What's new

The first release that isn't a beta: Matchet's app and its handheld firmware were checked together on a
real NanoVNA-H (bench results in the README).

**The app**

- The SWR and Smith charts sit side by side at the top, with the answer just under them; their lettering
  grows to stay readable when the window is small.
- A warning when the NanoVNA isn't calibrated for the band you swept, with a button to calibrate or to say
  what it's calibrated for.
- Getting started steps until the first sweep; hints on why a check's button is off.
- **Live** redraws the NanoVNA screen view on every pass.
- Firmware tab: the SHA-256 is read from `SHA256SUMS.txt` beside the firmware; **Restore a backup…** opens in
  the backups folder, says which firmware a backup holds and when it was saved, warns when it isn't your
  newest, and asks first. While the NanoVNA is in DFU mode the tab says so.
- Keyboard and screen readers: every control is reached with Tab (Option-Tab on a Mac), and each chart has
  a text description. The saved Smith chart's circles are darker, to meet WCAG contrast.

**The handheld firmware** (Battlehippo/NanoVNA-D, see below)

- The battery on Home as a percent (25% steps), not volts.
- The screen no longer flashes while the app sweeps over USB (Live).
- Cable check: RG-316 in the coax list; no 0.00 dB losses before anything is measured; clearer labels
  ("Echoes, dB", "Resolution", "max N ft").
- The calibration wizard catches a LOAD fitted in place of the OPEN or the SHORT.
- One Chart button (its switch gives Smith); Tune folded into the band's Chart; Calibrate sits just above
  Back.
- Room made by leaving out USB commands only NanoVNA-D's own screen used. NanoVNA-Saver 0.7.3 still
  connects and sweeps; don't press its Screenshot button (it can lock up the NanoVNA, stock NanoVNA-D too,
  until it's switched off and on).

---

## Before tagging (next-phase.md 1c)

- [x] 1c item 1: seeing the "isn't your newest backup" warning in the app waived (user, 2026-12-16).
- [x] 1c item 3: Windows hand test waived (user, 2026-12-16): CI's build, window and self-test only.
- [x] 1c item 5: bench table without the EFHW and balun rows (user, 2026-12-16): added after 0.1.0.
- [x] firmware-commit.txt names the firmware on the test unit (a868e0f, fork CI green, flashed 2026-12-16).
- [x] All three app builds green on GitHub (326b8a0, 2026-12-16; macOS after a rerun: runner capacity).
- Tag `matchet-v0.1.0` (pyproject.toml already says 0.1.0); the workflow makes a DRAFT; paste the above;
  publish by hand.
