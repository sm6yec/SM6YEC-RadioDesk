"""Prefill an activity reference in the visible Log4OM Awards panel on Windows."""

from base64 import b64encode
import ctypes
from ctypes import wintypes
from ntpath import basename
import os
from pathlib import Path
import re
import subprocess
import sys
import time

WM_GETTEXT = 0x000D
WM_GETTEXTLENGTH = 0x000E
WM_SETTEXT = 0x000C
WM_COMMAND = 0x0111
EM_GETLIMITTEXT = 0x00D5
BM_CLICK = 0x00F5
LB_SETCURSEL = 0x0186
LB_GETCURSEL = 0x0188
LB_GETTEXT = 0x0189
LB_GETTEXTLEN = 0x018A
LB_FINDSTRING = 0x018F
LB_FINDSTRINGEXACT = 0x01A2
CB_GETCURSEL = 0x0147
CB_SETCURSEL = 0x014E
CB_FINDSTRINGEXACT = 0x0158
SELECTION_CHANGED = 1
EN_CHANGE = 0x0300
GWL_STYLE = -16
ES_MULTILINE = 0x0004
ES_READONLY = 0x0800
AWARD_REFERENCES = {
    "POTA": r"[A-Z]{1,3}-[0-9]{4,6}",
    "WWFF": r"[A-Z0-9]{1,8}-[0-9]{4,8}",
    "SOTA": r"[A-Z0-9]{1,8}/[A-Z0-9]{1,8}-[0-9]{3,8}",
}
PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
LOG4OM_NAME = re.compile(r"\bLog[ _-]*4[ _-]*OM", re.I)


class WindowUnavailable(Exception):
    pass


