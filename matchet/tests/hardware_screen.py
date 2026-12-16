"""Seeing and tapping Matchet's handheld screens over USB, for the hardware check (tests only, never the app).

The firmware's `capture rle` sends the LCD as 320 x 240 palette indexes, each row PackBits-compressed
(NanoVNA-D main.c capture_rle8, common.c packbits); a color not in NanoVNA-D's 32-color palette comes out as
its first, so the simulator's screens are compared through the same palette (in_palette). Plain `capture`
(big-endian RGB565) is refused: it locks the NanoVNA up within a few tries, stock NanoVNA-D too
(docs/plans/next-phase.md, 2026-12-16). `capture rle` didn't in 200. And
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
    if name == "capture":
        if args != ("rle",):
            raise ValueError(f"only 'capture rle': plain capture locks the NanoVNA up (got {args!r})")
        return b"capture rle\r"
    if name == "release":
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


RLE_ECHO = b"capture rle\r\n"
RLE_HEADER = struct.Struct("<HHHBBH")  # "BM", width, height, bits per pixel, compression, palette bytes
MAX_ROW = LANDSCAPE_W + LANDSCAPE_W // 128 + 1  # packbits' worst case: a header byte per 128 literals


def unpack_row(data: bytes) -> bytes:
    """One PackBits row: a header byte n, then n + 1 bytes as they are (n 0..127) or one byte 1 - n times
    (n -127..-1). -128 is refused: packbits never writes it."""
    out, i = bytearray(), 0
    while i < len(data):
        n = data[i] - 256 if data[i] > 127 else data[i]
        i += 1
        if n == -128:
            raise ValueError("a capture row has a -128 block, which packbits never writes")
        if n >= 0:
            if i + n + 1 > len(data):
                raise ValueError("a capture row ends inside a block")
            out += data[i:i + n + 1]
            i += n + 1
        else:
            if i >= len(data):
                raise ValueError("a capture row ends before a run's byte")
            out += bytes([data[i]]) * (1 - n)
            i += 1
    return bytes(out)


def decode_rle(body: bytes) -> tuple[list[tuple[int, int, int]], list[list[tuple[int, int, int]]]]:
    """A `capture rle` reply between the echo and the prompt: its palette and the screen in portrait, as
    (r, g, b) like portrait(). Anything else is ValueError."""
    if len(body) < RLE_HEADER.size:
        raise ValueError("a compressed capture is shorter than its header")
    magic, width, height, bits, compression, palette_bytes = RLE_HEADER.unpack_from(body)
    if (magic, width, height, bits, compression) != (0x4D42, LANDSCAPE_W, LANDSCAPE_H, 8, 1):
        raise ValueError("not NanoVNA-D's 320 x 240, 8-bit compressed capture")
    if palette_bytes == 0 or palette_bytes % 2 or palette_bytes > 512 or len(body) < RLE_HEADER.size + palette_bytes:
        raise ValueError(f"a compressed capture's palette of {palette_bytes} bytes doesn't fit")
    i = RLE_HEADER.size
    palette = [body[i + k] << 8 | body[i + k + 1] for k in range(0, palette_bytes, 2)]  # the pixels' byte order
    i += palette_bytes
    indexes = bytearray()
    for y in range(LANDSCAPE_H):
        if i + 2 > len(body):
            raise ValueError(f"a compressed capture stops at row {y}")
        size, = struct.unpack_from("<H", body, i)
        i += 2
        if i + size > len(body):
            raise ValueError(f"a compressed capture stops inside row {y}")
        row = unpack_row(body[i:i + size])
        i += size
        if len(row) != LANDSCAPE_W:
            raise ValueError(f"row {y} of a compressed capture is {len(row)} pixels, not {LANDSCAPE_W}")
        indexes += row
    if i != len(body):
        raise ValueError("a compressed capture has bytes after its last row")
    if max(indexes) >= len(palette):
        raise ValueError(f"a pixel names color {max(indexes)} of a {len(palette)}-color palette")
    raw = b"".join(palette[k].to_bytes(2, "big") for k in indexes)
    return [rgb(c) for c in palette], portrait(raw)


def in_palette(rows, palette):
    """A screen as `capture rle` can show it: a color not in the palette becomes the palette's first."""
    keep = set(palette)
    return [[p if p in keep else palette[0] for p in row] for row in rows]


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
        self.palette = []  # the last capture's, to compare a simulator screen with in_palette

    def capture(self):
        """The screen in portrait. Read by the reply's own sizes, never to the prompt: row data can hold "ch> "."""
        self.nano._write(screen_command("capture", "rle"))
        self._pending, self._got, deadline = b"", 0, time.monotonic() + self.nano.timeout_s
        out_of_step = DeviceError("The NanoVNA's capture came back out of step (no echo or prompt where expected)")
        if self._exact(len(RLE_ECHO), deadline) != RLE_ECHO:
            raise out_of_step
        body = self._exact(RLE_HEADER.size, deadline)
        palette_bytes = RLE_HEADER.unpack(body)[-1]
        if palette_bytes > 512:
            raise out_of_step
        body += self._exact(palette_bytes, deadline)
        for _ in range(LANDSCAPE_H):
            size = self._exact(2, deadline)
            if struct.unpack("<H", size)[0] > MAX_ROW:
                raise out_of_step
            body += size + self._exact(struct.unpack("<H", size)[0], deadline)
        if self._exact(len(PROMPT), deadline) != PROMPT:
            raise out_of_step
        if self._pending:
            raise DeviceError("The NanoVNA sent more than a capture; unplug it and plug it back in")
        try:
            self.palette, rows = decode_rle(body)
        except ValueError as e:
            raise DeviceError(f"The NanoVNA's capture didn't decode: {e}") from None
        return rows

    def tap(self, x: int, y: int) -> None:
        for sent in (screen_command("touch", x, y), screen_command("release")):
            text = sent.decode("ascii").removesuffix("\r")
            self.nano._write(sent)
            self.nano._read_to_prompt(text, self.nano.timeout_s)
            time.sleep(0.1)
        time.sleep(self.settle_s)

    def _exact(self, size: int, deadline: float) -> bytes:
        # The next `size` bytes of the reply; what arrives beyond them waits in _pending for the next part.
        while len(self._pending) < size:
            if time.monotonic() > deadline:
                raise DeviceError(f"The NanoVNA's capture stopped after {self._got + len(self._pending)} bytes")
            self._pending += self.nano._read()
        part, self._pending = self._pending[:size], self._pending[size:]
        self._got += size
        return part
