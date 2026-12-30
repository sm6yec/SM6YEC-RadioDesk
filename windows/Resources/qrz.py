"""Callsign lookup via the QRZ XML service."""

from collections import OrderedDict
import re
from secrets import token_urlsafe
from threading import Lock
from urllib.parse import urlencode, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener
from xml.etree import ElementTree

from qrz_credentials import CredentialError, QrzCredentials


QRZ_URL = "https://xmldata.qrz.com/xml/current/"
MAX_XML_BYTES = 64 * 1024
MAX_IMAGE_BYTES = 8 * 1024 * 1024
IMAGE_TYPES = {"image/jpeg", "image/png", "image/gif", "image/webp"}
IMAGE_HOSTS = {"qrz.com", "www.qrz.com", "cdn-xml.qrz.com", "cdn-bio.qrz.com", "files.qrz.com"}
CALLSIGN = re.compile(r"(?=.*[A-Z])(?=.*[0-9])[A-Z0-9]+(?:/[A-Z0-9]+)*")


def profile_image(url):
    if url.startswith("//"):
        url = "https:" + url
    try:
        parsed = urlsplit(url)
        host = parsed.hostname or ""
    except ValueError:
        return ""
    if (parsed.scheme not in ("http", "https") or not parsed.path
            or parsed.netloc.lower() != host or host not in IMAGE_HOSTS):
        return ""
    return parsed._replace(scheme="https", fragment="").geturl()


class QrzError(ValueError):
    pass


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class QrzImageRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        verified = profile_image(newurl)
        if not verified:
            return None
        return super().redirect_request(req, fp, code, msg, headers, verified)


def fetch_image(url):
    request = Request(url, headers={"Accept": "image/jpeg,image/png,image/gif,image/webp",
                                    "User-Agent": "SM6YEC RadioDesk/2.1"})
    with build_opener(QrzImageRedirect()).open(request, timeout=8) as response:
        content_type = response.headers.get_content_type()
        if content_type not in IMAGE_TYPES:
            raise QrzError("QRZ did not return an image.")
        data = response.read(MAX_IMAGE_BYTES + 1)
        if not data or len(data) > MAX_IMAGE_BYTES:
            raise QrzError("Unsupported QRZ image size.")
        return content_type, data


def request_xml(params):
    request = Request(QRZ_URL, data=urlencode(params).encode("ascii"))
    with build_opener(NoRedirect()).open(request, timeout=8) as response:
        data = response.read(MAX_XML_BYTES + 1)
    if len(data) > MAX_XML_BYTES or b"<!DOCTYPE" in data.upper() or b"\0" in data:
        raise QrzError("Unsupported response from QRZ.com.")
    try:
        root = ElementTree.fromstring(data)
    except ElementTree.ParseError:
        raise QrzError("Invalid XML response from QRZ.com.") from None
    for element in root.iter():
        element.tag = element.tag.rsplit("}", 1)[-1]
    if root.tag != "QRZDatabase":
        raise QrzError("Unexpected response from QRZ.com.")
    return root


