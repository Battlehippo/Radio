"""What a stranger can read from one packet. Expected values are from MeshCore's docs/payloads.md and packet_format.md."""
import pytest

from made_up import packet
from mesh_privacy.packet import read_packet


@pytest.mark.parametrize("number, kind", [(0, "Request"), (1, "Response"), (2, "Private message"), (8, "Route reply")])
def test_private_packets_show_one_byte_tags_for_receiver_and_sender(number, kind):
    p = read_packet(packet(number, b"\xaa\xbb\x01\x02secret"))
    assert (p.kind, p.to_tag, p.from_tag) == (kind, 0xAA, 0xBB)


def test_a_login_shows_the_senders_whole_key():
    p = read_packet(packet(7, b"\xaa" + bytes(range(32)) + b"\x01\x02secret"))
    assert (p.kind, p.to_tag, p.sender_key) == ("Login or anonymous request", 0xAA, bytes(range(32)))


@pytest.mark.parametrize("number, kind", [(5, "Channel message"), (6, "Channel data")])
def test_channel_packets_show_the_channel_tag_and_no_sender(number, kind):
    p = read_packet(packet(number, b"\x11\x01\x02secret"))
    assert (p.kind, p.channel_tag, p.from_tag, p.sender_key) == (kind, 0x11, None, None)


def test_an_unknown_kind_is_named_as_such():
    assert read_packet(packet(13, b"x")).kind == "Unknown"


@pytest.mark.parametrize("route, path, tag_size, relays", [
    (1, b"", 1, 0),
    (1, b"\x01\x02", 1, 2),
    (0, b"\x01\x02\x03\x04\x05\x06", 3, 2),  # with region codes and 3-byte relay tags
    (2, b"", 1, 0),
    (2, b"\x01\x02", 1, None),  # a direct route lists the relays still to come, so the number so far is not known
    (3, b"\x01\x02", 2, None),
])
def test_relays_so_far(route, path, tag_size, relays):
    p = read_packet(packet(2, b"\xaa\xbb\x01\x02secret", route=route, path=path, tag_size=tag_size))
    assert (p.relays, p.to_tag, p.from_tag) == (relays, 0xAA, 0xBB)


@pytest.mark.parametrize("raw", [
    b"", b"\x09", b"\x09\x00",
    b"\x08\x01\x02",  # cut off inside the region codes
    b"\x09\x05\x01\x02",  # a path longer than the packet
    packet(2, b"\xaa\xbb\x01\x02x", version=1),  # a future format
    b"\x09\xc1" + bytes(20),  # 4-byte relay tags do not exist
    b"\x09\x7f" + bytes(200),  # 63 relays of 2 bytes: over the 64-byte limit
    packet(2, bytes(185)),  # the payload limit is 184
    packet(2, b"\xaa\xbb\x01"), packet(7, bytes(34)), packet(5, b"\x11\x01"),  # too short for their kind
])
def test_damaged_and_future_packets_are_not_read(raw):
    assert read_packet(raw) is None


def test_the_largest_allowed_packet_is_read():
    assert read_packet(packet(2, bytes(184), path=bytes(64), tag_size=2)).relays == 32
