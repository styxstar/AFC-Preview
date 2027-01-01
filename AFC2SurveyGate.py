"""VSS authority within the *existing* AFC broker. No direct input socket.

Only the supervisor creates a Scope. That scope is bound to an original
handover, Elite window, active BIND profile and per-visit key set. A retired
scope cannot be used again, even when the process token is still the same.
"""
from __future__ import annotations
from pathlib import Path
import time
from AFC2Survey import STATUS, current, problem, same_course, finite

HOST = {"zero": 0, "enter": 0, "leave": 9}
# No VSS SetSpeed100. The navigation FC leaves the ship flying straight at
# 100% in position(). A loss of the known flight context never causes thrust.
RELEASE = 0.20


def platform_ok(target):
    import ctypes
    import psutil
    import win32gui, win32process
    hwnd = target["hwnd"]
    pid = target["pid"]
    try:
        return bool(win32gui.IsWindow(hwnd) and win32gui.GetForegroundWindow() == hwnd
                    and win32process.GetWindowThreadProcessId(hwnd)[1] == pid
                    and psutil.Process(pid).name().lower() in ("elitedangerous64.exe","elitedangerous.exe")
                    and abs(psutil.Process(pid).create_time()-target["birth"]) < .1
                    and not ctypes.windll.user32.GetAsyncKeyState(0x7b) & 0x8000)
    except (OSError, RuntimeError, psutil.Error):
        return False


def send_batch(entries):
    """Single SendInput call for an F7 diagonal; preserve its raw-input marks."""
    import ctypes as c
    import directinput as di
    data = (di.Input*len(entries))()
    for i, (scan, mark) in enumerate(entries):
        elem = di.Input_I()
        elem.ki = di.KeyBdInput(0, scan, 0x0008, 0, c.cast(c.c_void_p(mark),di.PUL))
        data[i] = di.Input(c.c_ulong(1),elem)
    return int(di.SendInput(len(entries), data, c.sizeof(di.Input))) == len(entries)


def integer(x):
    return type(x) is int and 0 < x <= 255


def validate(binding):
    host, science = binding["host"], binding["science"]
    if (not isinstance(host,dict) or set(host)!=set(HOST)
            or not all(integer(k) for k in host.values())
            or host["zero"] in (host["enter"],host["leave"]) or not isinstance(science,list)
            or len(science) != len(set(science)) or not science
            or not all(integer(k) for k in science) or set(host.values()).intersection(science)
            or 88 in science or 88 in host.values()):
        raise ValueError("Keine eindeutigen VSS-Belegungen")
    if (not all(type(binding[k]) is int and binding[k]>0 for k in ("hwnd","pid"))
            or not finite(binding["birth"]) or binding["birth"]<=0):
        raise ValueError("Ungültiges Elite-Fenster")
    for item in ("profile","selector"):
        stamp = binding[item]
        if (type(stamp) is not list or len(stamp)!=4 or not isinstance(stamp[0],str)
                or not all(type(v) is int for v in stamp[1:])):
            raise ValueError("Fehlender BIND-Nachweis")
    return binding


def profiles_match(binding):
    for key in ("profile","selector"):
        name,*record = binding[key]
        try:
            st = Path(name).stat()
        except OSError:
            return False
        if [st.st_ino,st.st_size,st.st_mtime_ns] != record:
            return False
    return True


