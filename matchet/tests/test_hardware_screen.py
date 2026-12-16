"""The hardware check's screen helpers (hardware_screen.py), on made-up captures and a fake link: no NanoVNA."""

import struct

import pytest
from fakes import FakeLink, UnpluggedLink
from hardware_screen import (CAPTURE_BYTES, H, W, Screen, decode_rle, differences, in_palette, portrait, read_bmp,
                             rgb, screen_command, unpack_row, write_bmp)

from matchet.commands import ALLOWED
from matchet.device import DeviceError, NanoVNA

BLACK = (0, 0, 0)


def blank_capture() -> bytearray:
    return bytearray(CAPTURE_BYTES)


def set_landscape(raw: bytearray, lx: int, ly: int, c: int) -> None:
    i = (ly * 320 + lx) * 2
    raw[i], raw[i + 1] = c >> 8, c & 0xFF  # big-endian, as cmd_capture sends it


# --- commands: the test's own allowlist (T1) and whole-number, on-screen touches (T2) ----------------------

def test_capture_is_always_the_compressed_one_and_release_is_just_the_word():
    assert screen_command("capture", "rle") == b"capture rle\r"
    assert screen_command("release") == b"release\r"


@pytest.mark.parametrize("args", [(), ("raw",), ("rle", "rle"), (1,)])
def test_the_plain_capture_is_refused(args):
    # Plain `capture` locks the NanoVNA up within a few tries (stock NanoVNA-D too; docs/plans/next-phase.md)
    with pytest.raises(ValueError, match="capture rle"):
        screen_command("capture", *args)


@pytest.mark.parametrize("name", ["save", "saveconfig", "clearconfig", "power", "reset", "cal", "touchcal",
                                  "msg", "scan", "capture2", ""])
def test_anything_else_is_refused(name):
    with pytest.raises(ValueError, match="isn't a screen command"):
        screen_command(name)


def test_the_app_still_cannot_send_them():
    assert not ALLOWED & {"capture", "touch", "release"}


@pytest.mark.parametrize("x, y, sent", [(0, 0, b"touch 0 239\r"), (239, 0, b"touch 0 0\r"),
                                        (0, 319, b"touch 319 239\r"), (239, 319, b"touch 319 0\r"),
                                        (120, 283, b"touch 283 119\r")])
def test_a_portrait_touch_becomes_the_lcd_pixel(x, y, sent):
    # firmware/lcd_map.h: portrait (x, y) is landscape (y, 239 - x)
    assert screen_command("touch", x, y) == sent


@pytest.mark.parametrize("args", [(-1, 0), (0, -1), (240, 0), (0, 320), (10**9, 0)])
def test_a_touch_off_the_screen_is_refused(args):
    with pytest.raises(ValueError, match="off the 240 x 320 screen"):
        screen_command("touch", *args)


@pytest.mark.parametrize("args", [(), (1,), (1, 2, 3), (1.5, 2), ("1", 2), ("1\rreset", 2), (True, 2)])
def test_a_touch_takes_two_whole_numbers(args):
    with pytest.raises(ValueError, match="two whole numbers"):
        screen_command("touch", *args)


def test_release_takes_nothing():
    with pytest.raises(ValueError, match="takes no arguments"):
        screen_command("release", 1)


# --- pixels ---------------------------------------------------------------------------------------------

def test_rgb565_to_8_bits_like_the_simulator():
    assert rgb(0xFFFF) == (0xF8, 0xFC, 0xF8)
    assert rgb(0xF800) == (0xF8, 0, 0)
    assert rgb(0x07E0) == (0, 0xFC, 0)
    assert rgb(0x001F) == (0, 0, 0xF8)


@pytest.mark.parametrize("x, y", [(0, 0), (239, 0), (0, 319), (239, 319), (17, 200)])
def test_a_capture_turns_to_portrait(x, y):
    raw = blank_capture()
    set_landscape(raw, y, W - 1 - x, 0xF800)
    rows = portrait(bytes(raw))
    assert len(rows) == H and all(len(r) == W for r in rows)
    assert rows[y][x] == (0xF8, 0, 0)
    assert sum(p != BLACK for row in rows for p in row) == 1


@pytest.mark.parametrize("size", [0, CAPTURE_BYTES - 1, CAPTURE_BYTES + 1])
def test_a_capture_of_the_wrong_size_is_refused(size):
    with pytest.raises(ValueError, match="a capture is 153600 bytes"):
        portrait(bytes(size))


