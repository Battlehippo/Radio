"""SVG plots of a sweep: SWR across the band, and the Smith chart.

Drawn by hand (no plotting library), so the command's saved files and the app's window show
the same drawings. Saved files carry their own colors (standalone=True); the app asks for
standalone=False and colors them from its stylesheet by class, since its Content Security
Policy blocks inline styles (and that lets the plots follow dark mode).
"""

import math
from xml.sax.saxutils import escape

from matchet.analysis import THREE_TO_ONE, TWO_TO_ONE, spans
from matchet.bands import BANDS
from matchet.fault import Reflections
from matchet.s11 import Reading

# SWR plot: plot area in SVG units. SWR runs 1 to 10 on a log scale: the part that matters
# (1 to 3) gets most of the height, and anything worse sits at the top.
W, H = 640, 320
LEFT, TOP, RIGHT, BOTTOM = 56, 28, 620, 280
SWR_TOP = 10.0
KEY_LINE = 26  # the through-the-coax key's own line, under the frequencies
SWR_TICKS = (1, 1.5, 2, 3, 5, 10)

# Smith chart, with a key underneath: short lines, so they fit the chart's width.
SIZE = 340
KEY = 78  # the key's three lines, under -jX
JX_LINE = 18  # -jX's baseline, below the circle
CX = CY = SIZE / 2
R = 150

STYLE = """
  text { font: 12px -apple-system, "Segoe UI", sans-serif; fill: #333; }
  .plot-area { fill: #fff; stroke: #bbb; }
  .grid { stroke: #e3e3e3; }
  .two-to-one, .swr-2 { stroke: #2e7d32; stroke-dasharray: 5 4; fill: none; }
  .swr, .trace { fill: none; stroke: #1f4fa3; stroke-width: 2; }
  .swr-antenna { fill: none; stroke: #1f4fa3; stroke-width: 2; stroke-dasharray: 6 4; }
  .swr-before, .trace-before { fill: none; stroke: #666; stroke-width: 1.5; stroke-dasharray: 3 3; }
  .best, .echo { fill: #c62828; }
  .edge, .r-50, .axis { fill: none; stroke: #888; }  /* 3.5:1 on white (WCAG 1.4.11); #999 was 2.85:1 */
  .note { fill: #2e7d32; }
  .target { stroke: #666; stroke-dasharray: 2 3; }
  .target-label { fill: #666; }
  .ham-band { fill: #2e7d32; fill-opacity: 0.12; }
  .under-2 { fill: #2e7d32; fill-opacity: 0.14; }
  .under-3 { fill: #9c5c00; fill-opacity: 0.12; }
  .three-to-one { stroke: #9c5c00; stroke-dasharray: 5 4; fill: none; }
  .note-3 { fill: #9c5c00; }
  text.edge-label { paint-order: stroke; stroke: #fff; stroke-width: 3px; stroke-linejoin: round; }
"""


