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


def stock_screen(sweep: list[tuple[int, complex, complex]], marker: int) -> dict:
    """sweep: (Hz, S11, S21) per point, in frequency order. marker: the marked point's index."""
    if len(sweep) < 2:
        raise ValueError("The NanoVNA view needs a sweep of 2 or more points")
    if type(marker) is not int or not 0 <= marker < len(sweep):  # not bool, float or text
        raise ValueError(f"The marker must be a point from 0 to {len(sweep) - 1}")
    start, stop = sweep[0][0], sweep[-1][0]
    xs = [WIDTH * i / (len(sweep) - 1) for i in range(len(sweep))]
    s11, s21 = [p[1] for p in sweep], [p[2] for p in sweep]
    db11, db21 = [_db(s) for s in s11], [_db(s) for s in s21]
    phase21 = [math.degrees(cmath.phase(s)) for s in s21]
    return {"grid_x": _grid_x(start, stop),
            "traces": [
                {"label": f"S11 LOGMAG 10dB/ {db11[marker]:.2f}dB", "color": "#ffff00",
                 "points": _rectangular(xs, db11, 10, 7)},
                {"label": f"S21 LOGMAG 10dB/ {db21[marker]:.2f}dB", "color": "#00ffff",
                 "points": _rectangular(xs, db21, 10, 7)},
                {"label": f"S11 SMITH {_impedance(s11[marker])}Ω",
                 "color": "#00ff00", "points": [_smith(s) for s in s11]},
                {"label": f"S21 PHASE 90°/ {phase21[marker]:.2f}°", "color": "#ff00ff",
                 "points": _rectangular(xs, phase21, 90, 4)}],
            "marker": f"M1: {_frequency(sweep[marker][0])}", "marker_index": marker, "last_index": len(sweep) - 1,
            "start": f"START {_frequency(start)}", "stop": f"STOP {_frequency(stop)}"}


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


def _rectangular(xs: list[float], values: list[float], per_division: float, ref_line: int) -> list[list[float]]:
    """plot.c trace_into_index: ref_line counts grid lines up from the bottom; off the plot, on its edge."""
    ref_y, px = HEIGHT - ref_line * GRID_Y, GRID_Y / per_division
    return [[x, min(max(ref_y - v * px, 0), HEIGHT)] for x, v in zip(xs, values)]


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