class Log4OMWindows:
    def __init__(self):
        window = ctypes.WinDLL("user32", use_last_error=True)
        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        callback = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
        self.callback = callback
        for name, result, args in (
            ("EnumWindows", wintypes.BOOL, (callback, wintypes.LPARAM)),
            ("EnumChildWindows", wintypes.BOOL, (wintypes.HWND, callback, wintypes.LPARAM)),
            ("GetWindowThreadProcessId", wintypes.DWORD, (wintypes.HWND, ctypes.POINTER(wintypes.DWORD))),
            ("IsIconic", wintypes.BOOL, (wintypes.HWND,)),
            ("GetParent", wintypes.HWND, (wintypes.HWND,)),
            ("GetClassNameW", ctypes.c_int, (wintypes.HWND, wintypes.LPWSTR, ctypes.c_int)),
            ("GetWindowTextW", ctypes.c_int, (wintypes.HWND, wintypes.LPWSTR, ctypes.c_int)),
            ("GetWindowRect", wintypes.BOOL, (wintypes.HWND, ctypes.POINTER(wintypes.RECT))),
            ("GetWindowLongW", wintypes.LONG, (wintypes.HWND, ctypes.c_int)),
            ("GetDlgCtrlID", ctypes.c_int, (wintypes.HWND,)),
            ("IsWindowVisible", wintypes.BOOL, (wintypes.HWND,)),
            ("IsWindowEnabled", wintypes.BOOL, (wintypes.HWND,)),
            ("SendMessageTimeoutW", ctypes.c_ssize_t, (
                wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM,
                wintypes.UINT, wintypes.UINT, ctypes.POINTER(ctypes.c_ssize_t),
            )),
        ):
            function = getattr(window, name)
            function.restype = result
            function.argtypes = args
        kernel.OpenProcess.restype = wintypes.HANDLE
        kernel.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
        kernel.QueryFullProcessImageNameW.restype = wintypes.BOOL
        kernel.QueryFullProcessImageNameW.argtypes = (
            wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD),
        )
        kernel.CloseHandle.restype = wintypes.BOOL
        kernel.CloseHandle.argtypes = (wintypes.HANDLE,)
        self.window = window
        self.kernel = kernel

    def windows(self, parent=None, *, visible=True):
        handles = []

        @self.callback
        def collect(handle, _):
            if not visible or self.window.IsWindowVisible(handle):
                handles.append(handle)
            return True

        if parent is None:
            self.window.EnumWindows(collect, 0)
        else:
            self.window.EnumChildWindows(parent, collect, 0)
        return handles

    def window_title(self, handle):
        buffer = ctypes.create_unicode_buffer(512)
        self.window.GetWindowTextW(handle, buffer, len(buffer))
        return buffer.value

    def process_id(self, handle):
        pid = wintypes.DWORD()
        self.window.GetWindowThreadProcessId(handle, ctypes.byref(pid))
        return pid.value

    def executable(self, pid):
        handle = self.kernel.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
        if not handle:
            return ""
        try:
            buffer = ctypes.create_unicode_buffer(32768)
            length = wintypes.DWORD(len(buffer))
            if self.kernel.QueryFullProcessImageNameW(handle, 0, buffer, ctypes.byref(length)):
                return basename(buffer.value)
            return ""
        finally:
            self.kernel.CloseHandle(handle)

    def kind(self, handle):
        buffer = ctypes.create_unicode_buffer(256)
        self.window.GetClassNameW(handle, buffer, len(buffer))
        return buffer.value.removeprefix("WindowsForms10.").split(".", 1)[0].upper()

    def rect(self, handle):
        bounds = wintypes.RECT()
        if not self.window.GetWindowRect(handle, ctypes.byref(bounds)):
            raise WindowUnavailable()
        return bounds

    def send(self, handle, message, wparam=0, lparam=0):
        result = ctypes.c_ssize_t()
        if not self.window.SendMessageTimeoutW(handle, message, wparam, lparam, 2, 200, ctypes.byref(result)):
            raise WindowUnavailable()
        return result.value

    def text(self, handle):
        buffer = ctypes.create_unicode_buffer(8192)
        self.send(handle, WM_GETTEXT, len(buffer), ctypes.addressof(buffer))
        return buffer.value

    def set_text(self, handle, text):
        buffer = ctypes.create_unicode_buffer(text)
        self.send(handle, WM_SETTEXT, 0, ctypes.addressof(buffer))

    def find_item(self, handle, message, value, *, after=-1):
        buffer = ctypes.create_unicode_buffer(value)
        return self.send(handle, message, ctypes.c_size_t(after).value, ctypes.addressof(buffer))

    def list_item_text(self, handle, index):
        length = self.send(handle, LB_GETTEXTLEN, index)
        if not 0 < length <= 8192:
            return ""
        buffer = ctypes.create_unicode_buffer(8193)
        if self.send(handle, LB_GETTEXT, index, ctypes.addressof(buffer)) < 0:
            return ""
        return buffer.value

    def notify(self, parent, handle, code):
        control_id = self.window.GetDlgCtrlID(handle) & 0xffff
        self.send(parent, WM_COMMAND, (code << 16) | control_id, handle)

    def select_item(self, handle, current, select, index, *, refresh=False):
        parent = self.window.GetParent(handle)
        if not parent:
            raise WindowUnavailable()
        changed = self.send(handle, current) != index
        if changed and self.send(handle, select, index) != index:
            raise WindowUnavailable()
        if changed or refresh:
            # Setting the native selection does not send the control's change event.
            self.notify(parent, handle, SELECTION_CHANGED)


def log4om_windows(ui):
    candidates = [(handle, ui.process_id(handle)) for handle in ui.windows()
                  if ui.kind(handle) == "WINDOW" and not ui.window.IsIconic(handle)]
    process_ids = {pid for _, pid in candidates if pid}
    named = {pid for pid in process_ids if LOG4OM_NAME.match(ui.executable(pid))}
    named.update(pid for handle, pid in candidates if pid and LOG4OM_NAME.search(ui.window_title(handle)))
    return [handle for handle, pid in candidates if pid in named]


