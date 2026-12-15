"""The app API for the NanoVNA view (docs/plans/app-layout.md, seam 3): one sweep feeds the result and
the view; the marker moves without sweeping again; the restricted-band notice comes with the answer.
Fake NanoVNAs only: nothing transmits."""

import pytest
from fakes import FakeLink
from test_app_api import RESTORE, SETTINGS, antenna

from matchet.app import Api
from matchet.device import NanoVNA


def both_reply(command, readings, s21=1.2):
    """A mask-7 scan reply: frequency, S11, S21. S21 above 1, as an uncalibrated thru can read."""
    body = b"".join(f"{r.hz} {r.s11.real:.9f} {r.s11.imag:.9f} {s21:.9f} 0.000000000 \r\n".encode()
                    for r in readings)
    return command + b"\r\n" + body + b"ch> "


def view_40m():
    command = b"scan 7000000 7300000 101 7"
    link = FakeLink({b"sweep": SETTINGS, command: both_reply(command, antenna(7_153_000, 60_000)),
                     RESTORE: RESTORE + b"\r\nch> "})
    return link, NanoVNA(link)


def test_with_the_view_on_one_sweep_feeds_the_report_and_the_screen():
    link, nano = view_40m()
    answer = Api(connect=lambda port: nano).sweep("40m", "", 101, nanovna_view=True)
    assert answer["ok"] is True, answer
    assert "best match SWR 1.00 at 7.153 MHz" in answer["report"]
    assert [w for w in link.written if w.startswith(b"scan")] == [b"scan 7000000 7300000 101 7\r"]
    assert answer["screen"]["marker"] == "M1: 7.150 000 MHz"                      # on the target, mid-band
    assert answer["screen"]["traces"][1]["label"] == "S21 LOGMAG 10dB/ 1.58dB"    # 20 log 1.2: drawn, not refused


def test_the_marker_moves_on_the_last_sweep_without_sweeping_again():
    link, nano = view_40m()
    api = Api(connect=lambda port: nano)
    api.sweep("40m", "", 101, nanovna_view=True)
    written = list(link.written)
    answer = api.move_marker(51)
    assert answer["ok"] is True and answer["screen"]["marker"] == "M1: 7.153 000 MHz"
    assert link.written == written                                                 # nothing sent


@pytest.mark.parametrize("index", [101, -1, "51", 51.0, True, None])
def test_a_bad_marker_is_answered_never_raised(index):
    link, nano = view_40m()
    api = Api(connect=lambda port: nano)
    api.sweep("40m", "", 101, nanovna_view=True)
    answer = api.move_marker(index)
    assert answer == {"ok": False, "error": "The marker must be a point from 0 to 100"}


def test_the_marker_needs_a_sweep_with_the_view_on_first():
    s11_only, both = b"scan 7000000 7300000 101 3", b"scan 7000000 7300000 101 7"
    readings = antenna(7_153_000, 60_000)
    link = FakeLink({b"sweep": SETTINGS, both: both_reply(both, readings), RESTORE: RESTORE + b"\r\nch> ",
                     s11_only: s11_only + b"\r\n" + b"".join(
                         f"{r.hz} {r.s11.real:.9f} {r.s11.imag:.9f} \r\n".encode() for r in readings) + b"ch> "})
    api = Api(connect=lambda port: NanoVNA(link))
    assert api.move_marker(0) == {"ok": False, "error": "Sweep with the NanoVNA view on first"}
    assert api.sweep("40m", "", 101, nanovna_view=True)["ok"] is True
    assert api.sweep("40m", "", 101)["ok"] is True          # view off: the old screen would be stale
    assert api.move_marker(0) == {"ok": False, "error": "Sweep with the NanoVNA view on first"}


def test_a_sweep_touching_a_restricted_band_answers_with_the_notice():
    command = b"scan 108000000 137000000 11 3"
    readings = antenna(122_000_000, 2_000_000, start=108_000_000, stop=137_000_000, points=11)
    link = FakeLink({b"sweep": SETTINGS, RESTORE: RESTORE + b"\r\nch> ", command: command + b"\r\n" + b"".join(
        f"{r.hz} {r.s11.real:.9f} {r.s11.imag:.9f} \r\n".encode() for r in readings) + b"ch> "})
    answer = Api(connect=lambda port: NanoVNA(link)).sweep("Airband", "", 11)
    assert answer["ok"] is True and answer["notice"].startswith("Restricted band 108-121.94 MHz (47 CFR 15.205(a))")


def test_no_notice_on_a_ham_band():
    assert Api(connect=lambda port: view_40m()[1]).sweep("40m", "", 101, nanovna_view=True)["notice"] is None


def test_a_both_channels_line_missing_s21_is_refused_with_its_line_number():
    command = b"scan 7000000 7300000 101 7"
    lines = both_reply(command, antenna(7_153_000, 60_000)).split(b"\r\n")
    lines[3] = b"7060000 0.1 0.2"                                     # the third reading: S11 only
    link = FakeLink({b"sweep": SETTINGS, command: b"\r\n".join(lines), RESTORE: RESTORE + b"\r\nch> "})
    answer = Api(connect=lambda port: NanoVNA(link)).sweep("40m", "", 101, nanovna_view=True)
    assert answer["ok"] is False and "line 3" in answer["error"]


def test_the_marker_is_refused_when_the_window_has_left_the_page():
    api = Api(connect=lambda port: view_40m()[1])
    api.sweep("40m", "", 101, nanovna_view=True)
    api._current_url = lambda: "https://example.com/"
    answer = api.move_marker(0)
    assert answer["ok"] is False and "Only Matchet's own page" in answer["error"]


