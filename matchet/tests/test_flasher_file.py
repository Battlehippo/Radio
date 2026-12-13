"""Checking a firmware file before it's installed (docs/plans/firmware-and-flasher.md, criterion 4).

The files are made up, shaped like NanoVNA-D v1.2.46's real builds (read 2026-12-13): the H file
starts with stack 0x20000100 and start address 0x080000c1 and holds the text
"Platform: STM32F072xB ..."; the H4 file starts with the same stack but names "STM32F303xC"."""

import struct

import pytest

from matchet.flasher import FirmwareError, check_firmware

H_PLATFORM = b"Platform: STM32F072xB Entry Level Medium Density devices\x00"
H4_PLATFORM = b"Platform: STM32F303xC Analog & DSP\x00"


def program(stack=0x20000100, start=0x080000C1, size=95528, text=H_PLATFORM):
    """A file of `size` bytes: the two-word header, then `text`, then padding."""
    body = struct.pack("<II", stack, start) + text
    return body + bytes(size - len(body))


def test_a_nanovna_h_file_is_accepted():
    check_firmware(program())


def test_an_empty_file_is_refused():
    with pytest.raises(FirmwareError, match="empty"):
        check_firmware(b"")


def test_a_file_filling_the_whole_96_kb_program_area_is_accepted():
    check_firmware(program(size=98304))


def test_one_byte_more_is_refused_because_it_would_overwrite_the_calibration():
    with pytest.raises(FirmwareError, match="calibration"):
        check_firmware(program(size=98305))


def test_a_nanovna_h4_file_is_refused():
    h4 = program(start=0x080001A1, size=90076, text=H4_PLATFORM)
    with pytest.raises(FirmwareError, match="H4"):
        check_firmware(h4)


def test_a_file_that_doesnt_name_the_h_chip_is_refused():
    with pytest.raises(FirmwareError, match="NanoVNA-H"):
        check_firmware(program(text=b"Some other gadget's firmware\x00"))


def test_the_dfu_download_instead_of_the_bin_is_refused():
    # NanoVNA-D's release .dfu file starts "DfuSe\x01" (v1.2.46, read 2026-12-13), then the program.
    dfu = b"DfuSe\x01Sv\x01\x00\x01Target" + program(size=95528)[: 95843 - 16]
    with pytest.raises(FirmwareError, match="doesn't start like"):
        check_firmware(dfu)


@pytest.mark.parametrize("stack", [0x20004000, 0x20000004])
def test_a_stack_at_the_edges_of_the_16_kb_of_ram_is_accepted(stack):
    check_firmware(program(stack=stack))


@pytest.mark.parametrize("stack", [0x20004004, 0x20000000, 0x00000000, 0xFFFFFFFF])
def test_a_stack_outside_the_ram_is_refused(stack):
    with pytest.raises(FirmwareError, match="doesn't start like"):
        check_firmware(program(stack=stack))


@pytest.mark.parametrize("start", [
    0x080000C0,                # even: not Thumb code
    0x08000000 + 95528 + 1,    # just past the end of the file
    0x00000101,                # not in flash at all
    0x07FFFFFF,                # just before flash
])
def test_a_start_address_that_cant_be_the_program_is_refused(start):
    with pytest.raises(FirmwareError, match="doesn't start like"):
        check_firmware(program(start=start))


def test_the_last_odd_address_inside_the_file_is_accepted():
    check_firmware(program(start=0x08000000 + 95528 - 1))


@pytest.mark.parametrize("size", [1, 4, 7, 8])
def test_a_file_too_short_to_hold_a_program_is_refused(size):
    with pytest.raises(FirmwareError, match="doesn't start like"):
        check_firmware(struct.pack("<II", 0x20000100, 0x080000C1)[:size])


# --- a Matchet release: the file must match the release's published SHA-256 ------------------

# program()'s SHA-256, from `shasum -a 256` (2026-12-13), not from the code under test.
PROGRAM_SHA256 = "436c491a7e36f57e618e5c9bda7b58d4e92f7f1ef168c9e6bbbcd0c3f3525fd0"


@pytest.mark.parametrize("published", [PROGRAM_SHA256, PROGRAM_SHA256.upper()])
def test_a_release_file_matching_its_published_checksum_is_accepted(published):
    check_firmware(program(), expected_sha256=published)


def test_a_release_file_with_a_different_checksum_is_refused():
    changed = program()[:-1] + b"\x01"   # one byte different: a damaged or swapped download
    with pytest.raises(FirmwareError, match="checksum"):
        check_firmware(changed, expected_sha256=PROGRAM_SHA256)
