"""The NanoVNA view's model: a sweep in, what the NanoVNA's stock screen would draw out.

Expected values are worked by hand from NanoVNA-D 1.2.46's drawing code (plot.c, nanovna.h): plot area
300 x 232 px, 8 rows of 29 px, traces from x 0 to 300.
"""

import pytest

from matchet.stock_screen import stock_screen


def flat(start_hz, stop_hz, points=11, s11=0j, s21=0j):
    """A made-up sweep: evenly spaced, the same S11 and S21 everywhere."""
    step = (stop_hz - start_hz) // (points - 1)
    return [(start_hz + i * step, s11, s21) for i in range(points)]


def near(points):
    """Points to compare to within rounding: pytest.approx doesn't take nested lists."""
    return [pytest.approx(p) for p in points]


# Vertical lines fall on round frequencies: the largest 5, 2 or 1 x 10^n Hz step giving 4 or more
# divisions (update_grid), plus both edges.
@pytest.mark.parametrize("start, stop, xs", [
    (7_000_000, 7_300_000, [0, 50, 100, 150, 200, 250, 300]),         # 50 kHz: 6 divisions
    (144_000_000, 148_000_000, [0, 75, 150, 225, 300]),                # 1 MHz: 4 divisions (2 MHz gives 2)
    (7_010_000, 7_310_000, [0, 40, 90, 140, 190, 240, 290, 300]),      # lines on 7.05, 7.10, ...: not the edge
    (7_000_000, 7_002_000, [0, 150, 300]),                             # 1 kHz is the smallest step, even
                                                                       # when it gives only 2 divisions
    (7_000_000, 7_000_500, [0, 300]),                                  # under 1 kHz: the edges only
])
def test_vertical_grid_lines_fall_on_round_frequencies(start, stop, xs):
    assert stock_screen(flat(start, stop), marker=0)["grid_x"] == pytest.approx(xs)


# LOGMAG, 10 dB a division: 0 dB on the line 7 of 8 up (y 29), 2.9 px a dB; past an edge it sits on the edge.
def test_logmag_traces_put_0_db_one_line_from_the_top():
    sweep = [(7_000_000, 1, 0.1), (7_150_000, 0.1, 0), (7_300_000, 0, 10)]
    traces = stock_screen(sweep, marker=0)["traces"]
    assert traces[0]["points"] == near([[0, 29], [150, 87], [300, 232]])   # S11: 0, -20 dB, nothing
    assert traces[1]["points"] == near([[0, 87], [150, 232], [300, 0]])    # S21: -20 dB, nothing, +20 dB


# S21 PHASE, 90 degrees a division: 0 on the middle line (y 116), up is positive.
def test_the_phase_trace_puts_0_degrees_on_the_middle_line():
    sweep = [(7_000_000, 0, 1), (7_100_000, 0, 1j), (7_200_000, 0, -1), (7_300_000, 0, -0.5j)]
    points = stock_screen(sweep, marker=0)["traces"][3]["points"]
    assert points == near([[0, 116], [100, 87], [200, 58], [300, 145]])  # -90 degrees: a division down


# S11 SMITH: the unit circle centered (150, 116), radius 116 px, the plot's half height; up is +j.
def test_the_smith_trace_fills_the_plot_height():
    sweep = [(7_000_000, 0, 0), (7_100_000, 1, 0), (7_200_000, 1j, 0), (7_300_000, -0.5, 0)]
    assert stock_screen(sweep, marker=0)["traces"][2]["points"] == near([[150, 116], [266, 116], [150, 0], [92, 116]])


# The text, in the NanoVNA's own formats (plot.c trace_print_info, chprintf.c %q and %F). 0.1 is
# -20 dB and 50 x 1.1/0.9 = 61.11 ohms; j is 0 dB at 90 degrees.
def test_the_text_reads_like_the_nanovna_at_the_marker():
    sweep = [(7_000_000, 1, 1), (7_150_000, 0.1, 1j), (7_300_000, 0, 1)]
    screen = stock_screen(sweep, marker=1)
    assert [t["label"] for t in screen["traces"]] == [
        "S11 LOGMAG 10dB/ -20.00dB", "S21 LOGMAG 10dB/ 0.00dB", "S11 SMITH 61.11+j0Ω", "S21 PHASE 90°/ 90.00°"]
    assert [t["color"] for t in screen["traces"]] == ["#ffff00", "#00ffff", "#00ff00", "#ff00ff"]
    assert screen["marker"] == "M1: 7.150 000 MHz"
    assert (screen["start"], screen["stop"]) == ("START 7.000 000 MHz", "STOP 7.300 000 MHz")


@pytest.mark.parametrize("hz, text", [
    (500_000, "500.000 kHz"), (146_520_000, "146.520 000 MHz"), (1_090_000_000, "1.090 000 000 GHz"), (999, "999 Hz"),
])
def test_frequencies_are_grouped_in_threes_like_the_nanovna(hz, text):
    assert stock_screen([(hz, 0, 0), (hz + 1, 0, 0)], marker=0)["marker"] == "M1: " + text


# Readings straight from the radio: a perfect open has no finite impedance; noise can make R a hair
# negative, which the NanoVNA shows without its sign (plot.c get_s11_r takes the absolute value).
@pytest.mark.parametrize("s11, label", [(1, "S11 SMITH ∞Ω"), (-1.0001, "S11 SMITH 2.5m+j0Ω")])
def test_the_smith_label_copes_with_an_open_and_noise(s11, label):
    assert stock_screen([(7_000_000, s11, 1), (7_300_000, 0, 1)], marker=0)["traces"][2]["label"] == label


# The marker comes from the page: anything but a point's index is refused, as is a sweep too short to draw.
@pytest.mark.parametrize("sweep, marker", [
    (flat(7_000_000, 7_300_000), 11), (flat(7_000_000, 7_300_000), -1), (flat(7_000_000, 7_300_000), "3"),
    (flat(7_000_000, 7_300_000), True), (flat(7_000_000, 7_300_000), 2.0), (flat(7_000_000, 7_300_000)[:1], 0),
])
def test_a_bad_marker_or_a_one_point_sweep_is_refused(sweep, marker):
    with pytest.raises(ValueError):
        stock_screen(sweep, marker)


def test_the_screen_says_where_the_marker_is_for_the_arrow_keys():
    screen = stock_screen(flat(7_000_000, 7_300_000), marker=4)
    assert (screen["marker_index"], screen["last_index"]) == (4, 10)
