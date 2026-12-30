"use strict";
(() => {
  const bands = ["80–40m","30–20m","17–15m","12–10m"];
  const status = byId("prop-status");
  let pending = false, timer, lastData={};
  const model=window.SpotterPropagation,gridInput=byId("prop-grid"),choice=byId("prop-station-choice");
  const PREF="spotter-propagation-location-v1";
  let preferences={grid:"",station:"auto"},choicesInitialized=false;
  try{const stored=JSON.parse(localStorage.getItem(PREF));if(stored){preferences.grid=model.locator(stored.grid)?.grid||"";if(stored.station==="auto"||/^[A-Z0-9]{1,12}$/.test(stored.station||""))preferences.station=stored.station;}}catch(_){}
  gridInput.value=preferences.grid;
  function stationChoices(data){
    const pending=choicesInitialized?choice.value:preferences.station,home=model.locator(gridInput.value);
    const stations=Array.isArray(data.stations)?data.stations:[];
    const entries=stations.map(station=>({station,distance:home?model.distance(home,station):null}));
    entries.sort((a,b)=>home?(a.distance??Infinity)-(b.distance??Infinity)||a.station.station.localeCompare(b.station.station):a.station.station.localeCompare(b.station.station));
    choice.replaceChildren();
    const auto=document.createElement("option");auto.value="auto";auto.textContent="Auto · nearest usable station";choice.append(auto);
    for(const {station,distance} of entries){
      const option=document.createElement("option");option.value=station.code;
      option.textContent=`${station.station} (${station.code})${distance!==null?` · ${Math.round(distance).toLocaleString("en-US")} km`:""}${model.usable(station)?"":" · unavailable"}`;choice.append(option);
    }
    if(pending!=="auto"&&!stations.some(s=>s.code===pending)){const missing=document.createElement("option");missing.value=pending;missing.textContent=`${pending} · not reporting`;choice.append(missing);}
    choice.value=pending;choicesInitialized=true;
  }
  byId("prop-location-form").addEventListener("submit",event=>{
    event.preventDefault();const value=gridInput.value.trim(),home=model.locator(value);
    if(value&&!home){byId("prop-location-status").textContent="Enter a valid 4, 6 or 8-character locator, for example JO67AJ.";return;}
    if(choice.value==="auto"&&!home){byId("prop-location-status").textContent="Enter your locator for Auto, or select a station manually.";return;}
    preferences={grid:home?.grid||"",station:choice.value||"auto"};gridInput.value=preferences.grid;
    try{localStorage.setItem(PREF,JSON.stringify(preferences));byId("prop-location-status").textContent="Saved on this browser.";}
    catch(_){byId("prop-location-status").textContent="Using this location for this session; browser storage is unavailable.";}
    stationChoices(lastData);render(lastData);
  });
  function label(id,value,style="") {
    const element = byId(id); element.textContent = value; element.className = style;
  }
  const validNumber = value => typeof value === "number" && Number.isFinite(value);
  function timeText(value) {
    const date = new Date(value);
    return value && Number.isFinite(date.getTime()) ? date.toISOString().slice(11,16) : "—";
  }
  function fresh(record,seconds) {
    const age = (Date.now() - new Date(record?.updated).getTime()) / 1000;
    return record?.available === true && Number.isFinite(age) && age >= -300 && age <= seconds;
  }
  function render(data={}) {
    lastData=data;
    const selected=model.select(data.stations,preferences.grid,preferences.station);
    const solar = data.solar || {}, muf = selected.station || {};
    const distance=selected.distance!==null?`${Math.round(selected.distance).toLocaleString("en-US")} km`:"distance unknown";
    byId("prop-station").textContent=`MHz · ${muf.station||"No station selected"}`;
    byId("prop-station-info").textContent=muf.station
      ? `${preferences.station==="auto"?"Auto":"Manual"} · ${muf.station} (${muf.code}) · ${distance} · ${muf.updated?timeText(muf.updated)+" UTC":"time unknown"} · confidence ${muf.confidence??"—"}${selected.reason?" · "+selected.reason:""}${selected.distance>2000?" · distant reference":""}`
      : selected.reason+(data.stationsReason?" · "+data.stationsReason:"");
    byId("prop-muf-label").title=`Regional MUF(3000), 3,000 km reference path. ${muf.station||selected.reason}. Not a per-spot propagation prediction.`;
    const solarReady = fresh(solar,10800), mufReady = model.usable(muf);
    for (const [key,id] of [["sfi","prop-sfi"],["a","prop-a"],["k","prop-k"]]) {
      const value = solarReady && validNumber(solar[key]) ? solar[key] : null;
      const style = key === "k" && value !== null ? (value < 3 ? "condition-good" : value < 5 ? "condition-fair" : "condition-poor") : "";
      label(id,value === null ? "—" : String(value),style);
    }
    label("prop-muf",mufReady && validNumber(muf.value) && muf.value > 0 ? muf.value.toFixed(1) : "—");
    bands.forEach((band,index) => {
      const row = solarReady && Array.isArray(solar.bands) ? solar.bands.find(item => item.band === band) : null;
      for (const period of ["day","night"]) {
        const value = ["Good","Fair","Poor"].includes(row?.[period]) ? row[period] : null;
        label(`prop-${index}-${period}`,value || "—",`condition-${value?.toLowerCase() || "unknown"}`);
      }
    });
    const solarTime = solarReady ? timeText(solar.updated) : "—";
    const mufTime = mufReady ? timeText(muf.updated) : "—";
    const reason = !mufReady && muf.reason ? ` · MUF: ${muf.reason}` : "";
    status.textContent = data.loading && !solarReady && !mufReady ? "Loading propagation…" : `Solar ${solarTime} · MUF ${mufTime} UTC${reason}`;
    status.title = `Solar source update: ${solar.updated || "unavailable"}. ${solar.reason || ""}\nMUF(3000) ${muf.station||"unselected"}: ${muf.updated || "unavailable"}. Confidence: ${muf.confidence ?? "—"}. ${muf.reason || ""}\nGeneral band forecast; actual conditions depend on location and path.`;
  }
  async function poll() {
    if (pending || quitting) return;
    pending = true;
    let loading = false;
    try {
      const response = await fetch("/api/propagation",{cache:"no-store",signal:AbortSignal.timeout(12000)});
      if (!response.ok) throw new Error("Propagation unavailable");
      const data = await response.json();
      if (!quitting) {stationChoices(data);render(data);}
      loading = data.loading === true;
    } catch (_) {
      if (!quitting) {render();status.textContent = "Propagation unavailable · retrying";}
    } finally {
      pending = false;
      if (!quitting) timer = setTimeout(poll,loading ? 3000 : 60000);
    }
  }
  document.addEventListener("visibilitychange", () => {
    if (!document.hidden && !quitting) {clearTimeout(timer);poll();}
  });
  poll();
})();
