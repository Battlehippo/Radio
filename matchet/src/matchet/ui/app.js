// The app's page. It calls Python through pywebview's bridge (window.pywebview.api) and shows
// what comes back: the report as text, the plots as SVG drawn by matchet's own code.
"use strict";

const $ = (id) => document.getElementById(id);
const POINTS = 101;
const CHECK_EVERY_MS = 2000;  // how often to look for the NanoVNA (reads the port list only)
const LIVE_PAUSE_MS = 300;    // breathing room between live passes
let live = false;             // true while live mode runs; Stop sets it false
let pythonReady = false;      // the bridge's functions have arrived
let detailOpen = false;       // a band report's More detail; Python remembers it too

let currentBand = "";  // the band Sweep and Live repeat: the pressed band button; "" lets a target pick its band

// The band lists below (Main band, Calibrate, calibrated for) start with a "Choose" entry, then Python's bands.
function bandOptions(bands) {
  const choose = document.createElement("option");
  choose.value = "";
  choose.textContent = "Choose a band";
  return [choose, ...bands.map((band) => {
    const option = document.createElement("option");
    option.value = option.textContent = band;
    return option;
  })];
}

function ready() {
  window.pywebview.api.bands().then((bands) => {
    $("band-boxes").replaceChildren(...bands.map((band) => {
      const label = document.createElement("label");
      const box = document.createElement("input");
      box.type = "checkbox";
      box.value = band;
      label.append(box, ` ${band}`);
      return label;
    }));
    const main = $("main-band");  // an end-fed's band, the one it was cut for
    main.append(...bandOptions(bands));
    main.options[0].textContent = "Choose";
    $("cal-band").append(...bandOptions(bands));
    const wide = document.createElement("option");
    wide.value = WIDE;
    wide.textContent = "HF wide, 1.8 to 54 MHz (Balun tab)";
    $("cal-band").append(wide);
    const calFor = $("calibrated-for");  // what the NanoVNA is calibrated for: "" means not set
    calFor.append(...[...$("cal-band").options].map((option) => option.cloneNode(true)));
    calFor.options[0].textContent = "Not set";
    calFor.value = "";
    $("cal-band").value = "";
    showQuickSelections();
    showWords();
    $("sweep").disabled = false;  // only now can a sweep reach Python
    firmwareReady();
    $("open-sweep").disabled = false;
    $("live").disabled = $("multi").checked;  // ticked before Python was ready: Live stays off
    pythonReady = true;
    allowCableCheck();
    allowBalunCheck();
    showCalibrationStep();
  });
  window.pywebview.api.settings().then((settings) => {
    $("detail").open = detailOpen = settings.detail === true;
    $("nanovna-view").checked = settings.nanovna_view === true;
    $("nanovna-view").disabled = false;
    showTraces(settings.traces);
  });
  checkConnection();
  setInterval(checkConnection, CHECK_EVERY_MS);
}

// Each tab's "Words used here": the terms it names in data-terms, with Python's meanings. Text, never markup.
async function showWords() {
  const meanings = new Map(await window.pywebview.api.glossary());
  for (const box of document.querySelectorAll(".words")) {
    box.querySelector("dl").replaceChildren(...box.dataset.terms.split("|").flatMap((name) => {
      const term = document.createElement("dt"), meaning = document.createElement("dd");
      term.textContent = name;
      meaning.textContent = meanings.get(name) || "";
      return [term, meaning];
    }));
  }
}

// One fieldset of buttons per preset group. Names go in as text, never markup.
async function showQuickSelections() {
  const groups = await window.pywebview.api.preset_groups();
  $("quick").replaceChildren(...groups.map(({ group, presets }) => {
    const set = document.createElement("fieldset");
    const legend = document.createElement("legend");
    legend.textContent = group;
    set.append(legend, ...presets.map((name) => {
      const button = document.createElement("button");
      button.type = "button";
      button.textContent = name;
      button.dataset.band = name;
      button.addEventListener("click", () => quickSweep(name));
      return button;
    }));
    return set;
  }));
  chooseBand(currentBand);
}

const bandButtons = () => [...$("quick").querySelectorAll("button")];

// The current band, shown by its button pressed (a band with no button, such as "300 MHz", presses none).
function chooseBand(band) {
  currentBand = band;
  for (const button of bandButtons()) button.setAttribute("aria-pressed", String(button.dataset.band === band));
}

// A band button is the Sweep button on that band: the same checks, lock and status.
function quickSweep(name) {
  if ($("sweep").disabled || live) return;  // a sweep is already running
  chooseBand(name);
  $("target").value = "";  // a target from another band would be refused
  $("controls").requestSubmit();
}

$("target").addEventListener("input", () => chooseBand(""));  // a typed target picks its own band

let wasConnected = false;  // for noticing a disconnect: unplugged or switched off

// Switched back on, a NanoVNA loads its saved calibration, which may not be the one set here.
function forgetCalibration() {
  if ($("calibrated-for").value === "") return;
  $("calibrated-for").value = "";
  $("cal-for-note").textContent = "Set back to Not set: the NanoVNA was disconnected, and when it's back on it " +
    "uses its saved calibration. Choose what that is, or calibrate again.";
}

// In DFU mode the NanoVNA has no serial port, so the check (which only lists serial ports) can't see it:
// on the Firmware tab that's expected, not a fault (user 2026-12-16: "No NanoVNA found" while Restore found it).
const DFU_EXPECTED = "No NanoVNA in normal mode. In DFU mode (white screen) that's expected: Install and Restore find it there.";
let lastConnection = null;