def swr_svg(readings: list[Reading], band: str, standalone: bool = True, target_hz: int | None = None,
            ham_bands: bool = False, antenna_end: list[Reading] | None = None,
            reference: list[Reading] | None = None) -> str:
    """`target_hz`: the frequency the person wants (already checked to be in the band), marked with a line.
    `ham_bands`: a sweep across several bands (`band` names what was measured), with the bands shaded.
    Otherwise it's one band's antenna, shaded where SWR is 3 or under (most built-in tuners) and 2 or
    under (no tuner), with a 3:1 line beside the 2:1 one.
    `antenna_end`: the same sweep with the coax taken out (feedline.py), drawn dashed with a key.
    `reference`: an earlier sweep to compare with (compare.py), drawn in short dashes with a key; only its
    points inside this sweep's range are drawn."""
    _need_two(readings)
    start, stop = readings[0].hz, readings[-1].hz

    def x(hz: float) -> float:
        return LEFT + (hz - start) / (stop - start) * (RIGHT - LEFT)

    pts = [(x(r.hz), _swr_y(r.swr)) for r in readings]
    best = min(range(len(readings)), key=lambda i: readings[i].swr)
    parts = [f'<rect class="plot-area" x="{LEFT}" y="{TOP}" width="{RIGHT - LEFT}" height="{BOTTOM - TOP}"/>']
    if ham_bands:
        for low, high in BANDS.values():
            if start <= low and high <= stop:  # at least 1 unit wide, so 30 m's 50 kHz still shows
                parts.append(f'<rect class="ham-band" x="{x(low):.2f}" y="{TOP}" '
                             f'width="{max(1.0, x(high) - x(low)):.2f}" height="{BOTTOM - TOP}"/>')
    else:
        for limit, cls in ((THREE_TO_ONE, "under-3"), (TWO_TO_ONE, "under-2")):  # 2:1 drawn over 3:1
            for low, high in spans(readings, limit):
                parts.append(f'<rect class="{cls}" x="{x(low):.2f}" y="{TOP}" '
                             f'width="{max(1.0, x(high) - x(low)):.2f}" height="{BOTTOM - TOP}"/>')
    for swr in SWR_TICKS:
        y = _swr_y(swr)
        parts.append(f'<line class="grid" x1="{LEFT}" y1="{y:.2f}" x2="{RIGHT}" y2="{y:.2f}"/>')
        parts.append(f'<text x="{LEFT - 8}" y="{y + 4:.2f}" text-anchor="end">{swr:g}</text>')
    y2 = _swr_y(2)
    parts.append(f'<line class="two-to-one" x1="{LEFT}" y1="{y2:.2f}" x2="{RIGHT}" y2="{y2:.2f}"/>')
    parts.append(f'<text class="note" x="{RIGHT - 4}" y="{y2 - 5:.2f}" text-anchor="end">2:1</text>')
    if not ham_bands:
        y3 = _swr_y(THREE_TO_ONE)
        parts.append(f'<line class="three-to-one" x1="{LEFT}" y1="{y3:.2f}" x2="{RIGHT}" y2="{y3:.2f}"/>')
        parts.append(f'<text class="note-3" x="{RIGHT - 4}" y="{y3 - 5:.2f}" text-anchor="end">3:1</text>')
    for hz, anchor in ((start, "start"), ((start + stop) / 2, "middle"), (stop, "end")):  # edge labels stay inside
        parts.append(f'<text x="{x(hz):.2f}" y="{BOTTOM + 18}" text-anchor="{anchor}">{hz / 1e6:.3f}</text>')
    if target_hz is not None:
        tx = x(target_hz)
        parts.append(f'<line class="target" x1="{tx:.2f}" y1="{TOP}" x2="{tx:.2f}" y2="{BOTTOM}"/>')
        # The label goes on whichever side of the line has more room.
        side, anchor = (tx + 4, "start") if tx < (LEFT + RIGHT) / 2 else (tx - 4, "end")
        parts.append(f'<text class="target-label" x="{side:.2f}" y="{TOP + 4}" dominant-baseline="hanging" text-anchor="{anchor}">'
                     f'target {target_hz / 1e6:.3f}</text>')
    if reference:
        parts.append(_polyline("swr-before", [(x(r.hz), _swr_y(r.swr)) for r in reference if start <= r.hz <= stop]))
    if antenna_end:
        parts.append(_polyline("swr-antenna", [(x(r.hz), _swr_y(r.swr)) for r in antenna_end]))
    key = ("solid: radio end now, long dashes: at the antenna, short dashes: before" if antenna_end and reference
           else "solid: radio end, dashed: at the antenna" if antenna_end
           else "solid: now, dashed: before" if reference else None)
    if key:  # on its own line under the frequencies: beside the title, larger lettering would run into it
        parts.append(f'<text class="key" x="{RIGHT}" y="{H + KEY_LINE - 6}" text-anchor="end">{key}</text>')
    parts.append(_polyline("swr", pts))
    bx, by = pts[best]
    parts.append(f'<circle class="best" cx="{bx:.2f}" cy="{by:.2f}" r="4"/>')
    what = "SWR (MHz), ham bands shaded" if ham_bands else "SWR across the band (MHz)"
    # Hung from its top: lettering the window enlarges grows down toward the plot, not off the top.
    parts.append(f'<text x="{LEFT}" y="4" dominant-baseline="hanging">{escape(band)}: {what}</text>')
    low = readings[best]
    said = f"{band}: SWR from {_mhz(start)} to {_mhz(stop)} MHz, lowest {_swr_words(low.swr)} at {_mhz(low.hz)} MHz"
    return _svg(W, H + (KEY_LINE if key else 0), parts, standalone, said)