def test_a_bmp_reads_back_what_was_written(tmp_path):
    rows = [[(x % 256, y % 256, (x + y) % 256) for x in range(W)] for y in range(H)]
    write_bmp(tmp_path / "a.bmp", rows)
    assert read_bmp(tmp_path / "a.bmp") == rows


def bmp_header(width, height, bits=24, size=None):
    return b"BM" + struct.pack("<IIIIiiHH", size or 0, 0, 54, 40, width, height, 1, bits) + bytes(24)


@pytest.mark.parametrize("data, why", [
    (b"", "isn't a BMP"),
    (b"PNG" + bytes(100), "isn't a BMP"),
    (bmp_header(320, -240) + bytes(320 * 240 * 3), "isn't the simulator's"),  # landscape
    (bmp_header(240, 320) + bytes(240 * 320 * 3), "isn't the simulator's"),   # bottom row first
    (bmp_header(240, -320, bits=32) + bytes(240 * 320 * 4), "isn't the simulator's"),
    (bmp_header(240, -320) + bytes(100), "isn't the simulator's"),            # cut short
])
def test_only_the_simulators_bmp_is_read(tmp_path, data, why):
    (tmp_path / "x.bmp").write_bytes(data)
    with pytest.raises(ValueError, match=why):
        read_bmp(tmp_path / "x.bmp")


def test_differences_outside_the_ignored_rectangles():
    a = [[BLACK] * W for _ in range(H)]
    b = [row[:] for row in a]
    b[10][200] = (8, 0, 0)  # inside the ignored box
    b[300][5] = (8, 0, 0)   # outside
    assert differences(a, b) == [(200, 10), (5, 300)]
    assert differences(a, b, ignore=[(160, 0, 80, 28)]) == [(5, 300)]
    assert differences(a, a) == []


# --- capture rle: NanoVNA-D's capture_rle8 (main.c) and packbits (common.c) --------------------------------

RED, GRAY = 0xF800, 0x8410
PALETTE = [0x0000, 0xFFFF, RED, GRAY]


def pack(line: bytes) -> bytes:
    """Standard PackBits, written apart from NanoVNA-D's: runs of 2 or more as a run, the rest as literals."""
    out, i = bytearray(), 0
    while i < len(line):
        run = 1
        while i + run < len(line) and run < 128 and line[i + run] == line[i]:
            run += 1
        if run >= 2:
            out += bytes([(1 - run) & 0xFF, line[i]])
            i += run
            continue
        start = i
        while i < len(line) and i - start < 128 and not (i + 1 < len(line) and line[i + 1] == line[i]):
            i += 1
        i = max(i, start + 1)
        out += bytes([i - start - 1]) + line[start:i]
    return bytes(out)


def rle_body(indexes=None, palette=PALETTE, rows=None) -> bytes:
    """What capture_rle8 sends between the echo and the prompt: header, palette, then each landscape row."""
    indexes = indexes if indexes is not None else bytearray(320 * 240)
    body = struct.pack("<HHHBBH", 0x4D42, 320, 240, 8, 1, 2 * len(palette))
    body += b"".join(c.to_bytes(2, "big") for c in palette)  # in the LCD's byte order, as the pixels
    for packed in rows if rows is not None else (pack(bytes(indexes[y * 320:(y + 1) * 320])) for y in range(240)):
        body += struct.pack("<H", len(packed)) + packed
    return body


def test_a_row_of_one_color_unpacks_from_three_runs():
    # Worked by hand from packbits(): 128 + 128 + 64 zeros, each a run header (1 - length) and the byte
    assert unpack_row(bytes([0x81, 0, 0x81, 0, 0xC1, 0])) == bytes(320)


def test_literals_and_runs_unpack():
    assert unpack_row(bytes([2, 7, 8, 9, 0xFE, 5])) == bytes([7, 8, 9, 5, 5, 5])


@pytest.mark.parametrize("data", [bytes([3, 1, 2]), bytes([0xFE]), bytes([0x80, 0])])
def test_a_broken_row_is_refused(data):  # a literal past the end, a run with no byte, -128 (packbits never writes it)
    with pytest.raises(ValueError):
        unpack_row(data)


@pytest.mark.parametrize("line", [bytes(320), bytes(range(256)) + bytes(64), bytes([1, 1, 2, 3, 3, 3, 4] * 45 + [0] * 5)])
def test_packed_rows_unpack_to_what_was_packed(line):
    assert unpack_row(pack(line)) == line


