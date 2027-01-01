# Mesh Checkup

A security app for **your own** mesh nodes: what strangers can learn about them, whether they are set up safely, and what is unusual on the mesh. MeshCore first. It only listens: it never asks a node to transmit and never changes one.

**Status:** just started. Reading packets, recording and the findings work, tested with a pretend node. The Bluetooth connection and the window come next, so there is no app to open yet. Until there is, [mesh-privacy](../mesh-privacy/) does the privacy check from the command line.

## Setup

- [Rust](https://rustup.rs): `rust-toolchain.toml` picks the exact version.
- For the checks: `cargo install cargo-audit --version 0.23.0 --locked`, and [gitleaks](https://github.com/gitleaks/gitleaks).

## Running the checks

```
./check.sh
```

Formatting, a strict linter, the tests, known-vulnerable dependencies (this one downloads the public list) and secrets. It runs on your computer; there is no GitHub Actions workflow for this project. For the tests alone: `cargo test`.

Tests use made-up packets only, so nothing transmits. They include random packets (proptest) and an advert signed with the Ed25519 library from MeshCore's own source.

## Design notes

- **Rust for everything that touches radio data.** Packets come from strangers, and Rust rules out the memory bugs that a malformed one could trigger. Unsafe code is forbidden, and so is anything that could stop the app on a short or odd packet (`[workspace.lints]` in `Cargo.toml`). The window will be TypeScript in Tauri.
- **`core/` has no window, Bluetooth or files,** so its tests run in a second. `listen/` talks to the node and writes the recording.
- **Room for Meshtastic.** Only `core/src/meshcore/` and `listen/src/node.rs` know MeshCore's formats.
- **Same recording format as mesh-privacy,** so its recordings can be read here too.
- **A lost connection is a gap, not the end.** The app keeps trying to reconnect, and the report says how long nothing was recorded.
- **An advert is believed only if its signature is right.** The type makes this hard to get wrong: a forged advert is `BadAdvert`, which has no name, key or place to misuse.
- **A 1-byte tag is never proof.** About 1 node in 256 shares each.

## Security notes

- Names from the air lose control characters and characters that reorder text; they become `U+FFFD` (visible).
- **The node can be asked two things only:** its own key and radio settings, and its packet counters. A connection takes nothing but a `Question`, so no other message can be sent. Neither one makes the node transmit or change anything.
- The node's firmware version is never asked for, because that answer also holds its Bluetooth PIN.
- **Other people become counts** (`core/src/meshcore/keep.rs`): their names, keys and tags are never saved. Those your node talks to become "other 1", "other 2".
- No real node's key belongs in this public repo: `core/tests/no_keys.rs` fails if one appears. The only key here is made up.
- A recording is a new file that only your account can read, kept outside the repo.