ECHO_FLOOR_DB = -60  # the bottom of the echo plot


def fault_svg(r: Reflections, standalone: bool = True) -> str:
    """Echo level (0 dB at the top) against distance along the cable, each listed echo marked.
    Draws in the SWR plot's classes, so the window's stylesheet colors it the same."""
    far = r.distances_m[-1]

    def x(d: float) -> float:
        return LEFT + d / far * (RIGHT - LEFT)

    def y(db: float) -> float:
        return TOP + min(1.0, max(0.0, db / ECHO_FLOOR_DB)) * (BOTTOM - TOP)

    parts = [f'<rect class="plot-area" x="{LEFT}" y="{TOP}" width="{RIGHT - LEFT}" height="{BOTTOM - TOP}"/>']
    for db in range(0, ECHO_FLOOR_DB - 1, -20):
        parts.append(f'<line class="grid" x1="{LEFT}" y1="{y(db):.2f}" x2="{RIGHT}" y2="{y(db):.2f}"/>')
        parts.append(f'<text x="{LEFT - 8}" y="{y(db) + 4:.2f}" text-anchor="end">{db}</text>')
    for d, anchor in ((0, "start"), (far / 2, "middle"), (far, "end")):
        parts.append(f'<text x="{x(d):.2f}" y="{BOTTOM + 18}" text-anchor="{anchor}">{d:g}</text>')
    parts.append(_polyline("swr", [(x(d), y(db)) for d, db in zip(r.distances_m, r.levels_db)]))
    for echo in r.echoes:
        parts.append(f'<circle class="echo" cx="{x(echo.distance_m):.2f}" cy="{y(echo.level_db):.2f}" r="4"/>')
    parts.append(f'<text x="{LEFT}" y="{TOP - 10}">Echoes along the cable (m), dB</text>')
    n = len(r.echoes)
    found = "no echoes" if n == 0 else "1 echo, listed in the report" if n == 1 else f"{n} echoes, listed in the report"
    return _svg(W, H, parts, standalone, f"Echoes along the cable, 0 to {far:g} m: {found}")


ANTENNA_KEY = ("Center: a perfect match. Red dot: best match.",
               "Inside the dashed circle: SWR under 2.",
               "Solid circle through the center: R = 50 ohms.")
# A cable with an open or shorted end: its echo's phase turns a full lap for every extra half
# wavelength of cable, and loss pulls the trace in from the edge as the frequency rises.
CABLE_KEY = ("Center: a perfect match. Edge: all comes back.",
             "An open or shorted cable laps near the edge,",
             "a lap per half wave; loss pulls it inward.")


