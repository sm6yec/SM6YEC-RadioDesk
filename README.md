# SM6YEC RadioDesk

**Your companion for DX and park hunting.**

SM6YEC RadioDesk brings live POTA, WWFF, SOTA and DX spots, maps, logging and HF conditions together in a customisable amateur-radio workspace. Available for macOS and Windows, with optional FlexRadio integration.

Created by Mattias Åbom, SM6YEC, originally for use with his FlexRadio 8400 and Maestro C.

[Watch the introduction video](https://youtu.be/VjGhPXRoIeI) (Swedish with English subtitles).

## Download and user guide

Visit [sm6yec.se/radiodesk](https://www.sm6yec.se/radiodesk/) for the ready-to-run packages, setup instructions and user guide.

This repository contains **version 2.1, build 81** source and regression tests. It does not contain the native Mac launcher or Windows EXE. The `.app` directory below is a source/resource layout, not a complete double-clickable application. Use the website downloads for normal installation.

## Features

- Separate Activations and DX workspaces, with live spots and maps.
- Filter by program, band, mode and continent; DX also offers callsign and multiple band/mode selections.
- Shared spot age: 15, 30, 45 or 60 minutes (default 30), with automatic duplicate rejection.
- Optional FlexRadio slice tuning, band/mode/filter controls, meters, DSP filters and playback of stored DVK memories.
- Filtered spots in SmartSDR/Maestro, transferred gradually over a dedicated background TCP connection.
- MacLoggerDX integration on macOS and Log4OM 2 integration on Windows.
- Log history, QRZ lookup when available, and HF conditions.
- Move, resize, collapse or hide panels; layouts are remembered.

A FlexRadio is optional. With Station controls Off, use the maps, spots and available logging features, and tune your own radio manually. RadioDesk does not provide receiver audio or a panadapter display in this release.

## Run from source

Use Python 3.9 or later and run the platform-specific source on its intended operating system. No extra Python packages are required for normal use.

First quit any other RadioDesk instance using its Quit button.

### macOS

From the repository root:

```sh
cd "mac/SM6YEC RadioDesk 2.1.app/Contents/Resources"
python3 spotter.py --no-browser
```

Open the printed local URL (normally `http://127.0.0.1:8767`).

### Windows (PowerShell)

From the repository root:

```powershell
Set-Location windows/Resources
py -3 spotter.py --no-browser
```

Open the printed local URL (normally `http://127.0.0.1:8768`).

Use the application's Quit button, or Ctrl+C in the terminal, to stop it. Closing the browser tab alone does not stop the local server.

For local FlexRadio operation, start SmartSDR or Maestro, connect RadioDesk to the radio's local IP address and select the intended receiver slice. On Windows, allow the Python interpreter on your trusted Private network when prompted; incoming UDP meter data can otherwise be blocked even when tuning works. See the platform Read Me for details.

DVK playback can transmit. Check the TX slice and radio settings before operating it.

## Tests

From the repository root:

```sh
python3 -m unittest discover -s mac/Tests -p 'test_*.py'
python3 -m unittest discover -s windows/Tests -p 'test_*.py'
```

On Windows, replace `python3` with `py -3` if needed. Focused JavaScript suites require Node.js:

```sh
node mac/Tests/test_spot_selection.js
node windows/Tests/test_spot_sync.js
```

There are additional `test_*.js` suites in each Tests directory. Full DOM integration tests require jsdom; optional browser tests require Playwright and a browser. See [development notes](docs/DEVELOPMENT.md) and [the existing test report](TEST-REPORT.md). Simulator results do not replace physical radio, native launcher or operating-system acceptance tests.

## Source organisation

| Path | Contents |
| --- | --- |
| `mac/` | Mac source, resources, setup notes and tests |
| `windows/` | Windows source, resources, setup notes and tests |
| `reference/` | Historical FILMFIX6 reference, not the current entry point |
| `evidence/` | Archived test output from the build 81 review |
| `RELEASE-MANIFEST.json` | Checksums of the associated installation packages |

Platform source is intentionally kept separate because logging and operating-system integrations differ. Shared spot modules are mirrored in both trees.

## Feedback and contributions

Please include your OS, RadioDesk version/build, radio model, SmartSDR/Maestro version and steps to reproduce the issue. Remove passwords, tokens and personal log information from diagnostics before sharing them.

See [CONTRIBUTING.md](CONTRIBUTING.md). Third-party notices are preserved; see [THIRD-PARTY-NOTICES.md](THIRD-PARTY-NOTICES.md).

## License

RadioDesk's original code is available under the [MIT License](LICENSE). Copyright © 2026 Mattias Åbom (SM6YEC). Bundled third-party components retain their own licences; see [THIRD-PARTY-NOTICES.md](THIRD-PARTY-NOTICES.md).
