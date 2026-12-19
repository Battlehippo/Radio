"""Before/after compare (docs/plans/multiband-and-compare.md, part B): how a band's best match moved
since a reference sweep (one kept in the app, or a .s1p file), in words.

A trimmed wire's best match moves the opposite way to its length, by about the same percent, so a move up
is "consistent with shortening it". Only consistent with: the words never claim a trim happened, since a
nearby object, the weather or a different cable moves it too. The best point can only be told to one step
between points, so a move of one step or less is "no measurable change", and the coarser sweep's step is
the most the move is known to."""

from matchet.analysis import NOTHING_SWR, summarize, width_text
from matchet.s11 import Reading

FAIR = "  Both sweeps should use the same calibration and cable for a fair comparison."


def check_overlap(before: list[Reading], start: int, stop: int) -> None:
    """ValueError unless the reference shares a stretch of frequencies with start-stop (checked before
    connecting to the NanoVNA: a 20 m file can't be compared with a 40 m sweep)."""
    low, high = max(before[0].hz, start), min(before[-1].hz, stop)
    if low >= high:
        raise ValueError(f"The reference ({_range(before[0].hz, before[-1].hz)} MHz) doesn't overlap this sweep "
                         f"({_range(start, stop)} MHz): compare sweeps of the same band")


def since_reference(before: list[Reading], now: list[Reading]) -> list[str]:
    """The "Since the reference" lines: first the move, last the fair-comparison line. Explanations start
    with two spaces, as in the rest of the report."""
    check_overlap(before, now[0].hz, now[-1].hz)
    low, high = max(before[0].hz, now[0].hz), min(before[-1].hz, now[-1].hz)
    shared = [[r for r in readings if low <= r.hz <= high] for readings in (before, now)]
    partial = (low, high) != (now[0].hz, now[-1].hz)
    where = [f"  Compared over {_range(low, high)} MHz only: the range both sweeps cover."] if partial else []
    if any(len(part) < 2 for part in shared):
        raise ValueError(f"The reference and this sweep share too few points ({_range(low, high)} MHz) to compare")
    was, is_ = (min(part, key=lambda r: r.swr) for part in shared)
    for best, which in ((was, "the reference"), (is_, "this sweep")):
        if best.swr > NOTHING_SWR:
            return [f"Since the reference: no best match to compare: {which} reads SWR over 10 everywhere.",
                    *where, FAIR]
    # No clear dip (the band report's "No clear dip"): the lowest point of a flat line is no best match
    flat = [summarize(part, target_hz=part[0].hz).flat for part in shared]
    if any(flat):
        which = ("neither sweep has a" if all(flat) else "the reference has no" if flat[0] else "this sweep has no")
        return [f"Since the reference: no best match to compare: {which} clear dip.",
                f"Best SWR: {_swr(was.swr)} before, {_swr(is_.swr)} now.", *where, FAIR]
    step = max(_step(readings) for readings in (before, now))
    moved = is_.hz - was.hz
    if abs(moved) <= step:
        lines = [f"Since the reference: no measurable change in the best match ({_mhz(was.hz)} MHz before, "
                 f"{_mhz(is_.hz)} MHz now, within one {width_text(step)} step between points)."]
    else:
        percent = abs(moved) / was.hz * 100
        way, trim = ("up", "shortening") if moved > 0 else ("down", "lengthening")
        lines = [f"Since the reference: the best match moved {way} {width_text(abs(moved))} ({percent:.1f}%), from "
                 f"{_mhz(was.hz)} to {_mhz(is_.hz)} MHz.",
                 f"  That's consistent with {trim} the antenna about {percent:.1f}% (or with anything else that "
                 f"moves it: nearby objects, a different cable). Known to within {width_text(step)}, the step between points."]
    edges = [which for best, part, which in ((was, shared[0], "before"), (is_, shared[1], "now"))
             if best in (part[0], part[-1])]
    if edges:
        lines.append(f"  The best match {' and '.join(edges)} is at the edge of the compared range, so the real best "
                     "may be beyond it, and the move may be larger.")
    lines.append(f"Best SWR: {_swr(was.swr)} before, {_swr(is_.swr)} now.")
    lines.append(f"2:1 bandwidth: {_width(shared[0], was)} before, {_width(shared[1], is_)} now.")
    return [*lines, *where, FAIR]


def _width(readings: list[Reading], best: Reading) -> str:
    s = summarize(readings, target_hz=best.hz)
    if s.two_to_one is None:
        return "none under 2:1"
    low, high = s.two_to_one
    edge = s.two_to_one_reaches_low or s.two_to_one_reaches_high  # it may go on past the compared range
    return ("at least " if edge else "") + width_text(high - low)


def _step(readings: list[Reading]) -> float:
    return (readings[-1].hz - readings[0].hz) / (len(readings) - 1)


def _mhz(hz: float) -> str:
    return f"{hz / 1e6:.3f}"


def _range(start: float, stop: float) -> str:
    return f"{_mhz(start)}-{_mhz(stop)}"


def _swr(swr: float) -> str:
    return "infinite" if swr == float("inf") else f"{swr:.2f}"
