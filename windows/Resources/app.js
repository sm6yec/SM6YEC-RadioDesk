"use strict";

const byId = (id) => document.getElementById(id);
const token = document.querySelector('meta[name="spotter-token"]').content;
const program = byId("program");
const band = byId("band");
const dxBandPicker = byId("dx-band-picker");
const dxBandChoices = byId("dx-band-choices");
const dxModePicker = byId("dx-mode-picker");
const dxModeChoices = byId("dx-mode-choices");
const dxModes = new Set();
const dxBands = new Set();
const continent = byId("continent");
const mode = byId("mode");
const host = byId("host");
const slice = byId("slice");
const panadapter = byId("panadapter");
const spotAge = byId("spot-age");
try {
  const saved = localStorage.getItem("radioDeskCommonSpotAge");
  spotAge.value = ["900", "1800", "2700", "3600"].includes(saved) ? saved : "1800";
} catch { spotAge.value = "1800"; }
let nextSpotExpiry = Infinity;
const panadapterStatus = byId("panadapter-status");
const spotterLog = byId("spotter-log");
const log4om = byId("log4om");
const copyReference = byId("copy-reference");
const copyReferenceStatus = byId("copy-reference-status");
const rows = byId("rows");
const dxLogPath = byId("dx-log-path");
const dxLogChoose = byId("dx-log-choose");
const dxLogLoad = byId("dx-log-load");
const dxLogStatus = byId("dx-log-status");
const dxLogOverview = byId("dx-log-overview");
const dxSearch = byId("dx-search");
const headers = [...document.querySelectorAll("th[data-key]")];
const number = new Intl.NumberFormat("en-GB", {minimumFractionDigits: 3, maximumFractionDigits: 6});
const utc = new Intl.DateTimeFormat("en-GB", {hour: "2-digit", minute: "2-digit", timeZone: "UTC"});
const compare = new Intl.Collator("en-GB", {numeric: true});
const mhz = (hz) => number.format(hz / 1000000);
let spots = [];
let radioSlices = [];
let connectedHost = "";
let updated = null;
let feedError = null;
let received = null;
let bandOrder = [];
let sortKey = "time";
let sortDirection = -1;
let busy = false;
let lastTuned = "";
let quitting = false;
let feedRequest = 0;
let refreshTimer;
let historyRequest = 0;
let historyPath = null;
try { historyPath = localStorage.getItem("log4omADIFPath"); }
catch { /* The current session still supports log loading. */ }
dxLogPath.value = historyPath ?? "";
let dxHistory = null;
let dxccHistory = null;
let qslHistory = null;
let dxccQsl = null;
let qslSupported = false;
let selectedDX = "";
let dxQueryKey = "";
const phoneModes = new Set(["PHONE","PH","SSB","USB","LSB","AM","SAM","FM","NFM","WFM","DV","DSTAR","DMR","C4FM"]);
const dxModeChoice = spot => phoneModes.has(spot.mode)||spot.modeType==="PHONE" ? "PHONE" : spot.mode;
function dxSpotRequest(){
  const query=new URLSearchParams({program:"DX"});
  if(dxBands.size)query.set("bands",[...dxBands].sort().join(","));
  if(dxModes.size)query.set("modes",[...dxModes].sort().join(","));
  if(continent.value)query.set("continent",continent.value);
  return "/api/spots?"+query;
}

function rememberedAddress() {
  try { return localStorage.getItem("flexAddress") || ""; }
  catch { return ""; }
}
host.value = rememberedAddress();
let selectedSpotAction = "radio";
try { selectedSpotAction = localStorage.getItem("spotAction") || selectedSpotAction; }
catch { /* The choice still applies for this session. */ }
spotterLog.checked = ["spotter", "both"].includes(selectedSpotAction);
log4om.checked = ["log4om", "both"].includes(selectedSpotAction);
byId("qso-panel").open = spotterLog.checked;

for (const id of ["log4om-remote-port", "log4om-adif-port"]) {
  const field = byId(id);
  try { field.value = localStorage.getItem(id) || field.value; }
  catch { /* Defaults are retained when storage is unavailable. */ }
  field.addEventListener("change", () => {
    if (!field.checkValidity() || !field.value) return;
    try { localStorage.setItem(id, field.value); }
    catch { /* Changes still apply for this session. */ }
  });
}

function saveSpotActions() {
  const choice = spotterLog.checked ? (log4om.checked ? "both" : "spotter")
    : (log4om.checked ? "log4om" : "radio");
  try { localStorage.setItem("spotAction", choice); }
  catch { /* The choice still applies for this session. */ }
  copyReference.hidden = true;
  copyReferenceStatus.textContent = "";
  draw();
}

spotterLog.addEventListener("change", () => {
  byId("qso-panel").open = spotterLog.checked;
  saveSpotActions();
});
log4om.addEventListener("change", saveSpotActions);

copyReference.addEventListener("click", async () => {
  const { reference, program } = copyReference.dataset;
  try {
    await navigator.clipboard.writeText(reference);
    if (!copyReference.hidden && copyReference.dataset.reference === reference) {
      copyReferenceStatus.textContent = `Copied ${reference}. Paste it into the ${program} field in Log4OM.`;
    }
  } catch {
    if (!copyReference.hidden && copyReference.dataset.reference === reference) {
      copyReferenceStatus.textContent = `Copy ${reference} from the Reference column and paste it into the ${program} field.`;
    }
  }
});

function putOptions(select, names, all) {
  const previous = select.value;
  select.replaceChildren(new Option(all, ""));
  for (const name of names) select.add(new Option(name, name));
  select.value = names.includes(previous) ? previous : "";
}

