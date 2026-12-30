# RadioDesk 2.1 build 81 review and test report

Updated 4 December 2026. Release packages for macOS and Windows are prepared
as version 2.1, build 81. Build 80 was supplied to the user for station testing;
the user reported that it looked good and requested finished packages. Build 81
retains that spot/UI implementation and fixes the Windows launcher build guard.
Both native launchers are reused from the established 2.1 packages, with updated
resources. No native recompilation or new OS signing is claimed.

## Final selection behaviour

- Spot age: 15, 30, 45 or 60 minutes, default 30. Stored per browser using a new
  shared preference key; obsolete radio-only preferences do not set the default.
- Age is calculated from original report time. It controls the visible app list,
  map and eligible radio markers. The control remains available with Station
  controls Off. The page checks the next displayed report expiry every five
  seconds; it does not wait for another incoming feed to age reports out.
- Automatic duplicate rejection: keep the newest report per normalised callsign,
  band and actual mode. A changed frequency replaces the old report. Other bands
  and modes remain. Same-time ties prefer the later item in source order.
- The frontend applies ordinary filters before this policy; the radio worker
  applies the same age/duplicate rule to its filtered source list. Raw caches
  are not truncated by the visible selection, preserving references/lookup data.
- A frequency change removes the old owned radio marker before adding its new
  frequency. Radio wire identity is callsign/frequency; identical frequencies
  with differing mode labels may be merged by the radio even when both modes
  remain distinct in the app. No stronger rendering guarantee is claimed.
- No count selector or fixed 100/300-marker cap. Upstream feed limits remain.

## Transport retained from FILMFIX6 and extended in 2.1

Dedicated spot TCP connection and worker; no shared radio-control lock or socket
I/O on the spot HTTP path. At most ten mutations per cycle, at least five seconds
between cycles, 100 ms pacing. Requests coalesce to the latest intent. Explicit
Off, view changes and Station controls Off reconcile/remove obsolete owned markers.
Other sources are not globally cleared. A per-session source tag, status inventory
and indexed ownership checks protect known foreign markers and collisions.

Unchanged commands are not resent. Metadata/renewal uses indexed set commands.
Missing status does not release an acknowledged index; ambiguous add replies
pause additions while orphan cleanup is attempted. A maintained call/frequency
index and per-index lookup avoid copying/scanning the full inventory per marker.
Removed-index history is bounded to 4,096 entries.

Finite expiry grows for large queues to leave three processing sweeps plus a
minute (minimum 600 seconds). This is separate from report age and prevents
initial-delivery/renewal starvation. Older due markers renew before new adds.
A browser heartbeat lease of 30 seconds initiates cleanup on disappearance or
suspension. Quit attempts bounded cleanup. Active deletion cannot succeed while
the radio is unreachable, so its finite expiry is the crash/offline fallback.
An ambiguous add can pause additions for that fallback period, longer on large
queues. Cleanup and initial transfer are gradual, not an instantaneous bulk push.

## Verification

| Check | Result |
| --- | --- |
| Mac Python regression/integration suites | 109 tests passed |
| Windows Python regression/integration suites | 122 tests passed |
| Focused Node UI suites | Nine suites per platform passed |
| Actual HTML/JS DOM + HTTP + TCP simulator | Both platforms passed |
| Python compilation and JavaScript syntax | Passed |
| Pixel-rendered browser acceptance | Not completed in this environment |
| Native app launch and physical 8400/Maestro C test | Requires user acceptance |

New shared-policy tests cover all four ages/default, original-time boundaries,
case/tie/invalid-time handling, input preservation, newest report with changed
frequency and retention of distinct bands/modes. A TCP test asserts that a new
frequency for the same call/band/mode removes the old marker and leaves exactly
one new marker. DOM fixtures contain an older report, its newer changed-frequency
replacement and 40 older stations. They verify 120 deduplicated app/radio entries
at 30/45 minutes, 80 at 15 minutes, preference storage, the replacement ID,
view transitions, explicit Off and Station controls Off/On. No app JS errors.

