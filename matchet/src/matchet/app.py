"""The standalone app: matchet in a native window (pywebview).

No web server runs. The page is loaded from a file:// address (pywebview starts its own local
HTTP server only for plain paths, checked in its source, 2026-11-15), and the page calls Python
through pywebview's bridge (window.pywebview.api), so no other web page can reach the NanoVNA.
pywebview loads only when a window opens, so tests and the command don't need it.
"""

import hashlib
import os
import re
import sys
import threading
import time
import urllib.parse
import urllib.request
from datetime import datetime

from serial.tools import list_ports
import traceback
from pathlib import Path

from matchet import balun
from matchet.bands import BANDS, band_range
from matchet.device import USB_ID, DeviceError, NanoVNA, device_name, find_port, nanovna_ports, original_firmware_hint
from matchet.measure import (band_for_target, file_band, measure_band, measure_bands, measure_cable, measure_choke, measure_loss,
                              measure_transformer, shown)
from matchet.plots import fault_svg, smith_key, smith_svg, swr_svg
from matchet.presets import PRESETS
from matchet.restricted import restricted_notice
from matchet.scan import MAX_POINTS
from matchet.glossary import TERMS
from matchet.feedline import at_antenna, feedline_from
from matchet.flasher import (DFU_STEPS, FLASH_SIZE, DfuError, FirmwareError, FlashError, Flasher, check_backup,
                             check_firmware, describe_backup, newer_backup, running_now,
                             saved_on)
from matchet.match import match_lines
from matchet.report import calibration_warning, without_calibration_warning
from matchet.report import through_coax as through_coax_lines
from matchet.stock_screen import check_traces, stock_screen
from matchet.compare import since_reference
from matchet.touchstone import read_s1p_file, write_s1p
from matchet.touchstone import shown_name as _cut_name
from matchet import settings as saved

APP_NAME = "Matchet"  # the window title (the command stays lowercase: matchet)
PAGE = Path(__file__).parent / "ui" / "index.html"
# The cable tab's labels, so errors name the field to fix (index.html must match).
_FIELDS = {"no_antenna": "tick No antenna connected", "vf": "Velocity factor", "length": "Length",
           "max_length": "Longest cable", "ratio": "Ratio", "resistor": "Resistor", "antenna_length": "Antenna length",
           "antenna": "Antenna type", "main_band": "Main band", "calibrated": "NanoVNA calibrated for",
           "power": "Radio power"}
# The Calibrate tab's choice for the transformer test's range (index.html must match): 1.8 to 54 MHz,
# the same 101 points, so the test sweeps exactly the calibrated frequencies.
WIDE = "wide"
CAL_ORDER = ("open", "short", "load")
# Both ports adds the S21 steps, in the order nanovna.com's calibration page gives (read 2026-11-17):
# isolation (the load on PORT 1, and a second one on PORT 2 if you have it), then a thru from PORT 1 to PORT 2.
CAL_ORDER_BOTH = (*CAL_ORDER, "isoln", "thru")
# A calibration step answers only after the NanoVNA has swept the standard once, at 100 Hz
# bandwidth or narrower (hugen79/NanoVNA-H cal_collect, read 2026-11-15): slower than a reply.
CAL_STEP_TIMEOUT_S = 20.0
CAL_START_AGAIN = ("The NanoVNA no longer holds this calibration's earlier steps: it was switched off and on, "
                   "or calibrated on its own screen, since the open. Start again with the open standard.")


def is_app_page(url, page: Path = PAGE) -> bool:
    """True only for matchet's own page as a local file. pywebview gives its bridge to whatever page
    the window shows, and a dropped file or a link dragged in from a browser navigates the window
    (security review 2026-11-16), so calls that reach the NanoVNA check this first. Compares real
    paths, not text: Windows writes file:///C:/..., and spaces arrive as %20."""
    if not isinstance(url, str):
        return False
    parts = urllib.parse.urlsplit(url)
    if parts.scheme != "file" or parts.netloc not in ("", "localhost"):
        return False
    try:
        return Path(urllib.request.url2pathname(parts.path)).resolve() == page.resolve()
    except (OSError, ValueError):
        return False


def connect_nanovna(port: str | None, ports=list_ports.comports, approved=()) -> NanoVNA:
    """Opens the NanoVNA. The app has no --port option, so its errors never suggest one.
    `approved`: USB IDs the person said are their NanoVNA, as (vendor, product), or (vendor, product,
    name) for the generic ST ID (see device.nanovna_ports)."""
    return NanoVNA.open(port or find_port(ports(), port_option=False, approved=approved))


def _usb_id_text(port) -> str:
    """What the picker remembers for `port`: its USB ID, plus the device's name for the generic ST
    ID (see settings.valid_approval). May not be valid: use_port checks before saving it."""
    text = f"{port.vid:04X}:{port.pid:04X}"
    name = device_name(port) if (port.vid, port.pid) == USB_ID else ""
    return f"{text} {name}" if name else text


def _what_it_says(port) -> str:
    """How the device describes itself; pyserial says "n/a" when it doesn't."""
    for text in (port.description, port.product):
        if text and text != "n/a":
            return text
    return "USB serial"


def _usb_id_pair(text: str) -> tuple:
    """(vendor, product), or (vendor, product, name) for the generic ST ID."""
    usb_id, _, name = text.partition(" ")
    vendor, product = usb_id.split(":")
    return (int(vendor, 16), int(product, 16)) + ((name,) if name else ())


HF_TOP_HZ = 30_000_000  # the top of HF (3-30 MHz); 160 m, just below, is grouped with HF as hams do