function renderFilterChoices(container, options, selection, labelFor) {
  container.replaceChildren();
  for (const name of options) {
    const label = document.createElement("label");
    const checkbox = document.createElement("input");
    checkbox.type = "checkbox";
    checkbox.checked = selection.has(name);
    checkbox.addEventListener("change", () => {
      if (checkbox.checked) selection.add(name);
      else selection.delete(name);
      changeFilters();
    });
    label.append(checkbox, labelFor(name));
    container.append(label);
  }
}

function updateDxBandChoices() {
  const active = new Set(spots.map((spot) => spot.band));
  const available = bandOrder.filter((name) => name!=="Other");
  renderFilterChoices(dxBandChoices, available, dxBands, window.createBandBadge);
}

function updateDxModeChoices() {
  const available = new Set(["PHONE", "CW", "DATA", "FT8", "FT4", "RTTY", "JS8", "PSK", "SSTV", "HELL", "OLIVIA", "FSK", "PKT", "APRS", "JTTY", ...dxModes]);
  renderFilterChoices(dxModeChoices, [...available].sort(compare.compare), dxModes, (name) => name === "PHONE" ? "Phone" : name);
}

byId("dx-band-all").addEventListener("click", () => {
  dxBands.clear();
  updateDxBandChoices();
  changeFilters();
});
byId("dx-mode-all").addEventListener("click", () => {
  dxModes.clear();
  updateDxModeChoices();
  changeFilters();
});

function message(text, state = "") {
  const status = byId("radio-status");
  status.textContent = text;
  status.dataset.state = state;
}

function sortSpots(a, b) {
  if (sortKey === "time" || sortKey === "hz") {
    return sortDirection * ((a[sortKey] ?? 0) - (b[sortKey] ?? 0));
  }
  if (sortKey === "band") {
    return sortDirection * (bandOrder.indexOf(a.band) - bandOrder.indexOf(b.band)) || a.hz - b.hz;
  }
  return sortDirection * compare.compare(a[sortKey] || "", b[sortKey] || "");
}

function textCell(row, text, className) {
  const cell = row.insertCell();
  cell.textContent = text;
  if (className) cell.className = className;
  return cell;
}

let activationMap;
try {
  activationMap = window.createActivationMap(mhz, (spot) => tune(spot, false));
} catch {
  byId("map-status").textContent = "Map unavailable.";
}

function fillSpotterLog(spot) {
  if (!spotterLog.checked || (window.SpotterLayout?.stationControls===false&&!window.SpotterLayout.isVisible("qso"))) return;
  byId("qso-panel").open = true;
  window.SpotterLayout?.reveal("qso");
  window.SpotterQso?.selectSpot(spot);
}

function spotTuningDisabled(spot) {
  return busy || Date.now() / 1000 > spot.freshUntil;
}

function referenceURL(spot) {
  if (spot.program === "SOTA" && /^[A-Z0-9]+\/[A-Z0-9]+-\d+$/i.test(spot.reference)) {
    return "https://www.sotadata.org.uk/en/summit/" + spot.reference.split("/").map(encodeURIComponent).join("/");
  }
  if (!/^[A-Z0-9]+-\d+$/i.test(spot.reference)) return "";
  return (spot.program === "WWFF" ? "https://wwff.co/directory/?showRef=" : "https://pota.app/#/park/")
    + encodeURIComponent(spot.reference);
}

function decorateQsoStatus(element, worked, confirmed, uncertain = false) {
  let style = "unknown";
  let label = "Status unknown";
  if (worked) {
    if (confirmed) [style, label] = ["confirmed", "Confirmed"];
    else if (qslSupported) [style, label] = ["worked", "Worked · unconfirmed"];
    else label = "Worked · confirmation status unavailable";
  } else if (dxHistory && !uncertain) {
    [style, label] = ["new", "Not worked"];
  }
  element.classList.add("qso-" + style);
  element.title = label;
  element.setAttribute("aria-label", `${element.textContent} · ${label}`);
  return label;
}

function workedBands(spot) {
  const entries = Object.entries(dxHistory?.[spot.call] || {});
  const order = (name) => bandOrder.includes(name) ? bandOrder.indexOf(name) : bandOrder.length;
  return entries.sort(([a], [b]) => order(a) - order(b));
}

function callHistory(spot, entries) {
  if (!dxHistory?.[spot.call]) return dxLogStatus.textContent;
  return entries.map(([name, count]) => `${name} (${count} ${count === 1 ? "QSO" : "QSOs"})`).join(" · ")
    || "No matching QSO in log";
}

function dxHistoryCell(row, spot) {
  const cell = textCell(row, "", "dx-worked");
  const entries = workedBands(spot);
  for (const [name, count] of entries) {
    if (name === "Unknown band") continue;
    const badge = window.createBandBadge(name);
    const confirmed = qslHistory?.[spot.call]?.bands?.includes(name);
    const label = decorateQsoStatus(badge, true, confirmed);
    badge.title = `${count} ${count === 1 ? "QSO" : "QSOs"} on ${name} · ${label}`;
    cell.append(badge);
  }

  const history = dxHistory?.[spot.call];
  if (spot.band !== "Other" && !history?.[spot.band] && history?.["Unknown band"]) {
    const status = document.createElement("span");
    status.className = "dx-worked-status";
    status.textContent = "Band uncertain";
    decorateQsoStatus(status, false, false, true);
    cell.append(status);
  }

  if (selectedDX === spot.id) {
    const detail = document.createElement("span");
    detail.className = "dx-call-history";
    detail.textContent = callHistory(spot, entries);
    cell.append(detail);
  }
}

