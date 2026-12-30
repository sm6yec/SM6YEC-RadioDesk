"use strict";
// Only this panel is updated. No rebuilding controls, no TX/filter commands.
(() => {
  const settings = {
    signal: {min: -121, max: -13, unit: "dBm"},
    power: {min: 0, max: 120, unit: "W"},
    level: {min: -40, max: 10, unit: "dBFS"},
    compression: {min: 0, max: 25, unit: "dB"},
    swr: {min: 1, max: 3, unit: ":1"},
  };
  const parts = Object.fromEntries(Object.keys(settings).map(key => [key, {
    row: byId(`meter-${key}`), bar: byId(`meter-${key}-bar`), value: byId(`meter-${key}-value`),
  }]));
  let inFlight = false, lastSample = 0, currentGeneration = -1, currentSelection = "";
  const panel = byId("radio-tools-panel");
  const setText = (element, value) => { if (element.textContent !== value) element.textContent = value; };
  function render(result, status) {
    const tx = result?.transmitting === true;
    setText(byId("meter-state"), !connectedHost ? "Disconnected" : tx ? "TX" : result?.transmitting === false ? "RX" : "Waiting");
    byId("meter-state").dataset.tx = String(tx);
    for (const [key, config] of Object.entries(settings)) {
      const item = result?.meters?.[key];
      const value = (tx || key === "signal") && typeof item?.value === "number" && Number.isFinite(item.value) ? item.value : null;
      const part = parts[key];
      let signalText = "";
      if (key === "signal" && value !== null) {
        // Conventional S9 reference: -73 dBm below 30 MHz, -93 dBm on VHF.
        const rx = radioSlices.find(entry => slice.value === String(entry.id));
        const reference = Number(result?.rxMhz || rx?.mhz) >= 30 ? -93 : -73;
        const strength = value > reference ? `S9 +${Math.round(value - reference)}` :
          `S${Math.max(0, Math.min(9, Math.round(9 + (value - reference) / 6)))}`;
        signalText = `${strength} · ${value.toFixed(0)} dBm`;
        const floor = reference - 48, ceiling = reference + 60;
        config.min = floor; config.max = ceiling;
      }
      const number = value === null ? "—" : key === "signal" ? signalText : key === "swr" ? `${value.toFixed(2)}:1` :
        `${value.toFixed(key === "power" && value >= 10 ? 0 : 1)} ${item.unit || config.unit}`;
      setText(part.value, number);
      const amount = key === "compression" && value !== null ? Math.abs(value) : value;
      const percent = amount === null ? 0 : Math.min(100, Math.max(0, (amount - config.min) / (config.max - config.min) * 100));
      if (part.bar.value !== percent) part.bar.value = percent;
      part.bar.setAttribute("aria-valuetext", number);
      part.row.dataset.warning = String(value !== null && (key === "level" && value >= -10 && value <= 0));
      part.row.dataset.danger = String(value !== null && (key === "swr" && value >= 2.5 || key === "level" && value > 0 || key === "power" && value >= 100 || key === "signal" && value > config.min + 48));
      part.row.title = item?.source ? `Radio meter: ${item.source}` : "No matching meter reported by the radio";
    }
    const notice = status || result?.error || "";
    setText(byId("meter-status"), notice);
    byId("meter-status").hidden = !notice;
  }
  async function refreshMeters() {
    if (quitting) { clearInterval(watcher); render(null, "Spotter stopped."); return; }
    if (currentGeneration !== radioGeneration || currentSelection !== slice.value) {
      currentGeneration = radioGeneration; currentSelection = slice.value; lastSample = 0; render(null);
    }
    if (!connectedHost) { render(null); return; }
    if (panel && panel.open === false) return;
    if (window.SpotterLayout && !window.SpotterLayout.isVisible("radio")) return;
    if (lastSample && Date.now() - lastSample > 1800) render(null, "Waiting for fresh radio data…");
    if (inFlight) return;
    const host = connectedHost, generation = radioGeneration, selection = slice.value;
    const selectedSlice = radioSlices.find(entry => selection === String(entry.id));
    inFlight = true;
    try {
      const result = await post("/api/meters", {host, slice: selectedSlice || null});
      if (host !== connectedHost || generation !== radioGeneration || selection !== slice.value || quitting) return;
      lastSample = Date.now();
      window.SpotterBands?.radioUpdate(result, selectedSlice, host, generation);
      render(result);
    } catch (error) {
      if (host === connectedHost && generation === radioGeneration && selection === slice.value) render(null, error.message);
    } finally { inFlight = false; }
  }
  render(null);
  const watcher = setInterval(refreshMeters, 200);
})();
