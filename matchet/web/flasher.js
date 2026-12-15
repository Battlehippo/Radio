// Installing Matchet firmware on a 2.8" NanoVNA-H from the browser (docs/plans/web-flasher.md): a port of
// the desktop flasher's checks (src/matchet/flasher.py) and its DFU protocol (src/matchet/dfuse.py, after
// ST's AN3156) to WebUSB. No page code here: page.js drives it, the tests drive it with a simulated
// bootloader (tests/web/fake-usb.js).

export const FLASH_START = 0x08000000;
export const FLASH_SIZE = 128 * 1024;    // the STM32F072's flash
export const PROGRAM_SIZE = 96 * 1024;   // the program; NanoVNA-D keeps settings and calibration after it
export const PAGE_SIZE = 2048;
const RAM_START = 0x20000000, RAM_END = RAM_START + 16 * 1024;
export const DFU_FILTER = {vendorId: 0x0483, productId: 0xdf11};  // the STM32 bootloader in DFU mode

export class DfuError extends Error {}    // the USB side failed: unplugged, an error status, no answer
export class CheckError extends Error {}  // a check refused: nothing was written

const text = (bytes) => new TextDecoder("latin1").decode(bytes);

// --- the checks (flasher.py) ----------------------------------------------------------------------------

// The flash size in a DfuSe memory description such as "@Internal Flash  /0x08000000/064*002Kg"
// (64 pages of 2 KB): null unless it describes flash starting at 0x08000000.
export function flashSize(layout) {
  const m = /^@Internal Flash\s*\/0x08000000\/(.*)$/.exec(layout || "");
  if (!m) return null;
  let total = 0;
  for (const part of m[1].split(",")) {
    const p = /^(\d+)\*(\d+)([KM ])[a-g]$/.exec(part.trim());
    if (!p) return null;
    total += Number(p[1]) * Number(p[2]) * (p[3] === "K" ? 1024 : p[3] === "M" ? 1024 * 1024 : 1);
  }
  return total;
}

// What a program for the 2.8" NanoVNA-H looks like. `what` names it in messages ("This file", "The
// firmware on this NanoVNA").
function checkProgram(data, what) {
  try {
    checkProgramParts(data, what);
  } catch (e) {
    throw new CheckError(`${e.message} Nothing was written.`);
  }
}

function checkProgramParts(data, what) {
  if (data.length < 8) throw new CheckError(`${what} is too short to be NanoVNA-H firmware.`);
  const stack = new DataView(data.buffer, data.byteOffset, 8).getUint32(0, true);
  if (stack <= RAM_START || stack > RAM_END)
    throw new CheckError(`${what} doesn't start like a NanoVNA-H program.`);
  const all = text(data);
  if (all.includes("STM32F303"))
    throw new CheckError(`${what} is for the 4" NanoVNA-H4 (STM32F303 chip), not the 2.8" NanoVNA-H.`);
  if (!all.includes("STM32F072")) throw new CheckError(`${what} doesn't name the 2.8" H's STM32F072 chip.`);
}

// The published firmware file, before any USB traffic (criterion 5).
export async function checkFirmware(data, expectedSha256) {
  const sha = await sha256(data);
  if (sha !== expectedSha256)
    throw new CheckError("The firmware file doesn't match its published SHA-256: it may be damaged or " +
                         "altered. Nothing was written. Reload the page and try again.");
  if (data.length > PROGRAM_SIZE)
    throw new CheckError(`The firmware file is ${data.length.toLocaleString("en-US")} bytes, more than the ` +
                         "96 KB program area. Nothing was written.");
  checkProgram(data, "The firmware file");
}

// What's on the NanoVNA now (criterion 3): its program area must be NanoVNA firmware for the F072.
export function checkInstalled(flash) {
  const program = flash.subarray(0, PROGRAM_SIZE);
  if (program.every((b) => b === 0xff))
    throw new CheckError("This chip's program area is blank, so the page can't confirm it's a NanoVNA-H. " +
                         "Nothing was written. To recover a NanoVNA-H, use the Matchet desktop app.");
  checkProgram(program, "The firmware on this device");
  if (!text(program).includes("NanoVNA"))
    throw new CheckError("The firmware on this device isn't NanoVNA firmware. Nothing was written: this " +
                         "page only installs on a 2.8\" NanoVNA-H.");
}

