#!/usr/bin/env python3
"""Local POTA spot list and SmartSDR frequency control."""

import argparse
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import ipaddress
import json
from pathlib import Path
import plistlib
import re
import secrets
import socket
import subprocess
import sys
import threading
import time
from urllib.error import HTTPError
from urllib.parse import urlencode, urlsplit, parse_qs
from log4om_awards import AWARD_REFERENCES, prefill_award, prefill_note
from log_history import LogError, dxcc_id, history_log_path, mode_group, read_band_history
from urllib.request import Request, urlopen
import webbrowser
from spot_publisher import SpotPublisher, spot_key
import uuid
from radio_meters import RadioMeters
from propagation import PropagationFeed
from qrz import QrzError, QrzSession
from qso_logger import QsoError, build_qso, log4om_lookup, send_qso

ROOT = Path(__file__).resolve().parent
APP_BUILD = "81"
POTA_URL = "https://api.pota.app/spot/activator"
POLL_SECONDS = 60
PANADAPTER_LIFETIME = 600
# Radio slice status uses display names, while several setter commands use
# algorithm names. They are intentionally separate (SmartSDR TCPIP slice API).
DSP_COMMANDS = {"nb": "nb", "nr": "nr", "anf": "anf", "nrf": "nrf",
                "nrl": "lms_nr", "nrs": "speex_nr", "rnn": "rnnoise",
                "anfl": "lms_anf", "anft": "anft", "apf": "apf",
                "wnb": "wnb", "audio_mute": "audio_mute"}
DSP_STATUS_ALIASES = {value: key for key, value in DSP_COMMANDS.items()}
BANDS = (
    ("2200 m", 135.7, 137.8), ("630 m", 472, 479),
    ("160 m", 1800, 2000), ("80 m", 3500, 4000), ("60 m", 5250, 5450),
    ("40 m", 7000, 7300), ("30 m", 10100, 10150), ("20 m", 14000, 14350),
    ("17 m", 18068, 18168), ("15 m", 21000, 21450), ("12 m", 24890, 24990),
    ("10 m", 28000, 29700), ("8 m", 40000, 45000), ("6 m", 50000, 54000),
    ("4 m", 70000, 70500), ("2 m", 144000, 148000),
    ("1.25 m", 222000, 225000), ("70 cm", 420000, 450000),
    ("33 cm", 902000, 928000), ("23 cm", 1240000, 1300000),
    ("13 cm", 2300000, 2450000), ("9 cm", 3300000, 3500000),
    ("6 cm", 5650000, 5925000), ("3 cm", 10000000, 10500000),
)
RADIO_BAND_DEFAULTS = {
    "160 m": "1.900000", "80 m": "3.700000", "60 m": "5.354000",
    "40 m": "7.100000", "30 m": "10.120000", "20 m": "14.200000",
    "17 m": "18.100000", "15 m": "21.200000", "12 m": "24.940000",
    "10 m": "28.400000", "6 m": "50.150000",
}

COUNTRIES = {
    "Europe": "AD AL AT AX BA BE BG BY CH CZ DE DK EE ES FI FO FR GB GG GI GR HR HU IE IM IS IT JE LI LT LU LV MC MD ME MK MT NL NO PL PT RO RS RU SE SI SJ SK SM UA VA XK",
    "Asia": "AE AF AM AZ BD BH BN BT CN CY GE HK ID IL IN IQ IR JO JP KG KH KP KR KW KZ LA LB LK MM MN MO MV MY NP OM PH PK PS QA SA SG SY TH TJ TL TM TR TW UZ VN YE",
    "Africa": "AO BF BI BJ BW CD CF CG CI CM CV DJ DZ EG EH ER ET GA GH GM GN GQ GW IO KE KM LR LS LY MA MG ML MR MU MW MZ NA NE NG RE RW SC SD SH SL SN SO SS ST SZ TD TG TN TZ UG YT ZA ZM ZW",
    "North America": "AG AI AW BB BL BM BQ BS BZ CA CR CU CW DM DO GD GL GP GT HN HT JM KN KY LC MF MQ MS MX NI PA PM PR SV SX TC TT US VC VG VI",
    "South America": "AR BO BR CL CO EC FK GF GY PE PY SR UY VE",
    "Oceania": "AS AU CC CK CX FJ FM GU KI MH MP NC NF NR NU NZ PF PG PN PW SB TK TO TV UM VU WF WS",
    "Antarctica": "AQ BV GS HM TF",
}
CONTINENT = {code: area for area, codes in COUNTRIES.items() for code in codes.split()}
REGIONS = json.loads((ROOT / "regions.json").read_text(encoding="utf-8"))
LAN = tuple(map(ipaddress.ip_network, (
    "10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "169.254.0.0/16",
    "127.0.0.0/8", "fc00::/7", "::1/128",
)))


def frequency_hz(value):
    try:
        khz = Decimal(str(value))
        if khz.is_finite() and 100 <= khz <= 100000000:
            return int(round(khz * 1000))
    except (InvalidOperation, ValueError):
        pass
    return None


def continent_for(location, reference):
    for descriptor in location.upper().split(","):
        descriptor = descriptor.strip()
        if descriptor in REGIONS:
            return REGIONS[descriptor]
        country = descriptor.split("-")[0]
        if country in CONTINENT:
            return CONTINENT[country]
    return CONTINENT.get(reference.upper().split("-")[0], "Unknown")


def park_coordinates(item):
    return validated_coordinates(item.get("latitude"), item.get("longitude"))


def validated_coordinates(latitude, longitude):
    if isinstance(latitude, bool) or isinstance(longitude, bool):
        return None, None
    try:
        latitude, longitude = float(latitude), float(longitude)
    except (ValueError, TypeError, OverflowError):
        return None, None
    if -90 <= latitude <= 90 and -180 <= longitude <= 180:
        return latitude, longitude
    return None, None


def band_for(hz):
    return next((name for name, lo, hi in BANDS if lo * 1000 <= hz <= hi * 1000), "Other")


def parse_spot(item):
    if not isinstance(item, dict) or item.get("invalid"):
        return None
    hz = frequency_hz(item.get("frequency"))
    if hz is None or not item.get("activator") or item.get("spotId") is None:
        return None
    reference = str(item.get("reference") or "")
    location = str(item.get("locationDesc") or "")
    latitude, longitude = park_coordinates(item)
    raw_time = item.get("spotTime")
    try:
        timestamp = datetime.fromisoformat(str(raw_time).replace("Z", "+00:00"))
        if timestamp.tzinfo is None:
            timestamp = timestamp.replace(tzinfo=timezone.utc)
        unix_time = int(timestamp.timestamp())
    except (ValueError, OverflowError):
        unix_time = None
    return {
        "id": f"POTA:{item['spotId']}",
        "program": "POTA",
        "call": str(item["activator"]),
        "hz": hz,
        "band": band_for(hz),
        "continent": continent_for(location, reference),
        "location": location,
        "reference": reference,
        "latitude": latitude,
        "longitude": longitude,
        "park": str(item.get("parkName") or item.get("name") or ""),
        "mode": str(item.get("mode") or "–").upper(),
        "comment": str(item.get("comments") or ""),
        "time": unix_time,
    }


SPOTHOLE_URL = "https://spothole.app/api/v3/spots?activity=SOTA,WWFF&max_age=3600&limit=250"
SPOTHOLE_INTERVAL = 180
DX_MAX_AGE = 3600
DX_URL = "https://spothole.app/api/v3/spots"
PHONE_MODES = frozenset(("PHONE", "PH", "SSB", "USB", "LSB", "AM", "SAM", "FM", "NFM", "WFM", "DV", "DSTAR", "DMR", "C4FM"))
DX_MODES = frozenset(("CW", "PHONE", "DATA", "FT8", "FT4", "RTTY", "SSTV", "JS8", "HELL", "OLIVIA", "PSK", "FSK", "PKT", "APRS", "JTTY"))
CALLSIGN = re.compile(r"[A-Z0-9/]{1,24}")
EXTRA_PROGRAMS = ("WWFF", "SOTA")
CONTINENT_NAMES = {
    "AF": "Africa", "AN": "Antarctica", "AS": "Asia", "EU": "Europe",
    "NA": "North America", "OC": "Oceania", "SA": "South America",
}
SPOT_COLORS = {"POTA": "8EE4CA", "WWFF": "F9CA78", "SOTA": "B9B1FA", "DX": "80C9F5"}


