"""The SVG plots: points land where known answers say they must.

Tests read positions back out of the SVG (parsed as XML), so they check the drawing itself,
not just that some SVG came out."""

import math
import re
import xml.etree.ElementTree as ET

import pytest
from test_analysis import antenna

from matchet.plots import CY, R, smith_svg, swr_svg
from matchet.s11 import reading

SVG = "{http://www.w3.org/2000/svg}"


def parse(svg):
    return ET.fromstring(svg)


def find(root, tag, cls):
    found = [e for e in root.iter(SVG + tag) if cls in e.get("class", "").split()]
    assert found, f"no <{tag} class={cls}>"
    return found


def points(element):
    return [tuple(map(float, p.split(","))) for p in element.get("points").split()]


# --- SWR across the band ----------------------------------------------------------------------

def swr_plot(readings, band="40m"):
    return parse(swr_svg(readings, band))


def test_swr_plot_has_one_point_per_reading_from_edge_to_edge():
    root = swr_plot(antenna(7_150_000, 60_000))
    [trace] = find(root, "polyline", "swr")
    pts = points(trace)
    [axis] = find(root, "rect", "plot-area")
    left, width = float(axis.get("x")), float(axis.get("width"))
    assert len(pts) == 101
    assert pts[0][0] == pytest.approx(left) and pts[-1][0] == pytest.approx(left + width)


def test_swr_1_sits_on_the_bottom_and_swr_2_on_the_2_to_1_line():
    readings = antenna(7_150_000, 60_000)
    root = swr_plot(readings)
    pts = points(find(root, "polyline", "swr")[0])
    [area] = find(root, "rect", "plot-area")
    bottom = float(area.get("y")) + float(area.get("height"))
    [line] = find(root, "line", "two-to-one")
    best = min(range(len(readings)), key=lambda i: readings[i].swr)
    assert pts[best][1] == pytest.approx(bottom)  # SWR 1.00 at 7.150
    # SWR is exactly 2 at 7.090 MHz (reading 30: 7.000 + 30 x 3 kHz) for this antenna.
    assert readings[30].swr == pytest.approx(2.0, abs=0.001)
    assert pts[30][1] == pytest.approx(float(line.get("y1")), abs=0.1)


def test_higher_swr_is_higher_on_the_plot():
    readings = antenna(7_150_000, 60_000)
    pts = points(find(swr_plot(readings), "polyline", "swr")[0])
    assert pts[0][1] < pts[30][1] < pts[50][1]  # SVG y grows downward: SWR 4.9 above 2.0 above 1.0


def test_off_the_scale_and_infinite_swr_stay_inside_the_plot():
    readings = [reading(7_000_000 + i * 30_000, complex(s, 0)) for i, s in enumerate([0.99, 1.0, 0.0])]
    root = swr_plot(readings)
    [area] = find(root, "rect", "plot-area")
    top = float(area.get("y"))
    pts = points(find(root, "polyline", "swr")[0])
    assert pts[0][1] == pytest.approx(top) and pts[1][1] == pytest.approx(top)


def test_the_best_match_is_marked():
    readings = antenna(7_153_000, 60_000)
    root = swr_plot(readings)
    [best] = find(root, "circle", "best")
    pts = points(find(root, "polyline", "swr")[0])
    assert (float(best.get("cx")), float(best.get("cy"))) == pytest.approx(pts[51])  # 7.153 MHz


def test_the_target_is_marked_with_a_line_and_its_frequency():
    # So the gap between the dip and where you want it shows at a glance (UI review 2026-11-16).
    root = parse(swr_svg(antenna(7_150_000, 60_000), "40m", target_hz=7_074_000))
    [area] = find(root, "rect", "plot-area")
    left, top, width, height = (float(area.get(k)) for k in ("x", "y", "width", "height"))
    [line] = find(root, "line", "target")
    x = left + 74_000 / 300_000 * width  # 7.074 is 74 kHz into the 300 kHz band
    assert (float(line.get("x1")), float(line.get("x2"))) == pytest.approx((x, x))
    assert (float(line.get("y1")), float(line.get("y2"))) == pytest.approx((top, top + height))
    assert "target 7.074" in [t.text for t in root.iter(SVG + "text")]


def test_no_target_no_line():
    root = swr_plot(antenna(7_150_000, 60_000))
    assert not [e for e in root.iter(SVG + "line") if "target" in e.get("class", "")]


def test_axis_labels():
    root = swr_plot(antenna(7_150_000, 60_000))
    labels = [t.text for t in root.iter(SVG + "text")]
    assert {"7.000", "7.150", "7.300", "1", "2", "3", "10"} <= set(labels)
    assert any("40m" in label for label in labels)


# Display review 2026-11-19: where it works with no tuner (SWR 2 or under) and with most built-in
# tuners (3 or under) is shaded, so the usable stretch shows at a glance.

