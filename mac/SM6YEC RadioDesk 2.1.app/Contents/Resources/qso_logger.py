"""Build and import a QSO into the open MacLoggerDX log."""

from datetime import datetime
from decimal import Decimal, InvalidOperation
import re
import subprocess
import sys
import unicodedata


MODES = {
    "SSB": ("SSB", ""), "USB": ("SSB", "USB"), "LSB": ("SSB", "LSB"),
    "CW": ("CW", ""), "FM": ("FM", ""), "AM": ("AM", ""),
    "FT8": ("FT8", ""), "FT4": ("MFSK", "FT4"), "RTTY": ("RTTY", ""),
    "JS8": ("MFSK", "JS8"), "PSK31": ("PSK", "PSK31"),
}


class QsoError(ValueError):
    pass


def field(payload, name, length):
    value = payload.get(name, "")
    if not isinstance(value, str) or len(value) > length:
        raise QsoError(f"Invalid or too long: {name}.")
    return value.strip()


def utc_time(text):
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(:\d{2})?", text):
        raise QsoError("Enter a valid date and time in UTC.")
    try:
        return datetime.fromisoformat(text)
    except ValueError:
        raise QsoError("Enter a valid date and time in UTC.") from None


def adif_text(text):
    text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    text = "".join(character if 32 <= ord(character) < 127 else " " for character in text)
    return text.replace("<", "(").replace(">", ")").strip()


def build_qso(payload, band_for):
    call = field(payload, "call", 24).upper()
    if not re.fullmatch(r"[A-Z0-9]+(?:/[A-Z0-9]+)*", call) or not any(ch.isdigit() for ch in call) or not any(ch.isalpha() for ch in call):
        raise QsoError("Enter the station's callsign.")
    try:
        frequency = Decimal(field(payload, "frequency", 16).replace(",", "."))
        if not frequency.is_finite() or not Decimal("0.1") <= frequency <= 100000:
            raise ValueError
        hz = int(round(frequency * 1000000))
    except (ValueError, InvalidOperation):
        raise QsoError("Enter the frequency in MHz.") from None
    band = band_for(hz)
    if band == "Other":
        raise QsoError("The frequency is outside the supported amateur bands.")
    choice = field(payload, "mode", 16).upper()
    if choice not in MODES:
        raise QsoError("Choose a QSO mode.")
    mode, submode = MODES[choice]
    start = utc_time(field(payload, "start", 19))
    end = utc_time(field(payload, "end", 19))
    if end < start:
        raise QsoError("The end time must be at or after the start time.")
    values = {
        "CALL": call, "BAND": band.replace(" ", "").lower(), "FREQ": format(Decimal(hz) / 1000000, "f"),
        "MODE": mode, "SUBMODE": submode,
        "QSO_DATE": start.strftime("%Y%m%d"), "TIME_ON": start.strftime("%H%M%S"),
        "QSO_DATE_OFF": end.strftime("%Y%m%d"), "TIME_OFF": end.strftime("%H%M%S"),
        "RST_SENT": adif_text(field(payload, "sent", 12)), "RST_RCVD": adif_text(field(payload, "received", 12)),
        "GRIDSQUARE": field(payload, "grid", 8).upper(), "NAME": adif_text(field(payload, "name", 60)),
        "QTH": adif_text(field(payload, "qth", 100)), "COMMENT": adif_text(field(payload, "notes", 500)),
    }
    if values["GRIDSQUARE"] and not re.fullmatch(r"[A-R]{2}[0-9]{2}(?:[A-X]{2}(?:[0-9]{2})?)?", values["GRIDSQUARE"]):
        raise QsoError("Enter a valid 4-, 6- or 8-character grid locator.")
    power = field(payload, "power", 12).replace(",", ".")
    if power:
        if not re.fullmatch(r"\d+(?:\.\d+)?", power):
            raise QsoError("Enter transmit power in watts.")
        values["TX_PWR"] = power
    program = field(payload, "program", 4).upper()
    reference = field(payload, "reference", 24).upper()
    if reference:
        patterns = {"POTA": r"[A-Z0-9]{1,8}-[0-9]{1,8}", "WWFF": r"[A-Z0-9]{1,8}-[0-9]{1,8}",
                    "SOTA": r"[A-Z0-9]{1,8}/[A-Z0-9]{1,8}-[0-9]{1,8}"}
        if program not in patterns or not re.fullmatch(patterns[program], reference):
            raise QsoError("Choose the program and enter a valid reference.")
        values[program + "_REF"] = reference
        values["SIG"], values["SIG_INFO"] = program, reference
    return values


MACLOGGER_IMPORT = """on run argv
    if application "MacLoggerDX" is not running then return "not-running"
    set adifRecord to item 1 of argv
    with timeout of 25 seconds
        tell application "MacLoggerDX"
            importADIF adifRecord
        end tell
    end timeout
    return "submitted"
end run
"""


def import_qso(values):
    if sys.platform != "darwin":
        raise QsoError("Logging in MacLoggerDX requires macOS.")
    record = " ".join(f"<{tag}:{len(value)}>{value}" for tag, value in values.items() if value) + " <EOR>"
    try:
        result = subprocess.run(
            ["/usr/bin/osascript", "-", record], input=MACLOGGER_IMPORT,
            text=True, check=True, capture_output=True, timeout=30,
        )
    except subprocess.TimeoutExpired:
        raise QsoError("MacLoggerDX did not reply. Check its Log panel before trying again.") from None
    except subprocess.CalledProcessError as error:
        detail = error.stderr or ""
        if "(-1743)" in detail:
            raise QsoError("Allow Spotter to control MacLoggerDX in System Settings > Privacy & Security > Automation.") from None
        if "(-600)" in detail:
            raise QsoError("Open your intended log in MacLoggerDX first.") from None
        raise QsoError("MacLoggerDX reported an import error. Check its Log panel before trying again.") from None
    reply = result.stdout.strip()
    if reply == "not-running":
        raise QsoError("Open your intended log in MacLoggerDX first.")
    if reply != "submitted":
        raise QsoError("MacLoggerDX could not confirm the import. Check its Log panel before trying again.")
