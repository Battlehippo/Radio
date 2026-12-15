"""L-networks: a coil and a capacitor that make one impedance look like 50 ohms at one frequency
(Pozar, Microwave Engineering, 4th ed., section 5.1). Parts are listed from the coax toward the load."""

import cmath
import math
from dataclasses import dataclass

from matchet.analysis import TWO_TO_ONE, shown, spans
from matchet.s11 import Reading, reading


ONE_PART_GAMMA = 0.01  # one part alone reaching this (SWR 1.02) is enough: the other is left out


@dataclass(frozen=True)
class Part:
    kind: str   # "L" (henries) or "C" (farads)
    place: str  # "in series", "across the load" or "across the coax"
    value: float


@dataclass(frozen=True)
class Network:
    parts: tuple[Part, ...]  # from the coax toward the load: two, or one when one part is enough
    low_pass: bool  # coil in series and capacitor across: also cuts harmonics (two coils don't)


def _series(x: float, w: float) -> Part:  # a reactance in series
    return Part("L", "in series", x / w) if x > 0 else Part("C", "in series", -1 / (w * x))


def _across(b: float, w: float, place: str) -> Part:  # a susceptance across
    return Part("C", place, b / w) if b > 0 else Part("L", place, -1 / (w * b))


def l_networks(load: complex, hz: float, z0: float = 50.0) -> list[Network]:
    """Every real L-network for `load` at `hz` (none if R isn't above 0 or the load isn't a number)."""
    r, x = load.real, load.imag
    if not (cmath.isfinite(load) and r > 0):
        return []
    w = 2 * math.pi * hz
    found = []
    under = r * r + x * x - z0 * r
    if under >= 0:  # across the load, then in series (Pozar 5.1, case R_L > Z0 side of the chart)
        for sign in (1, -1):
            b = (x + sign * math.sqrt(r / z0) * math.sqrt(under)) / (r * r + x * x)
            if abs(b) * z0 < 1e-9:  # R is z0 (to rounding): a series part alone cancels the reactance
                if x != 0:
                    found.append((_series(-x, w),))
                continue
            xs = 1 / b + x * z0 / r - z0 / (b * r)
            if xs != 0:
                found.append((_series(xs, w), _across(b, w, "across the load")))
    if r < z0:  # in series at the load, then across the coax
        for sign in (1, -1):
            b = sign * math.sqrt((z0 - r) / r) / z0
            xs = sign * math.sqrt(r * (z0 - r)) - x
            if xs != 0:
                found.append((_across(b, w, "across the coax"), _series(xs, w)))
    out = []
    for p in found:
        if len(p) == 1:
            n = Network(p, False)
            if n not in out:
                out.append(n)
            continue
        series = next(q for q in p if q.place == "in series")
        across = next(q for q in p if q.place != "in series")
        n = Network(p, series.kind == "L" and across.kind == "C")
        for alone in p:  # one part already close to 50 ohms: the other is near nothing (or absurdly big)
            single = Network((alone,), False)
            z = through_network(single, load, hz)
            if abs((z - z0) / (z + z0)) <= ONE_PART_GAMMA:
                n = single
                break
        if n not in out:
            out.append(n)
    return out


def through_network(n: Network, load: complex, hz: float) -> complex:
    """The impedance the coax sees: the load through the network's parts, from the load outward."""
    w = 2 * math.pi * hz
    z = load
    for p in reversed(n.parts):
        part = complex(0, w * p.value) if p.kind == "L" else complex(0, -1 / (w * p.value))
        z = z + part if p.place == "in series" else 1 / (1 / z + 1 / part)
    return z


NO_NETWORK_SWR = 1.2  # at or under this at the target: no network needed (desktop-tools.md B5, my call)
TINY_PF = 5.0  # a capacitor under this is about the stray capacitance of the wiring
TINY_UH = 0.05  # a coil under this is about the inductance of its own leads
MIN_OHMS = 1.0  # resistance under this is none: an open, a short or pure reactance, as far as a NanoVNA can tell


