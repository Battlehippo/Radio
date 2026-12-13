"""The DFU adapter at the USB control-transfer level, against a simulated STM32 bootloader
that follows ST's AN3156 Rev 19 (see SimulatedBootloader). Plan test point 3."""

import pytest
from fakes import FakeDfu, SimulatedBootloader, stock_memory

from matchet.dfuse import DfuSeDevice
from matchet.flasher import DfuError

PAGE_AT = 0x08000800  # the second 2 KB page


def test_erasing_a_page_sends_0x41_and_the_address_lsb_first_then_waits_for_the_chip():
    chip = SimulatedBootloader()
    DfuSeDevice(chip).erase_page(PAGE_AT)
    assert chip.requests[0] == ("out", 1, 0, bytes([0x41, 0x00, 0x08, 0x00, 0x08]))
    assert chip.memory[0x800:0x1000] == b"\xff" * 2048
    assert chip.memory[:0x800] == stock_memory()[:0x800]   # the page before is untouched


def erased_chip():
    return SimulatedBootloader(memory=b"\xff" * (128 * 1024))


def test_writing_more_than_one_transfer_lands_every_byte_in_place():
    chip, data = erased_chip(), bytes(range(256)) * 19 + bytes(136)   # 5,000 bytes
    DfuSeDevice(chip).write(0x08000000, data)
    assert chip.memory[:5000] == data and chip.memory[5000:] == b"\xff" * (128 * 1024 - 5000)


def test_an_odd_length_is_padded_with_0xff_so_no_transfer_is_under_2_bytes():
    chip, data = erased_chip(), bytes([0x5A]) * 4097
    DfuSeDevice(chip).write(0x08000000, data)
    assert chip.memory[:4098] == data + b"\xff"


@pytest.mark.parametrize("address, length", [
    (0x08000000, 128 * 1024),   # a full backup
    (0x08000000, 95528),        # the read-back after installing a real-size build
    (0x08000802, 2),            # the smallest read, not at a page start
])
def test_reading_returns_exactly_the_bytes_asked_for(address, length):
    chip = SimulatedBootloader()
    at = address - 0x08000000
    assert DfuSeDevice(chip).read(address, length) == stock_memory()[at:at + length]


def test_leaving_starts_the_firmware_from_the_start_of_flash_even_after_writing_elsewhere():
    chip = erased_chip()
    device = DfuSeDevice(chip)
    device.write(0x08010000, bytes(4096))   # the pointer is now near 0x08010800
    device.leave()
    assert chip.jumped_to == 0x08000004     # pointer + 4: where the reset address is (AN3156 5.5)
    # An empty download, then one status request (block 2, as dfu-util's dfuse_do_leave sends).
    assert chip.requests[-2:] == [("out", 1, 2, b""), ("in", 3, 0, 6)]


@pytest.mark.parametrize("dnload, status, says", [
    (2, 0x03, "write"),     # errWRITE on the data transfer (the 1st DNLOAD sets the address)
    (1, 0x08, "address"),   # errADDRESS on the Set Address Pointer command
    (2, 0x0E, "0x0e"),      # errUNKNOWN: no plain name, so the code
])
def test_a_status_error_from_the_chip_is_raised_with_its_meaning(dnload, status, says):
    chip = erased_chip()
    chip.status_after = {dnload: status}
    with pytest.raises(DfuError, match=says):
        DfuSeDevice(chip).write(0x08000000, bytes(16))


class ShortStatusChip(SimulatedBootloader):
    def control_in(self, request, value, length):
        reply = super().control_in(request, value, length)
        return reply[:3] if request == self.GETSTATUS else reply


def test_a_short_status_reply_is_a_clear_error_not_a_crash():
    with pytest.raises(DfuError, match="status reply"):
        DfuSeDevice(ShortStatusChip()).erase_page(PAGE_AT)


def test_it_waits_the_time_the_chip_asks_for_while_busy():
    waits = []
    DfuSeDevice(SimulatedBootloader(poll_ms=25), sleep=waits.append).erase_page(PAGE_AT)
    assert waits == [0.025]


def test_the_memory_layout_is_the_dfu_interface_name():
    assert DfuSeDevice(SimulatedBootloader(name="@Internal Flash  /0x08000000/064*002Kg")).memory_layout() == (
        "@Internal Flash  /0x08000000/064*002Kg")


def test_a_short_status_reply_when_leaving_is_a_clear_error_too():
    class ShortOnLeave(SimulatedBootloader):
        def control_in(self, request, value, length):
            reply = super().control_in(request, value, length)
            return reply[:2] if self.state == self.MANIFEST else reply
    with pytest.raises(DfuError, match="status reply"):
        DfuSeDevice(ShortOnLeave()).leave()


# --- the flasher through this adapter, end to end against the simulated chip ------------------

def test_install_then_restore_end_to_end(tmp_path):
    from test_flasher_file import program

    from matchet.flasher import Flasher
    chip = SimulatedBootloader()
    firmware = program()
    flasher = Flasher(DfuSeDevice(chip))

    flasher.install(firmware, backup_dir=tmp_path)
    assert chip.memory[:len(firmware)] == firmware
    assert chip.memory[0x18000:] == stock_memory()[0x18000:]   # calibration untouched
    assert chip.jumped_to == 0x08000004

    (backup,) = tmp_path.glob("*.bin")
    chip.state = chip.IDLE                  # back in DFU, as after holding the jog at power-on
    flasher.restore(backup, backup_dir=tmp_path / "before-restore")
    assert chip.memory == stock_memory()
    assert chip.forbidden == []             # no mass erase, read unprotect, or write outside flash


def test_a_chip_stuck_busy_gives_up_with_an_error_instead_of_hanging():
    class StuckBusy(SimulatedBootloader):
        def control_in(self, request, value, length):
            reply = super().control_in(request, value, length)
            if request == self.GETSTATUS:
                self.state = self.DNBUSY
                return reply[:1] + (100).to_bytes(3, "little") + bytes([self.DNBUSY, 0])
            return reply
    waits = []
    with pytest.raises(DfuError, match="stopped answering"):
        DfuSeDevice(StuckBusy(), sleep=waits.append).erase_page(PAGE_AT)
    assert sum(waits) <= 60   # gives up within a minute of the chip's own requested waits
