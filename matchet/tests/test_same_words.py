"""The handheld and the app say the same where both show the same thing (next-phase.md 2c item 2): the
choke's rating limits and words, and which way to trim. The handheld's are C, in the Battlehippo/NanoVNA-D
fork; this reads its source.

Where: MATCHET_FIRMWARE_SRC, or ~/git/NanoVNA-D beside this repo. CI checks the fork out at the commit
firmware-commit.txt pins (the firmware a release ships), so a change to either side alone fails here.
Without the source it skips on a computer and fails in CI (where CI is set), so CI can't pass by skipping.
"""

import os
import re
from pathlib import Path

import pytest

from matchet import balun, report

_DEFAULT = Path(__file__).resolve().parents[3] / "NanoVNA-D"
SOURCE = Path(os.environ.get("MATCHET_FIRMWARE_SRC") or _DEFAULT) / "matchet" / "ui"


@pytest.fixture(scope="module")
def ui():
    if not SOURCE.is_dir():
        if os.environ.get("CI"):
            pytest.fail(f"The handheld's source isn't at {SOURCE}: CI must check out the fork (matchet-tests.yml)")
        pytest.skip(f"no handheld source at {SOURCE}")
    return {name: (SOURCE / name).read_text() for name in ("port2.h", "screens.c")}


def define(text: str, name: str) -> float:
    match = re.search(rf"#define {name} ([0-9.]+)f?\b", text)
    assert match, f"no #define {name}"
    return float(match.group(1))


@pytest.mark.parametrize("handheld, app", [
    ("CHOKE_WEAK_OHMS", balun.WEAK_OHMS), ("CHOKE_GOOD_OHMS", balun.GOOD_OHMS),
    ("CHOKE_PLENTY_OHMS", balun.PLENTY_OHMS), ("PORT2_SHALLOWEST_DB", balun.SHALLOWEST_DB),
    ("PORT2_DEEPEST_DB", balun.DEEPEST_DB),
])
def test_the_choke_is_rated_at_the_same_limits(ui, handheld, app):
    assert define(ui["port2.h"], handheld) == app


def test_a_chokes_ratings_read_the_same(ui):
    words = re.search(r"choke_words\[\] = \{([^}]*)\}", ui["screens.c"])
    assert words, "no choke_words in screens.c"
    handheld = re.findall(r'"([^"]*)"', words.group(1))
    # The extremes differ on purpose: the handheld's narrow screen says "none" and "beyond".
    for rating in ("weak", "fair", "good", "plenty"):
        assert rating in handheld and report._CHOKE_WORDS[rating] == rating


def test_both_say_shorten_and_lengthen(ui):
    for verb in ("Shorten", "Lengthen"):
        assert f'"{verb}' in ui["screens.c"]
        assert f'"{verb}"' in Path(report.__file__).read_text()
