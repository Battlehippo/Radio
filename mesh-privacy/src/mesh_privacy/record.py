"""Records what the listening node hears about your nodes, until stopped."""
import asyncio
import json
import os
import time
from collections.abc import Callable
from pathlib import Path

from mesh_privacy.keep import Keeper
from mesh_privacy.node import LinkLost, Node


async def record(make_node: Callable[[], Node], mine: list[bytes], folder: Path, stop: asyncio.Event, *,
                 say: Callable[[dict], None], clock: Callable[[], float] = time.time, retry_after: float = 5) -> Path:
    """Saves one JSON line for each fact and returns the file. say() gets each line too."""
    node = make_node()
    info = await node.open()
    first = await node.received()
    passed_on = -node.waiting()  # these are in the first count already
    keeper = Keeper([*mine, info.key])
    path, file = _new_file(folder)

    def save(line: dict) -> None:
        file.write(json.dumps(line) + "\n")
        file.flush()
        say(line)

    with file:
        save({"t": int(clock()), "format": 1, "listener": info.key.hex(), "firmware": info.firmware, "radio": info.radio,
              "mine": sorted({key.hex() for key in [*mine, info.key]})})
        try:
            while True:
                try:
                    raw = await _unless(stop, node.packet())
                    if raw is None:
                        break
                    passed_on += 1
                    if kept := keeper.take(raw, int(clock())):
                        save(kept)
                except LinkLost:
                    save({"t": int(clock()), "gap": "start"})
                    node = await _unless(stop, _reconnect(make_node, retry_after))
                    if node is None:
                        break
                    save({"t": int(clock()), "gap": "end"})
            last = await node.received() if node else None
            passed_on += node.waiting() if node else 0
        finally:
            if node:
                await node.close()
        known = first is not None and last is not None and last >= first + passed_on
        save({"t": int(clock()), "end": True, "others": dict(keeper.others), "bad_signatures": keeper.bad_signatures,
              "unreadable": keeper.unreadable, "not_passed_on": last - first - passed_on if known else None})
    return path


async def _reconnect(make_node: Callable[[], Node], retry_after: float) -> Node:
    while True:
        try:
            node = make_node()
            await node.open()
            return node
        except Exception:  # out of range, switched off, Bluetooth off: each fails its own way, and all may pass
            await asyncio.sleep(retry_after)


async def _unless(stop: asyncio.Event, work):
    """What work returns, or None when stop comes first."""
    doing, stopping = asyncio.ensure_future(work), asyncio.ensure_future(stop.wait())
    try:
        await asyncio.wait({doing, stopping}, return_when=asyncio.FIRST_COMPLETED)
        return doing.result() if doing.done() else None
    finally:
        for task in (doing, stopping):
            task.cancel()
        await asyncio.gather(doing, stopping, return_exceptions=True)


def _new_file(folder: Path):
    """A new file that only this account can read; never an existing one."""
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    path = folder / time.strftime("%Y-%m-%d-%H%M%S.jsonl")
    return path, os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w", encoding="utf-8")
