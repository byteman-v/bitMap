# Window control through the Windows API (ctypes, Windows only): global hotkey, show without taking focus,
# opacity, single-instance mutex, message boxes, clipboard text.
# Other programs' windows are only looked at: handle, title, rectangle and process file name (to find the
# game window and tell whose window is active). No game memory is read and no input is sent to the game.
import ctypes
import threading
import time
from ctypes import wintypes

SW_HIDE = 0
SW_SHOWNOACTIVATE = 4
HWND_TOPMOST = wintypes.HWND(-1)
SWP_NOSIZE = 0x0001
SWP_NOMOVE = 0x0002
SWP_NOACTIVATE = 0x0010
GWL_EXSTYLE = -20
WS_EX_LAYERED = 0x80000
LWA_ALPHA = 2
RDW_INVALIDATE, RDW_ERASE, RDW_ALLCHILDREN, RDW_FRAME = 0x0001, 0x0004, 0x0080, 0x0400
MOD_CONTROL = 0x0002
MOD_SHIFT = 0x0004
MOD_NOREPEAT = 0x4000
WM_HOTKEY = 0x0312
WM_QUIT = 0x0012
DEFAULT_MODS = MOD_CONTROL | MOD_SHIFT | MOD_NOREPEAT
DEFAULT_VK = 0x4D

_user32 = ctypes.WinDLL("user32", use_last_error=True)
_kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

_user32.FindWindowW.argtypes = [wintypes.LPCWSTR, wintypes.LPCWSTR]
_user32.FindWindowW.restype = wintypes.HWND
_user32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
_user32.ShowWindow.restype = wintypes.BOOL
_user32.SetWindowPos.argtypes = [
    wintypes.HWND,
    wintypes.HWND,
    ctypes.c_int,
    ctypes.c_int,
    ctypes.c_int,
    ctypes.c_int,
    wintypes.UINT,
]
_user32.SetWindowPos.restype = wintypes.BOOL
_user32.IsWindowVisible.argtypes = [wintypes.HWND]
_user32.IsWindowVisible.restype = wintypes.BOOL
_user32.GetForegroundWindow.argtypes = []
_user32.GetForegroundWindow.restype = wintypes.HWND
_user32.SetForegroundWindow.argtypes = [wintypes.HWND]
_user32.SetForegroundWindow.restype = wintypes.BOOL
_user32.SetLayeredWindowAttributes.argtypes = [wintypes.HWND, wintypes.COLORREF, ctypes.c_ubyte, wintypes.DWORD]
_user32.SetLayeredWindowAttributes.restype = wintypes.BOOL
_user32.RedrawWindow.argtypes = [wintypes.HWND, ctypes.c_void_p, wintypes.HRGN, wintypes.UINT]
_user32.RedrawWindow.restype = wintypes.BOOL
_user32.RegisterHotKey.argtypes = [wintypes.HWND, ctypes.c_int, wintypes.UINT, wintypes.UINT]
_user32.RegisterHotKey.restype = wintypes.BOOL
_user32.UnregisterHotKey.argtypes = [wintypes.HWND, ctypes.c_int]
_user32.UnregisterHotKey.restype = wintypes.BOOL
_user32.GetMessageW.argtypes = [ctypes.POINTER(wintypes.MSG), wintypes.HWND, wintypes.UINT, wintypes.UINT]
_user32.GetMessageW.restype = ctypes.c_int
_user32.PostThreadMessageW.argtypes = [wintypes.DWORD, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
_user32.PostThreadMessageW.restype = wintypes.BOOL
_user32.AllowSetForegroundWindow.argtypes = [wintypes.DWORD]
_user32.AllowSetForegroundWindow.restype = wintypes.BOOL
_user32.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
_user32.GetWindowRect.restype = wintypes.BOOL
try:
    _user32.GetDpiForWindow.argtypes = [wintypes.HWND]
    _user32.GetDpiForWindow.restype = wintypes.UINT
except AttributeError:
    pass
_user32.GetSystemMetrics.argtypes = [ctypes.c_int]
_user32.GetSystemMetrics.restype = ctypes.c_int
try:
    _user32.GetDpiForSystem.argtypes = []
    _user32.GetDpiForSystem.restype = wintypes.UINT
except AttributeError:
    pass
_user32.IsWindow.argtypes = [wintypes.HWND]
_user32.IsWindow.restype = wintypes.BOOL
_user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
_user32.GetWindowThreadProcessId.restype = wintypes.DWORD
_user32.GetWindowTextLengthW.argtypes = [wintypes.HWND]
_user32.GetWindowTextLengthW.restype = ctypes.c_int
_user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
_user32.GetWindowTextW.restype = ctypes.c_int
_WNDENUMPROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
_user32.EnumWindows.argtypes = [_WNDENUMPROC, wintypes.LPARAM]
_user32.EnumWindows.restype = wintypes.BOOL
_kernel32.CreateMutexW.argtypes = [ctypes.c_void_p, wintypes.BOOL, wintypes.LPCWSTR]
_kernel32.CreateMutexW.restype = wintypes.HANDLE
_kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
_kernel32.CloseHandle.restype = wintypes.BOOL
_kernel32.GetCurrentProcessId.argtypes = []
_kernel32.GetCurrentProcessId.restype = wintypes.DWORD
_kernel32.GetCurrentThreadId.argtypes = []
_kernel32.GetCurrentThreadId.restype = wintypes.DWORD

if hasattr(_user32, "GetWindowLongPtrW"):
    _get_long = _user32.GetWindowLongPtrW
    _set_long = _user32.SetWindowLongPtrW
    _long_t = ctypes.c_ssize_t
else:
    _get_long = _user32.GetWindowLongW
    _set_long = _user32.SetWindowLongW
    _long_t = ctypes.c_long
_get_long.argtypes = [wintypes.HWND, ctypes.c_int]
_get_long.restype = _long_t
_set_long.argtypes = [wintypes.HWND, ctypes.c_int, _long_t]
_set_long.restype = _long_t


ERROR_ALREADY_EXISTS = 183


def find_window(title):
    return _user32.FindWindowW(None, title) or 0


def is_window(hwnd):
    return bool(hwnd) and bool(_user32.IsWindow(hwnd))


def window_pid(hwnd):
    pid = wintypes.DWORD(0)
    _user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    return pid.value


PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
_kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
_kernel32.OpenProcess.restype = wintypes.HANDLE
_kernel32.QueryFullProcessImageNameW.argtypes = [
    wintypes.HANDLE,
    wintypes.DWORD,
    wintypes.LPWSTR,
    ctypes.POINTER(wintypes.DWORD),
]
_kernel32.QueryFullProcessImageNameW.restype = wintypes.BOOL
_kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
_kernel32.CloseHandle.restype = wintypes.BOOL


# File name of the process that owns a window ("BitCraft.exe"), or "". Opens the process with the
# minimal right PROCESS_QUERY_LIMITED_INFORMATION - enough to ask for the image path, nothing more.
def process_name(hwnd):
    pid = window_pid(hwnd) if hwnd else 0
    if not pid:
        return ""
    h = _kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if not h:
        return ""
    try:
        buf = ctypes.create_unicode_buffer(1024)
        size = wintypes.DWORD(len(buf))
        if not _kernel32.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(size)):
            return ""
        return buf.value.replace("/", "\\").rsplit("\\", 1)[-1]
    finally:
        _kernel32.CloseHandle(h)