function showConnection() {
  if (lastConnection === null) return;
  const onFirmware = $("tab-firmware").getAttribute("aria-selected") === "true";
  const expected = onFirmware && !lastConnection.connected;
  $("connection").textContent = expected ? DFU_EXPECTED : lastConnection.text;
  $("connection").className = lastConnection.connected ? "connected" : expected ? "" : "missing";
  showStart();
}

async function checkConnection() {
  try {
    const answer = await window.pywebview.api.nanovna();
    lastConnection = answer;
    showConnection();
    if (wasConnected && !answer.connected) forgetCalibration();
    wasConnected = answer.connected === true;
  } catch (error) {
    lastConnection = null;  // a tab switch mustn't bring back an old answer
    $("connection").textContent = `Couldn't check for the NanoVNA: ${error}`;
    $("connection").className = "missing";
  }
  await showPortChoice();
}

// "Is your NanoVNA one of these?": for a NanoVNA that uses a generic USB chip, which Matchet won't
// guess at (it could be a radio's cable). Rebuilt only when the list changes, so the open menu isn't
// reset every few seconds. The ports' names come from the USB devices, so they go in as text.
let portSignature = "";
async function showPortChoice() {
  let answer;
  try {
    answer = await window.pywebview.api.serial_ports();
  } catch (error) {
    return;  // the port choice is optional; the connection line already says what's wrong
  }
  const missing = $("connection").className === "missing";
  const signature = JSON.stringify([missing, answer.ports, answer.remembered]);
  if (signature === portSignature) return;
  portSignature = signature;
  $("port-picker").hidden = !(missing && answer.ports.length > 0);
  $("port-choice").replaceChildren(...answer.ports.map((port) => {
    const option = document.createElement("option");
    option.value = port.device;
    option.textContent = `${port.label} (USB ID ${port.id})`;
    return option;
  }));
  $("port-remembered").hidden = answer.remembered.length === 0;
  $("port-ids").textContent = answer.remembered.join(", ");
}

$("port-use").addEventListener("click", async () => {
  try {
    const answer = await window.pywebview.api.use_port($("port-choice").value);
    if (!answer.ok) $("error").textContent = answer.error;
  } catch (error) {
    $("error").textContent = `Couldn't save the port choice: ${error}`;
  }
  portSignature = "";
  checkConnection();
});

$("port-forget").addEventListener("click", async () => {
  try {
    const answer = await window.pywebview.api.forget_ports();
    if (!answer.ok) $("error").textContent = answer.error;
  } catch (error) {
    $("error").textContent = `Couldn't forget the port choice: ${error}`;
  }
  portSignature = "";
  checkConnection();
});

// Asks Python and shows the answer; true if it worked.
async function ask(call) {
  try {
    const answer = await call();
    // Live's button turning back is easy to miss: say Live stopped (hand test 2026-12-17).
    if (live && !answer.ok) answer.error = `Live stopped: ${answer.error}`;
    show(answer);
    return answer.ok;
  } catch (error) {
    show({ ok: false, error: `Couldn't reach matchet's Python side: ${error}` });
    return false;
  }
}

const endFed = () => $("antenna-type").value === "efhw";
// Main band goes only with an end-fed: Python refuses it with any other type.
const sweepOnce = () => ask(() => window.pywebview.api.sweep(currentBand, $("target").value, POINTS,
                                                             $("antenna-length").value, $("antenna-type").value,
                                                             endFed() ? $("main-band").value : "",
                                                             $("calibrated-for").value,
                                                             $("nanovna-view").checked,
                                                             $("through-coax").checked));
$("antenna-type").addEventListener("change", () => { $("main-band-field").hidden = !endFed(); });

function lock(locked) {
  for (const button of bandButtons()) button.disabled = locked;
  for (const id of ["target", "antenna-length", "antenna-type", "main-band", "calibrated-for", "sweep", "multi",
                    "all-hf"]) {
    $(id).disabled = locked;
  }
  for (const box of bandBoxes()) box.disabled = locked;
}

// --- several bands in one run: Python sweeps them one at a time and stops between bands on Stop ---
const HF_BANDS = ["160m", "80m", "40m", "30m", "20m", "17m", "15m", "12m", "10m"];  // as measure.HF
const SECONDS_PER_BAND = 1.5;  // as measure.SECONDS_PER_BAND
const bandBoxes = () => [...$("band-boxes").querySelectorAll("input")];

$("multi").addEventListener("change", () => {
  const on = $("multi").checked;
  $("one-band").hidden = on;
  $("quick").hidden = on;  // the boxes choose the bands
  $("bands").hidden = !on;
  $("live").disabled = on;  // a pass over several bands is too slow to watch a dip move
});
$("all-hf").addEventListener("click", () => {
  for (const box of bandBoxes()) box.checked = HF_BANDS.includes(box.value);
});
$("stop-bands").addEventListener("click", () => {
  $("stop-bands").textContent = "Stopping…";
  $("stop-bands").disabled = true;
  window.pywebview.api.stop_bands();
});

async function sweepBands() {
  const bands = bandBoxes().filter((box) => box.checked).map((box) => box.value);
  lock(true);
  running(true);
  $("stop-bands").textContent = "Stop";
  $("stop-bands").disabled = false;
  $("stop-bands").hidden = false;
  $("status").textContent = `Sweeping ${bands.length} bands, about ${Math.ceil(bands.length * SECONDS_PER_BAND)} s…`;
  await ask(() => window.pywebview.api.sweep_bands(bands, POINTS, $("antenna-length").value, $("antenna-type").value,
                                                   endFed() ? $("main-band").value : "", $("calibrated-for").value));
  $("stop-bands").hidden = true;
  lock(false);
  running(false);
  $("status").textContent = "";
}

