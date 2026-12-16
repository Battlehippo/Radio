"""Seeing and tapping Matchet's handheld screens over USB, for the hardware check (tests only, never the app).

The firmware's `capture` sends the LCD as 320 x 240 big-endian RGB565 (NanoVNA-D main.c cmd_capture), and
`touch X Y` / `release` press the screen at a landscape LCD pixel (matchet/firmware/input.c: a remote touch
skips the touch calibration). Matchet draws in portrait, a quarter turn from the LCD (firmware/lcd_map.h:
portrait (x, y) is landscape (y, 239 - x)).

These three commands are kept out of matchet.commands.ALLOWED on purpose (T1): the app has no reason to drive
the screen. This module has its own allowlist, and refuses anything else before it reaches the port.
"""

import struct
import time
from pathlib import Path

from matchet.device import PROMPT, DeviceError

LANDSCAPE_W, LANDSCAPE_H = 320, 240
W, H = 240, 320  # portrait, as Matchet draws
CAPTURE_BYTES = LANDSCAPE_W * LANDSCAPE_H * 2
SCREEN_COMMANDS = {"capture", "touch", "release"}


def screen_command(name: str, *args) -> bytes:
    """One of the screen commands as bytes, or ValueError. A touch is a whole-number portrait pixel."""
    if name not in SCREEN_COMMANDS:
        raise ValueError(f"{name!r} isn't a screen command (allowed: {', '.join(sorted(SCREEN_COMMANDS))})")
    if name in ("capture", "release"):
        if args:
            raise ValueError(f"{name} takes no arguments, got {args!r}")
        return name.encode("ascii") + b"\r"
    if len(args) != 2 or any(not isinstance(a, int) or isinstance(a, bool) for a in args):
        raise ValueError(f"touch takes two whole numbers (portrait x, y), got {args!r}")
    x, y = args
    if not (0 <= x < W and 0 <= y < H):
        raise ValueError(f"touch ({x}, {y}) is off the {W} x {H} screen")
    lx, ly = y, W - 1 - x  # back to the LCD's landscape pixels
    return f"touch {lx} {ly}".encode("ascii") + b"\r"


def portrait(raw: bytes) -> list[list[tuple[int, int, int]]]:
    """A capture's pixel bytes as portrait rows of (r, g, b), 8 bits each as the simulator's BMPs have them."""
    if len(raw) != CAPTURE_BYTES:
        raise ValueError(f"a capture is {CAPTURE_BYTES} bytes, got {len(raw)}")
    rows = []
    for y in range(H):
        row = []
        for x in range(W):
            i = ((W - 1 - x) * LANDSCAPE_W + y) * 2  # landscape pixel (y, 239 - x): row 239 - x, column y
            row.append(rgb(raw[i] << 8 | raw[i + 1]))
        rows.append(row)
    return rows


def rgb(c: int) -> tuple[int, int, int]:
    """RGB565 to 8-bit r, g, b, the same way sim.c writes its BMPs (low bits zero)."""
    return (c >> 8) & 0xF8, (c >> 3) & 0xFC, (c << 3) & 0xF8


def read_bmp(path: Path) -> list[list[tuple[int, int, int]]]:
    """The simulator's 240 x 320, 24-bit, top-row-first BMP (sim.c sim_save_bmp), and nothing else."""
    data = path.read_bytes()
    if len(data) < 54 or data[:2] != b"BM":
        raise ValueError(f"{path.name} isn't a BMP")
    offset, = struct.unpack_from("<I", data, 10)
    width, height, _, bits = struct.unpack_from("<iiHH", data, 18)
    if (width, height, bits) != (W, -H, 24) or len(data) < offset + W * H * 3:
        raise ValueError(f"{path.name} isn't the simulator's {W} x {H} 24-bit screen")
    rows = []
    for y in range(H):
        start = offset + y * W * 3
        rows.append([(data[start + 3 * x + 2], data[start + 3 * x + 1], data[start + 3 * x]) for x in range(W)])
    return rows


def write_bmp(path: Path, rows) -> None:
    """Rows of (r, g, b) as a BMP like the simulator's, to look at a difference."""
    body = b"".join(bytes(v for r, g, b in row for v in (b, g, r)) for row in rows)
    header = b"BM" + struct.pack("<IIIIiiHHIIIIII", 54 + len(body), 0, 54, 40, W, -H, 1, 24, 0, len(body),
                                 2835, 2835, 0, 0)
    path.write_bytes(header + body)


def differences(a, b, ignore=()) -> list[tuple[int, int]]:
    """Pixels where two screens differ, outside the `ignore` rectangles (x, y, w, h)."""
    def ignored(x, y):
        return any(rx <= x < rx + rw and ry <= y < ry + rh for rx, ry, rw, rh in ignore)
    return [(x, y) for y in range(H) for x in range(W) if a[y][x] != b[y][x] and not ignored(x, y)]


def diff_picture(a, b, ignore=()):
    """Screen a, dimmed, with the pixels that differ from b in magenta and the ignored rectangles in blue."""
    bad = set(differences(a, b, ignore))
    rows = []
    for y in range(H):
        row = []
        for x in range(W):
            if (x, y) in bad:
                row.append((255, 0, 255))
            elif any(rx <= x < rx + rw and ry <= y < ry + rh for rx, ry, rw, rh in ignore):
                row.append((0, 0, 96))
            else:
                row.append(tuple(v // 3 for v in a[y][x]))
        rows.append(row)
    return rows


class Screen:
    """Capture and tap over an open matchet.device.NanoVNA's link (sharing its port lock)."""

    def __init__(self, nano, settle_s: float = 0.6):
        self.nano = nano
        self.settle_s = settle_s  # after a tap: the firmware polls touch at 20 Hz, then redraws

    def capture(self):
        self.nano._write(screen_command("capture"))
        echo = b"capture\r\n"
        reply = self._read(len(echo) + CAPTURE_BYTES + len(PROMPT), self.nano.timeout_s)
        if not reply.startswith(echo) or not reply.endswith(PROMPT):
            raise DeviceError("The NanoVNA's capture came back out of step (no echo or prompt where expected)")
        return portrait(reply[len(echo):-len(PROMPT)])

    def tap(self, x: int, y: int) -> None:
        for sent in (screen_command("touch", x, y), screen_command("release")):
            text = sent.decode("ascii").removesuffix("\r")
            self.nano._write(sent)
            self.nano._read_to_prompt(text, self.nano.timeout_s)
            time.sleep(0.1)
        time.sleep(self.settle_s)

    def _read(self, size: int, timeout_s: float) -> bytes:
        # Exactly `size` bytes: reading to the prompt alone could stop early, the pixels can hold "ch> ".
        reply, deadline = b"", time.monotonic() + timeout_s
        while len(reply) < size:
            if time.monotonic() > deadline:
                raise DeviceError(f"The NanoVNA's capture stopped after {len(reply)} of {size} bytes")
            reply += self.nano._read()
        if len(reply) > size:
            raise DeviceError("The NanoVNA sent more than a capture; unplug it and plug it back in")
        return reply