function decorateEntityStatus(spot, countryCell, bandCell, modeCell) {
  const entity = dxccHistory?.[spot.id];
  const groups = Object.values(entity || {});
  const confirmed = dxccQsl?.[spot.id] || {};
  const confirmedGroups = Object.values(confirmed);
  const countryStatus = decorateQsoStatus(countryCell, groups.length > 0, confirmedGroups.length > 0, !entity);
  countryCell.title = `DXCC entity · ${countryStatus}`;
  const bandStatus = decorateQsoStatus(bandCell,
    groups.some((bands) => bands[spot.band]), confirmedGroups.some((bands) => bands[spot.band]),
    !entity || spot.band === "Other" || groups.some((bands) => bands["Unknown band"]));
  bandCell.title = `DXCC on ${spot.band} · ${bandStatus}`;
  const modeStatus = decorateQsoStatus(modeCell,
    Boolean(entity?.[spot.modeGroup]), Boolean(confirmed[spot.modeGroup]),
    !entity || !spot.modeGroup || Boolean(entity["Unknown mode"]));
  modeCell.title = `DXCC in ${spot.modeGroup || spot.mode} · ${modeStatus}`;
}

function dxccCell(row, spot) {
  const cell = textCell(row, "", "dxcc-history");
  const entity = dxccHistory?.[spot.id];
  if (!entity) {
    cell.textContent = dxHistory ? "No entity match" : "—";
    return;
  }

  const group = spot.modeGroup;
  if (!group) {
    cell.textContent = "Mode group unknown";
    return;
  }
  const line = document.createElement("div");
  const mode = document.createElement("span");
  mode.className = "dxcc-mode";
  mode.textContent = group;
  line.append(mode);
  const counts = entity[group] || {};
  const confirmed = dxccQsl?.[spot.id]?.[group] || {};
  const spotBand = document.createElement("span");
  spotBand.className = "dxcc-spot-band";
  spotBand.textContent = spot.band;
  const status = decorateQsoStatus(spotBand, Boolean(counts[spot.band]), Boolean(confirmed[spot.band]),
    spot.band === "Other" || Boolean(counts["Unknown band"]) ||
    Boolean(entity["Unknown mode"]?.[spot.band] || entity["Unknown mode"]?.["Unknown band"]));
  spotBand.textContent += " · " + status;
  line.append(spotBand);
  for (const name of bandOrder) {
    if (name === spot.band || !counts[name]) continue;
    const value = document.createElement("span");
    value.className = "dxcc-band";
    value.textContent = name;
    const bandStatus = decorateQsoStatus(value, true, confirmed[name]);
    value.title = `${counts[name]} ${counts[name] === 1 ? "QSO" : "QSOs"} · ${group} · ${bandStatus}`;
    line.append(value);
  }
  if (counts["Unknown band"]) line.append("Band unknown");
  cell.append(line);
}

function showLogStatus(text, state = "") {
  dxLogStatus.textContent = text;
  dxLogOverview.textContent = text;
  dxLogOverview.dataset.state = state;
}

async function refreshHistory() {
  if (historyPath === null || program.value !== "DX" || quitting) return;
  const request = ++historyRequest;
  showLogStatus("Reading log…");
  try {
    const result = await post("/api/dx/history", {path: historyPath});
    if (request !== historyRequest || quitting) return;
    dxHistory = result.history;
    dxccHistory = result.dxcc;
    qslHistory = result.qsl;
    dxccQsl = result.dxccQsl;
    qslSupported = result.qslSupported === true;
    if (typeof result.path === "string") {
      if (dxLogPath.value.trim() === historyPath) dxLogPath.value = result.path;
      historyPath = result.path;
    }
    try { localStorage.setItem("log4omADIFPath", historyPath); }
    catch { /* A successful load still applies to this session. */ }
    const matches = Object.values(dxHistory).filter((bands) => Object.keys(bands).length).length;
    const summary = `Log loaded · ${matches} spotted ${matches === 1 ? "callsign" : "callsigns"} found in your log.`;
    showLogStatus(qslSupported ? summary : summary + " Confirmation fields unavailable.", "ok");
  } catch (error) {
    if (request !== historyRequest || quitting) return;
    dxHistory = dxccHistory = qslHistory = dxccQsl = null;
    qslSupported = false;
    showLogStatus(error.message, "error");
  }
  draw();
}

function loadSelectedHistory(path) {
  historyPath = path;
  dxHistory = dxccHistory = qslHistory = dxccQsl = null;
  qslSupported = false;
  draw();
  return refreshHistory();
}
byId("dx-log-link").addEventListener("click", () => {
  byId("dx-log").open = true;
  byId("dx-log").querySelector("summary")?.focus({preventScroll: true});
});
byId("dx-log-form").addEventListener("submit", (event) => {
  event.preventDefault();
  if (!dxLogChoose.disabled) loadSelectedHistory(dxLogPath.value.trim());
});
dxLogChoose.addEventListener("click", async () => {
  if (dxLogChoose.disabled) return;
  dxLogChoose.disabled = dxLogLoad.disabled = true;
  try {
    const result = await post("/api/dx/choose-log", {});
    if (!quitting && result.path) {
      dxLogPath.value = result.path;
      await loadSelectedHistory(result.path);
    }
  } catch (error) {
    if (!quitting) showLogStatus(error.message, "error");
  } finally {
    dxLogChoose.disabled = dxLogLoad.disabled = false;
  }
});
dxSearch.addEventListener("input", () => { draw(); queuePanadapter(); });

