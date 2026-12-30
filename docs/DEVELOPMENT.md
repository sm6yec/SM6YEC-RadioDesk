# SM6YEC RadioDesk 2.1 development source

This is the canonical 2.1 working source prepared from the finalized Mac 2.1
build 73 and Windows 2.1 build 76. The spot-transfer corrections from
`reference/RadioDesk-filmfix6.py` are integrated in both platforms, then extended
with an asynchronous reconciler and matching UI lifecycle handling.

This source archive is **not an installation package**. Windows EXE output and
Mac native launcher output are deliberately excluded from the archive. The companion Mac and Windows ZIPs contain the established native launchers
and updated resources. Public version metadata is 2.1, internal build 81.
Native OS startup and physical-radio coverage are described in TEST-REPORT.md.

## Project paths

- Mac: `mac/SM6YEC RadioDesk 2.1.app/Contents/Resources`
- Windows: `windows/Resources`
- Shared implementation (identical copies): `spot_publisher.py`, `spot-sync.js`
- Platform regression and spot integration tests: each platform's `Tests`
- `CHANGES.patch`: reviewable changes against the finalized 2.1 resources
- `TEST-REPORT.md`: evidence, limitations and physical-radio acceptance steps

The existing logging integrations differ by platform and remain separate. The
Mac resources retain MacLoggerDX/Keychain/Accessibility support. Windows retains
Log4OM, its session binding, diagnostics and UDP-meter fixes. Existing assets,
workspace layout persistence, QRZ, maps, HF conditions, DSP and DVK remain in place.
The visible control is Spot age beside the existing spot checkbox; it applies to the whole workspace.

## Running source for development

Use Python 3.9 or later. Run `python spotter.py --no-browser` from the appropriate
Resources directory, then open the printed local URL. Mac and Windows retain their
existing local ports, 8767 and 8768. This does not test native .app/.exe startup.
Do not run two versions simultaneously against the same app port.

## Tests

From this directory:

```sh
python -m unittest discover -s mac/Tests -p 'test_*.py'
python -m unittest discover -s windows/Tests -p 'test_*.py'
```

Run each `Tests/test_*.js` using Node.js for the focused UI tests. No radio is
required: Python spot tests use a loopback TCP simulator with multiple clients,
real command/status lines and deliberate dropped/rejected/malformed replies.

Full HTML/JS DOM tests require Node.js and jsdom installed in your development
environment (or supplied through NODE_PATH). Run `python mac/Tests/dom_integration.py`
and its Windows equivalent. They launch a local TCP/HTTP simulator automatically.
They do not render pixels or validate physical Mac/Windows browser behaviour.

Optional Chromium/Playwright tests are included as `Tests/workspace_browser.py`
and `Tests/spot_browser.py`. Set SPOTTER_TEST_CHROMIUM to a real Chromium binary
if necessary. They could not be completed in this execution environment; see report.

## Radio spot selection and transport

There is no count selector and no fixed 100/300-marker cap. The current filtered
feed is reconciled automatically. The upstream feed limits/retention rules have
not changed. Existing maxSpots preferences/payloads cannot truncate this selection.

Spot age is shared by the app list, map and SmartSDR/Maestro markers:
15, 30, 45 or 60 minutes (default 30). It uses original report time and is
available with Station controls Off. The newest report per case-normalised
callsign/band/mode replaces previous reports, including frequency changes;
different bands and modes remain. The pure selection policies in spot_selection.py
and spot-selection.js have matching tests. Ordinary program/band/mode filters
are applied before this policy. Raw cached feeds remain intact so widening the
age choice can restore eligible reports without waiting for a new report.

One dedicated TCP connection and worker performs all spot I/O. Normal radio
requests neither acquire a spot lock nor wait for spot commands. Each cycle
contains at most ten mutations, separated by 100 ms; cycles are at least five
seconds apart. Pending configuration is replaced with the latest requested state.
Large lists and cleanup are gradual, not a bulk burst. The UI status shows Sending spots... or Spots synced beside the existing
app count and age; numeric radio counts remain available in API diagnostics. This is a rate limit on
transmission, not an arbitrary limit on the number of eligible spots.

Foreign collisions use a live callsign/frequency index. Single-index status lookup
avoids copying/scanning the complete radio inventory for each command. A per-session
source tag and sub spot all inventory identify ownership. There is no global clear.
Indexed removes/sets recheck ownership, and known foreign matches are skipped.
Unchanged markers are not resent. Changes and near-expiry renewal use indexed
updates. Older due markers get renewal priority. The expiry fallback automatically
grows with queue size to leave three processing sweeps, with a minimum ten minutes.
This prevents large-list delivery/renewal starvation. Normal stale-age removal is
still active every cycle; the longer TTL matters after a crash/network loss.

A 30-second heartbeat lease initiates cleanup when the browser disappears or is
suspended. Normal quit attempts bounded cleanup. Active deletion cannot work when
the radio is unreachable; its finite lifetime is the fallback. A lost/malformed
add acknowledgement pauses additions conservatively for that marker's safe
lifetime while orphaned owned markers are removed. A missing status after a valid
acknowledgement never frees capacity or triggers repeated adds.

Build 81 keeps the public version at 2.1 and displays radio transfer state beside the existing count/age summary.
