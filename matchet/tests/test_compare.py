"""Before/after compare (docs/plans/multiband-and-compare.md, part B): the words, from made-up antennas
whose best match is known. Each test antenna is test_analysis.antenna: SWR 1.0 at f0, 2:1 at f0 +- half_width."""

import pytest
from test_analysis import antenna

from matchet.compare import check_overlap, since_reference

FAIR = "  Both sweeps should use the same calibration and cable for a fair comparison."


def test_a_move_up_reads_as_shortening():
    # Resonances on the fake's 3 kHz grid (7.000 + 3 kHz steps), so the best point is the resonance itself
    lines = since_reference(antenna(7_051_000, 60_000), antenna(7_150_000, 60_000))
    assert lines[0] == "Since the reference: the best match moved up 99 kHz (1.4%), from 7.051 to 7.150 MHz."
    assert "consistent with shortening the antenna about 1.4%" in lines[1]
    assert "3 kHz" in lines[1]  # reported only to the step between points


def test_a_move_down_reads_as_lengthening():
    lines = since_reference(antenna(7_201_000, 60_000), antenna(7_102_000, 60_000))
    assert lines[0].startswith("Since the reference: the best match moved down 99 kHz (1.4%)")
    assert "consistent with lengthening the antenna" in lines[1]


def test_it_never_claims_a_trim_happened():
    text = "\n".join(since_reference(antenna(7_051_000, 60_000), antenna(7_150_000, 60_000)))
    assert "you trimmed" not in text and "you shortened" not in text


def test_best_swr_and_bandwidth_before_and_now():
    lines = since_reference(antenna(7_150_000, 30_000, r=60.0), antenna(7_150_000, 60_000))
    assert "Best SWR: 1.20 before, 1.00 now." in lines
    width = next(line for line in lines if line.startswith("2:1 bandwidth"))
    assert width.startswith("2:1 bandwidth:") and "before" in width and "now" in width
    assert width.index("kHz before") < width.index("kHz now")


def test_the_fair_comparison_line_always_ends_it():
    for now in (antenna(7_150_000, 60_000), antenna(7_051_000, 60_000)):
        assert since_reference(antenna(7_051_000, 60_000), now)[-1] == FAIR


@pytest.mark.parametrize("moved, measurable", [(0, False), (3_000, False), (6_000, True)])
def test_one_step_or_less_is_no_measurable_change(moved, measurable):
    # 3 kHz between points: the best point moving to its neighbor is within what the sweep can tell
    lines = since_reference(antenna(7_150_000, 60_000), antenna(7_150_000 + moved, 60_000))
    assert ("no measurable change" in lines[0]) is not measurable
    if not measurable:
        assert "kHz (" not in lines[0]  # not a tiny number dressed up as a move


def test_different_point_counts_use_the_coarser_step():
    coarse = antenna(7_051_000, 60_000, points=11)  # 30 kHz apart
    lines = since_reference(coarse, antenna(7_150_000, 60_000))
    assert "30 kHz" in lines[1]
    # 7.051 sits between the coarse points (7.030, 7.060): the reference's best is 7.060, 90 kHz below
    assert lines[0].startswith("Since the reference: the best match moved up 90 kHz")
    within = since_reference(coarse, antenna(7_080_000, 60_000))  # 20 kHz: under one coarse step
    assert "no measurable change" in within[0]


def test_a_partial_overlap_is_compared_on_the_shared_range_and_says_so():
    before = antenna(7_151_000, 60_000, start=7_100_000, stop=7_400_000)  # its grid: 7.100 + 3 kHz steps
    lines = since_reference(before, antenna(7_201_000, 60_000))
    assert "  Compared over 7.100-7.300 MHz only: the range both sweeps cover." in lines
    assert lines[0].startswith("Since the reference: the best match moved up 50 kHz")


def test_a_best_match_at_the_edge_says_the_move_may_be_larger():
    lines = since_reference(antenna(7_150_000, 60_000), antenna(7_400_000, 60_000))
    assert any("edge" in line and "may be" in line for line in lines)


def test_nothing_connected_has_no_move_to_compare():
    from matchet.s11 import reading
    open_end = [reading(r.hz, 1 + 0j) for r in antenna(7_150_000, 60_000)]
    lines = since_reference(antenna(7_150_000, 60_000), open_end)
    assert lines[0] == "Since the reference: no best match to compare: this sweep reads SWR over 10 everywhere."
    assert lines[-1] == FAIR


def flat_line(points=101):
    """No dip, like a real 40 m end-fed swept 2026-12-19: about the same |S11| (0.59, SWR about 3.9) at every
    frequency, a touch lower toward the top, while the phase turns (a fixed mismatch down a cable)."""
    import cmath
    from matchet.s11 import reading
    return [reading(r.hz, (0.590 - 0.001 * i / (points - 1)) * cmath.exp(-1j * (0.57 + 0.39 * i / (points - 1))))
            for i, r in enumerate(antenna(7_150_000, 60_000, points=points))]


def test_a_sweep_with_no_dip_has_no_best_match_to_compare():
    # The band report says "No clear dip" for this; compare called its lowest point, at the band's top
    # edge, a best match that "may be" further on (found on the real antenna, 2026-12-19)
    lines = since_reference(flat_line(), flat_line())
    assert lines[0] == "Since the reference: no best match to compare: neither sweep has a clear dip."
    text = "\n".join(lines)
    assert "best match moved" not in text and "no measurable change" not in text and "edge" not in text
    assert "Best SWR: 3.87 before, 3.87 now." in lines  # the SWR itself is still worth seeing
    assert lines[-1] == FAIR


@pytest.mark.parametrize("before, now, which", [
    (flat_line(), antenna(7_150_000, 60_000), "the reference has"),
    (antenna(7_150_000, 60_000), flat_line(), "this sweep has"),
])
def test_one_sweep_with_no_dip_names_which(before, now, which):
    lines = since_reference(before, now)
    assert lines[0] == f"Since the reference: no best match to compare: {which} no clear dip."
    assert not any("best match moved" in line for line in lines)


def test_no_overlap_is_refused():
    with pytest.raises(ValueError, match=r"doesn't overlap.*14\.000-14\.350"):
        check_overlap(antenna(7_150_000, 60_000), 14_000_000, 14_350_000)


def test_a_single_shared_point_is_refused_too():
    before = antenna(7_150_000, 60_000)  # ends at 7.300
    with pytest.raises(ValueError, match="doesn't overlap"):
        check_overlap(before, 7_300_000, 7_600_000)


def test_overlap_is_fine():
    check_overlap(antenna(7_150_000, 60_000), 7_200_000, 7_400_000)
    check_overlap(antenna(7_150_000, 60_000), 7_000_000, 7_300_000)
