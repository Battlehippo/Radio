"""The mesh-privacy command."""
import argparse
import asyncio
import math
import os
import re
import signal
import sys
import time
import webbrowser
from pathlib import Path

from bleak import BleakScanner
from bleak.exc import BleakError

from mesh_privacy.findings import BadRecording, read
from mesh_privacy.node import SERVICE, LinkLost, Node
from mesh_privacy.page import page
from mesh_privacy.record import record

FOLDER = Path.home() / ".mesh-privacy"  # outside the repo, which is public


class Problem(Exception):
    """Something the user can fix."""


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="mesh-privacy", description="Shows what a stranger can learn about your own MeshCore nodes.")
    parser.add_argument("--folder", type=Path, default=FOLDER, help="where your list of nodes and recordings are kept (default: %(default)s)")
    commands = parser.add_subparsers(dest="command", required=True)
    mine = commands.add_parser("mine", help="list your nodes, or add one")
    mine.add_argument("key", nargs="?", help="the node's full public key, 64 hex digits")
    rec = commands.add_parser("record", help="listen through one of your nodes")
    rec.add_argument("--minutes", type=_minutes, help="stop by itself after this long (default: until Ctrl+C)")
    rep = commands.add_parser("report", help="show what a recording says about your nodes")
    rep.add_argument("recording", nargs="?", type=Path, help="the recording to use (default: the newest)")
    args = parser.parse_args(argv)
    try:
        if args.command == "mine":
            _mine(args.folder, args.key)
        elif args.command == "report":
            _report(args.folder, args.recording)
        else:
            asyncio.run(_record(args.folder, args.minutes))
    except (Problem, LinkLost, BleakError, OSError) as problem:
        print(f"mesh-privacy: {problem}", file=sys.stderr)
        return 2
    return 0


def _mine(folder: Path, key: str | None) -> None:
    keys = my_nodes(folder)
    if key is None:
        print("\n".join(k.hex() for k in keys) or "No nodes yet. Add one with its public key: mesh-privacy mine KEY")
    elif (new := _key(key)) not in keys:
        folder.mkdir(mode=0o700, parents=True, exist_ok=True)
        with open(folder / "my-nodes.txt", "a", encoding="utf-8") as file:
            file.write(new.hex() + "\n")
        print("Added. Add only nodes that are yours.")


def my_nodes(folder: Path) -> list[bytes]:
    try:
        lines = (folder / "my-nodes.txt").read_text(encoding="utf-8").splitlines()
    except FileNotFoundError:
        return []
    keys = []
    for number, line in enumerate(lines, 1):
        try:
            keys.append(_key(line))
        except Problem as problem:
            raise Problem(f"{folder / 'my-nodes.txt'}, line {number}: {problem}") from None
    return keys


def _key(text: str) -> bytes:
    if not re.fullmatch(r"[0-9a-fA-F]{64}", text):
        wrong = ("other characters in it" if len(text) == 64 else
                 f"{len(text)} characters, so {'part of it is missing' if len(text) < 64 else 'there is something extra'}")
        raise Problem(f"a public key is 64 hex digits (0-9, a-f); this has {wrong}")
    return bytes.fromhex(text)


def _minutes(text: str) -> float:
    minutes = float(text)
    if not (math.isfinite(minutes) and minutes > 0):
        raise argparse.ArgumentTypeError("must be more than 0")
    return minutes


async def _record(folder: Path, minutes: float | None) -> None:
    mine = my_nodes(folder)
    if not mine:
        print("Only the listening node itself is on your list. Add the one to check with: mesh-privacy mine KEY")
    print("Looking for nodes nearby...")
    device = choose(await scan())
    if device is None:
        return
    stop, loop = asyncio.Event(), asyncio.get_running_loop()
    before = signal.signal(signal.SIGINT, lambda *_: loop.call_soon_threadsafe(stop.set))
    if minutes:
        loop.call_later(minutes * 60, stop.set)
    try:
        path = await record(lambda: Node(device), mine, folder / "recordings", stop, say=_say)
    finally:
        signal.signal(signal.SIGINT, before)
    print(f"Saved in {path}")


def _report(folder: Path, recording: Path | None) -> None:
    if recording is None:
        made = sorted((folder / "recordings").glob("*.jsonl"))  # their names start with the date and time
        if not made:
            raise Problem("No recordings yet. Make one with: mesh-privacy record")
        recording = made[-1]
    try:
        html = page(read(recording.read_text(encoding="utf-8")))
    except (BadRecording, UnicodeDecodeError) as problem:
        raise Problem(f"{recording} can't be used: {problem}") from None
    path = folder / "reports" / f"{recording.stem}.html"
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w", encoding="utf-8") as file:
        file.write(html)
    print(f"Saved in {path}")
    webbrowser.open(path.resolve().as_uri())


async def scan() -> list[tuple[object, str]]:
    """Devices with the service MeshCore uses, strongest first. Other makers use the same service."""
    found = await BleakScanner.discover(6, return_adv=True, service_uuids=[SERVICE])
    return [(device, seen.local_name or "no name") for device, seen in sorted(found.values(), key=lambda f: -f[1].rssi)]


def choose(found: list[tuple[object, str]], ask=input):
    """Always the user's choice: a name can be anything, so it proves nothing."""
    if not found:
        raise Problem("No MeshCore node found. Turn it on, keep it near, and disconnect it from the phone app: it talks to one app at a time.")
    for number, (_, name) in enumerate(found, 1):
        print(f"  {number}. {''.join(c if c.isprintable() else '?' for c in name)}")
    while True:
        try:
            answer = ask("Which one is your listening node? (number, or q to quit) ").strip()
        except EOFError:
            return None
        if answer == "q":
            return None
        if answer in map(str, range(1, len(found) + 1)):
            return found[int(answer) - 1][0]


def _say(line: dict) -> None:
    print(time.strftime("%H:%M:%S", time.localtime(line["t"])), describe(line), flush=True)


def describe(line: dict) -> str:
    if "format" in line:
        return f"Listening on {line['radio']} (MeshCore {line['firmware']}). Ctrl+C stops."
    if "gap" in line:
        return "Connection is back." if line["gap"] == "end" else "Connection lost. Trying again until it is back; nothing is recorded meanwhile."
    if "end" in line:
        missed = line["not_passed_on"]
        return (f"Stopped. Not about your nodes, only counted: {sum(line['others'].values())}. Forged or damaged adverts: {line['bad_signatures']}. "
                f"Unreadable: {line['unreadable']}. Heard by the node but not passed on: {'not known' if missed is None else missed}.")
    copy = " (relayed copy)" if line["again"] else ""
    if line["kind"] == "Advert":
        return f'Advert from {_who(line["from"])}: name "{line["name"]}", {"LOCATION SHARED" if line["location"] else "no location"}{copy}'
    return f"{line['kind']}{',' if line['certain'] else ', possibly'} from {_who(line['from'])} to {_who(line['to'])}{copy}"


def _who(name: str) -> str:
    return f"your node {name[:8]}" if len(name) == 64 else name
