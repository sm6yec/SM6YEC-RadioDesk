/* One in-flight request, latest intent wins. A late reply cannot repaint a
 * newer view, and an off request is never lost behind an earlier on request. */
(function (root) {
  'use strict';
  root.createRadioDeskSpotSync = function ({request, status}) {
    let desired, version = 0, running = null, lastHost = '';
    function update(payload) {
      if (payload.host) lastHost = payload.host;
      desired = {...payload, host: payload.host || lastHost};
      version++;
      if (!running) running = Promise.resolve().then(drain).finally(() => { running = null; });
      return running;
    }
    async function drain() {
      let sent = -1;
      while (sent !== version) {
        sent = version;
        const body = {...desired};
        if (!body.host) continue;
        try {
          const result = await request(body);
          if (sent === version) status(result, body);
        } catch (error) {
          if (sent === version) status({error: error.message}, body);
        }
      }
    }
    return {update};
  };
})(typeof window === 'undefined' ? globalThis : window);
