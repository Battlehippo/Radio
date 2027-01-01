"""The Bluetooth link to the listening node. It can ask a fixed list of read-only questions and nothing else.

Message formats: MeshCore companion-v1.19.0, examples/companion_radio/MyMesh.cpp.
"""
import asyncio
from dataclasses import dataclass

from bleak import BleakClient

SERVICE = "6e400001-b5a3-f393-e0a9-e50e24dcca9e"
TO_NODE = "6e400002-b5a3-f393-e0a9-e50e24dcca9e"
FROM_NODE = "6e400003-b5a3-f393-e0a9-e50e24dcca9e"

# Read in MeshCore's source: none of these makes the node transmit or change a setting.
QUESTIONS = {
    "about": bytes([22, 3]),
    "myself": bytes([1, 0, 0, 0, 0, 0, 0, 0]) + b"mesh-privacy",
    "counters": bytes([56, 2]),
}


class LinkLost(Exception):
    pass


@dataclass(frozen=True)
class Info:
    firmware: str
    key: bytes
    radio: str


class Node:
    def __init__(self, device, *, client=BleakClient, patience: float = 5):
        self._patience = patience
        self._packets: asyncio.Queue[bytes | None] = asyncio.Queue()
        self._answers: dict[str, asyncio.Future] = {}
        self._client = client(device, disconnected_callback=lambda _: self._packets.put_nowait(None), timeout=20)

    async def open(self) -> Info:
        await self._client.connect()
        try:
            await self._client.start_notify(FROM_NODE, self._on_message)
            firmware = await self.ask("about")
            key, radio = await self.ask("myself")
        except BaseException:
            await self.close()
            raise
        return Info(firmware, key, radio)

    async def ask(self, question: str):
        message = QUESTIONS[question]
        answer = self._answers[question] = asyncio.get_running_loop().create_future()
        try:
            await self._client.write_gatt_char(TO_NODE, message, response=True)
            return await asyncio.wait_for(answer, self._patience)
        except TimeoutError:
            raise LinkLost("the node did not answer") from None

    async def received(self) -> int | None:
        """How many packets the node itself has counted since it started, or None if it doesn't say."""
        try:
            return await self.ask("counters")
        except Exception:  # the link may be gone in many ways; the count is only an extra
            return None

    async def packet(self) -> bytes:
        """The next packet the node hears."""
        raw = await self._packets.get()
        if raw is None:
            self._packets.put_nowait(None)  # still lost for whoever asks next
            raise LinkLost("the Bluetooth connection was lost")
        return raw

    def waiting(self) -> int:
        """Packets heard but not yet asked for."""
        return self._packets.qsize()

    async def close(self) -> None:
        await self._client.disconnect()

    def _on_message(self, _, message: bytearray) -> None:
        m = bytes(message)
        if m[:1] == b"\x88" and len(m) > 3:  # a packet, after its signal-to-noise ratio and strength
            self._packets.put_nowait(m[3:])
        elif m[:1] == b"\x0d" and len(m) >= 80:  # bytes 4-7 are the Bluetooth PIN: never read
            self._answer("about", "".join(filter(str.isprintable, m[60:80].split(b"\0")[0].decode("ascii", "replace"))))
        elif m[:1] == b"\x05" and len(m) >= 58:
            mhz, khz = (int.from_bytes(m[at:at + 4], "little") / 1000 for at in (48, 52))
            self._answer("myself", (m[4:36], f"{mhz:g} MHz, {khz:g} kHz, SF{m[56]}, CR{m[57]}"))
        elif m[:2] == b"\x18\x02" and len(m) >= 10:
            self._answer("counters", int.from_bytes(m[2:6], "little"))

    def _answer(self, question: str, value) -> None:
        waiting = self._answers.get(question)
        if waiting and not waiting.done():
            waiting.set_result(value)