@pytest.mark.parametrize("x, y", [(0, 0), (239, 0), (0, 319), (239, 319), (17, 200)])
def test_a_compressed_capture_turns_to_portrait(x, y):
    indexes = bytearray(320 * 240)
    indexes[(W - 1 - x) * 320 + y] = 2  # landscape pixel (y, 239 - x), as portrait() maps a plain capture
    palette, rows = decode_rle(rle_body(indexes))
    assert palette == [rgb(c) for c in PALETTE]
    assert rows[y][x] == (0xF8, 0, 0)
    assert sum(p != BLACK for row in rows for p in row) == 1


def bad(field):
    good = rle_body()
    return {
        "magic": b"XX" + good[2:],
        "size": good[:2] + struct.pack("<H", 240) + good[4:],
        "bits": good[:6] + b"\x10" + good[7:],
        "palette odd": good[:8] + struct.pack("<H", 7) + good[10:],
        "palette empty": rle_body(palette=[]),
        "short": good[:-1],
        "long": good + b"\x00",
        "row too short": rle_body(rows=[pack(bytes(319))] + [pack(bytes(320))] * 239),
        "past the palette": rle_body(bytearray([4]) + bytearray(320 * 240 - 1)),
        "tiny": good[:5],
    }[field]


@pytest.mark.parametrize("field", ["magic", "size", "bits", "palette odd", "palette empty", "short", "long",
                                   "row too short", "past the palette", "tiny"])
def test_a_broken_compressed_capture_is_refused(field):
    with pytest.raises(ValueError):
        decode_rle(bad(field))


def test_a_color_the_palette_lacks_shows_as_its_first():
    # capture_rle8 turns a color it doesn't find into palette entry 0: compare the simulator's screen the same way
    palette = [rgb(c) for c in PALETTE]
    rows = [[(0xF8, 0, 0), (0, 88, 200)] + [BLACK] * (W - 2)] + [[BLACK] * W for _ in range(H - 1)]
    out = in_palette(rows, palette)
    assert out[0][:2] == [(0xF8, 0, 0), BLACK]
    assert rows[0][1] == (0, 88, 200)  # the screen given is left as it was


# --- capture over a link --------------------------------------------------------------------------------

ECHO = b"capture rle\r\n"


def screen(reply, **kwargs):
    return Screen(NanoVNA(FakeLink({b"capture rle": reply}, **kwargs), timeout_s=0.3, read_timeout_s=0.01))


def test_a_capture_arrives_whole_even_with_a_prompt_in_the_pixels():
    # Row data that happens to spell the prompt must not end the read early: a literal block of "ch> "
    indexes = bytearray(320 * 240)
    rows = [bytes([3]) + b"ch> " + pack(bytes(316))] + [pack(bytes(320))] * 239
    palette = [0] * 0x80  # every byte of "ch> " names a color (all black here)
    s = screen(ECHO + rle_body(indexes, palette=palette, rows=rows) + b"ch> ", chunk=97)
    shot = s.capture()
    assert len(shot) == H and s.palette[0] == BLACK


def test_the_capture_keeps_its_palette_for_comparing():
    s = screen(ECHO + rle_body() + b"ch> ", chunk=4096)
    s.capture()
    assert s.palette == [rgb(c) for c in PALETTE]


@pytest.mark.parametrize("reply, why", [
    (ECHO + rle_body()[:1000], "stopped after"),                       # cut short
    (ECHO + rle_body() + b"ch> extra", "more than a capture"),
    (b"version\r\n" + rle_body() + b"ch> ", "out of step"),            # someone else's reply
    (ECHO + rle_body() + b"ch>!", "out of step"),                      # no prompt
    (ECHO + rle_body(bytearray([9]) + bytearray(320 * 240 - 1)) + b"ch> ", "didn't decode"),  # past the palette
])
def test_a_bad_capture_is_a_device_error(reply, why):
    with pytest.raises(DeviceError, match=why):
        screen(reply, chunk=4096).capture()


def test_unplugged_mid_capture_says_so():
    link = UnpluggedLink({}, unplug_on=b"capture rle")
    with pytest.raises(DeviceError, match="disconnected"):
        Screen(NanoVNA(link, timeout_s=0.3, read_timeout_s=0.01)).capture()


def test_a_tap_presses_then_releases():
    link = FakeLink({b"touch 283 119": b"touch 283 119\r\nch> ", b"release": b"release\r\nch> "})
    Screen(NanoVNA(link, timeout_s=0.3, read_timeout_s=0.01), settle_s=0).tap(120, 283)
    assert link.written == [b"touch 283 119\r", b"release\r"]


def test_a_tap_off_the_screen_sends_nothing():
    link = FakeLink({})
    with pytest.raises(ValueError):
        Screen(NanoVNA(link), settle_s=0).tap(240, 0)
    assert link.written == []