A large-list test uses 2,500 distinct markers plus duplicate input and a foreign
marker, 100 virtual minutes, normal ten-mutation batches and six-second virtual
cycles. It asserts exactly 2,500 add commands, no premature natural expiry,
indexed renewal, paced shrink/disable and foreign-marker preservation. This is
an accelerated algorithm/expiry test, not a 100-minute physical-radio soak.
Explicit snapshot time is passed to the shared selector so production and
virtual-time checks use the same clock consistently.

Other suites cover lost/malformed/rejected replies, missing status, expiry,
source changes, host changes, heartbeat expiry, rapid updates during a blocked
add, HTTP input validation, band/mode/filter control, DVK, DSP, UDP meters,
propagation, DX feeds and Windows logging/session integration. A blocked spot
socket must not delay a separate radio slice request beyond 0.5 seconds.

jsdom has no pixel renderer; Canvas/geometry are stubbed only in the harness.
Previous Chromium attempts could not start because its executable was missing
and browser downloads were blocked by this environment. A cloud browser could
not reach the isolated test server. No successful visual test is claimed.
Reproducible browser scripts remain included for a working browser environment.

## Packaging and physical acceptance

The Mac release ZIP reuses the established universal Intel/Apple-silicon native
launcher. Its arm64 code hashes were checked; the launcher has no Info/resource
signature slots. x86_64 has no embedded signature. No Apple notarisation is claimed.
Version metadata is 2.1/build 81. ZIP integrity, executable permissions, required
resources and an extracted-package HTTP smoke test are checked. Actual Finder
launch, OS permissions and visual layout still require a Mac.

On the user's 8400/Maestro C: compare app/map/radio selections at each age,
check the replacement of repeated reports (especially a frequency change),
exercise Activations/DX and Off, retain a foreign program's marker, and use
band changes, meters and DVK during transfer. Let old untagged 2.1/FILMFIX markers
expire first; they are not blanket-cleared because ownership cannot be proven.
The public spot API has no atomic compare-source-and-change operation, so a
concurrent external overwrite between an ownership check and command execution
cannot be fully ruled out. Validate coexistence on the real station.

## Protocol references

https://github.com/flexradio/smartsdr-api-docs/wiki/TCPIP-spot
https://www.flexradio.com/flexlib/class_flex_1_1_smoothlake_1_1_flex_lib_1_1_spot.html

## Build 81 presentation and version consistency

The public release label is 2.1, with build 81. The Mac bundle directory, both
CFBundle names, short version, footer, Windows launcher text and Read Me files
are aligned. Python/JS resource tests use the renamed Mac bundle path.

The panadapter status moved from the action/status area to the spot-summary
span beside the existing count/age text. It inherits the same font and colour,
with a middle-dot separator. It says Sending spots... or Spots synced, and
hides immediately when publishing/station controls are off. Errors still
display there when enabled. Numeric radio-progress text was removed.

The DOM tests additionally assert the common summary parent, initial hidden
state, immediate Sending state, eventual Spots synced, no numeric progress,
hide-on-disable, footer version/build, and actual simulated-radio counts via
a test-only read endpoint. All previous shared-age and duplicate rules remain.

## Build 81 release packaging

The Windows launch.py build check previously expected build 76. It now imports
APP_BUILD from its companion spotter.py so reopening an already running current
build opens the browser instead of reporting a mismatched version. New tests
exercise that path through a real HTTP server, along with missing-server and
older-build handling. The Windows diagnostics test now compares against APP_BUILD.

Read Me.txt is updated separately for each platform and included in each ZIP.
It describes shared spot age, automatic duplicate rejection, paced background
sync, Switching Off/Quit cleanup, and status text. Windows retains its detailed
Python Private-network firewall, empty-UDP-meter and Log4OM setup instructions.
Obsolete developer test counts and conflicting one-hour display instructions
have been removed. Standalone Windows Read Me is also supplied.

Release archive checks verify full ZIP integrity, required resource files,
build/version labels, Mac executable permissions and universal Mach-O launcher,
and Windows PE x86-64 architecture and external Resources/launch.py reference.
Each extracted archive passes HTTP startup/asset/version checks; the extracted
Windows launch.py also passes reopening against its running server. These use
Linux Python and do not execute Finder or the Windows EXE on their native OS.
The Windows EXE is byte-identical to the user's previously working launcher.
