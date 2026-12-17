# Release 0.1.2: what's new (draft)

Paste above the workflow's "Download and install" when the draft release is made (matchet-release.yml
says to add "What's new" by hand). Changes since 0.1.0: 0.1.1 was never published (its draft is deleted),
so its changes are listed here too. Drafted 2026-12-17.

---

## What's new

**A new look**

- The app looks like a command line: always dark, a monospace font, neon green for buttons, what's
  selected and the SWR trace. Cyan now marks "good" (the 2:1 line and shading), amber 3:1, red the best
  match. Every color meets WCAG AA contrast. Saved chart files keep their colors on white.
- The handheld matches: the selected item is neon green with black text, the other buttons dark green,
  and its charts use cyan instead of blue. Home's title shows the version: "Matchet 0.1.2".

**The app**

- **Easier to read results:** explanations flow as paragraphs; band tables keep their columns. With
  several bands, the charts sit side by side and each band's details fold under its headline.
- **Calibration:** the warning above a result is one line, with "Why?" folded under it. The step you're on
  shows large next to the controls. If the NanoVNA was switched off and on (or calibrated on its own screen)
  partway through, the app says so and starts again at the open standard, instead of finishing a
  calibration the NanoVNA no longer holds.
- **Words used here:** each tab has a folded list explaining the terms it shows (SWR, return loss,
  impedance, velocity factor, balun, unun, choke).
- **Balun tab, Through loss:** a **Radio power** field (100 W if left empty, up to 1500 W): how many watts
  are lost at that power, and where they go.
- **Balun tab, next steps:** a choke that's fair or weak on some bands says how to raise it; a transformer
  that doesn't match says what to check before rewinding it.
- Bandwidths over 1 MHz are given in MHz. The Smith chart's "short" and "open" stay readable under a
  trace. "Show NanoVNA screen" is only on the Antenna tab, where it does something.
- **Check yourself removed:** the questions under Antenna and Cable results are gone. Settings saved by
  0.1.0 still load.
- **Unplugged NanoVNA:** Live says it stopped; a check says the NanoVNA disconnected once, then what to set
  by hand if its sweep wasn't put back. "No NanoVNA found" no longer lists unrelated serial ports.
- A busy USB port: the message names NanoVNA-Saver, the usual cause.
- A file name with a line break or a direction-reversing character shows those as "?", so it can't fake a
  line of the report.

**The handheld firmware** (matchet-firmware-H.bin, for the 2.8" NanoVNA-H)

- **Calibrate on a band** calibrates that band and asks which of the five slots to save it in, showing
  what each holds ("Slot 3: 140-150 MHz", "Slot 2: empty"). The wide ranges (HF, VHF, UHF, LoRa/33cm) are in
  Settings > Calibrate a range.

**Known limit:** on macOS, Live's memory use grows about 7 MB a minute while it runs (WebKit keeps each
update); quitting frees it.

---

## Before tagging

- [x] pyproject.toml and packaging/matchet.spec say 0.1.2.
- [x] firmware-commit.txt: Battlehippo/NanoVNA-D 9b31fe4 (built at 0.1.2: sha256 e0a6da2a..., on the unit,
      hardware screen check passed 2026-12-17).
- [ ] Tests green on GitHub for the release commit (Linux, plus the three app builds).
- Tag `matchet-v0.1.2`; the workflow makes a DRAFT; paste the above; publish by hand.
- Delete the 0.1.1 draft release (keep its tag).
