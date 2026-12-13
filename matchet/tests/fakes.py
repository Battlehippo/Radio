"""Test helpers: a fake serial port and the replies recorded from a real NanoVNA-H (firmware 1.2.43)."""

from pathlib import Path

import serial

FIXTURES = Path(__file__).parent / "fixtures"


def recorded(name):
    return (FIXTURES / f"{name}.bin").read_bytes()


class FakeLink:
    """Stands in for the serial port. Each command written gets its scripted reply, handed out
    a few bytes per read, as USB delivers it; b"" means the read timed out (nothing arrived)."""

    def __init__(self, replies, chunk=7):
        self.replies = replies  # command bytes (without \r) -> reply bytes
        self.chunk = chunk
        self.pending = b""
        self.written = []
        self.empty_reads = 0
        self.closed = False

    def write(self, data):
        self.written.append(data)
        self.pending += self.replies[data.removesuffix(b"\r")]
        return len(data)

    def read(self, size=1):
        n = min(size, self.chunk)
        out, self.pending = self.pending[:n], self.pending[n:]
        self.empty_reads += not out
        return out

    def close(self):
        self.closed = True


class UnpluggedLink(FakeLink):
    """A FakeLink whose USB cable is pulled the moment `unplug_on` is written: from then on every
    read and write fails the way pyserial fails when the port vanishes (SerialException)."""

    def __init__(self, replies, unplug_on, **kwargs):
        super().__init__(replies, **kwargs)
        self.unplug_on = unplug_on
        self.gone = False

    def write(self, data):
        if self.gone:
            raise serial.SerialException("write failed: [Errno 6] Device not configured")
        if data.removesuffix(b"\r").startswith(self.unplug_on):
            self.gone = True
            return len(data)
        return super().write(data)

    def read(self, size=1):
        if self.gone:
            raise serial.SerialException("read failed: [Errno 6] Device not configured")
        return super().read(size)


class FakeDfu:
    """Stands in for the STM32F072's DFU installer (USB 0483:df11): 128 KB of flash at 0x08000000,
    2 KB pages. Like real flash, a byte can only be written after its page is erased (to 0xFF), so a
    missed erase fails here too. `log` records every call in order. Give `fail_on` an operation name
    and a count to make that call raise DfuError, as an unplugged cable does."""

    START, SIZE, PAGE = 0x08000000, 128 * 1024, 2048
    # F072 flash description, as DfuSe reports it (verify on the user's unit: plan criterion 2).
    LAYOUT = "@Internal Flash  /0x08000000/064*002Kg"

    def __init__(self, memory=None, layout=LAYOUT, fail_on=None):
        from matchet.flasher import DfuError
        self.error = DfuError
        self.memory = bytearray(memory if memory is not None else stock_memory())
        self.layout = layout
        self.fail_on = fail_on  # (operation, nth call) -> raise on that call
        self.calls = {}
        self.log = []

    def _call(self, op, *args):
        self.log.append((op, *args))
        self.calls[op] = self.calls.get(op, 0) + 1
        if self.fail_on and self.fail_on == (op, self.calls[op]):
            raise self.error("USB error: device disconnected")

    def memory_layout(self):
        self._call("memory_layout")
        return self.layout

    def read(self, address, length):
        self._call("read", address, length)
        at = address - self.START
        return bytes(self.memory[at:at + length])

    def erase_page(self, address):
        self._call("erase_page", address)
        assert (address - self.START) % self.PAGE == 0, f"not a page start: {address:#x}"
        at = address - self.START
        self.memory[at:at + self.PAGE] = b"\xff" * self.PAGE

    def write(self, address, data):
        self._call("write", address, len(data))
        at = address - self.START
        if any(b != 0xFF for b in self.memory[at:at + len(data)]):
            raise AssertionError(f"wrote over unerased flash at {address:#x}")
        self.memory[at:at + len(data)] = data

    def leave(self):
        self._call("leave")


CAL_START = 0x08018000  # NanoVNA-D's settings and calibration: the last 32 KB


def stock_memory():
    """128 KB as on a NanoVNA-H: a program in the first 96 KB, then settings and calibration."""
    program = bytes((i * 7) % 251 for i in range(96 * 1024))
    calibration = bytes((i * 13 + 5) % 253 for i in range(32 * 1024))
    return program + calibration