def match_lines(readings: list[Reading], target_hz: int, at_antenna: bool) -> list[str]:
    """More detail's "Matching network" lines (docs/plans/desktop-tools.md, part B): every L-network for
    the impedance at the target, each with its 2:1 width across this sweep; the widest is marked."""
    at = min(readings, key=lambda r: abs(r.hz - target_hz))
    where = ("at the antenna's feedpoint (the coax taken out)" if at_antenna
             else "at the radio end (where a tuner would sit)")
    z = at.impedance
    lines = [f"Matching network at {at.hz / 1e6:.3f} MHz, {where}: {_ohms(z)}"]
    if shown(at.swr) <= NO_NETWORK_SWR:
        return lines + [f"  SWR is {shown(at.swr):.2f} there: no network needed."]
    found = l_networks(z, at.hz) if z.real >= MIN_OHMS else []
    if not found:
        return lines + ["  It has no resistance to work with (an open, a short or pure reactance): "
                        "no L-network can match it."]
    widths = [_width(n, readings, at.hz) for n in found]
    widest = max(w for w, _ in widths)
    alone = [w for w, _ in widths].count(widest) == 1 and len(found) > 1  # a tie marks none
    for i, (n, (width, edge)) in enumerate(zip(found, widths), 1):
        parts = ", then ".join(_part(p) for p in n.parts)
        lines.append(f"  Option {i}: {parts}" + (" (one part is enough)" if len(n.parts) == 1 else ""))
        mark = " (widest 2:1)" if alone and width == widest else ""
        lines.append(f"    2:1 or better across {'at least ' if edge else ''}{_hz(width)} of this sweep "
                     f"with these parts{mark}.")
        if n.low_pass:
            lines.append("    Coil in series, capacitor across: low-pass, so it also cuts harmonics.")
        lines += [f"    {flag}" for flag in _flags(n)]
    lines.append("  Power: at 100 W the parts see hundreds of volts across the capacitor and amps through the "
                 "coil: use parts rated for it.")
    return lines


def _width(n: Network, readings: list[Reading], hz: float) -> tuple[float, bool]:
    """Width in Hz of the 2:1 stretch around hz with the network's fixed parts in place (0: none), and
    whether it runs into an edge of the sweep (then it's wider than this sweep can show)."""
    after = []
    for r in readings:
        z = through_network(n, r.impedance, r.hz)
        s11 = (z - 50) / (z + 50) if cmath.isfinite(z) else complex(1, 0)  # an open stays an open
        after.append(reading(r.hz, s11))
    for low, high in spans(after, TWO_TO_ONE):
        if low <= hz <= high:
            return high - low, low == readings[0].hz or high == readings[-1].hz
    return 0.0, False


def _hz(width: float) -> str:
    return f"{width / 1e6:.2f} MHz" if width >= 1e6 else f"{width / 1e3:.0f} kHz"


def _part(p: Part) -> str:
    if p.kind == "L":
        uh = p.value * 1e6
        value = f"{_sig3(uh)} uH" if uh >= 0.1 else f"{_sig3(uh * 1e3)} nH"
    else:
        pf = p.value * 1e12
        value = f"{_sig3(pf)} pF" if pf < 1000 else f"{_sig3(pf / 1e3)} nF"
    return f"{value} {p.place}"


def _sig3(v: float) -> str:
    """3 significant digits, never in e-notation (1090, not 1.09e+03)."""
    return f"{v:.{max(0, 2 - math.floor(math.log10(v)))}f}"


def _flags(n: Network) -> list[str]:
    out = []
    for p in n.parts:
        if p.kind == "C" and p.value * 1e12 < TINY_PF:
            out.append(f"The capacitor is under {TINY_PF:g} pF: about stray capacitance, hard to build.")
        if p.kind == "L" and p.value * 1e6 < TINY_UH:
            out.append(f"The coil is under {TINY_UH:g} uH: about a lead's own inductance, hard to build.")
    return out


def _ohms(z: complex) -> str:
    return f"{z.real:.1f} {'+' if z.imag >= 0 else '-'} j{abs(z.imag):.1f} ohms"
