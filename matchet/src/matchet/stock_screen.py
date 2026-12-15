"""What the NanoVNA's stock screen would draw for a sweep, for the app's NanoVNA view.

The layout follows NanoVNA-D 1.2.46 (GPL-3.0; the user's fork): plot.c and nanovna.h. This is Matchet's
own code; only the numbers (sizes, scales, colors) come from there. Coordinates are in the plot area,
300 x 232 px, x from the start frequency, y down from the top.
"""

import cmath
import math

WIDTH = 300   # plot area (nanovna.h WIDTH, HEIGHT)
HEIGHT = 232
GRID_Y = 29   # 8 rows (NGRIDY)


COLORS = ("#ffff00", "#00ffff", "#00ff00", "#ff00ff")  # traces 1-4, as the stock palette
CHANNELS = ("S11", "S21")
DEFAULT_TRACES = (("S11", "LOGMAG"), ("S21", "LOGMAG"), ("S11", "SMITH"), ("S21", "PHASE"))  # the stock four
OFF = "OFF"


def _linear(s: complex) -> float:
    return abs(s)


def _swr(s: complex) -> float:
    x = abs(s)
    return math.inf if x > 0.99 else (1 + x) / (1 - x)  # plot.c swr(): over 0.99 is infinite


def _z(s: complex) -> complex | None:
    """Impedance as plot.c works it (S11 into 50 ohms); None for an open (it divides by zero there)."""
    return None if s == 1 else 50 * (1 + s) / (1 - s)


def _r(s: complex) -> float:
    z = _z(s)
    return math.inf if z is None else abs(z.real)  # get_s11_r takes the absolute value


def _x(s: complex) -> float:
    z = _z(s)
    return math.inf if z is None else z.imag


def _mod_z(s: complex) -> float:
    z = _z(s)
    return math.inf if z is None else abs(z)


def _phase(s: complex) -> float:
    return math.degrees(cmath.phase(s))


def _fixed(v: float, places: int) -> str:
    """chprintf %.Nf: infinity prints as the font's ∞ and a space (after a minus sign if negative)."""
    if math.isinf(v):
        return ("-" if v < 0 else "") + "∞ "
    return f"{v:.{places}f}"


def _prefixed(v: float) -> str:
    """chprintf %.3F: the sign, then ftoaS (infinity as for %f)."""
    if math.isinf(v):
        return _fixed(v, 0)
    return ("-" if v < 0 else "") + _si(abs(v))


# plot.c trace_info_list: (value, how the marker's value prints, symbol, reference line, scale per division)
FORMATS = {
    "LOGMAG": (lambda s: _db(s), lambda v: _fixed(v, 2), "dB", 7, 10.0),
    "PHASE": (_phase, lambda v: _fixed(v, 2), "°", 4, 90.0),
    "SMITH": (None, None, "", 0, 1.0),
    "SWR": (_swr, lambda v: _fixed(v, 3), "", 0, 0.25),
    "LINEAR": (_linear, lambda v: _fixed(v, 6), "", 0, 0.125),
    "REAL": (lambda s: s.real, lambda v: _fixed(v, 6), "", 4, 0.25),
    "IMAG": (lambda s: s.imag, lambda v: _fixed(v, 6) + "j", "", 4, 0.25),
    "R": (_r, _prefixed, "Ω", 0, 100.0),
    "X": (_x, _prefixed, "Ω", 4, 100.0),
    "|Z|": (_mod_z, _prefixed, "Ω", 0, 50.0),
}
S21_FORMATS = ("LOGMAG", "PHASE", "SMITH", "LINEAR", "REAL", "IMAG")  # nanovna.h S11_AND_S21_TYPE_MASK


def check_traces(traces) -> tuple[tuple[str, str], ...]:
    """Four (channel, format) pairs, as the page or the settings file sends them, or ValueError saying which
    trace is wrong. OFF turns a trace off on either channel."""
    if not isinstance(traces, (list, tuple)) or len(traces) != 4:
        raise ValueError("The NanoVNA view needs four traces")
    checked = []
    for n, trace in enumerate(traces, 1):
        if not isinstance(trace, (list, tuple)) or len(trace) != 2:
            raise ValueError(f"Trace {n}: a channel and a format")
        channel, fmt = trace
        if channel not in CHANNELS:
            raise ValueError(f"Trace {n}: channel must be S11 or S21")
        if fmt != OFF and fmt not in FORMATS:
            raise ValueError(f"Trace {n}: unknown format")
        if channel == "S21" and fmt != OFF and fmt not in S21_FORMATS:
            raise ValueError(f"Trace {n}: S21 can't show {fmt} (it's worked from S11; as on the NanoVNA)")
        checked.append((channel, fmt))
    return tuple(checked)


