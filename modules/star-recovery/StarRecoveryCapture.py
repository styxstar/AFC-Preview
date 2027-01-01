"""SRS-only window-coordinate WGC adapter; the legacy MSS path is untouched."""
import json
import threading
import time
from pathlib import Path
from copy import copy
from functools import wraps
import cv2
from EDAPCapture import CaptureSource,WindowCapture,CaptureGeometryError,CaptureUnavailable,TITLE
from StarRecoveryDpi import initialize_dpi

# Same defaults as the original Screen class, without creating an MSS object.
DEFAULT_SCALES={"1024x768":[.39,.39],"1080x1080":[.5,.5],"1280x800":[.48,.48],
    "1280x1024":[.5,.5],"1600x900":[.6,.6],"1920x1080":[.75,.75],
    "1920x1200":[.73,.73],"1920x1440":[.8,.8],"2560x1080":[.75,.75],
    "2560x1440":[1.,1.],"3440x1440":[1.,1.]}

def client_size(gui,hwnd,dpi=None):
    if dpi is not None:dpi.verify()
    l,t,r,b=gui.GetClientRect(hwnd)
    w,h=r-l,b-t
    if w<=0 or h<=0:raise CaptureGeometryError("Elite client size unavailable")
    return w,h

def window_matches(gui,hwnd,size,dpi=None):
    try:
        return bool(hwnd and gui.IsWindow(hwnd) and gui.IsWindowVisible(hwnd)
            and not gui.IsIconic(hwnd) and gui.FindWindow(None,TITLE)==hwnd
            and client_size(gui,hwnd,dpi)==tuple(size))
    except Exception:return False

class _ObservedControl:
    def __init__(self,control,failed):
        self.control=control;self.failed=failed
    def __getattr__(self,name):return getattr(self.control,name)
    def stop(self):
        try:return self.control.stop()
        except Exception as exc:
            self.failed("SRS native capture stop failed: "+str(exc))
            raise

class _ObservedNative:
    """Record native dimensions without changing the shared BGRA guard."""
    def __init__(self,native,observe,failed):
        self.native=native;self.observe=observe;self.failed=failed
    def __getattr__(self,name):return getattr(self.native,name)
    def start_free_threaded(self):
        return _ObservedControl(self.native.start_free_threaded(),self.failed)
    def event(self,callback):
        if callback.__name__!="on_frame_arrived":return self.native.event(callback)
        @wraps(callback)
        def observed(frame,control):
            # Only a tiny tuple is assigned on the capture callback.  Logging
            # and Windows queries stay outside the native capture thread.
            try:self.observe(tuple(frame.frame_buffer.shape))
            except Exception:pass
            return callback(frame,_ObservedControl(control,self.failed))
        return self.native.event(observed)

class RecoveryWindowCapture(WindowCapture):
    """Reuse the original WGC callback, fresh-frame and ownership checks.
    Only desktop-origin equality is removed; the raw BGRA shape must still
    equal the calibrated client dimensions in the inherited callback.
    """
    def __init__(self,expected,gui=None,factory=None,dpi=None,observe=None,failed=None):
        self.dpi=dpi
        if factory is None:
            from windows_capture import WindowsCapture
            factory=WindowsCapture
        def observed_factory(**kwargs):
            return _ObservedNative(factory(**kwargs),observe or (lambda shape:None),failed or (lambda error:None))
        super().__init__(expected,gui=gui,factory=observed_factory)
    def valid_window(self):
        return window_matches(self.gui,self.hwnd,self.expected[2:],self.dpi)


