"""Read-only FlexRadio meter definitions (TCP) and samples (VITA-49 UDP)."""
import math
import re
import socket
import struct
import sys
import threading
import time


class RadioMeters:
    FRESH_SECONDS = 1.5
    NAMES = {"power": ("FWDPWR",), "level": ("SC_MIC", "MICPEAK", "MIC"),
             "compression": ("COMPPEAK",), "swr": ("SWR",), "signal": ("LEVEL",)}

    def __init__(self, radio):
        self.radio = radio
        self.lock = threading.Lock()
        self.start_lock = threading.Lock()
        self.definitions = {}
        self.samples = {}
        self.started_at = None
        self.last_packet = None
        self.packet_count = 0
        self.started = False
        self.error = ""
        self.udp = None
        self.thread = None
        self.closed = threading.Event()
        self.transmitting = None
        self.interlock_time = 0
        self.context_slice = None

    def start(self):
        with self.start_lock:
            if self.started or self.closed.is_set():
                return
            self.started = True
            self.started_at = time.monotonic()
            try:
                local = self.radio.socket.getsockname()
                address = local[0] if isinstance(local, tuple) else "127.0.0.1"
                self.udp = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
                self.udp.bind((address, 0))
                self.udp.settimeout(0.25)
                peer = self.radio.socket.getpeername()
                self.peer_address = peer[0] if isinstance(peer, tuple) else None
                self.thread = threading.Thread(target=self._receive, daemon=True)
                self.thread.start()
                # This UDP destination belongs only to our existing TCP client.
                # No GUI registration, TX commands or changes to audio settings.
                self.radio.command(f"client udpport {self.udp.getsockname()[1]}")
                self.accept_definitions(self.radio.command("meter list"))
                self.radio.command("sub meter all")
                self.radio.command("sub radio all")
            except Exception as error:
                with self.lock:
                    self.error = f"Meters unavailable: {error}"
                self.close()

    def close(self):
        self.closed.set()
        if self.udp is not None:
            self.udp.close()
        if self.thread and threading.current_thread() is not self.thread:
            self.thread.join(timeout=0.5)

    def accept_interlock(self, message):
        fields = dict(part.split("=", 1) for part in message.split() if "=" in part)
        if "state" not in fields:
            return
        state = fields["state"].upper() == "TRANSMITTING"
        with self.lock:
            if self.transmitting is not state:
                self.samples.clear()
            self.transmitting = state
            self.interlock_time = time.monotonic()

    def accept_definitions(self, message):
        message = message.removeprefix("meter ").strip()
        removed = re.fullmatch(r"(\d+)\s+removed", message)
        with self.lock:
            if removed:
                index = int(removed[1])
                self.definitions.pop(index, None)
                self.samples.pop(index, None)
                self.context_slice = None
                return
            groups = {}
            for match in re.finditer(r'(?:^|#)(\d+)\.([a-zA-Z_]+)=([^#]*)', message):
                groups.setdefault(int(match[1]), {})[match[2]] = match[3].strip().strip('"')
            for index, fields in groups.items():
                old = self.definitions.get(index, {})
                identity_changed = any(key in old and key in fields and old[key] != fields[key]
                                       for key in ("src", "num", "nam", "unit"))
                if identity_changed:
                    self.samples.pop(index, None)
                    if any(key in old and key in fields and old[key] != fields[key]
                           for key in ("src", "num", "nam")):
                        old = {}
                definition = {**old, **fields}
                source = definition.get("src", "").upper()
                if source == "SLC":
                    try:
                        self.context_slice = int(definition.get("num", ""), 0)
                    except ValueError:
                        self.context_slice = None
                elif source not in ("TX", "TX-"):
                    self.context_slice = None
                if "slice_context" not in definition and source in ("TX", "TX-"):
                    # Observed ordered SLC/TX waveform blocks; never guess from
                    # meter IDs or treat a TX num as a guaranteed slice index.
                    definition["slice_context"] = self.context_slice
                self.definitions[index] = definition

    def _receive(self):
        while not self.closed.is_set():
            try:
                packet, sender = self.udp.recvfrom(65535)
                if self.peer_address and sender[0] != self.peer_address:
                    continue
                self.accept_packet(packet)
            except socket.timeout:
                continue
            except OSError as error:
                if not self.closed.is_set():
                    with self.lock:
                        self.error = f"Meter UDP receive failed: {error}. Reconnect to the radio."
                return

    def accept_packet(self, packet):
        if len(packet) < 16 or len(packet) % 4:
            return
        header = struct.unpack_from(">I", packet)[0]
        packet_type = header >> 28
        size = (header & 0xFFFF) * 4
        if packet_type not in (1, 3) or not header & (1 << 27) or size != len(packet):
            return
        # Stream identifier, followed by 64-bit class identifier.
        oui, class_word = struct.unpack_from(">II", packet, 8)
        if oui & 0xFFFFFF != 0x001C2D or class_word & 0xFFFF != 0x8002:
            return
        offset = 16 + (4 if (header >> 22) & 3 else 0) + (8 if (header >> 20) & 3 else 0)
        end = size - (4 if header & (1 << 26) else 0)
        if offset > end or (end - offset) % 4:
            return
        now = time.monotonic()
        with self.lock:
            self.last_packet = now
            self.packet_count += 1
            for index, raw in struct.iter_unpack(">Hh", packet[offset:end]):
                if index in self.definitions:
                    self.samples[index] = (raw, now)

    def _pick(self, name, tx_slice):
        candidates = [(index, definition) for index, definition in self.definitions.items()
                      if definition.get("nam", "").upper() == name
                      and definition.get("src", "").upper() in ("TX", "TX-", "COD-", "COD")]
        matched = [(index, definition) for index, definition in candidates
                   if definition.get("slice_context") is not None and definition["slice_context"] == tx_slice]
        if len(matched) == 1:
            return matched[0]
        if len(candidates) == 1 and candidates[0][1].get("slice_context") in (None, tx_slice):
            return candidates[0]
        return None

    def snapshot(self, requested=None):
        if self.radio.closed or self.radio.failure:
            raise ConnectionError("FlexRadio connection is closed.")
        self.start()
        with self.radio.condition:
            tx_slices = [index for index, state in self.radio.states.items()
                         if state.get("tx") == "1" and state.get("in_use") != "0"]
            tx_slice = tx_slices[0] if len(tx_slices) == 1 else None
            rx_slice = None
            if isinstance(requested, dict) and type(requested.get("id")) is int:
                candidate = requested["id"]
                state = self.radio.states.get(candidate, {})
                if (state and state.get("in_use") != "0" and
                        state.get("client_handle", "") == requested.get("owner") and
                        state.get("index_letter", "") == requested.get("letter")):
                    rx_slice = candidate
            elif requested is None:
                active = [index for index, state in self.radio.states.items() if state.get("in_use") != "0"]
                if len(active) == 1:
                    rx_slice = active[0]
            rx_state = self.radio.states.get(rx_slice, {})
            rx_mhz = rx_state.get("RF_frequency", "")
            rx_filter = {"mode": rx_state.get("mode", ""), "filterLow": rx_state.get("filter_lo"), "filterHigh": rx_state.get("filter_hi")}
        with self.lock:
            result = {"transmitting": self.transmitting, "txSlice": tx_slice, "rxSlice": rx_slice, "rxMhz": rx_mhz,
                      "rxFilter": rx_filter, "error": self.error, "meters": {}}
            now = time.monotonic()
            if (not self.error and self.started_at is not None and now-self.started_at > 4
                    and (self.last_packet is None or now-self.last_packet > 4)):
                result["error"] = ("No fresh UDP meter data from the radio. "
                    + ("Allow Python on Private networks in Windows Firewall, then reconnect."
                       if sys.platform == "win32" else "Check the local network/firewall, then reconnect."))
            for key, names in self.NAMES.items():
                entry = {"value": None, "unit": "W" if key == "power" else "ratio" if key == "swr" else "dBm" if key == "signal" else "dB",
                         "source": "", "available": False}
                for name in names:
                    if key == "signal":
                        candidates = [(index, definition) for index, definition in self.definitions.items()
                                      if definition.get("src", "").upper() == "SLC" and
                                      definition.get("nam", "").upper() == "LEVEL" and
                                      rx_slice is not None and definition.get("num", "").lower() in (str(rx_slice), hex(rx_slice))]
                        chosen = candidates[0] if len(candidates) == 1 else None
                    else:
                        chosen = self._pick(name, tx_slice)
                    if chosen is None:
                        continue
                    index, definition = chosen
                    entry["source"] = name
                    entry["available"] = True
                    sample = self.samples.get(index)
                    if sample is None or now - sample[1] > self.FRESH_SECONDS or (key != "signal" and self.transmitting is not True):
                        break
                    raw = sample[0]
                    unit = definition.get("unit", "").upper()
                    if key == "level" and unit == "DBFS":
                        entry["unit"] = "dBFS"
                    value = raw / 128.0 if unit in ("DB", "DBM", "DBFS", "SWR") else float(raw) if unit in ("WATTS", "W") else None
                    if value is None:
                        break
                    if key == "power":
                        if unit == "DBM":
                            value = 10 ** ((value - 30) / 10)
                        elif unit not in ("WATTS", "W"):
                            break
                    elif key == "swr" and (unit != "SWR" or value < 1):
                        break
                    elif key == "signal" and unit != "DBM":
                        break
                    elif key in ("level", "compression") and unit not in ("DB", "DBFS"):
                        break
                    if math.isfinite(value):
                        entry["value"] = round(value, 2)
                    break
                result["meters"][key] = entry
            return result
