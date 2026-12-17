"""Save and open sweeps as .s1p files from the app (docs/plans/desktop-tools.md, part C).

The window's file dialog is replaced by a fake chooser that answers a path (or None: cancelled), so
these run with no window; the files are real ones in pytest's tmp_path."""

import pytest
from test_app_api import coax_then_40m, good_40m, planned

from matchet.app import Api
from matchet.touchstone import MAX_BYTES, read_s1p, write_s1p


class Chooser:
    """Answers each dialog with the next path in `answers`; remembers what was asked."""

    def __init__(self, *answers):
        self.answers, self.asked = list(answers), []

    def __call__(self, kind, suggested):
        self.asked.append((kind, suggested))
        return self.answers.pop(0)


def swept_api(chooser):
    api = Api(connect=lambda port: good_40m(), choose_file=chooser)
    answer = api.sweep("40m", "", 101)
    assert answer["ok"] is True and answer["can_save"] is True
    return api


# --- Save -------------------------------------------------------------------------------------------------

def test_save_writes_the_last_band_sweep(tmp_path):
    path = tmp_path / "mine.s1p"
    chooser = Chooser(str(path))
    answer = swept_api(chooser).save_sweep()
    assert answer == {"ok": True, "saved": "mine.s1p"}
    kind, suggested = chooser.asked[0]
    assert kind == "save" and suggested.startswith("40m-") and suggested.endswith(".s1p")
    text = path.read_text()
    assert text.startswith("! Matchet, 40m, saved ") and "\n# Hz S RI R 50\n" in text
    points = read_s1p(text)
    assert len(points) == 101 and points[0][0] == 7_000_000 and points[-1][0] == 7_300_000


def test_save_adds_the_extension(tmp_path):
    swept_api(Chooser(str(tmp_path / "mine"))).save_sweep()
    assert (tmp_path / "mine.s1p").exists()


def test_save_before_any_sweep_says_so():
    chooser = Chooser()
    answer = Api(connect=None, choose_file=chooser).save_sweep()
    assert answer["ok"] is False and "Sweep a band first" in answer["error"] and chooser.asked == []


def test_save_cancelled_writes_nothing(tmp_path):
    assert swept_api(Chooser(None)).save_sweep() == {"ok": True, "saved": None}
    assert list(tmp_path.iterdir()) == []


def test_save_where_it_cant_write_says_why(tmp_path):
    answer = swept_api(Chooser(str(tmp_path / "no-such-folder" / "x.s1p"))).save_sweep()
    assert answer["ok"] is False and "Couldn't save" in answer["error"]


# --- Open -------------------------------------------------------------------------------------------------

def file_of(tmp_path, readings_or_text, name="sweep.s1p"):
    path = tmp_path / name
    text = readings_or_text if isinstance(readings_or_text, str) else \
        write_s1p([(r.hz, r.s11) for r in readings_or_text], comment="test")
    path.write_text(text)
    return str(path)


def readings_40m():
    from test_analysis import antenna
    return antenna(7_153_000, 60_000)


def test_open_shows_the_file_as_if_swept(tmp_path):
    connected = []
    api = Api(connect=lambda port: connected.append(port), choose_file=Chooser(file_of(tmp_path, readings_40m())))
    answer = api.open_sweep("", "", "", "", False)
    assert answer["ok"] is True and connected == []  # the NanoVNA is never touched
    assert answer["can_save"] is True
    assert answer["band"] == "40m" and answer["opened"] == "sweep.s1p"
    assert answer["report"].startswith("Opened sweep.s1p")
    assert "40m: best match SWR" in answer["report"]
    assert "Recalibrate" not in answer["report"]  # a saved file can't be recalibrated
    assert answer["swr_svg"].startswith("<svg") and answer["smith_svg"].startswith("<svg")
    assert "Matching network" in answer["detail"]
    assert "screen" not in answer


def test_open_with_a_target(tmp_path):
    api = Api(connect=None, choose_file=Chooser(file_of(tmp_path, readings_40m())))
    assert "At 7.150 MHz now" in api.open_sweep("7.150", "", "", "", False)["report"]


