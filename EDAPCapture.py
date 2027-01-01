"""AFC window capture. Own the latest BGRA buffer; never expose mapped native memory."""
import logging, threading, time
from pathlib import Path
import json
import numpy as np
from collections import deque

LOG=logging.getLogger(__name__)
TITLE='Elite - Dangerous (CLIENT)'
LABELS={'MSS':'Monitor Capture (MSS)','WGC':'Elite Dangerous Window (WGC)'}
BUSY_FLAGS=('fsd_assist_enabled','sc_assist_enabled','waypoint_assist_enabled','robigo_assist_enabled','afk_combat_assist_enabled','dss_assist_enabled','single_waypoint_enabled','ship_tst_roll_enabled','ship_tst_pitch_enabled','ship_tst_yaw_enabled','afc_route_busy')

class CaptureUnavailable(RuntimeError):
    """No fresh frame or capture stream stopped; retry/reopen may help."""

class UnsafeRecovery(RuntimeError):
    """The flight or worker state cannot safely be restarted automatically."""


def is_capture_failure(error):
    seen=set(); retry=False
    while error is not None and id(error) not in seen:
        seen.add(id(error))
        if isinstance(error,(CaptureGeometryError,UnsafeRecovery)):return False
        retry=retry or isinstance(error,CaptureUnavailable)
        error=error.__cause__
    return retry


class CaptureGeometryError(RuntimeError):
    """Window no longer matches calibrated coordinates; never retry blindly."""


def busy_reasons(ap,exclude=None):
    reasons=[k for k in BUSY_FLAGS if getattr(ap,k,False)]
    if getattr(ap,'remote_target_busy',False):reasons.append('target calibration')
    afc=getattr(ap,'afc',None)
    for name in ('calibration','lighthouse_test'):
        controller=getattr(afc,name,None)
        if controller is not exclude and getattr(controller,'busy',False):
            reasons.append(name)
    return reasons

def idle(ap):
    return not busy_reasons(ap)