// One NanoVNA: while anything sweeps, the other tab can't be opened. Partway through a calibration
// the NanoVNA's own calibration is reset, so a sweep would be uncorrected but look normal: only the
// Calibrate tab stays open until the load step finishes (or the calibration is cancelled).
function running(on) {
  const calibrating = calStep !== "open";
  for (const tab of tabs) tab.disabled = on || (calibrating && tab !== $("tab-calibrate"));
}

function show(answer) {
  $("error").textContent = answer.ok ? "" : answer.error;
  $("notice").textContent = answer.ok && answer.notice ? answer.notice : "";  // text, never markup
  showScreen(answer.ok && answer.screen ? answer.screen : null);  // an error leaves nothing half drawn
  if (answer.ok && answer.band) chooseBand(answer.band);  // the band actually swept
  if (answer.ok && answer.can_save === true) $("save-sweep").disabled = $("keep-reference").disabled = !(haveSweep = true);
  if (answer.ok && answer.reference !== undefined) $("clear-reference").hidden = !answer.reference;
  showSections($("report"), answer.ok ? answer.report : "");  // Python says whether the band is calibrated
  showCalibrationWarning(answer.ok ? answer.calibration : null);
  showStart();
  showLines($("detail-text"), answer.ok ? answer.detail || "" : "");  // only a band sweep has detail
  $("detail").hidden = !(answer.ok && answer.detail);
  // The SVG comes from matchet's own plot code, not from the NanoVNA or anything typed.
  $("swr").innerHTML = answer.ok ? answer.swr_svg || "" : "";  // a cable has no SWR plot
  $("swr").classList.toggle("several", $("swr").querySelectorAll("svg").length > 1);  // a grid, one per band
  $("smith").innerHTML = answer.ok ? answer.smith_svg || "" : "";  // a transformer has no Smith chart
  // Its key as a caption under it, so it wraps at any width (user 2026-12-16). Text, never markup.
  if (answer.ok && answer.smith_svg && Array.isArray(answer.smith_key)) {
    const caption = document.createElement("figcaption");
    caption.append(...answer.smith_key.filter((line) => typeof line === "string").map((line) => {
      const span = document.createElement("span");
      span.textContent = line;
      return span;
    }));
    $("smith").append(caption);
  }
  fitChartText();
}

// A chart drawn smaller than its own units shrinks its lettering too: size it so it reads at about 12 px on
// screen, whatever the chart's width (user 2026-12-16: the charts side by side at the top).
const CHART_TEXT_PX = 12;
function fitChartText() {
  for (const figure of [$("swr"), $("smith")]) {
    const svg = figure.querySelector("svg");
    const width = svg ? svg.getBoundingClientRect().width : 0;
    if (!svg || !width || !svg.viewBox.baseVal || !svg.viewBox.baseVal.width) continue;
    const units = Math.max(CHART_TEXT_PX, CHART_TEXT_PX * svg.viewBox.baseVal.width / width);
    figure.style.setProperty("--chart-text", `${units.toFixed(1)}px`);
  }
}
new ResizeObserver(fitChartText).observe(document.querySelector(".plots"));

// Before the first sweep on the Antenna tab, what to do (review 2026-12-16: the column was empty).
function showStart() {
  const antenna = $("tab-antenna").getAttribute("aria-selected") === "true";
  $("start").hidden = !(antenna && !$("report").textContent && !$("error").textContent);
  $("start-text").textContent = lastConnection && !lastConnection.connected
    ? "Plug the NanoVNA in by USB and switch it on. Then put the antenna's coax on PORT 1 and pick its band."
    : "Put the antenna's coax on PORT 1, then pick its band. For the most accurate numbers, calibrate for that " +
      "band first (Calibrate tab), and say so in NanoVNA calibrated for.";
}

// Above the result when the calibration doesn't cover the band (review 2026-12-16: mid-report it was missed).
function showCalibrationWarning(warning) {
  const shown = Boolean(warning && typeof warning.text === "string" && typeof warning.band === "string");
  $("cal-warning").hidden = !shown;
  // One line to read, the rest under "Why?" (user 2026-12-17: slimmer, so the answer moves up).
  const [first, ...rest] = shown ? warning.text.replace(/\n$/, "").split("\n") : [""];
  $("cal-warning-text").textContent = first;  // text, never markup
  showLines($("cal-warning-more"), rest.join("\n"));
  $("cal-warning-why").hidden = rest.length === 0;
  $("cal-warning-calibrate").textContent = shown ? `Calibrate for ${warning.band}` : "";  // text, never markup
  $("cal-warning-calibrate").dataset.band = shown ? warning.band : "";
}

$("cal-warning-calibrate").addEventListener("click", () => {
  const band = $("cal-warning-calibrate").dataset.band;  // read first: a new tab clears the result
  selectTab($("tab-calibrate"));
  $("cal-band").value = band;
  $("cal-band").dispatchEvent(new Event("change"));  // as if chosen there: Measure open follows
  $("cal-band").focus();
});
$("cal-warning-say").addEventListener("click", () => $("calibrated-for").focus());

// --- the NanoVNA view: the stock screen's look (NanoVNA-D 1.2.46 plot.c), drawn from stock_screen.py's model ---
const SVG = "http://www.w3.org/2000/svg";
const PLOT_X = 10;  // the plot area's left edge on the 320 x 240 screen (nanovna.h OFFSETX)
let lastScreen = null;  // the last sweep's screen, kept so the switch can show it without sweeping

function svg(name, attributes, text) {
  const element = document.createElementNS(SVG, name);
  for (const [key, value] of Object.entries(attributes)) element.setAttribute(key, value);
  if (text !== undefined) element.textContent = text;  // text, never markup
  return element;
}

const color = (value) => /^#[0-9a-f]{6}$/.test(value) ? value : "#ffffff";  // only a plain color from Python

