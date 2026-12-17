"""The matchet command end to end, with a fake NanoVNA (README acceptance criteria: output,
exit codes, failure)."""

import subprocess
import sys
from pathlib import Path

import pytest
from fakes import FakeLink, recorded
from test_analysis import antenna

from matchet.cli import main
from matchet.device import DeviceError, NanoVNA

SETTINGS = b"sweep\r\n1500000 30000000 101\r\nch> "
RESTORE = b"sweep 1500000 30000000 101"


@pytest.fixture(autouse=True)
def in_a_temporary_folder(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)  # plots go to ./output: keep them out of the repo


def fake_nano(scan_command, scan_reply):
    return NanoVNA(FakeLink({b"sweep": SETTINGS, scan_command: scan_reply, RESTORE: RESTORE + b"\r\nch> "}))


def reply_for(command, readings):
    body = b"".join(f"{r.hz} {r.s11.real:.9f} {r.s11.imag:.9f} \r\n".encode() for r in readings)
    return command + b"\r\n" + body + b"ch> "


def run(capsys, argv, nano=None, error=None):
    opened = []

    def connect(port):
        opened.append(port)
        if error:
            raise error
        return nano

    code = main(argv, connect=connect)
    out, err = capsys.readouterr()
    return code, out, err, opened


def test_your_recorded_open_port_says_nothing_is_connected(capsys):
    nano = fake_nano(b"scan 7000000 7300000 11 3", recorded("scan_40m_11_3"))
    code, out, err, _ = run(capsys, ["40m", "--points", "11"], nano)
    assert code == 0 and err == ""
    assert out.startswith("40m: SWR")
    assert "nothing connected" in out


def test_a_good_antenna_end_to_end(capsys):
    command = b"scan 7000000 7300000 101 3"
    nano = fake_nano(command, reply_for(command, antenna(7_153_000, 60_000)))
    code, out, _, _ = run(capsys, ["40m"], nano)
    assert code == 0
    assert "40m: best match SWR 1.00 at 7.153 MHz (excellent)" in out
    assert "No trim needed" in out
    assert nano.link.written[-1] == RESTORE + b"\r"  # the NanoVNA's settings went back
    assert nano.link.closed


def test_target_frequency(capsys):
    command = b"scan 7000000 7300000 101 3"
    nano = fake_nano(command, reply_for(command, antenna(7_153_000, 60_000)))
    _, out, _, _ = run(capsys, ["40m", "--target", "7.074"], nano)
    assert "Lengthen the antenna about 1.1% (about 8.8 in / 22 cm; on a dipole, 4.4 in / 11 cm on each end) " \
           "to move the best match to 7.074 MHz" in out


def test_a_frequency_instead_of_a_band_sweeps_its_band_and_trims_for_it(capsys):
    # matchet 915: a 915 MHz LoRa antenna (MeshCore, Meshtastic), swept across 33 cm (902-928).
    command = b"scan 902000000 928000000 101 3"
    nano = fake_nano(command, reply_for(command, antenna(910_420_000, 3_000_000, start=902_000_000, stop=928_000_000)))
    code, out, _, _ = run(capsys, ["915"], nano)
    assert code == 0 and out.startswith("33cm: best match")
    assert "to move the best match to 915.000 MHz" in out


def test_any_frequency_in_a_band_works(capsys):
    command = b"scan 144000000 148000000 101 3"
    nano = fake_nano(command, reply_for(command, antenna(146_520_000, 500_000, start=144_000_000, stop=148_000_000)))
    _, out, _, _ = run(capsys, ["146.52"], nano)
    assert out.startswith("2m:") and "No trim needed: the best match is within 0.5% of 146.520 MHz" in out


def test_port_is_passed_through(capsys):
    nano = fake_nano(b"scan 7000000 7300000 11 3", recorded("scan_40m_11_3"))
    *_, opened = run(capsys, ["40m", "--points", "11", "--port", "/dev/cu.usbmodem9"], nano)
    assert opened == ["/dev/cu.usbmodem9"]


