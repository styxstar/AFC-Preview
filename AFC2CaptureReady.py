"""Managed, idle-only WGC startup. No flight commands or capture recovery policy.

A native open is prepared on one worker. Only the GUI owner may accept its
result, after rechecking the same idle/authority/window context. Cancellation
also owns disposal, so a late native return can never publish into the source.
The established in-flight CaptureSource and passive standby path are unchanged.
"""
import logging
import threading
import time

from EDAPCapture import TITLE, busy_reasons

LOG = logging.getLogger(__name__)
SHIP_CONTEXT = ("afc_commander", "type", "ship_id", "cur_star_system", "target")


def known_ship_context(ship):
    """Ignore historical journal values while Elite has not loaded this ship."""
    if not isinstance(ship, dict) or ship.get("afc_game_loaded") is False:
        return {}
    return {k: ship[k] for k in SHIP_CONTEXT if ship.get(k) is not None}


def idle_reason(ap):
    if getattr(ap, "terminate", False) or getattr(ap, "alpha_retire", False):
        return "Flight computer is stopping"
    if busy_reasons(ap):
        return "Another assist, calibration or flight worker is running"
    if getattr(ap, "srs_waiting", False) or getattr(ap, "alpha_handover_request", None) or getattr(ap, "alpha_resume", None):
        return "Flight handover or recovery is in progress"
    afc = ap.afc
    early = afc.early
    if getattr(afc.star_recovery, "active", False) or getattr(early, "owned", False):
        return "An existing flight routine still owns control"
    for worker in (getattr(early, "watch_thread", None),
                   getattr(ap, "_sc_sco_active_loop_thread", None),
                   getattr(ap, "honk_thread", None)):
        if worker is not None and worker.is_alive():
            return "Waiting for the previous flight worker to stop"
    health = getattr(afc, "health", None)
    if health is not None and health.pending("Keys") is not None:
        return "Waiting for the current input to finish"
    return ""


def delayed_start_reason(ap, ship):
    """Revalidate a deferred user request without changing the flight routine."""
    from EDAP_data import FlagsInMainShip, FlagsFsdCharging, FlagsFsdJump, Flags2FsdHyperdriveCharging
    status = ap.afc.early.status()
    if not isinstance(status, dict) or not status:
        return "Waiting for fresh Status.json"
    if ship.get("afc_game_loaded") is False or not ship.get("type") or not ship.get("cur_star_system"):
        return "Waiting for current ship context"
    flags, flags2 = status.get("Flags"), status.get("Flags2")
    if type(flags) is not int or type(flags2) is not int:
        return "Waiting for valid ship status"
    if not flags & FlagsInMainShip or status.get("GuiFocus") != 0:
        return "Waiting for cockpit view"
    if flags & (FlagsFsdCharging | FlagsFsdJump) or flags2 & Flags2FsdHyperdriveCharging:
        return "Waiting for idle FSD"
    target = ship.get("target")
    if target and target != ship.get("cur_star_system") and (status.get("Destination") or {}).get("Name") != target:
        return "Waiting for matching route target"
    return ""


def window_context(gui, source):
    """Retain the calibrated coordinates; do not resize or select another backend."""
    try:
        hwnd = gui.FindWindow(None, TITLE)
        if not (hwnd and gui.IsWindow(hwnd) and gui.IsWindowVisible(hwnd) and not gui.IsIconic(hwnd)):
            return None, "Waiting for Elite window"
        if source.method == "WGC":
            l, t, r, b = gui.GetClientRect(hwnd)
            x, y = gui.ClientToScreen(hwnd, (0, 0))
            actual = (x, y, r-l, b-t)
            if actual != tuple(source.expected):
                return None, "Waiting for calibrated WGC geometry: expected %s; actual %s" % (tuple(source.expected), actual)
        return hwnd, ""
    except Exception:
        return None, "Waiting for Elite window geometry"