def find_award_menus(ui, roots, program):
    matches = []
    for root in roots:
        handles = ui.windows(root)
        for combo in handles:
            if ui.kind(combo) != "COMBOBOX" or not ui.window.IsWindowEnabled(combo):
                continue
            try:
                award_index = ui.find_item(combo, CB_FINDSTRINGEXACT, program)
            except WindowUnavailable:
                continue
            parent = ui.window.GetParent(combo)
            if award_index >= 0 and parent in handles:
                matches.append((root, parent, combo, award_index))
    return matches


def find_accessible_award_menus(ui, roots, program):
    system = Path(os.environ.get("SystemRoot", r"C:\Windows"))
    powershell = system / "System32/WindowsPowerShell/v1.0/powershell.exe"
    discovery = Path(__file__).with_name("find_log4om_awards.ps1").read_text(encoding="utf-8")
    handles = ",".join(str(handle) for handle in roots)
    command = b64encode(f"$rootHandles = @({handles})\n$program = '{program}'\n{discovery}".encode("utf-16-le")).decode("ascii")
    try:
        result = subprocess.run(
            [str(powershell), "-NoProfile", "-NonInteractive", "-EncodedCommand", command],
            capture_output=True, text=True, timeout=12, check=True, creationflags=subprocess.CREATE_NO_WINDOW,
        )
    except (OSError, subprocess.SubprocessError):
        return []

    processes = {ui.process_id(root) for root in roots}
    matches = {}
    for line in result.stdout.splitlines():
        if not re.fullmatch(r"\d+ \d+ \d+", line.strip()):
            continue
        root, combo, index = map(int, line.split())
        pid = ui.process_id(root)
        if (ui.kind(combo) == "COMBOBOX" and pid in processes and ui.process_id(combo) == pid
                and ui.window.IsWindowVisible(combo) and ui.window.IsWindowEnabled(combo)):
            parent = ui.window.GetParent(combo)
            if parent and ui.process_id(parent) == pid:
                matches[combo] = (root, parent, combo, index)
    return list(matches.values())


def find_reference_search(ui, group, combo):
    award = ui.rect(combo)
    height = award.bottom - award.top
    candidates = []
    for handle in ui.windows(group):
        if ui.kind(handle) != "EDIT" or not ui.window.IsWindowEnabled(handle):
            continue
        bounds = ui.rect(handle)
        if (bounds.left >= award.right - height // 4
                and award.top <= bounds.top <= award.bottom + height
                and bounds.right - bounds.left >= height * 2):
            candidates.append(handle)
    return candidates[0] if len(candidates) == 1 else None


def find_reference_index_with_description(ui, handle, reference):
    # Some lists include a description after the identifier. A longer
    # identifier sharing the same prefix must never match.
    pattern = re.compile(re.escape(reference) + r"(?=\s|[:(]|$)", re.I)
    seen = set()
    exact = -1
    after = -1
    for _ in range(32):
        index = ui.find_item(handle, LB_FINDSTRING, reference, after=after)
        if index < 0 or index in seen:
            return exact
        seen.add(index)
        after = index
        if pattern.match(ui.list_item_text(handle, index).strip()):
            if exact >= 0:
                return -1
            exact = index
    return -1


def find_reference_result(ui, group, combo, reference, search=None):
    anchor = ui.rect(search if search is not None else combo)
    matches = []
    for handle in ui.windows(group):
        if ui.kind(handle) != "LISTBOX":
            continue
        bounds = ui.rect(handle)
        if bounds.top < anchor.bottom - 2:
            continue
        if search is None:
            if bounds.left < anchor.right - 2:
                continue
        elif bounds.right <= anchor.left or bounds.left >= anchor.right:
            continue
        index = ui.find_item(handle, LB_FINDSTRINGEXACT, reference)
        if index < 0:
            index = find_reference_index_with_description(ui, handle, reference)
        if index >= 0:
            matches.append((handle, index))
    return matches[0] if len(matches) == 1 else None