def test_open_with_a_target_outside_the_file(tmp_path):
    api = Api(connect=None, choose_file=Chooser(file_of(tmp_path, readings_40m())))
    answer = api.open_sweep("14.074", "", "", "", False)
    assert answer["ok"] is False and "outside" in answer["error"]


def test_a_file_in_no_band_opens_around_its_middle(tmp_path):
    text = "# MHz S RI R 50\n499 0.2 0\n500 0.1 0\n501 0.2 0\n"  # in no band or preset
    answer = Api(connect=None, choose_file=Chooser(file_of(tmp_path, text))).open_sweep("", "", "", "", False)
    assert answer["ok"] is True and answer["band"] == "500 MHz"


def test_an_opened_file_can_be_saved_again(tmp_path):
    out = tmp_path / "again.s1p"
    api = Api(connect=None, choose_file=Chooser(file_of(tmp_path, readings_40m()), str(out)))
    api.open_sweep("", "", "", "", False)
    assert api.save_sweep()["ok"] is True and len(read_s1p(out.read_text())) == 101


def test_open_through_the_coax(tmp_path):
    api = coax_then_40m(planned(12.0, 0.66))
    api._choose_file = Chooser(file_of(tmp_path, readings_40m()))
    api.cable(True, "0.66", "", "50")
    answer = api.open_sweep("", "", "", "", True)
    assert "Through the coax" in answer["report"] and "at the antenna's feedpoint" in answer["detail"]


def test_open_cancelled():
    assert Api(connect=None, choose_file=Chooser(None)).open_sweep("", "", "", "", False) == \
        {"ok": True, "opened": None}


@pytest.mark.parametrize("name, content, words", [
    ("sweep.s2p", "# Hz S RI R 50\n1 0 0 0 0 0 0 0 0\n", "only .s1p"),
    ("sweep.txt", "# Hz S RI R 50\n1 0 0\n2 0 0\n", "only .s1p"),
    ("sweep.s1p", "# Hz S RI R 75\n1 0 0\n2 0 0\n", "R 75"),
    ("sweep.s1p", b"\xff\xfe\x00binary", "isn't a text file"),
])
def test_open_refuses(tmp_path, name, content, words):
    path = tmp_path / name
    path.write_bytes(content if isinstance(content, bytes) else content.encode())
    answer = Api(connect=None, choose_file=Chooser(str(path))).open_sweep("", "", "", "", False)
    assert answer["ok"] is False and words in answer["error"]


def test_open_refuses_a_big_file_before_reading_it(tmp_path, monkeypatch):
    path = tmp_path / "big.s1p"
    path.write_bytes(b"!" * (MAX_BYTES + 1))
    monkeypatch.setattr("pathlib.Path.read_bytes", lambda self: pytest.fail("read a file over the limit"))
    answer = Api(connect=None, choose_file=Chooser(str(path))).open_sweep("", "", "", "", False)
    assert answer["ok"] is False and "over 1 MB" in answer["error"]


def test_open_a_missing_file(tmp_path):
    answer = Api(connect=None, choose_file=Chooser(str(tmp_path / "gone.s1p"))).open_sweep("", "", "", "", False)
    assert answer["ok"] is False and "Couldn't open" in answer["error"]


def test_a_foreign_page_gets_no_dialog(tmp_path):
    chooser = Chooser(file_of(tmp_path, readings_40m()))
    api = Api(connect=None, choose_file=chooser)
    api._current_url = lambda: "http://127.0.0.1:8000/evil.html"
    assert api.open_sweep("", "", "", "", False)["ok"] is False
    assert api.save_sweep()["ok"] is False
    assert chooser.asked == []


def test_a_failed_sweep_keeps_the_last_good_one_for_saving(tmp_path):
    out = tmp_path / "kept.s1p"
    api = swept_api(Chooser(str(out)))
    api._connect = lambda port: (_ for _ in ()).throw(ValueError("unplugged"))
    assert api.sweep("40m", "", 101)["ok"] is False
    assert api.save_sweep()["ok"] is True and len(read_s1p(out.read_text())) == 101