function draw() {
  const dx = program.value === "DX";
  byId("single-band-control").hidden = dx;
  byId("single-mode-control").hidden = dx;
  dxBandPicker.hidden = !dx;
  dxModePicker.hidden = !dx;
  byId("dx-band-value").textContent = dxBands.size ? [...dxBands].join(", ") : "All bands";
  byId("dx-mode-value").textContent = dxModes.size ? [...dxModes].map(name=>name==="PHONE"?"Phone":name).join(", ") : "All modes";
  const search = dx ? dxSearch.value.trim().toUpperCase() : "";
  const filtered = window.RadioDeskSpotSelection(spots.filter((spot) =>
    (!search || spot.call.toUpperCase().includes(search)) &&
    (!program.value || spot.program === program.value) &&
    (dx ? !dxBands.size || dxBands.has(spot.band) : !band.value || spot.band === band.value) &&
    (!continent.value || spot.continent === continent.value) &&
    (dx ? !dxModes.size || (dxModes.has(dxModeChoice(spot)) || (dxModes.has("DATA") && spot.modeType==="DATA")) : !mode.value || spot.mode === mode.value)
  ), Number(spotAge.value)).sort(sortSpots);
  nextSpotExpiry = filtered.reduce((next, spot) => Math.min(next, (spot.time+Number(spotAge.value))*1000), Infinity);
  const focusId = rows.contains(document.activeElement) ? document.activeElement.dataset.spot : "";
  const fragment = document.createDocumentFragment();
  byId("map-title").textContent = dx ? "DX map" : "Activation map";
  byId("activation-map").setAttribute("aria-label", dx ? "Map of DX stations" : "Map of active parks and summits");
  byId("map-legend-activations").hidden = dx;
  byId("map-legend-dx").hidden = !dx;
  byId("dx-log").hidden = !dx;
  byId("dx-log-summary").hidden = !dx;
  byId("dx-qso-legend").hidden = !dx;
  for (const id of ["dx-search-control", "dx-country-heading", "dx-history-heading", "dx-dxcc-heading", "dx-spotter-heading"]) {
    byId(id).hidden = !dx;
  }
  byId("continent-heading").hidden = dx;
  byId("spot-detail-heading").hidden = dx;
  byId("table-hint").textContent = window.SpotterLayout?.stationControls===false ? "Select a spot for station details. Tune your radio manually." : spotterLog.checked
    ? (dx ? "Select a callsign to fill Log QSO and show history. Select a frequency to tune."
      : "Select a callsign to fill Log QSO or a frequency to tune and fill it.")
    : dx ? "Select a callsign for QSO history or a frequency to tune."
      : "Click a frequency to tune the radio.";
  activationMap?.update(filtered, spotTuningDisabled, dx);
  for (const spot of filtered) {
    const row = document.createElement("tr");
    row.classList.toggle("tuned", spot.id === lastTuned);
    textCell(row, spot.time ? utc.format(spot.time * 1000) : "–", "time");
    const callCell = textCell(row, dx ? "" : spot.call, "call");
    const worked = dxHistory?.[spot.call] || {};
    const qsl = qslHistory?.[spot.call];
    let countryCell;
    if (dx) {
      const lookup = document.createElement("button");
      lookup.type = "button";
      lookup.className = "dx-call";
      lookup.textContent = spot.call;
      lookup.dataset.spot = `call:${spot.id}`;
      const callStatus = decorateQsoStatus(lookup, Object.keys(worked).length > 0,
        qsl && (qsl.bands.length || qsl.confirmedModes.length));
      lookup.title = `${callStatus} · Show QSO history`;
      lookup.setAttribute("aria-expanded", String(selectedDX === spot.id));
      lookup.addEventListener("click", () => {
        fillSpotterLog(spot);
        selectedDX = selectedDX === spot.id ? "" : spot.id;
        draw();
      });
      callCell.append(lookup);
      countryCell = textCell(row, spot.location || "–", "dx-country");
    }
    const button = document.createElement("button");
    button.type = "button";
    button.textContent = mhz(spot.hz) + " MHz";
    button.dataset.spot = spot.id;
    button.className = "frequency";
    if (dx) button.classList.add("dx-frequency", bandClass(spot.band));
    button.disabled = spotTuningDisabled(spot);
    if (!busy && button.disabled) button.title = "Waiting for fresh spots";
    button.addEventListener("click", () => tune(spot));
    row.insertCell().append(button);
    if (!dx && spotterLog.checked) {
      const station = document.createElement("button");
      station.type = "button";
      station.className = "dx-call";
      station.textContent = spot.call;
      station.dataset.spot = `call:${spot.id}`;
      station.title = "Fill QSO form";
      station.addEventListener("click", () => fillSpotterLog(spot));
      callCell.textContent = "";
      callCell.append(station);
    }
    const bandCell = textCell(row, spot.band, dx ? "dx-spot-band" : undefined);
    bandCell.classList.add("spot-band");
    const modeCell = textCell(row, spot.mode, "mode");

    if (dx) {
      decorateEntityStatus(spot, countryCell, bandCell, modeCell);

      dxHistoryCell(row, spot);
      dxccCell(row, spot);
      const spotterCell = textCell(row, spot.spotter || "–", "dx-spotter");
      if (spot.comment) spotterCell.title = spot.comment;
      fragment.append(row);
      continue;
    }

    const park = row.insertCell();
    const badge = document.createElement("span");
    badge.className = "program-badge program-" + spot.program.toLowerCase();
    badge.textContent = spot.program;
    park.append(badge, " ");
    const url = referenceURL(spot);
    if (url) {
      const link = document.createElement("a");
      link.href = url;
      link.target = "_blank";
      link.rel = "noopener";
      link.textContent = spot.reference;
      park.append(link);
    } else {
      park.append(spot.reference || "–");
    }
    const name = document.createElement("span");
    name.className = "park-name";
    name.textContent = spot.park;
    park.append(name);
    const area = textCell(row, spot.continent);
    if (spot.location) area.title = spot.location;
    if (spot.comment) callCell.title = spot.comment;
    fragment.append(row);
  }
  rows.replaceChildren(fragment);
  if (focusId) [...rows.querySelectorAll("button")].find((button) =>
    button.dataset.spot === focusId)?.focus({preventScroll: true});
  byId("reset").hidden = !(band.value || continent.value || mode.value ||
    (dx ? dxBands.size || dxModes.size || search : program.value));
  byId("count").textContent = updated
    ? `${filtered.length} spots · last ${Number(spotAge.value)/60} min`
    : (feedError ? "Spot feeds unavailable" : "Loading spots…");
  const empty = byId("empty");
  empty.hidden = filtered.length > 0;
  empty.textContent = feedError || (!updated ? "Loading spots…"
    : spots.length ? "No spots match the filters."
    : dx ? (received ? `Spothole returned ${received} records. None qualified as recent DX spots.`
      : "Spothole returned an empty feed.")
    : "There are no active spots right now.");
  for (const header of headers) {
    const selected = header.dataset.key === sortKey;
    header.querySelector("span").textContent = selected ? (sortDirection < 0 ? "↓" : "↑") : "";
    if (selected) header.setAttribute("aria-sort", sortDirection < 0 ? "descending" : "ascending");
    else header.removeAttribute("aria-sort");
  }
}

