"""Read DX band history from a Log4OM SQLite log or ADIF export."""

from collections import Counter, defaultdict
from contextlib import closing
from pathlib import Path
import re
import sqlite3
import unicodedata


SQLITE_SUFFIXES = {".sqlite", ".sqlite3", ".db", ".db3", ".sql"}
ADIF_SUFFIXES = {".adi", ".adif"}
ADIF_TAG = re.compile(r"<\s*([A-Z0-9_]+)(?::(\d{1,9})(?::[A-Z])?)?\s*>", re.I)
ADIF_FIELDS = ("CALL", "BAND", "BAND_RX", "FREQ", "FREQ_RX", "DXCC", "COUNTRY",
               "MODE", "SUBMODE", "QSL_RCVD", "LOTW_QSL_RCVD", "EQSL_QSL_RCVD", "QRZ_QSL_RCVD")


class LogError(Exception):
    pass


def sql_identifier(name):
    return '"' + name.replace('"', '""') + '"'


def history_log_path(log_path):
    path = Path(log_path.strip().strip('"')).expanduser()
    if not path.is_absolute() or path.suffix.lower() not in SQLITE_SUFFIXES | ADIF_SUFFIXES:
        raise LogError("Choose your Log4OM SQLite database or an ADIF export.")
    return path


def adif_records(text):
    position = 0
    fields = {}
    while tag := ADIF_TAG.search(text, position):
        name = tag[1].upper()
        position = tag.end()
        if tag[2] is not None:
            end = position + int(tag[2])
            if end > len(text):
                return
            if name in ADIF_FIELDS:
                fields[name] = text[position:end].strip()
            position = end
        elif name == "EOH":
            fields.clear()
        elif name == "EOR":
            if fields.get("CALL"):
                yield tuple(fields.get(name) for name in ADIF_FIELDS)
            fields.clear()


def read_band_history(path, spots, bands, band_for):
    path = history_log_path(str(path))
    if path.suffix.lower() in SQLITE_SUFFIXES:
        return read_sqlite_history(path, spots, bands, band_for)
    try:
        raw = path.read_bytes()
    except OSError:
        raise LogError("Could not read the ADIF export. Check the file or export it again in Log4OM.") from None
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = raw.decode("cp1252", errors="replace")
    if not re.search(r"<\s*(?:EOH|EOR)\s*>", text, re.I):
        raise LogError("This file does not contain an ADIF log.")
    with closing(sqlite3.connect(":memory:")) as db:
        db.execute("CREATE TABLE qso_table_v001 (call, band, band_rx, tx_frequency, rx_frequency, dxcc, country,"
                   " mode, submode, qsl_rcvd, lotw_qsl_rcvd, eqsl_qsl_rcvd, qrz_qsl_rcvd)")
        db.executemany("INSERT INTO qso_table_v001 VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)", adif_records(text))
        return query_band_history(db, "qso_table_v001", spots, bands, band_for)


def read_sqlite_history(path, spots, bands, band_for):
    try:
        with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True, timeout=2)) as db:
            db.execute("PRAGMA query_only = ON")
            db.execute("BEGIN")
            table = db.execute("SELECT name FROM sqlite_master WHERE type = 'table' AND lower(name) = 'log'").fetchone()
            if table is None:
                raise LogError("This database does not contain the Log4OM LOG table.")
            return query_band_history(db, table[0], spots, bands, band_for)
    except sqlite3.Error as error:
        detail = str(error).lower()
        if "locked" in detail or "busy" in detail:
            raise LogError("The Log4OM database is busy. Click Load history again in a moment.") from None
        raise LogError("Could not read the Log4OM SQLite database. Check the file shown in Log4OM under Support > Self Care.") from None