def test_no_port_means_find_it(capsys):
    nano = fake_nano(b"scan 7000000 7300000 11 3", recorded("scan_40m_11_3"))
    *_, opened = run(capsys, ["40m", "--points", "11"], nano)
    assert opened == [None]


def test_a_device_problem_is_one_line_and_exit_2(capsys):
    code, out, err, _ = run(capsys, ["40m"], error=DeviceError("No NanoVNA found. Is it plugged in?"))
    assert (code, out) == (2, "")
    assert err == "matchet: No NanoVNA found. Is it plugged in?\n"


@pytest.mark.parametrize("argv, words", [
    (["41m"], "41m"),                              # not a band
    (["40m", "--target", "14.074"], "target"),     # outside the band
    (["40m", "--target", "7.0.74"], "target"),     # not a number
    (["40m", "--target", "nan"], "target"),
    (["40m", "--points", "1"], "2 to 101"),
    (["40m", "--points", "500"], "2 to 101"),
    (["915", "--target", "920"], "915 is already the target"),
    (["915.1234567"], "915.1234567"),                 # finer than 1 Hz
])
def test_bad_arguments_are_refused_before_touching_the_nanovna(capsys, argv, words):
    code, out, err, opened = run(capsys, argv)
    assert code == 2 and out == "" and words in err
    assert opened == []  # never connected


def test_usage_errors_exit_2(capsys):
    with pytest.raises(SystemExit) as exit_info:
        main([])
    assert exit_info.value.code == 2


def test_the_installed_command_runs():
    command = Path(sys.executable).parent / "matchet"
    result = subprocess.run([command, "--help"], capture_output=True, text=True)
    assert result.returncode == 0 and "40m" in result.stdout


def test_plots_are_saved_and_listed(capsys, tmp_path):
    command = b"scan 7000000 7300000 101 3"
    nano = fake_nano(command, reply_for(command, antenna(7_153_000, 60_000)))
    _, out, _, _ = run(capsys, ["40m", "--out", str(tmp_path / "plots")], nano)
    saved = sorted((tmp_path / "plots").glob("40m-*.svg"))
    assert [p.name.rsplit("-", 1)[1] for p in saved] == ["smith.svg", "swr.svg"]
    assert all(p.read_text().startswith("<svg") for p in saved)
    assert "Plots: " in out and str(saved[0].parent) in out


def test_plots_go_to_output_by_default(capsys, tmp_path):
    nano = fake_nano(b"scan 7000000 7300000 11 3", recorded("scan_40m_11_3"))
    run(capsys, ["40m", "--points", "11"], nano)
    assert len(list((tmp_path / "output").glob("40m-*.svg"))) == 2


def test_a_folder_that_cant_be_written_is_one_line_and_exit_2(capsys, tmp_path):
    blocker = tmp_path / "file"
    blocker.write_text("not a folder")
    nano = fake_nano(b"scan 7000000 7300000 11 3", recorded("scan_40m_11_3"))
    code, _, err, _ = run(capsys, ["40m", "--points", "11", "--out", str(blocker)], nano)
    assert code == 2 and err.startswith("matchet: ") and err.count("\n") == 1


# --- the trim in inches from the antenna's real length (2026-11-19) ---------------------------------

def test_antenna_length_gives_the_trim_in_inches_from_it(capsys):
    command = b"scan 7000000 7300000 101 3"
    nano = fake_nano(command, reply_for(command, antenna(7_051_000, 60_000)))
    code, out, _, _ = run(capsys, ["40m", "--target", "7.150", "--antenna-length", "66ft"], nano)
    assert code == 0
    assert "(about 11 in / 28 cm; on a dipole, 5.5 in / 14 cm off each end)" in out
    assert "From the antenna length you gave: 66.0 ft (20.12 m)." in out


