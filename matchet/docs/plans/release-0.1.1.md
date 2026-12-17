# Release 0.1.1: what's new (draft)

Paste above the workflow's "Download and install" when the draft release is made (matchet-release.yml
says to add "What's new" by hand). Changes since 0.1.0. Drafted 2026-12-16.

---

## What's new

**The app**

- **Words used here:** each tab has a folded list explaining the terms it shows (SWR, return loss,
  impedance, velocity factor, balun, unun, choke). The README's new "The words" section says the same.
- **Balun tab, Through loss:** a **Radio power** field (100 W if left empty, up to 1500 W). The report says
  how many watts are lost at that power, and where they go.
- **Balun tab, next steps:** a choke that's fair or weak on some bands says how to raise it (more turns, or
  a ferrite mix made for those bands); a transformer that doesn't match says what to check before
  rewinding it.
- **Check yourself removed:** the questions under Antenna and Cable results are gone. Settings saved by
  0.1.0 still load.
- When the NanoVNA is unplugged during a check, the message says so once, then what to set by hand if its
  sweep wasn't put back.
- A file name with a line break or a direction-reversing character shows those as "?", so it can't fake a
  line of the report.
- A busy USB port: the message names NanoVNA-Saver, the usual cause.

**The handheld firmware:** unchanged since 0.1.0 (a868e0f). A test now checks that it rates chokes and
words its trim advice the same as the app.

---

## Before tagging

- [x] pyproject.toml and packaging/matchet.spec say 0.1.1.
- [x] firmware-commit.txt unchanged (a868e0f, the firmware 0.1.0 shipped).
- [ ] Tests green on GitHub for the release commit (Linux, plus the three app builds).
- Tag `matchet-v0.1.1`; the workflow makes a DRAFT; paste the above; publish by hand.