function showScreen(screen) {
  lastScreen = screen;
  const figure = $("nanovna-screen");
  figure.hidden = !(screen && $("nanovna-view").checked);
  if (!screen) return $("nanovna-svg").replaceChildren();
  const plot = svg("g", { transform: `translate(${PLOT_X} 0)` });
  plot.append(svg("rect", { class: "stock-screen", x: -PLOT_X, y: 0, width: 320, height: 240 }));
  for (let row = 0; row <= 8; row++) plot.append(svg("line", { class: "stock-grid", x1: 0, x2: 300, y1: row * 29, y2: row * 29 }));
  for (const x of screen.grid_x) plot.append(svg("line", { class: "stock-grid", x1: x, x2: x, y1: 0, y2: 232 }));
  if (screen.smith_grid === true) {  // the NanoVNA draws it only with a SMITH trace on
    plot.append(svg("circle", { class: "stock-grid", cx: 150, cy: 116, r: 116 }));  // the Smith chart's edge
    plot.append(svg("circle", { class: "stock-grid", cx: 208, cy: 116, r: 58 }));   // R = 50 ohms
  }
  for (const trace of screen.traces) {
    const line = svg("polyline", { class: "stock-trace", points: trace.points.map(([x, y]) => `${x},${y}`).join(" ") });
    line.style.stroke = color(trace.color);  // the element's own style: the page's plot rules can't override it
    plot.append(line);
  }
  screen.traces.forEach((trace, i) => {  // two per line across the top, as the NanoVNA lays them out
    const label = svg("text", { class: "stock-text", x: (i % 2) * 150 + 2, y: 10 + Math.floor(i / 2) * 11 }, trace.label);
    label.style.fill = color(trace.color);
    plot.append(label);
  });
  const marked = screen.traces[0]?.points[screen.marker_index];  // the marker, on the first trace shown
  if (marked) plot.append(svg("path", { class: "stock-marker", d: `M${marked[0]},${marked[1]} l-4,-8 h8 z` }));
  plot.append(svg("text", { x: 176, y: 32, class: "stock-text" }, screen.marker));
  plot.append(svg("text", { x: 0, y: 239, class: "stock-text small" }, screen.start));
  plot.append(svg("text", { x: 300, y: 239, class: "stock-text small end" }, screen.stop));
  $("nanovna-svg").replaceChildren(plot);
}

// The report is plain text. Lines starting with two spaces explain (report.py's convention) and are
// shown dimmer, so the answers stand out; with `headline`, the first line (the answer) is shown large
// (docs/plans/ui-review.md). Each line goes in as text, never markup.
// Several bands' report: the summary, then each band's section after a line of "=". The summary shows;
// each band's section folds under its headline (walk-through 2026-12-17: nine bands made a very long page).
function showSections(element, text) {
  const [summary, ...sections] = text ? text.replace(/\n$/, "").split(/\n=+\n/) : [""];
  showLines(element, summary, true);
  for (const section of sections) {
    const [headline, ...rest] = section.replace(/^\n+/, "").split("\n");
    const details = document.createElement("details");
    const title = document.createElement("summary");
    title.textContent = headline;  // text, never markup
    const body = document.createElement("div");
    showLines(body, rest.join("\n"));
    details.append(title, body);
    element.append(details);
  }
}

// Python sends lines (flowed: app.py flowing). A row of columns (a run of spaces between them) keeps the
// fixed-width font and its spacing; a line of "=" is a rule; an explanation (two-space indent) is indented
// by the page, dimmer; the rest reads in the body font (walk-through 2026-12-17).
const ROW = /\S {2,}\S/;
function showLines(element, text, headline = false) {
  const lines = text ? text.replace(/\n$/, "").split("\n") : [];
  element.replaceChildren(...lines.map((line, i) => {
    const span = document.createElement("span");
    if (/^=+$/.test(line)) span.className = "rule";
    else if (ROW.test(line.trim())) span.className = "row";
    else if (line.startsWith("  ")) span.className = "explain";
    else if (headline && i === 0 && line) span.className = "headline";
    if (span.className !== "rule") span.textContent = span.className === "row" ? line : line.trim();  // text, never markup
    return span;
  }));
}

// A coax type fills in its typical velocity factor; typing another value means it's not that type's.
$("coax").addEventListener("change", () => { if ($("coax").value) $("vf").value = $("coax").value; });
$("vf").addEventListener("input", () => { if ($("vf").value !== $("coax").value) $("coax").value = ""; });
$("calibrated-for").addEventListener("change", () => { $("cal-for-note").textContent = ""; });

// "toggle" also fires when the saved setting opens it at start; only a change from what Python has is saved.
$("detail").addEventListener("toggle", async () => {
  if ($("detail").open === detailOpen) return;
  detailOpen = $("detail").open;
  try {
    const answer = await window.pywebview.api.set_detail(detailOpen);
    if (!answer.ok) $("error").textContent = answer.error;
  } catch (error) {
    $("error").textContent = `Couldn't save whether More detail is open: ${error}`;
  }
});

$("nanovna-view").addEventListener("change", async () => {
  showScreen(lastScreen);  // shown or hidden at once; no new sweep
  $("traces").hidden = !$("nanovna-view").checked;
  try {
    const answer = await window.pywebview.api.set_nanovna_view($("nanovna-view").checked);
    if (!answer.ok) $("error").textContent = answer.error;
  } catch (error) {
    $("error").textContent = `Couldn't save whether the NanoVNA screen is shown: ${error}`;
  }
});