def test_with_no_antenna_length_the_inches_are_an_estimate_naming_the_option(capsys):
    command = b"scan 7000000 7300000 101 3"
    nano = fake_nano(command, reply_for(command, antenna(7_051_000, 60_000)))
    _, out, _, _ = run(capsys, ["40m", "--target", "7.150"], nano)
    assert "468 / MHz rule of thumb" in out and "(--antenna-length)" in out


@pytest.mark.parametrize("length, words", [
    ("abc", "must be a length like"), ("0", "above 0"), ("-5", "must be a length like"),
    ("201m", "at most 200 m"), ("7000000\rclearconfig", "must be a length like"),
])
def test_a_bad_antenna_length_is_refused_before_connecting(capsys, length, words):
    code, _, err, opened = run(capsys, ["40m", "--antenna-length", length], nano=None)
    assert code == 2 and "--antenna-length" in err and words in err
    assert opened == []


# --- antenna type (docs/plans/antenna-type.md, 2026-12-06) ------------------------------------------

def test_antenna_type_changes_the_trim_words(capsys):
    command = b"scan 7000000 7300000 101 3"
    nano = fake_nano(command, reply_for(command, antenna(7_051_000, 60_000)))
    code, out, _, _ = run(capsys, ["40m", "--target", "7.150", "--antenna", "efhw", "--main-band", "40m", "--antenna-length", "66ft"], nano)
    assert code == 0 and "all off the far end" in out and "Where it should be resonant" in out


@pytest.mark.parametrize("argv, words", [
    (["40m", "--antenna", "efhw"], "needs its main band, the band it was cut for (--main-band)"),
    (["40m", "--main-band", "40m"], "--main-band is only for an end-fed half-wave"),
    (["40m", "--antenna", "fixed", "--antenna-length", "1m"], "leave --antenna-length empty"),
])
def test_a_bad_antenna_type_is_refused_before_connecting(capsys, argv, words):
    code, _, err, opened = run(capsys, argv, nano=None)
    assert code == 2 and words in err and opened == []


@pytest.mark.parametrize("argv", [["40m", "--antenna", "yagi"], ["40m", "--antenna", "efhw", "--main-band", "41m"]])
def test_an_unknown_type_or_band_is_an_argparse_error(capsys, argv):
    with pytest.raises(SystemExit) as stop:
        main(argv, connect=lambda port: pytest.fail("connected"))
    assert stop.value.code == 2


def test_a_sweep_touching_a_restricted_band_prints_a_notice_first(capsys):
    code, out, err, opened = run(capsys, ["Airband"], error=DeviceError("No NanoVNA found. Is it plugged in?"))
    assert "Restricted band 108-121.94 MHz (47 CFR 15.205(a)): keep the sweep brief." in err
    assert opened == [None]  # still swept: a notice, not a refusal


def test_no_notice_on_a_ham_band(capsys):
    code, out, err, _ = run(capsys, ["2m"], error=DeviceError("No NanoVNA found. Is it plugged in?"))
    assert "Restricted" not in err


# --- every sweep saves its readings; --compare FILE (multiband-and-compare.md, part B) --------------------

def good_40m(f0=7_153_000):
    command = b"scan 7000000 7300000 101 3"
    return fake_nano(command, reply_for(command, antenna(f0, 60_000)))


def test_every_band_sweep_saves_its_readings_beside_the_plots(capsys, tmp_path):
    from matchet.touchstone import read_s1p
    _, out, _, _ = run(capsys, ["40m", "--out", str(tmp_path / "plots")], good_40m())
    saved = list((tmp_path / "plots").glob("40m-*.s1p"))
    assert len(saved) == 1 and f"Readings: {saved[0]}" in out
    svg = next((tmp_path / "plots").glob("40m-*-swr.svg"))
    assert saved[0].name == svg.name.removesuffix("-swr.svg") + ".s1p"  # the same time stamp
    text = saved[0].read_text()
    assert text.startswith("! Matchet, 40m, swept ")
    points = read_s1p(text)
    assert len(points) == 101 and points[0][0] == 7_000_000