class Api:
    """What the page may call. pywebview exposes public methods and walks public attributes, so
    everything else here is private (a leading underscore)."""

    def __init__(self, connect=connect_nanovna, ports=list_ports.comports, settings_path: Path | None = None,
                 choose_file=None, open_dfu=None, backups_dir: Path | None = None, pause=time.sleep, confirm=None):
        self._ports = ports
        # choose_file(kind "open" or "save", suggested name) -> path or None (cancelled); tests give a fake.
        self._choose_file = choose_file or self._window_dialog
        # confirm(title, message) -> True to go ahead: the window's yes/no dialog; tests give a fake.
        self._confirm = confirm or self._window_confirm
        self._window = None  # set by _open_window, for its file dialogs
        # The Firmware tab (flasher.py): the NanoVNA in DFU mode, where backups go (as `matchet flash`), the
        # chosen file once it passed every check, and the backup a failed install left. The page never
        # sends a path: Python keeps these between calls.
        self._open_dfu = open_dfu or _open_usb_dfu
        self._backups = backups_dir or Path.home() / "Documents" / "Matchet" / "NanoVNA backups"
        self._pause = pause
        self._firmware = None  # (name, bytes)
        self._failed_backup = None
        self._step = ""  # what the flasher is doing now, for the page to show
        # The app's own connection looks at the IDs the person approved when it connects (they can
        # change while the app runs); a connection given by a test is used as it is.
        self._connect = (lambda port: connect_nanovna(port, ports, self._approved())) \
            if connect is connect_nanovna else connect
        self._busy = threading.Lock()
        self._stop = threading.Event()  # Stop pressed during a several-band run
        self._calibration = None  # (band, the next step, both_ports) between calibration steps
        self._current_url = None  # the window's address, set by _open_window; checked before the NanoVNA
        self._cal_unfinished = False  # `cal reset` sent and `cal done` not yet: the NanoVNA's memory holds no calibration
        self._calibrated_band = None  # finished here (open, short, load): reports skip the reminder to calibrate
        self._calibrated_both = False  # and whether that calibration included isolation and thru
        self._last_sweep = None  # (Hz, S11, S21) per point, from the last sweep with the NanoVNA view on
        self._marker = 0  # the NanoVNA view's marker on that sweep
        self._coax = None  # the last cable check's CableResult, for See through the coax (memory only)
        self._last_band = None  # (band, readings) of the last band sweep or opened file, for Save sweep
        self._reference = None  # (band, readings) kept to compare with (Keep as reference): memory only
        self._settings_path = settings_path  # None: nothing saved (tests and the self-test)
        self._settings = saved.load(settings_path)
        self._saving = threading.Lock()  # not _busy: the setting can change during a sweep

    def bands(self) -> list[str]:
        return list(BANDS)

    def glossary(self) -> list[list[str]]:
        """Each term and its plain meaning, [name, meaning], for the page's "Words used here" (glossary.py)."""
        return [[t.name, t.meaning] for t in TERMS]

    def preset_groups(self) -> list[dict]:
        """The quick selections: each group's preset names, in presets.py's order. Ham splits at 30 MHz,
        the top of HF."""
        groups: dict[str, list[str]] = {}
        for p in PRESETS:
            name = p.group if p.group != "Ham" else "Ham HF" if p.high_hz <= HF_TOP_HZ else "Ham VHF/UHF"
            groups.setdefault(name, []).append(p.name)
        return [{"group": g, "presets": names} for g, names in groups.items()]

    def nanovna(self) -> dict:
        """Is a NanoVNA plugged in? Reads only the computer's list of USB serial ports; never opens
        one, so the page can ask every couple of seconds, even during a sweep."""
        ports = self._ports()
        found = nanovna_ports(ports, self._approved())
        if len(found) == 1:
            return {"connected": True, "text": f"NanoVNA connected ({found[0]})"}
        if found:
            return {"connected": False, "text": f"More than one NanoVNA is plugged in ({', '.join(found)}); unplug one"}
        if hint := original_firmware_hint(ports, port_option=False):
            return {"connected": False, "text": f"No NanoVNA found by name.{hint}"}
        return {"connected": False, "text": "No NanoVNA found. Is it plugged in and switched on?"}

    def serial_ports(self) -> dict:
        """For the page's "Is your NanoVNA one of these?" choice: {"ports": [{"device", "id", "label"}],
        "remembered": [USB IDs]}. The USB serial ports that aren't already a NanoVNA, and the IDs the
        person approved earlier. Reads only the computer's port list; never opens a port."""
        approved = self._approved()
        known = set(nanovna_ports(self._ports(), approved))
        ports = [{"device": p.device, "id": _usb_id_text(p), "label": f"{p.device}: {_what_it_says(p)}"}
                 for p in self._ports() if p.vid is not None and p.pid is not None and p.device not in known]
        return {"ports": ports, "remembered": list(self._settings["ports"])}

    def use_port(self, device) -> dict:
        """The person says the USB serial port `device` is their NanoVNA: remember its USB ID, so any
        port with that ID counts as a NanoVNA from now on. Answers {"ok": True} or {"ok": False, error}.
        Never opens the port, and never picks one itself (T3)."""
        if refusal := self._left_page():
            return refusal
        match = [p for p in self._ports() if isinstance(device, str) and p.device == device
                 and p.vid is not None and p.pid is not None]
        if not match:
            return {"ok": False, "error": f"{shown(device)} isn't a USB serial port that's plugged in now"}
        usb_id = _usb_id_text(match[0])
        if not saved.valid_approval(usb_id):
            return {"ok": False, "error": f"{shown(device)} has ST's generic USB ID without a name Matchet can "
                                          "use, so it can't be told apart from other gadgets and can't be remembered"}
        with self._saving:
            if usb_id not in self._settings["ports"] and len(self._settings["ports"]) >= saved.MAX_PORTS:
                return {"ok": False, "error": "Too many remembered ports; forget them first"}
            if usb_id not in self._settings["ports"]:
                self._settings["ports"] = [*self._settings["ports"], usb_id]
            return self._save_settings("the port choice")

    def forget_ports(self) -> dict:
        """Forget the USB IDs the person approved; only the NanoVNAs Matchet knows by name are found again."""
        if refusal := self._left_page():
            return refusal
        with self._saving:
            self._settings["ports"] = []
            return self._save_settings("forgetting the port choice")

    def sweep(self, band, target, points, antenna_length=None, antenna_type=None, main_band=None,
              calibrated_for=None, nanovna_view=False, through_coax=False) -> dict:
        """Measure a band (or, with no band, the band the target is in); answers
        {"ok": True, band, report, detail, swr_svg, smith_svg, notice} or {"ok": False, error}. `report` is the
        Tune section and `detail` the rest (the page folds it away). With `nanovna_view` (exactly True),
        the same sweep carries S21 too, and the answer adds `screen`: the NanoVNA view (stock_screen.py),
        its marker on the target. With `through_coax` (exactly True), the last cable check's coax is taken out
        too (feedline.py): the Tune section and the SWR plot add the antenna's end. `detail` ends with the
        matching network (match.py), worked at the antenna's end when the coax is taken out."""
        def measure():
            nonlocal band
            line = self._coax_line(through_coax)
            text = target if isinstance(target, str) else None
            if not band:  # "Choose a band" left as it is: the target decides
                band = band_for_target(text)
            if not isinstance(band, str):
                raise ValueError("Choose a band")
            measured = measure_band(band, text, _points(points), self._connect, calibrated_for=calibrated_for,
                                    antenna_length=antenna_length, names=_FIELDS,
                                    antenna_type=antenna_type, main_band=main_band,
                                    with_s21=nanovna_view is True)
            return {**self._band_answer(measured, line, band_range(band), calibrated_for or None), **self._view(measured)}
        return self._one_at_a_time(measure)

    def _coax_line(self, through_coax):
        """The last cable check's coax when See through the coax is on (exactly True), else None."""
        if through_coax is not True:
            return None
        if self._coax is None:
            raise ValueError("See through the coax needs a cable check first: check the coax (far end open) "
                             "on the Cable tool")
        return feedline_from(self._coax)  # its error says why this check can't be used

    def _band_answer(self, measured, line, span: tuple[int, int], calibrated_for=None, swept=True) -> dict:
        """A band sweep's (or opened file's) answer, less the NanoVNA view; `span` for the restricted-band notice.
        `calibration` is the warning shown above the result when the calibration doesn't cover the band (a file
        has none: it can't say how it was calibrated)."""
        band = measured.band
        self._last_band = (band, measured.readings)
        if self._reference is not None and self._reference[0] != band:
            self._reference = None  # another band: the reference no longer applies
        before = self._reference and self._reference[1]
        warning = calibration_warning(band, calibrated_for) if swept else None
        report, antenna = without_calibration_warning(measured.tune), None
        if line is not None:
            antenna, beyond = at_antenna(line, measured.readings)
            report += "\n" + "\n".join(through_coax_lines(line, measured.readings, antenna, beyond,
                                                            measured.target_hz)) + "\n"
        # The matching network: at the feedpoint when the coax is taken out (and some points survived)
        network = match_lines(antenna or measured.readings, measured.target_hz, at_antenna=bool(antenna))
        detail = measured.detail + "\n" + "\n".join(network) + "\n"
        if before:  # first: after a trim, how it moved is the answer
            report = "\n".join(since_reference(before, measured.readings)) + "\n\n" + report
        # The window's stylesheet colors the plots (its security policy blocks inline styles).
        return {"band": band, "report": report, "detail": detail,
                "swr_svg": swr_svg(measured.readings, band, standalone=False, target_hz=measured.target_hz,
                                   antenna_end=antenna, reference=before),
                "smith_svg": smith_svg(measured.readings, standalone=False, reference=before),
                "smith_key": smith_key(reference=bool(before)),
                "notice": restricted_notice(*span), "can_save": True,  # Save sweep now has something
                "reference": self._reference and band,
                "calibration": warning and {"band": band, "text": warning}}

    def keep_reference(self) -> dict:
        """Keep the last band sweep (or opened file) to compare later sweeps of its band with: {"ok": True,
        "reference": band}. Not one at a time: pressed during Live, it keeps the pass on screen."""
        if refusal := self._left_page():
            return refusal
        if self._last_band is None:
            return {"ok": False, "error": "Sweep a band first: there's nothing to keep as a reference yet"}
        self._reference = self._last_band
        return {"ok": True, "reference": self._reference[0]}

    def clear_reference(self) -> dict:
        if refusal := self._left_page():
            return refusal
        self._reference = None
        return {"ok": True, "reference": None}

    def save_sweep(self) -> dict:
        """Save the last band sweep (or opened file) as a .s1p file where the person chooses:
        {"ok": True, "saved": file name, or None if cancelled} or {"ok": False, error}."""
        def save():
            if self._last_band is None:
                raise ValueError("Sweep a band first: there's nothing to save yet")
            band, readings = self._last_band
            now = datetime.now()
            path = self._choose_file("save", f"{_file_safe(band)}-{now:%Y%m%d-%H%M%S}.s1p")
            if not path:
                return {"saved": None}
            path = Path(path)
            if path.suffix.lower() != ".s1p":
                path = path.with_name(path.name + ".s1p")
            text = write_s1p([(r.hz, r.s11) for r in readings], comment=f"Matchet, {band}, saved {now:%Y-%m-%d %H:%M}")
            try:
                with open(path, "w", encoding="utf-8", newline="\n") as file:
                    file.write(text)
            except OSError as error:
                raise ValueError(f"Couldn't save {_cut_name(path.name)}: {error.strerror or error}") from None
            return {"saved": _cut_name(path.name)}
        return self._one_at_a_time(save)

    def open_sweep(self, target, antenna_length=None, antenna_type=None, main_band=None, through_coax=False) -> dict:
        """Open a .s1p file the person chooses and show it as a sweep (no NanoVNA, no NanoVNA view):
        the sweep's answer plus "opened" (the file's name), or {"ok": True, "opened": None} if cancelled."""
        def open_():
            line = self._coax_line(through_coax)
            path = self._choose_file("open", "")
            if not path:
                return {"opened": None}
            path = Path(path)
            measured = file_band(read_s1p_file(path), target if isinstance(target, str) else None, _cut_name(path.name),
                                 antenna_length=antenna_length, names=_FIELDS, antenna_type=antenna_type,
                                 main_band=main_band)
            self._last_sweep = None  # the NanoVNA view's last screen isn't this
            span = (measured.readings[0].hz, measured.readings[-1].hz)
            return {**self._band_answer(measured, line, span, swept=False), "opened": _cut_name(path.name)}
        return self._one_at_a_time(open_)

    # --- The Firmware tab (docs/plans/firmware-and-flasher.md, "The app's Firmware tab") ---

    def firmware_info(self) -> dict:
        """The DFU steps (the command's text) and whether this is Windows, where DFU may need a driver."""
        return {"ok": True, "steps": DFU_STEPS, "windows": sys.platform == "win32"}

    def firmware_step(self) -> dict:
        """What the flasher is doing now ("" when nothing): the page asks while an install runs."""
        if refusal := self._left_page():
            return refusal
        return {"step": self._step}

    def firmware_choose(self) -> dict:
        """Choose a firmware file in the window's dialog and check it (criterion 4) before anything else:
        {"ok": True, "file": {name, size, sha256, listed}} (file None if cancelled), or {"ok": False, error, file}.
        `listed`: the checksum the release's SHA256SUMS.txt beside the file gives it, None when there's none;
        a file that doesn't match it is refused."""
        def choose():
            path = self._choose_file("firmware", "")
            if not path:
                return {"file": None}  # cancelled: a file chosen before stays chosen
            self._firmware = None  # a new choice replaces the old one, even if it's refused
            path = Path(path)
            name = _cut_name(path.name)
            if path.suffix.lower() != ".bin":
                raise ValueError(f"Pick the firmware's .bin file, not {_cut_name(path.suffix) or 'a file with no type'}")
            try:
                with open(path, "rb") as file:
                    data = file.read(FLASH_SIZE + 1)  # more than any firmware can be: never the whole of a huge file
                    size = os.fstat(file.fileno()).st_size
            except OSError as error:
                raise ValueError(f"Couldn't open {name}: {error.strerror or error}") from None
            shown_file = {"name": name, "size": size,
                          "sha256": hashlib.sha256(data).hexdigest() if size == len(data) else "", "listed": None}
            try:
                check_firmware(data if size == len(data) else data + b"\0")  # over the cap: too big, said so
                listed = _listed_checksum(path)
            except (FirmwareError, ValueError) as error:
                return {"ok": False, "error": str(error), "file": shown_file}
            if listed is not None and listed != shown_file["sha256"]:
                return {"ok": False, "file": shown_file,
                        "error": f"{name} doesn't match the checksum SHA256SUMS.txt beside it gives it: the download "
                                 "is damaged or isn't the release's. Delete it and download it again."}
            shown_file["listed"] = listed
            self._firmware = (name, data)
            return {"file": shown_file}
        return self._one_at_a_time(choose)

    def firmware_install(self, sha256, source_known) -> dict:
        """Install the chosen file: backup first, then write, check and restart (flasher.py). `sha256`: the
        release's published checksum ("" for none); without it, `source_known` must be exactly True.
        {"ok": True, installed, backup, running} or {"ok": False, error, backup, can_restore}."""
        def install(flasher):
            if self._firmware is None:
                raise ValueError("Choose a firmware file first")
            expected = _checksum(sha256)
            if expected is None and source_known is not True:
                raise ValueError("Tick \"I know where this file came from\", or paste the release's SHA-256")
            name, data = self._firmware
            check_firmware(data, expected)  # a wrong checksum: refused before any USB
            backup = flasher().install(data, self._backups, expected)
            return {"installed": name, "backup": str(backup), "running": running_now(self._connect, self._pause)}
        return self._flashing(install)

    def firmware_backup(self) -> dict:
        """Save the NanoVNA's whole flash (program, settings, calibration); nothing is written to it."""
        return self._flashing(lambda flasher: {"backup": str(flasher().backup(self._backups))})

    def firmware_restore(self) -> dict:
        """Put back a backup the flasher saved, chosen in the window's dialog (checked against its .sha256
        before any USB). {"ok": True, restored, backup, running}, restored None if cancelled."""
        def restore(flasher):
            path = self._choose_file("backup", "")
            if not path:
                return {"restored": None}
            path = Path(path)
            self._is_backup(path)
            message = describe_backup(check_backup(path), path.name)
            if newest := newer_backup(path.name, self._backups):
                message = f"This isn't your newest backup. The newest is {newest}, saved {saved_on(newest)}. " + message
            if not self._confirm("Restore this backup?", message):
                return {"restored": None}  # nothing written, the NanoVNA never opened
            return self._restore(flasher, path)
        return self._flashing(restore)

    def firmware_restore_last(self) -> dict:
        """Put back the backup a failed install took (the page doesn't name it: Python kept it)."""
        def restore(flasher):
            if self._failed_backup is None:
                raise ValueError("There's no failed install to undo")
            return self._restore(flasher, self._failed_backup)
        return self._flashing(restore)

    def _is_backup(self, path: Path) -> None:
        if not path.with_name(path.name + ".sha256").exists():  # every backup has one: this isn't a backup
            raise ValueError(f"{_cut_name(path.name)} isn't a backup Matchet saved (each has a .sha256 file beside "
                             f"it). Backups are in {self._backups}, named nanovna-h-backup-<date>-<time>.bin. "
                             "Nothing was changed.")

    def _restore(self, flasher, path: Path) -> dict:
        self._is_backup(path)
        check_backup(path)
        before = flasher().restore(path, backup_dir=self._backups)
        self._failed_backup = None
        return {"restored": _cut_name(path.name), "backup": str(before),
                "running": running_now(self._connect, self._pause)}

    def _flashing(self, work) -> dict:
        """One flasher job under the one-NanoVNA lock: `work(flasher)` gets a function that opens the DFU
        device (only when it gets that far). Flasher errors become the page's answer, with the backup a
        failed write left; the step shown is cleared at the end."""
        def flasher():
            try:
                return Flasher(self._open_dfu(), step=self._set_step)
            except DfuError as error:
                raise FlashError(f"{error} Nothing was changed.") from error

        def run():
            try:
                return work(flasher)
            except (FirmwareError, FlashError, DfuError, OSError) as error:
                backup = getattr(error, "backup", None)
                if backup is not None:
                    self._failed_backup = Path(backup)
                return {"ok": False, "error": str(error), "backup": None if backup is None else str(backup),
                        "can_restore": backup is not None}
            finally:
                self._step = ""
        return self._one_at_a_time(run)

    def _set_step(self, text: str) -> None:
        self._step = text

    def _window_confirm(self, title: str, message: str) -> bool:
        """The window's own yes/no dialog."""
        if self._window is None:
            raise ValueError("No window to ask in")
        return self._window.create_confirmation_dialog(title, message) is True

    def _window_dialog(self, kind: str, suggested: str) -> str | None:
        """The window's own dialog: "open" or "save" a .s1p sweep, or open a "firmware" or "backup" .bin."""
        import webview

        if self._window is None:
            raise ValueError("No window to show a file dialog in")
        types = {"firmware": ("Firmware (*.bin)",), "backup": ("NanoVNA backup (*.bin)",)}.get(
            kind, ("Touchstone (*.s1p)",))
        # Restore starts in the backups folder (user 2026-12-16: it opened where the firmware was downloaded)
        where = {"directory": str(self._backups)} if kind == "backup" and self._backups.is_dir() else {}
        chosen = self._window.create_file_dialog(webview.FileDialog.SAVE if kind == "save" else webview.FileDialog.OPEN,
                                                 save_filename=suggested, file_types=types, **where)
        if not chosen:
            return None
        return chosen if isinstance(chosen, str) else chosen[0]  # backends answer a path or a list of them

    def _view(self, measured) -> dict:
        """The NanoVNA view's part of a sweep's answer, if it asked for S21."""
        if measured.s21 is None:
            self._last_sweep = None  # a sweep without S21: the last screen no longer matches
            return {}
        self._last_sweep = [(r.hz, r.s11, s21) for r, s21 in zip(measured.readings, measured.s21)]
        marker = min(range(len(measured.readings)), key=lambda i: abs(measured.readings[i].hz - measured.target_hz))
        self._marker = marker
        return {"screen": stock_screen(self._last_sweep, marker, self._settings["traces"])}

    def move_marker(self, index) -> dict:
        """The NanoVNA view with its marker on point `index` of the last sweep; nothing is sent."""
        if refusal := self._left_page():
            return refusal
        if self._last_sweep is None:
            return {"ok": False, "error": "Sweep with the NanoVNA view on first"}
        try:
            screen = stock_screen(self._last_sweep, index, self._settings["traces"])
            self._marker = index
            return {"ok": True, "screen": screen}
        except ValueError as error:
            return {"ok": False, "error": str(error)}

    def sweep_bands(self, bands, points, antenna_length=None, antenna_type=None, main_band=None,
                    calibrated_for=None) -> dict:
        """Measure several bands, one scan each; answers {"ok": True, report, detail, swr_svg, smith_svg}
        or {"ok": False, error}. `report` is the summary and each band's Tune section, `detail` each band's
        More detail, `swr_svg` one plot per band. No Smith charts or questions: one per band is too many
        to read (a judgement, 2026-12-06). A stop or unplug partway still answers the bands done."""
        def measure():
            if isinstance(bands, list) and len(bands) < 2:
                raise ValueError("Choose at least two bands (or untick More than one band)")
            self._stop.clear()
            run = measure_bands(bands, _points(points), self._connect, calibrated_for=calibrated_for,
                                antenna_length=antenna_length, names=_FIELDS, antenna_type=antenna_type,
                                main_band=main_band, should_stop=self._stop.is_set)
            rule = "\n" + "=" * 60 + "\n"
            return {"report": run.summary + "".join(rule + m.tune for m in run.measured),
                    "detail": "".join(f"{rule}{m.band}\n{m.detail}" for m in run.measured).lstrip("\n"),
                    "swr_svg": "".join(swr_svg(m.readings, m.band, standalone=False, target_hz=m.target_hz)
                                       for m in run.measured),
                    "smith_svg": ""}
        return self._one_at_a_time(measure)

    def stop_bands(self) -> dict:
        """Stop a several-band run after the band being swept (never halfway: its settings go back first)."""
        if refusal := self._left_page():
            return refusal
        self._stop.set()
        return {"ok": True}

    def cable(self, no_antenna, vf, length, max_length) -> dict:
        """Check a coax cable (a wide sweep: only when no_antenna is exactly true); answers
        {"ok": True, report, smith_svg} or {"ok": False, error}."""
        def measure():
            measured = measure_cable(no_antenna, vf, length, max_length, self._connect, names=_FIELDS)
            self._coax = measured.result
            try:
                feedline_from(measured.result)
                coax = {"usable": True, "why": ""}
            except ValueError as error:
                coax = {"usable": False, "why": str(error)}
            echoes = "" if measured.faults is None else fault_svg(measured.faults, standalone=False)
            return {"report": measured.report, "smith_svg": smith_svg(measured.readings, standalone=False, cable=True),
                    "smith_key": smith_key(cable=True),
                    "swr_svg": echoes,  # the page's plot slot: a cable has no SWR plot
                    "coax": coax}
        return self._one_at_a_time(measure)

    def transformer(self, no_antenna, ratio, resistor) -> dict:
        """Test an unun or voltage balun with a resistor on its output (a wide sweep: only when
        no_antenna is exactly true); answers {"ok": True, report, swr_svg} or {"ok": False, error}."""
        def measure():
            measured = measure_transformer(no_antenna, ratio, resistor, self._connect, names=_FIELDS,
                                           calibrated=self._calibrated_band == WIDE)
            return {"report": measured.report,
                    "swr_svg": swr_svg(measured.readings, f"{ratio} transformer", standalone=False, ham_bands=True)}
        return self._one_at_a_time(measure)

    def choke(self, no_antenna) -> dict:
        """Test a current balun's choking, in series between PORT 1 and PORT 2 (a wide sweep: only when
        no_antenna is exactly true); answers {"ok": True, report} or {"ok": False, error}."""
        def measure():
            measured = measure_choke(no_antenna, self._connect, names=_FIELDS,
                                     calibrated=self._calibrated_band == WIDE and self._calibrated_both)
            return {"report": measured.report}
        return self._one_at_a_time(measure)

    def loss(self, no_antenna, connection, power="") -> dict:
        """Test through loss: one item ("direct") or two identical transformers ("back-to-back")
        between PORT 1 and PORT 2 (a wide sweep: only when no_antenna is exactly true), with the radio's
        power as typed ("": 100 W) for the watts lost; answers {"ok": True, report} or {"ok": False, error}."""
        def measure():
            measured = measure_loss(no_antenna, connection, self._connect, names=_FIELDS,
                                    calibrated=self._calibrated_band == WIDE and self._calibrated_both, power=power)
            return {"report": measured.report}
        return self._one_at_a_time(measure)

    def calibrate(self, band, step, no_antenna=False, both_ports=False) -> dict:
        """One calibration step over a band, or WIDE (the transformer test's range): "open" (which
        always starts over), then "short", then "load"; with both_ports, then "isoln" and "thru".
        The last step also applies the new calibration. both_ports is fixed at the open step.
        Answers {"ok": True, "next": the next step or None when finished} or {"ok": False, error}.
        Changes only the calibration in the NanoVNA's memory (never `save`), and leaves the NanoVNA
        sweeping the range it covers: so WIDE only when no_antenna is exactly true (T5)."""
        def measure():
            if not isinstance(both_ports, bool):
                raise ValueError(f"Both ports must be ticked or not, got {shown(both_ports)}")
            order = CAL_ORDER_BOTH if both_ports else CAL_ORDER
            if step not in order:
                raise ValueError(f"Unknown calibration step {shown(step)}")
            if not isinstance(band, str):
                raise ValueError("Choose a band")
            if band == WIDE:
                if no_antenna is not True:
                    raise ValueError(f"HF wide calibrates {balun.START_HZ / 1e6:g} to {balun.STOP_HZ / 1e6:g} MHz, "
                                     "outside the ham bands, and the NanoVNA keeps sweeping that range afterward. "
                                     "Disconnect any antenna, then tick No antenna connected.")
                start, stop = balun.START_HZ, balun.STOP_HZ
            else:
                start, stop = band_range(band)
            if step != "open":
                expected = self._calibration
                if expected is None:
                    raise ValueError("Start with the open standard")
                if expected[0] != band:
                    raise ValueError(f"This calibration is for {expected[0]}. Start with the open standard to calibrate {band}")
                if expected[2] != both_ports:
                    raise ValueError(f"This calibration is for {'both ports' if expected[2] else 'PORT 1 only'}. "
                                     "Start with the open standard to change that")
                if expected[1] != step:
                    raise ValueError(f"Measure the {'isolation' if expected[1] == 'isoln' else expected[1]} next")
            try:
                nano = self._connect(None)
                try:
                    if step == "open":
                        self._calibration = None
                        nano.ask("sweep", start, stop, balun.POINTS if band == WIDE else MAX_POINTS)  # a standard is measured over the NanoVNA's own sweep
                        self._cal_unfinished = True  # from here until `cal done`, even if `reset` fails partway
                        self._calibrated_band = None
                        nano.ask("cal", "reset")
                    else:
                        # Switched off and on since the open, the NanoVNA holds its saved calibration
                        # instead, and its `cal done` would accept the rest without a word (NanoVNA-D
                        # main.c cal_done; hand test 2026-12-17). `cal` alone lists what it holds.
                        held = " ".join(nano.ask("cal")).split()
                        if "cal'ed" in held or not set(order[:order.index(step)]) <= set(held):
                            self._calibration = None
                            self._cal_unfinished = "cal'ed" not in held
                            return {"ok": False, "next": "open", "error": CAL_START_AGAIN}
                    nano.ask("cal", step, timeout_s=CAL_STEP_TIMEOUT_S)
                    if step == order[-1]:
                        nano.ask("cal", "done")
                        self._cal_unfinished = False
                        self._calibrated_band = band
                        self._calibrated_both = both_ports
                finally:
                    nano.close()
            except DeviceError as error:
                if self._cal_unfinished:
                    raise DeviceError(f"{error} The NanoVNA's calibration is unfinished: try this step "
                                      "again, or switch the NanoVNA off and on to go back to its saved "
                                      "calibration.") from None
                raise
            following = order.index(step) + 1
            self._calibration = (band, order[following], both_ports) if following < len(order) else None
            return {"next": self._calibration and self._calibration[1]}
        return self._one_at_a_time(measure)

    def settings(self) -> dict:
        """The saved choices the page shows: {"detail", "nanovna_view"}, each True or False, and "traces":
        the NanoVNA view's four [channel, format]."""
        return {"detail": self._settings["detail"], "nanovna_view": self._settings["nanovna_view"],
                "traces": [list(t) for t in self._settings["traces"]]}

    def set_nanovna_view(self, on) -> dict:
        """Show the NanoVNA view or not; remembered for the next launch. Answers {"ok": True} or
        {"ok": False, error}."""
        if refusal := self._left_page():
            return refusal
        if not isinstance(on, bool):
            return {"ok": False, "error": f"The NanoVNA view must be on or off, got {shown(on)}"}
        with self._saving:
            self._settings["nanovna_view"] = on
            return self._save_settings("whether the NanoVNA view is shown")

    def set_traces(self, traces) -> dict:
        """The NanoVNA view's four traces, each [channel, format] (stock_screen.check_traces); remembered
        for the next launch. Redraws the last sweep without sweeping: {"ok": True, "screen": the view or
        None if there's no sweep yet} or {"ok": False, error}, with nothing changed."""
        if refusal := self._left_page():
            return refusal
        try:
            checked = [list(t) for t in check_traces(traces)]
        except ValueError as error:
            return {"ok": False, "error": str(error)}
        with self._saving:
            self._settings["traces"] = checked
            answer = self._save_settings("the NanoVNA view's traces")
        sweep = self._last_sweep  # a sweep running now may replace it; this one is whole
        screen = None if sweep is None else stock_screen(sweep, min(self._marker, len(sweep) - 1), checked)
        return {**answer, "screen": screen}

    def set_detail(self, on) -> dict:
        """Open a band report's More detail or not; remembered for the next launch. Answers
        {"ok": True} or {"ok": False, error}."""
        if refusal := self._left_page():
            return refusal
        if not isinstance(on, bool):
            return {"ok": False, "error": f"More detail must be open or closed, got {shown(on)}"}
        with self._saving:
            self._settings["detail"] = on
            return self._save_settings("whether More detail is open")

    def _save_settings(self, what: str) -> dict:
        """Writes the settings file (when there is one); the caller holds _saving."""
        if self._settings_path is None:
            return {"ok": True}
        try:
            saved.save(self._settings_path, self._settings)
        except OSError as error:
            return {"ok": False, "error": f"Couldn't save {what} ({error.strerror or error}), "
                                          "so it lasts only until you quit."}
        return {"ok": True}

    def _approved(self) -> tuple[tuple[int, int] | tuple[int, int, str], ...]:
        return tuple(_usb_id_pair(text) for text in self._settings["ports"])

    def _left_page(self) -> dict | None:
        """The refusal when the window is showing something other than matchet's own page."""
        if self._current_url is not None and not is_app_page(self._current_url()):
            return {"ok": False, "error": "Only Matchet's own page can use the NanoVNA, and this window "
                                          "has left it. Close the window and open Matchet again."}
        return None

    def _one_at_a_time(self, measure) -> dict:
        """pywebview runs each call from the page on its own thread, and there's one NanoVNA."""
        if refusal := self._left_page():
            return refusal
        if not self._busy.acquire(blocking=False):
            return {"ok": False, "error": "A sweep is already running"}
        try:
            return _flow_answer({"ok": True, **measure()})
        except (DeviceError, ValueError) as error:
            return {"ok": False, "error": str(error)}
        except Exception as error:  # a bug: say so on the page, keep the details for the log
            traceback.print_exc()
            return {"ok": False, "error": f"Unexpected error ({type(error).__name__}); details are in the log"}
        finally:
            self._busy.release()