def shade_x(root, cls):
    [area] = find(root, "rect", "plot-area")
    left, width = float(area.get("x")), float(area.get("width"))
    return [((float(r.get("x")) - left) / width * 300_000 + 7_000_000,
             (float(r.get("x")) + float(r.get("width")) - left) / width * 300_000 + 7_000_000)
            for r in find(root, "rect", cls)]


def test_the_2_to_1_and_3_to_1_stretches_are_shaded():
    root = swr_plot(antenna(7_150_000, 60_000))
    [(low2, high2)] = shade_x(root, "under-2")
    [(low3, high3)] = shade_x(root, "under-3")
    assert (low2, high2) == pytest.approx((7_090_000, 7_210_000), abs=1_500)
    assert (low3, high3) == pytest.approx((7_052_020, 7_247_980), abs=1_500)


def test_a_3_to_1_line_is_drawn_and_labelled():
    root = swr_plot(antenna(7_150_000, 60_000))
    [line] = find(root, "line", "three-to-one")
    assert [e for e in find(root, "line", "grid") if e.get("y1") == line.get("y1")]  # on the 3 tick
    assert "3:1" in [t.text for t in root.iter(SVG + "text")]


def test_every_stretch_is_shaded_not_just_the_best():
    two_dips = antenna(7_050_000, 30_000)[:51] + antenna(7_250_000, 30_000)[51:]
    assert len(shade_x(swr_plot(two_dips), "under-2")) == 2


def test_nothing_under_3_means_no_shading():
    root = swr_plot(antenna(7_150_000, 60_000, r=200))  # SWR 4 at best
    assert not [e for e in root.iter(SVG + "rect") if {"under-2", "under-3"} & set(e.get("class", "").split())]


def test_a_sweep_across_bands_shades_the_bands_not_the_tuner_ranges():
    root = parse(swr_svg(antenna(7_150_000, 60_000), "1:1 transformer", ham_bands=True))
    assert not [e for e in root.iter(SVG + "rect") if "under-2" in e.get("class", "")]
    assert not [e for e in root.iter(SVG + "line") if "three-to-one" in e.get("class", "")]


# --- Smith chart ------------------------------------------------------------------------------

def smith(readings):
    root = parse(smith_svg(readings))
    [edge] = find(root, "circle", "edge")
    cx, cy, r = (float(edge.get(k)) for k in ("cx", "cy", "r"))
    return root, cx, cy, r


def test_smith_known_points():
    # S11 = 0: the center (perfect match). S11 = 1: right edge (open). -1: left edge (short).
    # +j: top (pure inductance). The trace draws exactly these, in order.
    readings = [reading(1_000_000 + i, s) for i, s in enumerate([0, 1, -1, 1j, -1j])]
    root, cx, cy, r = smith(readings)
    pts = points(find(root, "polyline", "trace")[0])
    expected = [(cx, cy), (cx + r, cy), (cx - r, cy), (cx, cy - r), (cx, cy + r)]
    assert [c for p in pts for c in p] == pytest.approx([c for p in expected for c in p])


def test_smith_edge_labels_sit_inside_the_circle():
    # On the edge itself the circle's line runs through the word and its end is cut off (UI review 2026-12-15).
    root, cx, cy, r = smith(antenna(7_150_000, 60_000))
    labels = {t.text: float(t.get("x")) for t in root.iter("{http://www.w3.org/2000/svg}text") if t.text in ("short", "open")}
    assert labels["short"] >= cx - r + 3 and labels["open"] <= cx + r - 3


def test_smith_trace_stays_inside_the_edge():
    root, cx, cy, r = smith(antenna(7_150_000, 60_000) + [reading(7_400_000, complex(1.03, 0))])  # noise over 1
    for x, y in points(find(root, "polyline", "trace")[0]):
        assert math.hypot(x - cx, y - cy) <= r + 1e-6


def test_smith_swr_2_circle():
    # Inside this circle SWR is under 2: |S11| < 1/3.
    root, cx, cy, r = smith(antenna(7_150_000, 60_000))
    [circle] = find(root, "circle", "swr-2")
    assert (float(circle.get("cx")), float(circle.get("cy")), float(circle.get("r"))) == pytest.approx((cx, cy, r / 3))


def test_smith_50_ohm_resistance_circle_passes_through_the_center():
    # Every impedance with R = 50 ohms lies on this circle, which touches the center and the right edge.
    root, cx, cy, r = smith(antenna(7_150_000, 60_000))
    [circle] = find(root, "circle", "r-50")
    assert (float(circle.get("cx")), float(circle.get("cy")), float(circle.get("r"))) == pytest.approx((cx + r / 2, cy, r / 2))


