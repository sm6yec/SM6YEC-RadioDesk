"use strict";
(() => {
  const select = byId("radio-mode"), status = byId("radio-mode-status");
  const custom = select.options[0];
  const modes = ["LSB","USB","AM","CW","DIGL","DIGU","FM"];
  const selection = () => radioSlices.find(entry => slice.value === String(entry.id));
  const same = (a,b) => !!a && !!b && ["id","owner","letter"].every(key => a[key] === b[key]);
  let changing = false, currentHost = "", currentGeneration = -1, transmitting = false, txSlice = null;
  function render() {
    if (currentHost !== connectedHost || currentGeneration !== radioGeneration) {
      currentHost = connectedHost; currentGeneration = radioGeneration;
      transmitting = false; txSlice = null; status.hidden = true;
    }
    const target = selection(), mode = target?.mode?.toUpperCase();
    select.disabled = !!(changing || busy || quitting || !connectedHost || !target || (transmitting && txSlice === target.id));
    if (!changing) {
      const standard = !!connectedHost && modes.includes(mode);
      const present = Array.from(select.options).includes(custom);
      if (standard && present) select.remove(0);
      if (!standard && !present) select.add(custom,0);
      custom.disabled = true;
      custom.textContent = connectedHost && mode ? mode : "—";
      select.value = connectedHost && modes.includes(mode) ? mode : "";
    }
    select.title = "Mode for the selected receiver slice";
  }
  select.addEventListener("change", async () => {
    const selected = selection(), mode = select.value;
    if (select.disabled || changing || busy || quitting || !connectedHost || !selected || !modes.includes(mode)) {render();return;}
    const target = {...selected}, host = connectedHost, generation = radioGeneration;
    changing = true; busy = true; status.hidden = true;
    const controls = [byId("connect"),byId("quit"),byId("host"),slice];
    const previous = controls.map(control => control.disabled);
    controls.forEach(control => control.disabled = true);render();draw();
    try {
      const result = await post("/api/mode",{host,slice:target,mode});
      if (generation !== radioGeneration || host !== connectedHost || !same(selection(),target)) return;
      if (!same(result.slice,target)) throw new Error("The selected slice has changed. Refresh the slices.");
      Object.assign(selected,result.slice);
      window.SpotterQso?.radioReady();
    } catch (error) {
      if (generation === radioGeneration && host === connectedHost && same(selection(),target)) {
        status.textContent = error.message;status.hidden = false;
      }
    } finally {
      changing = false;busy = false;
      controls.forEach((control,index) => control.disabled = previous[index]);render();draw();
    }
  });
  slice.addEventListener("change", () => {status.hidden = true;render();});
  window.SpotterMode = {
    radioUpdate(result,requested,host,generation) {
      const target = selection();
      if (host !== connectedHost || generation !== radioGeneration || !same(requested,target) || result.rxSlice !== target.id) return;
      render();txSlice = result.txSlice;transmitting = result.transmitting === true;
      if (result.rxFilter) Object.assign(target,result.rxFilter);
      render();
    },
  };
  render();
  const watcher = setInterval(() => {if (quitting) {clearInterval(watcher);return;}render();},500);
})();
