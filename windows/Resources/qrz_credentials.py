"""Save the optional QRZ login in Windows Credential Manager."""

import ctypes as C
from ctypes import wintypes as W
import json
import sys


TARGET = "SM6YEC Spotter 2.0 / QRZ.com"
GENERIC = 1
LOCAL_MACHINE = 2
NOT_FOUND = 1168


class CredentialError(Exception):
    pass


class Credential(C.Structure):
    _fields_ = [
        ("Flags", W.DWORD), ("Type", W.DWORD), ("TargetName", W.LPWSTR),
        ("Comment", W.LPWSTR), ("LastWritten", W.FILETIME),
        ("CredentialBlobSize", W.DWORD), ("CredentialBlob", C.POINTER(C.c_ubyte)),
        ("Persist", W.DWORD), ("AttributeCount", W.DWORD), ("Attributes", C.c_void_p),
        ("TargetAlias", W.LPWSTR), ("UserName", W.LPWSTR),
    ]


CredentialPointer = C.POINTER(Credential)


def credential_api():
    if sys.platform != "win32":
        raise CredentialError("Windows Credential Manager is unavailable.")
    api = C.WinDLL("advapi32.dll", use_last_error=True)
    api.CredReadW.argtypes = [W.LPCWSTR, W.DWORD, W.DWORD, C.POINTER(CredentialPointer)]
    api.CredReadW.restype = W.BOOL
    api.CredWriteW.argtypes = [CredentialPointer, W.DWORD]
    api.CredWriteW.restype = W.BOOL
    api.CredDeleteW.argtypes = [W.LPCWSTR, W.DWORD, W.DWORD]
    api.CredDeleteW.restype = W.BOOL
    api.CredFree.argtypes = [C.c_void_p]
    api.CredFree.restype = None
    return api


class QrzCredentials:
    def load(self):
        if sys.platform != "win32":
            return None
        api = credential_api()
        result = CredentialPointer()
        if not api.CredReadW(TARGET, GENERIC, 0, C.byref(result)):
            if C.get_last_error() == NOT_FOUND:
                return None
            raise CredentialError("Could not read the saved QRZ login.")
        try:
            entry = result.contents
            values = json.loads(C.string_at(entry.CredentialBlob, entry.CredentialBlobSize).decode("utf-8"))
            if not isinstance(values, list) or len(values) != 2 or not all(isinstance(v, str) and v for v in values):
                raise ValueError
            return tuple(values)
        except (ValueError, TypeError):
            raise CredentialError("The saved QRZ login is invalid.") from None
        finally:
            api.CredFree(result)

    def save(self, user, password):
        api = credential_api()
        data = json.dumps([user, password], ensure_ascii=False).encode("utf-8")
        blob = (C.c_ubyte * len(data)).from_buffer_copy(data)
        entry = Credential(Type=GENERIC, TargetName=TARGET, UserName=user,
                           Persist=LOCAL_MACHINE, CredentialBlobSize=len(data), CredentialBlob=blob)
        if not api.CredWriteW(C.byref(entry), 0):
            raise CredentialError("Could not save the QRZ login.")

    def forget(self):
        api = credential_api()
        if not api.CredDeleteW(TARGET, GENERIC, 0) and C.get_last_error() != NOT_FOUND:
            raise CredentialError("Could not remove the saved QRZ login.")
