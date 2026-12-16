"""Screen-reader names and roles for Tk widgets on Windows.

Tk 9.0 draws its own buttons and labels, so Windows screen readers (Narrator, NVDA, JAWS) see them
as unnamed panes. Microsoft's Dynamic Annotation API (IAccPropServices) lets an app attach a name
and role to any window handle without changing how it is drawn, so screen readers announce
"Open, button", "Page number, editable text", and so on.
"""

import ctypes
import sys
from ctypes import wintypes as wt

ROLE_DOCUMENT, ROLE_STATICTEXT, ROLE_TEXT, ROLE_PUSHBUTTON = 0x0F, 0x29, 0x2A, 0x2B
_OBJID_CLIENT, _CHILDID_SELF, _VT_I4 = 0xFFFFFFFC, 0, 3


class GUID(ctypes.Structure):
    _fields_ = [("d1", ctypes.c_uint32), ("d2", ctypes.c_uint16), ("d3", ctypes.c_uint16), ("d4", ctypes.c_ubyte * 8)]

    @classmethod
    def parse(cls, s):
        import uuid
        u = uuid.UUID(s)
        return cls(u.time_low, u.time_mid, u.time_hi_version, (ctypes.c_ubyte * 8)(*u.bytes[8:]))


class VARIANT(ctypes.Structure):
    _fields_ = [("vt", ctypes.c_ushort), ("r1", ctypes.c_ushort), ("r2", ctypes.c_ushort), ("r3", ctypes.c_ushort),
                ("lVal", ctypes.c_long), ("pad", ctypes.c_byte * 12)]


_PROPID_ACC_NAME = GUID.parse("608d3df8-8128-4aa7-a428-f55e49267291")
_PROPID_ACC_ROLE = GUID.parse("cb905ff2-7bd1-4c05-b3c8-e6c241364d70")
_service = None


def _get_service():
    """Create the IAccPropServices COM object once (None if unavailable)."""
    global _service
    if _service is None:
        _service = False
        try:
            ole32 = ctypes.WinDLL("ole32")
            ole32.CoInitialize(None)
            obj = ctypes.c_void_p()
            clsid = GUID.parse("b5f8350b-0548-48b1-a6ee-88bd00b4a5e7")
            iid = GUID.parse("6e26e776-04f0-495d-80e4-3330352e3169")
            if ole32.CoCreateInstance(ctypes.byref(clsid), None, 1, ctypes.byref(iid), ctypes.byref(obj)) == 0:
                vtable = ctypes.cast(obj, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
                set_prop = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, wt.HWND, wt.DWORD, wt.DWORD,
                                              GUID, VARIANT)(vtable[6])        # SetHwndProp
                set_str = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, wt.HWND, wt.DWORD, wt.DWORD,
                                             GUID, wt.LPCWSTR)(vtable[7])      # SetHwndPropStr
                _service = (obj, set_prop, set_str)
        except Exception:
            _service = False
    return _service


def label(widget, name, role=None):
    """Give a Tk widget an accessible name (and optionally a role). Safe to call repeatedly."""
    if sys.platform != "win32":
        return
    hwnd = widget.winfo_id()
    # Standard Win32 controls (Tk's buttons are real BUTTON windows) take their accessible name from the
    # window text. Tk paints the visible text itself, so this changes nothing on screen.
    ctypes.windll.user32.SetWindowTextW(wt.HWND(hwnd), name)
    service = _get_service()
    if not service:
        return
    obj, set_prop, set_str = service
    set_str(obj, hwnd, _OBJID_CLIENT, _CHILDID_SELF, _PROPID_ACC_NAME, name)
    # Tk moves keyboard focus itself, so tell screen readers when this control gets it
    if not getattr(widget, "_a11y_focus_bound", False):
        widget.bind("<FocusIn>", lambda e: ctypes.windll.user32.NotifyWinEvent(
            0x8005, wt.HWND(hwnd), -4, 0), add="+")  # EVENT_OBJECT_FOCUS, OBJID_CLIENT, CHILDID_SELF
        widget._a11y_focus_bound = True
    if role is not None:
        v = VARIANT()
        v.vt, v.lVal = _VT_I4, role
        set_prop(obj, hwnd, _OBJID_CLIENT, _CHILDID_SELF, _PROPID_ACC_ROLE, v)