def test_smith_best_match_marked():
    readings = antenna(7_153_000, 60_000)
    root, cx, cy, r = smith(readings)
    [best] = find(root, "circle", "best")
    s = readings[51].s11
    assert (float(best.get("cx")), float(best.get("cy"))) == pytest.approx((cx + r * s.real, cy - r * s.imag))


def test_smith_key_lines_fit_inside_the_chart():
    # The key was cut off at the right edge in the app (seen 2026-11-16). 12px system text runs
    # about 5.8 SVG units a character (measured on that screenshot); 7 leaves room for wider fonts.
    root = parse(smith_svg(antenna(7_150_000, 60_000)))
    width = float(root.get("viewBox").split()[2])
    key = [t for t in root.iter(SVG + "text") if t.get("text-anchor") is None]
    assert len(key) >= 2
    for line in key:
        assert float(line.get("x")) + 7 * len(line.text) <= width, line.text


def test_smith_key_lines_sit_inside_the_chart_height():
    root = parse(smith_svg(antenna(7_150_000, 60_000)))
    height = float(root.get("viewBox").split()[3])
    assert all(float(t.get("y")) <= height - 4 for t in root.iter(SVG + "text"))


def test_in_the_window_the_key_is_left_to_the_page_and_every_label_fits():
    # User 2026-12-16: the charts side by side, lettering enlarged to read; the key wraps as a caption
    root = parse(smith_svg(antenna(7_150_000, 60_000), standalone=False))
    texts = list(root.iter(SVG + "text"))
    assert [t.text for t in texts if t.get("text-anchor") is None] == []
    height = float(root.get("viewBox").split()[3])
    top = next(t for t in texts if t.text.startswith("+jX"))
    bottom = next(t for t in texts if t.text.startswith("-jX"))
    assert top.get("dominant-baseline") == "hanging" and float(top.get("y")) >= 0
    assert CY + R + 18 <= float(bottom.get("y")) <= height - 4  # clear of the circle at 18-unit lettering


def test_a_cable_smith_chart_has_no_best_match_dot_and_explains_the_laps():
    # A cable's trace laps the chart; "best match" and "SWR under 2" mean nothing for it (UI review 2026-11-16).
    root = parse(smith_svg(antenna(7_150_000, 60_000), cable=True))
    assert not [e for e in root.iter(SVG + "circle") if "best" in e.get("class", "")]
    key = " ".join(t.text for t in root.iter(SVG + "text") if t.get("text-anchor") is None)
    assert "half wave" in key and "best match" not in key and "SWR under 2" not in key


def test_the_cable_key_fits_inside_the_chart_too():
    root = parse(smith_svg(antenna(7_150_000, 60_000), cable=True))
    width = float(root.get("viewBox").split()[2])
    for line in (t for t in root.iter(SVG + "text") if t.get("text-anchor") is None):
        assert float(line.get("x")) + 7 * len(line.text) <= width, line.text


@pytest.mark.parametrize("make", [swr_svg, smith_svg])
def test_needs_two_readings(make):
    with pytest.raises(ValueError):
        make([reading(7_000_000, 0)], "40m") if make is swr_svg else make([reading(7_000_000, 0)])


def test_the_swr_scale_is_logarithmic_from_1_to_10():
    # On a log scale from 1 to 10, SWR 2 is log10(2) = 30.1% of the way up; on a straight
    # scale it would be only 11%. This gives 1-3, where antennas live, most of the height.
    root = swr_plot(antenna(7_150_000, 60_000))
    [area] = find(root, "rect", "plot-area")
    top, height = float(area.get("y")), float(area.get("height"))
    [line] = find(root, "line", "two-to-one")
    assert (top + height - float(line.get("y1"))) / height == pytest.approx(math.log10(2), abs=0.001)


@pytest.mark.parametrize("make", [lambda r: swr_svg(r, "40m", standalone=False), lambda r: smith_svg(r, standalone=False)])
def test_app_versions_have_no_inline_styles(make):
    # The app's Content Security Policy blocks inline styles: no <style>, no style="" attributes.
    root = parse(make(antenna(7_150_000, 60_000)))
    assert list(root.iter(SVG + "style")) == []
    assert all("style" not in e.attrib for e in root.iter())


# --- distance-to-fault plot (2026-12-06) ----------------------------------------------------------

def test_the_echo_plot_marks_each_listed_echo_and_labels_its_axis():
    from test_fault import cable as echo_cable

    from matchet.fault import reflections
    from matchet.plots import fault_svg
    r = reflections(echo_cable([(6.0, 0.2), (14.35, 0.7)]), 0.66, 50.0, end_m=14.35)
    svg = fault_svg(r)
    assert svg.startswith("<svg") and svg.count('class="echo"') == len(r.echoes) == 2
    assert "Echoes along the cable (m)" in svg and ">0<" in svg and ">50<" in svg and ">-60<" in svg