def smith_svg(readings: list[Reading], standalone: bool = True, cable: bool = False,
              reference: list[Reading] | None = None) -> str:
    """`cable`: a cable's trace, with no best-match dot and a key about its laps.
    `reference`: an earlier sweep to compare with (compare.py), drawn dashed under this one."""
    _need_two(readings)
    pts = [_smith_xy(r.s11) for r in readings]
    best = min(range(len(readings)), key=lambda i: readings[i].swr)
    bx, by = pts[best]
    parts = [
        f'<circle class="edge" cx="{CX}" cy="{CY}" r="{R}"/>',  # |S11| = 1: everything comes back
        f'<circle class="r-50" cx="{CX + R / 2}" cy="{CY}" r="{R / 2}"/>',  # every impedance with R = 50 ohms
        f'<line class="axis" x1="{CX - R}" y1="{CY}" x2="{CX + R}" y2="{CY}"/>',  # pure resistance, X = 0
        f'<circle class="swr-2" cx="{CX}" cy="{CY}" r="{R / 3:.4f}"/>',  # inside: SWR under 2
        *([_polyline("trace-before", [_smith_xy(r.s11) for r in reference])] if reference else []),
        _polyline("trace", pts),
        *([] if cable else [f'<circle class="best" cx="{bx:.4f}" cy="{by:.4f}" r="4"/>']),
        # A halo in the background's color (edge-label): a cable's laps ran through these (walk-through 2026-12-17).
        f'<text class="edge-label" x="{CX - R + 4}" y="{CY - 6}" text-anchor="start">short</text>',
        f'<text class="edge-label" x="{CX + R - 4}" y="{CY - 6}" text-anchor="end">open</text>',
        # Hung from the top edge, and the bottom one a line lower than the circle: lettering the window
        # enlarges (side by side, user 2026-12-16) grows into the margins, not off the chart.
        f'<text x="{CX}" y="5" dominant-baseline="hanging" text-anchor="middle">+jX (inductive)</text>',
        f'<text x="{CX}" y="{CY + R + JX_LINE}" text-anchor="middle">-jX (capacitive)</text>',
    ]
    span = f"{_mhz(readings[0].hz)} to {_mhz(readings[-1].hz)} MHz"
    said = (f"Smith chart of the cable, {span}" if cable else
            f"Smith chart, {span}: best match SWR {_swr_words(readings[best].swr)} at {_mhz(readings[best].hz)} MHz")
    if not standalone:  # the window shows the key as a caption under the chart (smith_key), so it wraps
        return _svg(SIZE, SIZE + JX_LINE + 4, parts, standalone, said)
    key = smith_key(cable, reference=bool(reference))
    parts += [f'<text x="10" y="{SIZE + JX_LINE + 18 * (i + 1)}">{line}</text>' for i, line in enumerate(key)]
    return _svg(SIZE, SIZE + KEY + 18 * (len(key) - 3), parts, standalone, said)


def smith_key(cable: bool = False, reference: bool = False) -> list[str]:
    """What the Smith chart's marks mean: an antenna's, or a cable's; and the reference's dashed trace."""
    return [*(CABLE_KEY if cable else ANTENNA_KEY), *(["Dashed: before (the reference)."] if reference else [])]


def _swr_y(swr: float) -> float:
    capped = min(swr, SWR_TOP)  # infinite and off-scale SWR sit at the top
    return BOTTOM - math.log10(capped) / math.log10(SWR_TOP) * (BOTTOM - TOP)


def _smith_xy(s11: complex) -> tuple[float, float]:
    """The Smith chart is S11 itself: right is +real, up is +imaginary (SVG y grows down)."""
    size = abs(s11)
    if size > 1:  # measurement noise just past the edge: draw it on the edge
        s11 /= size
    return CX + R * s11.real, CY - R * s11.imag


def _polyline(cls: str, pts: list[tuple[float, float]]) -> str:
    return f'<polyline class="{cls}" points="{" ".join(f"{x:.4f},{y:.4f}" for x, y in pts)}"/>'


def _svg(width: int, height: int, parts: list[str], standalone: bool, said: str) -> str:
    """`said`: the chart's answer in words, its <title>: a screen reader reads that for the whole picture
    (role="img"), not each line and label (next-phase.md 2d item 2)."""
    body = "\n  ".join(parts)
    own_colors = f'  <style>{STYLE}</style>\n  <rect width="100%" height="100%" fill="#fff"/>\n' if standalone else ""
    return (f'<svg xmlns="http://www.w3.org/2000/svg" role="img" viewBox="0 0 {width} {height}" width="{width}" '
            f'height="{height}">\n  <title>{escape(said)}</title>\n{own_colors}  {body}\n</svg>\n')


def _mhz(hz: float) -> str:
    return f"{hz / 1e6:.3f}"


def _swr_words(swr: float) -> str:
    return f"{swr:.1f}" if math.isfinite(swr) else "off the scale"


def _need_two(readings: list[Reading]) -> None:
    if len(readings) < 2:
        raise ValueError("A plot needs at least 2 readings")