def is_own(hwnd):
    return bool(hwnd) and window_pid(hwnd) == _kernel32.GetCurrentProcessId()


def window_text(hwnd):
    n = _user32.GetWindowTextLengthW(hwnd)
    buf = ctypes.create_unicode_buffer(n + 1)
    _user32.GetWindowTextW(hwnd, buf, n + 1)
    return buf.value


def top_windows(title):
    found = []

    def cb(hwnd, _):
        if window_text(hwnd) == title:
            found.append((hwnd, window_pid(hwnd)))
        return True

    _user32.EnumWindows(_WNDENUMPROC(cb), 0)
    return found


def find_own_window(title):
    me = _kernel32.GetCurrentProcessId()
    return next((h for h, pid in top_windows(title) if pid == me), 0)


def find_other_window(title):
    me = _kernel32.GetCurrentProcessId()
    return next((h for h, pid in top_windows(title) if pid != me), 0)


# Named mutex as a "one copy per user session" lock. Returns (handle, False) - we are first, keep the
# handle until exit; (None, True) - already running; (None, False) - the mutex could not be created:
# start without the check rather than wrongly report "already running".
def single_instance(name, create=None, last_error=None):
    handle = (create or _kernel32.CreateMutexW)(None, False, name)
    if not handle:
        return None, False
    if (last_error or ctypes.get_last_error)() == ERROR_ALREADY_EXISTS:
        _kernel32.CloseHandle(handle)
        return None, True
    return handle, False


MB_OK, MB_ICONERROR, MB_SETFOREGROUND = 0x0, 0x10, 0x10000
_user32.MessageBoxW.argtypes = [wintypes.HWND, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.UINT]
_user32.MessageBoxW.restype = ctypes.c_int


