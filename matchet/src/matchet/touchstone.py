"""Touchstone 1.1 .s1p files: one-port sweeps, the format NanoVNA-Saver and other VNA tools read and write
(IBIS Open Forum, Touchstone File Format Specification 1.1).

    ! a comment (also after data on a line)
    # Hz S RI R 50          <- the option line: unit, parameter, format, reference ohms
    7000000 0.31 -0.12      <- frequency, then S11 as two numbers

A file is untrusted: errors name a line number but never quote the file, and every number is checked."""

import cmath
import math
import re
from pathlib import Path

from matchet.s11 import NOISE

MAX_BYTES = 1_000_000
MAX_POINTS = 10_001
MAX_HZ = 100e9  # no NanoVNA measures near this; also keeps the numbers sane
UNITS = {"HZ": 1, "KHZ": 1e3, "MHZ": 1e6, "GHZ": 1e9}
FORMATS = ("RI", "MA", "DB")
# A plain decimal number. Not float(), which also takes "nan", "inf", "infinity" and "1_000".
_NUMBER = re.compile(r"[+-]?(\d+\.?\d*|\.\d+)([eE][+-]?\d+)?")


# Control characters (a line break would start a line of its own in the report) and the marks that turn
# text right to left (U+202E shows "evil\u202egpj.s1p" as "evilp1s.jpg"): a name may hold them (macOS and
# Linux allow it), so they're shown as "?" (2a abuse cases, 2026-12-16).
_HIDDEN = re.compile("[\x00-\x1f\x7f-\x9f\u200e\u200f\u202a-\u202e\u2066-\u2069]")


def shown_name(name: str) -> str:
    """A file name for a message: the person chose it, but keep it short and on its own line, as typed."""
    name = _HIDDEN.sub("?", name)
    return name if len(name) <= 60 else name[:57] + "..."


def read_s1p_file(path: Path) -> list[tuple[int, complex]]:
    """A .s1p file's (Hz, S11) points, or ValueError in one line: only .s1p, its size checked before
    reading, text only, then read_s1p's checks. The file is only read."""
    if path.suffix.lower() != ".s1p":
        raise ValueError(f"Matchet opens only .s1p (one-port Touchstone) files, not {shown_name(path.suffix)}")
    try:
        if path.stat().st_size > MAX_BYTES:
            raise ValueError("The file is over 1 MB: too big for a one-port sweep")
        data = path.read_bytes()
    except OSError as error:
        raise ValueError(f"Couldn't open {shown_name(path.name)}: {error.strerror or error}") from None
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise ValueError(f"{shown_name(path.name)} isn't a text file") from None
    return read_s1p(text)


def write_s1p(points: list[tuple[int, complex]], comment: str) -> str:
    """Hz and S11 as real/imaginary, 50 ohms. `comment` goes on the first line (any line breaks in it
    become spaces, so it can't add lines of its own)."""
    lines = ["! " + " ".join(comment.split()), "# Hz S RI R 50"]
    lines += [f"{hz} {s.real:.10g} {s.imag:.10g}" for hz, s in points]
    return "\n".join(lines) + "\n"


def read_s1p(text: str) -> list[tuple[int, complex]]:
    """(Hz, S11) per point, or ValueError saying what's wrong with the file."""
    if len(text.encode("utf-8")) > MAX_BYTES:
        raise ValueError("The file is over 1 MB: too big for a one-port sweep")
    unit, form, options_at = 1e9, "MA", None  # the specification's defaults: GHz, magnitude-angle
    points: list[tuple[int, complex]] = []
    for number, line in enumerate(text.splitlines(), 1):
        line = line.split("!", 1)[0].strip()
        if not line:
            continue
        if line.startswith("["):
            raise ValueError(f"Line {number}: this is a Touchstone 2 file; only Touchstone 1 (.s1p) is supported")
        if line.startswith("#"):
            if options_at is not None:
                raise ValueError(f"Line {number}: a second option line (the first is line {options_at})")
            if points:
                raise ValueError(f"Line {number}: the option line must come before the data")
            unit, form = _options(line[1:].split())
            options_at = number
            continue
        points.append(_point(line.split(), number, unit, form, points[-1][0] if points else None))
        if len(points) > MAX_POINTS:
            raise ValueError(f"The file has over {MAX_POINTS:,} points")
    if len(points) < 2:
        raise ValueError("The file has no points" if not points else "The file has only 1 point; a sweep needs 2")
    return points


def _options(words: list[str]) -> tuple[float, str]:
    unit = form = None
    i = 0
    while i < len(words):
        word = words[i].upper()
        if word in UNITS:
            if unit is not None:
                raise ValueError("The option line: two units")
            unit = UNITS[word]
        elif word in FORMATS:
            form = word
        elif word == "S":
            pass
        elif word in ("Y", "Z", "H", "G"):
            raise ValueError("The file holds Y, Z, H or G parameters; Matchet reads S-parameters only")
        elif word == "R":
            if i + 1 == len(words) or not _NUMBER.fullmatch(words[i + 1]):
                raise ValueError("The option line: R needs a number of ohms after it")
            ohms = float(words[i + 1])
            if ohms != 50:
                raise ValueError(f"The file is measured against R {ohms:g} ohms; Matchet works in 50 ohms only")
            i += 1
        else:
            raise ValueError("The option line: unknown word (expected a unit, S, RI/MA/DB and R 50)")
        i += 1
    return unit or 1e9, form or "MA"


def _point(words: list[str], number: int, unit: float, form: str, last_hz: int | None) -> tuple[int, complex]:
    if len(words) != 3:
        raise ValueError(f"Line {number}: expected 3 numbers (frequency and S11), found {len(words)}; "
                         "a .s2p (two-port) file isn't supported")
    values = []
    for word in words:
        value = float(word) if _NUMBER.fullmatch(word) else math.nan
        if not math.isfinite(value):
            raise ValueError(f"Line {number}: not a number")
        values.append(value)
    hz_float = values[0] * unit
    if hz_float <= 0:
        raise ValueError(f"Line {number}: frequency must be above 0")
    if hz_float > MAX_HZ:
        raise ValueError(f"Line {number}: over 100 GHz")
    hz = round(hz_float)
    if last_hz is not None and hz <= last_hz:
        raise ValueError(f"Line {number}: frequencies must rise from line to line")
    a, b = values[1], values[2]
    if form == "RI":
        s11 = complex(a, b)
    else:
        size = a if form == "MA" else 10 ** (a / 20)
        s11 = cmath.rect(size, math.radians(b))
    if not cmath.isfinite(s11):
        raise ValueError(f"Line {number}: not a number")
    if abs(s11) > NOISE:
        raise ValueError(f"Line {number}: |S11| is {abs(s11):.2f}, more back than was sent "
                         "(over 1 can't be a real reflection)")
    return hz, s11
