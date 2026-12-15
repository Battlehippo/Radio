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


# --- Trace choices (docs/plans/desktop-tools.md, part D) -------------------------------------------------
# Each format's scale, reference line, value and label come from plot.c trace_info_list (NanoVNA-D 1.2.46):
# the label is "<name> <scale>%F<symbol>/" then the marker's value; %F gives SI prefixes (0.25 -> 250m).

from matchet.stock_screen import DEFAULT_TRACES, check_traces  # noqa: E402

S_HALF = 0.5 + 0j  # |S11| 0.5: SWR 3, return loss 6.02 dB, Z = 150 ohms


def one(fmt, channel="S11", s11=S_HALF, s21=0.5j):
    """The screen with only trace 1 on, as (label, points)."""
    traces = [(channel, fmt), ("S11", "OFF"), ("S11", "OFF"), ("S11", "OFF")]
    screen = stock_screen(flat(7_000_000, 7_300_000, 3, s11, s21), marker=1, traces=traces)
    assert len(screen["traces"]) == 1
    return screen["traces"][0]["label"], screen["traces"][0]["points"][1][1], screen


@pytest.mark.parametrize("fmt, label, y", [
    # SWR: 0.25 a division, 1.0 on the bottom line: (3 - 1) / 0.25 = 8 divisions up = the top
    ("SWR", "S11 SWR 250m/ 3.000", 0),
    # LINEAR: |S| 0.125 a division from the bottom: 0.5 is 4 divisions up, y 232 - 116
    ("LINEAR", "S11 LINEAR 125m/ 0.500000", 116),
    # REAL: 0.25 a division, 0 on the middle line (4): 0.5 is 2 divisions above it, y 116 - 58
    ("REAL", "S11 REAL 250m/ 0.500000", 58),
    ("IMAG", "S11 IMAG 250m/ 0.000000j", 116),
    # R: 100 ohms a division from the bottom: 150 ohms is 1.5 divisions up, y 232 - 43.5
    ("R", "S11 R 100Ω/ 150Ω", 188.5),
    ("X", "S11 X 100Ω/ 0Ω", 116),
    # |Z|: 50 ohms a division from the bottom: 150 is 3 up, y 232 - 87
    ("|Z|", "S11 |Z| 50Ω/ 150Ω", 145),
    ("PHASE", "S11 PHASE 90°/ 0.00°", 116),
    ("LOGMAG", "S11 LOGMAG 10dB/ -6.02dB", pytest.approx(29 + 6.0206 * 2.9, abs=0.01)),
])
def test_each_format_draws_and_labels_as_the_nanovna(fmt, label, y):
    shown, marker_y, _ = one(fmt)
    assert shown == label and marker_y == pytest.approx(y)


def test_reactance_keeps_its_sign_and_prefix():
    z = complex(50, -1500)
    shown, _, _ = one("X", s11=(z - 50) / (z + 50))
    assert shown == "S11 X 100Ω/ -1.5kΩ"


def test_an_open_is_infinite_swr_at_the_top():
    shown, y, _ = one("SWR", s11=1 + 0j)
    assert shown == "S11 SWR 250m/ ∞" and y == 0


def test_over_0_99_is_infinite_swr_as_the_firmware():
    assert one("SWR", s11=0.995 + 0j)[0].endswith("∞")


def test_an_open_has_infinite_resistance():
    # chprintf prints infinity as the font's ∞ and a space, then the symbol follows: "∞ Ω"
    assert one("R", s11=1 + 0j)[0] == "S11 R 100Ω/ ∞ Ω" and one("|Z|", s11=1 + 0j)[0] == "S11 |Z| 50Ω/ ∞ Ω"


def test_s21_traces_read_s21():
    shown, _, _ = one("PHASE", channel="S21")  # S21 is 0.5j: +90 degrees
    assert shown == "S21 PHASE 90°/ 90.00°"


def test_off_traces_are_left_out_but_keep_their_colors():
    traces = [("S11", "OFF"), ("S21", "LOGMAG"), ("S11", "OFF"), ("S21", "PHASE")]
    drawn = stock_screen(flat(7_000_000, 7_300_000), marker=0, traces=traces)["traces"]
    assert [t["color"] for t in drawn] == ["#00ffff", "#ff00ff"]  # trace 2's and trace 4's


def test_the_smith_grid_only_with_a_smith_trace():
    sweep = flat(7_000_000, 7_300_000)
    assert stock_screen(sweep, marker=0)["smith_grid"] is True  # the stock four include S11 SMITH
    no_smith = [("S11", "SWR"), ("S21", "LOGMAG"), ("S11", "OFF"), ("S11", "OFF")]
    assert stock_screen(sweep, marker=0, traces=no_smith)["smith_grid"] is False


def test_all_off_draws_no_trace():
    screen = stock_screen(flat(7_000_000, 7_300_000), marker=0, traces=[("S11", "OFF")] * 4)
    assert screen["traces"] == []


def test_default_is_the_stock_four():
    sweep = flat(7_000_000, 7_300_000)
    assert stock_screen(sweep, marker=0) == stock_screen(sweep, marker=0, traces=DEFAULT_TRACES)


def test_check_traces_accepts_lists_from_the_page():
    assert check_traces([["S21", "SMITH"], ["S11", "SWR"], ["S11", "OFF"], ["S21", "OFF"]]) == \
        (("S21", "SMITH"), ("S11", "SWR"), ("S11", "OFF"), ("S21", "OFF"))


@pytest.mark.parametrize("traces, words", [
    ([("S21", "SWR")] + [("S11", "OFF")] * 3, "trace 1: S21 can't show SWR"),
    ([("S11", "OFF")] * 3 + [("S21", "R")], "trace 4: S21 can't show R"),
    ([("S11", "BOGUS")] + [("S11", "OFF")] * 3, "trace 1: unknown format"),
    ([("S12", "LOGMAG")] + [("S11", "OFF")] * 3, "trace 1: channel must be S11 or S21"),
    ([("S11", "OFF")] * 3, "four traces"),
    ([("S11", "OFF")] * 5, "four traces"),
    ("S11 LOGMAG", "four traces"),
    (None, "four traces"),
    ([("S11",)] + [("S11", "OFF")] * 3, "trace 1: a channel and a format"),
    ([("S11", 3)] + [("S11", "OFF")] * 3, "trace 1: unknown format"),
    ([("s11", "logmag")] + [("S11", "OFF")] * 3, "trace 1: channel must be S11 or S21"),  # exact, as shown
])
def test_check_traces_refuses(traces, words):
    with pytest.raises(ValueError) as error:
        check_traces(traces)
    assert words.lower() in str(error.value).lower()


def test_a_refused_trace_never_quotes_long_input():
    with pytest.raises(ValueError) as error:
        check_traces([("S11", "<script>" * 50)] + [("S11", "OFF")] * 3)
    assert "<script>" not in str(error.value)
