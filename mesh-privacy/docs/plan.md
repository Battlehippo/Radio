# mesh-privacy: plan

Status: 2027-01-01, steps 1 to 4 of "Order of work" are done.

Shows what a stranger with a cheap radio can learn about **your own** MeshCore nodes, and what to change.
Later it also answers "why didn't my message arrive?" from the same recording.

Project type: IoT, so secure first and tested a close second.

## How it works

1. The **listener** (Wio Tracker L1 Pro) is connected to the computer over Bluetooth. Its firmware already passes on
   the packets it hears, with their signal strength.
2. The **subject** (Heltec V4) is used normally from the phone.
3. The app reads the recording as a stranger would, and reports only on nodes marked as yours.

Then swap them. A node doesn't hear its own transmissions, only relays of them, so checking one node takes two.

## What it can and can't prove

Facts are from MeshCore's `companion-v1.19.0` source and docs, read 2027-01-01. The listener runs v1.19 (reported by the
user). The packet and advert formats, the listening feature and the four read-only questions work as in v1.17.1.

| Check | What is on the air | How sure the app can be |
|---|---|---|
| Name and full public key | Sent readable in every advert | Certain, once the advert's signature is verified |
| Location | Readable in the advert if sharing is on, to 6 decimals (about 0.1 m; GPS itself is less exact) | Certain |
| Who you message | Text is encrypted, but 1-byte tags for sender and receiver are not | **Only "possibly you":** about 1 node in 256 shares a tag |
| When you are active | The time of each packet | Certain for adverts, "possibly you" for the rest |
| Logging in to a repeater or room | That request carries the sender's full public key | Certain that the key was used; the login request is not signed |
| Default "Public" channel | Encrypted with a key printed in the source, so anyone can read it | Certain that it is readable. Sender names there are unverified text |
| Route | Relays add their own tags to flooded packets | Shows relays, not positions |

Can't be shown:

- **That you are safe.** Nothing heard means "not seen in this recording", never "private".
- **Packets over 173 bytes.** The listener's firmware doesn't pass them to the app. The report says so.
- **Anything out of the listener's range,** or sent with other radio settings.

Key strength is left out: a public key doesn't show whether it was generated badly. Comparing against a list of known
bad keys would need a trustworthy list, which I have not found for MeshCore.

## Version 1

A command that records, then writes a report. A window comes after the findings prove useful.

- `record`: listen until stopped.
- `report`: findings for your nodes, each with the evidence, how sure it is, and the setting to change.
- ~~`delete`: remove recordings.~~ Left out: deleting the file does the same.

Your nodes are added by full public key. The listener tells the app its own key; the other one is entered once.

**Done when:**

1. A Heltec advert with location off is reported as "name visible, location not shared". With a made-up location, the
   report shows it. The user changes that setting on the phone and puts it back; the app changes nothing.
2. A packet that only matches by 1-byte tag is never reported as certainly yours.
3. An advert with a bad signature is never counted as yours.
4. Other people's nodes appear only as a count. Their names, keys, locations and messages are not in the report or the
   recording.
5. Damaged, cut-off, oversized and random packets never crash it and never become findings.
6. Bluetooth loss is reported, with the time, and the report shows the gap. So does a recording with no packets.
7. It works with no internet connection and never makes one.

## Rules for radio

- **The app never asks a node to transmit** and never changes a node's settings or firmware. It can send only a fixed
  list of read-only questions, and a test fails if anything else is added. This matters more since v1.19: a connected
  app can also run typed commands that change settings or turn the node off (command 66). The app must never send it.
- The nodes still transmit on their own (relaying, and what you send from the phone). The computer's Bluetooth
  transmits too, as it does for any Bluetooth device.
- Assumed: both nodes run as unlicensed **Part 15** devices at 915 MHz, where encryption is allowed. Under Part 97 it
  is not (47 CFR 97.113(a)(4)).
- Automated tests use made-up packets and a pretend radio, so they never transmit.

## Threat model

| Risk | Answer |
|---|---|
| The tool is used to track other people | Reports only on keys you add. Strangers' packets are reduced to a count before anything is saved. **Limit:** it can't prove a key is yours, and the code is open |
| A stolen recording reveals your routine | Kept in a private folder on this computer, readable only by your account, with a delete command. Not encrypted in version 1 |
| A recording is committed to this **public** repo | Stored outside the repo by default, and `data/` is gitignored |
| A hostile packet or node name attacks the app | Lengths checked before reading; names cleaned of control characters and escaped in the report |
| Someone fakes your node | Signature check. A replayed real advert still passes, so an old timestamp is flagged |
| The listener's Bluetooth PIN leaks | The node sends its PIN along with its firmware version, so the app never asks for the version |
| The app connects to the wrong device | You pick it; it is never automatic. Since v1.19 the Bluetooth name can be changed, so it is not proof |

## Tools

- **Python 3.12+ and pytest,** like the other Radio projects. TypeScript could reuse the Wavesift code directly, but it
  would need Electron, and that code is small enough to port along with its tests.
- **bleak 3.1.0** (Bluetooth) and **cryptography 51.0.1** (signatures); checked on PyPI 2027-01-01.
- CI as in the other folders: tests, `pip-audit`, gitleaks.

## Order of work

1. **Trial:** both nodes, a few minutes. Does the Wio pass on the Heltec's adverts and messages? Stop here if not.
   **Passed 2027-01-01** over Bluetooth, Wio on v1.19.0: in 90 seconds it passed on one advert and one channel message,
   matching what was sent from the Heltec. The Wio's sent counter stayed at 0.
2. ~~Packet reader and signature check, tested with made-up packets.~~ Done 2027-01-01 (`packet.py`).
3. ~~Recording, with strangers removed before saving.~~ Done 2027-01-01 (`keep.py`, `node.py`, `record.py`, `cli.py`).
   Tried with the Wio listening and the Heltec sending: the advert was certain, a private message and the automatic
   route reply after it were "possibly yours".
4. ~~Findings and the report.~~ Done 2027-01-01 (`findings.py`, `page.py`).
5. Message tracing: sent, relayed, acknowledged, or "last heard here, unknown after that".
6. Meshtastic, using the two WisMesh Tags. It is a different protocol, so it gets its own table like the one above.

## Open questions

1. Is a command plus a report page fine for version 1, or is a window needed from the start?
2. Are both nodes used as unlicensed Part 15 devices?