def query_band_history(db, table_name, spots, bands, band_for):
    table = sql_identifier(table_name)
    columns = {row[1].lower(): row[1] for row in db.execute(f"PRAGMA table_info({table})")}
    aliases = {"call": "callsign", "band_rx": "bandrx", "rx_frequency": "freqrx", "tx_frequency": "freq"}
    for target, source in aliases.items():
        if target not in columns and source in columns:
            columns[target] = columns[source]
    band_columns = ("band_rx", "rx_band", "band", "band_tx", "tx_band")
    frequency_columns = ("rx_frequency", "tx_frequency")
    if "call" not in columns or not any(name in columns for name in band_columns + frequency_columns):
        raise LogError("The log has no usable callsign, band or frequency columns.")

    calls = {spot["call"] for spot in spots}
    history = {call: Counter() for call in calls}
    received_columns = tuple(name for name in columns if re.sub(r"[^a-z0-9]", "", name) in {
        "qslreceived", "qslrcvd", "qslrecv", "qslrx", "qslr", "receivedqsl", "qslreceivedstring",
    })
    service_columns = tuple(name for name in columns if re.sub(r"[^a-z0-9]", "", name) in {
        "lotwqslrcvd", "lotwqslreceived", "eqslqslrcvd", "eqslqslreceived", "qrzqslrcvd", "qrzqslreceived",
    })
    qsl_supported = bool(received_columns or service_columns)
    qsl = {call: {"bands": set(), "modes": Counter(), "confirmedModes": set(), "unknownMode": False} for call in calls}
    if not calls:
        return {"history": history, "dxcc": {}, "qsl": qsl, "dxccQsl": {}, "qslSupported": qsl_supported}

    call = "UPPER(TRIM(" + sql_identifier(columns["call"]) + "))"
    names = {name.replace(" ", "").lower(): name for name in bands}
    id_column = next((name for name in ("dxcc_id", "dxcc_numeric", "dxcc") if name in columns), None)
    country_column = next((name for name in ("dxcc_country", "country", "dxcc_name") if name in columns), None)
    entity_supported = bool(id_column or country_column)
    extra_columns = (id_column, country_column, "mode", "submode") + received_columns + service_columns
    select = ", ".join(sql_identifier(columns[name]) if name in columns else "NULL"
                       for name in band_columns + frequency_columns + extra_columns)
    by_id = defaultdict(lambda: defaultdict(Counter))
    by_name = defaultdict(lambda: defaultdict(Counter))
    named_ids = defaultdict(set)
    confirmed_by_id = defaultdict(lambda: defaultdict(Counter))
    confirmed_by_name = defaultdict(lambda: defaultdict(Counter))
    if entity_supported or len(calls) > 900:
        query = f"SELECT {call}, {select} FROM {table}"
        args = ()
    else:
        placeholders = ", ".join("?" for _ in calls)
        query = f"SELECT {call}, {select} FROM {table} WHERE {call} IN ({placeholders})"
        args = sorted(calls)
    for station, *values in db.execute(query, args):
        rx, rx_alt, generic, tx, tx_alt, rx_freq, tx_freq, raw_id, raw_name, mode, submode, *replies = values
        band = next((names[key] for value in (rx, rx_alt, generic)
                     if (key := str(value).replace(" ", "").lower()) in names), None)
        band = band or frequency_band(rx_freq, band_for)
        band = band or next((names[key] for value in (tx, tx_alt)
                             if (key := str(value).replace(" ", "").lower()) in names), None)
        band = band or frequency_band(tx_freq, band_for)
        band = band or "Unknown band"
        confirmed = qsl_received(replies[:len(received_columns)], replies[len(received_columns):])
        group = mode_group(submode) or mode_group(mode)
        if station in history:
            history[station][band] += 1
            details = qsl[station]
            specific = mode_key(submode) or mode_key(mode)
            modes = {key for key in (specific, group and group.upper()) if key}
            details["modes"].update(modes)
            if not modes:
                details["unknownMode"] = True
            if confirmed:
                details["bands"].add(band)
                details["confirmedModes"].update(modes)
        if not entity_supported:
            continue
        identifier, name = dxcc_id(raw_id), entity_name(raw_name)
        # Retain recognizable entities even if individual records lack a usable mode.
        if identifier and name:
            named_ids[name].add(identifier)
        if identifier:
            totals = by_id[identifier]
        elif name:
            totals = by_name[name]
        else:
            continue
        entity_group = group or "Unknown mode"
        totals[entity_group][band] += 1
        if confirmed:
            confirmed_totals = confirmed_by_id[identifier] if identifier else confirmed_by_name[name]
            confirmed_totals[entity_group][band] += 1

    dxcc = {}
    dxcc_qsl = {}
    for spot in spots:
        identifier = dxcc_id(spot.get("dxcc"))
        name = entity_name(spot.get("location"))
        candidates = named_ids.get(name, ())
        if not identifier and len(candidates) == 1:
            identifier = next(iter(candidates))
        if not entity_supported or (not identifier and (not name or len(candidates) > 1)):
            continue
        use_name = name and (not candidates or candidates == {identifier})
        if identifier or name in by_name:
            dxcc[spot["id"]] = merge_mode_bands(by_id.get(identifier), by_name.get(name) if use_name else None)
            dxcc_qsl[spot["id"]] = merge_mode_bands(
                confirmed_by_id.get(identifier), confirmed_by_name.get(name) if use_name else None,
            )
    for details in qsl.values():
        details["bands"] = sorted(details["bands"])
        details["confirmedModes"] = sorted(details["confirmedModes"])
    return {"history": history, "dxcc": dxcc, "qsl": qsl, "dxccQsl": dxcc_qsl, "qslSupported": qsl_supported}