class _PassiveAttempt:
    """One owned stop/open attempt; late candidates stay with this worker.

The runtime polls without waiting for native start/stop.  Until a fresh
candidate is accepted, the source is explicitly unavailable.  Cancellation
or a timeout cannot install a candidate, and a blocked native worker prevents
another attempt rather than accumulating native capture threads.
    """
    def __init__(self,screen,allowed,now):
        self.screen=screen;self.allowed=allowed;self.started=now
        self.deadline=time.monotonic()+6.
        self.old=screen.capture_source.session
        self.generation=screen.capture_source.generation
        self.cancel=threading.Event();self.prepared=threading.Event()
        self.decision=threading.Event();self.finished=threading.Event()
        self.lock=threading.Lock();self.candidate=None;self.accepted=False;self.error=""
        self.worker=threading.Thread(target=self.run,name="SRS-WGC-Recovery",daemon=True)

    def valid(self):
        return (not self.cancel.is_set() and not self.screen.closed and
                time.monotonic()<=self.deadline and self.allowed() and self.screen.geometry_ok())

    def run(self):
        candidate=None;old_close_attempted=False
        try:
            self.screen.dpi.ensure_thread()
            if not self.valid():raise CaptureUnavailable("Passive SRS capture retry cancelled")
            if self.old is not None:
                old_close_attempted=True;self.old.close(strict=True)
            source=self.screen.capture_source
            with source.lock:
                if source.session is not self.old or source.generation!=self.generation:
                    raise CaptureUnavailable("SRS capture selection changed during retry")
                source.session=None
            if not self.valid():raise CaptureUnavailable("Passive SRS capture retry cancelled")
            candidate=source.factory(source.expected)
            candidate.frame(False)  # real, fresh, shape-checked frame
            if not self.valid():raise CaptureUnavailable("Passive SRS capture retry cancelled or timed out")
            with self.lock:self.candidate=candidate
            self.prepared.set()
            self.decision.wait(max(0.,self.deadline-time.monotonic()))
            with self.lock:
                if self.accepted:candidate=None
                else:
                    self.error=self.error or "Passive SRS capture retry cancelled or timed out"
                    self.candidate=None
        except Exception as exc:
            self.error=str(exc)
        finally:
            if self.screen.closed and self.old is not None and not old_close_attempted:
                try:self.old.close(strict=True)
                except Exception as exc:self.error="SRS old capture close failed: "+str(exc)
            if candidate is not None:
                try:candidate.close(strict=True)
                except Exception as exc:self.error="SRS candidate close failed: "+str(exc)
            self.prepared.set();self.finished.set()

    def reject(self,reason):
        self.error=self.error or reason
        self.cancel.set();self.decision.set()

    def accept(self):
        with self.lock:
            if self.candidate is None or self.accepted:return self.accepted
            if not self.valid():
                self.reject("Passive SRS capture retry cancelled or timed out")
                return False
            source=self.screen.capture_source
            try:
                self.candidate.frame(False)  # recheck freshness at transfer
                with source.lock:
                    if source.method!="WGC" or source.session is not None or source.generation!=self.generation:
                        raise CaptureUnavailable("SRS capture selection changed during retry")
                    source.session=self.candidate;source.error="";source.recovery_failed=False
                    source.generation+=1
                    self.accepted=True;self.candidate=None
                self.decision.set()
                return True
            except Exception as exc:
                self.reject(str(exc))
                return False