async function refresh() {
  if (quitting) return;
  clearTimeout(refreshTimer);
  const request = ++feedRequest;
  const dx = program.value === "DX";
  let delay = 60;
  try {
    const url=dx ? dxSpotRequest() : "/api/spots";
    if(dx)dxQueryKey=url;
    const reply = await fetch(url, {cache: "no-store"});
    if (!reply.ok) throw new Error("Could not load the spot list.");
    const data = await reply.json();
    if (request !== feedRequest || quitting) return;
    spots = data.spots;
    updated = data.updated;
    feedError = data.error;
    received = data.received;
    bandOrder = data.bands;
    window.SpotterQso?.setBands(data.bandRanges);
    delay = Math.max(5, data.retryIn + 1);
    if (dx) {
      updateDxBandChoices();
      updateDxModeChoices();
    } else {
      const activeBands = new Set(spots.map((spot) => spot.band));
      if (band.value) activeBands.add(band.value);
      putOptions(band, bandOrder.filter((value) => activeBands.has(value)), "All bands");
    }
    const modes = new Set(spots.map((spot) => spot.mode));
    if (!dx) {
      if (mode.value) modes.add(mode.value);
      putOptions(mode, [...modes].sort(compare.compare), "All modes");
    }
  } catch (error) {
    if (request === feedRequest) feedError = "Could not load the spot list.";
  } finally {
    if (request !== feedRequest || quitting) return;
    const indicator = byId("feed-dot");
    indicator.className = "dot " + (feedError ? "warn" : "live");
    byId("feed-status").textContent = feedError || (updated
      ? `Spots updated ${utc.format(updated * 1000)} UTC` : "Waiting for spots…");
    draw();
    queuePanadapter();
    if (dx && updated) refreshHistory();
    refreshTimer = setTimeout(refresh, delay * 1000);
  }
}

async function post(path, data) {
  const response = await fetch(path, {
    method: "POST",
    headers: {"Content-Type": "application/json", "X-Spotter-Token": token},
    body: JSON.stringify(data),
  });
  const result = await response.json();
  if (!response.ok) {
    throw Object.assign(new Error(result.error || "The request could not be completed."),
      {status: response.status});
  }
  return result;
}

byId("quit").addEventListener("click", async (event) => {
  const button = event.currentTarget;
  button.disabled = true;
  quitting = true;
  try {
    await post("/api/quit", {});
    document.querySelector("main").replaceChildren();
    const status = document.createElement("p");
    status.className = "quit-message";
    status.textContent = "SM6YEC RadioDesk has stopped. You can close this tab.";
    document.querySelector("main").append(status);
  } catch (error) {
    quitting = false;
    button.disabled = false;
    message(error.message, "error");
    refresh();
  }
});

const spotSync = window.createRadioDeskSpotSync({
  request: async (data) => {
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), 5000);
    try {
      const response = await fetch("/api/panadapter", {method: "POST",
        headers: {"Content-Type": "application/json", "X-Spotter-Token": token},
        body: JSON.stringify(data), signal: controller.signal});
      const result = await response.json();
      if (!response.ok) throw new Error(result.error || "Could not update radio spots.");
      return result;
    } finally { clearTimeout(timer); }
  },
  status: (result, sent) => {
    if (quitting) return;
    const visible = panadapter.checked && connectedHost === sent.host && window.SpotterLayout?.stationControls!==false;
    setPanadapterStatus(result.error || (!sent.enabled ? "Waiting for fresh spots…"
      : result.pending ? "Sending spots…" : "Spots synced"), visible);
  },
});
let panadapterSelection = "";
function setPanadapterStatus(text, visible) {
  panadapterStatus.hidden = !visible;
  if (panadapterStatus.textContent !== text) panadapterStatus.textContent = text;
}
function queuePanadapter(forceOff = false) {
  if (quitting) return;
  const payload = {host: connectedHost,
    enabled: !forceOff && window.SpotterLayout?.stationControls!==false && panadapter.checked && !!connectedHost && !!updated,
    maxAge: Number(spotAge.value),
    program: program.value, band: band.value, bands: program.value === "DX" ? [...dxBands] : [],
    continent: continent.value, mode: mode.value, modes: program.value === "DX" ? [...dxModes] : [],
    search: program.value === "DX" ? dxSearch.value.trim().toUpperCase() : "",
  };
  const visible = !forceOff && panadapter.checked && !!connectedHost && window.SpotterLayout?.stationControls!==false;
  const selection = JSON.stringify(payload);
  if (!visible) setPanadapterStatus("", false);
  else if (!updated) setPanadapterStatus("Waiting for fresh spots…", true);
  else if (selection !== panadapterSelection) setPanadapterStatus("Sending spots…", true);
  panadapterSelection = selection;
  return spotSync.update(payload);
}
panadapter.addEventListener("change", () => queuePanadapter());
spotAge.addEventListener("change", () => {
  try { localStorage.setItem("radioDeskCommonSpotAge", spotAge.value); } catch { /* Optional. */ }
  draw();
  queuePanadapter();
});
window.addEventListener("radiodesk-station-controls", () => queuePanadapter());
// Heartbeat also displays worker progress between feed refreshes. If the tab
// closes or stops heartbeating, the server lease actively removes our spots.
setInterval(() => {
  if (quitting) return;
  if (Date.now() > nextSpotExpiry) draw();
  if (connectedHost) queuePanadapter();
}, 5000);

