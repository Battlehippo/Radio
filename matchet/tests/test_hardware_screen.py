"""The hardware check's screen helpers (hardware_screen.py), on made-up captures and a fake link: no NanoVNA."""

import struct

import pytest
from fakes import FakeLink, UnpluggedLink
from hardware_screen import (CAPTURE_BYTES, H, W, Screen, differences, portrait, read_bmp, rgb, screen_command,
                             write_bmp)

from matchet.commands import ALLOWED
from matchet.device import DeviceError, NanoVNA

BLACK = (0, 0, 0)


def blank_capture() -> bytearray:
    return bytearray(CAPTURE_BYTES)


def set_landscape(raw: bytearray, lx: int, ly: int, c: int) -> None:
    i = (ly * 320 + lx) * 2
    raw[i], raw[i + 1] = c >> 8, c & 0xFF  # big-endian, as cmd_capture sends it


# --- commands: the test's own allowlist (T1) and whole-number, on-screen touches (T2) ----------------------

def test_capture_and_release_are_just_the_word():
    assert screen_command("capture") == b"capture\r"
    assert screen_command("release") == b"release\r"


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


@pytest.mark.parametrize("name", ["capture", "release"])
def test_capture_and_release_take_nothing(name):
    with pytest.raises(ValueError, match="takes no arguments"):
        screen_command(name, 1)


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


# --- capture over a link --------------------------------------------------------------------------------

def screen(reply, **kwargs):
    return Screen(NanoVNA(FakeLink({b"capture": reply}, **kwargs), timeout_s=0.3, read_timeout_s=0.01))


def test_a_capture_arrives_whole_even_with_a_prompt_in_the_pixels():
    raw = blank_capture()
    raw[1000:1004] = b"ch> "  # pixels that happen to spell the prompt must not end the read early
    rows = screen(b"capture\r\n" + bytes(raw) + b"ch> ", chunk=4096).capture()
    assert len(rows) == H


@pytest.mark.parametrize("reply, why", [
    (b"capture\r\n" + bytes(1000), "stopped after"),                               # cut short
    (b"capture\r\n" + bytes(CAPTURE_BYTES) + b"ch> extra", "more than a capture"),
    (b"version\r\n" + bytes(CAPTURE_BYTES) + b"ch> ", "out of step"),              # someone else's reply
    (b"capture\r\n" + bytes(CAPTURE_BYTES + 4), "out of step"),                    # no prompt
])
def test_a_bad_capture_is_a_device_error(reply, why):
    with pytest.raises(DeviceError, match=why):
        screen(reply, chunk=4096).capture()


def test_unplugged_mid_capture_says_so():
    link = UnpluggedLink({}, unplug_on=b"capture")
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

