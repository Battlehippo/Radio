"""The STM32 bootloader's USB DFU protocol ("DfuSe"), as ST's AN3156 Rev 19 (Sept 2026) describes it.

`usb` is the USB side: control_out(request, value, data), control_in(request, value, length) and
interface_name(). The real one (pyusb) is thin and checked on hardware; tests use a simulated
bootloader. There's deliberately no mass erase, read unprotect or option-byte write here."""

import time

from matchet.flasher import FLASH_START, DfuError

# DFU class requests (AN3156 table 3).
DNLOAD, UPLOAD, GETSTATUS, CLRSTATUS, ABORT = 1, 2, 3, 4, 6
# States (DFU 1.1, as in dfu-util's usb_dfu.h).
IDLE, DNBUSY, DNLOAD_IDLE, MANIFEST, UPLOAD_IDLE, ERROR = 2, 4, 5, 7, 9, 10

# bStatus codes (DFU 1.1, dfu-util's usb_dfu.h) the bootloader may report, in plain words.
STATUS = {0x01: "the chip refused the target", 0x03: "a write failed", 0x04: "an erase failed",
          0x05: "flash wasn't erased", 0x06: "programming failed", 0x07: "verifying failed",
          0x08: "the address was refused"}

SET_ADDRESS, ERASE = 0x21, 0x41  # DfuSe commands: DNLOAD with wValue 0 (AN3156 5.2, 5.3)
MAX_TRANSFER = 2048  # bytes per read or write in flash (AN3156 4.1, 5.1)


class DfuSeDevice:
    def __init__(self, usb, sleep=time.sleep):
        self.usb = usb
        self.sleep = sleep

    def start(self) -> None:
        """Get the chip to dfuIDLE before anything else, as dfu-util does at start (main.c): clear an
        error, abort a transfer left half-done. A real NanoVNA-H came up in DFU mode in dfuERROR
        (status 0x0A) and refused every command until cleared (hand test 2026-12-13)."""
        for _ in range(3):
            reply = self.usb.control_in(GETSTATUS, 0, 6)
            if len(reply) != 6:
                raise DfuError(f"The NanoVNA's status reply was {len(reply)} bytes, not 6.")
            state = reply[4]
            if state == IDLE:
                return
            if state == ERROR:
                self.usb.control_out(CLRSTATUS, 0)
            elif state in (DNLOAD_IDLE, UPLOAD_IDLE):
                self.usb.control_out(ABORT, 0)
            else:
                break
        raise DfuError(f"The NanoVNA's DFU mode isn't ready (state {state}). Switch it off, back into DFU "
                       "mode, and try again.")

    def memory_layout(self) -> str:
        """The DFU interface's name describes the memory, e.g. "@Internal Flash  /0x08000000/064*002Kg"."""
        return self.usb.interface_name()

    def erase_page(self, address: int) -> None:
        self._command(bytes([ERASE]) + address.to_bytes(4, "little"))

    def write(self, address: int, data: bytes) -> None:
        """Write in 2 KB transfers. The address comes from pointer + (wBlockNum - 2) x this transfer's
        length, so a shorter last transfer would land wrong with blocks 2, 3, 4...: like dfu-util, set
        the pointer before each transfer and always send block 2."""
        if len(data) % 2:
            data += b"\xff"   # flash is written in 2-byte halfwords; 0xFF is what erased flash holds
        for at in range(0, len(data), MAX_TRANSFER):
            self._set_address(address + at)
            self.usb.control_out(DNLOAD, 2, data[at:at + MAX_TRANSFER])
            self._wait()

    def read(self, address: int, length: int) -> bytes:
        """Read from the idle state (AN3156 4.1) in blocks 2, 3, 4... of one fixed size, so the address
        formula holds for every block; the last block may read past `length` and is cut."""
        size = max(2, min(length, MAX_TRANSFER))   # 2 to 2048 bytes per transfer
        self._set_address(address)
        self._to_idle()
        data = b"".join(self.usb.control_in(UPLOAD, 2 + n, size) for n in range(-(-length // size)))
        self._to_idle()   # back to idle, ready for the next command
        return data[:length]

    def leave(self) -> None:
        """Start the firmware: the chip jumps to the pointer + 4, so point it at the start of flash first,
        then an empty download and one status request (AN3156 5.5; block 2 as dfu-util sends)."""
        self._set_address(FLASH_START)
        self.usb.control_out(DNLOAD, 2, b"")
        _, state = self._status()
        if state != MANIFEST:
            raise DfuError(f"The NanoVNA didn't leave DFU mode (state {state}). Switch it off and on.")

    def _to_idle(self) -> None:
        self.usb.control_out(ABORT, 0)

    def _set_address(self, address: int) -> None:
        self._command(bytes([SET_ADDRESS]) + address.to_bytes(4, "little"))

    def _command(self, data: bytes) -> None:
        """A DfuSe command runs only when the status is asked for (AN3156 5.2-5.3)."""
        self.usb.control_out(DNLOAD, 0, data)
        self._wait()

    def _status(self) -> tuple[int, int]:
        """One status request: (milliseconds to wait, state). An error status raises DfuError."""
        reply = self.usb.control_in(GETSTATUS, 0, 6)
        if len(reply) != 6:
            raise DfuError(f"The NanoVNA's status reply was {len(reply)} bytes, not 6.")
        if reply[0]:
            self.usb.control_out(CLRSTATUS, 0)   # out of the error state, for another try
            raise DfuError(f"The NanoVNA reported an error: {STATUS.get(reply[0], f'status {reply[0]:#04x}')}.")
        # bStatus, bwPollTimeout (3 bytes, lowest first), bState, iString (dfu-util dfu.c)
        return int.from_bytes(reply[1:4], "little"), reply[4]

    def _wait(self) -> int:
        """Ask for the status until the chip isn't busy; returns its state. A page erase or a 2 KB write
        takes milliseconds, so a chip still busy after a minute of its own requested waits (or 10,000
        asks) has hung: give up rather than wait forever."""
        waited = 0.0
        for _ in range(10_000):
            poll_ms, state = self._status()
            if state != DNBUSY:
                return state
            if waited + poll_ms / 1000 > 60:
                break
            self.sleep(poll_ms / 1000)
            waited += poll_ms / 1000
        raise DfuError("The NanoVNA stopped answering in DFU mode. Switch it off, back into DFU mode, "
                       "and try again.")