function canReadQsoRadio() {
  return window.SpotterLayout?.stationControls!==false && !!connectedHost && !!slice.value && !busy && !quitting;
}

async function readQsoRadio() {
  const address = connectedHost;
  const selection = slice.value;
  const chosen = radioSlices.find((entry) => selection === String(entry.id));
  if (!address || !chosen) throw new Error("Connect to FlexRadio and select a receiver slice first.");
  let result;
  try {
    result = await post("/api/radio", {host: address});
  } catch (error) {
    if (error.status === 502 && connectedHost === address && !busy) {
      clearRadio();
      byId("connect").textContent = "Connect";
      message("Radio connection lost. Click Connect to resume.", "error");
      draw();
    }
    throw error;
  }
  if (address !== connectedHost || selection !== slice.value) return null;
  const current = result.slices.find((entry) => entry.id === chosen.id &&
    entry.letter === chosen.letter && entry.owner === chosen.owner);
  if (!current?.mhz) throw new Error("The receiver slice has changed. Refresh the slices and try again.");
  return current;
}

let radioGeneration = 0;
function clearRadio() {
  queuePanadapter(true);
  radioGeneration += 1;
  dspResult = null;
  dspLastAction = "";
  dspHasError = false;
  byId("dsp-status").hidden = true;
  byId("dvk-status").hidden = true;
  connectedHost = "";
  radioSlices = [];
  slice.replaceChildren(new Option("Connect first", ""));
  slice.disabled = true;
  panadapter.checked = false;
  panadapter.disabled = true;
  panadapterStatus.textContent = "";
}

byId("radio-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  if (busy) return;
  const address = host.value.trim();
  clearRadio();
  busy = true;
  byId("quit").disabled = true;
  byId("connect").disabled = true;
  host.disabled = true;
  message("Reading receiver slices from FlexRadio…");
  draw();
  try {
    const result = await post("/api/radio", {host: address, connect: true});
    if (!result.slices.length) throw new Error("The radio is responding. Open a receiver slice in Maestro or SmartSDR and reconnect.");
    radioSlices = result.slices;
    connectedHost = address;
    try { localStorage.setItem("flexAddress", address); }
    catch { /* Address storage is optional. */ }
    slice.replaceChildren(new Option("Select a slice", ""));
    for (const entry of radioSlices) {
      const name = entry.letter ? `${entry.letter} (no. ${entry.id})` : `No. ${ entry.id}`;
      const details = [entry.mhz ? mhz(Number(entry.mhz) * 1000000) + " MHz" : "", entry.mode].filter(Boolean);
      slice.add(new Option([name, ...details].join(" · "), String(entry.id)));
    }
    if (radioSlices.length === 1) slice.value = String(radioSlices[0].id);
    slice.disabled = false;
    panadapter.disabled = false;
    byId("connect").textContent = "Refresh slices";
    message(radioSlices.length === 1 ? "Radio ready to tune." : "Select the slice to tune.", "ok");
    window.SpotterQso?.radioReady();
  } catch (error) {
    message(error.message, "error");
  } finally {
    busy = false;
    byId("quit").disabled = false;
    byId("connect").disabled = false;
    host.disabled = false;
    draw();
  }
});

slice.addEventListener("change", () => window.SpotterQso?.radioReady());

host.addEventListener("input", () => {
  clearRadio();
  byId("connect").textContent = "Connect";
  message("Connect to tune the radio from a spot.");
});

async function tune(spot, restoreTableFocus = true) {
  if (busy) return;
  fillSpotterLog(spot);
  if(window.SpotterLayout?.stationControls===false){
    lastTuned=spot.id;byId("selection-status").textContent=`${spot.call} · ${mhz(spot.hz)} MHz · ${spot.mode} · Tune your radio manually.`;draw();return;
  }
  const sendLookup = log4om.checked;
  copyReference.hidden = true;
  copyReferenceStatus.textContent = "";
  const target = radioSlices.find((entry) => slice.value === String(entry.id));
  if (!connectedHost || !target) {
    message(connectedHost ? "Select a receiver slice first." : "Enter the radio IP address and click Connect.", "error");
    (connectedHost ? slice : host).focus();
    return;
  }
  busy = true;
  byId("quit").disabled = true;
  byId("connect").disabled = true;
  host.disabled = true;
  slice.disabled = true;
  message(`Tuning to ${spot.call} on ${mhz(spot.hz)} MHz …`);
  draw();
  try {
    const result = await post("/api/tune", {
      host: connectedHost, slice: target, spotId: spot.id, log4om: sendLookup, log4omPort: byId("log4om-remote-port").valueAsNumber,
    });
    lastTuned = spot.id;
    const status = `Slice ${target.letter || target.id} tuned to ${mhz(result.hz)} MHz · ${spot.call}`;
    const lookup = result.log4om;
    if (log4om.checked && lookup && !lookup.error && lookup.referenceStatus !== "added" && referenceURL(spot)) {
      copyReference.dataset.reference = spot.reference;
      copyReference.dataset.program = spot.program;
      copyReference.textContent = `Copy ${spot.program} ref ${spot.reference}`;
      copyReference.hidden = false;
    }
    const loggerUpdates = [];
    if (lookup && !lookup.error) loggerUpdates.push("Callsign sent to Log4OM");
    if (lookup?.referenceStatus === "added") loggerUpdates.push(`${spot.program} ${spot.reference} in Awards`);
    if (lookup?.referenceStatus === "check") loggerUpdates.push(`Check ${spot.reference} in Awards before saving`);
    const awardMessages = {
      window: "Could not identify a visible Log4OM window. Open or restore Log4OM.",
      multiple: "More than one Log4OM window has Awards open",
      accessiblemenu: "Could not locate the Award menu through Windows accessibility",
      callsign: "Could not verify the callsign in the Log4OM form",
      program: `Could not select ${spot.program} in Awards`,
      search: `${spot.program} selected, but Spotter could not fill the References search box`,
      reference: "Log4OM did not show an exact reference match",
      button: "Could not verify the reference selection next to the green plus",
    };
    if (awardMessages[lookup?.referenceStatus]) {
      copyReferenceStatus.textContent = awardMessages[lookup.referenceStatus];
      loggerUpdates.push(awardMessages[lookup.referenceStatus]);
    }
    if (lookup?.noteStatus === "added") loggerUpdates.push("Site name added to Note");
    if (lookup?.noteStatus === "unavailable") loggerUpdates.push("Could not verify the site name in Log4OM Note");
    if (lookup?.error) loggerUpdates.push(lookup.error);
    const detail = loggerUpdates.length ? " · " + loggerUpdates.join(" · ") : "";
    message(status + detail, lookup?.error ? "error" : "ok");
    const name = target.letter ? `${target.letter} (no. ${target.id})` : `No. ${ target.id}`;
    slice.selectedOptions[0].textContent = `${name} · ${mhz(result.hz)} MHz`;
  } catch (error) {
    message(error.message, "error");
  } finally {
    busy = false;
    byId("quit").disabled = false;
    byId("connect").disabled = false;
    host.disabled = false;
    slice.disabled = false;
    draw();
    if (restoreTableFocus) {
      [...rows.querySelectorAll("button")].find((button) => button.dataset.spot === spot.id)?.focus({preventScroll: true});
    }
  }
}

