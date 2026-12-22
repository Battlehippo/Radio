# Matchet

Matchet reads your NanoVNA over USB and tells you, in plain words, what it measured:

- **Antennas:** where the best match is on a band, how much to trim, and whether you need a tuner (and what kind) at your frequency.
- **Coax:** a cable's length (or velocity factor), what's at the far end, and its loss.
- **Baluns and ununs:** a transformer's match on each HF band, a choke's choking impedance, and through loss.

Every number comes with a line explaining it, so over time you learn to read the NanoVNA's own screen too. It's an app for macOS, Windows and Linux, plus a command-line tool, and [firmware for the NanoVNA-H itself](#matchet-on-the-nanovna-itself) that puts the same help on its own screen.

*The name:* match + hatchet. You get a good match by trimming: sweep, cut a little, sweep again, and Matchet tells you how much to cut each time.

## The words

- **SWR:** Standing wave ratio: how well what's connected matches the 50-ohm coax. 1.0 is a perfect match; the higher it is, the more of the radio's power comes back.
- **Return loss:** How far below the outgoing signal the echo is, in dB. Higher is better: SWR 2.0 is 9.5 dB, SWR 1.5 is 14 dB.
- **Impedance (R + jX):** What an antenna, cable or part looks like to the radio, in ohms. R, the resistance, takes power (radiated, or turned into heat); X, the reactance, stores it and hands it back. A perfect match is 50 ohms with no X.
- **Velocity factor:** How fast a signal travels along a cable compared with light in free space: about 0.66 in solid coax such as RG-58, 0.85 in LMR-400. It makes a cable electrically longer than it measures.
- **S11:** The part of the NanoVNA's test signal that comes back into PORT 1, and its timing (phase). SWR, return loss and impedance are all worked out from it.
- **S21:** The part of the test signal that leaves PORT 1 and arrives at PORT 2: what passes through something, such as a choke.
- **Balun:** Balanced to unbalanced: joins coax (unbalanced) to a balanced antenna such as a dipole, sometimes changing the impedance too.
- **Unun:** Unbalanced to unbalanced: a transformer that changes the impedance, such as the 49:1 that brings an end-fed half-wave's few thousand ohms down to about 50.
- **Choke:** Also called a current balun: coax wound through ferrite, or coiled, so it blocks current flowing on the outside of the coax's shield. Without one, the coax can radiate and carry RF back to the radio.

The app says the same: each tab has a folded **Words used here** with the terms it shows.

## Works with

| NanoVNA | Works? |
|---|---|
| **NanoVNA-H, NanoVNA-H4** with hugen79 or DiSlord firmware (most sold today) | Yes, found automatically. Tested on a NanoVNA-H, firmware 1.2.43, on macOS and Windows. |
| **Original NanoVNA** firmware (edy555/ttrftech) | Should work, but it's not found automatically: its USB name is generic. Matchet names the port it might be; choose it in the app's port picker or give `--port`. Not tested on hardware. |
| **Clones with a generic USB chip** (such as the CH340) | Yes: choose it once in the app's port picker, or give `--port`. |
| **NanoVNA V2, V2 Plus4, LiteVNA** | No. They use a different (binary) protocol. Matchet doesn't detect them and sends them nothing. |
| **NanoVNA-F, F V2, F V3** | Unknown: different firmware, not checked. |

At most 101 points per sweep, the limit on most firmware. Firmware sources checked 2026-11-17; see [docs/development.md](docs/development.md#nanovna-compatibility).

## Install

Download from the [Releases page](https://github.com/Battlehippo/Radio/releases): choose the newest release named **matchet** (this repository also holds other radio tools) and download only the `matchet-` file for your computer. You don't need the "Source code" links.

The builds aren't code-signed, so your computer warns the first time:

- **Windows:** run `matchet-Windows-Setup.exe`. No administrator rights needed. If SmartScreen says "Windows protected your PC", choose **More info → Run anyway**.
- **macOS** (Apple Silicon, M1 or newer): open the `.dmg` and drag **Matchet** onto **Applications**. The first open is blocked: go to **System Settings → Privacy & Security** and click **Open Anyway**. On an Intel Mac, [run it from source](docs/development.md#run-from-source).
- **Linux:** `tar -xzf matchet-Linux.tar.gz`, then run `Matchet/Matchet`. It needs WebKitGTK, which most desktops have.

**Check the download (optional).** Compare it against `SHA256SUMS.txt` from the release:

```
shasum -a 256 -c --ignore-missing SHA256SUMS.txt    # macOS
sha256sum -c --ignore-missing SHA256SUMS.txt        # Linux
Get-FileHash matchet-Windows-Setup.exe             # Windows PowerShell
```

With the GitHub CLI, `gh attestation verify <file> -R Battlehippo/Radio` also proves GitHub Actions built the file from that release's tag. For version 0.2.1 and earlier, use `-R Battlehippo/Radio`: those were built before this account was renamed.

## Safety first

- **Never connect a radio to the NanoVNA.** Its ports handle milliwatts; a transmitter's output can destroy it.
- **The NanoVNA transmits a tiny signal while it sweeps.** Into an antenna, that's on the air. Any range may be swept. The presets are the amateur bands plus common services (LoRa 915, airband, ADS-B, marine VHF, NOAA weather, CB, MURS, GMRS/FRS, FM broadcast). A sweep that touches a restricted band (47 CFR 15.205(a)) prints a notice to keep it brief; it isn't refused. Cable and balun tests sweep far outside the bands, so Matchet refuses to run them until you confirm no antenna is connected.
- **Your NanoVNA's settings are put back** after every sweep. Sweeping never saves to or erases the NanoVNA's memory, and a calibration from the app lasts only until you switch the NanoVNA off.
- **Only the Firmware tab (and `matchet flash`) writes to the NanoVNA,** and only when you press Install or Restore. It first copies the whole memory to a backup file on your computer, and it never writes the part that holds your saved calibrations.

## Using the app

Plug in the NanoVNA. The header says **NanoVNA connected** when Matchet has found it.

| Tab | What it does |
|---|---|
| **Antenna** | Choose a band (or type a target frequency, such as `146.52`) and press **Sweep**. Fill in **Antenna length** if you know it, so the trim in inches is from your antenna rather than an estimate. Set **Antenna type** (dipole, end-fed half-wave with its main band, quarter-wave vertical, or fixed) for advice that fits it and an estimate of where it should be resonant. **NanoVNA calibrated for** says what the NanoVNA is calibrated for (it can't report that itself; the Calibrate tab fills it in), so a band outside it is reported as not calibrated. If the NanoVNA is disconnected, it goes back to Not set: switched back on, the NanoVNA uses its saved calibration. You get a short report of what to do (trim, tuner need, the 2:1 and 3:1 ranges), an SWR plot with those ranges shaded, and a Smith chart. The explanations are under **More detail**, which stays open if you leave it open. **Live (repeat)** sweeps again and again while you trim. Tick **More than one band** (or press **All HF**) to sweep several bands in one run, with a summary of each band's best match and tuner need first; **Stop** finishes the band being swept. Where the SWR is too high, the report suggests a **matching network** (a coil and a capacitor) that would bring it down at your frequency. After a cable check of the antenna's coax, **See through the coax** takes the cable out of the readings, so you see the antenna itself. **Save file…** keeps a sweep as a Touchstone `.s1p` file (what other NanoVNA software opens), and **Open file…** reads one back for the same report. **Keep as reference** holds a sweep (or an opened file) so later sweeps of that band, Live included, draw it dashed and start with how the best match moved: sweep, trim, sweep again. **Clear reference** drops it, and so does sweeping another band; it's never saved. |
| **Cable** | Remove the antenna, leave the cable's far end open or shorted, tick **No antenna connected**, and give the velocity factor (to get the length) or the length (to get the velocity factor). **Coax type** fills in a typical velocity factor (RG-316, RG-58, RG-8X, RG-213, LMR-400); type your cable's own value from its data sheet if you have it. The report and plot also show where along the cable the signal echoes back (distance-to-fault): a bad connector or damage partway along shows as an echo before the far end. With the 50-ohm load on the far end and the velocity factor given, any echo is a fault. |
| **Balun** | Test a transformer with a resistor of 50 × its ratio on the output, a choke's impedance, or through loss. The tab shows the wiring for each test. |
| **Calibrate** | Walks you through open, short and load (and optionally isolation and thru for two-port tests) for the band you'll measure, using the kit that came with the NanoVNA. |
| **Firmware** | Installs firmware on a 2.8" NanoVNA-H: Matchet's own, or a [NanoVNA-D](https://github.com/DiSlord/NanoVNA-D/releases) build for the H (it refuses a file that doesn't name the H's chip, including the 4" H4's). Put the NanoVNA in DFU mode (the steps are on the tab), **Choose file…**, then the release's SHA-256 (download `SHA256SUMS.txt` from the release into the same folder as the firmware and it's filled in for you; a file that doesn't match it is refused) or tick **I know where this file came from**, and press **Install**. It backs up the whole memory first (to Documents/Matchet/NanoVNA backups), keeps your calibrations, checks what it wrote, and shows the version the NanoVNA reports afterwards. **Backup only** and **Restore a backup…** do just that (Restore opens in the backups folder, says which firmware the backup holds and when it was saved, and asks first: its calibrations and settings come back too); if an install fails, **Restore this backup** puts back what was there. The NanoVNA's own installer is in a part of its memory that's never written, so a failed install can always be tried again. |

**Show NanoVNA screen** (on the Antenna tab) draws what the NanoVNA's own screen would show for the last sweep, with **NanoVNA traces** to pick the four traces as on the NanoVNA (SWR, Smith, phase, R, X and the rest), so you can learn to read it.

**Keyboard and screen readers:** every control is reached with Tab, and the arrow keys move between the tabs (Antenna, Cable…). On a Mac, Tab stops only at text fields unless System Settings › Keyboard › **Keyboard navigation** is on; Option-Tab reaches everything either way. Each chart has a text description a screen reader reads out, such as "40m: SWR from 7.000 to 7.300 MHz, lowest 1.3 at 7.150 MHz", and the report under it says everything the charts show.

**Not found?** If the header says no NanoVNA was found, it lists your USB serial ports under **Is your NanoVNA one of these?** To see which port is the NanoVNA, unplug it and plug it back in. Choose only the NanoVNA: commands sent to a radio's cable could change the radio's settings. Also check that the USB cable carries data; a charge-only cable leaves the NanoVNA invisible.

**Known limits:** on a Mac, the app's memory grows the longer **Live** runs, about 7 MB a minute (measured 2026-12-17), and stopping Live doesn't give it back. Quitting and reopening Matchet does. The cause is in the libraries the window is built on (macOS's WebKit keeps every answer pywebview hands it), not in your sweeps. Not yet measured on Windows or Linux.

## Using the command line

The same measurements without the window. To install it, see [Run from source](docs/development.md#run-from-source).

```
matchet 40m                                   # sweep 40 m; trim advice for the middle of the band
matchet 40m --target 7.074                    # trim advice for the FT8 frequency
matchet 20m --antenna-length 16ft             # trim in inches from your antenna's real length
matchet 10m --antenna efhw --main-band 40m    # an end-fed cut for 40 m, on 10 m
matchet 40m 20m 15m 10m                       # several bands, one scan each, with a summary first
matchet hf --antenna efhw --main-band 40m     # every HF band (160-10 m): where does it match?
matchet hf --calibrated hf-wide               # say what the NanoVNA is calibrated for: bands outside it are marked
matchet 915                                   # a frequency: sweeps its band (33 cm)
matchet 40m --compare output/40m-20261217-140102.s1p  # how the best match moved since that sweep
matchet cable --no-antenna --vf 0.66          # cable length from the velocity factor
matchet cable --no-antenna --length 50ft      # velocity factor from a known length
matchet cable --no-antenna --vf 0.66 --out plots  # echo plot (distance-to-fault) saved in plots/
matchet balun --no-antenna --ratio 49:1       # 49:1 unun with a 2450-ohm resistor on the output
matchet balun --no-antenna --choke            # current balun's choking impedance
matchet balun --no-antenna --loss direct      # through loss of one item (or back-to-back for a pair)
matchet flash firmware.bin --sha256 HEX       # install firmware (NanoVNA in DFU mode), backing up first
matchet flash --backup-only                   # only save a backup of the NanoVNA's memory
matchet flash --restore BACKUP.bin            # put a backup back
```

Options: `--points 2-101` (default 101), `--port /dev/cu.usbmodem4001` or `--port COM3` if it can't find the NanoVNA, and `--out FOLDER` for the SVG plots and the readings (default `output/`). Every band sweep saves its readings there as a `.s1p` file too, for `--compare` later. Bands: 160m, 80m, 40m, 30m, 20m, 17m, 15m, 12m, 10m, 6m, 2m, 1.25m, 70cm, 33cm, 23cm. Exit code `0` means it measured; `2` means an error, explained in one line.

Example report (a made-up antenna that's a little long):

```
40m: best match SWR 1.00 at 7.051 MHz (excellent)
Shorten the antenna about 1.4% to move the best match to 7.150 MHz.
  This assumes an antenna you can trim (a wire dipole or end-fed, or an adjustable whip): ...

Across the band: 7.000 MHz SWR 1.81 | 7.150 MHz SWR 3.03 | 7.300 MHz SWR 10.52
  SWR (standing wave ratio) says how well the antenna matches your 50-ohm coax: ...
```

The answer comes first. Indented lines explain the line above them.

## Matchet on the NanoVNA itself

Matchet also comes as firmware for the **2.8" NanoVNA-H**, so the NanoVNA explains itself with no computer. It's built on [NanoVNA-D](https://github.com/DiSlord/NanoVNA-D) (GPL), in [Battlehippo/NanoVNA-D](https://github.com/Battlehippo/NanoVNA-D/tree/matchet-1.2.46), branch `matchet-1.2.46`, folder `matchet/`. Install it from the app's **Firmware** tab, which keeps a backup of what was there.

- **Home:** Bands, Check all bands, Test balun, Cable check, **Chart** and **Settings**, and the battery as a rough percent (100%, 75%, 50%, 25% or 0%, from its voltage on NanoVNA-D's 3.2-4.1 V scale; red under 3.3 V). A lithium cell's voltage can't say its charge more closely than that.
- **Bands:** pick a band for its **Chart** (the best SWR, big, which way and about how much to trim for a dipole, vertical or end-fed, and the SWR graph; its second button switches to the Smith chart, its third is the antenna type, starting on Dipole for the ham bands 160m to 6m and Other elsewhere (an HT's, a whip's or a module's antenna), its fourth is **Field**: the whole screen green, yellow or red for the SWR at the cursor, the SWR big in the middle with GOOD, CLOSE or HIGH under it, swept live, for tuning outdoors; tap to go back), or **Calibrate**: open, short and load, and optionally a thru (a short cable between the ports, for port 2 tests), saved to the slot for that range (HF, VHF, UHF, LoRa/33cm, or the band alone). It checks each part against the others (a LOAD taken as the OPEN in step 1 is caught at step 2, which sends you back to step 1), says what a wrong one reads like and to screw it on fully, and shows what the slot holds before replacing it. Each sweep then uses the saved calibration that covers it.
- **Colors:** green under 1.5, yellow 1.5 to 3.99 (most tuners still match 3:1), red from 4, on every screen.
- **Touch or jog:** everything works with either. Tap a band to open it; **More above** and **More below** page the list. Tap the SWR graph to move the cursor. On Home's chart setup, **-** and **+** step Start, Stop and Step, and a tap on Start's or Stop's value opens a number pad to type it in MHz (7.074, 146.52).
- **Check all bands:** sweeps every HF (or VHF/UHF) band in turn and lists each band's best SWR and which way it's off.
- **Test balun** and **Cable check:** the app's balun tests (transformer, choke, through loss direct or back to back) and cable test, on the NanoVNA. The choke and loss tests use PORT 2 and need a calibration with step 4 (THRU); without one they still run, with a red warning.
- **Chart from Home:** the SWR or Smith chart over any range from 600 Hz to 2.7 GHz (Start, Stop and Step), like the NanoVNA's own charts, with a cursor showing the frequency, SWR and R + jX.
- **2:1 bandwidth** on every SWR chart: a green bar under the graph where the SWR is 2 or less, and how wide that is ("2:1 158 kHz", or "2:1 whole band").
- **Settings:** touch calibration, and **Firmware update** to put the NanoVNA in DFU mode for the app's Firmware tab (it asks first), so you never need to open the case.
- Use the jog switch or the touch screen; hold the jog tilted to keep moving. Sweeps that touch a restricted band (47 CFR 15.205) say so, and nothing is refused.
- No SD card needed: Matchet's build leaves the card's support out to make room. (A build with it, `MATCHET_SD=1`, no longer fits the NanoVNA-H's program space.)
- NanoVNA-D's USB commands for sweeping, reading, calibrating and saving stay, so computer software can still connect: checked with the Matchet app; NanoVNA-Saver 0.7.3 connects and sweeps (tried 2026-12-16; don't use its Screenshot button: it can lock up the NanoVNA, stock NanoVNA-D too, until it's switched off and on). Left out to make room: those that set up NanoVNA-D's own screen (trace, marker, edelay, s21offset, measure, refresh, transform, smooth, color, threshold), touchcal and touchtest (Settings does it), and time, dump, usart, usart_cfg, scan_bin and config.

Each Matchet release publishes the firmware (`matchet-firmware-H.bin`, built by the release from the fork commit in `firmware-commit.txt`, in its SHA256SUMS.txt and build attestation). It's unofficial firmware with no warranty: you install it at your own risk. A web flasher that installs it from Chrome or Edge is built and tested in `web/` ([plan](docs/plans/web-flasher.md)) but deliberately not published: no page serves it. The fork's GitHub Actions build and check it on every change, and the screens are tested in a simulator (see its `matchet/` folder). To go back, install a stock NanoVNA-D release, or restore your backup, from the app's Firmware tab.

## Reading a NanoVNA: the short version

On PORT 1, the NanoVNA measures **S11**: how much of its test signal comes back, and with what timing (phase). Everything on its screen is S11 redrawn:

| On the screen | What it means | A good antenna |
|---|---|---|
| **SWR** | How well the antenna and coax are matched; 1.0 is perfect | Under 1.5 where you operate; 2.0 is usable |
| **Return loss** (dB) | How far below the outgoing signal the echo is | Higher is better: 14 dB = SWR 1.5, 9.5 dB = SWR 2.0 |
| **R + jX** (impedance) | R: resistance, the part that radiates (or heats). X: reactance, energy stored and returned. +jX: too long; −jX: too short | R near 50, X near 0 |
| **Smith chart** | S11 itself, plotted: the center is a perfect match, the edge is total reflection | The trace passes near the center |

**Resonance** is where X crosses 0. It's often near the lowest SWR, but not exactly at it. Matchet gives trim advice from the lowest SWR; [docs/how-it-works.md](docs/how-it-works.md) explains why, and how each test works.

## More

- [How it works](docs/how-it-works.md): the measurements and the reasoning behind the advice.
- [Development](docs/development.md): run from source, tests, building and releasing, design decisions, what's next.
- [Security](docs/security.md): the threat model.

## License

The Matchet app is under the MIT License (the repository's [LICENSE](../LICENSE)).

- **Matchet's firmware for the NanoVNA** is a separate program, in [Battlehippo/NanoVNA-D](https://github.com/Battlehippo/NanoVNA-D/tree/matchet-1.2.46): a modified NanoVNA-D, under the GNU GPL version 3 or later. The app talks to it over USB and installs it, but doesn't contain it.
- **The NanoVNA view** draws the stock screen with Matchet's own code; only the sizes, scales and colors come from NanoVNA-D.
- **The packaged app** (installers and `.app`) also contains libraries under their own licenses. Among them: Python (PSF License), pywebview, pyserial and pyusb (BSD), libusb-package (Apache 2.0), and the **libusb** library it carries for the Firmware tab (**GNU LGPL 2.1**; source at [libusb.info](https://libusb.info)). On Windows, pythonnet; on Linux, PyGObject, pycairo and the GTK libraries. Their license texts are in `THIRD-PARTY-NOTICES.txt` inside the packaged app (from the next release), made at build time from what that build contains.

