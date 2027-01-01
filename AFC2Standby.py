"""Passive navigation standby capture readiness. No focus or flight input.

Uses the existing calibrated WGC backend. Only the passive worker may retry
its own stream; an unchanged healthy stream is never reopened.
"""
import json,os,threading,time
from EDAPCapture import TITLE

class StandbyStatus:
    """Distinguish a quiet, previously validated producer from a lost one.

    Nothing read here can promote a stale status to a takeover permission.
    The live flight reader and candidate/activation checks stay authoritative.
    """
    def __init__(self):
        self.last=None
        self.quiet=False

    def current(self,ap,ship):
        self.quiet=False
        try:
            path=ap.status.file_path
            def stamp():
                st=os.stat(path)
                return (path,st.st_dev,st.st_ino,st.st_mtime_ns,st.st_size,
                        *(ship.get(k) for k in ("afc_commander","type","ship_id","cur_star_system",
                                               "afc_arrival_address","afc_arrival_epoch","afc_game_loaded")))
            key=stamp()
            live=ap.afc.early.status()
            if key!=stamp():
                self.last=None
                return False
            if live:
                self.last=(key,live)
                return True
            if (self.last and key==self.last[0] and time.time()-key[3]*1e-9>20
                    and ship.get("afc_game_loaded") is not False):
                with open(path,encoding="utf-8") as f:raw=json.load(f)
                self.quiet=(isinstance(raw,dict) and raw.get("event")=="Status" and
                            type(raw.get("Flags")) is int and type(raw.get("Flags2")) is int and
                            raw==self.last[1] and key==stamp())
        except (OSError,ValueError,TypeError,AttributeError):
            pass
        if not self.quiet:self.last=None
        return False


def standby_detail(ap, fallback):
    """One diagnostic sample after refusal. It can never make a worker READY."""
    if fallback=="Waiting for fresh Status.json":
        import os, json
        try:
            path=ap.status.file_path
            age=time.time()-os.path.getmtime(path)
            if age>20:return fallback+" · unverändert seit mehr als 20 s"
            if age< -2:return fallback+" · Zeitstempel in der Zukunft"
            with open(path,encoding="utf-8") as stream:
                item=json.load(stream)
            if (not isinstance(item,dict) or item.get("event")!="Status" or
                    type(item.get("Flags")) is not int or type(item.get("Flags2")) is not int):
                return fallback+" · Statusfelder unvollständig"
            return fallback+" · Folgeprobe lesbar, Freigabe offen"
        except (ValueError,TypeError):
            return fallback+" · Daten unvollständig"
        except (AttributeError,OSError) as exc:
            return fallback+" · "+type(exc).__name__
    if fallback in ("Waiting for capture","Waiting for WGC capture"):
        try:
            src=ap.scr.capture_source
            if src.method!="WGC":return fallback
            if src.recovering:return fallback+" · Aufnahme startet neu"
            if not src.session:return fallback+" · kein Stream"
            st=src.session.status()
            if st.get("error"):return fallback+" · Aufnahmefehler"
            if st.get("age_ms") is None:return fallback+" · noch kein Bild"
            if st["age_ms"]>350:return fallback+" · Bild älter als 350 ms"
            return fallback+" · Fenster oder Stream noch nicht bestätigt"
        except (OSError,ValueError,TypeError,AttributeError,RuntimeError):
            return fallback+" · Zustand nicht lesbar"
    return fallback


class StandbyCapture:
    def __init__(self,clock=time.monotonic,thread_factory=threading.Thread):
        self.clock=clock;self.thread_factory=thread_factory
        self.worker=None;self.started=0.;self.last_attempt=float("-inf")
        self.unavailable_since=None;self.error=""

    def poll(self,source,gui,allow_retry):
        now=self.clock()
        if self.worker is not None:
            if self.worker.is_alive():
                if now-self.started>=180:raise RuntimeError("Standby WGC initialization did not finish")
                return "Initializing standby WGC capture"
            self.worker=None
        try:
            hwnd=gui.FindWindow(None,TITLE)
            visible=bool(hwnd and gui.IsWindow(hwnd) and gui.IsWindowVisible(hwnd) and not gui.IsIconic(hwnd))
        except Exception:
            visible=False
        if not visible:
            self.unavailable_since=None
            return "Waiting for Elite window"
        if source.method=="WGC":
            try:
                l,t,r,b=gui.GetClientRect(hwnd);x,y=gui.ClientToScreen(hwnd,(0,0))
                actual=(x,y,r-l,b-t)
            except Exception:
                return "Waiting for Elite window geometry"
            if actual!=tuple(source.expected):
                self.unavailable_since=None
                return "Waiting for calibrated WGC geometry: expected "+str(tuple(source.expected))+"; actual "+str(actual)
        if source.watchdog_available():
            self.unavailable_since=None;self.error=""
            return ""
        if self.unavailable_since is None:self.unavailable_since=now
        if source.method!="WGC" or not allow_retry or source.recovering:
            return "Waiting for capture"
        if source.restart_worker is not None and source.restart_worker.is_alive():
            return "Waiting for previous capture restart"
        # Missing stream: retry immediately at matching geometry. A live but
        # stale stream gets 5s to recover naturally; cap retries at one per 5s.
        due=source.session is None or now-self.unavailable_since>=5.
        if due and now-self.last_attempt>=5.:
            self.last_attempt=now;self.started=now
            def reopen():
                try:source.select("WGC",persist=False);self.error=""
                except Exception as exc:self.error=str(exc)[:240]
            self.worker=self.thread_factory(target=reopen,name="AFC2-StandbyCapture",daemon=True)
            self.worker.start()
            return "Initializing standby WGC capture"
        return "Waiting for WGC capture"+(": "+self.error if self.error else "")
