# Developing Matchet

## Run from source

Needs Python 3.12 or newer.

```
cd ~/git/Radio/matchet
python3 -m venv .venv
.venv/bin/python -m pip install pip==26.2.2    # the venv's bundled pip is old; pip-audit flags it
.venv/bin/pip install -r requirements-dev.txt  # the command and the tests
.venv/bin/pip install -r requirements-app.txt  # the app (pywebview, and PyInstaller for builds)

.venv/bin/matchet 40m       # the command
.venv/bin/matchet-app       # the app
```

On Linux, install GTK and WebKit first (Ubuntu 24.04 package names): `sudo apt install pkg-config libcairo2-dev libgirepository1.0-dev gir1.2-webkit2-4.1`.

## Tests

```
.venv/bin/playwright install chromium webkit   # once, for the page tests
.venv/bin/pytest                               # everything that needs no hardware
```

The tests use no hardware. Replies recorded byte for byte from a real NanoVNA-H (`tests/fixtures/`) are played back through a fake serial port. `tests/fixtures/original_fw/` holds replies built from the original firmware's source, since there's no such device here. Three opt-in suites need the real thing:

```
MATCHET_HARDWARE=1 .venv/bin/pytest tests/test_hardware.py   # NanoVNA plugged in: reads, plus one 40 m scan
MATCHET_HARDWARE=1 MATCHET_LOAD=1 .venv/bin/pytest tests/test_hardware.py   # plus: 50 ohm load on PORT 1 reads SWR under 1.02
MATCHET_HARDWARE=1 MATCHET_THRU=1 .venv/bin/pytest tests/test_hardware.py   # plus: thru cable PORT 1 to 2 reads within 0.1 dB
make -C ~/git/NanoVNA-D/matchet sim OUT=/tmp/matchet-sim   # the simulator's screens, same fork commit as the unit
MATCHET_HARDWARE=1 MATCHET_SIM_SCREENS=/tmp/matchet-sim/screens .venv/bin/pytest tests/test_hardware_screens.py
                                      # Matchet's firmware, unit on Home: walks Settings and Bands, compares pixels
MATCHET_WINDOW=1 .venv/bin/pytest tests/test_window.py       # the real pywebview window (~5 s)
```

`test_window.py` is the only test that sees the page's Content Security Policy as pywebview applies it, because Playwright's `page.evaluate` bypasses the policy. Run it before calling an app change done.