export async function sha256(data) {
  const digest = await crypto.subtle.digest("SHA-256", data);
  return [...new Uint8Array(digest)].map((b) => b.toString(16).padStart(2, "0")).join("");
}

// --- the DFU protocol (dfuse.py) -------------------------------------------------------------------------

const DNLOAD = 1, UPLOAD = 2, GETSTATUS = 3, CLRSTATUS = 4, ABORT = 6;
const IDLE = 2, DNBUSY = 4, DNLOAD_IDLE = 5, MANIFEST = 7, UPLOAD_IDLE = 9, ERROR = 10;
const SET_ADDRESS = 0x21, ERASE = 0x41;  // DfuSe commands (AN3156 5.2, 5.3); never mass erase
const MAX_TRANSFER = 2048;
const STATUS = {1: "the chip refused the target", 3: "a write failed", 4: "an erase failed",
                5: "flash wasn't erased", 6: "programming failed", 7: "verifying failed",
                8: "the address was refused"};

// `usb`: controlOut(request, value, data), controlIn(request, value, length) -> Uint8Array, and
// interfaceName(). webUsb() makes one from a WebUSB device; the tests give a simulated bootloader.
export class DfuSe {
  constructor(usb, sleep = (ms) => new Promise((r) => setTimeout(r, ms))) {
    this.usb = usb;
    this.sleep = sleep;
  }

  // To dfuIDLE first, as dfu-util does: a real NanoVNA-H came up in DFU mode in dfuERROR (2026-12-13).
  async start() {
    let state;
    for (let i = 0; i < 3; i++) {
      state = (await this.statusReply())[4];
      if (state === IDLE) return;
      if (state === ERROR) await this.usb.controlOut(CLRSTATUS, 0);
      else if (state === DNLOAD_IDLE || state === UPLOAD_IDLE) await this.usb.controlOut(ABORT, 0);
      else break;
    }
    throw new DfuError(`The NanoVNA's DFU mode isn't ready (state ${state}). Switch it off, back into DFU ` +
                       "mode, and try again.");
  }

  memoryLayout() { return this.usb.interfaceName(); }

  async erasePage(address) { await this.command(ERASE, address); }

  async write(address, data) {
    if (data.length % 2) data = Uint8Array.of(...data, 0xff);  // halfwords; 0xFF is erased flash
    for (let at = 0; at < data.length; at += MAX_TRANSFER) {
      await this.command(SET_ADDRESS, address + at);
      await this.usb.controlOut(DNLOAD, 2, data.subarray(at, at + MAX_TRANSFER));  // always block 2
      await this.wait();
    }
  }

  async read(address, length, progress = () => {}) {
    const size = Math.max(2, Math.min(length, MAX_TRANSFER));
    await this.command(SET_ADDRESS, address);
    await this.usb.controlOut(ABORT, 0);
    const out = new Uint8Array(Math.ceil(length / size) * size);
    for (let n = 0; n * size < length; n++) {
      out.set(await this.usb.controlIn(UPLOAD, 2 + n, size), n * size);
      progress((n + 1) * size / length);
    }
    await this.usb.controlOut(ABORT, 0);
    return out.subarray(0, length);
  }

  // Start the firmware: point at the start of flash, an empty download, one status (AN3156 5.5).
  async leave() {
    await this.command(SET_ADDRESS, FLASH_START);
    await this.usb.controlOut(DNLOAD, 2, new Uint8Array(0));
    const [, state] = await this.status();
    if (state !== MANIFEST)
      throw new DfuError(`The NanoVNA didn't leave DFU mode (state ${state}). Switch it off and on.`);
  }

