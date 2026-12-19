from __future__ import annotations

import ctypes
from ctypes import wintypes

user32 = ctypes.windll.user32

GWL_EXSTYLE = -20
WS_EX_LAYERED = 0x00080000
WS_EX_TRANSPARENT = 0x00000020
WS_EX_TOOLWINDOW = 0x00000080
WS_EX_NOACTIVATE = 0x08000000

WDA_NONE = 0x00000000
WDA_EXCLUDEFROMCAPTURE = 0x00000011

WM_HOTKEY = 0x0312
MOD_ALT = 0x0001
MOD_CONTROL = 0x0002
MOD_SHIFT = 0x0004
MOD_WIN = 0x0008
MOD_NOREPEAT = 0x4000

# Standard Windows virtual key codes for common overlay hotkeys
VK_MAP: dict[str, int] = {
    **{f"F{i}": 0x6F + i for i in range(1, 13)},
    **{chr(c): c for c in range(ord("A"), ord("Z") + 1)},
    **{str(d): ord(str(d)) for d in range(10)},
    "ESC": 0x1B,
    "ESCAPE": 0x1B,
    "SPACE": 0x20,
    "TAB": 0x09,
    "INSERT": 0x2D,
    "DELETE": 0x2E,
    "HOME": 0x24,
    "END": 0x23,
    "PAGEUP": 0x21,
    "PAGEDOWN": 0x22,
    "`": 0xC0,
    "TILDE": 0xC0,
}

# Safe 64-bit SetWindowLongPtrW / GetWindowLongPtrW
if ctypes.sizeof(ctypes.c_void_p) == 8:
    GetWindowLongPtr = user32.GetWindowLongPtrW
    SetWindowLongPtr = user32.SetWindowLongPtrW
    GetWindowLongPtr.restype = ctypes.c_longlong
    GetWindowLongPtr.argtypes = [wintypes.HWND, ctypes.c_int]
    SetWindowLongPtr.restype = ctypes.c_longlong
    SetWindowLongPtr.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_longlong]
else:
    GetWindowLongPtr = user32.GetWindowLongW
    SetWindowLongPtr = user32.SetWindowLongW
    GetWindowLongPtr.restype = ctypes.c_long
    GetWindowLongPtr.argtypes = [wintypes.HWND, ctypes.c_int]
    SetWindowLongPtr.restype = ctypes.c_long
    SetWindowLongPtr.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_long]

user32.SetWindowDisplayAffinity.argtypes = [wintypes.HWND, wintypes.DWORD]
user32.SetWindowDisplayAffinity.restype = wintypes.BOOL
user32.RegisterHotKey.argtypes = [wintypes.HWND, ctypes.c_int, wintypes.UINT, wintypes.UINT]
user32.RegisterHotKey.restype = wintypes.BOOL
user32.UnregisterHotKey.argtypes = [wintypes.HWND, ctypes.c_int]
user32.UnregisterHotKey.restype = wintypes.BOOL


def make_window_click_through(hwnd: int) -> None:
    """Apply click-through, non-activating Win32 extended styles to an overlay HWND."""
    if not hwnd:
        return
    ex_style = GetWindowLongPtr(hwnd, GWL_EXSTYLE)
    ex_style |= WS_EX_LAYERED | WS_EX_TRANSPARENT | WS_EX_NOACTIVATE | WS_EX_TOOLWINDOW
    SetWindowLongPtr(hwnd, GWL_EXSTYLE, ex_style)


def set_exclude_from_capture(hwnd: int, exclude: bool = True) -> bool:
    """Exclude our own overlay/HUD from Windows screen capture (zero-flicker live OCR)."""
    if not hwnd:
        return False
    flag = WDA_EXCLUDEFROMCAPTURE if exclude else WDA_NONE
    return bool(user32.SetWindowDisplayAffinity(hwnd, flag))


def parse_hotkey(spec: str) -> tuple[int, int] | None:
    """Parse a hotkey string like 'F8', 'Alt+T', 'Ctrl+Shift+F9' into (mods, vk)."""
    if not spec or not spec.strip():
        return None
    parts = [p.strip().upper() for p in spec.replace(" ", "").split("+") if p.strip()]
    if not parts:
        return None
    mods = MOD_NOREPEAT
    vk = 0
    for part in parts:
        if part in {"CTRL", "CONTROL"}:
            mods |= MOD_CONTROL
        elif part == "ALT":
            mods |= MOD_ALT
        elif part == "SHIFT":
            mods |= MOD_SHIFT
        elif part in {"WIN", "SUPER"}:
            mods |= MOD_WIN
        elif part in VK_MAP:
            vk = VK_MAP[part]
        else:
            return None
    if vk == 0:
        return None
    return mods, vk


def register_global_hotkey(hwnd: int, hotkey_id: int, spec: str) -> bool:
    """Register an ACE-safe standard Windows hotkey (uses RegisterHotKey, no hooks)."""
    parsed = parse_hotkey(spec)
    if parsed is None:
        return False
    mods, vk = parsed
    return bool(user32.RegisterHotKey(hwnd, hotkey_id, mods, vk))


def unregister_global_hotkey(hwnd: int, hotkey_id: int) -> None:
    try:
        user32.UnregisterHotKey(hwnd, hotkey_id)
    except Exception:
        pass