class QrzSession:
    def __init__(self, keychain=None):
        self.lock = Lock()
        self.key = ""
        self.limited = False
        self.keychain = keychain if keychain is not None else QrzCredentials()
        self.remembered = False
        self.restore_checked = False
        self.notice = ""
        self.photos = OrderedDict()

    def handle(self, payload):
        with self.lock:
            action = payload.get("action")
            if action == "status":
                if not self.restore_checked:
                    self.restore_checked = True
                    self.restore()
                return self.status()
            if action == "disconnect":
                self.restore_checked = True
                self.key = ""
                self.photos.clear()
                self.notice = ""
                if self.remembered:
                    try:
                        self.keychain.forget()
                    except CredentialError:
                        self.notice = "Signed out for this session. The saved QRZ login could not be removed from Windows Credential Manager."
                    else:
                        self.remembered = False
                return self.status()
            if action == "connect":
                return self.connect(payload)
            if action == "lookup":
                return self.lookup(payload.get("call"))
            raise QrzError("Unknown QRZ action.")

    def photo(self, token):
        with self.lock:
            url = self.photos.get(token)
        return fetch_image(url) if url else None

    def photo_path(self, url):
        if not url:
            return ""
        token = token_urlsafe(18)
        self.photos[token] = url
        if len(self.photos) > 32:
            self.photos.popitem(last=False)
        return "/api/qrz/photo/" + token

    def status(self):
        result = {"connected": bool(self.key)}
        if self.key:
            result["limited"] = self.limited
        if self.remembered:
            result["remembered"] = True
        if self.notice:
            result["notice"] = self.notice
        return result

    def restore(self):
        self.notice = ""
        try:
            login = self.keychain.load()
        except CredentialError:
            self.notice = "The saved QRZ login could not be read from Windows Credential Manager."
            return
        if login:
            self.remembered = True
            try:
                self.sign_in(*login)
            except (OSError, QrzError):
                self.notice = "Could not sign in with the saved QRZ login. Check your connection or sign in again."

    def connect(self, payload):
        user = payload.get("username")
        password = payload.get("password")
        if (not isinstance(user, str) or not user.strip() or len(user) > 80
                or not isinstance(password, str) or not password or len(password) > 256):
            raise QrzError("Enter your QRZ.com username and password.")
        user = user.strip()
        self.sign_in(user, password)
        self.restore_checked = True
        self.notice = ""
        try:
            if payload.get("remember") is True:
                self.keychain.save(user, password)
                self.remembered = True
            elif self.remembered:
                self.keychain.forget()
                self.remembered = False
        except CredentialError:
            self.notice = "Connected for this session. The QRZ login in Windows Credential Manager could not be updated."
        return self.status()

    def sign_in(self, user, password):
        root = request_xml({"username": user, "password": password,
                            "agent": "SM6YEC RadioDesk 2.1"})
        key = root.findtext("Session/Key", "").strip()
        if not key:
            if "subscription" in root.findtext("Session/Error", "").lower():
                raise QrzError("Check that your QRZ.com account has XML Data access.")
            raise QrzError("QRZ.com sign-in failed. Check your username and password.")
        self.key = key
        self.limited = root.findtext("Session/SubExp") == "non-subscriber"

    def lookup(self, call):
        if not isinstance(call, str) or len(call) > 24:
            raise QrzError("Enter a valid callsign.")
        call = call.strip().upper()
        if not CALLSIGN.fullmatch(call):
            raise QrzError("Enter a valid callsign.")
        if not self.key:
            return self.status()
        root = request_xml({"s": self.key, "callsign": call})
        self.key = root.findtext("Session/Key", "").strip()
        error = root.findtext("Session/Error", "").lower()
        if not self.key and self.remembered and not self.notice and any(
            term in error for term in ("session", "key", "timeout", "expired")
        ):
            self.restore()
            if self.key:
                root = request_xml({"s": self.key, "callsign": call})
                self.key = root.findtext("Session/Key", "").strip()
                error = root.findtext("Session/Error", "").lower()
        if "not found" in error or "unknown callsign" in error:
            return {**self.status(), "found": False}
        if not self.key:
            return self.status()
        station = root.find("Callsign")
        if station is None:
            if "subscription" in error or "subscription" in root.findtext("Session/Message", "").lower():
                raise QrzError("This lookup requires QRZ XML Data access.")
            raise QrzError("QRZ.com could not complete this callsign lookup.")
        profile_call = station.findtext("call", "").strip().upper()
        grid = station.findtext("grid", "").strip().upper()
        return {
            "connected": True, "found": True,
            "call": profile_call if len(profile_call) <= 24 and CALLSIGN.fullmatch(profile_call) else call,
            "image": self.photo_path(profile_image((station.findtext("image") or station.findtext("Image") or "").strip())),
            "name": " ".join(filter(None, (station.findtext(tag, "").strip() for tag in ("fname", "name"))))[:60],
            "qth": station.findtext("addr2", "").strip()[:100],
            "country": station.findtext("country", "").strip()[:100],
            "grid": grid if re.fullmatch(r"[A-R]{2}[0-9]{2}(?:[A-X]{2}(?:[0-9]{2})?)?", grid) else "",
            "limited": self.limited or "subscription" in root.findtext("Session/Message", "").lower(),
        }
