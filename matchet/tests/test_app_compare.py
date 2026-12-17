"""Keep as reference and Clear reference in the app (docs/plans/multiband-and-compare.md, part B, Interface):
later sweeps of that band, Live included, draw it and say how the best match moved. Memory only."""

from test_analysis import antenna
from test_app_api import fake_nano, reply_for
from test_app_files import Chooser, file_of

from matchet.app import Api


def nano_at(f0, band_command=b"scan 7000000 7300000 101 3", start=7_000_000, stop=7_300_000):
    return fake_nano(band_command, reply_for(band_command, antenna(f0, 60_000, start=start, stop=stop)))


def api_sweeping(*nanos, **kwargs):
    queue = list(nanos)
    return Api(connect=lambda port: queue.pop(0), **kwargs)


def test_keep_before_any_sweep_says_so():
    answer = Api(connect=None).keep_reference()
    assert answer["ok"] is False and "Sweep a band first" in answer["error"]


def test_a_kept_sweep_is_compared_with_the_next_sweep_of_its_band():
    api = api_sweeping(nano_at(7_051_000), nano_at(7_150_000))
    assert api.sweep("40m", "", 101)["reference"] is None
    assert api.keep_reference() == {"ok": True, "reference": "40m"}
    answer = api.sweep("40m", "", 101)
    assert answer["ok"] is True and answer["reference"] == "40m"
    assert answer["report"].startswith("Since the reference: the best match moved up 99 kHz (1.4%)")
    assert "40m: best match SWR 1.00 at 7.150 MHz" in answer["report"]  # the usual report follows
    assert 'class="swr-before"' in answer["swr_svg"] and 'class="trace-before"' in answer["smith_svg"]
    assert any("Dashed: before" in line for line in answer["smith_key"])


def test_live_keeps_comparing_pass_after_pass():
    api = api_sweeping(nano_at(7_051_000), nano_at(7_102_000), nano_at(7_150_000))
    api.sweep("40m", "", 101)
    api.keep_reference()
    assert "moved up 51 kHz" in api.sweep("40m", "", 101)["report"]
    assert "moved up 99 kHz" in api.sweep("40m", "", 101)["report"]  # against the reference, not the last pass


def test_another_band_clears_the_reference():
    api = api_sweeping(nano_at(7_051_000), nano_at(14_150_000, b"scan 14000000 14350000 101 3", 14_000_000, 14_350_000),
                       nano_at(7_150_000))
    api.sweep("40m", "", 101)
    api.keep_reference()
    other = api.sweep("20m", "", 101)
    assert other["reference"] is None and "Since the reference" not in other["report"]
    assert "Since the reference" not in api.sweep("40m", "", 101)["report"]  # gone, not just hidden


def test_clear_reference():
    api = api_sweeping(nano_at(7_051_000), nano_at(7_150_000))
    api.sweep("40m", "", 101)
    api.keep_reference()
    assert api.clear_reference() == {"ok": True, "reference": None}
    answer = api.sweep("40m", "", 101)
    assert answer["reference"] is None and 'class="swr-before"' not in answer["swr_svg"]


def test_a_failed_sweep_keeps_the_reference():
    from matchet.device import DeviceError

    def gone(port):
        raise DeviceError("No NanoVNA found")
    nanos = [nano_at(7_051_000), None, nano_at(7_150_000)]
    api = Api(connect=lambda port: nanos.pop(0) or gone(port))
    api.sweep("40m", "", 101)
    api.keep_reference()
    assert api.sweep("40m", "", 101)["ok"] is False
    assert api.sweep("40m", "", 101)["reference"] == "40m"


def test_an_opened_file_can_be_the_reference(tmp_path):
    api = api_sweeping(nano_at(7_150_000), choose_file=Chooser(file_of(tmp_path, antenna(7_051_000, 60_000))))
    api.open_sweep("", "", "", "", False)
    assert api.keep_reference()["reference"] == "40m"
    assert api.sweep("40m", "", 101)["report"].startswith("Since the reference: the best match moved up 99 kHz")


def test_the_reference_is_held_in_memory_only(tmp_path):
    settings = tmp_path / "settings.json"
    api = api_sweeping(nano_at(7_051_000), nano_at(7_150_000), settings_path=settings)
    api.sweep("40m", "", 101)
    api.keep_reference()
    api.sweep("40m", "", 101)
    assert not settings.exists() or "7051" not in settings.read_text()
    assert sorted(p.name for p in tmp_path.iterdir()) in ([], ["settings.json"])
    fresh = api_sweeping(nano_at(7_150_000), settings_path=settings)  # the app opened again: no reference
    assert fresh.sweep("40m", "", 101)["reference"] is None


def test_a_foreign_page_cant_keep_or_clear_the_reference():
    api = api_sweeping(nano_at(7_051_000), nano_at(7_150_000))
    api.sweep("40m", "", 101)
    api.keep_reference()
    api._current_url = lambda: "http://127.0.0.1:8000/evil.html"
    assert api.keep_reference()["ok"] is False and api.clear_reference()["ok"] is False
    api._current_url = None
    assert api.sweep("40m", "", 101)["reference"] == "40m"  # untouched
