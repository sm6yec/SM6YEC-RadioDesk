"""Cached, independent propagation data. No radio commands or dependencies."""
from datetime import datetime, timezone
import copy
import json
import math
import threading
import time
from urllib.request import Request, urlopen
import xml.etree.ElementTree as ET

SOLAR_URL = 'https://www.hamqsl.com/solarxml.php'
MUF_URL = 'https://prop.kc2g.com/api/stations.json'
BANDS = (('80m-40m', '80–40m'), ('30m-20m', '30–20m'), ('17m-15m', '17–15m'), ('12m-10m', '12–10m'))
REFRESH_SECONDS = 600
SOLAR_MAX_AGE = 3 * 3600
MUF_MAX_AGE = 3600


def number(value, low, high):
    if isinstance(value, bool): return None
    try:
        result = float(value)
        return result if math.isfinite(result) and low <= result <= high else None
    except (TypeError, ValueError): return None


def timestamp(value):
    try:
        result = datetime.fromisoformat(value.replace('Z', '+00:00'))
        return result.replace(tzinfo=timezone.utc) if result.tzinfo is None else result.astimezone(timezone.utc)
    except (AttributeError, TypeError, ValueError): return None


def solar_time(value):
    try:
        return datetime.strptime(' '.join(value.split()), '%d %b %Y %H%M GMT').replace(tzinfo=timezone.utc)
    except (AttributeError, TypeError, ValueError): return None


def iso(value):
    return value.isoformat().replace('+00:00', 'Z') if value else None


def parse_solar(data):
    root = ET.fromstring(data).find('solardata')
    if root is None: raise ValueError('Missing solar data')
    # All output text is either normalized numeric data or an allowlisted label.
    bands = []
    for name, label in BANDS:
        row = {'band': label}
        for period in ('day', 'night'):
            item = root.find(f'calculatedconditions/band[@name="{name}"][@time="{period}"]')
            value = (item.text or '').strip().title() if item is not None else ''
            row[period] = value if value in ('Poor', 'Fair', 'Good') else None
        bands.append(row)
    return {'sfi': number(root.findtext('solarflux'), 0, 1000),
            'a': number(root.findtext('aindex'), 0, 400),
            'k': number(root.findtext('kindex'), 0, 9),
            'bands': bands, 'updated': iso(solar_time(root.findtext('updated')))}


def parse_stations(data):
    records = json.loads(data)
    if not isinstance(records, list): raise ValueError('Missing station data')
    latest = {}
    for entry in records:
        if not isinstance(entry, dict) or not isinstance(entry.get('station'), dict): continue
        station = entry['station']
        code = str(station.get('code') or '').upper()
        if not code or len(code) > 12 or not code.isalnum(): continue
        lon = number(station.get('longitude'), -180, 360)
        record = {'code': code, 'station': str(station.get('name') or code)[:120],
                  'latitude': number(station.get('latitude'), -90, 90),
                  'longitude': lon - 360 if lon is not None and lon > 180 else lon,
                  'value': number(entry.get('mufd'), .1, 100),
                  'confidence': number(entry.get('cs'), 0, 100),
                  'updated': iso(timestamp(entry.get('time')))}
        if code not in latest or (record['updated'] or '') > (latest[code]['updated'] or ''):
            latest[code] = record
    return list(latest.values())


def parse_muf(data):
    # Compatibility for the old API field; the UI now selects from the full catalogue.
    records = [record for record in parse_stations(data) if record['code'] == 'JR055']
    if not records: raise ValueError('Juliusruh is not reporting')
    return records[0]


def checked_station(record, now):
    record = copy.deepcopy(record)
    observed = timestamp(record.get('updated'))
    fresh = observed is not None and -300 <= (now-observed).total_seconds() <= MUF_MAX_AGE
    reason = '' if fresh else 'Data too old or missing timestamp'
    if fresh and (record.get('confidence') is None or record['confidence'] < 50): reason = 'Low measurement confidence'
    if fresh and record.get('value') is None: reason = 'No MUF reported'
    record['available'] = not bool(reason)
    record['reason'] = reason
    if reason: record['value'] = None
    return record


class PropagationFeed:
    def __init__(self):
        self.lock = threading.Lock()
        self.data = {'solar': None, 'muf': None}
        self.stations = []
        self.errors = {}
        self.loading = set()
        self.attempts = {}
        self.closed = False

    def close(self):
        with self.lock: self.closed = True

    def _fetch(self, source):
        try:
            url = SOLAR_URL if source == 'solar' else MUF_URL
            request = Request(url, headers={'User-Agent': 'SM6YEC-RadioDesk/2.1 (propagation display)'})
            with urlopen(request, timeout=8) as response:
                raw = response.read(1_000_001)
            if len(raw) > 1_000_000: raise ValueError('Response too large')
            catalogue = parse_stations(raw) if source == 'muf' else None
            result = parse_solar(raw) if source == 'solar' else next((r for r in catalogue if r['code']=='JR055'), None)
            with self.lock:
                if not self.closed:
                    self.data[source] = result
                    if catalogue is not None: self.stations = catalogue
                    self.errors.pop(source, None)
        except Exception:
            with self.lock:
                if not self.closed:
                    self.data[source] = None
                    if source == 'muf': self.stations = []
                    self.errors[source] = 'Source unavailable'
        finally:
            with self.lock: self.loading.discard(source)

    def snapshot(self):
        now = datetime.now(timezone.utc)
        with self.lock:
            for source in ('solar', 'muf'):
                if not self.closed and source not in self.loading and time.monotonic() - self.attempts.get(source, -REFRESH_SECONDS) >= REFRESH_SECONDS:
                    self.attempts[source] = time.monotonic()
                    self.loading.add(source)
                    threading.Thread(target=self._fetch, args=(source,), daemon=True).start()
            solar, muf = copy.deepcopy(self.data['solar']), copy.deepcopy(self.data['muf'])
            result = {'solar': solar, 'muf': muf, 'loading': bool(self.loading), 'checked': iso(now)}
            for source, record, limit in (('solar', solar, SOLAR_MAX_AGE), ('muf', muf, MUF_MAX_AGE)):
                if record is None:
                    result[source] = {'available': False, 'reason': self.errors.get(source, 'Loading…' if source in self.loading else 'No data')}
                    continue
                observed = timestamp(record.get('updated'))
                fresh = observed is not None and -300 <= (now - observed).total_seconds() <= limit
                record['available'] = fresh
                record['reason'] = '' if fresh else 'Data too old or missing timestamp'
                if source == 'solar' and not fresh:
                    for key in ('sfi', 'a', 'k'): record[key] = None
                    for row in record['bands']: row['day'] = row['night'] = None
                if source == 'muf':
                    if record['confidence'] is None or record['confidence'] < 50:
                        record['available'] = False
                        if fresh: record['reason'] = 'Low measurement confidence'
                    if record['value'] is None:
                        record['available'] = False
                        if fresh: record['reason'] = 'No MUF reported'
                    if not record['available']: record['value'] = None
            result['stations'] = [checked_station(record, now) for record in self.stations]
            result['stationsReason'] = self.errors.get('muf', 'Loading…' if 'muf' in self.loading else 'No station data' if not self.stations else '')
            return result