// Left / Right move the marker one point on the last sweep; Python redraws, nothing is swept.
$("nanovna-screen").addEventListener("keydown", async (event) => {
  const step = { ArrowLeft: -1, ArrowRight: 1 }[event.key];
  if (!step || !lastScreen) return;
  event.preventDefault();
  const next = lastScreen.marker_index + step;
  if (next < 0 || next > lastScreen.last_index) return;  // already at the end
  try {
    const answer = await window.pywebview.api.move_marker(next);
    if (answer.ok) showScreen(answer.screen);
    else $("error").textContent = answer.error;  // the screen stays as it was
  } catch (error) {
    $("error").textContent = `Couldn't reach matchet's Python side: ${error}`;
  }
});

$("controls").addEventListener("submit", async (event) => {
  event.preventDefault();
  if ($("multi").checked) return sweepBands();
  // A disabled submit button also blocks Enter in the target field, so one sweep runs at a time.
  $("sweep").disabled = $("live").disabled = true;
  running(true);
  $("status").textContent = "Sweeping…";
  await sweepOnce();
  $("sweep").disabled = $("live").disabled = false;
  running(false);
  $("status").textContent = "";
});

// Live: sweep, show, sweep again, until Stop or an error. Stop doesn't cut a pass off halfway:
// each pass puts the NanoVNA's settings back at its end, so the loop finishes the pass first.
$("live").addEventListener("click", async () => {
  const button = $("live");
  if (live) {
    live = false;
    button.textContent = "Stopping…";
    button.disabled = true;
    return;
  }
  live = true;
  lock(true);
  running(true);
  button.textContent = "Stop";
  for (let pass = 1; live; pass++) {
    $("status").textContent = `Live: pass ${pass}`;
    if (!(await sweepOnce())) break;  // the error is on the page; don't keep trying
    await new Promise((resolve) => setTimeout(resolve, LIVE_PAUSE_MS));
  }
  live = false;
  lock(false);
  running(false);
  button.textContent = "Live (repeat)";
  button.disabled = false;
  $("status").textContent = "";
});

// --- tabs: Antenna (band sweeps), Cable, Balun and Calibrate ----------------------------------
const tabs = [$("tab-antenna"), $("tab-cable"), $("tab-balun"), $("tab-calibrate"), $("tab-firmware")];

function selectTab(tab) {
  if (tab.getAttribute("aria-selected") === "true") return;
  for (const each of tabs) {
    const selected = each === tab;
    each.setAttribute("aria-selected", String(selected));
    each.tabIndex = selected ? 0 : -1;  // roving tabindex: Tab reaches only the selected tab
    $(each.getAttribute("aria-controls")).hidden = !selected;
  }
  // Only a band sweep draws the NanoVNA screen (app.py _view): elsewhere the box would do nothing.
  const antenna = tab === $("tab-antenna");
  $("cal-now").hidden = tab !== $("tab-calibrate");
  $("nanovna-view-option").hidden = !antenna;
  showConnection();  // the Firmware tab words a missing NanoVNA differently
  $("traces").hidden = !antenna || !$("nanovna-view").checked;
  // A band's results aren't this cable's (or the other way round), and the boxes are confirmed afresh.
  show({ ok: true, report: "", smith_svg: "" });
  $("no-antenna").checked = $("balun-no-antenna").checked = false;
  allowCableCheck();
  allowBalunCheck();
}

for (const tab of tabs) {
  tab.addEventListener("click", () => selectTab(tab));
  tab.addEventListener("keydown", (event) => {
    const step = { ArrowRight: 1, ArrowLeft: -1 }[event.key];
    if (!step) return;
    event.preventDefault();
    // Skip shut tabs: the arrow keys mustn't open what clicking can't.
    for (let i = 1; i < tabs.length; i++) {
      const next = tabs[(tabs.indexOf(tab) + step * i + tabs.length * i) % tabs.length];
      if (next.disabled) continue;
      selectTab(next);
      next.focus();
      return;
    }
  });
}

// --- the cable check: only with "No antenna connected" ticked, cleared after every check -------
// A check that's off says why (review 2026-12-16); empty while Python is starting, the one other reason.
const TICK_FIRST = "Tick No antenna connected first: this sweeps outside the ham bands.";

function allowCableCheck() {
  $("check-cable").disabled = !(pythonReady && $("no-antenna").checked);
  $("check-cable-why").textContent = pythonReady && !$("no-antenna").checked ? TICK_FIRST : "";
}

$("no-antenna").addEventListener("change", allowCableCheck);

$("cable-controls").addEventListener("submit", async (event) => {
  event.preventDefault();
  const fields = ["no-antenna", "coax", "vf", "length", "max-length", "check-cable"];
  for (const id of fields) $(id).disabled = true;
  running(true);
  $("status").textContent = "Checking the cable…";
  let answer = null;
  await ask(async () => (answer = await window.pywebview.api.cable($("no-antenna").checked, $("vf").value,
                                                                    $("length").value, $("max-length").value)));
  if (answer && answer.ok) useCoax(answer.coax);
  $("no-antenna").checked = false;  // the antenna might be back on by the next check
  for (const id of fields) $(id).disabled = false;
  allowCableCheck();
  running(false);
  $("status").textContent = "";
});

// --- the transformer and choke tests: only with "No antenna connected" ticked, cleared after every test ---
function allowBalunCheck() {
  $("check-balun").disabled = !(pythonReady && $("balun-no-antenna").checked);
  $("check-balun-why").textContent = pythonReady && !$("balun-no-antenna").checked ? TICK_FIRST : "";
}

$("balun-no-antenna").addEventListener("change", allowBalunCheck);

// The resistor that makes a perfect transformer read 50 ohms: 50 times the ratio.
$("ratio").addEventListener("change", () => {
  $("resistor").placeholder = `${50 * parseInt($("ratio").value, 10)} (default)`;
});

