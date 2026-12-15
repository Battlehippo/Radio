"""See through the coax (docs/plans/desktop-tools.md, part A).

Expected values are worked by hand from the ARRL Antenna Book's lossy-line formulas, not from the code:
1 dB of matched loss and SWR 3 at the antenna (|G| = 0.5): a = 10^0.1 = 1.2589;
total = 10 log10((1.5849 - 0.25) / (1.2589 x 0.75)) = 1.504 dB; at the radio |G| = 0.5 x 10^(-2/20) = 0.397,
SWR 2.317."""

import cmath
import math

import pytest

from matchet.cable import CableResult
from matchet.feedline import Feedline, at_antenna, feedline_from, line_loss_db, loss_at
from matchet.s11 import reading

C = 299_792_458.0


def checked(end="open", length=10.0, vf=0.66, loss=None, clean=True):
    return CableResult(end, length, vf, {7_000_000: 0.2, 14_000_000: 0.3, 28_000_000: 0.4, 50_000_000: 0.55}
                       if loss is None else loss, clean, True)


def test_loss_with_a_mismatch_is_the_arrl_formula():
    assert line_loss_db(1.0, 3.0) == pytest.approx(1.504, abs=0.001)
    assert line_loss_db(1.0, 1.0) == pytest.approx(1.0)  # matched: only the matched loss
    assert line_loss_db(0.0, 5.0) == pytest.approx(0.0)  # a lossless line loses nothing, whatever the SWR


def test_loss_between_and_beyond_the_checked_frequencies():
    line = feedline_from(checked())
    assert loss_at(line, 14_000_000) == pytest.approx(0.3)
    # between 7 and 14 MHz, straight in sqrt(f): 10 MHz is (sqrt 10 - sqrt 7) / (sqrt 14 - sqrt 7) of the way
    share = (math.sqrt(10) - math.sqrt(7)) / (math.sqrt(14) - math.sqrt(7))
    assert loss_at(line, 10_000_000) == pytest.approx(0.2 + share * 0.1)
    assert loss_at(line, 3_500_000) == pytest.approx(0.2 * math.sqrt(0.5))  # below: the nearest, by sqrt(f)
    assert loss_at(line, 144_000_000) == pytest.approx(0.55 * math.sqrt(144 / 50))


def test_the_radio_end_hides_mismatch_and_turning_back_finds_it():
    # SWR 3 at the antenna (G = 0.5) behind 1 dB of coax: the radio end reads 2.317 (worked above).
    line = Feedline(length_m=10.0, vf=0.66, loss_db={14_000_000: 1.0})
    hz = 14_000_000
    turn = cmath.exp(-1j * 4 * math.pi * hz * 10.0 / (0.66 * C))
    measured = reading(hz, 0.5 * 10 ** (-2 * 1.0 / 20) * turn)
    assert measured.swr == pytest.approx(2.317, abs=0.001)
    antenna, beyond = at_antenna(line, [measured])
    assert antenna[0].swr == pytest.approx(3.0, abs=0.001)
    assert antenna[0].s11 == pytest.approx(0.5, abs=1e-9)  # the phase comes back too
    assert beyond == 0


def test_a_shorted_check_works_like_an_open_one():
    assert feedline_from(checked(end="short")).length_m == 10.0


def test_readings_beyond_a_full_reflection_are_dropped_and_counted():
    line = Feedline(length_m=10.0, vf=0.66, loss_db={14_000_000: 3.0})  # 6 dB there and back: amplitude x 2
    hz = 14_000_000
    fine, too_much = reading(hz, 0.5), reading(hz + 1000, 0.6)  # 0.5 x 2 = 1.0 (on the edge); 0.6 x 2 = 1.2
    antenna, beyond = at_antenna(line, [fine, too_much])
    assert [r.hz for r in antenna] == [hz] and beyond == 1


@pytest.mark.parametrize("result, why", [
    (checked(end="matched", length=None, vf=None), "no far end"),
    (checked(loss={}), "no loss"),
    (checked(length=None), "no length"),
])
def test_a_cable_check_that_cant_be_used_says_why(result, why):
    with pytest.raises(ValueError, match=why):
        feedline_from(result)


# --- What the person sees: the Tune section's lines and the plot's second line ---------------------------

from matchet.plots import swr_svg  # noqa: E402
from matchet.report import through_coax  # noqa: E402


def behind_coax(line, antenna_s11, start=14_000_000, stop=14_350_000, points=11):
    """Radio-end readings of an antenna (S11 the same at every point) behind `line`."""
    out = []
    for i in range(points):
        hz = start + (stop - start) * i // (points - 1)
        echo = antenna_s11 * 10 ** (-2 * 1.0 / 20) * cmath.exp(-1j * 4 * math.pi * hz * line.length_m / (line.vf * C))
        out.append(reading(hz, echo))
    return out


def test_the_tune_section_names_both_ends_and_the_loss():
    line = Feedline(length_m=10.0, vf=0.66, loss_db={14_000_000: 1.0, 28_000_000: 1.0})  # 1 dB flat, as worked above
    radio = behind_coax(line, 0.5)
    antenna, beyond = at_antenna(line, radio)
    text = "\n".join(through_coax(line, radio, antenna, beyond, 14_175_000))
    assert "32.8 ft" in text and "VF 0.66" in text  # 10 m
    assert "SWR 3.00 at the antenna" in text and "radio end reads 2.32" in text
    assert "1.0 dB matched, 1.5 dB with this SWR" in text
    assert "71% of the power reaches the antenna" in text  # 10^(-1.504/10) = 0.707


def test_points_the_coax_figures_dont_fit_are_named():
    line = Feedline(length_m=10.0, vf=0.66, loss_db={14_000_000: 3.0})
    radio = [reading(14_000_000, 0.3), reading(14_100_000, 0.6), reading(14_200_000, 0.3)]
    antenna, beyond = at_antenna(line, radio)
    text = "\n".join(through_coax(line, radio, antenna, beyond, 14_100_000))
    assert "1 of 3 points" in text and "re-check the coax" in text
    assert "SWR" in text and "at the antenna" in text  # the target fell out: the nearest kept point is used


def test_the_plot_draws_the_antenna_end_dashed_with_a_key():
    line = Feedline(length_m=10.0, vf=0.66, loss_db={14_000_000: 1.0})
    radio = behind_coax(line, 0.5)
    antenna, _ = at_antenna(line, radio)
    svg = swr_svg(radio, "20m", antenna_end=antenna)
    assert svg.count('class="swr-antenna"') == 1 and "dashed: at the antenna" in svg
    assert 'class="swr-antenna"' not in swr_svg(radio, "20m")
