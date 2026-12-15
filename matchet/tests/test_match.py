"""The L-network designer (docs/plans/desktop-tools.md, part B).

The expected parts come from Pozar, Microwave Engineering, 4th ed., example 5.1 (not from the code):
a 200 - j100 ohm load on a 100 ohm line at 500 MHz matches with 0.92 pF across the load and 38.8 nH in
series, or 46.1 nH across it and 2.61 pF in series."""

import math

import pytest

from matchet.match import l_networks, match_lines, through_network
from matchet.s11 import reading


def test_pozars_example_5_1():
    found = l_networks(complex(200, -100), 500e6, z0=100)
    by_place = sorted(sorted((p.place, p.kind, p.value) for p in n.parts) for n in found)
    # listed from the line: the series part, then the one across the load
    assert [tuple(p.place for p in n.parts) for n in found] == [("in series", "across the load")] * 2
    (across1, series1), (across2, series2) = by_place
    assert (across1[1], across1[2]) == ("C", pytest.approx(0.92e-12, rel=0.01))
    assert (series1[1], series1[2]) == ("L", pytest.approx(38.8e-9, rel=0.01))
    assert (across2[1], across2[2]) == ("L", pytest.approx(46.1e-9, rel=0.01))
    assert (series2[1], series2[2]) == ("C", pytest.approx(2.61e-12, rel=0.01))


@pytest.mark.parametrize("load", [complex(12, 30), complex(12, -30), complex(300, 150), complex(30, 0),
                                  complex(450, -400), complex(2450, 0), complex(50, 40)])
def test_every_solution_brings_the_load_to_50_ohms(load):
    found = l_networks(load, 14.2e6)
    assert found, "every load with R above 0 has at least one L-network"
    for n in found:
        z = through_network(n, load, 14.2e6)
        if len(n.parts) == 2:
            assert z == pytest.approx(complex(50, 0), abs=1e-6)
        else:  # one part was enough: SWR 1.02 or better
            assert abs((z - 50) / (z + 50)) <= 0.01


def test_a_load_under_50_ohms_gets_both_kinds():
    found = l_networks(complex(25, 0), 7.1e6)
    assert {tuple(p.place for p in n.parts) for n in found} == {("across the coax", "in series")}
    assert len(found) == 2  # coil in series and capacitor across (low-pass), or the reverse (high-pass)
    assert sum(n.low_pass for n in found) == 1


def test_low_pass_means_coil_in_series_and_capacitor_across():
    # 5 - j2000 ohms (very capacitive) needs a coil in series; one of its networks puts a coil across too,
    # which doesn't cut harmonics, so it isn't low-pass
    found = l_networks(complex(5, -2000), 14e6)
    for n in found:
        kinds = {p.place == "in series": p.kind for p in n.parts}
        assert n.low_pass == (kinds[True] == "L" and kinds[False] == "C")
    assert any(not n.low_pass and {p.kind for p in n.parts} == {"L"} for n in found)


@pytest.mark.parametrize("load", [complex(0, 50), complex(-5, 10), complex(math.nan, 0), complex(math.inf, 0)])
def test_no_resistance_no_network(load):
    assert l_networks(load, 14e6) == []


# --- What the person reads (match_lines) ----------------------------------------------------------------------------

def flat(load, start=14_000_000, stop=14_350_000, points=11):
    s11 = (load - 50) / (load + 50)
    return [reading(start + (stop - start) * i // (points - 1), s11) for i in range(points)]


def test_the_report_lists_each_network_with_its_width_and_marks_the_widest():
    # 7-21 MHz: wide enough that the two networks' 2:1 widths differ (on 14.00-14.35 both cover it all)
    text = "\n".join(match_lines(flat(complex(25, 0), 7_000_000, 21_000_000, 281), 14_150_000, at_antenna=False))
    assert "Matching network at 14.150 MHz" in text and "radio end" in text
    assert text.count("Option") == 2 and text.count("widest 2:1") == 1
    assert "also cuts harmonics" in text  # the low-pass one
    assert "uH in series" in text and "pF across the coax" in text
    assert "hundreds of volts" in text


def test_at_the_antenna_it_says_so():
    text = "\n".join(match_lines(flat(complex(25, 0)), 14_175_000, at_antenna=True))
    assert "at the antenna's feedpoint" in text


def test_a_good_match_needs_no_network():
    text = "\n".join(match_lines(flat(complex(55, 5)), 14_175_000, at_antenna=False))
    assert "no network needed" in text and "Option" not in text


def test_tiny_parts_are_flagged():
    # 75 ohms at 435 MHz: about 3.5 pF across it, under the 5 pF flag
    text = "\n".join(match_lines(flat(complex(75, 0), 430_000_000, 440_000_000), 435_000_000, at_antenna=False))
    assert "about stray capacitance" in text or "about a lead's own inductance" in text


def test_no_resistance_says_no_network_can_match_it():
    text = "\n".join(match_lines(flat(complex(0.0, 80)), 14_175_000, at_antenna=False))
    assert "no L-network can match it" in text and "Option" not in text


def test_an_open_point_in_the_sweep_counts_as_outside_2_to_1():
    readings = flat(complex(25, 0))
    readings[-1] = reading(readings[-1].hz, complex(1, 0))  # an open at the top edge
    text = "\n".join(match_lines(readings, 14_175_000, at_antenna=False))
    assert text.count("Option") == 2


def test_only_coil_in_series_with_capacitor_across_is_called_low_pass():
    text = "\n".join(match_lines(flat(complex(5, -2000)), 14_175_000, at_antenna=False))
    for option in text.split("Option")[1:]:
        lines = option.splitlines()[0]
        if "also cuts harmonics" in option:
            assert "uH in series" in lines and "pF across" in lines


def test_a_tie_marks_no_widest_and_an_edge_says_at_least():
    # 25 ohms on 14.00-14.35 MHz: both networks stay under 2:1 to both edges of the sweep
    text = "\n".join(match_lines(flat(complex(25, 0)), 14_175_000, at_antenna=False))
    assert "widest 2:1" not in text
    assert text.count("at least 350 kHz") == 2


def test_widths_of_a_megahertz_or_more_are_in_megahertz():
    text = "\n".join(match_lines(flat(complex(25, 0), 7_000_000, 21_000_000, 281), 14_150_000, at_antenna=False))
    assert " MHz of this sweep" in text and "kHz of this sweep" not in text


def test_when_one_part_is_enough_only_it_is_listed():
    # R is already 50: a series capacitor cancels +j56.6; the other "part" would be a coil of 1e10 uH
    found = l_networks(complex(50, 56.6), 7.25e6)
    singles = [n for n in found if len(n.parts) == 1]
    assert singles and all(n.parts[0].place == "in series" and n.parts[0].kind == "C" for n in singles)
    assert len(set(found)) == len(found)  # no option twice
    text = "\n".join(match_lines(flat(complex(50, 56.6), 7_000_000, 7_300_000), 7_150_000, at_antenna=False))
    assert "one part is enough" in text and "e+" not in text
