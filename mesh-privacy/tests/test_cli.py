"""The command: your list of nodes, choosing the listener, and clear errors."""
import json
import sys
from types import SimpleNamespace

import pytest

from made_up import PUBLIC_KEY
from mesh_privacy import cli
from mesh_privacy.node import LinkLost
from test_findings import advert, end, start

KEY = PUBLIC_KEY.hex()


@pytest.fixture
def run(tmp_path, capsys):
    def run(*args):
        code = cli.main(["--folder", str(tmp_path / "data"), *args])
        out = capsys.readouterr()
        return code, out.out, out.err
    return run


def test_a_node_is_added_once_and_listed(run):
    assert run("mine", KEY)[0] == 0
    run("mine", KEY.upper())
    assert run("mine") == (0, KEY + "\n", "")


@pytest.mark.parametrize("key", ["", "a1b2", KEY + "00", KEY[:-1] + "g", KEY[:-1] + "٣", "../" + KEY])
def test_anything_but_a_full_key_is_refused(run, key):
    code, _, err = run("mine", key)
    assert code == 2 and "64" in err
    assert run("mine")[1] == "No nodes yet. Add one with its public key: mesh-privacy mine KEY\n"


@pytest.mark.parametrize("key, says", [(KEY[:37], "this has 37 characters, so part of it is missing"),
                                       (KEY + "00", "this has 66 characters, so there is something extra"),
                                       (KEY[:-1] + "g", "this has other characters in it")])
def test_a_refused_key_says_what_is_wrong_with_it(run, key, says):
    assert says in run("mine", key)[2]


def test_a_damaged_list_is_an_error_not_a_guess(run, tmp_path):
    run("mine", KEY)
    (tmp_path / "data" / "my-nodes.txt").write_text(KEY + "\noops\n")
    code, _, err = run("mine")
    assert code == 2 and "line 2" in err


def devices(*names):
    return [(SimpleNamespace(number=n), name) for n, name in enumerate(names)]


def test_you_always_choose_the_listener_even_when_there_is_one(capsys):
    answers = iter(["", "0", "3", "x", "1"])
    chosen = cli.choose(devices("MeshCore-N0CALL", "Other\x1b[2J"), ask=lambda _: next(answers))
    assert chosen.number == 0
    assert "\x1b" not in capsys.readouterr().out


@pytest.mark.parametrize("answer", ["q", EOFError])
def test_choosing_none(answer):
    def ask(_):
        if answer is EOFError:
            raise EOFError
        return answer
    assert cli.choose(devices("MeshCore-N0CALL"), ask=ask) is None


@pytest.mark.parametrize("found, says", [([], "No MeshCore node found"), (OSError("Bluetooth is off"), "Bluetooth is off")])
def test_nothing_to_connect_to_is_a_clear_error(run, monkeypatch, found, says):
    async def scan():
        if isinstance(found, Exception):
            raise found
        return found
    monkeypatch.setattr(cli, "scan", scan)
    code, _, err = run("record")
    assert code == 2 and says in err and "Traceback" not in err


def test_a_node_that_does_not_answer_is_a_clear_error(run, monkeypatch):
    async def scan():
        return devices("MeshCore-N0CALL")

    async def record(*_, **__):
        raise LinkLost("the node did not answer")
    monkeypatch.setattr(cli, "scan", scan)
    monkeypatch.setattr(cli, "choose", lambda found: found[0][0])
    monkeypatch.setattr(cli, "record", record)
    code, _, err = run("record")
    assert code == 2 and "did not answer" in err


@pytest.mark.parametrize("minutes", ["0", "-1", "nan", "inf", "x"])
def test_impossible_lengths_are_refused(run, minutes):
    with pytest.raises(SystemExit) as stopped:
        run("record", "--minutes", minutes)
    assert stopped.value.code == 2


@pytest.mark.parametrize("line, says", [
    ({"t": 0, "kind": "Advert", "certain": True, "from": KEY, "name": "N0CALL", "location": None, "sent": 0, "relays": 0, "again": False},
     f'Advert from your node {KEY[:8]}: name "N0CALL", no location'),
    ({"t": 0, "kind": "Advert", "certain": True, "from": KEY, "name": "N0CALL", "location": [1, 2], "sent": 0, "relays": 2, "again": True},
     f'Advert from your node {KEY[:8]}: name "N0CALL", LOCATION SHARED (relayed copy)'),
    ({"t": 0, "kind": "Private message", "certain": False, "from": KEY, "to": "other 1", "relays": 0, "again": False},
     f"Private message, possibly from your node {KEY[:8]} to other 1"),
    ({"t": 0, "gap": "start"}, "Connection lost. Trying again until it is back; nothing is recorded meanwhile."),
])
def test_what_is_shown_while_recording(line, says):
    assert cli.describe(line) == says


def recording(folder, name="2027-01-01-120000", lines=(start(), advert(), end())):
    (folder / "recordings").mkdir(parents=True, exist_ok=True)
    path = folder / "recordings" / f"{name}.jsonl"
    path.write_text("\n".join(json.dumps(x) for x in lines))
    return path


@pytest.fixture
def opened(monkeypatch):
    pages = []
    monkeypatch.setattr(cli.webbrowser, "open", pages.append)
    return pages


def test_report_uses_the_newest_recording_and_opens_the_page(run, tmp_path, opened):
    recording(tmp_path / "data", "2027-01-01-110000", [start(), advert(name="Older"), end()])
    recording(tmp_path / "data")
    code, out, _ = run("report")
    path = tmp_path / "data" / "reports" / "2027-01-01-120000.html"
    assert (code, opened) == (0, [path.as_uri()]) and str(path) in out
    assert "N0CALL" in path.read_text() and "Older" not in path.read_text()


def test_report_on_a_chosen_recording_can_be_made_again(run, tmp_path, opened):
    path = recording(tmp_path)
    assert [run("report", str(path))[0] for _ in range(2)] == [0, 0]


@pytest.mark.skipif(sys.platform == "win32", reason="Windows has no such permissions")
def test_only_your_account_can_read_a_report(run, tmp_path, opened):
    recording(tmp_path / "data")
    run("report")
    assert [(p.stat().st_mode & 0o777) for p in (tmp_path / "data" / "reports", *(tmp_path / "data" / "reports").iterdir())] == [0o700, 0o600]


def test_nothing_to_report_on_is_a_clear_error(run, tmp_path, opened):
    assert "No recordings yet" in run("report")[2]
    bad = tmp_path / "bad.jsonl"
    bad.write_bytes(b"\xff\xfe")
    for path in (bad, tmp_path / "missing.jsonl"):
        code, _, err = run("report", str(path))
        assert code == 2 and path.name in err and "Traceback" not in err
    assert opened == []
