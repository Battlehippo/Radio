// A simulated STM32 bootloader behind a fake navigator.usb, for the web flasher's page tests: the JavaScript
// port of tests/fakes.py's SimulatedBootloader (AN3156: a DNLOAD command runs at the next GETSTATUS;
// address = pointer + (wBlockNum - 2) x length; a 0-length DNLOAD leaves DFU). Set window.__dfuSetup
// before this runs; the test reads window.__dfu afterwards.
(() => {
  const setup = window.__dfuSetup || {};
  const START = 0x08000000, SIZE = 128 * 1024, PAGE = 2048;
  const DNLOAD = 1, UPLOAD = 2, GETSTATUS = 3, CLRSTATUS = 4, ABORT = 6;
  const IDLE = 2, DNLOAD_SYNC = 3, DNBUSY = 4, DNLOAD_IDLE = 5, MANIFEST = 7, UPLOAD_IDLE = 9, ERROR = 10;

  // What's on the chip: "nanovna" (as a real 2.8" H: a stack pointer in RAM, the firmware's own words,
  // then calibration), "h4" (H4 firmware), "other" (F072, not NanoVNA), "blank".
  function memory(kind) {
    const m = new Uint8Array(SIZE);
    for (let i = 0; i < SIZE; i++) m[i] = (i * 7) % 251;
    if (kind === "blank") { m.fill(0xff, 0, 96 * 1024); return m; }
    new DataView(m.buffer).setUint32(0, 0x20001000, true);
    const words = {nanovna: "NanoVNA Shell. Platform: STM32F072xB Entry Level",
                   h4: "NanoVNA Shell. Platform: STM32F303xC", other: "Blinky. Platform: STM32F072xB"}[kind];
    m.set(new TextEncoder().encode(words), 4096);
    for (let i = 96 * 1024; i < SIZE; i++) m[i] = (i * 13 + 5) % 253;  // settings and calibration
    return m;
  }

  const d = window.__dfu = {
    memory: memory(setup.kind || "nanovna"),
    name: setup.name || "@Internal Flash  /0x08000000/064*002Kg",
    state: setup.state || IDLE, errorStatus: setup.errorStatus || 0,
    pointer: START, pending: null, dnloads: 0, transfers: 0,
    statusAfter: setup.statusAfter || {},   // nth DNLOAD -> bStatus to report
    unplugAt: setup.unplugAt || 0,          // the nth control transfer throws, as an unplugged cable
    unplugMessage: setup.unplugMessage || "A transfer error has occurred.",
    corruptWrites: !!setup.corruptWrites,   // flash keeps a wrong byte: the read-back must catch it
    pick: setup.pick !== false,
    serial: "serial" in setup ? setup.serial : "205C3A8B5948",
    delayMs: setup.delayMs || 0,            // each transfer takes this long: a slow link
    picks: [], erased: [], forbidden: [], jumpedTo: null, opened: 0,
  };

  async function transfer() {
    if (d.delayMs) await new Promise((r) => setTimeout(r, d.delayMs));
    d.transfers++;
    if (d.unplugAt && d.transfers >= d.unplugAt) throw new DOMException(d.unplugMessage, "NetworkError");
  }

  function execute(value, data) {
    d.state = DNBUSY;
    if (!data.length) { d.state = MANIFEST; d.jumpedTo = d.pointer + 4; return; }
    const word = () => new DataView(data.buffer, data.byteOffset).getUint32(1, true);
    if (value === 0 && data[0] === 0x21 && data.length === 5) { d.pointer = word(); return; }
    if (value === 0 && data[0] === 0x41 && data.length === 5) {
      const page = word() - START - ((word() - START) % PAGE);
      d.erased.push(page);
      d.memory.fill(0xff, page, page + PAGE);
      return;
    }
    if (value === 0) { d.forbidden.push(["command", [...data]]); return; }  // mass erase, unprotect, ...
    const address = d.pointer + (value - 2) * data.length;
    if (address < START || address + data.length > START + SIZE) { d.forbidden.push(["write", address]); return; }
    const at = address - START;
    if (d.memory.subarray(at, at + data.length).some((b) => b !== 0xff)) { d.forbidden.push(["unerased", address]); return; }
    d.memory.set(data, at);
    if (d.corruptWrites) d.memory[at] ^= 0x01;
  }

  const device = {
    productName: "STM32  BOOTLOADER", vendorId: 0x0483, productId: 0xdf11, configuration: null,
    // From the chip's unique ID on a real one; a test may change it to stand in for another board.
    get serialNumber() { return d.serial; },
    async open() { d.opened++; },
    async selectConfiguration() {
      this.configuration = {interfaces: [{interfaceNumber: 0, alternates: [{interfaceName: d.name}]}]};
    },
    async claimInterface() {},
    async close() {},
    async controlTransferOut(s, data = new Uint8Array(0)) {
      await transfer();
      const bytes = new Uint8Array(data.buffer ? data.buffer.slice(data.byteOffset, data.byteOffset + data.byteLength) : data);
      if (s.request === DNLOAD) {
        if (d.state !== IDLE && d.state !== DNLOAD_IDLE) return {status: "stall"};
        d.dnloads++;
        d.pending = [s.value, bytes];
        d.state = DNLOAD_SYNC;
      } else if (s.request === ABORT) { d.state = IDLE; d.pending = null; }
      else if (s.request === CLRSTATUS) { d.state = IDLE; d.errorStatus = 0; }
      else d.forbidden.push(["request", s.request]);
      return {status: "ok", bytesWritten: bytes.length};
    },
    async controlTransferIn(s, length) {
      await transfer();
      let out;
      if (s.request === GETSTATUS) {
        let status = d.state === ERROR ? d.errorStatus : 0;
        if (d.state === DNLOAD_SYNC) {
          status = d.statusAfter[d.dnloads] || 0;
          if (status) { d.state = ERROR; d.errorStatus = status; } else execute(...d.pending);
        } else if (d.state === DNBUSY) d.state = DNLOAD_IDLE;
        out = Uint8Array.of(status, 0, 0, 0, d.state, 0);
      } else if (s.request === UPLOAD) {
        if (d.state !== IDLE && d.state !== UPLOAD_IDLE) return {status: "stall"};
        d.state = UPLOAD_IDLE;
        const at = d.pointer + (s.value - 2) * length - START;
        out = d.memory.slice(at, at + length);
      } else { d.forbidden.push(["request", s.request]); out = new Uint8Array(0); }
      return {status: "ok", data: new DataView(out.buffer)};
    },
  };

  const usb = {
    async requestDevice(options) {
      d.picks.push(JSON.parse(JSON.stringify(options)));
      if (!d.pick) throw new DOMException("No device selected.", "NotFoundError");
      device.configuration = null;
      return device;
    },
    async getDevices() { return []; },
  };
  Object.defineProperty(Navigator.prototype, "usb", {get: () => usb, configurable: true});
})();