def merge_mode_bands(*entities):
    summary = defaultdict(Counter)
    for entity in entities:
        for group, counts in (entity or {}).items():
            summary[group].update(counts)
    return dict(summary)


def qsl_received(received, services):
    received = [str(value or "").strip().upper() for value in received]
    if "I" in received:
        return False
    if any(value not in {"", "N", "R", "NO", "FALSE", "0", "-", "–"} for value in received):
        return True
    return any(str(value).strip().upper() in {"Y", "V", "YES", "TRUE", "1"} for value in services)


def mode_key(value):
    key = re.sub(r"[^A-Z0-9]", "", str(value or "").upper())
    return {"USB": "SSB", "LSB": "SSB", "CWR": "CW", "PCW": "CW", "UNKNOWN": ""}.get(key, key)


def dxcc_id(value):
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    value = str(value).strip()
    return int(value) if re.fullmatch(r"[0-9]{1,4}", value) and int(value) > 0 else None


def entity_name(value):
    text = unicodedata.normalize("NFKD", str(value or "")).casefold()
    name = "".join(ch for ch in text if ch.isalnum())
    aliases = {
        "usa": "unitedstates",
        "unitedstatesofamerica": "unitedstates",
        "fedrepofgermany": "germany",
        "federalrepublicofgermany": "germany",
        "republicofkorea": "southkorea",
        "korearepublicof": "southkorea",
        "czechrepublic": "czechia",
    }
    return aliases.get(name, name)


def mode_group(value):
    mode = re.sub(r"[^A-Z0-9]", "", str(value or "").upper())
    if mode in {"CW", "CWR", "PCW"}:
        return "CW"
    if mode in {"PHONE", "PH", "SSB", "USB", "LSB", "AM", "SAM", "FM", "NFM", "WFM",
                "DV", "DIGITALVOICE", "FDMDV", "FREEDV", "DMR", "DSTAR", "C4FM", "M17", "YSF", "P25"}:
        return "Phone"
    if mode in {"DATA", "DIG", "DIGI", "DIGITAL", "DIGU", "DIGL", "USBD", "LSBD",
                "FT8", "FT4", "FT2", "FSK", "RTTY", "RTTYM", "MFSK", "OLIVIA", "CONTESTIA", "ROS",
                "HELL", "FELDHELL", "SSTV", "FAX", "FSK441", "MSK144", "ISCAT", "PKT", "PACKET",
                "PSK", "JS8", "JS8CALL", "VARA", "VARAHF", "VARAFM", "ARDOP", "PACTOR", "AMTOR", "TOR",
                "THOR", "DOMINO", "DOMINOEX", "MT63", "Q65", "FST4"} or mode.startswith(("JT", "PSK", "MFSK", "QPSK")):
        return "Data"
    return None


def frequency_band(value, band_for):
    try:
        frequency = float(value)
        # ADIF stores frequencies in MHz. Also accept values in kHz or Hz.
        for multiplier in (1000000, 1000, 1):
            band = band_for(round(frequency * multiplier))
            if band != "Other":
                return band
    except (TypeError, ValueError, OverflowError):
        pass
    return None
