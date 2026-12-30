"use strict";

function bandClass(band) {
  return "band-" + band.toLowerCase().replace(/[^a-z0-9]+/g, "-");
}

window.createBandBadge = function (band) {
  const badge = document.createElement("span");
  badge.className = "band-badge " + bandClass(band);
  badge.textContent = band;
  return badge;
};

window.createActivationMap = function (formatFrequency, tuneSpot) {
  const panel = document.getElementById("activation-panel");
  const area = document.getElementById("activation-map");
  const status = document.getElementById("map-status");
  const fit = document.getElementById("map-fit");
  const world = [[-90, -180], [90, 180]];
  const overview = [[-60, -179], [82, 179]];
  const map = L.map(area, {
    crs: L.CRS.EPSG4326,
    minZoom: 0,
    maxZoom: 9,
    maxBounds: world,
    zoomSnap: 0.25,
    scrollWheelZoom: false,
    preferCanvas: true,
  });
  map.fitBounds(overview);
  map.attributionControl.addAttribution("Natural Earth");
  const markers = L.layerGroup().addTo(map);
  const dxLegend = document.getElementById("map-legend-dx");
  let locations = [];
  let previous = null;
  let tuningDisabled = () => true;
  let baseMapError = false;
  let count = "";

  function showCount() {
    status.textContent = baseMapError ? "Base map unavailable. " + count : count;
  }

  fetch("/map-land.json").then((response) => {
    if (!response.ok) throw new Error("Map unavailable");
    return response.json();
  }).then((land) => {
    L.geoJSON(land, {
      interactive: false,
      style: { color: "#4f7181", weight: 0.6, fillColor: "#254758", fillOpacity: 1 },
    }).addTo(map);
  }).catch(() => {
    baseMapError = true;
    showCount();
  });

  fit.addEventListener("click", () => {
    if (locations.length) {
      map.fitBounds(locations, { padding: [28, 28], maxZoom: 6 });
    } else {
      map.fitBounds(overview);
    }
  });
  panel.addEventListener("toggle", () => {
    if (panel.open) map.invalidateSize();
  });

  const resizeMap = () => {
    const body=area.closest(".workspace-body");
    if(body && body.clientWidth && body.clientHeight) {
      const style=getComputedStyle(body),toolbar=panel.querySelector(".map-toolbar");
      const height=Math.max(120,body.clientHeight-parseFloat(style.paddingTop)-parseFloat(style.paddingBottom)-(toolbar?.offsetHeight||0)-6);
      if(area.style.height!==`${height}px`)area.style.height=`${height}px`;
    }
    if(area.clientWidth && area.clientHeight)map.invalidateSize({pan:false});
  };
  window.addEventListener("spotter-layout",resizeMap);
  if(window.ResizeObserver) new ResizeObserver(resizeMap).observe(area);

  function popupFor(location) {
    const popup = document.createElement("div");
    for (const activations of location.sites.values()) {
      const title = document.createElement("strong");
      const {program, reference, park} = activations[0];
      title.textContent = [program, reference, park].filter(Boolean).join(" · ");
      popup.append(title);
      const list = document.createElement("ul");
      const latest = new Map();
      for (const spot of activations) {
        const key = JSON.stringify([spot.call, spot.hz, spot.mode]);
        const last = latest.get(key);
        if (!last || (spot.time ?? 0) > (last.time ?? 0)) latest.set(key, spot);
      }
      for (const spot of latest.values()) {
        const row = document.createElement("li");
        row.append(document.createTextNode(spot.call + " · " + spot.mode + " "));
        if (spot.program === "DX") row.append(window.createBandBadge(spot.band), " ");
        const button = document.createElement("button");
        button.type = "button";
        button.className = "frequency";
        if (spot.program === "DX") button.classList.add("dx-frequency", bandClass(spot.band));
        button.textContent = formatFrequency(spot.hz) + " MHz";
        button.disabled = tuningDisabled(spot);
        button.dataset.spot = spot.id;
        button.addEventListener("click", () => tuneSpot(spot));
        row.append(button);
        list.append(row);
      }
      popup.append(list);
    }
    return popup;
  }

  return {
    update(spots, disabled, dx) {
      tuningDisabled = disabled;
      const available = spots.filter((spot) =>
        Number.isFinite(spot.latitude) && Number.isFinite(spot.longitude));
      const key = JSON.stringify(available.map((spot) => JSON.stringify([
        spot.id, spot.program, spot.latitude, spot.longitude, spot.reference, spot.park,
        spot.call, spot.hz, spot.mode, spot.time,
      ])).sort());
      const missing = spots.length - available.length;
      if (key !== previous) {
        const grouped = new Map();
        let hasMixedBands = false;
        previous = key;
        markers.clearLayers();
        locations = [];
        for (const spot of available) {
          const coordinates = [spot.latitude, spot.longitude];
          const key = coordinates.map((coordinate) => coordinate.toFixed(4)).join(",");
          const siteKey = `${spot.program}:${spot.reference || key}`;
          if (!grouped.has(key)) grouped.set(key, { coordinates, sites: new Map() });
          const location = grouped.get(key);
          if (!location.sites.has(siteKey)) location.sites.set(siteKey, []);
          location.sites.get(siteKey).push(spot);
        }
        for (const location of grouped.values()) {
          const sites = [...location.sites.values()].map((spots) => spots[0]);
          const title = [...new Set([...location.sites.values()].flatMap((spots) => spots[0].program === "DX"
            ? spots.map((spot) => spot.call)
            : [`${spots[0].program} ${spots[0].reference}`]))].join(", ");
          const programs = new Set(sites.map((spot) => spot.program));
          const kind = programs.size === 1 ? sites[0].program.toLowerCase() : "mixed";
          const bands = new Set([...location.sites.values()].flat().map((spot) => spot.band));
          const color = kind === "dx" && bands.size === 1 ? " " + bandClass(bands.values().next().value) : "";
          if (kind === "dx" && bands.size > 1) hasMixedBands = true;
          const icon = L.divIcon({
            className: "activation-pin program-" + kind + color,
            iconSize: [16, 16], iconAnchor: [8, 8], popupAnchor: [0, -8],
          });
          locations.push(location.coordinates);
          L.marker(location.coordinates, { icon, title, alt: title })
            .bindPopup(() => popupFor(location), { maxHeight: 230, className: "activation-popup" })
            .addTo(markers);
        }
        const legendBands = [...new Set(available.filter((spot) => spot.program === "DX").map((spot) => spot.band))];
        legendBands.sort((a, b) => b.localeCompare(a, "en", {numeric: true}));
        dxLegend.replaceChildren(...legendBands.map(window.createBandBadge));
        if (hasMixedBands) {
          const mixed = document.createElement("span");
          mixed.className = "program-dx";
          mixed.textContent = "Multiple bands";
          dxLegend.append(mixed);
        }
        fit.disabled = locations.length === 0;
      }
      const siteCount = new Set(available.map((spot) =>
        `${spot.program}:${spot.reference || [spot.latitude, spot.longitude]}`)).size;
      count = siteCount === 1 ? "1 site mapped" : `${siteCount} sites mapped`;
      if (dx && !available.length) {
        count = spots.length ? "No DX spots with coordinates in this view." : "DX stations appear here when coordinates are available.";
      } else if (missing) {
        count += ` · ${missing} spots without coordinates`;
      }
      showCount();
      for (const button of area.querySelectorAll(".activation-popup .frequency")) {
        const spot = available.find((entry) => entry.id === button.dataset.spot);
        button.disabled = !spot || tuningDisabled(spot);
      }
    },
  };
};
