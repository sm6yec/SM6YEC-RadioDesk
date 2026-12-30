"""Set an award reference in a uniquely identified MacLoggerDX DX field."""

import ctypes as C
import subprocess
import time

_prompted = False
FIELD_HELP = {
    "SOTA": "Enter SOTA code and press return to look up grid square",
    "WWFF": "WWFF",
}


class Accessibility:
    def __init__(self):
        ax = C.CDLL("/System/Library/Frameworks/ApplicationServices.framework/ApplicationServices")
        cf = C.CDLL("/System/Library/Frameworks/CoreFoundation.framework/CoreFoundation")
        ptr, integer, index = C.c_void_p, C.c_int, C.c_long
        self.trusted = self._bind(ax.AXIsProcessTrusted, C.c_bool)
        self.trusted_with_options = self._bind(ax.AXIsProcessTrustedWithOptions, C.c_bool, ptr)
        self.prompt_key = ptr.in_dll(ax, "kAXTrustedCheckOptionPrompt")
        self.true_value = ptr.in_dll(cf, "kCFBooleanTrue")
        self.make_dict = self._bind(cf.CFDictionaryCreateMutable, ptr, ptr, index, ptr, ptr)
        self.dict_set = self._bind(cf.CFDictionarySetValue, None, ptr, ptr, ptr)
        self.application = self._bind(ax.AXUIElementCreateApplication, ptr, integer)
        self.timeout = self._bind(ax.AXUIElementSetMessagingTimeout, integer, ptr, C.c_float)
        self.copy_value = self._bind(ax.AXUIElementCopyAttributeValue, integer, ptr, ptr, C.POINTER(ptr))
        self.set_value = self._bind(ax.AXUIElementSetAttributeValue, integer, ptr, ptr, ptr)
        self.release = self._bind(cf.CFRelease, None, ptr)
        self.make_string = self._bind(cf.CFStringCreateWithCString, ptr, ptr, C.c_char_p, C.c_uint32)
        self.get_string = self._bind(cf.CFStringGetCString, C.c_bool, ptr, ptr, index, C.c_uint32)
        self.type_id = self._bind(cf.CFGetTypeID, C.c_ulong, ptr)
        self.string_type = self._bind(cf.CFStringGetTypeID, C.c_ulong)()
        self.array_type = self._bind(cf.CFArrayGetTypeID, C.c_ulong)()
        self.array_count = self._bind(cf.CFArrayGetCount, index, ptr)
        self.array_value = self._bind(cf.CFArrayGetValueAtIndex, ptr, ptr, index)
        self.owned = []
        self.strings = {}

    @staticmethod
    def _bind(function, result, *arguments):
        function.restype = result
        function.argtypes = arguments
        return function

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        for value in reversed(self.owned):
            self.release(value)

    def request_permission(self):
        options = self.make_dict(None, 1, None, None)
        if options:
            self.owned.append(options)
            self.dict_set(options, self.prompt_key, self.true_value)
            self.trusted_with_options(options)

    def string(self, text):
        if text not in self.strings:
            value = self.make_string(None, text.encode("utf-8"), 0x08000100)
            if not value:
                raise ValueError("Could not create accessibility string")
            self.owned.append(value)
            self.strings[text] = value
        return self.strings[text]

    def attribute(self, element, name):
        value = C.c_void_p()
        if self.copy_value(element, self.string(name), C.byref(value)) == 0 and value.value:
            self.owned.append(value.value)
            return value.value
        return None

    def text(self, element, name):
        value = self.attribute(element, name)
        if value and self.type_id(value) == self.string_type:
            buffer = C.create_string_buffer(4096)
            if self.get_string(value, buffer, len(buffer), 0x08000100):
                return buffer.value.decode("utf-8")
        return ""

    def children(self, element):
        value = self.attribute(element, "AXChildren")
        if value and self.type_id(value) == self.array_type:
            return [self.array_value(value, i) for i in range(self.array_count(value))]
        return []

    def field(self, window, help_text):
        pending, matches = [window], []
        deadline = time.monotonic() + 3
        while pending and time.monotonic() < deadline:
            element = pending.pop()
            role = self.text(element, "AXRole")
            if role == "AXTextField" and self.text(element, "AXHelp").strip() == help_text:
                matches.append(element)
            if role not in {"AXTable", "AXOutline", "AXList", "AXMenu", "AXWebArea", "AXTextField"}:
                pending.extend(self.children(element))
        if not pending and len(matches) == 1:
            return matches[0]
        return None


def set_reference(program, reference):
    """Return an error message if the visible field could not be updated."""
    global _prompted
    try:
        with Accessibility() as ax:
            if not ax.trusted():
                if not _prompted:
                    _prompted = True
                    ax.request_permission()
                return "Allow Accessibility access in macOS to fill the MacLoggerDX reference field."
            process = subprocess.run(
                ["/usr/bin/pgrep", "-x", "MacLoggerDX"],
                capture_output=True, text=True, timeout=2,
            )
            pids = process.stdout.split()
            if len(pids) != 1:
                return "Open the MacLoggerDX DX panel and try again."
            app = ax.application(int(pids[0]))
            if not app:
                return "Could not open the MacLoggerDX accessibility interface."
            ax.owned.append(app)
            ax.timeout(app, 0.75)
            window = ax.attribute(app, "AXMainWindow")
            target = ax.field(window, FIELD_HELP[program]) if window else None
            if not target:
                return f"Could not identify the {program} field. Open the MacLoggerDX DX panel."
            if ax.set_value(target, ax.string("AXValue"), ax.string(reference)) != 0:
                return f"MacLoggerDX did not accept the {program} reference."
            if ax.text(target, "AXValue") != reference:
                return f"Could not verify the {program} reference in MacLoggerDX."
        return None
    except (OSError, ValueError, subprocess.SubprocessError):
        return f"Could not fill the {program} field in MacLoggerDX."