def stock_screen(sweep: list[tuple[int, complex, complex]], marker: int, traces=DEFAULT_TRACES) -> dict:
    """sweep: (Hz, S11, S21) per point, in frequency order. marker: the marked point's index.
    traces: four (channel, format) pairs (check_traces); OFF ones are left out, the rest keep their colors."""
    traces = check_traces(traces)
    if len(sweep) < 2:
        raise ValueError("The NanoVNA view needs a sweep of 2 or more points")
    if type(marker) is not int or not 0 <= marker < len(sweep):  # not bool, float or text
        raise ValueError(f"The marker must be a point from 0 to {len(sweep) - 1}")
    start, stop = sweep[0][0], sweep[-1][0]
    xs = [WIDTH * i / (len(sweep) - 1) for i in range(len(sweep))]
    drawn = []
    for color, (channel, fmt) in zip(COLORS, traces):
        if fmt == OFF:
            continue
        values = [p[1] if channel == "S11" else p[2] for p in sweep]
        drawn.append({"color": color, **_trace(channel, fmt, values, xs, marker)})
    return {"grid_x": _grid_x(start, stop), "traces": drawn,
            "smith_grid": any(fmt == "SMITH" for _, fmt in traces),
            "marker": f"M1: {_frequency(sweep[marker][0])}", "marker_index": marker, "last_index": len(sweep) - 1,
            "start": f"START {_frequency(start)}", "stop": f"STOP {_frequency(stop)}"}


def _trace(channel: str, fmt: str, values: list[complex], xs: list[float], marker: int) -> dict:
    value, shown, symbol, ref_line, scale = FORMATS[fmt]
    if fmt == "SMITH":  # plot.c trace_print_info: "SMITH " then the marker's R+jX
        return {"label": f"{channel} SMITH {_impedance(values[marker])}Ω", "points": [_smith(s) for s in values]}
    numbers = [value(s) for s in values]
    points = _rectangular(xs, numbers, scale, ref_line, shift=fmt == "SWR")
    label = f"{channel} {fmt} {_si(scale)}{symbol}/ {shown(numbers[marker])}{symbol}"
    return {"label": label.rstrip(), "points": points}  # an ∞ with no symbol after it leaves a space


def _frequency(hz: int) -> str:
    """chprintf.c %q: digits in threes, a point after the first group, then the prefix: 7.150 000 MHz."""
    groups = f"{hz:,}".split(",")
    whole = groups[0] + ("." + " ".join(groups[1:]) if len(groups) > 1 else "")
    return f"{whole} {' kMGT'[len(groups) - 1].strip()}Hz"


def _si(value: float) -> str:
    """chprintf.c %F (ftoaS): about 4 significant digits, an SI prefix, no trailing zeros."""
    prefix, digits = "", 3
    if value >= 1000:
        for prefix in "kMG":
            value /= 1000
            if value < 1000:
                break
        digits -= 1
    elif 0 < value < 1:
        for prefix in "mµnp":
            value *= 1000
            if value >= 1:
                break
        digits -= 1
    digits -= 2 if value >= 100 else 1 if value >= 10 else 0
    text = f"{value:.{max(digits, 0)}f}"
    return (text.rstrip("0").rstrip(".") if "." in text else text) + prefix


def _impedance(s: complex) -> str:
    """R+jX as plot.c shows it: R without its sign (noise can push it a hair below 0); ∞ for an open."""
    if s == 1:
        return "∞"
    z = 50 * (1 + s) / (1 - s)
    return f"{_si(abs(z.real))}{'+' if z.imag >= 0 else '-'}j{_si(abs(z.imag))}"


def _db(s: complex) -> float:
    return 20 * math.log10(abs(s)) if s else -math.inf


def _smith(s: complex) -> list[float]:
    """plot.c cartesian_scale: the unit circle fills the plot height, centered."""
    radius = HEIGHT / 2
    return [WIDTH / 2 + s.real * radius, HEIGHT / 2 - s.imag * radius]


def _rectangular(xs: list[float], values: list[float], per_division: float, ref_line: int,
                 shift: bool = False) -> list[list[float]]:
    """plot.c trace_into_index: ref_line counts grid lines up from the bottom; off the plot, on its edge;
    infinite on the top edge. `shift` (SWR): one unit down, so 1.0 sits on the reference line."""
    ref_y, px = HEIGHT - ref_line * GRID_Y, GRID_Y / per_division
    if shift:
        ref_y += px
    return [[x, 0.0 if v == math.inf else min(max(ref_y - v * px, 0), HEIGHT)] for x, v in zip(xs, values)]


def _grid_x(start: int, stop: int) -> list[float]:
    """Vertical lines: both edges, and every multiple of the largest 5, 2 or 1 x 10^n Hz step that
    gives 4 or more divisions (plot.c update_grid)."""
    span = stop - start
    lines = [0.0]
    if span >= 1000:
        steps = [m * 10 ** n for n in range(8, 2, -1) for m in (5, 2, 1)]  # 500 MHz down to 1 kHz
        step = next((s for s in steps if span // s >= 4), 1000)             # never under 1 kHz
        hz = -(-start // step) * step  # the first multiple at or above the start
        lines += [WIDTH * (f - start) / span for f in range(hz, stop + 1, step) if start < f < stop]
    return lines + [float(WIDTH)]
