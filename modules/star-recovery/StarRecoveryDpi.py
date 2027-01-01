"""Explicit physical-pixel coordinates for the independent SRS process.

No monitor scale factor is guessed.  Win32 window queries are usable only
after the calling thread reports per-monitor DPI awareness.  The fallback
changes only an SRS-owned thread, never the navigation FCs or the game.
"""
import ctypes
import os


class DpiConfigurationError(RuntimeError):
    pass


class WindowsDpiApi:
    def __init__(self):
        if os.name != "nt":
            raise DpiConfigurationError("SRS DPI initialization requires Windows")
        from ctypes import wintypes
        self.user32 = ctypes.WinDLL("user32", use_last_error=True)
        self.shcore = ctypes.WinDLL("shcore", use_last_error=True)
        signatures = {
            "GetThreadDpiAwarenessContext": ([], ctypes.c_void_p),
            "GetAwarenessFromDpiAwarenessContext": ([ctypes.c_void_p], ctypes.c_int),
            "SetProcessDpiAwarenessContext": ([ctypes.c_void_p], wintypes.BOOL),
            "SetThreadDpiAwarenessContext": ([ctypes.c_void_p], ctypes.c_void_p),
        }
        for name, (args, result) in signatures.items():
            fn = getattr(self.user32, name, None)
            if fn is not None:
                fn.argtypes, fn.restype = args, result
        self.shcore.GetProcessDpiAwareness.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_int)]
        self.shcore.GetProcessDpiAwareness.restype = ctypes.c_long
        self.shcore.SetProcessDpiAwareness.argtypes = [ctypes.c_int]
        self.shcore.SetProcessDpiAwareness.restype = ctypes.c_long

    def awareness(self):
        get_context = getattr(self.user32, "GetThreadDpiAwarenessContext", None)
        get_awareness = getattr(self.user32, "GetAwarenessFromDpiAwarenessContext", None)
        if get_context is not None and get_awareness is not None:
            return int(get_awareness(get_context()))
        value = ctypes.c_int(-1)
        if self.shcore.GetProcessDpiAwareness(None, ctypes.byref(value)) != 0:
            return -1
        return value.value

    def set_process(self):
        fn = getattr(self.user32, "SetProcessDpiAwarenessContext", None)
        if fn is not None:
            return bool(fn(ctypes.c_void_p(-4)))  # PER_MONITOR_AWARE_V2
        return self.shcore.SetProcessDpiAwareness(2) == 0

    def set_thread(self):
        fn = getattr(self.user32, "SetThreadDpiAwarenessContext", None)
        return bool(fn is not None and fn(ctypes.c_void_p(-4)))


class DpiAwareness:
    def __init__(self, api):
        self.api = api
        self.initial = None
        self.configured_by = "uninitialized"

    def initialize(self):
        self.initial = self.api.awareness()
        if self.initial == 2:
            self.configured_by = "existing per-monitor context"
        else:
            self.api.set_process()
            self.configured_by = "process"
            if self.api.awareness() != 2:
                # Another dependency/manifest may already own the process
                # default.  A verified thread context still gives this
                # independent module physical window coordinates.
                self.api.set_thread()
                self.configured_by = "thread"
        self.verify()
        return self

    def ensure_thread(self):
        # A retry worker does not necessarily inherit a main-thread override.
        if self.api.awareness() != 2:
            self.api.set_thread()
        self.verify()

    def verify(self):
        actual = self.api.awareness()
        if actual != 2:
            raise DpiConfigurationError(
                "SRS physical-pixel DPI context unavailable: expected per-monitor (2); "
                "actual awareness=" + str(actual))

    def diagnostics(self):
        return dict(initial_awareness=self.initial, awareness=self.api.awareness(),
                    configured_by=self.configured_by, coordinates="physical client pixels")


def initialize_dpi(api=None):
    return DpiAwareness(WindowsDpiApi() if api is None else api).initialize()