def _open_usb_dfu():
    """The NanoVNA in DFU mode over USB (usb_dfu.py), loaded only when the Firmware tab needs it."""
    from matchet.usb_dfu import open_dfu
    return open_dfu()


SUMS_NAME = "SHA256SUMS.txt"  # as each Matchet release publishes it, in sha256sum's format
SUMS_MAX = 64 * 1024  # a release's list is a few hundred bytes: anything past this isn't one
SUMS_LINE = re.compile(r"([0-9a-fA-F]{64}) [ *](.+)")  # sha256sum: checksum, space, space or * (binary), name


def _listed_checksum(path: Path) -> str | None:
    """The checksum SHA256SUMS.txt in the same folder lists for this file's name, lowercase; None when
    there's no such list or it doesn't list this name. A list that isn't one: ValueError (never trusted)."""
    sums = path.with_name(SUMS_NAME)
    try:
        with open(sums, "rb") as file:
            raw = file.read(SUMS_MAX + 1)
    except FileNotFoundError:
        return None
    except OSError as error:
        raise ValueError(f"Couldn't open the {SUMS_NAME} beside it: {error.strerror or error}") from None
    if len(raw) > SUMS_MAX:
        raise ValueError(f"The {SUMS_NAME} beside it is too big to be a release's checksum list: "
                         "move it away, or replace it with the release's")
    try:
        text = raw.decode("ascii")
    except UnicodeDecodeError:
        raise ValueError(f"The {SUMS_NAME} beside it isn't a checksum list (it isn't plain text): "
                         "move it away, or replace it with the release's") from None
    found = {match[1].lower() for line in text.splitlines()
             if (match := SUMS_LINE.fullmatch(line.strip("\r"))) and match[2] == path.name}
    if len(found) > 1:
        raise ValueError(f"The {SUMS_NAME} beside it lists {_cut_name(path.name)} twice, with different "
                         "checksums: download it again from the release")
    return found.pop() if found else None


