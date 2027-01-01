# mesh-privacy

Shows what a stranger with a cheap radio can learn about **your own** MeshCore nodes, and what to change. One of your nodes listens while you use the other.

**Status:** early. `record` and `report` work; message tracing is next. Tried on 2027-01-01 on a Mac, with a Wio Tracker L1 Pro (MeshCore v1.19.0) listening to a Heltec V4. The plan, with what can and can't be proved, is in [docs/plan.md](docs/plan.md).

## Setup

Python 3.12 or newer.

```
cd ~/git/Radio/mesh-privacy
python3 -m venv .venv
.venv/bin/python -m pip install pip==26.3.1   # venv starts with the pip Python shipped with; pip-audit flags old ones
.venv/bin/pip install -r requirements-dev.txt
```

## Usage

1. Add the node you want to check, by its full public key (64 hex digits, from the MeshCore app). Add only nodes that are yours.
2. Disconnect the listening node from the phone app; it talks to one app at a time.
3. Record, and use the other node as you normally would. Ctrl+C stops.
4. `report` opens a page about the newest recording, or the one you name: what a stranger could learn, how sure that is, and what you can do.

```
.venv/bin/mesh-privacy mine YOUR_NODES_PUBLIC_KEY
.venv/bin/mesh-privacy record --minutes 10
.venv/bin/mesh-privacy report
```

The first time, macOS may ask to let your terminal use Bluetooth, and for the code on the node's screen.

Your list, recordings and reports are in `~/.mesh-privacy`, readable only by your account (on Windows, by whoever can read your user folder). They are not encrypted. To delete a recording, delete its file.

What is saved: facts about your nodes (name, location, times, whether a match is certain). Everyone else is only a total for each kind of packet, or "other 1", "other 2" when a message may involve you. Their names, keys, tags, places and messages are not saved.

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
- **The node is asked two fixed questions only** (`QUESTIONS` in `node.py`): its own key and radio settings, and its packet counters. Neither makes it transmit or change anything. Its firmware version is never asked for, because that answer also holds its Bluetooth PIN.
- **Strangers stop at `keep.py`.** Nothing after it sees their packets, so nothing later can save or show them.
- **The report never sounds surer than the evidence.** A match by 1-byte tag is "possible", however often it happens, and what didn't come up is "not seen", never "private". The page has no scripts, loads nothing and shows no keys; it does show your node's name, and its position if it shares one.
- **Silence is not proof.** The recording says when the connection was lost, and how many packets the node heard but didn't pass on (it can't pass on packets over 173 bytes).
- Dependencies: `bleak`, for Bluetooth, and `cryptography`, for Ed25519 signatures. Python's standard library has none.

Acceptance criteria and the threat model are in [docs/plan.md](docs/plan.md).

## Security notes

- Packets come from strangers. Lengths are checked before reading, and control characters in names become `U+FFFD` (visible).
- Recordings show who was near you and when. Keep them out of this public repo: `data/` is gitignored.
- No secrets and no network access.
- No real node's key belongs in this public repo: `tests/test_no_keys.py` fails if one appears. The only key here is made up.