// Each test shows its own fields (the choke test has none) and its own wiring hint.
const BALUN_TESTS = {
  "Transformer": {fields: "transformer-fields", hint: "balun-hint", button: "Test transformer", status: "Testing the transformer…"},
  "Choke": {fields: null, hint: "choke-hint", button: "Test choke", status: "Testing the choke…"},
  "Through loss": {fields: "loss-fields", hint: "loss-hint", button: "Test through loss", status: "Measuring the through loss…"},
};
const balunTest = () => $("balun-test").value;

$("balun-test").addEventListener("change", () => {
  for (const [name, test] of Object.entries(BALUN_TESTS)) {
    if (test.fields) $(test.fields).hidden = name !== balunTest();
    $(test.hint).hidden = name !== balunTest();
  }
  $("check-balun").textContent = BALUN_TESTS[balunTest()].button;
});

$("balun-controls").addEventListener("submit", async (event) => {
  event.preventDefault();
  const fields = ["balun-test", "balun-no-antenna", "ratio", "resistor", "loss-connection", "radio-power", "check-balun"];
  for (const id of fields) $(id).disabled = true;
  running(true);
  const noAntenna = $("balun-no-antenna").checked;
  const api = window.pywebview.api;
  $("status").textContent = BALUN_TESTS[balunTest()].status;
  const calls = {
    "Transformer": () => api.transformer(noAntenna, $("ratio").value, $("resistor").value),
    "Choke": () => api.choke(noAntenna),
    "Through loss": () => api.loss(noAntenna, $("loss-connection").value, $("radio-power").value),
  };
  await ask(calls[balunTest()]);
  $("balun-no-antenna").checked = false;  // the antenna wire might be back on by the next test
  for (const id of fields) $(id).disabled = false;
  allowBalunCheck();
  running(false);
  $("status").textContent = "";
});

// --- calibrating: open, short, load (then isolation and thru for Both ports), over one band (or HF wide)
const WIDE = "wide";  // app.py's WIDE: the transformer test's range, 1.8 to 54 MHz
const CAL_STEPS = {
  open: "screw the open standard onto PORT 1. An open reflects all of the signal straight " +
        "back, in step: it shows the NanoVNA what nothing connected looks like at its connector.",
  short: "swap it for the short standard. A short also reflects all of the signal, but " +
         "turned upside down (inverted): the opposite side of the Smith chart.",
  load: "swap it for the load standard (50 ohms). A load takes in all of the signal and " +
        "reflects none: a perfect match, SWR 1.0, the middle of the Smith chart.",
  // nanovna.com's calibration page (read 2026-11-17): with one load, it stays on PORT 1 and PORT 2 is left open.
  isoln: "leave the load on PORT 1, and put a second load on PORT 2 if you have one; with only one load, leave " +
         "PORT 2 open. Isolation measures the little that leaks from PORT 1 to PORT 2 inside the NanoVNA itself.",
  thru: "connect PORT 1 to PORT 2: the two cables joined by the through connector (the barrel with a socket at " +
        "each end), the same cables you'll measure through. A thru is everything getting through: 0 dB loss.",
};
const calOrder = () => $("cal-both").checked ? ["open", "short", "load", "isoln", "thru"] : ["open", "short", "load"];
const stepName = (step) => step === "isoln" ? "isolation" : step;
let calStep = "open";  // the next standard to measure
let calDone = "";      // the band just calibrated, until another calibration starts
let calDoneBoth = false;  // whether that calibration covered both ports
const PARTWAY = "The other tabs open again after the last step. To stop partway, set the band back to " +
  "Choose a band and switch the NanoVNA off and on (it goes back to its saved calibration).";

function showCalibrationStep() {
  const wide = $("cal-band").value === WIDE;
  $("cal-wide").hidden = !wide;
  $("cal-step").textContent = `Measure ${stepName(calStep)}`;
  const calibrated = `Calibrated ${calDoneBoth ? "both ports " : ""}for`;
  $("cal-step").disabled = !(pythonReady && $("cal-band").value && (!wide || $("cal-no-antenna").checked));
  $("cal-instruction").textContent = calDone === WIDE && calStep === "open"
    ? `${calibrated} 1.8 to 54 MHz. Test your transformer on the Balun tab. The NanoVNA keeps sweeping ` +
      "that range on its own, so keep antennas off it until you calibrate a band, or switch it off and on " +
      "(it goes back to its saved calibration)."
    : calDone && calStep === "open"
    ? `${calibrated} ${calDone}. Put your antenna back on and sweep ${calDone} on the Antenna tab. The ` +
      "calibration lasts until you switch the NanoVNA off and on, which goes back to its saved one."
    : $("cal-band").value ? `Step ${calOrder().indexOf(calStep) + 1} of ${calOrder().length}: ${CAL_STEPS[calStep]}`
    : "Choose the band you'll measure.";
  // Apart from the step, and smaller: the step is what to do now (UI review 2026-11-16).
  $("cal-partway").textContent = PARTWAY;
  $("cal-partway").hidden = !($("cal-band").value && calStep !== "open");
}

$("cal-no-antenna").addEventListener("change", showCalibrationStep);

$("cal-both").addEventListener("change", () => {
  calStep = "open";  // a different set of steps: start over
  calDone = "";
  running(false);
  showCalibrationStep();
});

$("cal-band").addEventListener("change", () => {
  calStep = "open";  // a calibration covers one band: another band starts over
  calDone = "";
  $("cal-no-antenna").checked = false;
  running(false);    // a cancelled calibration opens the other tabs again
  showCalibrationStep();
});