def _checksum(text) -> str | None:
    """A pasted SHA-256 (spaces and capitals allowed), None for none, or ValueError."""
    if text is None or (isinstance(text, str) and not text.strip()):
        return None
    if not isinstance(text, str) or not re.fullmatch(r"[0-9a-fA-F]{64}", text.strip()):
        raise ValueError("That isn't a SHA-256: it's 64 hex digits (0-9, a-f), as in the release's SHA256SUMS.txt")
    return text.strip().lower()


def _file_safe(band: str) -> str:
    """A band's name for a file name: "7.1 MHz" -> "7.1-MHz"."""
    return "".join(c if c.isalnum() or c == "." else "-" for c in band)


_TABLE_ROW = re.compile(r"^ +\S.*\S {2,}\S")  # indented, with a run of spaces between columns
_SENTENCE_END = (".", ":", ";", "!", "?", ")")


def flowing(text: str) -> str:
    """The reports' explanations are written as lines for the terminal; in the window each line carrying on
    the one before is joined to it, so the page can wrap it to its own width (walk-through 2026-12-17).
    An explanation (indented) line carries on when the one before is one too and doesn't end a sentence;
    table rows (aligned columns) and readings (a line starting with a number) are kept as they are."""
    out: list[str] = []
    for line in text.split("\n"):
        previous = out[-1] if out else ""
        if _carries_on(previous, line):
            out[-1] = previous.rstrip() + " " + line.strip()
        else:
            out.append(line)
    return "\n".join(out)


