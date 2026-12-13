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


class SimulatedBootloader:
    """The STM32 bootloader's DFU side, at the USB control-transfer level, following AN3156 Rev 19
    (Sept 2026) and the DFU 1.1 status layout dfu-util reads (dfu.c dfu_get_status, read 2026-12-13):
    a DNLOAD command takes effect only at the next GETSTATUS; read/write address = pointer +
    (wBlockNum - 2) x length; 2-2048 bytes per transfer; a 0-length DNLOAD then GETSTATUS leaves DFU
    and jumps to pointer + 4. Records what a test must check never happens (mass erase, read
    unprotect, option bytes)."""

    DNLOAD, UPLOAD, GETSTATUS, CLRSTATUS, ABORT = 1, 2, 3, 4, 6
    IDLE, DNLOAD_SYNC, DNBUSY, DNLOAD_IDLE, MANIFEST, UPLOAD_IDLE, ERROR = 2, 3, 4, 5, 7, 9, 10

    def __init__(self, memory=None, name=FakeDfu.LAYOUT, poll_ms=0, status_after=None, state=2, error_status=0):
        self.memory = bytearray(memory if memory is not None else stock_memory())
        self.name = name
        self.poll_ms = poll_ms
        self.status_after = status_after or {}  # nth DNLOAD -> bStatus to report (e.g. 0x03 errWRITE)
        # A real NanoVNA-H just put in DFU mode reported state 10 (dfuERROR), status 0x0A (hand test
        # 2026-12-13): state=10, error_status=0x0A starts the same way.
        self.state, self.error_status = state, error_status
        self.pointer = FakeDfu.START
        self.pending = None  # (wValue, data) waiting for GETSTATUS
        self.dnloads = 0
        self.forbidden = []   # mass erase, read unprotect, writes outside flash
        self.jumped_to = None
        self.requests = []

    def interface_name(self):
        return self.name

    def control_out(self, request, value, data=b""):
        self.requests.append(("out", request, value, bytes(data)))
        if request == self.DNLOAD:
            if self.state not in (self.IDLE, self.DNLOAD_IDLE):
                self._stall()
            self.dnloads += 1
            self.pending = (value, bytes(data))
            self.state = self.DNLOAD_SYNC
        elif request == self.ABORT:
            self.state, self.pending = self.IDLE, None
        elif request == self.CLRSTATUS:
            self.state, self.error_status = self.IDLE, 0
        else:
            raise AssertionError(f"unexpected request {request}")

    def control_in(self, request, value, length):
        self.requests.append(("in", request, value, length))
        if request == self.GETSTATUS:
            assert length == 6
            status = self.error_status if self.state == self.ERROR else 0
            if self.state == self.DNLOAD_SYNC:
                status = self.status_after.get(self.dnloads, 0)
                if status:
                    self.state = self.ERROR
                else:
                    self._execute(*self.pending)
            elif self.state == self.DNBUSY:
                self.state = self.DNLOAD_IDLE
            return bytes([status]) + self.poll_ms.to_bytes(3, "little") + bytes([self.state, 0])
        if request == self.UPLOAD:
            if self.state not in (self.IDLE, self.UPLOAD_IDLE):
                self._stall()
            assert value >= 2 and 2 <= length <= 2048, (value, length)
            self.state = self.UPLOAD_IDLE
            at = self.pointer + (value - 2) * length - FakeDfu.START
            return bytes(self.memory[at:at + length])
        raise AssertionError(f"unexpected request {request}")

    def _stall(self):
        """What the real chip does with a request it won't take in its state (hand test 2026-12-13)."""
        from matchet.flasher import DfuError
        raise DfuError("USB error: [Errno 32] Pipe error")

    def _execute(self, value, data):
        self.state = self.DNBUSY
        if not data:   # leave DFU: AN3156 fig. 5 checks wLength > 0 whatever wBlockNum
            self.state = self.MANIFEST
            self.jumped_to = self.pointer + 4
        elif value == 0 and data[0] == 0x21 and len(data) == 5:
            self.pointer = int.from_bytes(data[1:], "little")
        elif value == 0 and data[0] == 0x41 and len(data) == 5:
            page = int.from_bytes(data[1:], "little") - FakeDfu.START
            page -= page % FakeDfu.PAGE
            self.memory[page:page + FakeDfu.PAGE] = b"\xff" * FakeDfu.PAGE
        elif value == 0:
            self.forbidden.append(data)        # mass erase (0x41 alone), read unprotect (0x92), ...
        else:
            assert 2 <= len(data) <= 2048, len(data)
            address = self.pointer + (value - 2) * len(data)
            if not FakeDfu.START <= address < FakeDfu.START + FakeDfu.SIZE:
                self.forbidden.append(("write", address))
                return
            at = address - FakeDfu.START
            assert all(b == 0xFF for b in self.memory[at:at + len(data)]), f"unerased at {address:#x}"
            self.memory[at:at + len(data)] = data
