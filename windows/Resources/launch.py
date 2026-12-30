"""Start the local SM6YEC RadioDesk server from Windows Explorer."""

import json
import socket
import sys
import time
from urllib.request import ProxyHandler, build_opener
import webbrowser

from spotter import APP_BUILD

PORT = 8768
ORIGIN = f"http://127.0.0.1:{PORT}"
HEALTH = {"app": "SM6YEC POTA Spotter"}


def running():
    requests = build_opener(ProxyHandler({}))
    try:
        with requests.open(ORIGIN + "/api/health", timeout=0.4) as response:
            health = json.loads(response.read(512))
            if health.get("app") not in (HEALTH["app"], "SM6YEC RadioDesk"):
                return False
        with requests.open(ORIGIN + "/api/version", timeout=0.4) as response:
            if response.read(128).decode().strip() != APP_BUILD:
                raise RuntimeError("Another RadioDesk or Spotter version is running. Quit it using its Quit button, then open RadioDesk 2.1 again.")
        return True
    except (OSError, ValueError):
        return False


def open_browser():
    if not webbrowser.open(ORIGIN):
        raise OSError(f"Could not open your default web browser. Check your browser settings and relaunch.\n{ORIGIN}")


def launch():
    from spotter import SpotterServer

    class WindowsSpotterServer(SpotterServer):
        allow_reuse_address = False

        def server_bind(self):
            if sys.platform == "win32":
                self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
            super().server_bind()

    if running():
        open_browser()
        return
    try:
        server = WindowsSpotterServer(PORT, 4992)
    except OSError:
        # A second launch may reach this point before the first server starts serving.
        for _ in range(8):
            time.sleep(0.15)
            if running():
                open_browser()
                return
        raise OSError(f"Could not start the local server on port {PORT}. "
                      "Close the other program using that port and try again.") from None
    with server:
        open_browser()
        server.serve_forever()


if __name__ == "__main__":
    if sys.version_info < (3, 9):
        sys.exit(1)
    try:
        launch()
    except Exception as error:
        if sys.platform != "win32":
            raise
        import ctypes
        ctypes.windll.user32.MessageBoxW(None, str(error), "SM6YEC RadioDesk 2.1", 0x10)
