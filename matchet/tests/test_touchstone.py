"""Touchstone .s1p files (docs/plans/desktop-tools.md, part C).

The format is Touchstone 1.1 (IBIS Open Forum, Touchstone File Format Specification 1.1): `!` starts a
comment, one option line `# <unit> S <format> R <ohms>` before the data (defaults GHz, S, MA, R 50), then
one line per point: frequency, then S11 as two numbers. Expected values here are worked by hand."""

import math

import pytest

from matchet.touchstone import MAX_BYTES, MAX_POINTS, read_s1p, write_s1p

GOOD = "# Hz S RI R 50\n7000000 0.5 0\n7100000 0 0.5\n"


def test_reads_hz_and_real_imaginary():
    assert read_s1p(GOOD) == [(7_000_000, complex(0.5, 0)), (7_100_000, complex(0, 0.5))]


@pytest.mark.parametrize("unit, factor", [("HZ", 1), ("kHz", 1e3), ("mhz", 1e6), ("GHz", 1e9)])
def test_units_any_case(unit, factor):
    points = read_s1p(f"# {unit} S RI R 50\n7 0.1 0\n8 0.1 0\n")
    assert [hz for hz, _ in points] == [round(7 * factor), round(8 * factor)]


def test_magnitude_angle_in_degrees():
    (_, s11), _ = read_s1p("# MHz S MA R 50\n7 0.5 90\n7.1 0.5 -180\n")
    assert s11 == pytest.approx(complex(0, 0.5))


def test_db_angle():
    (_, s11), _ = read_s1p("# MHz S DB R 50\n7 -6.0206 0\n7.1 -20 0\n")  # -6.02 dB is half the voltage
    assert s11 == pytest.approx(complex(0.5, 0), abs=1e-4)


def test_no_option_line_means_ghz_and_magnitude_angle():
    (hz, s11), _ = read_s1p("0.007 0.5 0\n0.0071 0.5 0\n")
    assert hz == 7_000_000 and s11 == pytest.approx(complex(0.5, 0))


def test_comments_blank_lines_and_tabs():
    text = "! made by something\n\n# MHz S RI R 50 ! units\n7\t0.1\t0 ! first\n   \n7.1  0.2 0\n"
    assert [s for _, s in read_s1p(text)] == [complex(0.1, 0), complex(0.2, 0)]


def test_options_in_any_order_and_r_as_a_decimal():
    assert len(read_s1p("# RI R 50.0 S kHz\n7000 0 0\n7100 0 0\n")) == 2


def test_round_trip():
    points = [(7_000_000 + i * 3_000, complex(0.1 * math.cos(i), 0.1 * math.sin(i))) for i in range(101)]
    text = write_s1p(points, comment="Matchet 40m 2026-12-14 15:00")
    assert text.startswith("! Matchet 40m 2026-12-14 15:00\n# Hz S RI R 50\n")
    back = read_s1p(text)
    assert [hz for hz, _ in back] == [hz for hz, _ in points]
    assert all(abs(a - b) < 1e-9 for (_, a), (_, b) in zip(back, points))


def test_a_comment_cannot_break_the_file():
    text = write_s1p([(1, 0j), (2, 0j)], comment="two\nlines # Hz S RI R 75")
    assert text.count("\n#") == 1 and read_s1p(text) == [(1, 0j), (2, 0j)]


# --- Refused, each saying why ----------------------------------------------------------------------------

@pytest.mark.parametrize("text, words", [
    ("", "no points"),
    ("# Hz S RI R 50\n7000000 0 0\n", "only 1 point"),
    ("# Hz S RI R 50\n7100000 0 0\n7000000 0 0\n", "line 3: frequencies must rise"),
    ("# Hz S RI R 50\n7000000 0 0\n7000000 0 0\n", "line 3: frequencies must rise"),
    ("# Hz S RI R 50\n7000000 0 0\n7100000 zero 0\n", "line 3: not a number"),
    ("# Hz S RI R 50\n7000000 0 0\n7100000 nan 0\n", "line 3: not a number"),
    ("# Hz S RI R 50\n7000000 0 0\n7100000 inf 0\n", "line 3: not a number"),
    ("# Hz S RI R 50\n7000000 0 0\n7100000 1_0 0\n", "line 3: not a number"),  # Python's float() takes 1_0
    ("# Hz S RI R 50\n7000000 0 0\n7100000 1e999 0\n", "line 3: not a number"),  # overflows to inf
    ("# Hz S RI R 50\n7000000 0 0\n7100000 1.2 0\n", "line 3: |S11| is 1.20"),
    ("# Hz S RI R 50\n7000000 0 0\n7100000 0 0 0\n", "line 3: expected 3 numbers"),
    ("# Hz S RI R 50\n7000000 0 0 0 0 0 0 0 0\n", "line 2: expected 3 numbers"),  # a .s2p's line
    ("# Hz S RI R 50\n# Hz S RI R 50\n7000000 0 0\n7100000 0 0\n", "line 2: a second option line"),
    ("0.007 0 0\n# Hz S RI R 50\n7100000 0 0\n", "line 2: the option line must come before"),
    ("# Hz S RI R 75\n7000000 0 0\n7100000 0 0\n", "R 75"),
    ("# Hz S RI R 0\n7000000 0 0\n7100000 0 0\n", "R 0"),
    ("# Hz S RI R\n7000000 0 0\n7100000 0 0\n", "R needs"),
    ("# Hz Z RI R 50\n7000000 0 0\n7100000 0 0\n", "S-parameters"),
    ("# Hz S XY R 50\n7000000 0 0\n7100000 0 0\n", "option line: unknown"),
    ("# Hz kHz S RI R 50\n7000000 0 0\n7100000 0 0\n", "option line: two units"),
    ("[Version] 2.0\n# Hz S RI R 50\n", "Touchstone 2"),
    ("# Hz S RI R 50\n0 0 0\n7100000 0 0\n", "line 2: frequency must be above 0"),
    ("# GHz S RI R 50\n1 0 0\n200 0 0\n", "line 3: over 100 GHz"),
])
def test_refused(text, words):
    with pytest.raises(ValueError) as error:
        read_s1p(text)
    assert words.lower() in str(error.value).lower()


def test_too_many_points():
    text = "# Hz S RI R 50\n" + "".join(f"{1000 + i} 0 0\n" for i in range(MAX_POINTS + 1))
    with pytest.raises(ValueError, match=f"over {MAX_POINTS:,} points"):
        read_s1p(text)


def test_too_big():
    with pytest.raises(ValueError, match="over 1 MB"):
        read_s1p("!" * (MAX_BYTES + 1))


def test_errors_never_quote_the_file():
    secret = "<script>alert(1)</script>"
    for text in (f"# Hz S RI R 50\n7 0 0\n8 {secret} 0\n", f"# Hz S {secret} R 50\n7 0 0\n8 0 0\n"):
        with pytest.raises(ValueError) as error:
            read_s1p(text)
        assert "script" not in str(error.value)
