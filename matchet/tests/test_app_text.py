"""The app's text flows (walk-through 2026-12-17): the reports' explanations are written as lines for the
terminal, and the window showed each line as it was, so in a narrower box they broke again ("…came back:
the" then a two-word line). For the window, a line that carries on the one before is joined to it; table
rows (aligned columns) stay as they are. The command line keeps its lines."""

import re

import pytest
from test_app_api import choke_nano, good_40m, loss_nano, transformer_nano
from test_balun import rising
from test_cable_cli import fake_nano as fake_cable_nano, planned

from matchet.app import Api, flowing

TABLE_ROW = re.compile(r"^ +\S.*\S {2,}\S")  # indented, with a run of spaces between columns
SENTENCE_END = (".", ":", ";", "!", "?", ")")


def test_a_line_that_carries_on_is_joined_to_the_one_before():
    text = ("Headline\n"
            "  At each one it sent a tiny test signal and measured how much came back: the\n"
            "  antenna as your radio sees it.")
    assert flowing(text) == ("Headline\n"
                             "  At each one it sent a tiny test signal and measured how much came back: the "
                             "antenna as your radio sees it.")


def test_a_finished_sentence_starts_its_own_line():
    text = "  One sentence.\n  Another one:\n  A list after the colon."  # capitalized: a new line
    assert flowing(text) == text


def test_table_rows_stay_as_they_are():
    text = ("Band by band:\n"
            "  160m    1.800 MHz  SWR 1.00  excellent\n"
            "  80m     3.888 MHz  SWR 1.00  excellent\n"
            "  SWR 2 is the usual rule of thumb: many radios start cutting power above about 2:1 (check your\n"
            "  radio's manual).")
    assert flowing(text) == ("Band by band:\n"
                             "  160m    1.800 MHz  SWR 1.00  excellent\n"
                             "  80m     3.888 MHz  SWR 1.00  excellent\n"
                             "  SWR 2 is the usual rule of thumb: many radios start cutting power above about 2:1 "
                             "(check your radio's manual).")


def test_a_colon_mid_sentence_carries_on_when_the_next_line_starts_lowercase():
    # Choke, walk-through 2026-12-17: "(…rises with the square of the turns:" / "twice the turns, …)".
    assert flowing("  rises with the square of the turns:\n  twice the turns.") == \
        "  rises with the square of the turns: twice the turns."
    assert flowing("  coax:\n  1.0 is a perfect match.") == "  coax:\n  1.0 is a perfect match."  # a new line


def test_an_answer_line_carries_on_into_a_lowercase_explanation_line():
    # "For accurate numbers, calibrate over 1.8 to 54 MHz" / "  first with the wires you'll use (…)."
    assert flowing("Measured with it. For accurate numbers, calibrate over 1.8 to 54 MHz\n  first with the wires.") == \
        "Measured with it. For accurate numbers, calibrate over 1.8 to 54 MHz first with the wires."
    assert flowing("Far end: open\n  An open end reflects it.") == "Far end: open\n  An open end reflects it."
    assert flowing("Done.\n  and more.") == "Done.\n  and more."


def test_nothing_is_joined_onto_a_data_line():
    # Walk-through 2026-12-17: "15.2 m (50.0 ft): -2.0 dB, the far end" took the explanation after it.
    text = "  15.2 m (50.0 ft): -2.0 dB, the far end\n  Each line is a place the signal echoes back from."
    assert flowing(text) == text


def test_unindented_lines_and_blank_lines_are_left_alone():
    text = "First line, no stop\nSecond line\n\n  Explained\n  further."
    assert flowing(text) == "First line, no stop\nSecond line\n\n  Explained further."


def answers():
    yield "band", Api(connect=lambda port: good_40m()).sweep("40m", "", 101)
    yield "cable", Api(connect=lambda port: fake_cable_nano(planned(15.2, 0.66))).cable(True, "0.66", "", "50")
    yield "transformer", Api(connect=lambda port: transformer_nano(rising)).transformer(True, "49:1", "")
    yield "choke", Api(connect=lambda port: choke_nano(400)).choke(True)
    yield "loss", Api(connect=lambda port: loss_nano(0.6)).loss(True, "direct", "")


@pytest.mark.parametrize("kind, answer", list(answers()))
def test_no_explanation_in_a_real_answer_breaks_off_mid_sentence(kind, answer):
    assert answer["ok"] is True, answer
    texts = [answer.get("report") or "", answer.get("detail") or "",
             (answer.get("calibration") or {}).get("text") or ""]
    for text in texts:
        lines = text.split("\n")
        for line, following in zip(lines, lines[1:]):
            lowercase = following.strip()[:1].islower()
            if following.startswith("  ") and lowercase and line.strip() and not TABLE_ROW.match(line):
                assert not line.rstrip().endswith(":") and (line.startswith("  ") or line.rstrip().endswith(SENTENCE_END)), \
                    f"{kind}: {line!r} then {following!r}"
            carries_on = following.startswith("  ") and not TABLE_ROW.match(following)
            data = line.strip()[:1].isdigit()  # a reading such as "15.2 m (50.0 ft): -2.0 dB, the far end"
            if line.startswith("  ") and not TABLE_ROW.match(line) and carries_on and not data:
                assert line.rstrip().endswith(SENTENCE_END), f"{kind}: {line!r} then {following!r}"