class WindowScreen:
    def __init__(self,cb,gui,hwnd,root,native_factory=None,dpi=None):
        self.ap_ckb=cb;self.gui=gui;self.hwnd=hwnd
        self.dpi=initialize_dpi() if dpi is None else dpi
        self.dpi.verify()
        self.screen_width,self.screen_height=client_size(gui,hwnd,self.dpi)
        self.screen_left=self.screen_top=0
        self.aspect_ratio=self.screen_width/self.screen_height
        self.using_screen=True;self._screen_image=None
        root=Path(root)
        try:
            scales=json.loads((root/"configs"/"resolution.json").read_text(encoding="utf-8"))
            if not isinstance(scales,dict):scales=DEFAULT_SCALES
        except (OSError,ValueError):scales=DEFAULT_SCALES
        self.scales=scales
        key=f"{self.screen_width}x{self.screen_height}"
        try:self.scaleX,self.scaleY=scales[key][:2]
        except (KeyError,TypeError,ValueError,IndexError):
            self.scaleX=self.screen_width/3440.;self.scaleY=self.screen_height/1440.
        self.actual_shape=None;self.closed=False;self.retry_attempt=None;self.cleanup_error=""
        self.unavailable_since=None
        def observe(shape):self.actual_shape=shape
        def cleanup_failed(error):self.cleanup_error=error
        def factory(expected):
            if not self.geometry_ok():raise CaptureGeometryError("Elite window hidden, replaced or client size changed")
            session=RecoveryWindowCapture(expected,gui=gui,factory=native_factory,dpi=self.dpi,observe=observe,failed=cleanup_failed)
            if session.hwnd!=self.hwnd:
                session.close();raise CaptureGeometryError("Elite window identity changed")
            return session
        self.capture_source=CaptureSource((0,0,self.screen_width,self.screen_height),
            path=root/"configs"/"afc_capture.json",factory=factory)
        if self.capture_source.method!="WGC":
            self.capture_source.close();raise RuntimeError("WGC configuration changed during initialization; restart SRS")
        self.last_retry=time.monotonic()
    def geometry_ok(self):
        return not self.closed and window_matches(self.gui,self.hwnd,(self.screen_width,self.screen_height),self.dpi)
    def diagnostics(self):
        return dict(hwnd=self.hwnd,expected_client=[self.screen_width,self.screen_height],
                    actual_frame_shape=list(self.actual_shape) if self.actual_shape is not None else None,
                    dpi=self.dpi.diagnostics(),cleanup_error=self.cleanup_error)
    def geometry_error(self,fallback):
        expected=(self.screen_height,self.screen_width,4)
        if self.actual_shape is not None and self.actual_shape!=expected:
            return ("WGC capture geometry mismatch: expected BGRA "+str(expected)+
                    "; actual "+str(self.actual_shape)+"; hwnd="+str(self.hwnd))
        return str(fallback)
    def cancel_retry(self):
        attempt=self.retry_attempt
        if attempt is not None and not attempt.accepted:
            attempt.reject("Passive SRS capture retry no longer authorized")
    def retry_initial(self,now=None,allowed=None):
        # Called only by the passive runtime.  A healthy session is never
        # replaced, and no new calibrated dimensions/HWND are accepted here.
        now=time.monotonic() if now is None else now
        allowed=allowed or (lambda:False)
        source=self.capture_source;attempt=self.retry_attempt
        permitted=not self.closed and allowed()
        if attempt is not None:
            if not permitted:attempt.reject("Passive SRS capture retry no longer authorized")
            if now-attempt.started>=6. or time.monotonic()>attempt.deadline:
                if not attempt.accepted:attempt.reject("Passive SRS capture retry timed out; waiting for native cleanup")
            if attempt.error and not attempt.accepted:source.error=attempt.error
            if permitted and attempt.prepared.is_set() and not attempt.cancel.is_set():
                if attempt.accept():source.recovering=False
            if not attempt.finished.is_set():return bool(attempt.accepted and source.watchdog_available())
            self.retry_attempt=None;source.recovering=False
            if not attempt.accepted:
                source.error=self.geometry_error(attempt.error or "SRS capture initialization failed")
                source.recovery_failed=True
            else:self.unavailable_since=None
            # One completion per poll.  Failed attempts still respect backoff.
            return bool(attempt.accepted and source.watchdog_available())
        if self.cleanup_error:
            source.error=self.cleanup_error+"; restart SRS before another native capture"
            source.recovery_failed=True
            return False
        if not permitted or not self.geometry_ok():return False
        if source.watchdog_available():
            self.unavailable_since=None
            return True
        if self.unavailable_since is None:self.unavailable_since=now
        session=source.session
        failed=session is None or bool(getattr(session,"closed",False) or getattr(session,"error",""))
        if not failed and now-self.unavailable_since<5.:return False
        if now-self.last_retry<5.:return False
        self.last_retry=now
        source.recovering=True;source.recovery_failed=True;source.error=""
        self.retry_attempt=_PassiveAttempt(self,allowed,now)
        self.retry_attempt.worker.start()
        return False
    def close(self):
        self.closed=True
        attempt=self.retry_attempt
        if attempt is not None and not attempt.accepted:
            attempt.reject("SRS capture closed")
            if not attempt.finished.is_set():return  # worker owns native cleanup
        self.capture_source.close()
    def next_navigation_frame(self,previous_seq,timeout=.18):
        session=self.capture_source.session
        if not session:raise CaptureUnavailable(self.capture_source.error or "WGC not active")
        if not self.geometry_ok():raise CaptureGeometryError("Elite window hidden, replaced or client size changed")
        with session.cv:
            def fresh():
                item=session.latest
                return bool(item is not None and item[0]>previous_seq and
                    item[1]>=session.motion_after and time.monotonic()-item[1]<=.35)
            session.cv.wait_for(lambda:session.closed or session.error or fresh(),timeout=timeout)
            if session.geometry_error:raise CaptureGeometryError(self.geometry_error(session.error))
            if session.closed or session.error:raise CaptureUnavailable(session.error or "WGC closed")
            if not fresh():
                if session.latest is None or time.monotonic()-session.latest[1]>.35:
                    raise CaptureUnavailable("WGC frame stale")
                return None
            seq,stamp,frame=session.latest
        if session is not self.capture_source.session or not self.geometry_ok():
            raise CaptureGeometryError("WGC window/session changed")
        return seq,frame
    def get_screen_size(self):return self.screen_width,self.screen_height
    def screen_rect_to_abs(self,rect):
        return [int(rect[0]*self.screen_width),int(rect[1]*self.screen_height),
                int(rect[2]*self.screen_width),int(rect[3]*self.screen_height)]
    def screen_region_pct_to_pix(self,quad):
        q=copy(quad);q.scale_from_origin(self.screen_width,self.screen_height);return q
    def get_screen(self,x_left,y_top,x_right,y_bot,rgb=True):
        if not self.geometry_ok():raise CaptureGeometryError("Elite window hidden, replaced or client size changed")
        try:frame=self.capture_source.frame(flight=True)
        except (CaptureGeometryError,CaptureUnavailable) as exc:
            raise type(exc)(self.geometry_error(exc)) from exc
        l,t,r,b=map(int,(x_left,y_top,x_right,y_bot))
        if not (0<=l<r<=frame.shape[1] and 0<=t<b<=frame.shape[0]):
            raise CaptureGeometryError("WGC ROI outside calibrated client")
        image=frame[t:b,l:r].copy()
        return cv2.cvtColor(image,cv2.COLOR_RGB2BGR) if rgb else image
    def get_screen_region(self,rect,rgb=True):return self.get_screen(*map(int,rect),rgb=rgb)
    def get_screen_rect_pct(self,rect):
        return cv2.cvtColor(self.get_screen(*self.screen_rect_to_abs(rect)),cv2.COLOR_BGR2RGB)
    def get_screen_full(self):
        return cv2.cvtColor(self.get_screen(0,0,self.screen_width,self.screen_height),cv2.COLOR_BGR2RGB)

def open_recovery_screen(cb,gui,hwnd,root,mss_factory=None,native_factory=None,dpi=None):
    root=Path(root)
    try:method=json.loads((root/"configs"/"afc_capture.json").read_text(encoding="utf-8")).get("method","WGC")
    except FileNotFoundError:method="WGC"
    if method=="WGC":return WindowScreen(cb,gui,hwnd,root,native_factory,dpi)
    if method!="MSS":raise ValueError("Invalid SRS capture method")
    if mss_factory is None:
        from Screen import Screen
        mss_factory=Screen
    return mss_factory(cb)

def input_window_ok(gui,hwnd,screen):
    try:
        if not (hwnd and gui.FindWindow(None,TITLE)==hwnd and gui.GetForegroundWindow()==hwnd
                and not gui.IsIconic(hwnd)):return False
        if screen is None:return True
        if screen.capture_source.method=="WGC":return screen.geometry_ok()
        return screen.get_elite_window_rect()==screen.ed_rect
    except Exception:return False