def parse_spothole(raw):
    since = time.time() - 3600
    events = []
    for item in raw:
        if not isinstance(item, dict) or not item.get("id") or not item.get("dx_call"):
            continue
        timestamp = item.get("time")
        if not isinstance(timestamp, (int, float)) or not since <= timestamp <= time.time() + 300:
            continue
        references = item.get("activity_refs")
        if not isinstance(references, list):
            continue
        for ref in references:
            if not isinstance(ref, dict) or ref.get("activity") not in EXTRA_PROGRAMS or not ref.get("id"):
                continue
            events.append((timestamp, item, ref))

    ended = set()
    spots = []
    for timestamp, item, ref in sorted(events, key=lambda event: event[0], reverse=True):
        program = ref["activity"]
        call = str(item["dx_call"]).upper()
        reference = str(ref["id"]).upper()
        key = program, call, reference
        if item.get("qrt"):
            ended.add(key)
        if key in ended:
            continue
        latitude, longitude = park_coordinates(ref)
        try:
            khz = Decimal(str(item.get("freq"))) / 1000
        except InvalidOperation:
            continue
        hz = frequency_hz(khz)
        if hz is None:
            continue
        spots.append({
            "id": f"{program}:{item['id']}:{reference}",
            "program": program, "call": call, "hz": hz,
            "band": band_for(hz), "continent": CONTINENT_NAMES.get(str(item.get("dx_continent")), "Unknown"),
            "location": str(item.get("dx_country") or ""), "reference": reference,
            "latitude": latitude, "longitude": longitude, "park": str(ref.get("name") or ""),
            "mode": str(item.get("mode") or "–").upper(),
            "comment": str(item.get("comment") or ""), "time": int(timestamp),
        })
    return spots


def dx_timestamp(value):
    try:
        return float(value)
    except (TypeError, ValueError, OverflowError):
        try:
            stamp = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
            return stamp.replace(tzinfo=stamp.tzinfo or timezone.utc).timestamp()
        except (ValueError, OverflowError, OSError):
            return 0


def dx_mode(item):
    mode = str(item.get("mode") or "").strip().upper()
    if mode in ("SSB", "USB", "LSB"):
        return mode
    if mode in ("", "–", "-", "UNKNOWN", "PHONE"):
        comment = str(item.get("comment") or "")
        if match := re.search(r"\b(?:SSB|USB|LSB)\b", comment, re.I):
            return match.group().upper()
    return mode or "–"


def parse_dx(raw):
    now = time.time()
    spots = []
    malformed = 0
    for item in raw:
        if not isinstance(item, dict):
            malformed += 1
            continue
        if str(item.get("qrt", "")).strip().lower() in ("true", "1", "yes", "qrt"):
            continue
        call = str(item.get("dx_call") or "").strip().upper()
        timestamp = dx_timestamp(item.get("time"))
        try:
            hz = frequency_hz(Decimal(str(item.get("freq"))) / 1000)
        except InvalidOperation:
            hz = None
        labels = set()
        activities = item.get("activities")
        if isinstance(activities, list):
            labels.update(str(activity).upper() for activity in activities)
        refs = item.get("activity_refs")
        if isinstance(refs, list):
            labels.update(str(ref.get("activity")).upper() for ref in refs if isinstance(ref, dict))
        if labels and labels <= {"POTA", "WWFF", "SOTA"}:
            continue
        if hz is None or not CALLSIGN.fullmatch(call) or not any(ch.isdigit() for ch in call):
            malformed += 1
            continue
        if not timestamp:
            malformed += 1
            continue
        if not now - DX_MAX_AGE <= timestamp <= now + 300:
            continue
        latitude, longitude = validated_coordinates(item.get("dx_latitude"), item.get("dx_longitude"))
        if latitude is None:
            latitude, longitude = validated_coordinates(item.get("dx_lat"), item.get("dx_lon"))
        location = item.get("dx_location")
        if latitude is None and isinstance(location, dict):
            latitude, longitude = park_coordinates(location)
        spotter = str(item.get("de_call") or "")
        mode = dx_mode(item)
        spot_id = item.get("id") or f"{call}:{hz}:{int(timestamp)}:{spotter}"
        spots.append({
            "id": f"DX:{spot_id}", "program": "DX", "call": call, "hz": hz,
            "band": band_for(hz), "continent": CONTINENT_NAMES.get(str(item.get("dx_continent")), "Unknown"),
            "location": str(item.get("dx_country") or ""), "reference": "",
            "latitude": latitude, "longitude": longitude, "park": "",
            "mode": mode, "modeType": "PHONE" if mode in PHONE_MODES else str(item.get("mode_type") or ("CW" if mode == "CW" else "DATA" if mode in DX_MODES else "")).upper(), "modeGroup": mode_group(mode),
            "comment": str(item.get("comment") or ""), "time": int(timestamp),
            "spotter": spotter,
            "dxcc": next((code for field in ("dx_dxcc_id", "dx_dxcc", "dxcc")
                          if (code := dxcc_id(item.get(field)))), None),
        })
    if malformed and not spots:
        raise SpotPayloadError("returned spot records that could not be read.")
    return spots


class SpotPayloadError(ValueError):
    pass


class CachedSpotFeed:
    def __init__(self, name, url, interval, parse, retain_seconds=0):
        self.name, self.url, self.interval, self.parse = name, url, interval, parse
        self.retain_seconds = retain_seconds
        self.lock = threading.Lock()
        self.spots = {}
        self.last_success = None
        self.received = None
        self.retry_at = 0
        self.error = None

    def snapshot(self, refresh=False):
        with self.lock:
            if refresh and time.monotonic() >= self.retry_at:
                self._refresh()
            now = time.time()
            if self.retain_seconds:
                self.spots = {key: spot for key, spot in self.spots.items()
                              if spot["time"] >= now - self.retain_seconds}
            fresh_until = self.last_success + self.interval * 3 if self.last_success is not None else 0
            return {
                "spots": list(self.spots.values()) if fresh_until >= now else [],
                "freshUntil": fresh_until, "updated": self.last_success, "error": self.error,
                "received": self.received,
                "retryIn": max(0, int(self.retry_at - time.monotonic())),
            }

    def _refresh(self):
        delay = self.interval
        try:
            request = Request(self.url, headers={
                "Accept": "application/json",
                "User-Agent": "SM6YEC-RadioDesk/2.1 (+https://www.sm6yec.se)",
            })
            with urlopen(request, timeout=8) as response:
                raw = json.load(response)
            if isinstance(raw, dict):
                raw = raw.get("spots")
            if not isinstance(raw, list):
                raise SpotPayloadError("returned an unexpected response.")
            self.received = len(raw)
            spots = self.parse(raw)
            incoming = {spot["id"]: spot for spot in spots if spot}
            if self.retain_seconds:
                self.spots.update(incoming)
            else:
                self.spots = incoming
            self.last_success = int(time.time())
            self.error = None
        except HTTPError as exc:
            self.error = f"{self.name} returned HTTP {exc.code}."
            if exc.code == 429:
                after = exc.headers.get("Retry-After", "")
                delay = max(delay, 120, int(after) if after.isdigit() else 0)
        except SpotPayloadError as exc:
            self.error = f"{self.name} {exc}"
        except json.JSONDecodeError:
            self.error = f"{self.name} returned a response that is not JSON."
        except (OSError, ValueError):
            self.error = f"Could not load spots from {self.name}."
        self.retry_at = time.monotonic() + delay