let showingDX = false;
function changeFilters() {
  const dx = program.value === "DX";
  if (dx !== showingDX) {
    showingDX = dx;
    byId("spot-table").classList.toggle("dx-table", dx);
    if (headers.some((header) => header.dataset.key === sortKey &&
      (dx ? header.id === "continent-heading" : header.id.startsWith("dx-")))) {
      sortKey = "time";
      sortDirection = -1;
    }
    dxSearch.value = "";
    band.value = continent.value = mode.value = "";
    historyRequest++;
    dxHistory = dxccHistory = qslHistory = dxccQsl = null;
    qslSupported = false;
    showLogStatus(historyPath === null ? "Log not loaded." : "Waiting to load the saved log.");
    selectedDX = "";
    spots = [];
    updated = feedError = received = null;
    queuePanadapter();
    byId("feed-dot").className = "dot";
    byId("feed-status").textContent = "Loading spots…";
    draw();
    refresh();
    return;
  }
  if(dx && dxSpotRequest()!==dxQueryKey){spots=[];updated=null;queuePanadapter();draw();refresh();return;}
  draw();
  queuePanadapter();
}

for (const filter of [program, band, continent, mode]) filter.addEventListener("change", changeFilters);
byId("reset").addEventListener("click", () => {
  if (program.value === "DX") {
    dxSearch.value = "";
    dxBands.clear();
    dxModes.clear();
    updateDxBandChoices();
    updateDxModeChoices();
  } else program.value = "";
  band.value = continent.value = mode.value = "";
  changeFilters();
  (program.value === "DX" ? byId("dx-band-summary") : band).focus();
});
for (const header of headers) {
  header.querySelector("button").addEventListener("click", () => {
    const key = header.dataset.key;
    sortDirection = key === sortKey ? -sortDirection : (key === "time" ? -1 : 1);
    sortKey = key;
    draw();
  });
}
refresh();

// Radio DVK: use the recordings already stored in the FlexRadio.
let dvkBusy = false;
let dvkStopPending = false;
let dvkTimer;
const dvkButtons = Array.from({length: 12}, (_, index) => byId(`dvk-${index + 1}`));
async function refreshDvk(action = "status", id) {
  if (quitting || (window.SpotterLayout?.stationControls===false&&action!=="stop") || !connectedHost) return;
  if (dvkBusy) { if (action === "stop") dvkStopPending = true; return; }
  clearTimeout(dvkTimer);
  dvkBusy = true;
  const host = connectedHost;
  const generation = radioGeneration;
  if (action === "play") dvkButtons.forEach(button => button.disabled = true);
  try {
    const result = await post("/api/dvk", {host, action, id, slice: radioSlices.find(entry => slice.value === String(entry.id)) || null});
    if (generation !== radioGeneration || host !== connectedHost) return;
    const idle = result.state?.status === "idle" && result.state?.enabled === "1";
    dvkButtons.forEach((button, index) => {
      const slot = result.slots?.[index + 1];
      const label = `▶ DVK${index + 1}`;
      if (button.textContent !== label) button.textContent = label;
      button.title = slot?.name ? `Play memory ${index + 1}: ${slot.name}` : `Play memory ${index + 1}`;
      button.disabled = !idle || !(Number(slot?.duration) > 0);
    });
    byId("dvk-status").textContent = "";
    byId("dvk-status").hidden = true;
  } catch (error) {
    if (generation !== radioGeneration || host !== connectedHost) return;
    dvkButtons.forEach(button => button.disabled = true);
    byId("dvk-status").textContent = error.message;
    byId("dvk-status").hidden = false;
  } finally {
    dvkBusy = false;
    if (dvkStopPending) {
      dvkStopPending = false;
      if (generation === radioGeneration) refreshDvk("stop");
      else dvkTimer = null;
    }
    else if (!quitting && connectedHost) dvkTimer = setTimeout(() => refreshDvk(), 1500);
  }
}
dvkButtons.forEach((button, index) => button.addEventListener("click", () => refreshDvk("play", index + 1)));
document.addEventListener("keydown", event => {
  if (event.repeat || event.altKey || event.ctrlKey || event.metaKey || event.shiftKey) return;
  if (event.key === "Escape" && connectedHost) {
    event.preventDefault(); refreshDvk("stop"); return;
  }
  // Esc is the only DVK keyboard shortcut.

});
const dvkConnectionWatcher = setInterval(() => {
  if (quitting) { clearInterval(dvkConnectionWatcher); clearTimeout(dvkTimer); return; }
  if (!connectedHost || window.SpotterLayout?.stationControls===false) {
    dvkButtons.forEach(button => button.disabled = true);
    clearTimeout(dvkTimer); dvkTimer = null;
  } else if (!dvkTimer && !dvkBusy) refreshDvk();
}, 750);

