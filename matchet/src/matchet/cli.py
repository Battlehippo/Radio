"""matchet BAND: sweep an antenna across a band, preset or frequency and explain what the NanoVNA measured.

Exit codes: 0 measured (whatever the antenna's SWR), 2 the measurement couldn't be made (no
NanoVNA, a device problem) or the command was used wrongly.
"""

import argparse
import re
import sys
import time
from datetime import datetime
from pathlib import Path

from serial.tools import list_ports

from matchet.antenna import TYPES
from matchet.bands import BANDS, WIDE, band_range
from matchet.device import DeviceError, NanoVNA, find_port
from matchet.flasher import (DFU_STEPS, DfuError, FirmwareError, FlashError, Flasher, check_backup, check_firmware,
                             running_now)
from matchet.balun import CONNECTIONS, RATIOS
from matchet.compare import check_overlap, since_reference
from matchet.measure import (PRESET_NAMES, SECONDS_PER_BAND, BandMeasurement, band_for_target, check_bands, measure_band,
                              measure_bands, measure_cable, measure_choke, measure_loss, measure_transformer)
from matchet.plots import fault_svg, smith_svg, swr_svg
from matchet.restricted import restricted_notice
from matchet.s11 import reading
from matchet.scan import MAX_POINTS
from matchet.touchstone import read_s1p_file, write_s1p



def connect(port: str | None) -> NanoVNA:
    return NanoVNA.open(port or find_port(list_ports.comports()))


def open_dfu():
    """The NanoVNA in DFU mode. pyusb is loaded only for `matchet flash`, not for every command."""
    from matchet.usb_dfu import open_dfu as open_usb_dfu
    return open_usb_dfu()


def main(argv: list[str] | None = None, connect=connect, open_dfu=open_dfu) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if argv[:1] == ["flash"]:
        return _flash(argv[1:], connect, open_dfu)
    if argv[:1] == ["cable"]:
        return _cable(argv[1:], connect)
    if argv[:1] == ["balun"]:
        return _balun(argv[1:], connect)
    parser = argparse.ArgumentParser(
        prog="matchet", description="Sweep an antenna across a band, preset or frequency and explain the NanoVNA's readings.",
        epilog="To check a coax cable instead: matchet cable --help. A balun or unun: matchet balun --help")
    parser.add_argument("band", nargs="+",
                        help=f"one or more bands or presets: {', '.join(PRESET_NAMES)}; or hf for every HF band; "
                             "or one frequency in MHz, e.g. 915, to sweep its band or preset and trim for it "
                             "(any other frequency: 3%% each side)")
    parser.add_argument("--target", metavar="MHZ", help="frequency to trim for, e.g. 7.074 (default: the band's middle)")
    parser.add_argument("--antenna-length", metavar="LENGTH",
                        help="the antenna's length, e.g. 66ft or 20.1 (meters), for the trim in inches "
                             "(default: estimated for a half-wave wire)")
    parser.add_argument("--antenna", choices=TYPES,
                        help="what kind of antenna it is, for trim advice that fits it and where it should be resonant "
                             "(efhw: end-fed half-wave; fixed: one you can't trim)")
    parser.add_argument("--main-band", choices=BANDS, metavar="BAND",
                        help="for --antenna efhw: the band it was cut for, e.g. 40m")
    parser.add_argument("--calibrated", choices=[*BANDS, "hf-wide"], metavar="BAND",
                        help="what the NanoVNA is calibrated for: a band, or hf-wide (1.8-54 MHz); the NanoVNA can't "
                             "report it, and bands outside it are marked as not calibrated")
    parser.add_argument("--points", type=int, default=MAX_POINTS, help=f"2 to {MAX_POINTS} (default {MAX_POINTS})")
    parser.add_argument("--port", help="the NanoVNA's serial port, if matchet can't find it")
    parser.add_argument("--out", type=Path, default=Path("output"),
                        help="folder for the SVG plots and the readings (.s1p) (default: output)")
    parser.add_argument("--compare", type=Path, metavar="FILE",
                        help="an earlier sweep's .s1p file (e.g. one this command saved): says how the best match "
                             "moved since then, and draws it dashed")
    args = parser.parse_args(argv)
    args.calibrated = WIDE if args.calibrated == "hf-wide" else args.calibrated
    try:
        if args.band != [args.band[0]] or args.band == ["hf"]:
            if args.compare is not None:
                raise ValueError("--compare is for one band: compare each band's sweep on its own")
            return _bands(args, connect)
        band, target = args.band[0], args.target
        if re.fullmatch(r"[0-9.]+", band):  # a frequency: its band or preset, trimmed for it
            if target is not None:
                raise ValueError(f"{band} is already the target; give a band with --target, or the frequency alone")
            band, target = band_for_target(band), band
        reference = _reference(args.compare, band)  # read and checked before connecting
        _notice(band)
        measured = measure_band(band, target, args.points, connect, args.port, antenna_length=args.antenna_length,
                                antenna_type=args.antenna, main_band=args.main_band, calibrated_for=args.calibrated)
        if reference:
            print("\n".join(since_reference(reference, measured.readings)), end="\n\n")
        print(measured.report, end="")
        *plots, readings = _save_plots(measured, args.out, reference)
        print(f"\nPlots: {', '.join(str(p) for p in plots)}\nReadings: {readings}")
        return 0
    except (DeviceError, ValueError, OSError) as error:
        print(f"matchet: {error}", file=sys.stderr)
        return 2


