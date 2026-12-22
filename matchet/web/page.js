// The downloads page and its firmware installer (docs/plans/web-flasher.md). Every message goes in as
// text, never markup (criterion 8).
import {CheckError, DFU_FILTER, DfuSe, FLASH_SIZE, checkFirmware, flashSize, install, readBackup, sha256,
        webUsb} from "./flasher.js";

const $ = (id) => document.getElementById(id);
let release = null;   // release.json: written by the deploy, from the published release
let firmware = null;  // the checked firmware file
let backup = null;    // this session's backup of the NanoVNA
let dfu = null;       // the connected NanoVNA, or null
let serial = null;    // the backed-up NanoVNA's USB serial number (from the chip's unique ID), or null
let busy = false;

function say(message) { $("status").textContent = message; }
function fail(message) { $("error").textContent = message; say(""); }

function refresh() {
  const ready = $("accept").checked && !busy && release !== null;
  $("connect").disabled = !ready;
  $("install").disabled = !(ready && backup && $("saved").checked);
}

async function running(task) {  // one at a time (criterion 8)
  if (busy) return;
  busy = true;
  $("error").textContent = "";
  refresh();
  try { await task(); } finally { busy = false; $("progress").hidden = true; refresh(); }
}

const usb = () => navigator.usb;

// Pick the NanoVNA in DFU mode; null if none was picked.
async function pick() {
  try {
    return await usb().requestDevice({filters: [DFU_FILTER]});
  } catch (e) {
    if (e.name === "NotFoundError") { fail("No device was picked. Nothing was written."); return null; }
    throw e;
  }
}

async function loadFirmware() {  // before any USB traffic (criterion 5)
  if (firmware) return firmware;
  say("Checking the firmware file…");
  const reply = await fetch(release.firmware.file, {cache: "no-store"});
  if (!reply.ok) throw new CheckError(`Couldn't load the firmware file (${reply.status}). Nothing was written.`);
  const data = new Uint8Array(await reply.arrayBuffer());
  await checkFirmware(data, release.firmware.sha256);
  return (firmware = data);
}

function stamp(now) {
  const two = (n) => String(n).padStart(2, "0");
  return `${now.getFullYear()}-${two(now.getMonth() + 1)}-${two(now.getDate())}-` +
         `${two(now.getHours())}${two(now.getMinutes())}${two(now.getSeconds())}`;
}

async function offerBackup(data) {  // criterion 4
  const link = $("backup-link");
  if (link.href.startsWith("blob:")) URL.revokeObjectURL(link.href);
  link.href = URL.createObjectURL(new Blob([data], {type: "application/octet-stream"}));
  link.download = `nanovna-h-backup-${stamp(new Date())}.bin`;
  $("backup-sha").textContent = await sha256(data);
  $("backup").hidden = false;
  $("saved-row").hidden = false;
  $("saved").checked = false;
  link.click();  // the browser saves it (or asks where)
}

async function connect() {
  await loadFirmware();
  const device = await pick();
  if (!device) return;
  say("Reading the NanoVNA…");
  $("progress").hidden = false;
  const link = await webUsb(device);
  dfu = new DfuSe(link);
  const data = await readBackup(dfu, (part) => { $("progress").value = part; });
  backup = data;
  serial = device.serialNumber || null;
  await offerBackup(data);
  say("Backed up. Save the file, tick that you have it, then press Install firmware.");
}

// Again after a failure partway: the firmware check can't run on a half-written chip, so it must be the same
// chip as the backup, by its USB serial number (security review 2026-12-15). None to match: refused.
async function reconnect() {
  const device = await pick();
  if (!device) return false;
  if (!serial || device.serialNumber !== serial)
    throw new CheckError("This isn't the NanoVNA this page backed up (its USB serial number differs), so the " +
                         "page can't check it. Nothing was written. Connect that NanoVNA, or recover this one " +
                         "with the Matchet desktop app.");
  const link = await webUsb(device);
  const again = new DfuSe(link);
  if (flashSize(again.memoryLayout()) !== FLASH_SIZE)
    throw new CheckError("This isn't a 2.8\" NanoVNA-H in DFU mode: its chip's memory doesn't match. " +
                         "Nothing was written.");
  await again.start();
  dfu = again;
  return true;
}

async function installNow() {
  await loadFirmware();
  if (!dfu && !(await reconnect())) return;
  try {
    await install(dfu, firmware, say);
  } catch (e) {
    dfu = null;  // put back in DFU mode and connected again before another try
    if (e instanceof CheckError) throw e;
    throw new Error(`Installing stopped partway (${e.message}). The NanoVNA can't start until firmware is ` +
                    "installed again: put it back in DFU mode and press Install firmware to try again. Your " +
                    "backup file puts everything back, calibration included (Matchet app: Firmware, Restore).");
  }
  dfu = null;
  say("Done. The NanoVNA restarts with Matchet's firmware.");
}

function report(e) {
  fail(e instanceof Error ? e.message : String(e));
}

// Links from release.json only to this repository's GitHub pages: never javascript: or another site.
function repoLink(url) {
  return typeof url === "string" && url.startsWith("https://github.com/Battlehippo/Radio/") ? url : null;
}

async function start() {
  if (window.top !== window.self) {  // shown inside another page: maybe to steer clicks (clickjacking)
    $("flasher").hidden = true;
    $("framed").hidden = false;
    return;
  }
  if (!usb()) {
    $("flasher").hidden = true;
    $("no-webusb").hidden = false;
  }
  $("accept").addEventListener("change", refresh);
  $("saved").addEventListener("change", refresh);
  $("connect").addEventListener("click", () => running(connect).catch(report));
  $("install").addEventListener("click", () => running(installNow).catch(report));
  try {
    const reply = await fetch("release.json", {cache: "no-store"});
    if (!reply.ok) throw new Error(String(reply.status));
    release = await reply.json();
  } catch (e) {
    fail(`Couldn't load this release's details (${e.message}). Reload the page.`);
    return;
  }
  $("version").textContent = release.version;
  $("fw-version").textContent = release.firmware.version;
  $("fw-sha").textContent = release.firmware.sha256;
  if (repoLink(release.page)) $("release-page").href = release.page;
  for (const [system, url] of Object.entries(release.downloads)) {
    const a = $(`dl-${system}`);
    if (a && repoLink(url)) a.href = url;
  }
  refresh();
}

start();