def _carries_on(previous: str, line: str) -> bool:
    """Whether `line` (an explanation line) continues the sentence `previous` left unfinished."""
    if not line.startswith("  ") or not previous.strip() or _TABLE_ROW.match(line) or _TABLE_ROW.match(previous):
        return False
    if previous.strip()[:1].isdigit():  # a reading ("15.2 m (50.0 ft): -2.0 dB, the far end") stands alone
        return False
    end, lowercase = previous.rstrip()[-1], line.strip()[:1].islower()
    if not previous.startswith("  "):  # an answer line carrying on into the explanation's indent
        return lowercase and end not in _SENTENCE_END
    # A colon mid-sentence ("…the square of the turns:" / "twice the turns, …"): a lowercase line carries on.
    return end not in _SENTENCE_END or (end == ":" and lowercase)


def _flow_answer(answer: dict) -> dict:
    """The answer's report, detail and calibration warning, flowed for the window (flowing)."""
    for key in ("report", "detail"):
        if isinstance(answer.get(key), str):
            answer[key] = flowing(answer[key])
    if isinstance(answer.get("calibration"), dict) and isinstance(answer["calibration"].get("text"), str):
        answer["calibration"] = {**answer["calibration"], "text": flowing(answer["calibration"]["text"])}
    return answer


