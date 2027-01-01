"""Reads one MeshCore packet the way a stranger would: only what is not encrypted.

Formats: MeshCore companion-v1.19.0, docs/packet_format.md, docs/payloads.md and src/Packet.cpp.
"""
import hashlib
import unicodedata
from dataclasses import dataclass

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

KINDS = {
    0: "Request", 1: "Response", 2: "Private message", 3: "Receipt", 4: "Advert", 5: "Channel message", 6: "Channel data",
    7: "Login or anonymous request", 8: "Route reply", 9: "Route trace", 10: "Multipart", 11: "Control", 15: "Custom data",
}
MAX_PATH, MAX_PAYLOAD = 64, 184
SIGNED_DETAILS = 32  # MeshCore signs and reads no more of an advert's details than this


@dataclass(frozen=True)
class Advert:
    """Only ever made from an advert whose signature is right."""
    key: bytes
    sent: int  # Unix time by the sender's clock
    name: str
    location: tuple[float, float] | None  # latitude, longitude


@dataclass(frozen=True)
class Packet:
    kind: str
    relays: int | None  # how many nodes passed it on so far; None when the packet doesn't say
    id: bytes  # the same for every relayed copy
    # First bytes of public keys: about 1 node in 256 shares each, so a match is never proof.
    to_tag: int | None = None
    from_tag: int | None = None
    channel_tag: int | None = None
    sender_key: bytes | None = None  # not signed: shows that the key was used, not by whom
    advert: Advert | None = None
    bad_signature: bool = False  # an advert that someone forged or the radio damaged: nothing in it is passed on


def read_packet(raw: bytes) -> Packet | None:
    """None when the packet is damaged, cut off or in a future format."""
    if not raw or raw[0] >> 6:  # the top bits are the format's version
        return None
    route, number = raw[0] & 3, raw[0] >> 2 & 15
    at = 5 if route in (0, 3) else 1  # region codes come first
    if len(raw) <= at:
        return None
    tag_size, count = (raw[at] >> 6) + 1, raw[at] & 63
    payload = raw[at + 1 + tag_size * count:]
    if tag_size == 4 or tag_size * count > MAX_PATH or not 0 < len(payload) <= MAX_PAYLOAD:
        return None
    # A flooded packet collects its relays; a direct one lists those still to come.
    seen = {"kind": KINDS.get(number, "Unknown"), "relays": count if route < 2 or count == 0 else None,
            "id": hashlib.sha256(bytes([number]) + payload).digest()[:8]}
    if number in (0, 1, 2, 8):
        return Packet(**seen, to_tag=payload[0], from_tag=payload[1]) if len(payload) >= 4 else None
    if number in (5, 6):
        return Packet(**seen, channel_tag=payload[0]) if len(payload) >= 3 else None
    if number == 7:
        return Packet(**seen, to_tag=payload[0], sender_key=payload[1:33]) if len(payload) >= 35 else None
    if number == 4:
        if len(payload) < 100:
            return None
        advert = _read_advert(payload)
        return Packet(**seen, advert=advert, bad_signature=advert is None)
    return Packet(**seen)


def _read_advert(payload: bytes) -> Advert | None:
    key, sent, signature, details = payload[:32], payload[32:36], payload[36:100], payload[100:100 + SIGNED_DETAILS]
    try:
        Ed25519PublicKey.from_public_bytes(key).verify(signature, key + sent + details)
    except (InvalidSignature, ValueError):
        return None
    flags = details[0] if details else 0
    name_at = 1 + (8 if flags & 0x10 else 0) + (2 if flags & 0x20 else 0) + (2 if flags & 0x40 else 0)
    complete = len(details) >= name_at
    return Advert(
        key=key, sent=int.from_bytes(sent, "little"),
        name=_clean(details[name_at:]) if complete and flags & 0x80 else "",
        location=_place(details[1:9]) if complete and flags & 0x10 else None,
    )


def _place(spot: bytes) -> tuple[float, float] | None:
    lat, lon = (int.from_bytes(spot[i:i + 4], "little", signed=True) / 1_000_000 for i in (0, 4))
    return (lat, lon) if abs(lat) <= 90 and abs(lon) <= 180 else None


def _clean(name: bytes) -> str:
    """Strangers choose names: characters that could rewrite a terminal or page become a visible mark."""
    text = name.split(b"\0")[0].decode("utf-8", "replace")
    return "".join("\ufffd" if unicodedata.category(c)[0] == "C" or unicodedata.category(c) in ("Zl", "Zp") else c for c in text)
