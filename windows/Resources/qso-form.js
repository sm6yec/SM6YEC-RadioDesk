"use strict";

(() => {
  const form = document.getElementById("qso-form");
  const status = document.getElementById("qso-status");
  const submit = document.getElementById("qso-submit");
  const reset = document.getElementById("qso-reset");
  const resend = document.getElementById("qso-resend");
  const radioButton = document.getElementById("qso-radio");
  const clock = document.getElementById("qso-clock");
  const radioStatus = document.getElementById("qso-radio-status");
  const qrzForm = document.getElementById("qrz-form");
  const qrzSettings = document.getElementById("qrz-settings");
  const qrzConnect = document.getElementById("qrz-connect");
  const qrzDisconnect = document.getElementById("qrz-disconnect");
  const qrzUser = document.getElementById("qrz-user");
  const qrzRemember = document.getElementById("qrz-remember");
  const qrzPassword = document.getElementById("qrz-password");
  const qrzStatus = document.getElementById("qrz-status");
  const qrzResult = document.getElementById("qrz-result");
  const profile = document.getElementById("qrz-profile");
  const profileCall = document.getElementById("qrz-profile-call");
  const profileLink = document.getElementById("qrz-profile-link");
  const photoPanel = document.getElementById("qrz-photo-panel");
  const profilePhoto = document.getElementById("qrz-profile-photo");
  const photoStatus = document.getElementById("qrz-photo-status");
  const get = (name) => form.elements.namedItem(name);
  const defaults = {power: "", sent: "", received: ""};
  for (const field of Object.keys(defaults)) {
    const key = "qsoDefault." + field;
    try { defaults[field] = localStorage.getItem(key) ?? ""; }
    catch { /* Keep the values in memory if local storage is unavailable. */ }
    get(field).addEventListener("input", () => {
      defaults[field] = get(field).value;
      try { localStorage.setItem(key, defaults[field]); }
      catch { /* Keep the values in memory if local storage is unavailable. */ }
    });
  }
  const utc = () => new Date().toISOString().slice(0, 19);
  let selectedId;
  let draftVersion = 0;
  let readingRadio = false;
  let manualRadioPending = false;
  let lastRadio;
  let bandRanges = [];
  let pending = false;
  let sent = false;
  let qrzConnected = false;
  let qrzBusy = false;
  let qrzConnectionChanged = false;
  let lookupVersion = 0;
  const autofilled = new Set();
  const qrzCall = () => get("call").value.trim().toUpperCase();
  const validQrzCall = (call) => /^(?=.*[A-Z])(?=.*[0-9])[A-Z0-9]+(?:\/[A-Z0-9]+)*$/.test(call);

  function showQrzConnection(result) {
    qrzConnected = result.connected;
    qrzDisconnect.hidden = !qrzConnected && !result.remembered;
    qrzStatus.textContent = result.notice || (!qrzConnected
      ? "Sign in for callsign lookups. Full details require QRZ XML Data access."
      : result.limited ? "Connected with limited data. Full details require QRZ XML Data access."
        : result.remembered ? "Connected to QRZ.com. Login saved in Windows Credential Manager."
          : "Connected to QRZ.com for this session.");
  }

  function showQrzProfile(call, image = "", note = "") {
    profile.hidden = !validQrzCall(call);
    profileCall.textContent = profile.hidden ? "" : call;
    photoPanel.hidden = profilePhoto.hidden = !image;
    if (image) profilePhoto.src = image;
    else profilePhoto.removeAttribute("src");
    if (!profile.hidden) profileLink.href = "https://www.qrz.com/db/" + encodeURIComponent(call);
    photoStatus.textContent = profile.hidden ? "" : note;
  }

  profilePhoto.addEventListener("error", () => {
    if (profilePhoto.hidden) return;
    photoPanel.hidden = profilePhoto.hidden = true;
    photoStatus.textContent = "The QRZ.com profile image could not be loaded.";
  });

  function clearQrzResult() {
    lookupVersion++;
    for (const field of autofilled) get(field).value = "";
    autofilled.clear();
    qrzResult.textContent = "";
    showQrzProfile("");
  }

  async function lookupQrz() {
    const call = qrzCall();
    if (pending || sent || !validQrzCall(call)) return;
    if (profile.hidden) showQrzProfile(call, "", qrzConnected ? "" : "Sign in to QRZ.com for the profile image.");
    if (!qrzConnected || qrzBusy) return;
    const version = ++lookupVersion;
    qrzResult.textContent = `Looking up ${call} on QRZ.com…`;
    try {
      const station = await post("/api/qrz", {action: "lookup", call});
      if (version !== lookupVersion || pending || sent || call !== qrzCall()) return;
      if (!station.connected) {
        showQrzConnection(station);
        showQrzProfile(call, "", "Sign in to QRZ.com for the profile image.");
        qrzResult.textContent = station.found === false
          ? `${call} was not found on QRZ.com. Sign in again for more lookups.`
          : "QRZ session ended. Sign in again under QRZ.com account.";
        return;
      }
      if (!station.found) {
        showQrzProfile(call, "", "No profile image returned by QRZ.com.");
        qrzResult.textContent = `${call} was not found on QRZ.com.`;
        return;
      }
      showQrzProfile(station.call || call, station.image, station.image ? "" : station.limited ? "QRZ returned limited profile data." : "QRZ did not provide a profile image.");
      // QRZ gives the registered QTH, which can differ from an activation or portable location.
      const useProfileLocation = !get("program").value && !call.includes("/");
      const fields = useProfileLocation ? ["name", "qth", "grid"] : ["name"];
      for (const field of fields) {
        if (!get(field).value && station[field]) {
          get(field).value = station[field];
          autofilled.add(field);
        }
      }
      const location = [station.qth, station.country, station.grid].filter(Boolean).join(" · ");
      const details = [station.name, location && (useProfileLocation ? location : `Profile QTH: ${location}`)]
        .filter(Boolean).join(" · ");
      qrzResult.textContent = `QRZ.com · ${details || "No station details available."}` +
        (station.limited ? " Full details require QRZ XML Data access." : "");
    } catch (error) {
      if (version === lookupVersion) qrzResult.textContent = error.message;
    }
  }

  async function changeQrzConnection(action) {
    if (qrzBusy) return;
    qrzConnectionChanged = true;
    qrzBusy = qrzConnect.disabled = qrzDisconnect.disabled = true;
    lookupVersion++;
    qrzStatus.textContent = action === "connect" ? "Connecting to QRZ.com…" : "";
    const data = action === "connect"
      ? {action, username: qrzUser.value, password: qrzPassword.value, remember: qrzRemember.checked} : {action};
    qrzPassword.value = "";
    try {
      showQrzConnection(await post("/api/qrz", data));
      if (!qrzConnected) {
        qrzResult.textContent = "";
        showQrzProfile(qrzCall(), "", "Sign in to QRZ.com for the profile image.");
      }
    } catch (error) {
      qrzStatus.textContent = error.message;
    } finally {
      qrzBusy = qrzConnect.disabled = qrzDisconnect.disabled = false;
    }
    if (qrzConnected) lookupQrz();
  }

  function updateBand() {
    const mhz = Number(get("frequency").value.trim().replace(",", "."));
    const khz = Math.round(mhz * 1000000) / 1000;
    get("band").value = bandRanges.find(([, min, max]) => min <= khz && khz <= max)?.[0] || "";
  }

  function resetDraft() {
    draftVersion++;
    clearQrzResult();
    form.reset();
    for (const [field, value] of Object.entries(defaults)) get(field).value = value;
    get("start").value = utc();
    selectedId = undefined;
    sent = false;
    submit.disabled = false;
    resend.hidden = true;
    status.textContent = "";
    status.dataset.state = "";
  }

  function selectSpot(spot) {
    if (pending || (spot.id && spot.id === selectedId)) return;
    resetDraft();
    selectedId = spot.id;
    get("call").value = spot.call;
    get("frequency").value = (spot.hz / 1000000).toString();
    get("band").value = spot.band === "Other" ? "" : spot.band;
    get("mode").value = spot.mode;
    if (["POTA", "SOTA", "WWFF"].includes(spot.program) && spot.reference) {
      get("program").value = spot.program;
      get("reference").value = spot.reference;
    }
    lookupQrz();
  }

  async function loadRadio(quiet = false) {
    if(window.SpotterLayout?.stationControls===false)return;
    if (pending || (sent && !quiet)) return;
    if (readingRadio) {
      if (!quiet) manualRadioPending = true;
      return;
    }
    const version = draftVersion;
    readingRadio = true;
    if (!quiet) radioButton.disabled = true;
    try {
      const current = await readQsoRadio();
      if (version !== draftVersion || pending || !current) return;
      const previous = lastRadio;
      lastRadio = current;
      const changed = previous && (Number(previous.mhz) !== Number(current.mhz) ||
        previous.mode !== current.mode || previous.id !== current.id || previous.owner !== current.owner);
      radioStatus.textContent = `Radio · ${current.mhz} MHz · ${current.mode || "unknown mode"}`;
      if (sent || (quiet && !changed && get("frequency").value)) return;
      const sameFrequency = Number(get("frequency").value.replace(",", ".")) === Number(current.mhz);
      const priorMode = get("mode").value;
      get("frequency").value = current.mhz;
      updateBand();
      const radioMode = ({CWL: "CW", CWU: "CW", SAM: "AM", NFM: "FM"})[current.mode] || current.mode;
      if (["DIGU", "DIGL"].includes(radioMode)) {
        get("mode").value = sameFrequency && ["FT8", "FT4", "RTTY", "JS8", "PSK31"].includes(priorMode)
          ? priorMode : "";
      } else {
        get("mode").value = radioMode;
      }
      if (!get("start").value) get("start").value = utc();
      if (!get("mode").value) radioStatus.textContent += " · Choose the QSO mode.";
    } catch (error) {
      if (version === draftVersion) {
        if (quiet) radioStatus.textContent = "Radio reading unavailable.";
        else {
          status.dataset.state = "error";
          status.textContent = error.message;
        }
      }
    } finally {
      readingRadio = false;
      if (!quiet) radioButton.disabled = false;
      if (manualRadioPending) {
        manualRadioPending = false;
        loadRadio();
      }
    }
  }

  window.SpotterQso = {
    selectSpot,
    radioReady() {
      loadRadio(true);
    },
    setBands(ranges) {
      bandRanges = ranges || [];
      updateBand();
    },
  };

  get("call").addEventListener("input", () => {
    clearQrzResult();
    showQrzProfile(qrzCall(), "", qrzConnected ? "" : "Sign in to QRZ.com for the profile image.");
  });
  get("call").addEventListener("change", lookupQrz);
  get("program").addEventListener("change", () => {
    clearQrzResult();
    lookupQrz();
  });
  for (const field of ["name", "qth", "grid"]) {
    get(field).addEventListener("input", () => autofilled.delete(field));
  }
  document.getElementById("qrz-lookup").addEventListener("click", () => {
    if (!qrzConnected) {
      qrzSettings.open = true;
      qrzUser.focus();
    } else if (!validQrzCall(qrzCall())) {
      get("call").focus();
      qrzResult.textContent = "Enter a callsign to look up.";
    } else {
      lookupQrz();
    }
  });
  qrzForm.addEventListener("submit", (event) => {
    event.preventDefault();
    changeQrzConnection("connect");
  });
  qrzDisconnect.addEventListener("click", () => changeQrzConnection("disconnect"));
  post("/api/qrz", {action: "status"}).then((result) => {
    if (!qrzConnectionChanged) {
      showQrzConnection(result);
      lookupQrz();
    }
  }).catch(() => {});

  get("frequency").addEventListener("input", updateBand);
  form.addEventListener("input", () => { draftVersion++; });
  radioButton.addEventListener("click", () => loadRadio());
  reset.addEventListener("click", () => {
    if (pending) return;
    resetDraft();
    get("call").focus();
    loadRadio(true);
  });
  form.addEventListener("submit", (event) => {
    event.preventDefault();
    if (!sent) transfer(false);
  });
  resend.addEventListener("click", () => {
    if (sent && form.reportValidity()) transfer(true);
  });
  resetDraft();
  function showClock() { clock.textContent = utc().slice(11) + " UTC"; }
  showClock();
  setInterval(showClock, 1000);
  setInterval(() => {
    if (document.hidden) return;
    if (canReadQsoRadio()) {
      loadRadio(true);
    } else {
      radioStatus.textContent = "";
    }
  }, 2000);

  async function transfer(retry) {
    if (pending) return;
    pending = true;
    lookupVersion++;
    if (qrzResult.textContent?.startsWith("Looking up ")) qrzResult.textContent = "";
    submit.disabled = reset.disabled = resend.disabled = true;
    status.dataset.state = "";
    status.textContent = "Sending QSO to Log4OM…";
    if (!get("end").value) get("end").value = utc();
    const data = Object.fromEntries(new FormData(form));
    data.log4omPort = document.getElementById("log4om-adif-port").valueAsNumber;
    if (retry) data.retry = true;
    try {
      const result = await post("/api/qso/log", data);
      sent = true;
      status.dataset.state = "ok";
      status.textContent = result.duplicate
        ? `${data.call.toUpperCase()} was already submitted. Check the open log in Log4OM before resending.`
        : `${data.call.toUpperCase()} sent to Log4OM via ADIF. Check the Log4OM log to verify it was saved.`;
      resend.hidden = false;
    } catch (error) {
      status.dataset.state = "error";
      status.textContent = error.message;
    } finally {
      pending = false;
      reset.disabled = resend.disabled = false;
      submit.disabled = sent;
    }
  }
})();