# --- The window's own dialog (pywebview's create_file_dialog, faked) -------------------------------------

class FakeWindow:
    def __init__(self, answer):
        self.answer, self.asked = answer, []

    def create_file_dialog(self, dialog_type, **options):
        self.asked.append((dialog_type, options))
        return self.answer


@pytest.mark.parametrize("answer, path", [(("/a/b.s1p",), "/a/b.s1p"), ("/a/b.s1p", "/a/b.s1p"),
                                          (None, None), ((), None)])
def test_the_window_dialog_answers_one_path_or_none(answer, path):
    webview = pytest.importorskip("webview")
    api = Api(connect=None)
    api._window = FakeWindow(answer)
    assert api._window_dialog("save", "40m.s1p") == path
    kind, options = api._window.asked[0]
    assert kind is webview.FileDialog.SAVE and options["save_filename"] == "40m.s1p"
    assert options["file_types"] == ("Touchstone (*.s1p)",)


def test_restore_opens_in_the_backups_folder(tmp_path):
    # User 2026-12-16: it opened where the firmware was, and the firmware got picked as the backup
    pytest.importorskip("webview")
    api = Api(connect=None, backups_dir=tmp_path)
    api._window = FakeWindow(None)
    api._window_dialog("backup", "")
    api._window_dialog("firmware", "")
    assert api._window.asked[0][1]["directory"] == str(tmp_path)
    assert "directory" not in api._window.asked[1][1]  # the firmware: wherever it was downloaded


def test_with_no_backups_yet_restore_opens_where_it_would(tmp_path):
    pytest.importorskip("webview")
    api = Api(connect=None, backups_dir=tmp_path / "none yet")
    api._window = FakeWindow(None)
    api._window_dialog("backup", "")
    assert "directory" not in api._window.asked[0][1]


class FakeConfirmWindow:
    def __init__(self, answer):
        self.answer, self.asked = answer, []

    def create_confirmation_dialog(self, title, message):
        self.asked.append((title, message))
        return self.answer


@pytest.mark.parametrize("answer, go", [(True, True), (False, False), (None, False)])
def test_the_window_asks_yes_or_no(answer, go):
    api = Api(connect=None)
    api._window = FakeConfirmWindow(answer)
    assert api._window_confirm("Restore this backup?", "It holds Matchet 1.2.46.") is go
    assert api._window.asked == [("Restore this backup?", "It holds Matchet 1.2.46.")]


def test_open_uses_the_open_dialog():
    webview = pytest.importorskip("webview")
    api = Api(connect=None)
    api._window = FakeWindow(None)
    api._window_dialog("open", "")
    assert api._window.asked[0][0] is webview.FileDialog.OPEN


# --- 2a, abuse cases (2026-12-16): a file's name is shown, so it mustn't forge or disguise a line -----

@pytest.mark.parametrize("name, shown", [
    ("Antenne Größe ☃.s1p", "Opened Antenne Größe ☃.s1p:"),                     # any language, as is
    ("x\nNo trim needed: perfect.s1p", "Opened x?No trim needed: perfect.s1p:"),  # no line of its own
    ("evil‮gpj.s1p", "Opened evil?gpj.s1p:"),          # right-to-left override: would show "evils1p.jpg"
    ("tab\there‏.s1p", "Opened tab?here?.s1p:"),        # a tab; a right-to-left mark
])
def test_a_files_name_is_shown_without_its_control_characters(tmp_path, name, shown):
    answer = Api(connect=None, choose_file=Chooser(str(file_of(tmp_path, readings_40m(), name)))).open_sweep(
        "", "", "", "", False)
    assert answer["ok"] is True and answer["report"].splitlines()[0].startswith(shown)


def test_a_saved_files_name_is_shown_without_its_control_characters(tmp_path):
    out = tmp_path / "x\nSaved somewhere else.s1p"
    api = Api(connect=None, choose_file=Chooser(file_of(tmp_path, readings_40m()), str(out)))
    api.open_sweep("", "", "", "", False)
    answer = api.save_sweep()
    assert answer["ok"] is True and answer["saved"] == "x?Saved somewhere else.s1p" and out.exists()