MB_OKCANCEL, MB_ICONINFORMATION, IDOK = 0x1, 0x40, 1


def ask_box(text, title):
    return _user32.MessageBoxW(None, text, title, MB_OKCANCEL | MB_ICONINFORMATION | MB_SETFOREGROUND) == IDOK


def message_box(text, title):
    _user32.MessageBoxW(None, text, title, MB_OK | MB_ICONERROR | MB_SETFOREGROUND)


SYNCHRONIZE = 0x00100000
_kernel32.OpenMutexW.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.LPCWSTR]
_kernel32.OpenMutexW.restype = wintypes.HANDLE


def mutex_exists(name):
    handle = _kernel32.OpenMutexW(SYNCHRONIZE, False, name)
    if not handle:
        return False
    _kernel32.CloseHandle(handle)
    return True


def release_instance(handle):
    if handle:
        _kernel32.CloseHandle(handle)


def show_no_activate(hwnd):
    _user32.ShowWindow(hwnd, SW_SHOWNOACTIVATE)
    _user32.SetWindowPos(hwnd, HWND_TOPMOST, 0, 0, 0, 0, SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE)


SWP_NOZORDER = 0x0004
WS_EX_TOOLWINDOW, WS_EX_APPWINDOW = 0x00000080, 0x00040000


def move(hwnd, x, y):
    return bool(_user32.SetWindowPos(hwnd, None, int(x), int(y), 0, 0, SWP_NOSIZE | SWP_NOZORDER | SWP_NOACTIVATE))


def set_tool_window(hwnd):
    style = _get_long(hwnd, GWL_EXSTYLE)
    new = (style | WS_EX_TOOLWINDOW) & ~WS_EX_APPWINDOW
    if new == style:
        return False
    visible = is_visible(hwnd)
    if visible:
        hide(hwnd)
    _set_long(hwnd, GWL_EXSTYLE, new)
    if visible:
        show_no_activate(hwnd)
    return True


WS_EX_NOACTIVATE = 0x08000000
ASFW_ANY = 0xFFFFFFFF


# Hidden start of the calculator: before pywebview's first Show() the form gets WS_EX_NOACTIVATE (the
# Show does not take focus) and WS_EX_TOOLWINDOW without WS_EX_APPWINDOW (no taskbar button). unquiet()
# takes both off before the first real show and gives back WS_EX_APPWINDOW if it was there; other bits
# (WinForms may rebuild the style meanwhile, e.g. WS_EX_LAYERED) are kept as they are now.
def quiet(hwnd):
    old = _get_long(hwnd, GWL_EXSTYLE)
    _set_long(hwnd, GWL_EXSTYLE, (old | WS_EX_NOACTIVATE | WS_EX_TOOLWINDOW) & ~WS_EX_APPWINDOW)
    return old


def unquiet(hwnd, old):
    now = _get_long(hwnd, GWL_EXSTYLE) & ~(WS_EX_NOACTIVATE | WS_EX_TOOLWINDOW)
    _set_long(hwnd, GWL_EXSTYLE, now | (old & (WS_EX_APPWINDOW | WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE)))


def allow_foreground():
    return bool(_user32.AllowSetForegroundWindow(ASFW_ANY))


def hide(hwnd):
    _user32.ShowWindow(hwnd, SW_HIDE)


def is_visible(hwnd):
    return bool(_user32.IsWindowVisible(hwnd))


def foreground():
    return _user32.GetForegroundWindow() or 0


def set_foreground(hwnd):
    return bool(_user32.SetForegroundWindow(hwnd))


def window_rect(hwnd):
    r = wintypes.RECT()
    if not hwnd or not _user32.GetWindowRect(hwnd, ctypes.byref(r)):
        return None
    return r.left, r.top, r.right - r.left, r.bottom - r.top


def dpi_scale(hwnd):
    try:
        dpi = _user32.GetDpiForWindow(hwnd)
    except AttributeError:
        return 1.0
    return dpi / 96 if dpi else 1.0


SM_XVIRTUALSCREEN, SM_YVIRTUALSCREEN, SM_CXVIRTUALSCREEN, SM_CYVIRTUALSCREEN = 76, 77, 78, 79


def system_scale():
    try:
        dpi = _user32.GetDpiForSystem()
    except AttributeError:
        return 1.0
    return dpi / 96 if dpi else 1.0


def virtual_screen():
    scale = system_scale()
    vals = [
        _user32.GetSystemMetrics(i)
        for i in (SM_XVIRTUALSCREEN, SM_YVIRTUALSCREEN, SM_CXVIRTUALSCREEN, SM_CYVIRTUALSCREEN)
    ]
    return tuple(int(v / scale) for v in vals)


