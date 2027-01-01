"""What is kept of each packet: facts about your own nodes, and only a count of everyone else's."""
import json

from made_up import PUBLIC_KEY, advert, packet
from mesh_privacy.keep import Keeper

MINE = PUBLIC_KEY.hex()
TAG = PUBLIC_KEY[0]
OTHER_KEY = bytes([TAG ^ 1]) + bytes(range(1, 32))


def test_your_advert_is_kept_in_full():
    spot = (12_345_678).to_bytes(4, "little") + (-98_765_432).to_bytes(4, "little", signed=True)
    kept = Keeper([PUBLIC_KEY]).take(advert(b"\x91" + spot + b"N0CALL", path=b"\x05"), 1000)
    assert kept == {"t": 1000, "kind": "Advert", "certain": True, "from": MINE, "name": "N0CALL",
                    "location": [12.345678, -98.765432], "sent": 1_800_000_000, "relays": 1, "again": False}


def test_someone_elses_advert_is_only_counted():
    k = Keeper([OTHER_KEY])
    assert k.take(advert(), 1000) is None
    assert k.others == {"Advert": 1}


def test_a_forged_advert_with_your_key_is_not_yours():
    forged = bytearray(advert())
    forged[-1] ^= 1
    k = Keeper([PUBLIC_KEY])
    assert k.take(bytes(forged), 1000) is None
    assert (k.others, k.bad_signatures) == ({}, 1)


def test_a_message_that_matches_by_tag_is_never_certain():
    kept = Keeper([PUBLIC_KEY]).take(packet(2, bytes([0xAA, TAG]) + b"\x01\x02x"), 1000)
    assert kept == {"t": 1000, "kind": "Private message", "certain": False, "from": MINE, "to": "other 1",
                    "relays": 0, "again": False}


def test_people_you_talk_to_are_numbered_and_their_tags_are_not_kept():
    k = Keeper([PUBLIC_KEY])
    to = [k.take(packet(2, bytes([tag, TAG, 1, 2, n])), 0)["to"] for n, tag in enumerate([0xAA, 0xBB, 0xAA])]
    assert to == ["other 1", "other 2", "other 1"]
    assert k.take(packet(2, bytes([TAG, 0xBB, 1, 2, 9])), 0)["from"] == "other 2"


def test_a_message_between_strangers_is_only_counted():
    k = Keeper([PUBLIC_KEY])
    assert k.take(packet(2, bytes([TAG ^ 1, TAG ^ 2, 1, 2])), 0) is None
    assert k.others == {"Private message": 1}


def test_a_login_with_your_key_is_certain_and_one_to_your_node_is_not():
    k = Keeper([PUBLIC_KEY])
    mine = k.take(packet(7, b"\xaa" + PUBLIC_KEY + b"\x01\x02x"), 0)
    assert (mine["certain"], mine["from"], mine["to"]) == (True, MINE, "other 1")
    theirs = k.take(packet(7, bytes([TAG]) + OTHER_KEY + b"\x01\x02x"), 0)
    assert (theirs["certain"], theirs["from"], theirs["to"]) == (False, "someone else", MINE)


def test_a_relayed_copy_is_marked_and_strangers_are_counted_once():
    k = Keeper([PUBLIC_KEY])
    assert [k.take(advert(path=p), 0)["again"] for p in (b"", b"\x01", b"\x01\x02")] == [False, True, True]
    for path in (b"", b"\x01"):
        k.take(packet(5, b"\x11\x01\x02x", path=path), 0)
    assert k.others == {"Channel message": 1}


def test_unreadable_packets_are_counted():
    k = Keeper([PUBLIC_KEY])
    assert k.take(b"\xff\xff", 0) is None
    assert k.unreadable == 1


def test_nothing_about_strangers_is_in_what_is_kept():
    k = Keeper([PUBLIC_KEY])
    kept = [k.take(raw, 0) for raw in (
        packet(7, bytes([TAG]) + OTHER_KEY + b"\x01\x02x"), packet(2, bytes([TAG, 0xEE]) + b"\x01\x02secret"),
        packet(3, b"\x01\x02\x03\x04"), packet(5, b"\x77\x01\x02secret", path=b"\xcd"))]
    text = json.dumps([kept, k.others])
    for private in (OTHER_KEY.hex(), "secret", b"secret".hex(), "238", "119", "205"):  # the last three: tags ee, 77, cd
        assert private not in text
