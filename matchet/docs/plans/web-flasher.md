# Web flasher: install Matchet firmware from the downloads page

Asked 2026-12-15: a flasher on Matchet's GitHub downloads page that confirms what's connected and refuses
devices it isn't for. Decisions (user, 2026-12-15): check the chip's memory layout **and** the firmware on
it; install the firmware published with each Matchet release. The page also saves a backup of what's on
the NanoVNA first, as a download.

## How

- A GitHub Pages site for the Radio repo (`matchet/web/`), deployed when a Matchet release is
  published: the downloads, and an Install firmware section that talks to the NanoVNA in DFU mode over
  **WebUSB** (a browser feature that lets a page use a USB device the user picks).
- WebUSB is in Chrome 61+ and Edge 79+ only; Firefox and Safari don't have it and oppose it (caniuse
  and web-features, read 2026-12-15). Windows may need the WinUSB driver for the bootloader (unverified,
  as for the desktop app).
- The page ports the desktop flasher: `dfuse.py` (the STM32 bootloader's DFU protocol, AN3156) and
  `flasher.py`'s checks. Same order: check, back up, erase the program area, write, read back, leave.
- Each release builds Matchet's firmware from a pinned fork commit (`matchet/firmware-commit.txt`) and
  publishes it with the app: in SHA256SUMS.txt and the build attestation. The page installs only that file,
  served from the page's own site (no download from elsewhere), and checks its SHA-256 before USB.

## Acceptance criteria

1. **Browser:** without WebUSB the page says so (use Chrome or Edge, or the desktop app) and offers no
   install button. Downloads work in every browser.
2. **What's connected:** the browser's picker lists only the STM32 bootloader (USB 0483:df11). Then the
   page refuses, writing nothing, unless the chip's memory layout is the 2.8" H's STM32F072: 128 KB of
   flash at 0x08000000 in 2 KB pages.
3. **Its firmware:** the page reads all 128 KB and refuses, writing nothing, unless the program area
   (first 96 KB) holds NanoVNA firmware for the F072: it names "NanoVNA" and "STM32F072", and not
   "STM32F303" (the 4" H4). A blank or unknown unit is refused with the desktop app named as the way to
   recover it.
4. **Backup:** the 128 KB read in 3 (program, settings, calibration) is offered as
   `nanovna-h-backup-<date>-<time>.bin`, with its SHA-256 shown. Install stays disabled until the user
   ticks that they saved it; the page can't see the download, so it asks.
5. **The firmware file:** before any USB traffic the page checks the published file's SHA-256 against the
   release's, and the same file checks as `check_firmware` (at most 96 KB, a stack pointer in RAM,
   names the STM32F072, not the F303). Any mismatch: refused, nothing written.
6. **Writing:** only the program area's pages are erased (never mass erase, never the settings and
   calibration); the write is read back and compared; then the NanoVNA leaves DFU mode and restarts.
7. **Failure partway** (unplugged, an error status, a read-back that differs): the page says the
   NanoVNA can't start until it's installed again, to put it back in DFU mode and retry, and that the
   backup file restores everything (desktop app: Firmware, Restore).
8. **Only one run at a time;** buttons are disabled while one runs. Every message is plain text, never
   markup. No third-party scripts: the page's Content-Security-Policy allows only its own files.
9. **At your own risk** (user 2026-12-15): before Connect, the page shows every warning, and Connect
   stays disabled until the user ticks "I have read this and install at my own risk":
   - Unofficial firmware, not from the NanoVNA's maker or NanoVNA-D's author; provided as is, with no
     warranty of any kind (GPL-3.0, sections 15-16), and it may void the maker's warranty.
   - Installing firmware can leave the NanoVNA unable to start, or lose its settings and calibration;
     the backup file and DFU mode are the way back, and that's on the user.
   - Only for the 2.8" NanoVNA-H (STM32F072). Never the 4" H4 or any other device.
   - Don't unplug, switch off or let the battery run out while it runs; use a direct cable, not a hub.
   - Keep the backup file: it's the only copy of this unit's calibration.
   - Never connect a radio's output to the NanoVNA: its ports take milliwatts.
   It isn't legal advice and claims no more than this: the license's no-warranty terms and the risks.
10. **Tests:** Playwright page tests (Chromium and WebKit) against a simulated bootloader in JavaScript,
   ported from `tests/fakes.py`, for each criterion: the happy path, wrong layout, H4 firmware, blank
   flash, hash mismatch, unplug partway, read-back mismatch, an error status, no WebUSB, and nothing
   runs before the risk box is ticked.
11. **Release:** the firmware build fails the release if it's over 96 KB or doesn't name the F072; the
   site deploys only from a published release, after checking the firmware against SHA256SUMS.txt and
   its attestation.

## Security (review 2026-12-15, OWASP Top 10:2025)

The page has no server, accounts or stored data; what matters is that only what you released reaches it.
- Every Pages deploy waits for the owner's approval (github-pages environment, required reviewer), and
  only `main` or `matchet-v*` tags may deploy.
- Actions in the release, app and Pages workflows are pinned to full commit hashes (A03); Dependabot
  updates them. `tests/test_release_workflows.py` checks it.
- The deploy accepts firmware only if its attestation was signed by `matchet-release.yml` for that
  release's tag, on GitHub's runners (A08).
- A retry after a failure partway needs the same USB serial number as the backed-up NanoVNA (A06).
- The page refuses to run inside a frame (clickjacking; Pages can't send frame-ancestors) and takes links
  from release.json only to the repository (A05).
- Accepted: lookalike sites serving their own firmware; trusting GitHub and the browser.
- The owner's: GitHub account 2FA (passkey or security key); rulesets for `main` and the tags (offered).

## Status

Not published (owner, 2026-12-15): keep the code, expose nothing. GitHub Pages is off for the Radio repo and
the `matchet pages` workflow is disabled, so publishing a release deploys nothing. To publish one day:
turn Pages on (Source: GitHub Actions), `gh workflow enable matchet-pages.yml`, and publish a release (the
deploy still waits for the owner's approval).

## Open

- Enabling GitHub Pages on the Radio repo (Settings › Pages › Source: GitHub Actions) is the user's call.
- Hand test on the user's NanoVNA (macOS, Chrome) once deployed; Windows driver still unverified.