| Test file | What it guards |
|---|---|
| `test_s11.py`, `test_s21.py` | The maths: S11 to impedance, SWR and return loss; S21 to loss in dB; impossible readings refused |
| `test_commands.py` | The command allowlist and whole-number arguments (T1, T2) |
| `test_device.py` | Finding the NanoVNA (never a look-alike or a CAT cable, the Windows device name, the original-firmware hint), timeouts, garbled and endless replies, unplugging, the port lock (T3, T4) |
| `test_scan.py` | Scans become readings; settings always put back; one-band rule; every reply line checked; S21 scans; calibration status; original-firmware replies |
| `test_bands.py` | Band edges (47 CFR 97.301), checked 1 Hz past each edge (T5) |
| `test_analysis.py`, `test_report.py` | Best match, bandwidth, trim advice, flat curves, and the report's order and wording |
| `test_cable.py`, `test_cable_cli.py` | Length, velocity factor, open/short, loss, the aliasing-safe sweep plan, and the `--no-antenna` gate |
| `test_balun.py`, `test_choke.py`, `test_loss.py` and their `_cli` files | The three balun tests' maths, rating boundaries, error cases and gates |
| `test_plots.py` | SVG positions checked against known answers |
| `test_cli.py` | The command end to end with a fake NanoVNA |
| `test_app_api.py` | Everything the page can call: input checks, one sweep at a time, the gates, calibration order, the port picker, the only-our-page check (T5, T7) |
| `test_page.py` | The page in Chromium and WebKit with a fake bridge: every tab, Live, locks, errors, text-not-markup, no CSP errors (T8) |
| `test_page_a11y.py`, `test_contrast.py` | Keyboard: Tab reaches every control with a focus outline; WCAG 2.2 contrast of the charts' colors |
| `test_glossary.py`, `test_page_words.py` | The words (glossary.py): the README's word for word, and every term a tab shows explained in its Words used here, with the real reports |
| `test_same_words.py` | The handheld (the fork's C source, at the pinned commit in CI) rates and words the choke and the trim as the app does |
| `test_window.py` | The real window's self-test, the navigation guard and quitting (T7, T8) |
| `test_presets.py`, `test_restricted.py`, `test_firmware_tables.py` | Band presets, the 47 CFR 15.205(a) notice (never a refusal), and the firmware's tables generated from the same data |
| `test_antenna_type.py`, `test_multiband.py`, `test_calibration_range.py` | Antenna-type advice, several bands in one run, what the NanoVNA is calibrated for |
| `test_match.py`, `test_feedline.py`, `test_fault.py`, `test_touchstone.py` | Matching networks, seeing through the coax, distance-to-fault, `.s1p` files |
| `test_stock_screen.py`, `test_app_nanovna_view.py`, `test_page_traces.py` | The NanoVNA view: the stock screen's layout and traces |
| `test_dfuse.py`, `test_usb_dfu.py`, `test_flasher_file.py`, `test_flasher_install.py`, `test_flash_cli.py`, `test_app_flash.py`, `test_page_firmware.py` | Installing firmware: the DFU protocol, which files are accepted, backup first, never the calibration area, read-back, restore (T10) |
| `test_guards.py` | Tests get a temporary home folder and can't reach real USB |
| `test_notices.py` | The packaged app's third-party license notices |
| `test_hardware.py`, `test_hardware_dfu.py` | The real NanoVNA (opt-in) |
| `test_hardware_screen.py` | The hardware check's screen helpers: `capture rle` decoding (PackBits rows, palette; plain `capture` refused, it locks the NanoVNA up), the simulator's screens seen through the same palette, its own command allowlist (capture rle, touch, release; never in the app's), on-screen whole-number taps (T1, T2) |
| `test_hardware_screens.py` | Matchet's handheld screens on the unit against the simulator (opt-in) |

GitHub Actions runs the tests on every push that touches this folder (`.github/workflows/matchet-tests.yml`, Python 3.12 and 3.15), then `pip-audit`. Gitleaks scans the whole repository for committed secrets.

**Lessons learned:**
- Test doubles must mirror the real library's behavior. pywebview fills `window.pywebview.api` *after* creating it.
- `Api(connect=None)` is the only safe double for input-only tests. `Api(ports=lambda: [])` can still reach a real device.
- Page tests that call `requestSubmit()` must wait for the fake bridge to be ready first.
- `pyproject.toml` already selects both browsers, so don't pass `--browser` on the command line. That doubles the runs; use `-o addopts="--browser chromium"` instead.

## Building and releasing

PyInstaller builds only for the system it runs on, so GitHub Actions builds all three on every push that touches the app (`.github/workflows/matchet-app.yml`). Each build must pass `--self-test` (open the window, confirm it reached Python, close) and `pip-audit` on what it ships.

To build locally:

```
.venv/bin/pyinstaller --noconfirm packaging/matchet.spec   # dist/Matchet.app (Mac) or dist/Matchet/
dist/Matchet.app/Contents/MacOS/Matchet --self-test       # exits 0 if the window reached Python
```

On Windows, `ISCC.exe /DAppVersion=0.1.0 packaging\matchet.iss` wraps the build in the installer (needs [Inno Setup](https://jrsoftware.org/isinfo.php) 6).

**Releases.** Push a tag like `matchet-v0.1.0` (or `matchet-v0.1.0-beta.1` for a prerelease). `.github/workflows/matchet-release.yml` then:
1. refuses the tag if its version doesn't match `pyproject.toml` and `packaging/matchet.spec`;
2. builds all three platforms and runs their self-tests;
3. runs the Windows download check;
4. attests the builds;
5. creates a **draft** release with `SHA256SUMS.txt`.

Nothing is public until you publish the draft.

**Why Windows uses an installer, not a zip.** Windows marks a downloaded zip as coming from the internet, and Explorer copies that mark onto every extracted file. .NET then refuses to load the window's library ("Failed to resolve Python.Runtime.Loader.Initialize"). Files written by an installer don't get the mark. `.github/workflows/windows-download-check.yml` proves this on every release.

**Third-party licenses.** `packaging/notices.py`, run by matchet.spec after its Analysis, traces every bundled file to where it came from (a Python package's license file; Python's own license page, `licenses/python-3.12.txt`, which also covers the OpenSSL, libffi, expat and zlib Python carries; on Linux the Debian package's copyright file) and writes `THIRD-PARTY-NOTICES.txt` into the app. libusb (LGPL 2.1) gets its license and source link, and stays a separate replaceable file (folder build). A file nothing covers stops the build, naming it. Packages that ship no license file have a copy in `packaging/licenses/<name>-<version>.txt`, taken from their source (pyserial, the PyObjC ones, proxy-tools; proxy-tools' metadata says MIT but its repo's LICENSE.txt is BSD, copied as is); a version bump without one fails the build. The Python notice is per minor version: moving the build off 3.12 needs that version's Doc/license.rst. The first CI run (2026-12-15) found what shouldn't ship at all, now left out in matchet.spec: on Windows the Universal C Runtime DLLs (part of Windows 10/11), copied from a Java install on the runner's PATH; on Linux every icon theme on the runner, Chrome's and Edge's logos included (now only GTK's Adwaita, English only), and GPLv3 libreadline (the `readline` module, unused by a window). System-built indexes (`icon-theme.cache`, `mime.cache`, `giomodule.cache`) need no notice.

**The icon** is drawn once in `packaging/icon.svg`. After changing it, run `.venv/bin/python packaging/make_icons.py` on a Mac and commit the regenerated `Matchet.icns` and `Matchet.ico`.

## How the app is put together

pywebview shows `src/matchet/ui/index.html` from a `file://` address, and the page calls Python through pywebview's bridge (`window.pywebview.api`). The command (`cli.py`) and the app (`app.py`) share the same measurement code (`measure.py`).

There's no web server, so no web page in your browser can reach the NanoVNA. The Content Security Policy is `script-src 'self' 'unsafe-eval'; style-src 'self'`. pywebview needs the eval: it builds its bridge with `new Function`. See [security.md](security.md) for the threat model.

| Module | Job |
|---|---|
| `device.py` | Find the port, open it, talk to the `ch>` shell with timeouts and checks |
| `commands.py` | The allowlist and command framing |
| `scan.py` | Sweep a range, read it into readings, put the settings back |
| `s11.py`, `s21.py` | Reflection and transmission maths |
| `analysis.py`, `report.py`, `plots.py` | Antenna analysis, report wording, SVG plots |
| `cable.py`, `balun.py` | The cable and balun tests |
| `bands.py` | Amateur band edges (47 CFR 97.301(a), (b)) |
| `measure.py` | Shared input checks and measurements for the command and the app |
| `app.py`, `ui/` | The app's Python side and its page |
| `presets.py`, `restricted.py` | Band presets (ham bands plus common services) and the restricted-band notice |
| `antenna.py`, `match.py`, `feedline.py`, `fault.py` | Antenna-type advice, matching networks, seeing through the coax, distance-to-fault |
| `touchstone.py` | Saving and opening `.s1p` files |
| `stock_screen.py` | The NanoVNA view (what the stock screen would draw) |
| `flasher.py`, `dfuse.py`, `usb_dfu.py` | Installing firmware: the steps, the STM32 DFU protocol, and the USB side (pyusb with libusb) |
| `firmware_tables.py` | Writes the firmware's C tables from `presets.py` and `restricted.py`, so the NanoVNA and the app agree |
| `settings.py` | The app's one file, `settings.json` (More detail open or closed, the NanoVNA view and its traces, approved USB IDs) |

## NanoVNA compatibility

Checked against the firmware sources on 2026-11-17 ([DiSlord/NanoVNA-D](https://github.com/DiSlord/NanoVNA-D), [hugen79/NanoVNA-H](https://github.com/hugen79/NanoVNA-H), [ttrftech/NanoVNA](https://github.com/ttrftech/NanoVNA)):

- **hugen79 and DiSlord firmware** report USB ID 0483:5740 with the product name "NanoVNA-H" (or "NanoVNA-H4" on H4 builds), so Matchet finds them by name.
- **Original firmware (ttrftech)** uses the same ID but keeps ChibiOS's default name, "ChibiOS/RT Virtual COM Port". Its shell matches what Matchet needs: the `ch> ` prompt, echo, `sweep` alone printing `start stop points`, `scan START STOP POINTS MASK`, and 101 points. So Matchet names such a port in the not-found message, but never opens it unasked (T3).
- **NanoVNA V2 / V2 Plus4 / LiteVNA** speak a binary register protocol instead of a text shell ([scopehal VNA drivers](https://hansemro.github.io/scopehal-docs/section-vna-drivers.html), [LiteVNA user guide](https://www.rcscomponents.kiev.ua/datasheets/LiteVNA_User-Guide.pdf)). Supporting them would need a second driver.
- **NanoVNA-F series:** not checked. A forum report says `scan` was disabled in at least one build. The output of `version`, `info` and `help` from an owner would settle it.

## Design decisions

- **Python with pyserial** (2026-11-15). The NanoVNA's USB port is a serial port with a text shell, and the maths is a few formulas. Python matches the other Radio tools. Alternatives considered: NanoVNA-Saver (shows plots but doesn't explain them) and TypeScript with Web Serial (browser-first).
- **pywebview + PyInstaller** for the app, like ft8-forecast. GTK on Linux: it's the WebKit engine the page tests run in, and the build is much smaller than with Qt.
- **Any range may be swept** (user, 2026-12-14; before, antenna sweeps stayed inside one amateur band). The signal is tiny, but into an antenna it's on the air, so a sweep touching a restricted band (47 CFR 15.205(a)) gets a notice to keep it brief, never a refusal. Wide test sweeps (cable, balun) still need you to confirm no antenna is connected, for correct readings.
- **Versions** are pinned and checked on PyPI, each at least two weeks old (pyserial 3.5, pytest 9.2.0, pip-audit 2.10.1 as of 2026-11-15).

## Next

- **Hardware checks still to do:** the balun tests (needs resistors and a second identical transformer), the two-port calibration with the kit's thru connector, a cable of known length for accuracy, and the EFHW's flat SWR on 40 m. (beta.14 checked by hand on Windows 2026-11-17: found the NanoVNA and swept. beta.15, 2026-11-18, changes only the port picker for devices whose name Windows can't read and one status-line wording, so that check still stands. The Linux build is checked only in CI.)
- **Hand checks of the Firmware tab and Matchet's firmware (2026-12-15):** every install so far went through `matchet flash` (the same flasher underneath); one install from the app's Firmware tab is still to do. NanoVNA-Saver against Matchet's firmware isn't checked.
  - Checked on the unit: Settings › Touch calibration (after the fix for a tap starting it with the finger still down), the battery, the power-on screen, smooth scrolling, `reset dfu` over USB.
  - Not yet: the calibration wizard (its raw "reads like" limits are judgement, and its accuracy with a 50 ohm load), the 2:1 bandwidth, Settings › Firmware update. The app's DFU steps (flasher.py `DFU_STEPS`) warn against entering DFU from the firmware's menu, written for NanoVNA-D's; whether Matchet's own entry is safe waits on that check.
  - Program space: 91,768 of 98,304 bytes (6,536 left) at fork f922116. With the SD card (`MATCHET_SD=1`) it no longer fits (1,064 bytes over); CI warns.
- **Noted, not planned (user, 2026-12-06):** before/after compare (part B of docs/plans/multiband-and-compare.md: save each sweep as .s1p, compare a later sweep with it). The user doesn't want it built now; kept on record.
- **Later:** saving sweeps for antenna-model to compare with its predictions. (Distance-to-fault was built 2026-12-06: docs/plans/distance-to-fault.md.)