def _points(value) -> int:
    """The page sends numbers or text; accept whole numbers only."""
    if isinstance(value, str) and value.strip().isdigit():
        return int(value)
    if isinstance(value, int):  # true/false arrive as 1/0, which the 2-to-101 check refuses
        return value
    raise ValueError(f"Points must be a whole number, got {shown(value)}")


# What the self-test reads from the page, after opening the Cable tab and ticking its box (never
# clicking Check cable). Check cable enabled means the page reached Python; the Show NanoVNA screen box
# enabled means the settings came back through the bridge.
_PROBE = """
document.getElementById('tab-cable').click();
const box = document.getElementById('no-antenna');
box.checked = true; box.dispatchEvent(new Event('change'));
({bands: document.querySelectorAll('#quick button').length,  // the band buttons, made from Python's presets
  disabled: document.getElementById('sweep').disabled,
  live: document.getElementById('live').disabled,
  connection: document.getElementById('connection').textContent,
  cable: document.getElementById('check-cable').disabled,
  calibrate_bands: document.getElementById('cal-band').options.length,
  view_box: document.getElementById('nanovna-view').disabled})
"""


def _open_window(api: Api, title: str, **size):
    """The window, with the only-our-page check wired to its address: every window goes through here,
    so none can exist without it."""
    import webview

    # The page's --ground (app.css): pywebview paints this before the page loads, so no white flash.
    window = webview.create_window(title, PAGE.as_uri(), js_api=api, background_color="#0a0d0a", **size)
    api._current_url = window.get_current_url
    api._window = window
    return window


