# Draft: report to NanoVNA-D (not posted)

For https://github.com/DiSlord/NanoVNA-D/issues. Review before posting. **Before posting:** retest with the
official 1.2.46 release binary. We only tested NanoVNA-D built from the v1.2.46 source with
gcc-arm-none-eabi 8-2018-q4.

---

**Title:** `capture` over USB locks up the NanoVNA-H (USB gone, buttons dead) within a few tries

**Hardware:** NanoVNA-H 2.8" (STM32F072). **Firmware:** 1.2.46, built from the v1.2.46 source
(`make TARGET=F072`). **Host:** macOS 27.2.1, pyserial 3.5, USB CDC (`/dev/cu.usbmodem…`).

**Steps:** send `capture` repeatedly and read each reply in full (echo, 153,600 bytes, prompt). Script below.

**Expected:** every capture completes.

**Actual:** within 1 to 24 captures, the transfer stops partway (e.g. after 72,969 of 153,613 bytes).
After that the unit doesn't answer USB at all. Unplugging and replugging the cable doesn't bring it back:
the Mac no longer sees a USB device. The jog switch does nothing. Only a power cycle recovers it.

**Narrowing (each change tested on the same unit, each still locked up):**
- the command always run on the sweep thread (no `CMD_RUN_IN_UI`)
- 2 s between captures
- the 1,280-byte `shell_write` split into 64-byte writes
- `READ_ROWS 1` instead of 2

**Doesn't lock up:**
- `capture rle` x200. It reads the whole screen the same way but sends only a few bytes per row.
- `data 0` + `frequencies` x700, about 2.6 MB of text.

That points at the USB output path under a long, fast binary send rather than at the LCD read. We haven't
been able to look inside with a debugger.

**Repro script** (Python 3, `pip install pyserial`; replace the port name with yours):

```python
import serial, time
PORT = "/dev/cu.usbmodem4001"
N = 153600  # 320 x 240 x 2
s = serial.Serial(PORT, 115200, timeout=5)
s.write(b"\r"); time.sleep(0.2); s.reset_input_buffer()
for i in range(1, 101):
    s.write(b"capture\r")
    want = len(b"capture\r\n") + N + len(b"ch> ")
    got = b""
    while len(got) < want:
        chunk = s.read(want - len(got))
        if not chunk:
            raise SystemExit(f"capture {i} stopped after {len(got)} of {want} bytes")
        got += chunk
print("100 captures OK")
```