$("cal-controls").addEventListener("submit", async (event) => {
  event.preventDefault();
  const band = $("cal-band").value;
  $("cal-step").disabled = $("cal-band").disabled = $("cal-no-antenna").disabled = $("cal-both").disabled = true;
  running(true);
  $("status").textContent = `Measuring the ${stepName(calStep)} standard…`;
  try {
    const answer = await window.pywebview.api.calibrate(band, calStep, $("cal-no-antenna").checked, $("cal-both").checked);
    $("error").textContent = answer.ok ? "" : answer.error;
    if (answer.ok) {
      if (calStep === "open") $("calibrated-for").value = "";  // open reset the NanoVNA's calibration
      if (!answer.next) $("calibrated-for").value = band;
      $("cal-for-note").textContent = "";
      calDone = answer.next ? "" : band;
      calDoneBoth = $("cal-both").checked;
      calStep = answer.next || "open";
      if (!answer.next) $("cal-no-antenna").checked = false;  // confirmed afresh for the next calibration
    } else if (answer.next === "open") {
      calStep = "open";  // the NanoVNA lost the earlier steps (switched off and on): start over
    }
  } catch (error) {
    $("error").textContent = `Couldn't reach matchet's Python side: ${error}`;
  }
  $("cal-band").disabled = $("cal-no-antenna").disabled = $("cal-both").disabled = false;
  running(false);
  $("status").textContent = "";
  showCalibrationStep();
});

// pywebview creates window.pywebview.api as an empty object first, adds the functions later, then
// fires "pywebviewready" (its js/api.js and js/finish.js). So check for a function, not the object.
if (typeof window.pywebview?.api?.bands === "function") ready();
else window.addEventListener("pywebviewready", ready, { once: true });

// See through the coax: usable only after a cable check that found the far end and the loss.
function useCoax(coax) {
  const usable = Boolean(coax && coax.usable === true);
  $("through-coax").disabled = !usable;
  if (!usable) $("through-coax").checked = false;
  $("coax-note").textContent = usable ? "Uses your last cable check" : (coax && coax.why) || "";
}

// --- Open sweep and Save sweep: .s1p files, through the window's own dialogs (Python opens them) ---
let haveSweep = false;  // Python holds a band sweep (or an opened file) that Save sweep can write

$("open-sweep").addEventListener("click", async () => {
  $("open-sweep").disabled = true;
  try {
    const answer = await window.pywebview.api.open_sweep($("target").value, $("antenna-length").value,
                                                         $("antenna-type").value, endFed() ? $("main-band").value : "",
                                                         $("through-coax").checked);
    if (!(answer.ok && answer.opened === null)) show(answer);  // cancelled: the last result stays
  } catch (error) {
    show({ ok: false, error: `Couldn't reach matchet's Python side: ${error}` });
  }
  $("open-sweep").disabled = false;
});

$("save-sweep").addEventListener("click", async () => {
  $("save-sweep").disabled = true;
  try {
    const answer = await window.pywebview.api.save_sweep();
    $("error").textContent = answer.ok ? "" : answer.error;  // not show(): the report stays as it is
    $("status").textContent = answer.ok && answer.saved ? `Saved ${answer.saved}` : "";
  } catch (error) {
    $("error").textContent = `Couldn't reach matchet's Python side: ${error}`;
  }
  $("save-sweep").disabled = !haveSweep;
});

// --- Keep as reference and Clear reference: Python holds it (memory only) and compares later sweeps of its
// band; not locked during Live, so a pass can be kept and the next ones watched against it ---
$("keep-reference").addEventListener("click", async () => {
  try {
    const answer = await window.pywebview.api.keep_reference();
    $("error").textContent = answer.ok ? "" : answer.error;  // not show(): the report stays as it is
    $("clear-reference").hidden = !(answer.ok && answer.reference);
    $("status").textContent = answer.ok ? `Kept this ${answer.reference} sweep as the reference: later ` +
      `${answer.reference} sweeps are compared with it` : "";
  } catch (error) {
    $("error").textContent = `Couldn't reach matchet's Python side: ${error}`;
  }
});

$("clear-reference").addEventListener("click", async () => {
  try {
    const answer = await window.pywebview.api.clear_reference();
    $("error").textContent = answer.ok ? "" : answer.error;
    if (answer.ok) {
      $("clear-reference").hidden = true;
      $("keep-reference").focus();  // the pressed button is gone: keep the keyboard's place nearby
      $("status").textContent = "Reference cleared: the next sweep isn't compared";
    }
  } catch (error) {
    $("error").textContent = `Couldn't reach matchet's Python side: ${error}`;
  }
});

// --- the NanoVNA view's four traces: channel and format, as its DISPLAY menu. Python checks the choice
// too (stock_screen.check_traces); this list only builds the menus. ---
const TRACE_FORMATS = ["LOGMAG", "PHASE", "SMITH", "SWR", "LINEAR", "REAL", "IMAG", "R", "X", "|Z|", "OFF"];
const S21_FORMATS = ["LOGMAG", "PHASE", "SMITH", "LINEAR", "REAL", "IMAG", "OFF"];  // the rest are worked from S11
const STOCK_TRACES = [["S11", "LOGMAG"], ["S21", "LOGMAG"], ["S11", "SMITH"], ["S21", "PHASE"]];

function showTraces(saved) {
  const traces = Array.isArray(saved) && saved.length === 4 ? saved : STOCK_TRACES;
  const rows = traces.map(([channel, format], i) => {
    const row = document.createElement("div");
    const name = document.createElement("span");
    name.textContent = `Trace ${i + 1}`;
    const pick = (label, values, value) => {
      const select = document.createElement("select");
      select.setAttribute("aria-label", `Trace ${i + 1} ${label}`);
      select.dataset.trace = String(i);
      for (const v of values) select.append(new Option(v, v));  // text, never markup
      select.value = values.includes(value) ? value : values[0];
      select.addEventListener("change", traceChanged);
      return select;
    };
    row.append(name, pick("channel", ["S11", "S21"], channel), pick("format", TRACE_FORMATS, format));
    return row;
  });
  const legend = $("traces").querySelector("legend");
  $("traces").replaceChildren(legend, ...rows);
  for (const row of rows) allowFormats(row);
  $("traces").hidden = !$("nanovna-view").checked;
}

