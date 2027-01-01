# mesh-privacy

Shows what a stranger with a cheap radio can learn about **your own** MeshCore nodes, and what to change. One of your nodes listens while you use the other.

**Status:** early. The packet reader works and is tested; there is no command to run yet. A trial on 2027-01-01 showed that a Wio Tracker L1 Pro (MeshCore v1.19.0) passes on what a second node sends. The plan, with what can and can't be proved, is in [docs/plan.md](docs/plan.md).

## Setup

Python 3.12 or newer.

```
cd ~/git/Radio/mesh-privacy
python3 -m venv .venv
.venv/bin/python -m pip install pip==26.3.1   # venv starts with the pip Python shipped with; pip-audit flags old ones
.venv/bin/pip install -r requirements-dev.txt
```

## Running tests

```
.venv/bin/pytest
```

The same command runs in GitHub Actions on every push that touches this folder (`.github/workflows/mesh-privacy-tests.yml`, Python 3.12 and 3.15), followed by `pip-audit` (known-vulnerable dependencies). Gitleaks scans the whole repo for committed secrets.

Tests use made-up packets only: no radio, no Bluetooth, nothing transmits. One advert was signed with the Ed25519 library from MeshCore's own source, so the signature check isn't only tested against itself.

## Design notes

- `read_packet(bytes)` in `src/mesh_privacy/packet.py` returns what is readable in one packet, or `None` if it is damaged or in a format not known yet. It doesn't decrypt anything.
- **An advert is believed only if its signature is right.** Otherwise there is no `advert` at all, only `bad_signature`, so nothing later can mistake a forged one for yours.
- **A 1-byte tag is never proof.** Messages name their sender and receiver by the first byte of a key, which about 1 node in 256 shares.
- Formats come from MeshCore's `companion-v1.19.0` source (`docs/packet_format.md`, `docs/payloads.md`, `src/Packet.cpp`, `src/helpers/AdvertDataHelpers.cpp`).
- Dependency: `cryptography`, for Ed25519 signatures. Python's standard library has none.

Acceptance criteria and the threat model are in [docs/plan.md](docs/plan.md).

## Security notes

- Packets come from strangers. Lengths are checked before reading, and control characters in names become `U+FFFD` (visible).
- Recordings show who was near you and when. Keep them out of this public repo: `data/` is gitignored.
- No secrets and no network access.
