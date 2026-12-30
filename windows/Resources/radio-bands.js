"use strict";
(() => {
  const ranges = [
    ["160",1.8,2],["80",3.5,4],["60",5.25,5.45],["40",7,7.3],["30",10.1,10.15],
    ["20",14,14.35],["17",18.068,18.168],["15",21,21.45],["12",24.89,24.99],
    ["10",28,29.7],["6",50,54],
  ];
  const buttons = ranges.map(([name]) => byId(`radio-band-${name}`));
  const status = byId("radio-band-status");
  let changing = false, txSlice = null, transmitting = false;
  let currentHost = "", currentGeneration = -1;
  const selection = () => radioSlices.find(entry => slice.value === String(entry.id));
  const same = (a,b) => !!a && !!b && ["id","owner","letter"].every(key => a[key] === b[key]);
  function render() {
    if (currentHost !== connectedHost || currentGeneration !== radioGeneration) {
      currentHost = connectedHost; currentGeneration = radioGeneration;
      transmitting = false; txSlice = null; status.hidden = true;
    }
    const target = selection();
    const frequency = Number(target?.mhz);
    const active = target && frequency > 0 ? ranges.find(([,lo,hi]) => frequency >= lo && frequency <= hi)?.[0] : null;
    const disabled = quitting || busy || changing || !connectedHost || !target || target.locked || (transmitting && txSlice === target.id);
    buttons.forEach((button,index) => {
      if (button.disabled !== !!disabled) button.disabled = !!disabled;
      const pressed = String(!!connectedHost && ranges[index][0] === active);
      if (button.getAttribute("aria-pressed") !== pressed) button.setAttribute("aria-pressed", pressed);
      button.title = `Select ${ranges[index][0]} m on RX slice ${target?.letter || target?.id || "—"}`;
    });
  }
  async function changeBand(band) {
    const selected = selection();
    if (busy || changing || quitting || !connectedHost || !selected || selected.locked || (transmitting && txSlice === selected.id)) return;
    const target = {...selected}, host = connectedHost, generation = radioGeneration;
    changing = true; busy = true; status.hidden = true;
    const controls = [byId("connect"),byId("quit"),byId("host"),slice];
    const disabledBefore = controls.map(control => control.disabled);
    controls.forEach(control => control.disabled = true);
    render(); draw();
    try {
      const result = await post("/api/band", {host, slice:target, band});
      if (generation !== radioGeneration || host !== connectedHost || !same(selection(),target)) return;
      if (!same(result.slice,target)) throw new Error("The selected slice has changed. Refresh the slices.");
      Object.assign(selected,result.slice);
      window.SpotterQso?.radioReady();
    } catch (error) {
      if (generation === radioGeneration && host === connectedHost && same(selection(),target)) {
        status.textContent = error.message; status.hidden = false;
      }
    } finally {
      changing = false; busy = false;
      controls.forEach((control,index) => control.disabled = disabledBefore[index]);
      render(); draw();
    }
  }
  buttons.forEach((button,index) => button.addEventListener("click", () => changeBand(`${ranges[index][0]} m`)));
  slice.addEventListener("change", () => { status.hidden = true; render(); });
  window.SpotterBands = {
    radioUpdate(result,requested,host,generation) {
      const target = selection();
      if (host !== connectedHost || generation !== radioGeneration || !same(requested,target) || result.rxSlice !== target.id) return;
      render(); // Resolve connection changes before accepting its TX state.
      txSlice = result.txSlice; transmitting = result.transmitting === true;
      if (result.rxMhz && Number.isFinite(Number(result.rxMhz))) target.mhz = String(result.rxMhz);
      render();
    },
  };
  render();
  const watcher = setInterval(() => { if (quitting) {clearInterval(watcher);return;} render(); },500);
})();