class WindowCapture:
    def __init__(self, expected, gui=None, factory=None):
        if gui is None:
            import win32gui as gui
        if factory is None:
            from windows_capture import WindowsCapture as factory
        self.gui=gui; self.expected=tuple(expected); self.hwnd=gui.FindWindow(None,TITLE)
        self.cv=threading.Condition(); self.latest=None; self.closed=False; self.error=''; self.geometry_error=False; self.control=None
        self.seq=0; self.first=0.; self.last=0.; self.motion_after=0.; self.copy_ms=0.
        self.reference_until=0.;self.reference_frames=deque(maxlen=5)
        # Native buffers belong to WGC. While parked only validate the stream;
        # never keep views of recycled memory or relabel old pixels as fresh.
        self.copy_after=0.;self.copied=0;self.skipped=0;self.delivery_epoch=0
        self.wake_at=None;self.wake_ms=None
        if not self.valid_window():
            actual=None
            try:
                l,t,r,b=gui.GetClientRect(self.hwnd);x,y=gui.ClientToScreen(self.hwnd,(0,0))
                actual=(x,y,r-l,b-t)
            except Exception:pass
            raise RuntimeError('Elite muss im kalibrierten Borderless-Fenster laufen. Erwartet (x,y,w,h): %s; erkannt: %s. Elite sichtbar starten, Auflösung prüfen, AFC neu starten.'%(self.expected,actual))
        self.capture=factory(cursor_capture=False,draw_border=None,minimum_update_interval=100,window_hwnd=self.hwnd)
        @self.capture.event
        def on_frame_arrived(frame,capture_control):
            epoch=self.delivery_epoch
            t=time.monotonic()
            try:
                raw=frame.frame_buffer
                if raw.shape!=(self.expected[3],self.expected[2],4): raise CaptureGeometryError('WGC-Fenstergroesse hat sich geaendert; EDAP neu starten')
                owned=None
                if t>=self.copy_after:
                    owned=np.array(raw,copy=True,order='C'); owned.flags.writeable=False
                with self.cv:
                    if self.closed or t<self.last:return
                    self.seq+=1
                    if not self.first:self.first=t
                    self.last=t
                    # A callback already in progress when the role changes
                    # cannot publish a sample across that boundary.
                    if owned is None or t<self.copy_after or epoch!=self.delivery_epoch:
                        self.skipped+=1
                        return
                    self.copied+=1
                    self.latest=(self.seq,t,owned);self.copy_ms=(time.monotonic()-t)*1000
                    if self.wake_at is not None:
                        self.wake_ms=round((time.perf_counter()-self.wake_at)*1000,3)
                        self.wake_at=None
                    self.cv.notify_all()
                    if t<=self.reference_until:
                        self.reference_frames.append(self.latest)
                        while len(self.reference_frames)>1 and len(self.reference_frames)*owned.nbytes>48*1024*1024:
                            self.reference_frames.popleft()
                    elif self.reference_frames and t-self.reference_until>3:
                        self.reference_frames.clear()
            except Exception as exc:
                with self.cv:self.error=str(exc);self.geometry_error=isinstance(exc,CaptureGeometryError);self.latest=None;self.cv.notify_all()
                capture_control.stop()
        @self.capture.event
        def on_closed():
            with self.cv:self.closed=True;self.latest=None;self.cv.notify_all()
        try:
            self.control=self.capture.start_free_threaded()
            with self.cv:self.cv.wait_for(lambda:self.latest is not None or self.error or self.closed,timeout=5)
            if self.latest is None:raise RuntimeError(self.error or 'WGC liefert kein Bild')
        except Exception:
            self.close();raise
        LOG.info('AFC capture WGC: hwnd=%s geometry=%s interval=100ms',self.hwnd,self.expected)
    def delivery(self,until=None):
        """Suspend avoidable copies only. Never change the native cadence.

        None resumes continuous pixels, infinity is a parked navigator.
        A finite deadline only covers the part of an SRS sampling interval
        whose pixels will already be too old for its next evidence check.
        """
        with self.cv:
            now=time.monotonic()
            if until is None:
                if self.copy_after<=now:return
                # Python 3.11 on Windows can quantize monotonic() to ~16 ms.
                # High-resolution latency only. Freshness and motion use the
                # same monotonic timebase as the original capture source.
                self.wake_at=time.perf_counter()
                self.wake_ms=None
                self.copy_after=now
            else:
                if self.copy_after==until or until<=now:return
                self.copy_after=until
                self.wake_at=None
            self.delivery_epoch+=1
            self.latest=None
            self.reference_frames.clear()
            self.reference_until=0.
            self.cv.notify_all()

    def valid_window(self):
        g=self.gui; h=self.hwnd
        try:
            if not h or not g.IsWindow(h) or not g.IsWindowVisible(h) or g.IsIconic(h):return False
            if g.FindWindow(None,TITLE)!=h:return False
            l,t,r,b=g.GetClientRect(h);x,y=g.ClientToScreen(h,(0,0))
            return (x,y,r-l,b-t)==self.expected
        except Exception:return False
    def mark_motion(self):
        # Require callback after completion of a key pulse; allow one update interval
        # for pre-release GPU frames already in flight. Not a measured render timestamp.
        with self.cv:self.motion_after=time.monotonic()+.10
    def frame(self, flight=False, timeout=.45):
        if not self.valid_window():raise CaptureGeometryError('Elite geschlossen, minimiert oder Geometrie geaendert')
        with self.cv:
            def ready():return self.closed or self.error or (self.latest is not None and (not flight or self.latest[1]>=self.motion_after) and time.monotonic()-self.latest[1]<=.35)
            if flight:self.cv.wait_for(ready,timeout=timeout)
            if self.geometry_error:raise CaptureGeometryError(self.error)
            if self.closed or self.error or not ready() or self.latest is None:raise CaptureUnavailable(self.error or 'WGC-Bild veraltet / nicht verfuegbar')
            result=self.latest[2]
            epoch=self.delivery_epoch
        if not self.valid_window():raise CaptureGeometryError('Elite geschlossen, minimiert oder Geometrie geaendert')
        if epoch!=self.delivery_epoch:raise CaptureUnavailable('WGC role changed during read')
        return result
    def status(self):
        with self.cv:
            age=(time.monotonic()-self.last)*1000 if self.last else None
            fps=(self.seq-1)/(self.last-self.first) if self.last>self.first else 0.
            return dict(method='WGC',fps=round(fps,1),copied=self.copied,skipped=self.skipped,
                        wake_ms=self.wake_ms,stream_only=self.copy_after>time.monotonic(),
                        age_ms=round(age,1) if age is not None else None,copy_ms=round(self.copy_ms,2),ok=not self.closed and not self.error and age is not None and age<=350 and self.valid_window(),error=self.error)
    def close(self,strict=False):
        with self.cv:
            self.closed=True;self.latest=None;self.cv.notify_all()
            control=self.control;self.control=None
        if control is not None:
            try:control.stop()
            except Exception:
                LOG.exception('WGC stop failed')
                if strict:raise