class Scope:
    def __init__(self, ticket, route, binding, until, *, recipient=platform_ok, status=current,
                 profiles=profiles_match, batch=send_batch):
        self.ticket, self.route, self.bound, self.until = ticket, route, validate(binding), until
        self.recipient, self.status, self.profiles, self.batch = recipient,status,profiles,batch
        self.phase = "flight"
        self.last = self.since = time.monotonic()
        self.barrier = 0
        self.taint = ""
        self.interrupted = ""
        self.used = set()
        self.held_at = {}
        self.last_request = 0

    def valid(self, kind):
        if self.taint or self.until and time.time() >= self.until:
            return False
        if not self.profiles(self.bound) or not self.recipient(self.bound):
            return False
        state = self.status(STATUS, self.bound["birth"])
        view = 9 if kind == "scan" else HOST[kind]
        return not problem(state, view) and (view==9 or same_course(state,self.route))

    def release(self, gate, why):
        self.barrier = time.perf_counter_ns()
        self.interrupted = why
        if not gate._release():
            self.taint = "Tastenfreigabe ungeklärt"
            return False
        self.held_at.clear()
        return True

    def tick(self,gate):
        # Called by the independent supervisor thread under the gate lock.
        if self.taint or (self.until and time.time()>=self.until):
            self.taint = self.taint or "Bedienfreigabe beendet"
            return self.release(gate,self.taint)
        if gate.held:
            kind = "scan" if self.phase=="scan" else self.phase
            if (time.monotonic()-self.last > RELEASE or kind not in (*HOST,"scan")
                    or not self.valid(kind)):
                return self.release(gate,"Eingaben technisch unterbrochen")
        return True

    def execute(self, gate, op, args, issued):
        if op == "owns":
            return int(not args and not self.taint)
        if op != "vss" or len(args)!=3 or args[0]!=self.ticket or type(issued) is not int:
            return 0
        _,kind,values = args
        if not isinstance(values,list) or not isinstance(kind,str):
            return 0
        # Release only keys recorded by this grant. A delayed UP creates a
        # barrier against an older DOWN still crossing the local broker.
        if kind=="up":
            if not all(integer(v) for v in values):
                return 0
            self.barrier = max(self.barrier,issued)
            for scan in values:
                if scan in gate.held and self.held_at.get(scan,0)<=issued:
                    if not gate.emit("up",[scan]):
                        self.taint = "Tastenfreigabe ungeklärt"
                        return 0
                    self.held_at.pop(scan,None)
                    gate.held.discard(scan)
            return 1
        if kind=="stop":
            self.phase = "sealed"
            return int(self.release(gate,"Eingaben widerrufen"))
        if self.taint or self.until and time.time()>=self.until:
            return 0
        if not 0 <= time.perf_counter_ns()-issued <= int(RELEASE*1e9):
            return 0
        if kind=="beat":
            self.last = time.monotonic()
            return 1
        if issued <= self.barrier:
            return 0
        if kind=="seal":
            if gate.held or gate.mouse:
                return 0
            self.phase = "sealed"
            self.barrier = issued
            return 1
        if kind=="focus":
            # Never redirect focus from this socket. A user can restore it.
            return int(self.recipient(self.bound))
        if (time.monotonic()-self.last>RELEASE or not values or len(values)>2
                or self.phase=="sealed" or issued<=self.last_request):
            return 0
        if kind=="scan":
            if self.phase not in ("enter","scan"):
                return 0
            allowed = self.bound["science"]
        elif kind in HOST:
            if (self.phase not in {"zero":("flight",),"enter":("zero",),
                                   "leave":("enter","scan")}[kind] or gate.held
                    or len(values)!=1 or kind in self.used):
                return 0
            allowed = (self.bound["host"][kind],)
        else:
            return 0
        if not all(isinstance(v,list) and len(v)==2 and integer(v[0]) and v[0] in allowed
                   and type(v[1]) is int and 0<v[1]<2**32 for v in values):
            return 0
        keys = {v[0] for v in values}
        if len(keys)!=len(values) or keys.intersection(gate.held) or not self.valid(kind):
            return 0
        if time.perf_counter_ns()-issued>int(RELEASE*1e9):
            return 0
        self.last_request = issued
        gate.held.update(keys)
        self.held_at.update(dict.fromkeys(keys,issued))
        self.phase = kind
        if kind in HOST:
            self.used.add(kind)
        try:
            if self.batch(values):
                return 1
        except Exception:
            pass
        self.release(gate,"Ausführung nicht vollständig bestätigt")
        if kind in HOST:
            self.taint = "Flugbetätigung unbestätigt"
        return 0


class RescueOnly:
    """Let the original FC request its SRS path, never navigate on a drop."""
    def execute(self, gate, op, args, issued):
        return int(op=="owns" and not args)