def self_test() -> int:
    """Open a small window, check the page reached Python, close it: 0 if it did. Prints what it saw
    as one JSON line. tests/test_window.py and the build check in CI run this. It gets no NanoVNA
    connection and an empty port list, so nothing can be swept."""
    import json
    import time

    import webview

    seen = {}

    def probe(window):
        for _ in range(100):  # up to 10 s for the page and the bridge
            time.sleep(0.1)
            try:
                seen.update(window.evaluate_js(_PROBE))
            except Exception as error:  # the page may not be loaded yet
                seen.update(error=str(error))
            if seen.get("bands", 0) > 1 and seen.get("disabled") is False and seen.get("connection") \
                    and seen.get("cable") is False and seen.get("view_box") is False:
                seen.pop("error", None)
                break
        seen.update(app_page=is_app_page(window.get_current_url()), guarded=api._current_url is not None)
        window.destroy()

    api = Api(connect=None, ports=lambda: [])
    window = _open_window(api, f"{APP_NAME} self-test", width=500, height=250)
    webview.start(probe, window)
    print(json.dumps(seen), flush=True)
    return 0 if seen.get("bands", 0) > 1 and seen.get("cable") is False and seen.get("view_box") is False \
        and "error" not in seen \
        and seen.get("app_page") is True and seen.get("guarded") is True else 1


def main() -> int:
    if "--self-test" in sys.argv[1:]:
        code = self_test()
    else:
        import webview

        _open_window(Api(settings_path=saved.settings_file()), APP_NAME, width=1100, height=900, min_size=(480, 600))
        webview.start()
        code = 0
    # The window is closed: exit now, without waiting for other threads. pywebview runs each call from
    # the page on a non-daemon thread that hands its answer back through the window; one still running
    # when the window closes can wait forever, and Python would wait for it (beta.10's built app hung
    # after its self-test 3 runs in 5, 2026-11-16). Nothing left needs them: settings are written
    # whole before a call answers (and swapped in, so never half-written), and the OS closes the port.
    sys.stdout.flush()
    sys.stderr.flush()
    os._exit(code)


if __name__ == "__main__":
    sys.exit(main())