def dx_filters(filters):
    filters = filters or {}
    def values(key):
        raw = filters.get(key, [])
        if isinstance(raw, str): raw = raw.split(',')
        if not isinstance(raw, list) or not all(isinstance(value, str) for value in raw): raise AppError('Invalid DX filters.')
        return sorted(set(raw))
    bands, modes = values('bands'), values('modes')
    if any(band not in {name for name, *_ in BANDS} for band in bands): raise AppError('Invalid DX band filter.')
    modes = sorted({'PHONE' if mode.upper() in PHONE_MODES else mode.upper() for mode in modes})
    if any(mode not in DX_MODES for mode in modes): raise AppError('Invalid DX mode filter.')
    continent = filters.get('continent') or ''
    if continent and continent not in (*CONTINENT_NAMES.values(), 'Unknown'): raise AppError('Invalid DX continent filter.')
    return bands, modes, continent


def phone_match(spot, modes):
    return not modes or spot['mode'] in modes or ('PHONE' in modes and (spot['mode'] in PHONE_MODES or spot.get('modeType') == 'PHONE')) or ('DATA' in modes and (spot.get('modeType') == 'DATA' or spot['mode'] in DX_MODES - {'CW', 'PHONE'}))


class DXSpotFeed:
    """Independent, rate-limited caches per upstream filter, before response limits."""
    interval = SPOTHOLE_INTERVAL
    def __init__(self):
        self.lock = threading.RLock()
        self.feeds = {}
        self.active = {}

    def selected(self, filters=None):
        with self.lock:
            if filters is not None:
                bands, modes, continent = dx_filters(filters)
                self.active = {'bands': bands, 'modes': modes, 'continent': continent}
            bands, modes, continent = dx_filters(self.active)
            # All modes gets three independent limits, so CW cannot crowd out Phone.
            groups = [(mode, mode in ('CW', 'PHONE', 'DATA')) for mode in modes] if modes else [(mode, True) for mode in ('CW', 'PHONE', 'DATA')]
            selected = []
            for mode, family in groups:
                params = {'max_age': DX_MAX_AGE, 'limit': 500, 'mode_type' if family else 'mode': mode}
                if bands: params['band'] = ','.join(band.replace(' ', '') for band in bands)
                if continent and continent != 'Unknown': params['dx_continent'] = next(code for code, name in CONTINENT_NAMES.items() if name == continent)
                url = DX_URL + '?' + urlencode(params)
                if url not in self.feeds:
                    self.feeds[url] = CachedSpotFeed('Spothole ' + mode.title(), url, self.interval, parse_dx, retain_seconds=DX_MAX_AGE)
                feed = self.feeds.pop(url); self.feeds[url] = feed
                selected.append(feed)
            while len(self.feeds) > 64: self.feeds.pop(next(iter(self.feeds)))
            return selected, {'bands': bands, 'modes': modes, 'continent': continent}

    def snapshot(self, refresh=False, filters=None):
        feeds, selection = self.selected(filters)
        with ThreadPoolExecutor(max_workers=3) as executor:
            snapshots = list(executor.map(lambda feed: feed.snapshot(refresh=refresh), feeds))
        # Check filters again locally: the hour-long cache must not leak another mode.
        merged = {}
        for snapshot in snapshots:
            for spot in snapshot['spots']:
                if (not selection['bands'] or spot['band'] in selection['bands']) and (not selection['continent'] or spot['continent'] == selection['continent']) and phone_match(spot, selection['modes']):
                    merged[spot['id']] = {**spot, 'freshUntil': snapshot['freshUntil']}
        return {'spots': list(merged.values()),
                'updated': max((entry['updated'] or 0 for entry in snapshots), default=0) or None,
                'freshUntil': max((entry['freshUntil'] for entry in snapshots), default=0),
                'error': ' '.join(entry['error'] for entry in snapshots if entry['error']) or None,
                'received': sum(entry['received'] or 0 for entry in snapshots),
                'retryIn': min((entry['retryIn'] for entry in snapshots), default=0)}

    def find_spot(self, spot_id):
        with self.lock: feeds = list(self.feeds.values())
        for feed in reversed(feeds):
            spot = next((spot for spot in feed.snapshot()['spots'] if spot['id'] == spot_id), None)
            if spot: return spot
        return None


class SpotFeed:
    def __init__(self):
        self.pota = CachedSpotFeed("POTA", POTA_URL, POLL_SECONDS, lambda rows: map(parse_spot, rows))
        self.extra = CachedSpotFeed("WWFF / SOTA", SPOTHOLE_URL, SPOTHOLE_INTERVAL, parse_spothole)

        self.dx = DXSpotFeed()

    def snapshot(self, dx=False, filters=None):
        if dx:
            feeds = [self.dx.snapshot(refresh=True, filters=filters)]
        else:
            with ThreadPoolExecutor(max_workers=2) as executor:
                feeds = list(executor.map(lambda feed: feed.snapshot(refresh=True), (self.pota, self.extra)))
        return {
            "spots": [{"freshUntil": feed["freshUntil"], **spot} for feed in feeds for spot in feed["spots"]],
            "updated": max((feed["updated"] or 0 for feed in feeds)) or None,
            "error": " ".join(feed["error"] for feed in feeds if feed["error"]) or None,
            "bands": [name for name, *_ in BANDS] + ["Other"],
            "bandRanges": BANDS,
            "retryIn": min(feed["retryIn"] for feed in feeds),
            "received": feeds[0]["received"] if dx else None,
        }

    def get_spot(self, spot_id):
        feeds = {"POTA": self.pota, "WWFF": self.extra, "SOTA": self.extra, "DX": self.dx}
        feed = feeds.get(spot_id.partition(":")[0])
        if feed is None:
            raise AppError("Unknown spot source.")
        result = feed.find_spot(spot_id) if feed is self.dx else next((spot for spot in feed.snapshot()["spots"] if spot["id"] == spot_id), None)
        if result is None:
            raise AppError("This spot is missing from the current feed. Refresh the list and try again.")
        return result

    def panadapter_spots(self, filters):
        program = filters.get("program")
        feeds = {
            "POTA": (self.pota,), "WWFF": (self.extra,), "SOTA": (self.extra,), "DX": (self.dx,),
        }.get(program, (self.pota, self.extra))
        fresh = [snapshot for feed in feeds
                 if (snapshot := (feed.snapshot(filters=filters) if feed is self.dx else feed.snapshot()))["updated"]
                 and not snapshot["error"] and time.time() - snapshot["updated"] <= feed.interval + 30]
        if not fresh:
            raise AppError("Waiting for a fresh spot list.")
        spots = (spot for snapshot in fresh for spot in snapshot["spots"])
        multi = {}
        for field in ("bands", "modes"):
            values = filters.get(field)
            multi[field] = set(values) if isinstance(values, list) and all(isinstance(value, str) for value in values) else set()
        latest = {}
        for spot in sorted(spots, key=lambda item: item["time"] or 0, reverse=True):
            if (not multi["bands"] or spot["band"] in multi["bands"]) and phone_match(spot, multi["modes"]) and all(
                not filters.get(key) or (key == "mode" and program == "DX") or spot[key] == filters[key] for key in ("program", "band", "continent", "mode")
            ):
                latest.setdefault((spot["call"].upper(), spot["hz"]), spot)
        return list(latest.values())


class AppError(Exception):
    pass




def radio_address(value):
    try:
        address = ipaddress.ip_address(value)
    except ValueError:
        raise AppError("Enter the radio's local IP address, for example 192.168.1.42.") from None
    if not any(address in network for network in LAN):
        raise AppError("Enter an IP address on the local network.")
    return str(address)


def panadapter_command(spot, timestamp):
    callsign = spot["call"].upper()
    if not re.fullmatch(r"[A-Z0-9/]{1,24}", callsign):
        return None
    mhz = f"{Decimal(spot['hz']) / 1000000:.6f}"
    program = spot["program"]
    details = " ".join(part for part in (program, spot["reference"], spot["mode"]) if part and part != "–")
    comment = re.sub(r"[^A-Za-z0-9 /.-]", "", details).replace(" ", "\x7f")
    return (f"spot add rx_freq={mhz} callsign={callsign} source=RadioDesk "
            f"color=#FF{SPOT_COLORS[program]} timestamp={timestamp} lifetime_seconds={PANADAPTER_LIFETIME} "
            f"trigger_action=tune comment={comment}")


