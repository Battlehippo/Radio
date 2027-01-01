"""Made-up MeshCore packets. No real node, name or place."""
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

PRIVATE_KEY = Ed25519PrivateKey.from_private_bytes(bytes(range(32)))
PUBLIC_KEY = PRIVATE_KEY.public_key().public_bytes_raw()


def packet(kind, payload, *, route=1, path=b"", tag_size=1, version=0):
    region = b"\x01\x02\x03\x04" if route in (0, 3) else b""
    length = (tag_size - 1) << 6 | len(path) // tag_size
    return bytes([version << 6 | kind << 2 | route]) + region + bytes([length]) + path + payload


def advert(details=b"\x81N0CALL", *, sent=1_800_000_000, **how):
    signed = PUBLIC_KEY + sent.to_bytes(4, "little")
    # MeshCore signs and reads at most 32 bytes of details.
    return packet(4, signed + PRIVATE_KEY.sign(signed + details[:32]) + details, **how)