// Fixed filter buttons. Background reads never disable buttons or rewrite
// their labels. Only the filter explicitly being changed is temporarily locked.
const dspKeys = ["nb", "nr", "anf", "nrf", "nrl", "nrs", "rnn", "anfl", "anft"];
const functionButtons = dspKeys.map(key => byId(`dsp-${key}`));
let dspReading = false;
let dspResult = null;
let dspEpoch = 0;
let dspLastAction = "";
let dspHasError = false;
const dspPending = new Set();
function renderDsp() {
  const target = radioSlices.find(entry => slice.value === String(entry.id));
  const current = dspResult?.slice;
  const sameSlice = target && current && ["id", "owner", "letter"].every(key => target[key] === current[key]);
  functionButtons.forEach((button, index) => {
    const key = dspKeys[index];
    const mode = current?.mode?.toUpperCase();
    const active = !!sameSlice && dspResult?.controls?.[key] === true;
    const unavailable = (["anf", "anfl", "anft"].includes(key) && ["CW", "RTTY", "DIGU", "DIGL", "FDVU", "FDVL"].includes(mode)) ||
      (key === "rnn" && mode === "CW") || ["FM", "NFM", "DFM", "DSTR"].includes(mode);
    const unknown = !Object.prototype.hasOwnProperty.call(dspResult?.controls || {}, key);
    const disabled = quitting || !connectedHost || !sameSlice || dspPending.has(key) || unknown || (unavailable && !active);
    if (button.disabled !== disabled) button.disabled = disabled;
    const pressed = String(active);
    if (button.getAttribute("aria-pressed") !== pressed) button.setAttribute("aria-pressed", pressed);
    button.title = unknown ? `${key.toUpperCase()}: not reported by this radio` :
      `${key.toUpperCase()} ${active ? "on — click to turn off" : "off — click to turn on"} · RX slice ${current?.letter || current?.id}`;
  });
}
functionButtons.forEach((button, index) => button.addEventListener("click", () => refreshDsp(dspKeys[index])));
async function refreshDsp(control) {
  if (quitting || (!control && (dspReading || dspPending.size))) return;
  const target = radioSlices.find(entry => slice.value === String(entry.id));
  if (window.SpotterLayout?.stationControls===false || !connectedHost || !target) { dspResult = null; renderDsp(); return; }
  if (control && (dspPending.has(control) || !Object.prototype.hasOwnProperty.call(dspResult?.controls || {}, control))) return;
  const host = connectedHost, generation = radioGeneration, selected = slice.value;
  let epoch;
  let enabled;
  if (control) {
    enabled = !dspResult.controls[control];
    dspPending.add(control);
    epoch = ++dspEpoch;
    renderDsp();
  } else { dspReading = true; epoch = dspEpoch; }
  try {
    const result = await post("/api/dsp", {host, slice: target, action: control ? "set" : "status", control, enabled});
    if (host !== connectedHost || generation !== radioGeneration || selected !== slice.value) return;
    // A status request started before a click must not overwrite its result.
    if (epoch !== dspEpoch) return;
    dspResult = result;
    if (control) dspHasError = false;
    if (!dspHasError) {
      byId("dsp-status").textContent = "";
      byId("dsp-status").hidden = true;
    }
  } catch (error) {
    if (host === connectedHost && generation === radioGeneration && selected === slice.value && epoch === dspEpoch) {
      // Keep confirmed states so an error cannot strand every button disabled.
      dspLastAction = `${control ? control.toUpperCase() + ": " : ""}${error.message}`;
      byId("dsp-status").textContent = dspLastAction;
      byId("dsp-status").hidden = false;
      dspHasError = true;
    }
  } finally {
    if (control) dspPending.delete(control); else dspReading = false;
    renderDsp();
  }
}
slice.addEventListener("change", () => { dspResult = null; dspLastAction = ""; dspHasError = false; byId("dsp-status").hidden = true; ++dspEpoch; renderDsp(); refreshDsp(); });
renderDsp();
const dspWatcher = setInterval(() => {
  if (quitting) { clearInterval(dspWatcher); return; }
  refreshDsp();
}, 1500);

// Native details panels keep their own open/collapsed preference. Folding a
// panel never closes the radio session or changes any radio setting.
for (const [id, preference] of [
  ["radio-tools-panel", "spotter-radio-panel-open"],
  ["radio-connection-panel", "spotter-radio-connection-open"],
]) {
  const panel = byId(id);
  try {
    const saved = localStorage.getItem(preference);
    if (saved !== null) panel.open = saved !== "false";
  } catch (_) {}
  panel.addEventListener("toggle", () => {
    try { localStorage.setItem(preference, String(panel.open)); } catch (_) {}
  });
}

byId("radio-diagnostics").addEventListener("click", async () => {
  if (!connectedHost) { message("Connect to the radio before saving diagnostics.", "error"); return; }
  try {
    const data = await post("/api/diagnostics", {host: connectedHost});
    const url = URL.createObjectURL(new Blob([JSON.stringify(data, null, 2)], {type:"application/json"}));
    const link = document.createElement("a"); link.href=url; link.download="RadioDesk-radio-diagnostics.json";
    document.body.appendChild(link); link.click(); link.remove(); setTimeout(()=>URL.revokeObjectURL(url),1000);
    message("Radio diagnostics saved. No transmission was started.", "ok");
  } catch(error) { message(error.message, "error"); }
});
