"""A whole recording, from a pretend node to the saved file."""
import asyncio
import json
import os
import stat
import sys

import pytest

from made_up import PUBLIC_KEY, advert, packet
from mesh_privacy.node import LinkLost, Node
from mesh_privacy.record import record
from pretend_node import LISTENER_KEY, PIN, PretendClient


def recorded(tmp_path, play, mine=(PUBLIC_KEY,), make=PretendClient):
    """Runs play(clients, stop) during a recording. Returns the saved lines."""
    async def run():
        clients, stop, ticks = [], asyncio.Event(), iter(range(1000, 10**6))

        def client(*a, **k):
            clients.append(make(*a, **k))
            return clients[-1]
        going = asyncio.ensure_future(record(lambda: Node("device", client=client, patience=0.05), list(mine), tmp_path, stop,
                                             say=lambda _: None, clock=lambda: next(ticks), retry_after=0.001))
        await asyncio.sleep(0.02)
        try:
            await play(clients, stop)
        finally:
            stop.set()
        return await asyncio.wait_for(going, 2)
    path = asyncio.run(run())
    return path, [json.loads(line) for line in path.read_text().splitlines()]


def test_a_recording_says_who_listened_what_was_heard_and_how_it_ended(tmp_path):
    async def play(clients, stop):
        clients[0].hear(advert())
        clients[0].hear(packet(5, b"\x11\x01\x02x"))
        clients[0].hear(b"\xff\xff")
        clients[0].received += 2  # heard, but too long for the node to pass on
        await asyncio.sleep(0.01)
    _, (start, heard, end) = recorded(tmp_path, play)
    assert start == {"t": 1000, "format": 1, "listener": LISTENER_KEY.hex(), "firmware": "v1.19.0",
                     "radio": "910.525 MHz, 62.5 kHz, SF7, CR5", "mine": sorted([PUBLIC_KEY.hex(), LISTENER_KEY.hex()])}
    assert (heard["kind"], heard["name"]) == ("Advert", "N0CALL")
    assert end == {"t": end["t"], "end": True, "others": {"Channel message": 1}, "bad_signatures": 0, "unreadable": 1, "not_passed_on": 2}


def test_a_lost_connection_is_a_gap_and_recording_goes_on(tmp_path):
    async def play(clients, stop):
        clients[0].hear(advert())
        clients[0].drop()
        await asyncio.sleep(0.05)
        clients[-1].received = 4  # the node went on counting: two of these came during the gap
        clients[-1].hear(advert(b"\x81again"))
        await asyncio.sleep(0.01)
    _, lines = recorded(tmp_path, play)
    assert [x.get("gap") or x.get("name") for x in lines[1:-1]] == ["N0CALL", "start", "end", "again"]
    assert lines[-1]["not_passed_on"] == 3


def test_stopping_while_the_node_is_out_of_range_still_ends_the_file(tmp_path):
    async def play(clients, stop):
        PretendClient.connect, real = unreachable, PretendClient.connect
        try:
            clients[0].drop()
            await asyncio.sleep(0.02)
            stop.set()
            await asyncio.sleep(0.02)
        finally:
            PretendClient.connect = real

    async def unreachable(self):
        raise OSError("out of range")
    _, lines = recorded(tmp_path, play)
    assert [x.get("gap") for x in lines[1:-1]] == ["start"]
    assert (lines[-1]["end"], lines[-1]["not_passed_on"]) == (True, None)


def test_a_node_that_restarted_lost_its_count(tmp_path):
    async def play(clients, stop):
        clients[0].hear(advert())
        await asyncio.sleep(0.01)
        clients[0].received = 0
    assert recorded(tmp_path, play)[1][-1]["not_passed_on"] is None


@pytest.mark.parametrize("busy_at", [1, 2])  # the count is asked for when starting (1) and stopping (2)
def test_a_packet_that_arrives_just_before_the_count_does_not_upset_it(tmp_path, busy_at):
    class Busy(PretendClient):
        async def write_gatt_char(self, to, data, response):
            if data[0] == 56 and sum(q[0] == 56 for q in self.sent) == busy_at - 1:
                self.hear(packet(5, b"\x11\x01\x02x"))
            await super().write_gatt_char(to, data, response)
    assert recorded(tmp_path, lambda *_: asyncio.sleep(0.01), make=Busy)[1][-1]["not_passed_on"] == 0


def test_no_connection_at_all_makes_no_file(tmp_path):
    class Silent(PretendClient):
        def __init__(self, *a, **k):
            super().__init__(*a, **k)
            self.answers = False
    with pytest.raises(LinkLost):
        recorded(tmp_path, lambda *_: asyncio.sleep(0.1), make=Silent)
    assert list(tmp_path.iterdir()) == []


def test_the_node_is_let_go_when_recording_stops(tmp_path):
    made = []

    async def play(clients, stop):
        made.extend(clients)
        assert clients[0].is_connected
    recorded(tmp_path, play)
    assert not made[0].is_connected


def test_the_listening_node_is_yours_too(tmp_path):
    async def play(clients, stop):
        clients[0].hear(packet(2, bytes([LISTENER_KEY[0], 0xBB]) + b"\x01\x02x"))
        await asyncio.sleep(0.01)
    assert recorded(tmp_path, play, mine=())[1][1]["to"] == LISTENER_KEY.hex()


def test_an_earlier_recording_is_never_written_over(tmp_path, monkeypatch):
    monkeypatch.setattr("mesh_privacy.record.time.strftime", lambda _: "same.jsonl")
    (tmp_path / "same.jsonl").write_text("earlier")
    with pytest.raises(FileExistsError):
        recorded(tmp_path, lambda *_: asyncio.sleep(0))
    assert (tmp_path / "same.jsonl").read_text() == "earlier"


@pytest.mark.skipif(sys.platform == "win32", reason="Windows has no such permissions")
def test_only_your_account_can_read_a_recording(tmp_path):
    folder = tmp_path / "new"
    path, _ = recorded(folder, lambda *_: asyncio.sleep(0))
    assert [stat.S_IMODE(os.stat(p).st_mode) for p in (folder, path)] == [0o700, 0o600]


def test_neither_the_pin_nor_strangers_are_in_the_file(tmp_path):
    async def play(clients, stop):
        clients[0].hear(advert())
        clients[0].hear(packet(2, b"\xaa\xbb\x01\x02secret"))
        await asyncio.sleep(0.01)
    path, lines = recorded(tmp_path, play, mine=())
    text = path.read_text()
    assert lines[-1]["others"] == {"Advert": 1, "Private message": 1}
    for private in (str(PIN), "N0CALL", PUBLIC_KEY.hex(), "secret"):
        assert private not in text
