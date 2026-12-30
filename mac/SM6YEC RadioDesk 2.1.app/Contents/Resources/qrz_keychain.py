"""Store the local Spotter QRZ login in the macOS login Keychain."""

import ctypes as C
import json
import sys


SERVICE = b"se.sm6yec.spotter.qrz"
ACCOUNT = b"qrz.com"
NOT_FOUND = -25300


class KeychainError(Exception):
    pass


def _check(status):
    if status != 0:
        raise KeychainError(f"macOS Keychain error ({status}).")


class QrzKeychain:
    def _framework(self):
        if sys.platform != "darwin":
            raise KeychainError("Saving a QRZ login requires macOS.")
        try:
            security = C.CDLL("/System/Library/Frameworks/Security.framework/Security")
            core = C.CDLL("/System/Library/Frameworks/CoreFoundation.framework/CoreFoundation")
        except OSError as error:
            raise KeychainError("The macOS Keychain is unavailable.") from error
        pointer, size = C.c_void_p, C.c_uint32
        fields = [pointer, size, C.c_char_p, size, C.c_char_p]
        security.SecKeychainFindGenericPassword.argtypes = fields + [C.POINTER(size), C.POINTER(pointer), C.POINTER(pointer)]
        security.SecKeychainAddGenericPassword.argtypes = fields + [size, C.c_char_p, C.POINTER(pointer)]
        security.SecKeychainItemFreeContent.argtypes = [pointer, pointer]
        security.SecKeychainItemModifyAttributesAndData.argtypes = [pointer, pointer, size, C.c_char_p]
        security.SecKeychainItemDelete.argtypes = [pointer]
        core.CFRelease.argtypes = [pointer]
        core.CFRelease.restype = None
        return security, core

    @staticmethod
    def _find(security, length=None, data=None, item=None):
        return security.SecKeychainFindGenericPassword(
            None, len(SERVICE), SERVICE, len(ACCOUNT), ACCOUNT, length, data, item,
        )

    def load(self):
        if sys.platform != "darwin":
            return None
        security, _ = self._framework()
        length, data = C.c_uint32(), C.c_void_p()
        status = self._find(security, C.byref(length), C.byref(data))
        if status == NOT_FOUND:
            return None
        _check(status)
        try:
            record = json.loads(C.string_at(data, length.value))
            if not isinstance(record, list) or len(record) != 2:
                raise ValueError
            user, password = record
            if not all(isinstance(value, str) and value for value in (user, password)):
                raise ValueError
            return user, password
        except (ValueError, TypeError) as error:
            raise KeychainError("The saved QRZ login could not be read.") from error
        finally:
            if data:
                security.SecKeychainItemFreeContent(None, data)

    def save(self, user, password):
        security, core = self._framework()
        data = json.dumps([user, password]).encode("utf-8")
        item = C.c_void_p()
        status = self._find(security, item=C.byref(item))
        if status == NOT_FOUND:
            _check(security.SecKeychainAddGenericPassword(
                None, len(SERVICE), SERVICE, len(ACCOUNT), ACCOUNT, len(data), data, None,
            ))
        else:
            _check(status)
            try:
                _check(security.SecKeychainItemModifyAttributesAndData(item, None, len(data), data))
            finally:
                core.CFRelease(item)

    def forget(self):
        security, core = self._framework()
        item = C.c_void_p()
        status = self._find(security, item=C.byref(item))
        if status == NOT_FOUND:
            return
        _check(status)
        try:
            _check(security.SecKeychainItemDelete(item))
        finally:
            core.CFRelease(item)