def test_preset_groups_for_the_quick_selections():
    # docs/plans/app-layout.md: the groups in order; ham split at 30 MHz, the top of HF.
    assert Api(connect=None).preset_groups() == [
        {"group": "Ham HF", "presets": ["160m", "80m", "60m", "40m", "30m", "20m", "17m", "15m", "12m", "10m"]},
        {"group": "Ham VHF/UHF", "presets": ["6m", "2m", "1.25m", "70cm", "33cm", "23cm"]},
        {"group": "LoRa", "presets": ["LoRa 915"]},
        {"group": "Aircraft", "presets": ["Airband", "ADS-B"]},
        {"group": "Marine", "presets": ["Marine VHF"]},
        {"group": "Weather", "presets": ["NOAA weather"]},
        {"group": "Personal radio", "presets": ["CB", "MURS", "GMRS/FRS"]},
        {"group": "Broadcast", "presets": ["FM broadcast"]},
    ]


# The Show NanoVNA screen switch, remembered like More detail: off unless the file says exactly true.
def test_the_nanovna_view_starts_off_and_is_remembered(tmp_path):
    path = tmp_path / "settings.json"
    assert Api(connect=None, settings_path=path).settings()["nanovna_view"] is False
    assert Api(connect=None, settings_path=path).set_nanovna_view(True) == {"ok": True}
    assert Api(connect=None, settings_path=path).settings()["nanovna_view"] is True
    assert Api(connect=None, settings_path=path).set_nanovna_view(False) == {"ok": True}
    assert Api(connect=None, settings_path=path).settings()["nanovna_view"] is False


@pytest.mark.parametrize("on", ["true", 1, None, [], {"nanovna_view": True}])
def test_the_nanovna_view_takes_only_true_or_false(tmp_path, on):
    path = tmp_path / "settings.json"
    api = Api(connect=None, settings_path=path)
    answer = api.set_nanovna_view(on)
    assert answer["ok"] is False and "on or off" in answer["error"]
    assert api.settings()["nanovna_view"] is False and not path.exists()


@pytest.mark.parametrize("content", [b'{"nanovna_view": "yes"}', b'{"nanovna_view": 1}', b'[true]'])
def test_an_odd_nanovna_view_in_the_file_means_off(tmp_path, content):
    path = tmp_path / "settings.json"
    path.write_bytes(content)
    assert Api(connect=None, settings_path=path).settings()["nanovna_view"] is False


def test_another_page_cant_turn_the_nanovna_view_on(tmp_path):
    path = tmp_path / "settings.json"
    api = Api(connect=None, settings_path=path)
    api._current_url = lambda: "http://127.0.0.1:8000/evil.html"
    assert "Only Matchet's own page" in api.set_nanovna_view(True)["error"]
    assert not path.exists()


# --- Trace choices (docs/plans/desktop-tools.md, part D) -------------------------------------------------

SWR_ONLY = [["S11", "SWR"], ["S11", "OFF"], ["S11", "OFF"], ["S11", "OFF"]]


def test_changing_the_traces_redraws_the_last_sweep_without_sweeping(tmp_path):
    link, nano = view_40m()
    api = Api(connect=lambda port: nano, settings_path=tmp_path / "settings.json")
    api.sweep("40m", "", 101, nanovna_view=True)
    api.move_marker(51)
    written = list(link.written)
    answer = api.set_traces(SWR_ONLY)
    assert answer["ok"] is True and link.written == written                         # nothing sent
    assert [t["label"] for t in answer["screen"]["traces"]] == ["S11 SWR 250m/ 1.000"]  # at 7.153, the dip
    assert answer["screen"]["marker"] == "M1: 7.153 000 MHz"                          # the marker stays put
    assert answer["screen"]["smith_grid"] is False


def test_the_traces_are_remembered_and_used_by_the_next_launch(tmp_path):
    path = tmp_path / "settings.json"
    assert Api(connect=None, settings_path=path).set_traces(SWR_ONLY) == {"ok": True, "screen": None}
    _, nano = view_40m()
    later = Api(connect=lambda port: nano, settings_path=path)
    assert later.settings()["traces"] == SWR_ONLY
    screen = later.sweep("40m", "", 101, nanovna_view=True)["screen"]
    assert [t["label"][:7] for t in screen["traces"]] == ["S11 SWR"]
    assert [t["label"][:7] for t in later.move_marker(3)["screen"]["traces"]] == ["S11 SWR"]


def test_a_refused_trace_choice_changes_nothing(tmp_path):
    path = tmp_path / "settings.json"
    api = Api(connect=None, settings_path=path)
    answer = api.set_traces([["S21", "SWR"], ["S11", "OFF"], ["S11", "OFF"], ["S11", "OFF"]])
    assert answer["ok"] is False and "S21 can't show SWR" in answer["error"]
    assert api.settings()["traces"] == [list(t) for t in DEFAULT]
    assert not path.exists()


def test_an_odd_saved_trace_choice_means_the_stock_four(tmp_path):
    path = tmp_path / "settings.json"
    for odd in ('[["S21", "SWR"], ["S11", "OFF"], ["S11", "OFF"], ["S11", "OFF"]]', '"LOGMAG"', '[]', 'null'):
        path.write_text('{"traces": ' + odd + '}')
        assert Api(connect=None, settings_path=path).settings()["traces"] == [list(t) for t in DEFAULT]


def test_a_foreign_page_cant_change_the_traces(tmp_path):
    api = Api(connect=None, settings_path=tmp_path / "settings.json")
    api._current_url = lambda: "http://127.0.0.1:8000/evil.html"
    assert api.set_traces(SWR_ONLY)["ok"] is False
    assert not (tmp_path / "settings.json").exists()


from matchet.stock_screen import DEFAULT_TRACES as DEFAULT  # noqa: E402