def find_add_button(ui, group, references, reference):
    children = ui.windows(group)
    label_pattern = re.compile(re.escape(reference) + r"(?=\s|:|$)", re.I)
    labels = [handle for handle in children if ui.kind(handle) == "STATIC"
              and label_pattern.match(ui.text(handle).strip())]
    if len(labels) != 1:
        return None
    label = ui.rect(labels[0])
    refs = ui.rect(references)
    parent = ui.window.GetParent(labels[0])
    matches = []
    for handle in children:
        if (ui.kind(handle) != "BUTTON" or ui.window.GetParent(handle) != parent
                or not ui.window.IsWindowEnabled(handle)):
            continue
        bounds = ui.rect(handle)
        width = bounds.right - bounds.left
        height = bounds.bottom - bounds.top
        if (width > 0 and height > 0 and 0.65 <= width / height <= 1.55
                and label.left < bounds.left and 0 <= refs.left - bounds.right <= width * 2
                and 0 <= bounds.left - label.right <= width
                and bounds.top < label.bottom and label.top < bounds.bottom):
            matches.append(handle)
    return matches[0] if len(matches) == 1 else None


def wait_for_value(read, timeout=0.8):
    deadline = time.monotonic() + timeout
    while True:
        try:
            value = read()
        except WindowUnavailable:
            value = None
        if value is not None or time.monotonic() >= deadline:
            return value
        time.sleep(0.05)


def prefill_award(callsign, program, reference):
    """Report whether the award was added, or the stage that stopped the attempt."""
    reference = reference.strip().upper()
    pattern = AWARD_REFERENCES.get(program)
    if sys.platform != "win32" or not pattern or not re.fullmatch(pattern, reference):
        return "copy"

    clicked = False
    stage = "window"
    try:
        ui = Log4OMWindows()
        roots = log4om_windows(ui)
        if not roots:
            return stage
        stage = "accessiblemenu"
        matches = find_award_menus(ui, roots, program)
        if not matches:
            matches = find_accessible_award_menus(ui, roots, program)
        if len(matches) > 1:
            return "multiple"
        if not matches:
            return stage
        root, group, combo, award_index = matches[0]
        group_handles = set(ui.windows(group))
        edits = [handle for handle in ui.windows(root)
                 if ui.kind(handle) == "EDIT" and handle not in group_handles]

        def callsign_field():
            matches = [handle for handle in edits if ui.text(handle).strip().upper() == callsign.upper()]
            return matches[0] if len(matches) == 1 else None

        stage = "callsign"
        call = wait_for_value(callsign_field)
        if call is None:
            return stage

        def is_added():
            award = f"{program}@{reference}"
            text_controls = {"STATIC", "EDIT", "WINDOW", "RICHEDIT", "RICHEDIT50W"}
            return any(award in ui.text(handle).upper().splitlines()
                       for handle in ui.windows(group) if ui.kind(handle) in text_controls)

        if is_added():
            return "added"

        stage = "program"
        ui.select_item(combo, CB_GETCURSEL, CB_SETCURSEL, award_index, refresh=True)
        def expected_award():
            return True if ui.send(combo, CB_GETCURSEL) == award_index else None

        if wait_for_value(expected_award) is None:
            return stage

        search = None

        def result():
            return find_reference_result(ui, group, combo, reference, search)

        # WWFF and SOTA can already have the exact entry in the list.
        # For POTA, keep the proven search-first flow.
        stage = "reference"
        match = wait_for_value(result, timeout=0.25) if program != "POTA" else None
        if match is None:
            stage = "search"
            search = wait_for_value(lambda: find_reference_search(ui, group, combo))
            if search is None or ui.text(call).strip().upper() != callsign.upper():
                return stage
            if ui.text(search).strip().upper() != reference:
                ui.set_text(search, reference)
            if ui.text(search).strip().upper() != reference:
                return stage
            stage = "reference"
            match = wait_for_value(result, timeout=1.5)
            if match is None:
                parent = ui.window.GetParent(search)
                if (parent and ui.text(search).strip().upper() == reference
                        and ui.text(call).strip().upper() == callsign.upper()
                        and ui.send(combo, CB_GETCURSEL) == award_index):
                    ui.notify(parent, search, EN_CHANGE)
                    match = wait_for_value(result, timeout=1.5)
            if match is None:
                return stage
        references, index = match

        stage = "button"
        ui.select_item(references, LB_GETCURSEL, LB_SETCURSEL, index, refresh=True)
        plus = wait_for_value(lambda: find_add_button(ui, group, references, reference), timeout=1.25)
        if (plus is None
                or not ui.window.IsWindowVisible(plus) or not ui.window.IsWindowEnabled(plus)
                or ui.send(references, LB_GETCURSEL) != index
                or result() != (references, index)
                or ui.send(combo, CB_GETCURSEL) != award_index
                or ui.text(call).strip().upper() != callsign.upper()):
            return stage

        if is_added():
            return "added"
        clicked = True
        ui.send(plus, BM_CLICK)
        if wait_for_value(lambda: True if is_added() else None, timeout=1.2):
            return "added"
    except (OSError, WindowUnavailable):
        pass
    return "check" if clicked else stage


