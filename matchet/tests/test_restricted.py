"""Restricted bands: a sweep touching a 47 CFR 15.205(a) band gets a notice, never a refusal (user, 2026-12-14)."""
import json
from pathlib import Path

import pytest

from matchet.restricted import RESTRICTED_HZ, restricted_notice, restricted_overlap

CASES = json.loads((Path(__file__).parent / "restricted_cases.json").read_text())["cases"]


@pytest.mark.parametrize("case", CASES, ids=[c["why"] for c in CASES])
def test_each_shared_case(case):
    hit = restricted_overlap(case["start"], case["stop"])
    assert (list(hit) if hit else None) == case["refused"]


def test_table_matches_the_rule_where_it_starts_and_ends():
    # 15.205(a) Table 1, first entry and the last one below the NanoVNA-H's 2.7 GHz top.
    assert RESTRICTED_HZ[0] == (90_000, 110_000)
    assert RESTRICTED_HZ[-1] == (2_690_000_000, 2_900_000_000)
    assert len(RESTRICTED_HZ) == 45


def test_table_is_in_order_with_no_overlaps():
    for (low, high), (next_low, _) in zip(RESTRICTED_HZ, RESTRICTED_HZ[1:]):
        assert low < high < next_low


def test_the_notice_names_the_band_and_the_rule():
    assert restricted_notice(118_000_000, 121_000_000) == \
        "Restricted band 108-121.94 MHz (47 CFR 15.205(a)): keep the sweep brief."


def test_no_notice_outside_restricted_bands():
    assert restricted_notice(14_000_000, 14_350_000) is None


@pytest.mark.parametrize("start, stop, band", [
    (405_000_000, 405_000_000, "399.9-410 MHz"), (1_000_000_000, 1_000_000_000, "960-1240 MHz"),
    (100_000, 100_000, "0.09-0.11 MHz"),
])
def test_the_notice_keeps_whole_numbers_whole(start, stop, band):
    assert f"Restricted band {band} " in restricted_notice(start, stop)