class FlexConnection:
    def __init__(self, host, port):
        self.socket = socket.create_connection((host, port), timeout=3)
        self.socket.settimeout(0.25)
        self.spot_states = {}
        self.spot_keys = {}
        self.removed_spots = {}
        self.spot_revision = 0
        self.sequence = 0
        self.states = {}
        self.band_frequencies = {}
        self.subscribed = False
        self.client_messages = []
        self.binding_notice = ""
        self.dvk_commands = []
        self.clients = {}
        self.bound_client = None
        self.interlock = {}
        self.command_trace = []
        self.dvk_slots = {}
        self.dvk_state = {}
        self.dvk_subscribed = False
        self.dvk_pending = None
        self.dvk_error = None
        self.dvk_status_revision = 0
        self.dvk_pending_since = 0
        self.condition = threading.Condition()
        self.command_lock = threading.Lock()
        self.dvk_lock = threading.Lock()
        self.responses = {}
        self.failure = None
        self.closed = False
        self.meters = RadioMeters(self)
        self.reader = threading.Thread(target=self._read_updates, daemon=True)
        self.reader.start()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

    def close(self):
        self.meters.close()
        with self.condition:
            self.closed = True
            self.condition.notify_all()
        try:
            self.socket.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass
        self.socket.close()
        if threading.current_thread() is not self.reader:
            self.reader.join(timeout=1)

    def _read_updates(self):
        # One reader owns the socket for the entire connection. Status messages
        # continue to arrive even when the browser is not requesting anything.
        buffer = b""
        try:
            while not self.closed:
                try:
                    chunk = self.socket.recv(4096)
                except socket.timeout:
                    continue
                if not chunk:
                    raise ConnectionError("FlexRadio closed the connection.")
                buffer += chunk
                while b"\n" in buffer:
                    raw, buffer = buffer.split(b"\n", 1)
                    self._accept_line(raw.decode("utf-8", errors="replace").strip())
                if len(buffer) > 131072:
                    raise ConnectionError("FlexRadio status line is too long.")
        except OSError as error:
            with self.condition:
                self.failure = error
                self.condition.notify_all()

    def _accept_line(self, line):
        with self.condition:
            if line.startswith("R"):
                parts = line[1:].split("|", 3)
                if len(parts) >= 2 and parts[0].isdigit():
                    seq = int(parts[0])
                    if seq in self.responses:
                        self.responses[seq] = parts[1:]
            elif line.startswith("S") and "|client " in line:
                message = line.split("|client ", 1)[1]
                self.client_messages.append(message[:2048])
                self.client_messages[:] = self.client_messages[-16:]
                parts = message.split()
                if parts and re.fullmatch(r"0x[0-9a-fA-F]{1,8}", parts[0]):
                    handle = hex(int(parts[0], 16))
                    if "disconnected" in parts[1:]:
                        self.clients.pop(handle, None)
                        if self.bound_client and self.bound_client[0] == handle:
                            self.bound_client = None
                    else:
                        # Existing clients can be reported as field updates,
                        # without a second 'connected' word.
                        fields = dict(re.findall(r'(\w+)=("[^"\n]*"|[^\s]+)', message))
                        fields = {k:v.strip('"') for k,v in fields.items()}
                        if fields:
                            self.clients.setdefault(handle, {}).update(fields)
            elif line.startswith("S") and "|spot " in line:
                match = re.match(r"(\d+)\s+(.*)", line.split("|spot ", 1)[1])
                if match:
                    index, detail = int(match[1]), match[2]
                    old_key = spot_key(self.spot_states.get(index, {}))
                    if old_key in self.spot_keys:
                        self.spot_keys[old_key].discard(index)
                        if not self.spot_keys[old_key]: del self.spot_keys[old_key]
                    if detail.strip() == "removed":
                        self.spot_states.pop(index, None)
                        self.removed_spots[index] = None
                        if len(self.removed_spots) > 4096:
                            self.removed_spots.pop(next(iter(self.removed_spots)))
                    elif not detail.startswith("triggered"):
                        fields = dict(re.findall(r"(\w+)=([^ ]*)", detail))
                        self.spot_states.setdefault(index, {}).update(fields)
                        self.removed_spots.pop(index, None)
                    key = spot_key(self.spot_states.get(index, {}))
                    if key is not None: self.spot_keys.setdefault(key, set()).add(index)
                    self.spot_revision += 1
                    self.condition.notify_all()
            elif line.startswith("S") and "|meter " in line:
                self.meters.accept_definitions(line.split("|meter ", 1)[1])
            elif line.startswith("S") and "|interlock " in line:
                message = line.split("|interlock ", 1)[1]
                self.interlock.update(dict(part.split("=", 1) for part in message.split() if "=" in part))
                self.meters.accept_interlock(message)
            elif line.startswith("S") and "|slice " in line:
                parts = line.split("|slice ", 1)[1].split()
                if parts and parts[0].isdigit():
                    index = int(parts[0])
                    fields = dict(part.split("=", 1) for part in parts[1:] if "=" in part)
                    # Accept both radio display names (nrl/nrs/rnn/anfl) and
                    # command aliases; a fresh update always replaces old state.
                    fields.update({DSP_STATUS_ALIASES[key]: value for key, value in list(fields.items())
                                   if key in DSP_STATUS_ALIASES})
                    if "removed" in parts or fields.get("in_use") == "0":
                        self.states[index] = {"in_use": "0"}
                    else:
                        self.states.setdefault(index, {}).update(fields)
                    state = self.states[index]
                    if state.get("in_use") != "0":
                        try:
                            frequency = Decimal(state.get("RF_frequency", ""))
                            remembered_band = band_for(int(frequency * 1000000))
                            if remembered_band in RADIO_BAND_DEFAULTS:
                                self.band_frequencies[(index, state.get("client_handle", ""), remembered_band)] = str(frequency)
                        except (InvalidOperation, ValueError, OverflowError):
                            pass
            elif line.startswith("S") and "|dvk " in line:
                message = line.split("|dvk ", 1)[1]
                # Quoted names may contain apostrophes; shlex would treat those
                # as unmatched quotes in otherwise valid unquoted radio values.
                fields = dict(re.findall(r'(\w+)=("[^"\n]*"|[^\s]+)', message))
                fields = {key: value[1:-1] if value.startswith('"') and value.endswith('"')
                          else value for key, value in fields.items()}
                if "status" in fields:
                    self.dvk_state.update(fields)
                    self.dvk_status_revision += 1
                    # Keep Start latched until the radio reports playback (or
                    # Stop), even if its command acknowledgement arrives first.
                    if self.dvk_pending == "starting" and fields["status"] != "idle":
                        self.dvk_pending = None
                    elif self.dvk_pending == "stopping" and fields["status"] == "idle":
                        self.dvk_pending = None
                elif fields.get("id", "").isdigit():
                    slot = int(fields["id"])
                    if message.startswith("deleted "):
                        self.dvk_slots.pop(slot, None)
                    else:
                        self.dvk_slots.setdefault(slot, {}).update(fields)
            self.condition.notify_all()

    def _refresh_dvk_state(self):
        with self.condition:
            revision = self.dvk_status_revision
        # An explicit subscription returns a current snapshot, even when Stop
        # does not emit a separate idle transition. Never assume idle from ACK.
        self.command("sub dvk all")
        self.dvk_subscribed = True
        with self.condition:
            if self.dvk_status_revision > revision and self.dvk_state.get("status") == "idle":
                self.dvk_pending = None

    def follow_selected_client(self, requested):
        # Follow the GUI that owns the selected slice; never register another GUI
        # or change Maestro's TX slice / PTT / audio source.
        if not isinstance(requested, dict):
            raise AppError("Select the Maestro receiver slice before starting DVK.")
        index = requested.get("id")
        with self.condition:
            state = self.states.get(index, {})
            owner = state.get("client_handle", "").lower()
            if (not owner or owner != str(requested.get("owner", "")).lower()
                    or state.get("index_letter", "") != requested.get("letter")
                    or state.get("in_use") == "0"):
                raise AppError("The selected receiver slice changed. Reconnect and select the Maestro slice.")
            owner = hex(int(owner, 16)) if re.fullmatch(r"(?:0x)?[0-9a-fA-F]{1,8}", owner) else owner
            known = self.clients.get(owner, {}).get("client_id", "")
        if not known:
            self.command("sub radio all")
            with self.condition:
                self.condition.wait_for(lambda: self.clients.get(owner, {}).get("client_id")
                                        or self.closed or self.failure, timeout=0.75)
                known = self.clients.get(owner, {}).get("client_id", "")
        try:
            known = str(uuid.UUID(known))
        except (ValueError, TypeError, AttributeError):
            # Radio-wide DVK playback is a native command. Missing optional
            # GUI identity metadata must not suppress the user's play request.
            self.binding_notice = "Maestro session ID was not supplied; native radio DVK command used."
            return False
        if self.bound_client != (owner, known):
            self.command(f"client bind client_id={known}")
            with self.condition:
                self.bound_client = (owner, known)
        self.binding_notice = ""
        return True

    def diagnostics(self):
        with self.condition:
            state = {"build": APP_BUILD, "clients": {k: dict(v) for k, v in self.clients.items()},
                     "boundClient": self.bound_client, "bindingNotice": self.binding_notice,
                     "clientMessages": list(self.client_messages), "dvkCommands": list(self.dvk_commands), "slices": {k: dict(v) for k,v in self.states.items()},
                     "dvkState": dict(self.dvk_state), "dvkSlots": {k:dict(v) for k,v in self.dvk_slots.items()},
                     "dvkPending": self.dvk_pending, "dvkError": self.dvk_error,
                     "interlock": dict(self.interlock), "commands": list(self.command_trace)}
        with self.meters.lock:
            state["meters"] = {"started": self.meters.started, "error": self.meters.error,
                "definitions": {k:dict(v) for k,v in self.meters.definitions.items()},
                "sampleCount": len(self.meters.samples), "packetCount": self.meters.packet_count,
                "lastPacketAge": round(time.monotonic()-self.meters.last_packet,2) if self.meters.last_packet else None,
                "sampleAges": {k:round(time.monotonic()-v[1],2) for k,v in self.meters.samples.items()}}
        if self.meters.udp:
            try: state["meters"]["localUdp"] = self.meters.udp.getsockname()
            except OSError: pass
        return state

    def dvk(self, action, slot=None):
        with self.dvk_lock:
            if action not in ("status", "play", "stop"):
                raise AppError("Invalid DVK action.")
            if action == "stop":
                # Stop must remain available even when Start is awaiting status.
                with self.condition:
                    self.dvk_pending = "stopping"
                    self.dvk_pending_since = time.monotonic()
                try:
                    self.command("dvk playback_stop")
                    self._refresh_dvk_state()
                except AppError:
                    with self.condition:
                        self.dvk_pending = None
                    raise
            else:
                if self.dvk_error:
                    raise AppError(self.dvk_error)
                if not self.dvk_subscribed:
                    try:
                        self.command("sub dvk all")
                    except AppError as error:
                        self.dvk_error = str(error)
                        raise
                    self.dvk_subscribed = True
                if action == "status" and self.dvk_pending and time.monotonic() - self.dvk_pending_since >= 1:
                    self.dvk_pending_since = time.monotonic()
                    self._refresh_dvk_state()
                if action == "play":
                    with self.condition:
                        if type(slot) is not int or slot not in range(1, 13):
                            raise AppError("Select DVK memory 1–12.")
                        if (self.dvk_pending or self.dvk_state.get("status") != "idle"
                                or self.dvk_state.get("enabled") != "1"):
                            raise AppError("DVK is busy or unavailable. Press Esc to stop playback if needed.")
                        try:
                            duration = int(self.dvk_slots.get(slot, {}).get("duration", "0"))
                        except ValueError:
                            duration = 0
                        if duration <= 0:
                            raise AppError("This DVK memory is empty or unavailable.")
                        self.dvk_pending = "starting"
                        self.dvk_pending_since = time.monotonic()
                    try:
                        self.command(f"dvk playback_start id={slot}")
                    except AppError as error:
                        with self.condition:
                            self.dvk_pending = None
                        if "50004001" in str(error).upper():
                            self.dvk_error = "DVK is not licensed on this radio."
                        raise
            with self.condition:
                if self.failure or self.closed:
                    raise ConnectionError("FlexRadio connection is closed.")
                state = dict(self.dvk_state)
                if self.dvk_pending:
                    state["status"] = self.dvk_pending
                return {"state": state,
                        "slots": {key: dict(value) for key, value in self.dvk_slots.items()}}

    def change_mode(self, requested, mode):
        if not isinstance(mode, str) or mode not in ("LSB", "USB", "AM", "CW", "DIGL", "DIGU", "FM") or not isinstance(requested, dict):
            raise AppError("Select a supported mode and receiver slice.")
        with self.condition:
            index = requested.get("id")
            if type(index) is not int or index not in self.states:
                raise AppError("The selected slice has changed. Refresh the slices.")
            state = self.states[index]
            target = self.describe(index)
            if state.get("in_use") == "0" or any(target[key] != requested.get(key) for key in ("id", "owner", "letter")):
                raise AppError("The selected slice has changed. Refresh the slices.")
            if target["mode"] == mode:
                return {"slice": target, "changed": False}
            if self.meters.transmitting is True and state.get("tx") == "1":
                raise AppError("Stop transmitting before changing the TX slice's mode.")
        self.command(f"slice set {index} mode={mode}")

        def updated():
            actual = self.describe(index)
            return (self.closed or self.failure or self.states.get(index, {}).get("in_use") == "0" or
                    any(actual[key] != requested.get(key) for key in ("id", "owner", "letter")) or actual["mode"] == mode)

        with self.condition:
            ready = self.condition.wait_for(updated, timeout=0.5)
        if not ready:
            self.command("sub slice all")
            with self.condition:
                self.condition.wait_for(updated, timeout=0.75)
        with self.condition:
            if self.closed or self.failure:
                raise ConnectionError("FlexRadio connection is closed.")
            actual = self.describe(index)
            if (self.states.get(index, {}).get("in_use") == "0" or
                    any(actual[key] != requested.get(key) for key in ("id", "owner", "letter"))):
                raise AppError("The selected slice changed. Refresh the slices.")
            if actual["mode"] != mode:
                raise AppError("The radio has not confirmed the mode change. Check Maestro or SmartSDR.")
            return {"slice": actual, "changed": True}

    def change_filter_width(self, requested, width):
        if type(width) is not int or width not in (1800, 2100, 2400, 2700, 2900, 3300) or not isinstance(requested, dict):
            raise AppError("Select a supported filter width and receiver slice.")
        with self.condition:
            index = requested.get("id")
            if type(index) is not int or index not in self.states:
                raise AppError("The selected slice has changed. Refresh the slices.")
            state = self.states[index]
            target = self.describe(index)
            if state.get("in_use") == "0" or any(target[key] != requested.get(key) for key in ("id", "owner", "letter")):
                raise AppError("The selected slice has changed. Refresh the slices.")
            mode = target["mode"].upper()
            if mode not in ("LSB", "USB", "DIGL", "DIGU", "CW", "AM", "SAM"):
                raise AppError("These filter widths are available for LSB, USB, DIGL, DIGU, CW, AM and SAM.")
            try:
                low, high = int(state["filter_lo"]), int(state["filter_hi"])
                if low >= high: raise ValueError()
            except (KeyError, ValueError, TypeError):
                raise AppError("The radio has not reported the filter edges. Refresh the slices.")
            if high - low == width:
                return {"slice": target, "changed": False}
            if mode in ("LSB", "DIGL"):
                new_high = min(0, high)
                new_low = new_high - width
            elif mode in ("USB", "DIGU"):
                new_low = max(0, low)
                new_high = new_low + width
            else:
                # Keep the reported CW passband centre; AM/SAM remain symmetric.
                centre = (low + high) // 2 if mode == "CW" else 0
                new_low, new_high = centre - width // 2, centre + width // 2
            if new_low < -12000 or new_high > 12000:
                raise AppError("This width exceeds the radio's filter limits.")

        self.command(f"filt {index} {new_low} {new_high}")

        def updated():
            state = self.states.get(index, {})
            actual = self.describe(index)
            return (self.closed or self.failure or state.get("in_use") == "0" or
                    any(actual[key] != requested.get(key) for key in ("id", "owner", "letter")) or
                    actual["mode"] != target["mode"] or
                    (state.get("filter_lo") == str(new_low) and state.get("filter_hi") == str(new_high)))

        with self.condition:
            ready = self.condition.wait_for(updated, timeout=0.5)
        if not ready:
            self.command("sub slice all")
            with self.condition:
                self.condition.wait_for(updated, timeout=0.75)
        with self.condition:
            if self.closed or self.failure:
                raise ConnectionError("FlexRadio connection is closed.")
            actual = self.describe(index)
            state = self.states.get(index, {})
            if (state.get("in_use") == "0" or actual["mode"] != target["mode"] or
                    any(actual[key] != requested.get(key) for key in ("id", "owner", "letter"))):
                raise AppError("The selected slice or mode changed. Refresh the slices.")
            if state.get("filter_lo") != str(new_low) or state.get("filter_hi") != str(new_high):
                raise AppError("The radio has not confirmed the filter width. Check Maestro or SmartSDR.")
            return {"slice": actual, "changed": True}

    def change_band(self, requested, band):
        if not isinstance(band, str) or band not in RADIO_BAND_DEFAULTS or not isinstance(requested, dict):
            raise AppError("Select a supported band and receiver slice.")
        with self.condition:
            index = requested.get("id")
            if type(index) is not int or index not in self.states:
                raise AppError("The selected slice has changed. Refresh the slices.")
            state = self.states[index]
            target = self.describe(index)
            if state.get("in_use") == "0" or any(target[key] != requested.get(key) for key in ("id", "owner", "letter")):
                raise AppError("The selected slice has changed. Refresh the slices.")
            if target["locked"]:
                raise AppError("The selected slice is locked. Unlock it in Maestro or SmartSDR.")
            if self.meters.transmitting is True and state.get("tx") == "1":
                raise AppError("Stop transmitting before changing the TX slice's band.")
            try:
                current_band = band_for(int(Decimal(target["mhz"]) * 1000000))
            except (InvalidOperation, ValueError, OverflowError):
                raise AppError("The radio has not reported this slice's frequency. Refresh the slices.")
            if current_band == band:
                return {"slice": target, "band": band, "changed": False}
            frequency = self.band_frequencies.get((index, target["owner"], band), RADIO_BAND_DEFAULTS[band])

        # Native slice tune, as used by FlexLib's Slice.Freq setter. It keeps
        # the chosen slice identity; no slice/panadapter is removed or created.
        self.command(f"slice tune {index} {Decimal(frequency):.6f} autopan=1")

        def confirmed():
            if self.closed or self.failure:
                return True
            actual = self.describe(index)
            if any(actual[key] != requested.get(key) for key in ("id", "owner", "letter")) or self.states.get(index, {}).get("in_use") == "0":
                return True
            try:
                return band_for(int(Decimal(actual["mhz"]) * 1000000)) == band
            except (InvalidOperation, ValueError, OverflowError):
                return False

        with self.condition:
            ready = self.condition.wait_for(confirmed, timeout=0.5)
        if not ready:
            self.command("sub slice all")
            with self.condition:
                self.condition.wait_for(confirmed, timeout=0.75)
        with self.condition:
            if self.closed or self.failure:
                raise ConnectionError("FlexRadio connection is closed.")
            actual = self.describe(index)
            if any(actual[key] != requested.get(key) for key in ("id", "owner", "letter")) or self.states.get(index, {}).get("in_use") == "0":
                raise AppError("The selected slice changed during tuning. Refresh the slices.")
            try:
                actual_band = band_for(int(Decimal(actual["mhz"]) * 1000000))
            except (InvalidOperation, ValueError, OverflowError):
                actual_band = None
            if actual_band != band:
                raise AppError("The radio has not confirmed the band change. Check Maestro or SmartSDR.")
            return {"slice": actual, "band": band, "changed": True}

    def dsp(self, requested, action="status", control=None, enabled=None):
        if not isinstance(requested, dict) or action not in ("status", "toggle", "set"):
            raise AppError("Select a receiver slice first.")
        with self.condition:
            index = requested.get("id")
            if type(index) is not int or index not in self.states:
                raise AppError("The selected slice has changed. Refresh the slices.")
            target = self.describe(index)
            if (self.states[index].get("in_use") == "0" or
                    any(target[key] != requested.get(key) for key in ("id", "owner", "letter"))):
                raise AppError("The selected slice has changed. Refresh the slices.")
            state = self.states[index]
            if action != "status":
                if control not in DSP_COMMANDS or state.get(control) not in ("0", "1"):
                    raise AppError("This function is not reported by the radio for this slice.")
                if action == "set" and type(enabled) is not bool:
                    raise AppError("Specify whether to enable or disable the filter.")
                desired = ("1" if enabled else "0") if action == "set" else ("0" if state[control] == "1" else "1")
                mode = state.get("mode", "").upper()
                # Always permit switching a reported active filter OFF, even
                # after a mode change. Only enabling is mode-restricted.
                if desired == "1":
                    if control == "apf" and mode != "CW":
                        raise AppError("APF is available in CW mode only.")
                    if control in ("anf", "anfl", "anft") and mode in ("CW", "RTTY", "DIGU", "DIGL", "FDVU", "FDVL"):
                        raise AppError("This notch filter is unavailable in the current mode.")
                    if control == "rnn" and mode == "CW":
                        raise AppError("RNN is unavailable in CW mode.")
                    if control not in ("wnb", "audio_mute") and mode in ("FM", "NFM", "DFM", "DSTR"):
                        raise AppError("This DSP function is unavailable in FM mode.")
        if action != "status":
            self.command(f"slice set {index} {DSP_COMMANDS[control]}={desired}")
            with self.condition:
                confirmed = self.condition.wait_for(
                    lambda: self.closed or self.failure or self.states.get(index, {}).get(control) == desired,
                    timeout=0.25)
                if self.closed or self.failure:
                    raise ConnectionError("FlexRadio connection is closed.")
            if not confirmed:
                # Some radio sessions acknowledge a change without echoing the
                # changed field to this client. Read a full authoritative slice
                # snapshot instead of leaving the browser on the old value.
                self.command("sub slice all")
                with self.condition:
                    confirmed = self.condition.wait_for(
                        lambda: self.closed or self.failure or self.states.get(index, {}).get(control) == desired,
                        timeout=0.75)
                    if self.closed or self.failure:
                        raise ConnectionError("FlexRadio connection is closed.")
            if not confirmed:
                raise AppError(f"{control.upper()} {'ON' if desired == '1' else 'OFF'} was accepted, "
                               "but the radio has not confirmed its state. Check the filter on Maestro.")
        with self.condition:
            state = self.states.get(index, {})
            return {"slice": self.describe(index), "controls": {
                key: state[key] == "1" for key in DSP_COMMANDS if state.get(key) in ("0", "1")}}

    def command(self, command):
        with self.command_lock:
            with self.condition:
                if self.closed or self.failure:
                    raise ConnectionError("FlexRadio connection is closed.")
                self.sequence += 1
                seq = self.sequence
                self.responses[seq] = None
            try:
                self.socket.sendall(f"C{seq}|{command}\n".encode("ascii"))
                deadline = time.monotonic() + 3
                with self.condition:
                    while self.responses[seq] is None:
                        if self.closed or self.failure:
                            raise ConnectionError("FlexRadio connection is closed.")
                        remaining = deadline - time.monotonic()
                        if remaining <= 0:
                            raise TimeoutError("FlexRadio command timed out.")
                        self.condition.wait(remaining)
                    fields = self.responses[seq]
                    entry = {"time": int(time.time()), "command": command,
                             "code": fields[0], "reply": fields[1] if len(fields)>1 else ""}
                    self.command_trace.append(entry)
                    if command.startswith(("dvk playback_", "client bind")):
                        self.dvk_commands.append(dict(entry))
                        self.dvk_commands[:] = self.dvk_commands[-20:]
                    self.command_trace[:] = self.command_trace[-40:]
                    if not re.fullmatch(r"0+", fields[0]):
                        raise AppError(f"FlexRadio rejected the command (code {fields[0]}).")
                    return fields[1] if len(fields) > 1 else ""
            finally:
                with self.condition:
                    self.responses.pop(seq, None)

    def spot_snapshot(self):
        with self.condition:
            return {index: dict(fields) for index, fields in self.spot_states.items()}

    def spot_at(self, index):
        with self.condition:
            fields = self.spot_states.get(index)
            return dict(fields) if fields is not None else None

    def spot_conflict(self, key, source):
        with self.condition:
            return any(self.spot_states.get(index, {}).get('source') != source
                       for index in self.spot_keys.get(key, ()))

    def spot_removed(self, index):
        with self.condition:
            return index in self.removed_spots

    def wait_spot_snapshot(self):
        deadline = time.monotonic() + 1
        with self.condition:
            while True:
                revision = self.spot_revision
                self.condition.wait(0.15)
                if self.closed or self.failure:
                    raise ConnectionError("Spot connection closed during inventory replay.")
                if revision == self.spot_revision or time.monotonic() >= deadline:
                    return

    def slices(self):
        if not self.subscribed:
            self.command("sub slice all")
            self.subscribed = True
        response = self.command("slice list")
        indices = sorted({int(number) for number in re.findall(r"\d+", response)})
        deadline = time.monotonic() + 0.75
        with self.condition:
            while any("RF_frequency" not in self.states.get(index, {}) for index in indices):
                remaining = deadline - time.monotonic()
                if remaining <= 0 or self.closed or self.failure:
                    break
                self.condition.wait(remaining)
            return [self.describe(index) for index in indices
                    if self.states.get(index, {}).get("in_use") != "0"]

    def describe(self, index):
        state = self.states.get(index, {})
        return {
            "id": index,
            "letter": state.get("index_letter", ""),
            "owner": state.get("client_handle", ""),
            "mhz": state.get("RF_frequency", ""),
            "mode": state.get("mode", ""),
            "locked": state.get("lock") == "1",
            "filterLow": state.get("filter_lo"),
            "filterHigh": state.get("filter_hi"),
        }


