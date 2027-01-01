"""A pretend MeshCore node behind a pretend Bluetooth connection. Nothing transmits."""
import asyncio

from made_up import PUBLIC_KEY

LISTENER_KEY = bytes([0x55]) * 32
PIN = 987654


def about(version=b"v1.19.0"):
    f = bytearray(82)
    f[0] = 13
    f[4:8] = PIN.to_bytes(4, "little")
    f[60:60 + len(version)] = version
    return bytes(f)


def myself(key=LISTENER_KEY):
    return bytes([5, 1, 22, 22]) + key + bytes(12) + (910_525).to_bytes(4, "little") + (62_500).to_bytes(4, "little") + bytes([7, 5]) + b"N0CALL"


def heard_frame(raw):
    return bytes([0x88, 20, 0xB0]) + raw


class PretendClient:
    """Stands in for bleak's BleakClient. received: the node's own count of packets heard."""
    def __init__(self, device, disconnected_callback=None, **_):
        self.lost, self.sent, self.received, self.is_connected, self.answers = disconnected_callback, [], 0, False, True

    async def connect(self):
        self.is_connected = True

    async def start_notify(self, _, callback):
        self._callback = callback

    async def write_gatt_char(self, _, data, response):
        self.sent.append(bytes(data))
        if self.answers:
            counters = bytes([24, 2]) + self.received.to_bytes(4, "little") + bytes(4)
            self.say({22: about(), 1: myself(), 56: counters}[data[0]])

    def say(self, frame):
        self._callback(None, bytearray(frame))

    def hear(self, raw):
        self.received += 1
        self.say(heard_frame(raw))

    async def disconnect(self):
        self.drop()

    def drop(self):
        if self.is_connected:
            self.is_connected = False
            self.lost(self)