// S21 can't show SWR, R, X or |Z|: those options are off, and a format S21 can't show becomes LOGMAG.
function allowFormats(row) {
  const [channel, format] = row.querySelectorAll("select");
  for (const option of format.options) option.disabled = channel.value === "S21" && !S21_FORMATS.includes(option.value);
  if (format.selectedOptions[0]?.disabled) format.value = "LOGMAG";
}

async function traceChanged(event) {
  allowFormats(event.target.parentElement);
  const traces = [...$("traces").querySelectorAll("div")].map((row) => [...row.querySelectorAll("select")].map((s) => s.value));
  try {
    const answer = await window.pywebview.api.set_traces(traces);
    if (answer.screen) showScreen(answer.screen);  // redrawn from the last sweep; nothing is swept
    $("error").textContent = answer.ok ? "" : answer.error;
  } catch (error) {
    $("error").textContent = `Couldn't reach matchet's Python side: ${error}`;
  }
}

// --- the Firmware tab: install, back up, restore (flasher.py through Python; the page never names a file) ---
let fwFileOk = false;  // the chosen file passed every check
let fwBusy = false;

async function firmwareReady() {
  try {
    const info = await window.pywebview.api.firmware_info();
    $("fw-steps").textContent = info.steps;  // text, never markup
    $("fw-windows").hidden = info.windows !== true;
  } catch (error) {
    $("error").textContent = `Couldn't reach matchet's Python side: ${error}`;
  }
  fwAllow();
}

// Install needs a checked file and its source: the release's checksum, or the tick.
function fwAllow() {
  for (const id of ["fw-choose", "fw-backup", "fw-restore", "fw-sha", "fw-source"]) $(id).disabled = fwBusy;
  $("fw-restore-last").disabled = fwBusy;
  const vouched = $("fw-sha").value.trim() !== "" || $("fw-source").checked;
  $("fw-install").disabled = fwBusy || !fwFileOk || !vouched;
}
$("fw-sha").addEventListener("input", fwAllow);
$("fw-source").addEventListener("change", fwAllow);

function fwShowFile(file) {
  $("fw-file").textContent = file ? `${file.name}: ${file.size.toLocaleString("en-US")} bytes, SHA-256 ${file.sha256 || "(not worked out: too big)"}`
    + (file.listed ? ", matches the release's SHA256SUMS.txt" : "") : "";
  if (file && file.listed) $("fw-sha").value = file.listed;  // found beside it: nothing to paste
}

$("fw-choose").addEventListener("click", async () => {
  fwBusy = true; fwAllow();
  try {
    const answer = await window.pywebview.api.firmware_choose();
    if (!(answer.ok && answer.file === null)) {  // cancelled: the file chosen before stays
      fwFileOk = answer.ok === true;
      fwShowFile(answer.file);
      $("error").textContent = answer.ok ? "" : answer.error;
    }
  } catch (error) {
    $("error").textContent = `Couldn't reach matchet's Python side: ${error}`;
  }
  fwBusy = false; fwAllow();
});

// One flasher job: everything else off, the step Python reports shown until it answers.
async function fwJob(call, done) {
  fwBusy = true; fwAllow();
  running(true);
  $("error").textContent = $("fw-result").textContent = "";
  const warning = "Don't unplug the NanoVNA or close Matchet.";
  $("fw-step").textContent = warning;
  const timer = setInterval(async () => {
    try {
      const now = await window.pywebview.api.firmware_step();
      if (fwBusy && now.step) $("fw-step").textContent = `${now.step} ${warning}`;
    } catch (error) { /* the job's own answer says what went wrong */ }
  }, 300);
  let answer;
  try {
    answer = await call();
  } catch (error) {
    answer = { ok: false, error: `Couldn't reach matchet's Python side: ${error}` };
  }
  clearInterval(timer);
  fwBusy = false;
  $("fw-step").textContent = "";
  running(false);
  if (answer.ok) {
    const text = done(answer);
    if (text) $("fw-result").textContent = text;
  } else {
    $("error").textContent = answer.error;
    $("fw-result").textContent = answer.backup ? `Your backup: ${answer.backup}` : "";
  }
  $("fw-restore-last").hidden = !(answer.ok === false && answer.can_restore === true);
  fwAllow();
}

const fwRunning = (answer) => answer.running ? ` ${answer.running}` : "";

$("fw-controls").addEventListener("submit", (event) => {
  event.preventDefault();
  if ($("fw-install").disabled) return;
  fwJob(() => window.pywebview.api.firmware_install($("fw-sha").value, $("fw-source").checked),
        (a) => `Installed ${a.installed}. Backup of what was on it: ${a.backup}.${fwRunning(a)}`);
});
$("fw-backup").addEventListener("click", () =>
  fwJob(() => window.pywebview.api.firmware_backup(), (a) => `Backed up to ${a.backup}.`));
$("fw-restore").addEventListener("click", () =>
  fwJob(() => window.pywebview.api.firmware_restore(),
        (a) => a.restored ? `Restored ${a.restored}. Backup of what was on it: ${a.backup}.${fwRunning(a)}` : ""));
$("fw-restore-last").addEventListener("click", () =>
  fwJob(() => window.pywebview.api.firmware_restore_last(),
        (a) => `Restored ${a.restored}. Backup of what was on it: ${a.backup}.${fwRunning(a)}`));
