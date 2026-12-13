"""The USB side of the STM32's DFU mode, through pyusb and the libusb that libusb-package bundles (so
nothing else needs installing). Deliberately thin: the protocol is in dfuse.py, tested against a
simulated bootloader; this part is checked on the real NanoVNA (tests/test_hardware_dfu.py)."""

import usb.core
import usb.util

from matchet.dfuse import DfuSeDevice
from matchet.flasher import DfuError

DFU_ID = (0x0483, 0xDF11)  # the STM32 bootloader in DFU mode (AN3156)
# Control request types (AN3156 table 3): 00100001b host to device, 10100001b device to host.
OUT, IN = 0x21, 0xA1
INTERFACE = 0
FLASH_ALT = 0  # alternate setting 0 is the internal flash; the option bytes are another, never chosen
TIMEOUT_MS = 5000


class UsbDfu:
    """control_out / control_in / interface_name for DfuSeDevice, with USB errors as DfuError."""

    def __init__(self, device):
        self.device = device

    def control_out(self, request: int, value: int, data: bytes = b"") -> None:
        self._transfer(OUT, request, value, data)

    def control_in(self, request: int, value: int, length: int) -> bytes:
        return bytes(self._transfer(IN, request, value, length))

    def interface_name(self) -> str:
        try:
            alt = self.device.get_active_configuration()[(INTERFACE, FLASH_ALT)]
            return usb.util.get_string(self.device, alt.iInterface) or ""
        except (usb.core.USBError, ValueError) as error:
            raise DfuError(f"Couldn't read the NanoVNA's DFU description ({error}).") from error

    def _transfer(self, request_type, request, value, data_or_length):
        try:
            return self.device.ctrl_transfer(request_type, request, value, INTERFACE, data_or_length, TIMEOUT_MS)
        except usb.core.USBError as error:
            raise DfuError(f"USB error: {error}") from error


def open_dfu(find=None) -> DfuSeDevice:
    """The NanoVNA in DFU mode (USB 0483:df11), its internal-flash interface selected."""
    find = find or usb.core.find   # looked up now, not at import (the tests' no-real-USB guard)
    try:
        import libusb_package
        backend = libusb_package.get_libusb1_backend()
    except Exception as error:   # the bundled libusb missing or unloadable: say so plainly
        raise DfuError(f"Couldn't load the USB library (libusb) for DFU mode: {error}") from error
    device = find(idVendor=DFU_ID[0], idProduct=DFU_ID[1], backend=backend)
    if device is None:
        raise DfuError("No NanoVNA in DFU mode found. Check the USB cable, and that the screen is white.")
    try:
        device.set_configuration()
        device.set_interface_altsetting(interface=INTERFACE, alternate_setting=FLASH_ALT)
    except usb.core.USBError as error:
        raise DfuError(f"Couldn't open the NanoVNA in DFU mode ({error}).") from error
    dfu = DfuSeDevice(UsbDfu(device))
    dfu.start()   # the NanoVNA-H comes up in dfuERROR: clear it first
    return dfu