def _reference(path: Path | None, band: str):
    """--compare's file as readings, refused (ValueError) unless it overlaps the band: before connecting."""
    if path is None:
        return None
    readings = [reading(hz, s11) for hz, s11 in read_s1p_file(path)]
    try:
        start, stop = band_range(band)
    except ValueError:
        return readings  # not a band: measuring it says so
    check_overlap(readings, start, stop)
    return readings


def _notice(band: str) -> None:
    """The 47 CFR 15.205 notice, if this band's sweep touches a restricted band (never a refusal)."""
    try:
        notice = restricted_notice(*band_range(band))
    except ValueError:
        return  # not a band: measuring it says so
    if notice:
        print(notice, file=sys.stderr)


def _bands(args, connect) -> int:
    """Several bands: the summary, each band's report, then every plot. Exit 2 if it stopped partway."""
    bands = check_bands(args.band)
    if args.target is not None:
        raise ValueError("--target is for one band; with several, each band's trim aims at its middle")
    print(f"Sweeping {len(bands)} bands, about {SECONDS_PER_BAND:g} s each.", file=sys.stderr)
    for band in bands:
        _notice(band)
    run = measure_bands(bands, args.points, connect, args.port, antenna_length=args.antenna_length,
                        antenna_type=args.antenna, main_band=args.main_band, calibrated_for=args.calibrated)
    print(run.summary)
    for measured in run.measured:
        print("=" * 72, measured.report, sep="\n", end="\n")
    saved = [_save_plots(measured, args.out) for measured in run.measured]
    print(f"Plots: {', '.join(str(p) for *plots, _ in saved for p in plots)}")
    print(f"Readings: {', '.join(str(readings) for *_, readings in saved)}")
    if run.failed:
        print(f"matchet: stopped at {run.failed[0]}: {run.failed[1]}", file=sys.stderr)
        return 2
    return 0


def _save_plots(measured: BandMeasurement, folder: Path, reference=None) -> list[Path]:
    """The SWR and Smith plots, then the readings as a .s1p file (to compare with later, or open elsewhere).
    File names are made here from the band (already checked against the band list) and the
    time, never from anything typed, so they can't point outside the folder.
    `reference`: --compare's readings, drawn dashed on both plots."""
    folder.mkdir(parents=True, exist_ok=True)
    now = datetime.now()
    stamp = now.strftime("%Y%m%d-%H%M%S")
    paths = [folder / f"{measured.band}-{stamp}-swr.svg", folder / f"{measured.band}-{stamp}-smith.svg",
             folder / f"{measured.band}-{stamp}.s1p"]
    swr, smith = measured.swr_svg, measured.smith_svg
    if reference:
        swr = swr_svg(measured.readings, measured.band, target_hz=measured.target_hz, reference=reference)
        smith = smith_svg(measured.readings, reference=reference)
    paths[0].write_text(swr, encoding="utf-8")
    paths[1].write_text(smith, encoding="utf-8")
    paths[2].write_text(write_s1p([(r.hz, r.s11) for r in measured.readings],
                                  comment=f"Matchet, {measured.band}, swept {now:%Y-%m-%d %H:%M}"), encoding="utf-8")
    return paths