  async command(code, address) {  // runs when the status is asked for (AN3156 5.2-5.3)
    const data = new Uint8Array(5);
    data[0] = code;
    new DataView(data.buffer).setUint32(1, address, true);
    await this.usb.controlOut(DNLOAD, 0, data);
    await this.wait();
  }

  async statusReply() {
    const reply = await this.usb.controlIn(GETSTATUS, 0, 6);
    if (reply.length !== 6) throw new DfuError(`The NanoVNA's status reply was ${reply.length} bytes, not 6.`);
    return reply;
  }

  async status() {  // [milliseconds to wait, state]; an error status throws
    const reply = await this.statusReply();
    if (reply[0]) {
      await this.usb.controlOut(CLRSTATUS, 0);
      throw new DfuError(`The NanoVNA reported an error: ${STATUS[reply[0]] || `status ${reply[0]}`}.`);
    }
    return [reply[1] | reply[2] << 8 | reply[3] << 16, reply[4]];
  }

  async wait() {  // until not busy; a minute of the chip's own waits means it hung
    let waited = 0;
    for (let i = 0; i < 10000; i++) {
      const [ms, state] = await this.status();
      if (state !== DNBUSY) return state;
      if (waited + ms > 60000) break;
      await this.sleep(ms);
      waited += ms;
    }
    throw new DfuError("The NanoVNA stopped answering in DFU mode. Switch it off, back into DFU mode, " +
                       "and try again.");
  }
}

// A WebUSB device as `usb` above. Its interface's name is the memory layout. USB errors (unplugged...)
// become DfuError, so the page's messages stay in plain words.
export async function webUsb(device) {
  const fail = (e) => { throw new DfuError(`USB error: ${e.message}`); };
  await device.open().catch(fail);
  if (device.configuration === null) await device.selectConfiguration(1).catch(fail);
  const iface = device.configuration.interfaces[0];
  await device.claimInterface(iface.interfaceNumber).catch(fail);
  const setup = {requestType: "class", recipient: "interface", index: iface.interfaceNumber};
  return {
    interfaceName: () => iface.alternates[0].interfaceName || "",
    async controlOut(request, value, data = new Uint8Array(0)) {
      const r = await device.controlTransferOut({...setup, request, value}, data).catch(fail);
      if (r.status !== "ok") throw new DfuError(`USB error: ${r.status}`);
    },
    async controlIn(request, value, length) {
      const r = await device.controlTransferIn({...setup, request, value}, length).catch(fail);
      if (r.status !== "ok") throw new DfuError(`USB error: ${r.status}`);
      return new Uint8Array(r.data.buffer, r.data.byteOffset, r.data.byteLength);
    },
    close: () => device.close().catch(() => {}),
  };
}

// --- the steps (flasher.py's Flasher) --------------------------------------------------------------------

// Check the chip, read all 128 KB, check its firmware (criteria 2-3). Returns the backup.
export async function readBackup(dfu, progress = () => {}) {
  if (flashSize(dfu.memoryLayout()) !== FLASH_SIZE)
    throw new CheckError("This isn't a 2.8\" NanoVNA-H in DFU mode: its chip's memory doesn't match. " +
                         "Nothing was written.");
  await dfu.start();
  const flash = await dfu.read(FLASH_START, FLASH_SIZE, progress);
  if (flash.length !== FLASH_SIZE) throw new DfuError("The backup came back short. Nothing was written.");
  checkInstalled(flash);
  return flash;
}

// Erase only the program's pages, write, read back, leave (criterion 6).
export async function install(dfu, firmware, step = () => {}) {
  step("Erasing the program area…");
  for (let page = FLASH_START; page < FLASH_START + firmware.length; page += PAGE_SIZE) await dfu.erasePage(page);
  step("Writing the firmware…");
  await dfu.write(FLASH_START, firmware);
  step("Checking what was written…");
  const written = await dfu.read(FLASH_START, firmware.length);
  if (written.length !== firmware.length || written.some((b, i) => b !== firmware[i]))
    throw new DfuError("What was written doesn't read back the same.");
  step("Restarting the NanoVNA…");
  await dfu.leave();
}