def reference_file(tmp_path, f0=7_051_000, name="before.s1p", **kwargs):
    from matchet.touchstone import write_s1p
    path = tmp_path / name
    path.write_text(write_s1p([(r.hz, r.s11) for r in antenna(f0, 60_000, **kwargs)], comment="test"))
    return path


def test_compare_puts_since_the_reference_first(capsys, tmp_path):
    path = reference_file(tmp_path)
    before = path.read_bytes()
    code, out, _, _ = run(capsys, ["40m", "--compare", str(path)], good_40m(7_150_000))
    assert code == 0
    assert out.startswith("Since the reference: the best match moved up 99 kHz (1.4%), from 7.051 to 7.150 MHz.")
    assert "40m: best match SWR 1.00 at 7.150 MHz" in out  # the usual report follows
    assert path.read_bytes() == before  # only read
    swr = next((tmp_path / "output").glob("40m-*-swr.svg")).read_text()
    smith = next((tmp_path / "output").glob("40m-*-smith.svg")).read_text()
    assert 'class="swr-before"' in swr and 'class="trace-before"' in smith


def written(path, content):
    path.write_bytes(content.encode() if isinstance(content, str) else content)
    return path


@pytest.mark.parametrize("make, words", [
    (lambda d: d / "gone.s1p", "Couldn't open gone.s1p"),
    (lambda d: (d / "folder.s1p").mkdir() or d / "folder.s1p", "Couldn't open folder.s1p"),
    (lambda d: written(d / "x.s1p", b"\xff\xfe\x00binary"), "isn't a text file"),
    (lambda d: written(d / "x.s1p", "# Hz S RI R 75\n7000000 0 0\n7100000 0 0\n"), "R 75 ohms"),
    (lambda d: written(d / "x.s1p", "# Hz S RI R 50\n7000000 nan 0\n7100000 0 0\n"), "not a number"),
    (lambda d: written(d / "x.txt", "# Hz S RI R 50\n"), "only .s1p"),
    (lambda d: reference_file(d, f0=14_150_000, start=14_000_000, stop=14_350_000), "doesn't overlap"),
])
def test_a_bad_reference_is_refused_before_connecting(capsys, tmp_path, make, words):
    code, _, err, opened = run(capsys, ["40m", "--compare", str(make(tmp_path))], good_40m())
    assert code == 2 and words in err and err.count("\n") == 1 and opened == []


def test_a_big_reference_is_refused_before_reading_it(capsys, tmp_path):
    from matchet.touchstone import MAX_BYTES
    path = tmp_path / "big.s1p"
    path.write_bytes(b"!" * (MAX_BYTES + 1))
    code, _, err, opened = run(capsys, ["40m", "--compare", str(path)], good_40m())
    assert code == 2 and "over 1 MB" in err and opened == []


def test_a_long_reference_name_is_cut_short(capsys, tmp_path):
    code, _, err, _ = run(capsys, ["40m", "--compare", str(tmp_path / ("x" * 200 + ".s1p"))], good_40m())
    assert code == 2 and "x" * 200 not in err and "..." in err


def test_compare_is_for_one_band(capsys, tmp_path):
    code, _, err, opened = run(capsys, ["40m", "20m", "--compare", str(reference_file(tmp_path))], good_40m())
    assert code == 2 and "--compare is for one band" in err and opened == []


def test_a_failed_sweep_with_compare_is_the_usual_error_and_no_comparison(capsys, tmp_path):
    from matchet.device import DeviceError
    path = reference_file(tmp_path)
    before = path.read_bytes()
    code, out, err, _ = run(capsys, ["40m", "--compare", str(path)], error=DeviceError("No NanoVNA found"))
    assert code == 2 and err == "matchet: No NanoVNA found\n" and "Since the reference" not in out
    assert path.read_bytes() == before
