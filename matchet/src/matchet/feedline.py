"""See through the coax: from what the NanoVNA reads at the radio end to the antenna's own end.

The echo from the antenna comes back down the coax delayed and weakened, so the radio end's SWR looks
better than the antenna's. With the coax's length, velocity factor and loss (from a cable check), that's
undone point by point:

    S11 at the antenna = S11 measured x 10^(loss dB / 10) x e^(+j 4 pi f length / (VF c))

The loss figure is one way; the echo makes the trip twice, so 2 x loss dB, and as an amplitude /20.
"""

import cmath
import math
from dataclasses import dataclass

from matchet.cable import C, CableResult
from matchet.s11 import NOISE, Reading, reading


@dataclass(frozen=True)
class Feedline:
    length_m: float
    vf: float
    loss_db: dict[int, float]  # one-way loss in dB at the frequencies the cable check measured


def feedline_from(result: CableResult) -> Feedline:
    """The coax from a cable check, or ValueError saying why it can't be used."""
    if result.end not in ("open", "short"):
        raise ValueError("The cable check found no far end (nothing reflected): check it with the far end open")
    if result.length_m is None or result.vf is None:
        raise ValueError("The cable check found no length for the coax")
    if not result.loss_db:
        raise ValueError("The cable check measured no loss (its sweep didn't reach 7 MHz)")
    return Feedline(result.length_m, result.vf, dict(result.loss_db))


def loss_at(line: Feedline, hz: float) -> float:
    """One-way loss at hz: straight in sqrt(frequency) between the checked frequencies (coax loss is
    mostly in the conductors, which grows as sqrt(f)); beyond them, the nearest scaled by sqrt(f)."""
    points = sorted(line.loss_db.items())
    if hz <= points[0][0]:
        return points[0][1] * math.sqrt(hz / points[0][0])
    if hz >= points[-1][0]:
        return points[-1][1] * math.sqrt(hz / points[-1][0])
    for (f0, l0), (f1, l1) in zip(points, points[1:]):
        if f0 <= hz <= f1:
            share = (math.sqrt(hz) - math.sqrt(f0)) / (math.sqrt(f1) - math.sqrt(f0))
            return l0 + share * (l1 - l0)
    raise AssertionError("unreachable: hz is inside the checked range")


def at_antenna(line: Feedline, readings: list[Reading]) -> tuple[list[Reading], int]:
    """The readings turned back to the antenna's end, and how many came out as more than a full
    reflection (left out: the coax figures don't fit those points)."""
    out, beyond = [], 0
    for r in readings:
        back = r.s11 * 10 ** (loss_at(line, r.hz) / 10) * cmath.exp(4j * math.pi * r.hz * line.length_m / (line.vf * C))
        if abs(back) > NOISE:
            beyond += 1
            continue
        out.append(reading(r.hz, back if abs(back) <= 1 else back / abs(back)))  # noise just past 1: on the edge
    return out, beyond


def line_loss_db(matched_db: float, swr_at_antenna: float) -> float:
    """The coax's total loss with a mismatch at the antenna (ARRL Antenna Book, Transmission Lines)."""
    if math.isinf(swr_at_antenna):
        return math.inf
    g = (swr_at_antenna - 1) / (swr_at_antenna + 1)
    a = 10 ** (matched_db / 10)
    return 10 * math.log10((a * a - g * g) / (a * (1 - g * g)))