# --- a text alternative (next-phase.md 2d item 2, 2026-12-16) ---------------------------------------
# A screen reader reads an <svg role="img"> by its <title>: the chart's answer in words, in the window too.

def title(svg):
    root = parse(svg)
    assert root.get("role") == "img", "announced as one picture, not every line and label in it"
    [t] = [e for e in root if e.tag == SVG + "title"]
    return t.text


@pytest.mark.parametrize("standalone", [True, False])
def test_the_swr_chart_says_its_range_and_best_match_in_words(standalone):
    assert title(swr_svg(antenna(7_150_000, 60_000), "40m", standalone=standalone)) == \
        "40m: SWR from 7.000 to 7.300 MHz, lowest 1.0 at 7.150 MHz"


@pytest.mark.parametrize("standalone", [True, False])
def test_the_smith_chart_says_its_range_and_best_match_in_words(standalone):
    assert title(smith_svg(antenna(7_150_000, 60_000), standalone=standalone)) == \
        "Smith chart, 7.000 to 7.300 MHz: best match SWR 1.0 at 7.150 MHz"


def test_a_cables_smith_chart_names_no_best_match():
    assert title(smith_svg(antenna(7_150_000, 60_000), cable=True)) == "Smith chart of the cable, 7.000 to 7.300 MHz"


def test_the_echo_chart_says_how_far_and_how_many_in_words():
    from test_fault import cable as echo_cable

    from matchet.fault import reflections
    from matchet.plots import fault_svg
    r = reflections(echo_cable([(6.0, 0.2), (14.35, 0.7)]), 0.66, 50.0, end_m=14.35)
    assert title(fault_svg(r)) == "Echoes along the cable, 0 to 50 m: 2 echoes, listed in the report"


def test_the_smith_charts_short_and_open_labels_have_a_halo():
    # Walk-through 2026-12-17: a cable's laps ran through "short" and "open". The labels are drawn after
    # the trace, with an outline in the chart's background color so a trace under them can't cut through.
    from test_cable import cable
    svg = smith_svg(cable(15.24, 0.66), cable=True)
    for word in ("short", "open"):
        assert f'class="edge-label"' in svg.split(f">{word}</text>")[0].rsplit("<text", 1)[1]
    assert svg.index(">short</text>") > svg.index('class="trace"')  # on top of the trace
    assert re.search(r"text\.edge-label\s*\{[^}]*paint-order:\s*stroke", svg)  # saved files carry it too


# --- before/after compare: the reference drawn under this sweep (multiband-and-compare.md, part B) ----

def test_the_reference_is_a_second_dashed_line_with_a_key():
    now, before = antenna(7_150_000, 60_000), antenna(7_100_000, 60_000)
    svg = swr_svg(now, "40m", reference=before)
    root = parse(svg)
    lines = [p for p in root.iter(SVG + "polyline") if p.get("class") == "swr-before"]
    assert len(lines) == 1 and len(lines[0].get("points").split()) == len(before)
    assert "solid: now, dashed: before" in svg
    assert 'class="swr-before"' not in swr_svg(now, "40m") and "dashed: before" not in swr_svg(now, "40m")


def test_reference_points_outside_this_sweep_are_left_out():
    before = antenna(7_150_000, 60_000, start=7_100_000, stop=7_400_000)  # 7.300-7.400 is off this chart
    root = parse(swr_svg(antenna(7_150_000, 60_000), "40m", reference=before))
    points = next(p for p in root.iter(SVG + "polyline") if p.get("class") == "swr-before").get("points").split()
    xs = [float(p.split(",")[0]) for p in points]
    assert len(points) == sum(1 for r in before if r.hz <= 7_300_000)
    assert max(xs) <= 620 + 1e-6  # RIGHT: nothing drawn past the plot


def test_the_reference_and_the_antenna_end_have_one_key_naming_both():
    now = antenna(7_150_000, 60_000)
    svg = swr_svg(now, "40m", reference=antenna(7_100_000, 60_000), antenna_end=now)
    assert svg.count('class="key"') == 1
    assert "long dashes: at the antenna" in svg and "short dashes: before" in svg


def test_the_smith_chart_shows_both_traces_and_says_which_is_which():
    now, before = antenna(7_150_000, 60_000), antenna(7_100_000, 60_000)
    root = parse(smith_svg(now, reference=before))
    classes = [p.get("class") for p in root.iter(SVG + "polyline")]
    assert classes.count("trace") == 1 and classes.count("trace-before") == 1
    from matchet.plots import smith_key
    assert any("Dashed: before" in line for line in smith_key(reference=True))
    assert not any("before" in line for line in smith_key())
    assert "Dashed: before" in smith_svg(now, reference=before)  # the saved file carries its own key