def find_note_field(ui, handles):
    labels = [ui.rect(handle) for handle in handles if ui.kind(handle) == "STATIC"
              and ui.text(handle).strip().rstrip(":").lower() in {"note", "notes"}]
    matches = []
    for handle in handles:
        kind = ui.kind(handle)
        if kind != "EDIT" and not kind.startswith("RICHEDIT"):
            continue
        style = ui.window.GetWindowLongW(handle, GWL_STYLE)
        if not style & ES_MULTILINE or style & ES_READONLY or not ui.window.IsWindowEnabled(handle):
            continue
        bounds = ui.rect(handle)
        for label in labels:
            height = label.bottom - label.top
            if (height > 0 and 0 <= bounds.left - label.right <= height * 2
                    and bounds.top < label.bottom and label.top < bounds.bottom):
                matches.append(handle)
    return matches[0] if len(set(matches)) == 1 else None


def prefill_note(callsign, site_name):
    """Append one site-name line to the Note field of the open QSO."""
    name = " ".join(site_name.split())
    if sys.platform != "win32" or not name or len(name) > 500 or "\0" in name:
        return None
    try:
        ui = Log4OMWindows()
        matches = []
        for root in log4om_windows(ui):
            handles = ui.windows(root)
            calls = [handle for handle in handles if ui.kind(handle) == "EDIT"
                     and ui.text(handle).strip().upper() == callsign.upper()]
            if len(calls) == 1:
                note = find_note_field(ui, handles)
                if note is not None and note != calls[0]:
                    matches.append((calls[0], note))
        if len(matches) != 1:
            return "unavailable"
        call, note = matches[0]
        if ui.send(note, WM_GETTEXTLENGTH) >= 8191:
            return "unavailable"
        current = ui.text(note)
        if any(line.strip().casefold() == name.casefold() for line in current.splitlines()):
            return "present"

        separator = "" if not current or current.endswith("\n") else "\r\n"
        updated = current + separator + name
        size = len(updated.encode("utf-16-le")) // 2
        limit = ui.send(note, EM_GETLIMITTEXT)
        if (size >= 8191 or (limit > 0 and size > limit)
                or ui.text(call).strip().upper() != callsign.upper()
                or ui.text(note) != current or not ui.window.IsWindowVisible(note)):
            return "unavailable"
        ui.set_text(note, updated)
        if ui.text(note).splitlines() == updated.splitlines():
            return "added"
    except (OSError, WindowUnavailable):
        pass
    return "unavailable"