def _cable(argv: list[str], connect) -> int:
    parser = argparse.ArgumentParser(
        prog="matchet cable",
        description="Measure a coax cable's length (or velocity factor) and loss, with its far end open or shorted.")
    parser.add_argument("--no-antenna", action="store_true",
                        help="confirm nothing that radiates is connected: this sweeps far outside the ham bands")
    parser.add_argument("--vf", help="the cable's velocity factor, e.g. 0.66 (gives the length)")
    parser.add_argument("--length", help="the cable's known length, e.g. 15.2 (meters), 50ft or 6in (gives the velocity factor)")
    parser.add_argument("--max-length", default="50", help="longest cable to plan the sweep for (default 50 m)")
    parser.add_argument("--out", type=Path, default=Path("output"), help="folder for the echo plot (default: output)")
    parser.add_argument("--port", help="the NanoVNA's serial port, if matchet can't find it")
    args = parser.parse_args(argv)
    try:
        measured = measure_cable(args.no_antenna, args.vf, args.length, args.max_length, connect, args.port)
        print(measured.report, end="")
        if measured.faults is not None:  # named from the time only, never from anything typed
            args.out.mkdir(parents=True, exist_ok=True)
            path = args.out / f"cable-{datetime.now().strftime('%Y%m%d-%H%M%S')}-echoes.svg"
            path.write_text(fault_svg(measured.faults), encoding="utf-8")
            print(f"\nPlot: {path}")
        return 0
    except (DeviceError, ValueError) as error:
        print(f"matchet: {error}", file=sys.stderr)
        return 2



def _balun(argv: list[str], connect) -> int:
    parser = argparse.ArgumentParser(
        prog="matchet balun",
        description="Test an unun or voltage balun: a resistor of 50 x the ratio on its output (2450 ohms for a "
                    "49:1), the NanoVNA on its input. Shows its SWR on each band from 160 m to 6 m. Or, with "
                    "--choke, a current balun's choking: the choke between PORT 1 and PORT 2, after calibrating "
                    "with both ports. Or, with --loss, through loss: one item, or two identical transformers "
                    "back to back, between PORT 1 and PORT 2.")
    test = parser.add_mutually_exclusive_group(required=True)
    test.add_argument("--ratio", help=f"the transformer's ratio: {', '.join(RATIOS)}")
    test.add_argument("--choke", action="store_true",
                      help="test a current balun's choking instead (uses both ports; shows R and |Z| per band)")
    test.add_argument("--loss", choices=CONNECTIONS,
                      help="test through loss instead: one item direct, or two identical transformers back to back "
                           "(uses both ports; shows dB per band)")
    parser.add_argument("--resistor", help="the resistor's value, e.g. 2450, 2.45k (default: 50 x the ratio)")
    parser.add_argument("--no-antenna", action="store_true",
                        help="confirm nothing that radiates is connected: this sweeps far outside the ham bands")
    parser.add_argument("--port", help="the NanoVNA's serial port, if matchet can't find it")
    parser.add_argument("--out", type=Path, default=Path("output"), help="folder for the SVG plot (default: output)")
    args = parser.parse_args(argv)
    if args.choke or args.loss:
        return _two_port(args, connect)
    try:
        measured = measure_transformer(args.no_antenna, args.ratio, args.resistor, connect, args.port)
        print(measured.report, end="")
        # The name comes from the ratio (already checked against the list) and the time, never typed text.
        args.out.mkdir(parents=True, exist_ok=True)
        path = args.out / f"balun-{args.ratio.replace(':', 'to')}-{datetime.now():%Y%m%d-%H%M%S}-swr.svg"
        path.write_text(measured.swr_svg, encoding="utf-8")
        print(f"\nPlot: {path}")
        return 0
    except (DeviceError, ValueError, OSError) as error:
        print(f"matchet: {error}", file=sys.stderr)
        return 2


def _two_port(args, connect) -> int:
    try:
        if args.resistor is not None:
            raise ValueError(f"--resistor is for the transformer test (--ratio), not {'--choke' if args.choke else '--loss'}")
        measured = (measure_choke(args.no_antenna, connect, args.port) if args.choke
                    else measure_loss(args.no_antenna, args.loss, connect, args.port))
        print(measured.report, end="")
        return 0
    except (DeviceError, ValueError, OSError) as error:
        print(f"matchet: {error}", file=sys.stderr)
        return 2