class CaptureReady:
    def __init__(self, clock=time.monotonic, thread_factory=threading.Thread):
        self.clock = clock
        self.thread_factory = thread_factory
        self.lock = threading.RLock()
        self.epoch = 0
        self.closed = False
        self.task = None
        self.closers = []
        self.last_attempt = float("-inf")
        self.unavailable_since = None
        self.error = ""
        self.pending = None

    def _dispose(self, session):
        if session is None:
            return
        def close():
            try:
                session.close()
            except Exception:
                LOG.exception("Idle WGC candidate cleanup failed")
        worker = self.thread_factory(target=close, name="AFC2-CaptureCleanup", daemon=True)
        self.closers.append(worker)
        worker.start()

    def _cancel_task(self):
        task = self.task
        if task is None:
            return
        task["cancelled"] = True
        candidate = task.pop("candidate", None)
        if candidate is not None:
            self._dispose(candidate)
        if task["done"].is_set():
            self.task = None

    def cancel(self, close=False):
        # Also safe from a stop hotkey before its GUI callback is drained.
        with self.lock:
            self.epoch += 1
            self.pending = None
            self.closed = self.closed or close
            self._cancel_task()

    def queue_start(self, owner, ship, hwnd=None):
        with self.lock:
            if not self.closed and self.pending is None:
                self.pending = dict(epoch=self.epoch, owner=owner,
                                    ship=known_ship_context(ship), hwnd=hwnd)

    def check_request(self, owner, ship, hwnd=None):
        """Freeze known intent; temporary absence is waiting, a new value cancels."""
        with self.lock:
            request = self.pending
            if request is None:
                return ""
            reason = ""
            if request["owner"] != owner or request["epoch"] != self.epoch:
                reason = "Start cancelled: flight authority changed"
            if hwnd and request["hwnd"] and hwnd != request["hwnd"]:
                reason = "Start cancelled: Elite window changed"
            current = known_ship_context(ship)
            live = ship if isinstance(ship, dict) and ship.get("afc_game_loaded") is not False else {}
            if any(k in live and live[k] != value for k, value in request["ship"].items()):
                reason = "Start cancelled: ship or route changed"
            if reason:
                self.cancel()
                return reason
            request["ship"].update(current)
            if hwnd:
                request["hwnd"] = hwnd
            return ""

    def _open(self, source, context, hwnd):
        task = dict(epoch=self.epoch, context=context, hwnd=hwnd,
                    source=source, session=source.session, generation=source.generation,
                    expected=tuple(source.expected), cancelled=False, done=threading.Event())
        self.task = task
        self.last_attempt = self.clock()
        task["started"] = self.last_attempt
        def open_candidate():
            candidate = None
            try:
                with self.lock:
                    if task["cancelled"] or task["epoch"] != self.epoch or self.closed:
                        return
                candidate = source.factory(task["expected"])
                candidate.frame(False)
                with self.lock:
                    if not task["cancelled"] and task["epoch"] == self.epoch and not self.closed:
                        task["candidate"] = candidate
                        candidate = None
            except Exception as exc:
                with self.lock:
                    task["error"] = str(exc)[:240]
            finally:
                if candidate is not None:
                    try:
                        candidate.close()
                    except Exception:
                        LOG.exception("Cancelled idle WGC candidate cleanup failed")
                task["done"].set()
        task["worker"] = self.thread_factory(target=open_candidate, name="AFC2-IdleCapture", daemon=True)
        task["worker"].start()

    def poll(self, source, gui, context, revalidate=None):
        """Called on the GUI owner. context=None forbids any initialization."""
        with self.lock:
            if self.closed or context is None:
                self._cancel_task()
                return "Capture initialization paused"
            hwnd, reason = window_context(gui, source)
            task = self.task
            if task is not None:
                unchanged = (not task["cancelled"] and task["epoch"] == self.epoch
                             and task["context"] == context and task["hwnd"] == hwnd
                             and task["source"] is source and task["session"] is source.session
                             and task["generation"] == source.generation
                             and task["expected"] == tuple(source.expected)
                             and source.method == "WGC")
                if not unchanged or source.watchdog_available():
                    self._cancel_task()
                if not task["done"].is_set():
                    if self.clock()-task["started"] >= 180:
                        self._cancel_task()
                        return "WGC initialization did not finish; restart this flight computer"
                    return reason or "Initializing WGC capture"
                if self.task is not None and unchanged and not task["cancelled"]:
                    candidate = task.get("candidate")
                    if candidate is not None:
                        if not source.recovery_lock.acquire(blocking=False):
                            return "Waiting for capture recovery to finish"
                        try:
                            if not source.lock.acquire(blocking=False):
                                return "Waiting for capture selection to finish"
                            try:
                                if (source.session is not task["session"] or source.generation != task["generation"]
                                        or source.method != "WGC" or source.recovering
                                        or (source.restart_worker is not None and source.restart_worker.is_alive())):
                                    self._cancel_task()
                                    return "Capture context changed"
                                # The original stream may have recovered while the native open ran.
                                if source.watchdog_available():
                                    self._cancel_task()
                                else:
                                    try:
                                        candidate.frame(False)
                                    except Exception as exc:
                                        task["error"] = str(exc)[:240]
                                        self._cancel_task()
                                    else:
                                        if ((revalidate is not None and not revalidate(context))
                                                or source.session is not task["session"]
                                                or source.generation != task["generation"]
                                                or tuple(source.expected) != task["expected"]):
                                            self.cancel()
                                            return "Capture context changed"
                                        old = source.session
                                        source.session = task.pop("candidate")
                                        source.error = ""
                                        source.recovery_failed = False
                                        source.generation += 1
                                        self.error = ""
                                        self.task = None
                                        self._dispose(old)
                                        LOG.info("AFC idle capture ready: WGC initialized before flight")
                            finally:
                                source.lock.release()
                        finally:
                            source.recovery_lock.release()
                    self.error = task.get("error", "")
                    self.task = None
                elif self.task is task:
                    self.task = None
            self.closers = [worker for worker in self.closers if worker.is_alive()]
            if self.closers:
                return "Waiting for capture cleanup to finish"
            if reason:
                self.unavailable_since = None
                return reason
            if source.watchdog_available():
                self.unavailable_since = None
                self.error = ""
                return ""
            if self.unavailable_since is None:
                self.unavailable_since = self.clock()
            if source.method != "WGC" or source.recovering:
                return "Waiting for capture"
            if source.restart_worker is not None and source.restart_worker.is_alive():
                return "Waiting for previous capture restart"
            due = source.session is None or self.clock()-self.unavailable_since >= 5.
            if due and self.clock()-self.last_attempt >= 5.:
                self._open(source, context, hwnd)
                return "Initializing WGC capture"
            return "Waiting for WGC capture" + (": "+self.error if self.error else "")

    def settled(self):
        with self.lock:
            self.closers = [worker for worker in self.closers if worker.is_alive()]
            return self.task is None and not self.closers

    def start_ready(self, owner, source, start):
        """Serialize the final queued-start decision against an off-thread Stop."""
        with self.lock:
            if (self.closed or self.pending is None or self.pending["epoch"] != self.epoch
                    or self.pending["owner"] != owner or not self.settled()
                    or not source.watchdog_available()):
                return False
            self.pending = None
            start()
            return True
