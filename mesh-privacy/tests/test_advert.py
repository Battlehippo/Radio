"""Adverts: readable by anyone, and believed only when the signature is right."""
import random

import pytest

from made_up import PUBLIC_KEY, advert, packet
from mesh_privacy.packet import read_packet

# Signed with the Ed25519 library in MeshCore's own source (companion-v1.19.0, lib/ed25519), not the one tested here.
# Made up: seed 00 01 02 ... 1f, name "N0CALL test", a spot in the Pacific, time 1800000000.
SIGNED_BY_MESHCORE = bytes.fromhex(
    "110003a107bff3ce10be1d70dd18e74bc09967e4d6309ba50d5f1ddc8664125531b800d2496be6fcfebc77f2b36638142f54"
    "162e17c372e291a11b99b772a24605b121fb5fb77f8670636fe99d382697c85c9a29e1b9e903f1daa691ea149716a1d2f9df"
    "3b0f914e61bc0088f51cfa4e3043414c4c2074657374"
)


def test_an_advert_signed_by_meshcores_own_library_is_read_in_full():
    p = read_packet(SIGNED_BY_MESHCORE)
    assert p.kind == "Advert" and not p.bad_signature
    a = p.advert
    assert (a.key, a.sent, a.name, a.location) == (PUBLIC_KEY, 1_800_000_000, "N0CALL test", (12.345678, -98.765432))


def test_any_changed_bit_in_the_signed_part_means_no_advert_at_all():
    at = 2  # after the header and path length
    for bit in range(at * 8, len(SIGNED_BY_MESHCORE) * 8):
        raw = bytearray(SIGNED_BY_MESHCORE)
        raw[bit // 8] ^= 1 << bit % 8
        p = read_packet(bytes(raw))
        assert (p.advert, p.bad_signature) == (None, True), f"bit {bit}"


def test_relaying_does_not_break_the_signature():
    assert read_packet(advert(path=b"\x01\x02\x03")).advert.name == "N0CALL"


def test_no_location_shared():
    assert read_packet(advert(b"\x81N0CALL")).advert.location is None


def test_bytes_after_the_details_are_not_a_name_unless_the_advert_says_so():
    assert read_packet(advert(b"\x01N0CALL")).advert.name == ""


def test_extra_fields_before_the_name_are_skipped():
    a = read_packet(advert(b"\xf1" + bytes(8) + b"\x01\x02\x03\x04N0CALL")).advert
    assert (a.name, a.location) == ("N0CALL", (0.0, 0.0))


@pytest.mark.parametrize("lat, lon, location", [
    (90_000_000, -180_000_000, (90.0, -180.0)), (90_000_001, 0, None), (0, 180_000_001, None), (-90_000_001, 0, None)])
def test_a_place_that_cannot_exist_is_no_location(lat, lon, location):
    spot = lat.to_bytes(4, "little", signed=True) + lon.to_bytes(4, "little", signed=True)
    assert read_packet(advert(b"\x91" + spot + b"N0CALL")).advert.location == location


@pytest.mark.parametrize("details", [b"", b"\x01", b"\x91\x01\x02"])
def test_an_advert_with_missing_or_cut_off_details_still_shows_its_key(details):
    a = read_packet(advert(details)).advert
    assert (a.key, a.name, a.location) == (PUBLIC_KEY, "", None)


def test_only_the_32_bytes_meshcore_signs_are_read():
    assert read_packet(advert(b"\x81" + b"a" * 31 + b"unsigned")).advert.name == "a" * 31


@pytest.mark.parametrize("sent, shown", [
    ("N0\x1b[31mCALL", "N0\ufffd[31mCALL"),  # terminal color code
    ("N0\u202eCALL", "N0\ufffdCALL"),  # reverses the text after it
    ("N0\u2028CALL\n", "N0\ufffdCALL\ufffd"),  # fake line breaks
    ("N0CALL\0hidden", "N0CALL"),
])
def test_control_characters_in_names_never_get_through(sent, shown):
    assert read_packet(advert(b"\x81" + sent.encode())).advert.name == shown


def test_a_name_that_is_not_valid_text_is_still_read():
    assert read_packet(advert(b"\x81N0\xff\xfe")).advert.name == "N0\ufffd\ufffd"


def test_an_advert_too_short_for_its_signature_is_damaged():
    assert read_packet(packet(4, bytes(99))) is None


def test_random_and_cut_off_packets_never_crash_and_never_become_an_advert():
    rng = random.Random(1)
    for n in range(len(SIGNED_BY_MESHCORE)):
        p = read_packet(SIGNED_BY_MESHCORE[:n])
        assert p is None or p.advert is None, f"{n} bytes"
    for n in range(20_000):
        p = read_packet(rng.randbytes(n % 300))
        assert p is None or p.advert is None
