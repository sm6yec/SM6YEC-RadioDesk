/* Keep this policy aligned with spot_selection.py. It runs after normal filters. */
(function (root) {
  'use strict';
  root.RadioDeskSpotSelection = function (spots, maxAge = 1800, now = Date.now()/1000) {
    if (![900, 1800, 2700, 3600].includes(maxAge)) throw new Error('Invalid spot age.');
    const latest = new Map();
    for (const spot of spots) {
      const stamp = spot.time;
      if (typeof stamp !== 'number' || !Number.isFinite(stamp) || stamp < now-maxAge || stamp > now+300) continue;
      const key = JSON.stringify(['call','band','mode'].map(field => String(spot[field] || '').trim().toUpperCase()));
      const previous = latest.get(key);
      if (!previous || stamp >= previous.time) latest.set(key, spot);
    }
    return [...latest.values()];
  };
})(typeof window === 'undefined' ? globalThis : window);