def counters(screen):
    """Approximate monotonic counters. Never take the native capture lock."""
    source=getattr(screen,'capture_source',None)
    session=getattr(source,'session',None)
    try:
        if session is not None and source.method=='WGC':
            return dict(generation=source.generation,received=session.seq,copied=session.copied,
                        skipped=session.skipped,wake_ms=session.wake_ms,stream_only=session.copy_after>time.monotonic())
    except Exception:pass
    return {}


class CaptureSource:
    def __init__(self,expected,path='configs/afc_capture.json',factory=WindowCapture):
        self.expected=expected;self.path=Path(path);self.factory=factory;self.lock=threading.RLock();self.session=None;self.method='MSS';self.error=''
        self.recovering=False;self.recovery_failed=False;self.generation=0
        self.recovery_allowed=lambda:False;self.on_recovery=lambda:None
        self.recovery_lock=threading.Lock();self.restart_worker=None
        self.retry_seconds=2.;self.restart_seconds=6.
        try:
            try:requested=json.loads(self.path.read_text(encoding='utf-8')).get('method','WGC')
            except FileNotFoundError:requested='WGC'
            if requested=='WGC':self.select('WGC',persist=False)
        except Exception as exc:
            self.method='WGC' if locals().get('requested')=='WGC' else 'MSS';self.error=str(exc);LOG.warning('AFC capture startup: %s unavailable: %s',self.method,exc)
    def select(self,method,persist=True):
        if method not in LABELS:raise ValueError('Unknown capture method')
        with self.lock:
            if method=='WGC' and self.restart_worker and self.restart_worker.is_alive():raise CaptureUnavailable('Previous WGC restart still running')
            if method==self.method and not self.error and (method=='MSS' or (self.session and self.session.status()['ok'])):return
            candidate=self.factory(self.expected) if method=='WGC' else None
            try:
                if persist:
                    from EDAPAFC import atomic_json
                    atomic_json(self.path,{'method':method})
            except Exception:
                if candidate:candidate.close()
                raise
            old=self.session;self.session=candidate;self.method=method;self.error='';self.recovery_failed=False;self.generation+=1
            if old:old.close()
            LOG.info('AFC Capture Method: %s',LABELS[method])
    def delivery(self,until=None):
        session=self.session
        if session is not None and hasattr(session,'delivery'):
            session.delivery(until)

    def fresh_pixels(self):
        if self.method!='WGC':return True
        session=self.session
        if session is None or self.recovering or self.recovery_failed:return False
        with session.cv:
            latest=session.latest
            return bool(session is self.session and not session.closed and not session.error and
                        latest is not None and latest[1]>=max(session.copy_after,session.motion_after) and
                        0<=time.monotonic()-latest[1]<=.35 and session.valid_window())

    def watchdog_available(self):
        # A capture outage is not an optical confidence failure. Never force a new
        # jump while the actual source is unavailable or recovery is in progress.
        if self.method!='WGC':return True
        session=self.session
        return bool(not self.recovering and not self.recovery_failed and session and session.status()['ok'])

    def reference_start(self):
        session=self.session
        if self.method!='WGC' or not session or self.recovering:return
        if not session.cv.acquire(blocking=False):return
        try:
            session.reference_frames.clear();session.reference_until=time.monotonic()+2.0
        finally:session.cv.release()

    def reference_take(self):
        session=self.session
        if self.method!='WGC' or not session or self.recovering or not session.valid_window():return ()
        if not session.cv.acquire(blocking=False):return ()
        try:
            if session.closed or session.error:return ()
            now=time.monotonic()
            frames=tuple(f for f in session.reference_frames if now-f[1]<=2.5)
            session.reference_frames.clear();session.reference_until=0.
            if not frames and session.latest and now-session.latest[1]<=.35:frames=(session.latest,)
            return frames if self.session is session else ()
        finally:session.cv.release()

    def frame(self,flight=False):
        with self.lock:session=self.session
        if session is None:raise CaptureUnavailable(self.error or 'WGC nicht aktiv')
        if self.recovering and not self.recovery_allowed():raise CaptureUnavailable('WGC recovery in progress')
        try:
            result=session.frame(flight)
            if flight and self.recovery_allowed():self.recovery_failed=False
            return result
        except CaptureUnavailable as exc:
            if not flight or not self.recovery_allowed():raise
            return self._recover(session,exc)

    def _recover(self,session,exc):
        # Only the FSD route worker is permitted to recover; preview/remote/OCR
        # consumers remain non-restarting. Avoid a competing native capture.
        if not self.recovery_lock.acquire(blocking=False):raise CaptureUnavailable('WGC recovery already in progress')
        started=time.monotonic();attempts=0
        self.recovering=True;self.generation+=1
        try:
            LOG.warning('AFC WGC recovery: fresh frame missing; age_ms=%s; seq=%s; reason=%s',session.status().get('age_ms'),getattr(session,'seq',None),exc)
            self.on_recovery() # release held steering keys, if any; no throttle/FSD toggle
            session.mark_motion()
            deadline=started+self.retry_seconds
            while time.monotonic()<deadline:
                if not self.recovery_allowed():raise CaptureUnavailable('WGC recovery cancelled by route stop')
                if not session.valid_window():raise CaptureGeometryError('Elite closed, minimized or geometry changed during recovery')
                if getattr(session,'closed',False) or getattr(session,'error',''):break
                attempts+=1
                try:
                    result=session.frame(True,timeout=min(.10,max(0.,deadline-time.monotonic())))
                except CaptureUnavailable:continue
                if not self.recovery_allowed():raise CaptureUnavailable('WGC recovery cancelled by route stop')
                LOG.info('AFC WGC recovery: fresh frame after %d retries, %.0fms; age_ms=%s; seq=%s',attempts,(time.monotonic()-started)*1000,session.status().get('age_ms'),getattr(session,'seq',None))
                self.recovery_failed=False
                return result
            if not self.recovery_allowed():raise CaptureUnavailable('WGC recovery cancelled by route stop')
            if not session.valid_window():raise CaptureGeometryError('Elite closed, minimized or geometry changed during recovery')
            if getattr(session,'geometry_error',False):raise CaptureGeometryError(session.error)
            LOG.warning('AFC WGC recovery: %d retries unsuccessful; restarting same backend once',attempts)
            result=self._restart(session)
            self.recovery_failed=False
            LOG.info('AFC WGC recovery: restart successful; %.0fms total; age_ms=%s',(time.monotonic()-started)*1000,self.session.status().get('age_ms'))
            return result
        except BaseException as error:
            self.recovery_failed=True
            LOG.warning('AFC WGC recovery: failed/cancelled after %d retries and %.0fms: %s',attempts,(time.monotonic()-started)*1000,error)
            raise
        finally:
            self.recovering=False;self.recovery_lock.release()

    def _restart(self,session):
        # Native stop/start may block. Give the route worker a bounded wait; a
        # late candidate is never installed after cancellation or timeout.
        if self.restart_worker and self.restart_worker.is_alive():raise CaptureUnavailable('Previous WGC restart still running')
        done=threading.Event();cancel=threading.Event();result={};guard=threading.Lock()
        def worker():
            candidate=None
            try:
                if session is not None:session.close(strict=True)
                if cancel.is_set():return
                candidate=self.factory(self.expected)
                frame=candidate.frame(True)
                with guard:
                    if not cancel.is_set():
                        result.update(candidate=candidate,frame=frame);candidate=None
            except Exception as error:
                with guard:result['error']=error
            finally:
                if candidate is not None:candidate.close()
                done.set()
        self.restart_worker=threading.Thread(target=worker,name='AFC-WGC-Recovery',daemon=True)
        self.restart_worker.start();deadline=time.monotonic()+self.restart_seconds
        try:
            while not done.wait(.10):
                if not self.recovery_allowed() or time.monotonic()>=deadline:raise CaptureUnavailable('WGC restart cancelled or timed out')
            if not self.recovery_allowed():raise CaptureUnavailable('WGC restart cancelled by route stop')
            with guard:
                if 'error' in result:raise CaptureUnavailable('WGC restart failed: '+str(result['error'])) from result['error']
                candidate=result.get('candidate')
                if candidate is None:raise CaptureUnavailable('WGC restart returned no capture')
                # Recheck freshness and calibrated geometry at handoff, not just
                # when the native worker obtained its first frame.
                frame=candidate.frame(False)
                with self.lock:
                    if self.session is not session or self.method!='WGC':raise CaptureUnavailable('Capture selection changed during restart')
                    self.session=candidate;self.error=''
                    result.pop('candidate')
                return frame
        finally:
            with guard:
                cancel.set();candidate=result.pop('candidate',None)
            if candidate is not None:
                threading.Thread(target=candidate.close,name='AFC-WGC-Discard',daemon=True).start()
    def restart_for_route(self):
        # Full stream reset after local recovery was exhausted; no duplicate native worker.
        if self.method!='WGC' or not self.recovery_allowed():raise UnsafeRecovery('WGC route restart not authorized')
        if not self.recovery_lock.acquire(blocking=False):raise CaptureUnavailable('WGC recovery still running')
        self.recovering=True;self.recovery_failed=True;self.generation+=1
        try:
            session=self.session
            if session is not None and not session.valid_window():raise CaptureGeometryError('Window geometry/focus changed')
            worker=self.restart_worker
            if worker and worker.is_alive():
                deadline=time.monotonic()+self.restart_seconds
                while worker.is_alive() and self.recovery_allowed() and time.monotonic()<deadline:worker.join(.1)
                if worker.is_alive():raise CaptureUnavailable('Previous native capture restart still blocked')
            result=self._restart(session)
            self.recovery_failed=False
            return result
        finally:self.recovering=False;self.recovery_lock.release()
    def mark_motion(self):
        with self.lock:session=self.session
        if session:session.mark_motion()
    def status(self):
        # No blocking while GUI switches backend.
        session=self.session
        if session:
            s=session.status();s['recovering']=self.recovering;s['recovery_failed']=self.recovery_failed
            if self.recovering or self.recovery_failed:s['ok']=False
            return s
        return dict(method=self.method,ok=self.method=='MSS',fps=None,age_ms=None,error=self.error,recovering=self.recovering,recovery_failed=self.recovery_failed)
    def close(self):
        with self.lock:
            if self.session:self.session.close();self.session=None
