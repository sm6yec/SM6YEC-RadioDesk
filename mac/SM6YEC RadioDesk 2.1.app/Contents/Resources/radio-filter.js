"use strict";
(() => {
  const select = byId("radio-filter-width"), status = byId("radio-filter-status");
  const custom = select.options[0];
  const widths = [1800,2100,2400,2700,2900,3300];
  const modes = ["LSB","USB","DIGL","DIGU","CW","AM","SAM"];
  const selection = () => radioSlices.find(entry => slice.value === String(entry.id));
  const same = (a,b) => !!a && !!b && ["id","owner","letter"].every(key => a[key] === b[key]);
  let changing = false, currentHost = "", currentGeneration = -1;
  function render() {
    if (currentHost !== connectedHost || currentGeneration !== radioGeneration) {
      currentHost = connectedHost; currentGeneration = radioGeneration; status.hidden = true;
    }
    const target = selection(), supported = target && modes.includes(target.mode?.toUpperCase());
    const known = target?.filterLow != null && target?.filterHigh != null;
    const width = known ? Number(target.filterHigh) - Number(target.filterLow) : NaN;
    select.disabled = !!(changing || busy || quitting || !connectedHost || !supported || !known);
    if (!changing) {
      const standard = !!connectedHost && widths.includes(width);
      const present = Array.from(select.options).includes(custom);
      if (standard && present) select.remove(0);
      if (!standard && !present) select.add(custom,0);
      custom.disabled = true;
      custom.textContent = !connectedHost || !target ? "— kHz" : !supported ? "Not available" :
        Number.isFinite(width) && width > 0 ? `${(width/1000).toFixed(2).replace(/0$/,"")} kHz` : "— kHz";
      select.value = connectedHost && widths.includes(width) ? String(width) : "";
    }
    select.title = "Receive filter bandwidth for the selected slice";
  }
  select.addEventListener("change", async () => {
    const selected = selection(), width = Number(select.value);
    if (select.disabled || changing || busy || quitting || !connectedHost || !selected || !widths.includes(width)) {render(); return;}
    const target = {...selected}, host = connectedHost, generation = radioGeneration;
    changing = true; busy = true; status.hidden = true;
    const controls = [byId("connect"),byId("quit"),byId("host"),slice];
    const previous = controls.map(control => control.disabled);
    controls.forEach(control => control.disabled = true); render(); draw();
    try {
      const result = await post("/api/filter-width",{host,slice:target,width});
      if (generation !== radioGeneration || host !== connectedHost || !same(selection(),target)) return;
      if (!same(result.slice,target)) throw new Error("The selected slice has changed. Refresh the slices.");
      Object.assign(selected,result.slice);
    } catch (error) {
      if (generation === radioGeneration && host === connectedHost && same(selection(),target)) {
        status.textContent = error.message; status.hidden = false;
      }
    } finally {
      changing = false; busy = false;
      controls.forEach((control,index) => control.disabled = previous[index]); render(); draw();
    }
  });
  slice.addEventListener("change", () => {status.hidden = true; render();});
  window.SpotterFilter = {
    radioUpdate(result,requested,host,generation) {
      const target = selection();
      if (host !== connectedHost || generation !== radioGeneration || !same(requested,target) || result.rxSlice !== target.id || !result.rxFilter) return;
      Object.assign(target,result.rxFilter); render();
    },
  };
  render();
  const watcher = setInterval(() => {if (quitting) {clearInterval(watcher); return;} render();},500);
})();