class SpotterServer(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, port, radio_port):
        super().__init__(("127.0.0.1", port), Handler)
        self.origin = f"http://127.0.0.1:{self.server_port}"
        self.token = secrets.token_urlsafe(24)
        self.radio_port = radio_port
        self.radio_lock = threading.Lock()
        self.radio = None
        self.radio_host = None
        self.qso_lock = threading.Lock()
        self.sent_qsos = {}
        self.qrz = QrzSession()
        self.feed = SpotFeed()
        self.propagation = PropagationFeed()
        self.spot_publisher = SpotPublisher(
            lambda host: FlexConnection(host, self.radio_port),
            self.feed.panadapter_spots, panadapter_command, AppError)

    def close_radio(self):
        self.spot_publisher.disable()
        if self.radio is not None:
            self.radio.close()
            self.radio = None
            self.radio_host = None

    def server_close(self):
        self.spot_publisher.close()
        self.propagation.close()
        with self.radio_lock:
            self.close_radio()
        super().server_close()


class Handler(BaseHTTPRequestHandler):
    STATIC = {
        "/": ("index.html", "text/html; charset=utf-8"),
        "/spot-selection.js": ("spot-selection.js", "text/javascript; charset=utf-8"),
        "/spot-sync.js": ("spot-sync.js", "text/javascript; charset=utf-8"),
        "/app.js": ("app.js", "text/javascript; charset=utf-8"),
        "/radio-meters.js": ("radio-meters.js", "text/javascript; charset=utf-8"),
        "/workspace.js": ("workspace.js", "text/javascript; charset=utf-8"),
        "/workspace.css": ("workspace.css", "text/css; charset=utf-8"),
        "/gridstack-all.js": ("gridstack-all.js", "text/javascript; charset=utf-8"),
        "/gridstack.min.css": ("gridstack.min.css", "text/css; charset=utf-8"),
        "/propagation-model.js": ("propagation-model.js", "text/javascript; charset=utf-8"),
        "/propagation.js": ("propagation.js", "text/javascript; charset=utf-8"),
        "/radio-mode.js": ("radio-mode.js", "text/javascript; charset=utf-8"),
        "/radio-filter.js": ("radio-filter.js", "text/javascript; charset=utf-8"),
        "/radio-bands.js": ("radio-bands.js", "text/javascript; charset=utf-8"),
        "/qso-form.js": ("qso-form.js", "text/javascript; charset=utf-8"),
        "/style.css": ("style.css", "text/css; charset=utf-8"),
        "/logo.png": ("logo.png", "image/png"),
        "/antenna.webp": ("antenna.webp", "image/webp"),
        "/leaflet.css": ("leaflet.css", "text/css; charset=utf-8"),
        "/leaflet.js": ("leaflet.js", "text/javascript; charset=utf-8"),
        "/activation-map.css": ("activation-map.css", "text/css; charset=utf-8"),
        "/activation-map.js": ("activation-map.js", "text/javascript; charset=utf-8"),
        "/map-land.json": ("map-land.json", "application/geo+json"),
        "/map-licenses.txt": ("Map licenses.txt", "text/plain; charset=utf-8"),
    }

    def allowed_host(self):
        return self.headers.get("Host") == f"127.0.0.1:{self.server.server_port}"

    def send_data(self, status, body, content_type):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Security-Policy",
                         f"default-src 'self'; frame-ancestors 'none'; base-uri 'none'; style-src 'self' 'nonce-{self.server.token}'")
        self.end_headers()
        self.wfile.write(body)

    def send_json(self, value, status=200):
        self.send_data(status, json.dumps(value, ensure_ascii=False).encode(), "application/json")

    def do_GET(self):
        if not self.allowed_host():
            self.send_json({"error": "Invalid address."}, 403)
            return
        if self.path == "/api/health":
            self.send_json({"app": "SM6YEC RadioDesk"})
        elif match := re.fullmatch(r"/api/qrz/photo/([A-Za-z0-9_-]{24})", self.path):
            try:
                photo = self.server.qrz.photo(match[1])
            except (OSError, QrzError):
                self.send_json({"error": "QRZ profile image is unavailable."}, 502)
            else:
                if photo is None:
                    self.send_json({"error": "QRZ profile image was not found."}, 404)
                else:
                    content_type, data = photo
                    self.send_data(200, data, content_type)
        elif self.path == "/api/propagation":
            self.send_json(self.server.propagation.snapshot())
        elif self.path == "/api/version":
            self.send_data(200, APP_BUILD.encode(), "text/plain; charset=utf-8")
        elif urlsplit(self.path).path == "/api/spots":
            query = parse_qs(urlsplit(self.path).query)
            if any(key not in ('program', 'bands', 'modes', 'continent') or len(value) != 1 for key, value in query.items()):
                self.send_json({'error': 'Invalid spot query.'}, 400); return
            is_dx = query.get('program') == ['DX']
            if query.get('program') and not is_dx:
                self.send_json({'error': 'Invalid spot program.'}, 400); return
            filters = {key: value[0] for key, value in query.items() if key != 'program'}
            try: self.send_json(self.server.feed.snapshot(dx=is_dx, filters=filters))
            except AppError as exc: self.send_json({'error': str(exc)}, 400)
        elif self.path in self.STATIC:
            name, content_type = self.STATIC[self.path]
            data = (ROOT / name).read_bytes()
            if name == "index.html":
                data = data.replace(b"__SESSION_TOKEN__", self.server.token.encode())
            self.send_data(200, data, content_type)
        else:
            self.send_json({"error": "Page not found."}, 404)

    def do_POST(self):
        if (not self.allowed_host() or self.headers.get("Origin") != self.server.origin
                or not secrets.compare_digest(self.headers.get("X-Spotter-Token", ""), self.server.token)):
            self.send_json({"error": "Reload the app page and try again."}, 403)
            return
        if self.path == "/api/quit":
            self.send_json({"stopped": True})
            self.server.shutdown()
            return
        if self.path not in ("/api/diagnostics", "/api/mode", "/api/filter-width", "/api/band", "/api/meters", "/api/dsp", "/api/dvk", "/api/radio", "/api/tune", "/api/panadapter", "/api/dx/history", "/api/dx/choose-log", "/api/qso/log", "/api/qrz"):
            self.send_json({"error": "Page not found."}, 404)
            return
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if not 0 < length <= 2048:
                raise ValueError
            payload = json.loads(self.rfile.read(length))
            if not isinstance(payload, dict):
                raise ValueError
            if self.path == "/api/dx/choose-log":
                self.send_json({"path": self.choose_history_log()})
                return
            if self.path == "/api/dx/history":
                self.send_json(self.dx_history(payload))
                return
            if self.path == "/api/qso/log":
                self.send_json(self.log_qso(payload))
                return
            if self.path == "/api/qrz":
                self.send_json(self.server.qrz.handle(payload))
                return
            host = radio_address(str(payload.get("host", "")).strip())
            result = self.radio_request(host, payload)
        except (AppError, LogError, QsoError, QrzError) as exc:
            self.send_json({"error": str(exc)}, 400)
        except (ValueError, TypeError):
            self.send_json({"error": "Invalid input."}, 400)
        except OSError:
            messages = {
                "/api/diagnostics": "Reconnect to FlexRadio before saving diagnostics.",
                "/api/mode": "Mode change connection lost. Reconnect to FlexRadio.",
                "/api/filter-width": "Filter change connection lost. Reconnect to FlexRadio.",
                "/api/band": "Band change connection lost. Reconnect to FlexRadio.",
                "/api/meters": "Meter connection lost. Reconnect to FlexRadio.",
                "/api/dsp": "Radio control connection lost. Reconnect to FlexRadio.",
                "/api/dvk": "DVK connection lost. Check the radio and reconnect.",
                "/api/dx/history": "Could not read the Log4OM log.",
                "/api/dx/choose-log": "Could not open the Windows file picker. You can still paste the log path.",
                "/api/qrz": "Could not reach the QRZ.com XML service.",
                "/api/qso/log": "Could not send the QSO to Log4OM.",
                "/api/radio": "No response from FlexRadio. Check the radio, IP address and network, then click Connect.",
                "/api/tune": "Could not confirm tuning. Check the radio frequency.",
                "/api/panadapter": "Could not confirm the spot transfer to FlexRadio.",
            }
            self.send_json({"error": messages[self.path]}, 502)
        else:
            self.send_json(result)

    def log_qso(self, payload):
        qso = build_qso(payload, band_for)
        key = tuple(qso[name] for name in ("CALL", "QSO_DATE", "TIME_ON", "FREQ", "MODE", "SUBMODE"))
        with self.server.qso_lock:
            if key in self.server.sent_qsos and payload.get("retry") is not True:
                return {"sent": True, "duplicate": True}
            send_qso(qso, payload.get("log4omPort"))
            self.server.sent_qsos[key] = None
            if len(self.server.sent_qsos) > 512:
                self.server.sent_qsos.pop(next(iter(self.server.sent_qsos)))
        return {"sent": True, "duplicate": False}

    @staticmethod
    def choose_history_log():
        try:
            reply = subprocess.run(
                [sys.executable, str(ROOT / "choose_log.py")], text=True, encoding="utf-8",
                capture_output=True, check=True, timeout=180,
            )
        except (subprocess.CalledProcessError, subprocess.TimeoutExpired):
            raise LogError("Could not complete the file selection. Try again or paste the path to your Log4OM log.") from None
        path = json.loads(reply.stdout)
        return str(history_log_path(path)) if path else None

    def dx_history(self, payload):
        path = payload.get("path", "")
        if not isinstance(path, str):
            raise AppError("Enter the full path to your Log4OM log file.")
        spots = self.server.feed.dx.snapshot()["spots"]
        normalized = history_log_path(path.strip())
        result = read_band_history(normalized, spots, [name for name, *_ in BANDS], band_for)
        result["path"] = str(normalized)
        return result

    def publish_panadapter(self, host, payload):
        if payload.get("enabled", True) and (self.server.radio is None or self.server.radio_host != host):
            raise AppError("Connect to FlexRadio before enabling spots.")
        return self.server.spot_publisher.configure(host, payload)

    def radio_request(self, host, payload):
        server = self.server
        # No radio-control lock or socket I/O on the spot request path.
        if self.path == "/api/panadapter":
            return self.publish_panadapter(host, payload)
        with server.radio_lock:
            if self.path == "/api/radio" and payload.get("connect") is True and server.radio_host != host:
                server.close_radio()
                server.radio = FlexConnection(host, server.radio_port)
                server.radio_host = host
            if server.radio is None or server.radio_host != host:
                raise ConnectionError("No active FlexRadio session.")
            try:
                if self.path == "/api/diagnostics":
                    return server.radio.diagnostics()
                if self.path == "/api/mode":
                    return server.radio.change_mode(payload.get("slice"), payload.get("mode"))
                if self.path == "/api/filter-width":
                    return server.radio.change_filter_width(payload.get("slice"), payload.get("width"))
                if self.path == "/api/band":
                    return server.radio.change_band(payload.get("slice"), payload.get("band"))
                if self.path == "/api/meters":
                    return server.radio.meters.snapshot(payload.get("slice"))
                if self.path == "/api/dsp":
                    return server.radio.dsp(payload.get("slice"), payload.get("action", "status"), payload.get("control"), payload.get("enabled"))
                if self.path == "/api/dvk":
                    if payload.get("action") == "play":
                        server.radio.follow_selected_client(payload.get("slice"))
                    return server.radio.dvk(payload.get("action"), payload.get("id"))
                slices = server.radio.slices()
                if self.path == "/api/radio":
                    return {"slices": slices}
                spot = self.tune_spot(server.radio, slices, payload)
            except OSError:
                server.close_radio()
                raise

        result = {"hz": spot["hz"]}
        if payload.get("log4om") is True:
            with server.qso_lock:
                error = log4om_lookup(spot["call"], payload.get("log4omPort"))
                result["log4om"] = {"error": error}
                if error is None and spot["program"] in AWARD_REFERENCES:
                    result["log4om"]["referenceStatus"] = prefill_award(
                        spot["call"], spot["program"], spot["reference"],
                    )
                    if spot["park"]:
                        result["log4om"]["noteStatus"] = prefill_note(spot["call"], spot["park"])
        return result

    def tune_spot(self, radio, slices, payload):
        requested = payload.get("slice")
        if not isinstance(requested, dict):
            raise AppError("Select the slice you want to tune.")
        target = next((item for item in slices
                       if all(item[key] == requested.get(key) for key in ("id", "owner", "letter"))), None)
        if not target:
            raise AppError("The selected slice has changed. Refresh the slices.")
        if target["locked"]:
            raise AppError("The selected slice is locked. Unlock it in Maestro or SmartSDR.")
        spot = self.server.feed.get_spot(str(payload.get("spotId", "")))
        mhz = f"{Decimal(spot['hz']) / 1000000:.6f}"
        radio.command(f"slice t {target['id']} {mhz} autopan=1")
        return spot

    def log_message(self, format, *args):
        pass


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8768, help="App port (default: 8768)")
    parser.add_argument("--radio-port", type=int, default=4992)
    parser.add_argument("--no-browser", action="store_true")
    options = parser.parse_args()
    with SpotterServer(options.port, options.radio_port) as server:
        print(f"SM6YEC RadioDesk 2.1: {server.origin}", flush=True)
        print("Use Quit SM6YEC RadioDesk or press Ctrl+C to exit.", flush=True)
        if not options.no_browser:
            threading.Timer(0.3, webbrowser.open, args=(server.origin,)).start()
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
