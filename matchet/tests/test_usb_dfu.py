"""The USB side of DFU mode (pyusb): what can be checked without hardware. The rest is
tests/test_hardware_dfu.py, with the NanoVNA in DFU mode."""

import pytest
import usb.core

from matchet.flasher import DfuError
from matchet.usb_dfu import open_dfu


def test_no_nanovna_in_dfu_mode_is_a_clear_error():
    with pytest.raises(DfuError, match="No NanoVNA in DFU mode"):
        open_dfu(find=lambda **_: None)


def test_it_only_looks_for_the_stm32_dfu_installer():
    asked = {}

    def find(**kwargs):
        asked.update(kwargs)
        return None
    with pytest.raises(DfuError):
        open_dfu(find=find)
    assert (asked["idVendor"], asked["idProduct"]) == (0x0483, 0xDF11)


def test_a_usb_error_becomes_a_dfu_error_the_flasher_understands():
    class Unplugged:
        def ctrl_transfer(self, *args, **kwargs):
            raise usb.core.USBError("No such device (it may have been disconnected)")
    from matchet.usb_dfu import UsbDfu
    with pytest.raises(DfuError, match="disconnected"):
        UsbDfu(Unplugged()).control_in(3, 0, 6)