def _flash(argv, connect, open_dfu) -> int:
    """matchet flash FILE: back up the NanoVNA-H, then install FILE (docs/plans/firmware-and-flasher.md)."""
    parser = argparse.ArgumentParser(prog="matchet flash", description="Install firmware on a 2.8\" NanoVNA-H.")
    parser.add_argument("file", type=Path, nargs="?", help="the firmware .bin file to install")
    parser.add_argument("--sha256", metavar="HEX", help="the release's published SHA-256 for the file (SHA256SUMS.txt)")
    parser.add_argument("--restore", type=Path, metavar="BACKUP", help="put back a backup this command saved")
    parser.add_argument("--backup-only", action="store_true", help="only save a backup; write nothing")
    parser.add_argument("--backups", type=Path,
                        help="folder for the backup (default: Documents/Matchet/NanoVNA backups in your home folder)")
    parser.add_argument("--in-dfu", action="store_true",
                        help="the NanoVNA is already in DFU mode (white screen): don't wait for Enter")
    args = parser.parse_args(argv)
    # Somewhere the user can see and keep: a backup may be the only copy of the stock firmware.
    args.backups = args.backups or Path.home() / "Documents" / "Matchet" / "NanoVNA backups"
    if [args.file is not None, args.restore is not None, args.backup_only].count(True) != 1:
        parser.error("give one of: a firmware file, --restore BACKUP, or --backup-only")
    if args.sha256 is not None and args.file is None:
        parser.error("--sha256 checks a firmware file: give the file too")
    try:
        if args.file is not None:
            try:
                firmware = args.file.read_bytes()
            except OSError as error:
                raise FirmwareError(f"Can't read {args.file}: {error.strerror}.") from error
            if args.sha256 is not None and not re.fullmatch(r"[0-9a-fA-F]{64}", args.sha256):
                raise FirmwareError(f"{args.sha256!r} isn't a SHA-256: that's 64 hex digits (0-9, a-f).")
            # Before asking for DFU mode: no point for a file that won't install.
            check_firmware(firmware, args.sha256)
        if args.restore is not None:
            check_backup(args.restore)   # the same, for a backup
        if not args.in_dfu:
            _wait_for_dfu_mode()
        try:
            flasher = Flasher(open_dfu())
        except DfuError as error:
            raise FlashError(f"{error} Nothing was changed.") from error
        if args.backup_only:
            print(f"Backed up to {flasher.backup(args.backups)}")
        elif args.restore is not None:
            before = flasher.restore(args.restore, backup_dir=args.backups)
            print(f"Backed up what was on it to {before}\nRestored {args.restore.name}.")
        else:
            backup = flasher.install(firmware, backup_dir=args.backups, expected_sha256=args.sha256)
            print(f"Backed up to {backup}\nInstalled {args.file.name}.")
        if not args.backup_only:
            print(_running_now(connect))
        return 0
    except KeyboardInterrupt:   # while backing up or leaving DFU: nothing half-written
        print("matchet: Stopped. Your NanoVNA is safe: switch it off and on.", file=sys.stderr)
        return 2
    except (FirmwareError, FlashError, OSError) as error:
        print(f"matchet: {error}", file=sys.stderr)
        if getattr(error, "backup", None):
            print(f"Your backup is {error.backup}. To put it back: matchet flash --restore {error.backup}",
                  file=sys.stderr)
        return 2


def _wait_for_dfu_mode() -> None:
    """Criterion 1: say how, then wait for Enter. Ctrl-C or Ctrl-D there stops with nothing changed."""
    print(DFU_STEPS)
    try:
        input("Press Enter when the screen is white. ")
    except KeyboardInterrupt:
        raise FlashError("Stopped. Nothing was changed.") from None
    except EOFError:
        if sys.stdin.isatty():   # Ctrl-D at a terminal: the person chose to stop
            raise FlashError("Stopped. Nothing was changed.") from None
        # No keyboard at all, as in Claude Code's `!` (2026-12-13): say so, or it looks like nothing ran.
        raise FlashError("Stopped: there's no keyboard here to press Enter on. Run this in a terminal, or put "
                         "the NanoVNA in DFU mode first and add --in-dfu. Nothing was changed.") from None


_pause = time.sleep


def _running_now(connect) -> str:
    return running_now(connect, pause=_pause)  # _pause looked up now: the tests replace it