def set_alpha(hwnd, percent):
    percent = max(0, min(100, int(percent)))
    style = _get_long(hwnd, GWL_EXSTYLE)
    if percent >= 100:
        if style & WS_EX_LAYERED:
            _set_long(hwnd, GWL_EXSTYLE, style & ~WS_EX_LAYERED)
            _user32.RedrawWindow(hwnd, None, None, RDW_ERASE | RDW_INVALIDATE | RDW_FRAME | RDW_ALLCHILDREN)
        return True
    _set_long(hwnd, GWL_EXSTYLE, style | WS_EX_LAYERED)
    return bool(_user32.SetLayeredWindowAttributes(hwnd, 0, round(255 * percent / 100), LWA_ALPHA))


# Global hotkey (Ctrl+Shift+M by default) on its own thread: RegisterHotKey binds the key to the calling
# thread, which then has to run a message loop. stop() posts WM_QUIT to that thread.
class Hotkey(threading.Thread):
    def __init__(self, callback, mods=DEFAULT_MODS, vk=DEFAULT_VK):
        super().__init__(daemon=True)
        self._callback = callback
        self._mods = mods
        self._vk = vk
        self._ready = threading.Event()
        self._ok = False
        self._thread_id = 0

    def start_and_wait(self, timeout=2.0):
        self.start()
        self._ready.wait(timeout)
        return self._ok

    def run(self):
        self._thread_id = _kernel32.GetCurrentThreadId()
        self._ok = bool(_user32.RegisterHotKey(None, 1, self._mods, self._vk))
        self._ready.set()
        if not self._ok:
            return
        try:
            msg = wintypes.MSG()
            while _user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
                if msg.message == WM_HOTKEY:
                    try:
                        self._callback()
                    except Exception:
                        pass
        finally:
            _user32.UnregisterHotKey(None, 1)

    def stop(self):
        if self._thread_id and self.is_alive():
            _user32.PostThreadMessageW(self._thread_id, WM_QUIT, 0, 0)
        self.join(2.0)


CF_UNICODETEXT = 13
CLIPBOARD_TRIES, CLIPBOARD_PAUSE = 5, 0.03
CLIPBOARD_MAX_CHARS = 2001

_user32.OpenClipboard.argtypes = [wintypes.HWND]
_user32.OpenClipboard.restype = wintypes.BOOL
_user32.CloseClipboard.argtypes = []
_user32.CloseClipboard.restype = wintypes.BOOL
_user32.GetClipboardData.argtypes = [wintypes.UINT]
_user32.GetClipboardData.restype = wintypes.HANDLE
_kernel32.GlobalLock.argtypes = [wintypes.HANDLE]
_kernel32.GlobalLock.restype = ctypes.c_void_p
_kernel32.GlobalSize.argtypes = [wintypes.HANDLE]
_kernel32.GlobalSize.restype = ctypes.c_size_t
_kernel32.GlobalUnlock.argtypes = [wintypes.HANDLE]
_kernel32.GlobalUnlock.restype = wintypes.BOOL


# Clipboard change number (grows on every copy, even of the same text) or None when it cannot be known.
# The info button uses it to tell a freshly copied item link from one left in the clipboard.
def clipboard_seq():
    try:
        n = int(_user32.GetClipboardSequenceNumber())
        return n or None
    except Exception:
        return None


# Unicode text from the clipboard, or "" on any problem. The clipboard is only read, never changed, and
# only when the user asks for an item's price: text copied from an item in the game contains "(item=N)".
# At most CLIPBOARD_MAX_CHARS characters are taken; a busy clipboard is retried a few times.
def clipboard_text():
    try:
        for i in range(CLIPBOARD_TRIES):
            if _user32.OpenClipboard(None):
                break
            if i < CLIPBOARD_TRIES - 1:
                time.sleep(CLIPBOARD_PAUSE)
        else:
            return ""
        try:
            handle = _user32.GetClipboardData(CF_UNICODETEXT)
            if not handle:
                return ""
            ptr = _kernel32.GlobalLock(handle)
            if not ptr:
                return ""
            try:
                limit = min(CLIPBOARD_MAX_CHARS, max(0, int(_kernel32.GlobalSize(handle)) // 2))
                return ctypes.wstring_at(ptr, limit).split("\x00", 1)[0]
            finally:
                _kernel32.GlobalUnlock(handle)
        finally:
            _user32.CloseClipboard()
    except Exception:
        return ""
