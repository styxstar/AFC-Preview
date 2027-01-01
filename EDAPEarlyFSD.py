"""Experimental, opt-in angular high-wake charging. No blocking temperature OCR.
Uses game overheat flag (not an early warning), existing star passage and status gates.
Hard timeout worker and normal alignment share a single FSD ownership lock.
"""
import json, os, re, time, threading, logging, math
import cv2
import numpy as np
from pathlib import Path
from EDAPAFC import zone_outline
from EDAP_data import (FlagsSupercruise, FlagsInMainShip, FlagsScoopingFuel,
    FlagsFsdMassLocked, FlagsFsdCooldown, FlagsFsdCharging, FlagsFsdJump,
    FlagsOverHeating, FlagsBeingInterdicted, FlagsIsInDanger, FlagsLowFuel,
    Flags2FsdScoActive, Flags2FsdHyperdriveCharging)

# Deliberately non-HUD RGB colors. Exact-color contamination probe is an extra guard,
# not proof that every capture API excludes the window.
class RecoveryTimeout(RuntimeError):
    """Confirmed-idle FSD after timeout; eligible for existing Auto Recovery."""


def recovery_time_left(options, started, now):
    if not options.get('recovery_timeout_enabled',False):return None
    return max(0,math.ceil(options.get('recovery_timeout_seconds',120)-(now-started)))


SEARCH_DELAY=10.
SEARCH_DEGREES=15.
SEARCH_STEPS_PER_AXIS=24
SEARCH_MAX_STEPS=2*SEARCH_STEPS_PER_AXIS  # one cycle, NOT a total limit
SEARCH_THROTTLES=((100,'SetSpeed100'),(50,'SetSpeed50'),(25,'SetSpeed25'),(0,'SetSpeedZero'),(75,'SetSpeed75'))
SEARCH_SETTLE=2.
SEARCH_ANGLES=(15.,12.,18.,10.,20.)
LIGHTHOUSE_PITCH=5.
LIGHTHOUSE_STALL=30.
LIGHTHOUSE_MAX_HOLD=120.

def structured_brightness(image,threshold):
    """Independent hazard estimate: suppress isolated points, retain bright extended structures.
    Conservative: diffuse bright structures can still be ambiguous; do not certify clearance.
    """
    if image is None or not image.size or image.ndim!=3 or image.shape[2]<3:return None
    gray=cv2.cvtColor(image[:,:,:3],cv2.COLOR_BGR2GRAY)
    raw=100.*float(np.count_nonzero(gray>threshold))/gray.size
    k=max(3,min(15,2*round(min(gray.shape)/100)+1))
    if min(gray.shape)<k:return raw,raw
    filtered=cv2.medianBlur(gray,k)
    mask=(filtered>threshold).astype(np.uint8)
    count,labels,stats,centroids=cv2.connectedComponentsWithStats(mask,connectivity=8)
    minimum=max(3,round(gray.size*.001))
    area=sum(int(stats[i,cv2.CC_STAT_AREA]) for i in range(1,count) if stats[i,cv2.CC_STAT_AREA]>=minimum)
    return raw,100.*area/gray.size

def compass_point_geometry(compass,point,cor_x=0.,cor_y=0.):
    """Reject off-sphere detections before clipping, including background stars."""
    dx=compass.width-point.width;dy=compass.height-point.height
    if min(dx,dy)<4:return None
    x=2*((point.left-compass.left)/dx-.5)-cor_x
    y=-2*((point.top-compass.top)/dy-.5)-cor_y
    if not math.isfinite(x) or not math.isfinite(y) or math.hypot(x,y)>1.08:return None
    return max(-1.,min(1.,x)),max(-1.,min(1.,y))

def lighthouse_duration(rate,angle):
    if not isinstance(rate,(int,float)) or not math.isfinite(rate) or rate<=0:return None
    seconds=angle/rate
    return max(.05,seconds) if seconds<=LIGHTHOUSE_MAX_HOLD else None

def search_pattern(cycle,step):
    # Alternate pitch/yaw order and signs on successive sweeps; vary step size.
    angle=SEARCH_ANGLES[cycle%len(SEARCH_ANGLES)]
    first='pit' if cycle%2==0 else 'yaw'
    axis=first if step<SEARCH_STEPS_PER_AXIS else ('yaw' if first=='pit' else 'pit')
    positive=(cycle//2+int(step>=SEARCH_STEPS_PER_AXIS))%2==0
    key=('PitchUpButton' if positive else 'PitchDownButton') if axis=='pit' else ('YawRightButton' if positive else 'YawLeftButton')
    return axis,key,angle

RING_COLORS={'green':(37,227,131),'yellow':(233,213,29),'red':(243,43,91),'gray':(117,131,149)}

def overlay_contaminated(image):
    return any(cv2.countNonZero(cv2.inRange(image,tuple(reversed(c)),tuple(reversed(c))))>=6 for c in RING_COLORS.values())

def sun_histogram(image,target_rect,sun_rect):
    l,t,r,b=map(int,target_rect); a,c,d,e=map(int,sun_rect)
    if not (l<=a<d<=r and t<=c<e<=b and image.shape[1]==r-l and image.shape[0]==b-t): return None
    gray=cv2.cvtColor(image[c-t:e-t,a-l:d-l],cv2.COLOR_BGR2GRAY)
    if gray.size==0: return None
    return tuple(int(v) for v in cv2.calcHist([gray],[0],None,[256],[0,256]).ravel())

def bright_percent(hist,threshold):
    if hist is None or sum(hist)<=0: return None
    return 100.*sum(hist[int(threshold)+1:])/sum(hist)

BLOCK = (FlagsScoopingFuel | FlagsFsdMassLocked | FlagsFsdCooldown |
         FlagsOverHeating | FlagsBeingInterdicted | FlagsIsInDanger | FlagsLowFuel)


def heat_percent(text):
    # Accept exactly one unambiguous percentage in the small heat ROI.
    if not text: return None
    matches=[]
    for item in text:
        m=re.fullmatch(r'\s*(\d{1,3})\s*%\s*',str(item))
        if m: matches.append(int(m.group(1)))
        elif str(item).strip(): return None
    return matches[0] if len(matches)==1 and 0<=matches[0]<=200 else None


# Reference is the red silhouette at 1280x720, extracted from the supplied
# 2048x1152 screenshot. The text-overlap rows are deliberately excluded.
_WARNING_ROWS=(
    '...............#.#................',
    '..............##.#................',
    '..............##.##...............',
    '.............######...............',
    '.............#######..............',
    '............#########.............',
    '...........##########.............',
    '...........###########............',
    '..........######.######...........',
)+('..................................',)*11+(
    '...##########################.....',
    '...###########################....',
    '..###.#####################.##....',
    '....########################......',
    '...##########################.....',
)
_WARNING=np.array([[c=='#' for c in row] for row in _WARNING_ROWS],np.float32)

def warning_triangle(image, scale=1.):
    """Red-only multi-scale shape match; return best score and box, no OCR."""
    if image is None or image.ndim!=3 or image.shape[2]<3 or not .1<=scale<=4: return 0.,None
    if abs(scale-1)>.01:
        image=cv2.resize(image,None,fx=scale,fy=scale,interpolation=cv2.INTER_AREA if scale<1 else cv2.INTER_LINEAR)
    b,g,r=image[:,:,:3].astype(np.int16).transpose(2,0,1)
    red=((r>65)&(r>2.2*g+8)&(r>1.8*b+8)).astype(np.float32)
    best,box=0.,None
    for size in (.70,.85,1.,1.18,1.40):
        w,h=round(34*size),round(25*size)
        if red.shape[0]<h or red.shape[1]<w: continue
        t=cv2.resize(_WARNING,(w,h),interpolation=cv2.INTER_NEAREST)
        scores=[]
        for a,z in ((0,round(9*size)),(round(20*size),h)):
            part=np.zeros_like(t); part[a:z]=t[a:z]
            mask=np.zeros_like(t); mask[a:z]=1
            hit=cv2.matchTemplate(red,part,cv2.TM_CCORR)
            count=cv2.matchTemplate(red,mask,cv2.TM_CCORR)
            scores.append(2*np.maximum(hit,0)/(np.maximum(count,0)+part.sum()+1e-6))
        score=np.minimum(*scores)
        _,v,_,xy=cv2.minMaxLoc(score)
        if v>best: best=float(v); box=tuple(round(a/scale) for a in (xy[0],xy[1],xy[0]+w,xy[1]+h))
    return min(1.,best),box


def compass_pulse_phase(image):
    """Measure coherent warm/cool chroma on the localized compass rim, not the point.
    The sign may invert with channel order; alternating signs are what matters.
    No cockpit template, absolute screen location, or brightness-only trigger.
    """
    if image is None or image.ndim!=3 or image.shape[2]<3 or min(image.shape[:2])<12:return 0
    a=cv2.resize(image[:,:,:3],(48,48),interpolation=cv2.INTER_AREA).astype(np.float32)
    y,x=np.mgrid[-1:1:48j,-1:1:48j];r=np.hypot(x,y)
    rim=(r>=.57)&(r<=.97)
    peak=a.max(axis=2)
    chroma=(a[:,:,0]-a[:,:,2])/np.maximum(peak,35.)
    votes=[]
    for sector in ((x>=0)&(y>=0),(x<0)&(y>=0),(x<0)&(y<0),(x>=0)&(y<0)):
        m=rim&sector&(peak>=45)&(np.abs(chroma)>=.18)
        if np.count_nonzero(m)<18:continue
        c=chroma[m]
        if np.mean(c>.18)>=.75:votes.append(1)
        elif np.mean(c<-.18)>=.75:votes.append(-1)
    return 1 if votes.count(1)>=3 else -1 if votes.count(-1)>=3 else 0


class CompassPulse:
    """Short-lived temporal confirmation, used only for a watchdog-owned charge."""
    def __init__(self):
        self.last=None;self.phase=0;self.transitions=[]
    def observe(self,image,now):
        if self.last is not None and (now<=self.last or now-self.last>.65):
            self.phase=0;self.transitions=[]
        self.last=now
        phase=compass_pulse_phase(image)
        self.transitions=[x for x in self.transitions if now-x[0]<=4.]
        if not phase or phase==self.phase:return False
        self.phase=phase;self.transitions.append((now,phase))
        # Five coherent alternating observations: two full cycles. Brief neutral
        # phases are ignored so sampling need not catch consecutive warm frames.
        if len(self.transitions)<5:return False
        t=[x[0] for x in self.transitions[-5:]]
        gaps=[t[i+1]-t[i] for i in range(4)]
        periods=[t[i+2]-t[i] for i in range(3)]
        return all(.12<=v<=1.8 for v in gaps) and all(.65<=v<=2.5 for v in periods) and max(periods)-min(periods)<=.65


def stable_recovery(a,b):
    """Two independent observations, same source/direction, no isolated +/-90 jumps."""
    if not a or not b or a.get('tar_occ') or b.get('tar_occ'): return False
    if any(a.get(k)!=b.get(k) for k in ('tar_behind','used_tar','used_nav')): return False
    if a.get('afc_conflict') or b.get('afc_conflict'): return False
    if not all(x.get('afc_trusted') or x.get('afc_target_good') or x.get('afc_nav_conf',0)>=.80 for x in (a,b)): return False
    try: return all(math.isfinite(x[k]) for x in (a,b) for k in ('yaw','pit')) and max(abs(a[k]-b[k]) for k in ('yaw','pit'))<=5
    except (KeyError,TypeError): return False


def paired_recovery_compass(a,b,threshold):
    if not a or not b:return False
    for x in (a,b):
        if not x.get('used_nav') or x.get('used_tar') or x.get('tar_occ') or x.get('tar_behind') or x.get('afc_conflict') or not x.get('afc_nav_good'):return False
        if x.get('afc_nav_conf',0)<max(.65,threshold(x)):return False
    try:return all(math.isfinite(x[k]) for x in (a,b) for k in ('yaw','pit')) and max(abs(a[k]-b[k]) for k in ('yaw','pit'))<=2.
    except (KeyError,TypeError):return False


class RecoverableChargeError(RuntimeError):
    """A failed charge/alignment may enter the one-shot fallback."""


class AlignmentProgress:
    """Route-worker progress, independent of the existing watchdog countdown."""
    def __init__(self,now):
        self.since=now;self.best=None;self.source=None
    def observe(self,off,now):
        if not off or off.get('tar_occ') or off.get('afc_conflict'):return
        if not (off.get('afc_trusted') or off.get('afc_target_good') or off.get('afc_nav_good')):return
        try:error=math.hypot(off['yaw'],off['pit'])
        except (KeyError,TypeError):return
        if not math.isfinite(error):return
        source=(bool(off.get('used_tar')),bool(off.get('tar_behind')))
        if self.best is None or self.source!=source:
            self.best=error;self.source=source;return
        improvement=.5 if self.best<=5 else 2.
        if error<=self.best-improvement:
            self.best=error;self.since=now
    def due(self,now):return now-self.since>=60.


class EarlyFSD:
    def __init__(self,afc):
        self.afc=afc; self.ap=afc.ap
        from AFC2RecoveryPolicy import load
        self.recovery_policy=load()
        self.positioned=False; self.startup_positioned=False; self.startup_pending=False; self.progress=None; self.progress_recovery=False
        self.owned=False; self.committed=False
        self.target=None; self.origin=None; self.attempted=False
        self.last_heat=None; self.heat_time=0.; self.started=0.; self.heat_sample_time=0.
        self.reason='Waiting for post-star positioning'
        self.fine=False; self.refueling=False; self.scoop_seen=False
        self.scoop_clear_since=None; self.scoop_full=False; self.scoop_delay=2.5
        self.last_zone=None
        self.star_sample=None; self.star_class=None; self.star_record_time=0.
        self.zone_snapshot=None; self.ready=False
        self.watch_lock=threading.RLock()
        self.watch_event=None; self.watch_thread=None
        self.watch_since=None; self.watch_candidate=None; self.watch_context=None
        self.watch_state='Waiting for alignment'; self.forced=False
        self.force_error=None; self.force_confirmed=False
        self.watch_paused=None; self.watch_progress=None; self.watch_capture_since=None; self.recovery=False
        self.force_seen_jump=False; self.force_seen_charge=False; self.preparing=False; self.normal_owned=False
        self.recover_last=0.; self.recover_pair=None; self.warn_hits=0; self.warn_last={}; self.warn_previous=None
        self.warn_score=0.; self.warn_ms=0.; self.warn_box=None; self.warn_frame=None
        self.compass_roi=None; self.reset_rescue_signal()
        self.rescue_progress=False; self.rescue_best=None; self.rescue_motion=False
        self.recover_attempts=0; self.recover_charge_started=False; self.rescue_full_requested=False
        self.search_context=None; self.search_since=None; self.search_steps=0; self.search_active=False; self.search_stage=None; self.search_skipped=set()
        self.search_log=-1e9
        self.reset_lighthouse()

    def reset_lighthouse(self):
        previous=getattr(self,'optical_lighthouse',None)
        if previous:previous.close('context reset')
        self.optical_lighthouse=None
        self.lighthouse_context=None; self.lighthouse_active=False; self.lighthouse_round=0
        self.lighthouse_phase='yaw'; self.lighthouse_best=None; self.lighthouse_progress_at=None
        self.lighthouse_missing_since=None; self.lighthouse_guard_at=-1e9
        self.lighthouse_blocked_since=None; self.lighthouse_block_reason=''
        self.lighthouse_brightness=None; self.lighthouse_log_at=-1e9
        self.lighthouse_clear_since=None; self.lighthouse_clear_samples=0; self.lighthouse_clear_last=-1e9

    def lighthouse_context_check(self,now):
        context=(self.origin,self.target,self.started)
        if self.lighthouse_context!=context:
            self.reset_lighthouse(); self.lighthouse_context=context; self.lighthouse_progress_at=now

    def lighthouse_observe(self,now,stable,off):
        self.lighthouse_context_check(now)
        if stable and off:
            self.lighthouse_missing_since=None
            error=max(abs(off['yaw']),abs(off['pit']))
            if self.lighthouse_best is None or error<self.lighthouse_best-2.:
                self.lighthouse_best=error; self.lighthouse_progress_at=now
        elif self.lighthouse_missing_since is None:self.lighthouse_missing_since=now
        return ((self.lighthouse_missing_since is not None and now-self.lighthouse_missing_since>=SEARCH_DELAY)
                or now-self.lighthouse_progress_at>=LIGHTHOUSE_STALL)

    def lighthouse_transition(self):
        d=self.status(); ship=getattr(self.ap.jn,'ship',{})
        if self.force_seen_jump or (d and d['Flags']&FlagsFsdJump) or ship.get('status')=='starting_hyperspace' or (self.target and ship.get('cur_star_system')==self.target):
            self.force_seen_jump=True; return True
        return False

    def lighthouse_permitted(self):
        # Ownership is distinct from permission to move. A bright view or a
        # broken camera is a task for Lighthouse, not an optical takeover veto.
        if not self.positioned or not self.owned or not self.forced or not self.force_confirmed or self.committed or self.force_seen_jump:return False
        if not self.afc.options.get('warning_rescue',True) or getattr(getattr(self.afc,'auto_recovery',None),'failsafe',False):return False
        if self.refueling:return False
        sr=getattr(self.afc,'star_recovery',None)
        if sr and sr.active:return False
        return self.lighthouse_guard()

    def lighthouse_due(self,now):
        return ((self.lighthouse_missing_since is not None and now-self.lighthouse_missing_since>=SEARCH_DELAY)
                or (self.lighthouse_progress_at is not None and now-self.lighthouse_progress_at>=LIGHTHOUSE_STALL))

    def lighthouse_guard(self,generation=None):
        if self.lighthouse_transition():return False
        if not getattr(self.ap,'fsd_assist_enabled',False) or getattr(self.ap,'terminate',False) or (self.watch_event and self.watch_event.is_set()):
            self.lighthouse_block_reason='manual stop / shutdown';return False
        # Independent game-state checks; no normal recovery policy or watchdog timer.
        if self.force_error:
            self.lighthouse_block_reason='terminal error';return False
        d=self.status()
        if d is None:
            self.lighthouse_block_reason='status unavailable';return False
        f,f2=d['Flags'],d['Flags2']
        ship=dict(getattr(self.ap.jn,'ship',{}))
        if ship.get('cur_star_system')!=self.origin or ship.get('target')!=self.target:
            self.lighthouse_block_reason='route changed';return False
        if (d.get('Destination') or {}).get('Name')!=self.target:
            self.lighthouse_block_reason='destination not confirmed';return False
        if f&(FlagsOverHeating|FlagsBeingInterdicted|FlagsIsInDanger|FlagsLowFuel):
            self.lighthouse_block_reason='game hazard flags %s'%f;return False
        if self.refueling or not self.safe_flags(d) or f&FlagsFsdMassLocked:
            self.lighthouse_block_reason='cockpit/flight flags blocked: %s/%s focus=%s'%(f,f2,d.get('GuiFocus'));return False
        if not (f&FlagsFsdCharging and f2&Flags2FsdHyperdriveCharging):
            self.lighthouse_block_reason='charge not confirmed';return False
        if getattr(getattr(self.afc,'calibration',None),'busy',False):
            self.lighthouse_block_reason='manual calibration active';return False
        import win32gui
        hwnd=win32gui.FindWindow(None,'Elite - Dangerous (CLIENT)')
        if not hwnd or win32gui.GetForegroundWindow()!=hwnd:
            self.lighthouse_block_reason='Elite not foreground';return False
        if generation is not None and self.ap.scr.capture_source.generation!=generation:
            self.lighthouse_block_reason='capture generation changed';return False
        if getattr(self.afc,'health',None):self.afc.health.beat('Flight stage')
        self.lighthouse_block_reason='';return True

    def lighthouse_step(self,now):
        """Exclusive route-worker optical rescue; no FSD toggle or global deadline."""
        if self.lighthouse_transition():return False
        if not self.lighthouse_active:
            if not self.lighthouse_permitted():return False
            from EDAPLighthouseSearch import LighthouseSearch
            with self.watch_lock:
                self.optical_lighthouse=LighthouseSearch(self)
                self.lighthouse_active=True;self.search_active=False
                self.watch_reset('Inactive - Lighthouse owns flight')
            self.afc.log('LIGHTHOUSE: exclusive takeover; watchdog worker retired')
        try:self.optical_lighthouse.step(now)
        except Exception as exc:
            logging.getLogger(__name__).exception('Lighthouse optical search failed')
            self.fail_lighthouse('internal exception: '+str(exc))
        return False

    def watch_log(self,msg):
        self.afc.log("FSD: WATCHDOG "+msg)

    def watch_left(self,now=None):
        since,paused=self.watch_since,self.watch_paused
        if since is None: return None
        end=paused if paused is not None else (time.monotonic() if now is None else now)
        return max(0,math.ceil(self.afc.options["watchdog_seconds"]-(end-since)))

    def watch_pause(self,reason):
        if self.watch_since is not None and self.watch_paused is None:
            self.watch_paused=time.monotonic(); self.watch_state="Paused: "+reason
            self.watch_log(f"PAUSED: {reason}; {self.watch_left()}s remaining")

    def watch_resume(self,reason):
        if self.watch_paused is not None:
            self.watch_since+=time.monotonic()-self.watch_paused; self.watch_paused=None
            self.watch_state="Fallback straight flight" if self.recovery else "Hard timeout running"
            self.watch_log(f"RESUMED: {reason}; {self.watch_left()}s remaining")

    def watch_arm(self,context,reason):
        self.watch_context=context; self.watch_since=time.monotonic(); self.watch_paused=None
        self.watch_candidate=None; self.watch_progress=self.watch_left()//30
        self.watch_state="Fallback straight flight" if self.recovery else "Hard timeout running"
        self.afc.stats.add('watchdog_starts')
        self.watch_log(f"START: {self.watch_left()}s; reason={reason}; system={context[0]}; target={context[1]}")

    def watch_reset(self,reason='Waiting for straight flight'):
        # Call under lock when the worker is active.
        if self.watch_since is not None:
            self.watch_log(f"RESET: {reason}; {self.watch_left()}s remaining")
        self.watch_since=None; self.watch_candidate=None; self.watch_context=None
        self.watch_paused=None; self.watch_progress=None; self.watch_capture_since=None
        self.watch_state=reason

    def watch_begin(self):
        with self.watch_lock:
            if self.watch_event: self.watch_event.set()
            self.watch_reset(); self.forced=False; self.force_error=None; self.force_confirmed=False
            self.recovery=False; self.force_seen_jump=False; self.force_seen_charge=False; self.preparing=False; self.normal_owned=False
            event=threading.Event(); self.watch_event=event
            self.watch_thread=threading.Thread(target=self._watch_loop,args=(event,),name='AFC-FSD-Watchdog',daemon=True)
            self.watch_thread.start()

    def watch_stop_signal(self):
        # UI stop cannot wait on a lock held by the route worker (Tk callbacks).
        event=self.watch_event
        if event: event.set()

    def watch_end(self):
        # Invalidate the worker before ordinary jump() can send its key. No join needed.
        with self.watch_lock:
            if self.watch_event: self.watch_event.set()
            self.watch_event=None
            if self.watch_since is not None and not self.force_error:
                self.watch_log(f'CANCELLED: route/alignment ended; {self.watch_left()}s remaining')
            if not self.force_error: self.watch_reset('Inactive')
            if getattr(self,'optical_lighthouse',None):self.optical_lighthouse.close(self.force_error or 'route worker ended')
            self.lighthouse_active=False

    def _watch_loop(self,event):
        while not event.wait(.10):
            try:
                if self.afc.health:self.afc.health.beat("FSD Watchdog")
                with self.watch_lock:
                    if event is not self.watch_event or event.is_set() or getattr(self,'lighthouse_active',False): return
                    self.watch_tick()
            except Exception as exc:
                logging.getLogger(__name__).exception('AFC watchdog failed')
                with self.watch_lock:
                    if event is self.watch_event and not getattr(self,'lighthouse_active',False):
                        self.fail_watch('worker exception: '+str(exc))
                return

    def progress_begin(self):
        self.progress=AlignmentProgress(time.monotonic())

    def progress_handoff(self):
        # Only the existing route worker enters fallback; never create a second FSD sender.
        if not self.progress or not self.positioned or self.owned or self.recovery or self.forced or not self.afc.options['watchdog_enabled'] or not getattr(self.ap,'fsd_assist_enabled',False) or getattr(getattr(self.afc,'auto_recovery',None),'failsafe',False):return False
        if not self.progress.due(time.monotonic()):return False
        from EDAPCapture import UnsafeRecovery
        try:ship=self.ap._afc_recovery_context(require_safe=True)
        except UnsafeRecovery:return False
        if not self.scoop_gate(self.status(),ship):return False
        self.progress_recovery=True
        self.watch_log('ALIGNMENT STALLED: 60s without meaningful angular progress')
        return self.fallback_wait('alignment progress stalled')

    def watch_observe(self,off):
        # Called on the route worker, reusing recognition results. Never recapture.
        if getattr(getattr(self.afc,'auto_recovery',None),'failsafe',False):return
        if not self.watch_event or self.watch_event.is_set(): return
        with self.watch_lock:
            if self.progress and self.fine and self.positioned and not self.owned and not self.recovery and not self.refueling:self.progress.observe(off,time.monotonic())
            if not self.afc.options['watchdog_enabled'] or not self.fine or self.owned or self.forced or self.force_error: return
            if not self.positioned or self.refueling or self.ap.speed_demand not in ('SCSpeed50','SCSpeed100'): return
            if self.watch_since is not None: return  # missing/noisy optical samples cannot extend a running deadline
            if not off or off.get('tar_behind') or off.get('tar_occ'): self.watch_candidate=None; return
            if off.get('afc_nav_good'):
                y,p=off.get('afc_nav_yaw'),off.get('afc_nav_pit')
            elif self.afc.credible(off) and not off.get('afc_conflict'):
                y,p=off.get('yaw'),off.get('pit')
            else: self.watch_candidate=None; return
            if y is None or p is None or math.hypot(y,p)>5: self.watch_candidate=None; return
            ship=dict(getattr(self.ap.jn,'ship',{})); d=self.status()
            context=(ship.get('cur_star_system'),ship.get('target'))
            if not all(context) or context[0]==context[1] or not self.safe_flags(d) or not self.scoop_gate(d,ship) or (d.get('Destination') or {}).get('Name')!=context[1] or d['Flags']&(FlagsFsdCharging|FlagsFsdJump):
                self.watch_candidate=None; return
            now=time.monotonic()
            prev=self.watch_candidate
            if not prev or prev[0]!=context or math.hypot(y-prev[2],p-prev[3])>2:
                self.watch_candidate=(context,now,y,p); return
            if now-prev[1]<.4: return
            self.watch_arm(context,"stable forward flight")

    def watch_tick(self):
        if getattr(self,'lighthouse_active',False):
            return
        if getattr(getattr(self.afc,'auto_recovery',None),'failsafe',False):return
        recovery=getattr(self.afc,"star_recovery",None)
        if recovery and (recovery.active or recovery.detect()):return
        # Uses the journal's existing snapshot, not its non-thread-safe file reader.
        if self.force_error or (self.watch_event and self.watch_event.is_set()): return
        started=getattr(self.afc,'recognition_started',None)
        if started is not None and time.monotonic()-started>10 and time.monotonic()-getattr(self,'stall_logged',0)>10:
            self.stall_logged=time.monotonic(); self.watch_log(f'RECOGNITION STALL: running {self.stall_logged-started:.1f}s')
        if self.forced:
            if self.force_confirmed:
                d=self.status(); ship=dict(getattr(self.ap.jn,'ship',{}))
                if d and d['Flags']&FlagsFsdJump or ship.get('status')=='starting_hyperspace': self.force_seen_jump=True
                # Route worker refreshes journal and verifies terminal state; this worker
                # only latches the faster jump flag, not stale arrival/failure assumptions.
            return
        if self.preparing: return
        if self.owned:
            self.watch_pause('FSD charging/requested'); return
        if not getattr(self.ap,'fsd_assist_enabled',False) or not self.afc.options['watchdog_enabled']:
            self.watch_reset('Inactive'); return
        if self.watch_since is None: return
        source=getattr(getattr(self.ap,'scr',None),'capture_source',None)
        if source and hasattr(source,'watchdog_available') and not source.watchdog_available():
            if self.watch_capture_since is None:self.watch_capture_since=time.monotonic()
            self.watch_pause('WGC capture unavailable/recovering')
            limit=getattr(self,'recovery_policy',{}).get('watchdog_capture_wait',12)
            if time.monotonic()-self.watch_capture_since>limit:self.fail_watch(f'WGC capture unavailable for over {limit:g}s')
            return
        self.watch_capture_since=None
        ship=dict(getattr(self.ap.jn,'ship',{})); d=self.status()
        context=(ship.get('cur_star_system'),ship.get('target'))
        if context!=self.watch_context:
            self.watch_reset('Target/system changed'); return
        if self.refueling or (bool(d['Flags']&FlagsScoopingFuel) if d else ship.get('is_scooping')):
            self.watch_reset('Refueling'); return
        if d and (d['Flags']&(FlagsFsdCharging|FlagsFsdJump) or d['Flags2']&Flags2FsdHyperdriveCharging) or ship.get('status')=='starting_hyperspace':
            self.watch_pause('FSD already active'); return
        self.watch_resume('FSD idle')
        if self.ap.speed_demand not in ('SCSpeed50','SCSpeed100'):
            self.watch_reset('Not flying forward'); return
        left=self.watch_left()
        if left>0:
            if left//30 != self.watch_progress:
                self.watch_progress=left//30; self.watch_log(f'RUNNING: {left}s remaining')
            return
        # At zero: NO optical, brightness, angle, masslock or heat gate. A fresh game
        # status and same selected hyperspace destination prevent unintended toggles/menu input.
        # Unknown status cannot safely distinguish charge already active from idle.
        if (not d or not d['Flags']&FlagsSupercruise or not d['Flags']&FlagsInMainShip or d.get('GuiFocus')!=0 or
                (d.get('Destination') or {}).get('Name')!=context[1] or d['Flags2']&Flags2FsdScoActive):
            self.watch_state='00:00 - status/destination not confirmed'
            if time.monotonic()-self.watch_since>self.afc.options['watchdog_seconds']+5:
                self.fail_watch('status/destination not confirmed at timeout; no key sent')
            return
        if not getattr(self.ap,'fsd_assist_enabled',False) or (self.watch_event and self.watch_event.is_set()): return
        if source and hasattr(source,'watchdog_available') and not source.watchdog_available():
            self.watch_pause('WGC capture unavailable/recovering');return
        if self.startup_positioned or self.progress_recovery:
            # New start/stall path must still have a safe cockpit and idle FSD at expiry.
            import win32gui
            hwnd=win32gui.FindWindow(None,'Elite - Dangerous (CLIENT)')
            foreground=bool(hwnd and win32gui.GetForegroundWindow()==hwnd)
            safe=self.safe_flags(d); scoop=self.scoop_gate(d,ship)
            if not foreground or not safe or not scoop:
                self.fail_watch('startup/stall recovery safety check failed; foreground=%s safe_flags=%s scoop_gate=%s flags=%s/%s focus=%s; no FSD key sent'%(foreground,safe,scoop,d['Flags'],d['Flags2'],d.get('GuiFocus')));return
        self.forced=True; self.attempted=True; self.owned=True; self.committed=False
        self.origin,self.target=context; self.started=time.monotonic()
        self.watch_state='FSD requested'; self.reason='WATCHDOG: HARD TIMEOUT - FSD requested (optical gates bypassed)'
        self.afc.stats.add('watchdog_expired')
        self.watch_log('EXPIRED: one final FSD request')
        logging.getLogger(__name__).warning('AFC: %s',self.reason)
        try:
            self.ap.stop_sco_monitoring()
            # Claim before sending, so route worker cannot toggle a second time.
            self.ap.keys.send('HyperSuperCombination')
            if not getattr(self.ap,'fsd_assist_enabled',False): return
            self.ap.speed_demand='SCSpeed100'
            self.ap.keys.send('SetSpeed100',hold=1)
            deadline=time.monotonic()+5
            while time.monotonic()<deadline:
                if not getattr(self.ap,'fsd_assist_enabled',False): return
                d=self.status()
                if d and (d['Flags']&FlagsFsdJump or (d['Flags']&FlagsFsdCharging and d['Flags2']&Flags2FsdHyperdriveCharging)):
                    self.force_confirmed=True; self.force_seen_charge=True; self.watch_state='FSD charging'; self.watch_log('FSD CHARGING CONFIRMED'); return
                time.sleep(.10)
            self.fail_watch('FSD not confirmed; no second toggle')
        except Exception as exc:
            self.fail_watch('FSD send error: '+str(exc))

    def motion(self,key,hold,deg,axis):
        if getattr(self.afc.ap,"fsd_assist_enabled",False):self.afc.star_recovery.check()
        # Serialize only an actual steering key pulse, not image recognition.
        with self.watch_lock:
            if getattr(self.ap,'fsd_assist_enabled',False) and (self.force_error or self.recovery or (self.owned and (self.forced or key=='SetSpeed50'))): return False
            if self.watch_event and not self.owned and abs(deg)>(15 if axis=='roll' else 5):
                self.watch_reset('Larger steering maneuver')
            self.ap.keys.send(key,hold=hold); return True

    def recovery_status(self,charged):
        if not getattr(self.ap,'fsd_assist_enabled',False) or self.force_error or (self.watch_event and self.watch_event.is_set()): return None
        d=self.status(); ship=dict(getattr(self.ap.jn,'ship',{}))
        if not self.safe_flags(d) or self.refueling or ship.get('status')=='starting_hyperspace': return None
        context=(self.origin,self.target) if charged else self.watch_context
        if not context or (ship.get('cur_star_system'),ship.get('target'))!=context or (d.get('Destination') or {}).get('Name')!=context[1]: return None
        if d['Flags']&FlagsFsdJump: return None
        active=bool(d['Flags']&FlagsFsdCharging or d['Flags2']&Flags2FsdHyperdriveCharging)
        if charged!=active or (not charged and (d['Flags']&FlagsFsdCharging or d['Flags2']&Flags2FsdHyperdriveCharging)): return None
        return d

    def scan_warning(self):
        if getattr(getattr(self.afc,'auto_recovery',None),'failsafe',False):return False
        if not self.afc.options.get('warning_rescue',True) or not hasattr(self.ap,'scr'): return False
        t=time.monotonic(); scr=self.ap.scr
        radius=self.afc.options.get('warning_radius',14)/100.
        # Preferred location is learned in memory per ship; expand to full configured ROI on miss.
        w,h=scr.get_screen_size(); center=(.50,.355)
        key=getattr(self.ap,'current_ship_type',None)
        last=self.warn_last.get(key)
        regions=[]
        if last:
            x,y=last; regions.append((max(0,x-.055),max(0,y-.065),min(1,x+.055),min(1,y+.065)))
        regions.append((max(0,center[0]-radius),max(0,center[1]-radius),min(1,center[0]+radius),min(1,center[1]+radius)))
        best=0.; box=None; frame=None; position=None
        for rect in regions:
            im=scr.get_screen_rect_pct(rect)
            if im is None: continue
            score,b=warning_triangle(im,720./h)
            if score>best and b:
                best,box,frame=score,b,im
                position=(rect[0]+(b[0]+b[2])/2/w,rect[1]+(b[1]+b[3])/2/h)
            if score>=.78 and b: break
        self.warn_score=best; self.warn_box=box; self.warn_ms=(time.monotonic()-t)*1000
        self.warn_frame=(time.monotonic(),frame[:,:,:3].copy(),box,best) if frame is not None else None
        if best>=.78 and position:
            consistent=self.warn_previous is not None and math.hypot(position[0]-self.warn_previous[0],position[1]-self.warn_previous[1])<.055
            self.warn_hits=self.warn_hits+1 if consistent else 1
            self.warn_previous=position
            if self.warn_hits>=2: self.warn_last[key]=position
        else: self.warn_hits=0; self.warn_previous=None
        if self.warn_hits==2: self.watch_log(f'WARNING TRIANGLE confirmed; score={best:.2f}; {self.warn_ms:.1f}ms')
        return self.warn_hits>=2

    def reset_rescue_signal(self):
        self.rescue_signal=None;self.rescue_signal_context=None
        self.pulse=CompassPulse();self.pulse_last=-1e9;self.pulse_locate=-1e9
        self.warning_last=-1e9;self.warning_misses=0;self.signal_log=-1e9
        self.warn_hits=0;self.warn_previous=None

    def remember_compass(self,rect,quad,shape,confidence):
        # Use the already detected compass bounding box within the configured ROI.
        if confidence<.70:return
        h,w=shape[:2]; l,t,r,b=rect
        x0,y0,x1,y1=quad.left,quad.top,quad.right,quad.bottom
        if not (0<=x0<x1<=w and 0<=y0<y1<=h and min(x1-x0,y1-y0)>=12):return
        box=(l+(r-l)*x0/w,t+(b-t)*y0/h,l+(r-l)*x1/w,t+(b-t)*y1/h)
        self.compass_roi=(time.monotonic(),getattr(self.ap,'current_ship_type',None),tuple(rect),self.ap.scr.get_screen_size(),box)

    def rescue_signal_ready(self,now):
        # Existing checkbox governs both rescue signals. No persistent sampling.
        if not self.afc.options.get('warning_rescue',True):
            self.reset_rescue_signal();return False
        if not self.owned or self.committed or getattr(self,'force_seen_jump',False):
            self.reset_rescue_signal();return False
        context=(self.origin,self.target,self.started)
        if self.rescue_signal_context!=context:
            self.reset_rescue_signal();self.rescue_signal_context=context
        if self.rescue_signal:return True
        if now-self.warning_last>=1.:
            self.warning_last=now
            if self.scan_warning():
                self.rescue_signal='triangle'
                self.watch_log('ALIGNMENT SIGNAL: warning triangle confirmed; latched for this charge')
                return True
            self.warning_misses+=1
        if not self.forced or self.warning_misses<2:return False
        # Fallback only after the primary detector missed. Capture a tiny ROI at ~6 Hz.
        source=getattr(self.ap.scr,'capture_source',None)
        if source and not source.watchdog_available():
            self.pulse=CompassPulse();return False
        if now-self.pulse_last<.15:return False
        self.pulse_last=now
        roi=self.compass_roi
        rect=tuple(self.ap.scrReg.reg_pct['compass']['rect'])
        size=self.ap.scr.get_screen_size()
        if not roi or now-roi[0]>30 or roi[1]!=getattr(self.ap,'current_ship_type',None) or roi[2]!=rect or roi[3]!=size:
            self.pulse=CompassPulse()
            if now-self.pulse_locate>=3.:
                self.pulse_locate=now
                # One ordinary localization pass; not a steering request.
                t=time.monotonic()
                try:self.ap.get_nav_offset(self.ap.scrReg)
                finally:self.afc.performance.record('compass',t)
            if now-self.signal_log>=10.:
                self.signal_log=now;self.watch_log('WAIT ALIGNMENT SIGNAL: compass location not confirmed')
            return False
        image=self.ap.scr.get_screen_rect_pct(roi[4])
        if self.pulse.observe(image,time.monotonic()):
            self.rescue_signal='compass pulse'
            self.watch_log('ALIGNMENT SIGNAL: compass pulse confirmed; latched for this charge')
            return True
        if now-self.signal_log>=10.:
            self.signal_log=now
            self.watch_log(f'WAIT ALIGNMENT SIGNAL: triangle={self.warn_score:.2f}; compass phase changes={len(self.pulse.transitions)}')
        return False

    def recovered_brightness_ok(self,off):
        sample=off.get('afc_sun') if off else None
        if not sample or time.monotonic()-sample[0]>2.5: return False
        percent=bright_percent(sample[1],self.brightness_threshold())
        return percent is not None and percent<=self.afc.options['star_area']

    def search_permitted(self):
        # The supervisor needs no optical direction or warning symbol. Confirm
        # only ownership, game state, capture and independent hazards.
        if not self.owned or not self.forced or not self.force_confirmed or self.committed or self.force_seen_jump:return False
        if not self.afc.options.get('warning_rescue',True) or getattr(getattr(self.afc,'auto_recovery',None),'failsafe',False):return False
        d=self.recovery_status(True)
        if not d or not (d['Flags']&FlagsFsdCharging and d['Flags2']&Flags2FsdHyperdriveCharging):return False
        if getattr(self.ap,'terminate',False) or getattr(getattr(self.afc,'calibration',None),'busy',False):return False
        sr=getattr(self.afc,'star_recovery',None)
        if sr and (sr.active or sr.detect()):return False
        source=getattr(getattr(self.ap,'scr',None),'capture_source',None)
        return bool(source and source.watchdog_available())

    def search_brightness(self):
        image=self.ap.scrReg.capture_region_percent(self.ap.scr,'sun')
        if image is None or not image.size:return None
        gray=cv2.cvtColor(image[:,:,:3],cv2.COLOR_BGR2GRAY)
        return 100.*float(np.count_nonzero(gray>self.brightness_threshold()))/gray.size

    def search_throttle(self,percent,key):
        # Dedicated route-worker path bypasses ordinary 50% suppression only
        # while the confirmed watchdog charge owns steering. No FSD key.
        with self.watch_lock:
            if not self.search_permitted():return False
            if key not in self.ap.keys.keys:return False
            generation=self.ap.scr.capture_source.generation
            elapsed=self.ap.keys.recovery_pulse(key,.20,lambda:self.search_permitted() and self.ap.scr.capture_source.generation==generation)
            if elapsed<=0:return False
            self.ap.speed_demand='SCSpeed'+str(percent)
            self.recover_pair=None
            self.recover_last=time.monotonic()+SEARCH_SETTLE-1.
            self.watch_log('CRAZY IVAN: throttle %d%% requested; FSD unchanged'%percent)
            return True

    def search_step(self,now,previous,off):
        context=(self.origin,self.target,self.started)
        if self.search_context!=context:
            self.search_context=context;self.search_since=None;self.search_steps=0;self.search_active=False;self.search_stage=None;self.search_skipped=set()
        if not self.search_permitted():
            self.search_since=None
            return
        if self.search_since is None:self.search_since=now
        if now-self.search_since<SEARCH_DELAY and not self.search_active:return
        # Wait for the second valid observation before reacquiring control.
        if stable_recovery(off,off) and not stable_recovery(previous,previous):return
        if not self.search_active:
            self.search_active=True
            self.watch_log('CRAZY IVAN: supervisor takeover; direction unavailable; unlimited sweeps; FSD retained')
        # A bright object directly ahead blocks this exploratory movement,
        # not the ongoing charge. Independent of target/compass matching.
        brightness=self.search_brightness()
        if brightness is None or brightness>self.afc.options['star_area']:
            self.watch_state='Crazy Ivan paused: sun brightness'
            if now-self.search_log>=10.:
                self.search_log=now
                self.watch_log('CRAZY IVAN PAUSED: independent sun-region brightness %s; limit %.2f%%'%('unavailable' if brightness is None else '%.2f%%'%brightness,self.afc.options['star_area']))
            return
        stages=[(p,k) for p,k in SEARCH_THROTTLES if k in self.ap.keys.keys]
        for p,k in SEARCH_THROTTLES:
            if k not in self.ap.keys.keys and k not in self.search_skipped:
                self.search_skipped.add(k);self.watch_log('CRAZY IVAN: %d%% skipped; missing keyboard binding %s'%(p,k))
        if not stages or not any(p==100 for p,k in stages):
            self.watch_state='Crazy Ivan paused: missing full throttle binding';return
        cycle,step=divmod(self.search_steps,SEARCH_MAX_STEPS)
        percent,throttle=stages[cycle%len(stages)]
        if self.search_stage!=cycle or self.ap.speed_demand!='SCSpeed'+str(percent):
            if self.ap.speed_demand!='SCSpeed'+str(percent):
                if not self.search_throttle(percent,throttle):return
                self.search_stage=cycle
                self.watch_state='Crazy Ivan: cycle %d; settling %d%% throttle'%(cycle+1,percent)
                return
            self.search_stage=cycle
        axis,key,angle=search_pattern(cycle,step)
        rate=self.afc.effective_rate(axis,angle)
        # 25/75 profiles may not exist: estimate from closest calibrated
        # profile, but never save these estimates as learned measurements.
        if not rate and percent in (25,75):
            from EDAPAFC import rate_at
            rate=rate_at(self.afc.effective_curve(axis,speed='SCSpeed50'),angle)
        rate=rate or (25. if axis=='pit' else 15.)
        if not math.isfinite(rate) or rate<=0:return
        hold=max(.05,min(2.,angle/rate))
        with self.watch_lock:
            if not self.search_permitted():return
            generation=self.ap.scr.capture_source.generation
            elapsed=self.ap.keys.recovery_pulse(key,hold,lambda:self.search_permitted() and self.ap.scr.capture_source.generation==generation)
            if elapsed<=0:return
            self.search_steps+=1
            self.recover_pair=None
            self.watch_state='Crazy Ivan: cycle %d | %d%% | %s %d/%d'%(cycle+1,percent,axis,step+1,SEARCH_MAX_STEPS)
            self.watch_log('CRAZY IVAN: cycle=%d throttle=%d%% step=%d/%d %s %.2fs; estimated %.1fdeg; brightness %.2f%%; FSD unchanged'%(cycle+1,percent,step+1,SEARCH_MAX_STEPS,key,elapsed,rate*elapsed,brightness))
            self.recover_last=time.monotonic()

    def recover_step(self,charged=False):
        """Route worker only: bounded steering, no FSD toggle, no learning."""
        now=time.monotonic()
        if getattr(self,'recover_charged',None)!=charged:
            self.recover_charged=charged; self.recover_pair=None; self.warn_hits=0; self.warn_previous=None
            self.rescue_best=None; self.rescue_motion=False; self.rescue_full_requested=False
            self.reset_rescue_signal()
        if getattr(self,'lighthouse_active',False):
            return self.lighthouse_step(now)
        if not self.recovery_status(charged):
            if charged and now-getattr(self,'status_block_log',-1e9)>=10.:
                self.status_block_log=now;self.watch_log('WAIT REALIGNMENT: flight status not confirmed')
            self.recover_pair=None;self.search_since=None;self.reset_rescue_signal();return False
        lighthouse_ready=bool(charged and self.afc.options.get('lighthouse_enabled',False) and self.lighthouse_permitted())
        if lighthouse_ready:
            self.lighthouse_context_check(now)
            source=self.ap.scr.capture_source
            if not source.watchdog_available():
                if self.lighthouse_observe(now,False,None):return self.lighthouse_step(now)
                return False
            if self.lighthouse_due(now):return self.lighthouse_step(now)
        if charged:
            signal=self.rescue_signal_ready(now)
            if not signal and not self.search_permitted() and not lighthouse_ready:
                self.recover_pair=None;self.search_since=None;return False
        if now-self.recover_last<(1.0 if charged else 2.0):return False
        self.recover_last=now
        if charged and signal and not self.search_active and (not getattr(self,'rescue_full_requested',False) or self.ap.speed_demand!='SCSpeed100'):
            with self.watch_lock:
                if not self.owned or not self.recovery_status(True): return False
                self.ap.set_throttle_100()
                self.rescue_full_requested=True
                self.watch_log('FULL THROTTLE: confirmed alignment signal; 100% requested, FSD unchanged')
        if not hasattr(self.ap,'get_compass_target_offset'): return False
        # Force recognition during fallback even after mnvr_to_target() cleared afc.active.
        old=self.afc.active; self.afc.active=True
        try: off=self.ap.get_compass_target_offset()
        finally: self.afc.active=old
        if off and not off.get('tar_occ') and not self.afc.credible(off) and off.get('afc_nav_conf',0)>=.80:
            # A strong compass may steer even when the independent target matcher disagrees.
            # It must never be used as proof that the real target is centered.
            off=dict(off,used_nav=True,used_tar=False,afc_conflict=False,afc_trusted=False,afc_target_good=False,
                     yaw=off.get('afc_nav_yaw'),pit=off.get('afc_nav_pit'),tar_behind=off.get('afc_nav_behind',False))
        previous=self.recover_pair; self.recover_pair=off
        stable=stable_recovery(previous,off)
        # Only for the new guarded start/stall path: use learned compass confidence
        # with stricter pair agreement, no conflict, no behind/occluded target.
        if not stable and (self.startup_positioned or self.progress_recovery or (charged and self.forced and self.rescue_signal)) and self.afc.vision.enabled():
            stable=paired_recovery_compass(previous,off,self.afc.vision.compass_threshold)
        if charged and self.forced and self.force_confirmed and self.afc.options.get('lighthouse_enabled',False):
            if self.lighthouse_observe(now,stable,off) and self.lighthouse_permitted():
                return self.lighthouse_step(now)
        if not stable:
            if charged and now-self.signal_log>=10.:
                self.signal_log=now
                def brief(x):
                    if not x:return None
                    return {k:x.get(k) for k in ('pit','yaw','used_nav','used_tar','tar_behind','tar_occ','afc_conflict','afc_nav_conf','afc_trusted','afc_target_good','afc_nav_good')}
                self.watch_log('WAIT REALIGNMENT: no reliable direction pair; signal=%s previous=%s current=%s'%(self.rescue_signal,brief(previous),brief(off)))
            if charged and self.forced and not self.afc.options.get('lighthouse_enabled',False):self.search_step(now,previous,off)
            return False
        if self.search_active or (charged and self.forced and self.ap.speed_demand!='SCSpeed100'):
            # First restore jump throttle, then reacquire a fresh direction pair
            # after the throttle/profile change. No competing steering.
            if self.ap.speed_demand!='SCSpeed100':
                if self.search_throttle(100,'SetSpeed100'):
                    self.search_active=False;self.search_stage=None;self.search_since=time.monotonic()
                    self.watch_state='Crazy Ivan: reference found; restore jump throttle'
                    self.watch_log('CRAZY IVAN: confirming fresh direction after throttle restoration')
                return False
            self.watch_log('CRAZY IVAN: reliable direction reacquired; return steering; FSD unchanged')
            self.search_active=False;self.search_stage=None
        self.search_since=None
        error=max(abs(off['yaw']),abs(off['pit']))
        if charged and self.rescue_motion and self.rescue_best is not None and error < self.rescue_best-3:
            self.rescue_progress=True; self.rescue_best=error
        if self.rescue_best is None: self.rescue_best=error
        if not charged and not off.get('tar_behind') and self.afc.credible(off) and off.get('used_tar') and error<=1. and self.recovered_brightness_ok(off):
            self.watch_log('REACQUIRED: stable target; normal charge permitted')
            return True
        if error<=.65: return False
        axis='pit' if abs(off['pit'])>=abs(off['yaw']) else 'yaw'; deg=off[axis]
        rate=self.afc.effective_rate(axis,deg) or (25. if axis=='pit' else 15.)
        hold=max(.035,min(.45,abs(deg)/max(1.,rate)*.55))
        keys=('PitchUpButton','PitchDownButton') if axis=='pit' else ('YawRightButton','YawLeftButton')
        with self.watch_lock:
            if not self.recovery_status(charged) or (not charged and (self.forced or self.owned or self.watch_left()==0)): return False
            self.ap.keys.send(keys[0 if deg>0 else 1],hold=hold)
            self.recover_attempts+=1
            if charged:
                if not self.rescue_motion: self.afc.stats.add('warning_recoveries')
                self.rescue_motion=True; self.watch_state='FSD '+str(self.rescue_signal or 'reference reacquired')+': forced alignment'
            else: self.watch_state='Fallback: target reacquisition'
            self.watch_log(f'REALIGN {axis} {deg:+.2f}deg; {hold:.3f}s; charged={charged}; warning={self.warn_score:.2f}')
        return False

    def timer_snapshot(self,now=None):
        ship=getattr(getattr(self.ap,'jn',None),'ship',{})
        stamp=ship.get('afc_arrival_epoch')
        elapsed=max(0,int(time.time()-stamp)) if isinstance(stamp,(float,int)) else None
        if self.force_error: return elapsed,None if getattr(self,'lighthouse_active',False) else (0 if self.forced else self.watch_left(now)),self.force_error
        if getattr(self,'lighthouse_active',False):return elapsed,None,self.watch_state
        if self.forced: return elapsed,0,self.watch_state
        if not getattr(self.ap,'fsd_assist_enabled',False): return elapsed,None,'Inactive'
        if not self.afc.options['watchdog_enabled']: return elapsed,None,'Disabled'
        return elapsed,self.watch_left(now),self.watch_state

    def fail_lighthouse(self,reason):
        if self.force_error:return
        self.force_error='LIGHTHOUSE FAILED: '+reason
        self.watch_state=self.force_error
        self.afc.log(self.force_error+'; route stop; no further automatic FSD request')
        if getattr(self,'optical_lighthouse',None):self.optical_lighthouse.close(reason)

    def fail_watch(self,reason):
        if getattr(self,'lighthouse_active',False):
            self.fail_lighthouse(reason);return
        if self.force_error: return
        if self.forced: self.afc.stats.add('watchdog_failed')
        self.force_error='WATCHDOG FAILED: '+reason
        self.watch_state=self.force_error
        self.watch_log('FAILED: '+reason+'; route stop; no further automatic FSD request')
        if getattr(self,'optical_lighthouse',None):self.optical_lighthouse.close(reason)

    def stop_after_failure(self):
        # Route worker only. Never issue a second FSD toggle. Avoid key input in menus/hyperspace.
        d=self.status()
        if d and d['Flags']&FlagsSupercruise and d['Flags']&FlagsInMainShip and not d['Flags']&FlagsFsdJump and d.get('GuiFocus')==0:
            self.ap.set_throttle_0()
            self.watch_log('STOP: throttle zero requested')
        else: self.watch_log('STOP: throttle zero not sent (flight status not confirmed)')
        if d and not d['Flags']&(FlagsFsdJump|FlagsFsdCharging) and not d['Flags2']&Flags2FsdHyperdriveCharging:
            self.owned=False

    def fallback_wait(self,reason):
        """Hand off an optical/charge failure to a single bounded straight-flight recovery.
        Called only by the route worker after post-star positioning, never from a UI callback.
        A charge already in progress is allowed to finish without optical steering.
        """
        if getattr(getattr(self.afc,'auto_recovery',None),'failsafe',False):return False
        if not self.afc.enabled or not self.afc.options['watchdog_enabled'] or not getattr(self.ap,'fsd_assist_enabled',False) or not self.positioned:
            return False
        if self.force_error: raise RuntimeError(self.force_error)
        if self.forced: return self.owned
        if self.committed: return self.owned
        ship=self.ap.jn.ship_state(); d=self.status()
        context=(self.origin,self.target) if self.owned else (ship.get('cur_star_system'),ship.get('target'))
        if not all(context) or context[0]==context[1]: return False
        if not self.owned and (not d or not d['Flags']&FlagsSupercruise or not d['Flags']&FlagsInMainShip or d.get('GuiFocus')!=0 or (d.get('Destination') or {}).get('Name')!=context[1]):
            self.watch_log('FALLBACK not armed: flight status/destination unconfirmed'); return False
        if self.refueling or (bool(d['Flags']&FlagsScoopingFuel) if d else ship.get('is_scooping')): return False
        with self.watch_lock:
            if not self.watch_event or self.watch_event.is_set():
                # Restart the worker, retaining the per-leg deadline.
                event=threading.Event(); self.watch_event=event
                self.watch_thread=threading.Thread(target=self._watch_loop,args=(event,),name='AFC-FSD-Watchdog',daemon=True)
                self.watch_thread.start()
            self.recovery=True; self.preparing=True
            self.watch_log('FALLBACK: '+reason)
            if self.watch_since is None or self.watch_context!=context:
                self.watch_reset('New fallback context'); self.watch_arm(context,reason)
            if self.owned: self.watch_pause('existing FSD request')
        # Existing charge gets a bounded warning-based rescue before cancellation.
        if self.owned:
            idle_since=None
            while getattr(self.ap,'fsd_assist_enabled',False):
                ship=self.ap.jn.ship_state(); d=self.status()
                if ship.get('cur_star_system')==context[1] or (d and d['Flags']&FlagsFsdJump) or ship.get('status')=='starting_hyperspace':
                    self.committed=True; self.preparing=False; self.watch_log('existing charge reached jump transition'); return True
                if d and not d['Flags']&(FlagsFsdCharging|FlagsFsdJump) and not d['Flags2']&Flags2FsdHyperdriveCharging:
                    if idle_since is None: idle_since=time.monotonic()
                    if time.monotonic()-idle_since>=2.0:
                        with self.watch_lock:
                            self.owned=False; self.committed=False
                        break
                else: idle_since=None
                self.recover_step(charged=True)
                if time.monotonic()-self.started >= (90 if self.rescue_progress else 60):
                    with self.watch_lock:
                        self.cancel('existing charge failed after bounded realignment')
                    if self.committed: self.preparing=False; return True
                    if self.owned:
                        self.fail_watch('previous charge could not be confirmed idle'); raise RuntimeError(self.force_error)
                    break
                time.sleep(.15)
            if not getattr(self.ap,'fsd_assist_enabled',False): raise RuntimeError('Fallback stopped by user')
        with self.watch_lock:
            if not getattr(self.ap,'fsd_assist_enabled',False) or (self.watch_event and self.watch_event.is_set()): raise RuntimeError('Fallback stopped by user')
            d=self.status(); ship=self.ap.jn.ship_state()
            if (ship.get('cur_star_system'),ship.get('target'))!=context or not d or not d['Flags']&FlagsSupercruise or not d['Flags']&FlagsInMainShip or d.get('GuiFocus')!=0 or (d.get('Destination') or {}).get('Name')!=context[1] or d['Flags']&FlagsScoopingFuel or self.refueling:
                self.fail_watch('flight state changed before fallback'); raise RuntimeError(self.force_error)
            self.ap.stop_sco_monitoring()
            if not self.forced: self.ap.set_throttle_100()
            self.watch_resume('previous charge ended / straight flight')
            self.watch_state='Fallback straight flight'; self.preparing=False
        while getattr(self.ap,'fsd_assist_enabled',False):
            if self.force_error: raise RuntimeError(self.force_error)
            if self.forced and self.owned: return True
            if self.watch_since is None:
                self.fail_watch('fallback interrupted: '+self.watch_state); raise RuntimeError(self.force_error)
            if self.recover_step(charged=False) and not self.recover_charge_started:
                # Same route worker; claim normal charge under the same lock. No reset of the deadline.
                with self.watch_lock:
                    if self.forced and self.owned: return True
                    if self.recovery_status(False) and self.watch_left()>0:
                        self.recover_charge_started=True
                if self.recover_charge_started:
                    self.request_normal()
                    return self.owned
            time.sleep(.10)
        raise RuntimeError('Fallback stopped by user')

    def brightness_threshold(self):
        if self.afc.options['star_default_threshold']:
            return int(getattr(self.ap.scrReg,'sun_threshold',125))
        return self.afc.options['star_threshold']

    def measure_star(self,image,target_rect,sun_rect):
        # Same actual frame as target model, no extra screen grab. No classification by brightness.
        hist=sun_histogram(image,target_rect,sun_rect)
        self.star_sample=(time.monotonic(),hist)
        ship=self.ap.jn.ship_state()
        self.star_class=ship.get('afc_current_star_class')
        return self.star_sample

    def record_star(self,off,ship,percent,threshold,decision):
        now=time.monotonic()
        if getattr(getattr(self.afc,'auto_recovery',None),'failsafe',False) or not self.afc.options['star_learning'] or now-self.star_record_time<2.0: return
        self.star_record_time=now
        try:
            rec={'time':time.time(),'system':ship.get('cur_star_system'),'star_class':ship.get('afc_current_star_class') or 'unknown',
                 'threshold':threshold,'bright_percent':round(percent,3),'limit':self.afc.options['star_area'],
                 'angle':round(off['afc_zone']['angle'],3) if off and off.get('afc_zone') else None,
                 'fuel_percent':ship.get('fuel_percent'),'decision':decision,
                 'histogram':list(off['afc_sun'][1])}
            with Path('configs/afc_star_samples.jsonl').open('a',encoding='utf-8') as f: f.write(json.dumps(rec,separators=(',',':'))+'\n')
        except (OSError,ValueError,TypeError,KeyError): pass

    def publish_zone(self,off):
        self.zone_snapshot=(time.monotonic(),off)
        self.watch_observe(off)
        # Capture observational data even outside the activation radius; never treat it as safe-flight evidence.
        sample=off.get('afc_sun') if off else None
        if self.afc.active and sample and sample[1] is not None and not self.in_zone(off):
            threshold=self.brightness_threshold(); percent=bright_percent(sample[1],threshold)
            if percent is not None:
                self.record_star(off,getattr(self.ap.jn,'ship',{}),percent,threshold,'observed outside/unconfirmed zone')

    def overlay_ring(self,now):
        snap=self.zone_snapshot
        if not self.afc.options['fsd_overlay'] or not getattr(self.ap,'fsd_assist_enabled',False) or not self.afc.active or not snap or now-snap[0]>2.5: return None
        off=snap[1] or {}; g=off.get('afc_zone')
        if not g or not self.afc.credible(off): return None
        color=self.ring_color(off,now)
        ox,oy=g['origin']; points=tuple((round(x+ox),round(y+oy)) for x,y in zone_outline(g,self.afc.options['activation_angle']))
        return (points,RING_COLORS[color]) if len(points)>1 else None

    def ring_color(self,off,now):
        # Reflect the actual charge eligibility, not a stale textual BLOCKED reason.
        if self.refueling or (self.scoop_seen and (not self.scoop_full or self.scoop_clear_since is None or now-self.scoop_clear_since<self.scoop_delay)) or not self.afc.options['early_fsd']:
            return 'gray'
        d=self.status()
        if d and d['Flags']&FlagsScoopingFuel:return 'gray'
        if self.force_error:return 'red'
        if self.owned:
            # FSD ownership includes a pending request and an active charge.
            # Do not show a stale green if the game actually reports danger.
            return 'green' if self.safe_flags(d) or (d and d['Flags']&FlagsFsdJump) else 'red'
        if not self.in_zone(off):return 'yellow'
        ship=dict(getattr(self.ap.jn,'ship',{}))
        if not self.charge_context_ok(d,ship):return 'red'
        if not self.positioned or self.attempted or self.recovery or getattr(getattr(self.afc,'auto_recovery',None),'failsafe',False):
            return 'yellow'
        return 'green'

    def charge_context_ok(self,d,ship):
        origin,target=ship.get('cur_star_system'),ship.get('target')
        return bool(self.safe_flags(d) and target and origin and target!=origin and
                    (d.get('Destination') or {}).get('Name')==target and
                    not d['Flags']&(FlagsFsdCharging|FlagsFsdJump) and
                    not d['Flags2']&Flags2FsdHyperdriveCharging)

    def log(self,msg):
        if self.reason!=msg:
            self.reason=msg; self.afc.log('FSD: '+msg)

    def begin_leg(self):
        self.progress=None;self.progress_recovery=False
        if not self.owned:
            self.reset_rescue_signal();self.compass_roi=None
            self.attempted=False; self.committed=False; self.last_heat=None; self.heat_time=0.; self.ready=False
            self.reason='Ready to evaluate' if self.positioned else 'No completed post-star positioning'
            self.recovery=False; self.forced=False; self.force_error=None; self.force_confirmed=False
            self.recover_last=0.; self.recover_pair=None; self.warn_hits=0; self.warn_score=0.
            self.rescue_progress=False; self.rescue_best=None; self.rescue_motion=False
            self.recover_attempts=0; self.recover_charge_started=False; self.rescue_full_requested=False
            self.search_context=None;self.search_since=None;self.search_steps=0;self.search_active=False;self.search_stage=None;self.search_skipped=set()
            self.reset_lighthouse()

    def status(self):
        # Bounded read, no indefinite StatusParser retry loop. Old snapshots are not permission.
        try:
            path=self.ap.status.file_path
            age=time.time()-os.path.getmtime(path)
            if not -2<=age<=20: return None
            with open(path,encoding='utf-8') as f: d=json.load(f)
            if d.get('event')!='Status' or not isinstance(d.get('Flags'),int) or not isinstance(d.get('Flags2'),int): return None
            return d
        except (OSError,ValueError,TypeError): return None

    def safe_flags(self,d):
        if not d: return False
        f=d['Flags']; f2=d['Flags2']
        return bool(f&FlagsSupercruise and f&FlagsInMainShip and not f&BLOCK and
                    not f2&Flags2FsdScoActive and d.get('GuiFocus')==0)

    def reset_scoop(self):
        self.refueling=False; self.scoop_seen=False; self.scoop_clear_since=None; self.scoop_full=False

    def start_refuel(self):
        self.refuel_started=time.monotonic(); ship=self.ap.jn.ship_state();self.refuel_initial=ship.get("fuel_level",ship.get("fuel_percent")); self.refueling=True; self.scoop_seen=True; self.scoop_full=False; self.scoop_clear_since=None
        self.log('BLOCKED: refueling (until full)')

    def end_refuel(self):
        ship=self.ap.jn.ship_state()
        if self.refueling:
            current=ship.get("fuel_level",ship.get("fuel_percent"));initial=getattr(self,"refuel_initial",None)
            self.afc.stats.refuel(time.monotonic()-getattr(self,"refuel_started",time.monotonic()),isinstance(current,(int,float)) and isinstance(initial,(int,float)) and current>initial)
        self.refueling=False
        self.scoop_gate(self.status(),ship)

    def scoop_gate(self,d,ship):
        """Require full tank AND no scoop activity, then a continuous 2.5s clear interval.
        A failed/partial refuel blocks early charge for this leg; normal EDAP flow remains available.
        """
        if self.refueling or (bool(d['Flags']&FlagsScoopingFuel) if d else ship.get('is_scooping')):
            self.scoop_seen=True; self.scoop_clear_since=None
            self.log('BLOCKED: refueling / scoop active'); return False
        if not self.scoop_seen: return True
        if not d:
            self.scoop_clear_since=None; self.log('BLOCKED: scoop status unknown'); return False
        self.scoop_full=ship.get('fuel_percent')==100
        if not self.scoop_full:
            self.scoop_clear_since=None; self.log('BLOCKED: refuel incomplete (normal jump only)'); return False
        now=time.monotonic()
        if self.scoop_clear_since is None: self.scoop_clear_since=now
        if now-self.scoop_clear_since<self.scoop_delay:
            self.log('WAIT: post-scoop delay'); return False
        return True

    def position_wait(self,seconds):
        deadline=time.monotonic()+seconds
        while time.monotonic()<deadline:
            self.afc.star_recovery.refresh_check()
            if self.scoop_seen:self.scoop_gate(self.status(),self.ap.jn.ship_state())
            time.sleep(min(.25,max(0.,deadline-time.monotonic())))

    def in_zone(self,off):
        zone=off.get('afc_zone') if off else None
        return bool(zone and self.afc.credible(off) and off.get('used_tar') and
                    not off.get('afc_conflict') and zone['angle']<=self.afc.options['activation_angle'])

    def await_scoop_clear(self):
        """Route worker only. Do not send FSD or bypass a genuinely active scoop.
        A cached FuelScoop journal event is not a current activity flag.
        """
        with self.watch_lock:
            if self.force_error: raise RuntimeError(self.force_error)
            if self.owned:return
            d=self.status(); ship=self.ap.jn.ship_state()
            context=(ship.get('cur_star_system'),ship.get('target'))
            if not (self.refueling or self.scoop_seen or ship.get('is_scooping') or
                    (d and d['Flags']&FlagsScoopingFuel)):
                return
            previous=self.preparing
            self.preparing=True
        try:
            since=None
            deadline=time.monotonic()+20
            self.log('WAIT: normal FSD scoop clearance')
            while time.monotonic()<deadline:
                if not getattr(self.ap,'fsd_assist_enabled',False):
                    raise RuntimeError('Scoop clearance stopped by user')
                if self.force_error:raise RuntimeError(self.force_error)
                self.afc.star_recovery.refresh_check()
                d=self.status();ship=self.ap.jn.ship_state()
                if (ship.get('cur_star_system'),ship.get('target'))!=context:
                    break
                valid=bool(d and d['Flags']&FlagsSupercruise and d['Flags']&FlagsInMainShip and
                           d.get('GuiFocus')==0 and (d.get('Destination') or {}).get('Name')==context[1] and
                           not d['Flags']&(FlagsScoopingFuel|FlagsOverHeating|FlagsBeingInterdicted|FlagsIsInDanger) and
                           not d['Flags2']&Flags2FsdScoActive and not self.refueling)
                if valid:
                    if since is None:since=time.monotonic()
                    if time.monotonic()-since>=self.scoop_delay:
                        self.log('Normal FSD: scoop clear confirmed; journal activity='+str(ship.get('is_scooping')))
                        return
                else:since=None
                time.sleep(.25)
            with self.watch_lock:
                self.fail_watch('normal FSD scoop clearance not confirmed after wait')
                raise RuntimeError(self.force_error)
        finally:
            with self.watch_lock:self.preparing=previous

    def request_normal(self):
        """AFC positioned normal charge uses the same ownership as early/final charge."""
        self.await_scoop_clear()
        with self.watch_lock:
            if self.force_error: raise RuntimeError(self.force_error)
            if self.owned: return
            d=self.status(); ship=self.ap.jn.ship_state()
            origin,target=ship.get('cur_star_system'),ship.get('target')
            if not d or not origin or not target or origin==target or (d.get('Destination') or {}).get('Name')!=target or not d['Flags']&FlagsSupercruise or not d['Flags']&FlagsInMainShip or d.get('GuiFocus')!=0:
                self.fail_watch('normal FSD destination/status unconfirmed'); raise RuntimeError(self.force_error)
            if getattr(getattr(self.afc,'auto_recovery',None),'failsafe',False):
                from EDAPCapture import CaptureUnavailable,UnsafeRecovery
                if not self.ap.scr.capture_source.watchdog_available():raise CaptureUnavailable('WGC lost before normal FSD key')
                if not self.safe_flags(d) or d['Flags']&(FlagsFsdCharging|FlagsFsdJump) or d['Flags2']&Flags2FsdHyperdriveCharging:raise UnsafeRecovery('Failsafe FSD status not safe')
                self.ap._afc_recovery_context(require_safe=True)
            if self.refueling or d['Flags']&FlagsScoopingFuel:
                self.fail_watch('normal FSD blocked by active refueling'); raise RuntimeError(self.force_error)
            self.origin,self.target=origin,target; self.started=time.monotonic(); self.owned=True; self.attempted=True; self.committed=False; self.normal_owned=True
            self.watch_pause('normal FSD requested')
            already=bool(d['Flags']&(FlagsFsdCharging|FlagsFsdJump) or d['Flags2']&Flags2FsdHyperdriveCharging)
            if not already:
                self.log('Normal FSD requested (shared ownership)')
                self.ap.keys.send('HyperSuperCombination')
        deadline=time.monotonic()+5
        while time.monotonic()<deadline:
            d=self.status()
            if d and (d['Flags']&FlagsFsdJump or (d['Flags']&FlagsFsdCharging and d['Flags2']&Flags2FsdHyperdriveCharging)):
                if not d['Flags']&FlagsFsdJump: self.ap.set_throttle_100()
                else: self.committed=True
                return
            time.sleep(.12)
        if not self.fallback_wait('normal FSD charge not confirmed'):
            self.fail_watch('normal charge failed; fallback unavailable'); raise RuntimeError(self.force_error)

    def try_start(self,off):
        with self.watch_lock:
            return self._try_start(off)

    def _try_start(self,off):
        if self.owned or self.attempted or self.recovery or self.force_error: return False
        self.ready=False
        if getattr(getattr(self.afc,'auto_recovery',None),'failsafe',False) or not self.afc.options['early_fsd']:
            self.log('Early FSD off'); return False
        if not getattr(self.ap,'fsd_assist_enabled',False): return False
        d=self.status(); ship=self.ap.jn.ship_state()
        if not self.scoop_gate(d,ship): return False
        if not self.positioned:
            self.log('Waiting for confirmed post-star positioning'); return False
        if not self.in_zone(off):
            zone=off.get('afc_zone') if off else None
            if not zone: self.log('ALIGNING: widget or target unconfirmed')
            elif not self.afc.credible(off) or off.get('afc_conflict') or not off.get('used_tar'): self.log('BLOCKED: compass/target conflict or unconfirmed target')
            else: self.log(f"ALIGNING: {zone['angle']:.2f}deg > {self.afc.options['activation_angle']:.1f}deg")
            return False
        target=ship.get('target'); origin=ship.get('cur_star_system')
        if not self.charge_context_ok(d,ship):
            self.log('BLOCKED: status / target / FSD not ready'); return False
        sample=off.get('afc_sun') if off else None
        threshold=self.brightness_threshold()
        percent=bright_percent(sample[1],threshold) if sample and time.monotonic()-sample[0]<=2.5 else None
        # Brightness is an observation, not permission to start charging.
        # The game flags and verified destination still gate the request.
        if percent is None:
            self.log('WARNING: brightness sample unavailable/stale; advisory only')
        else:
            warning=percent>self.afc.options['star_area']
            self.record_star(off,ship,percent,threshold,'warning (charge permitted)' if warning else 'eligible')
            if warning:
                self.log(f'WARNING: star brightness {percent:.2f}% > {self.afc.options["star_area"]:.1f}%; charge permitted')
        # No extra inference or OCR before charging. Recheck actual game state.
        d=self.status(); ship=self.ap.jn.ship_state()
        if (not self.scoop_gate(d,ship) or not self.charge_context_ok(d,ship) or
            ship.get('target')!=target or ship.get('cur_star_system')!=origin or
            not self.in_zone(off) or not self.afc.options['early_fsd'] or not getattr(self.ap,'fsd_assist_enabled',False)): return False
        self.ready=True
        self.ap.stop_sco_monitoring()
        self.attempted=True; self.target=target; self.origin=origin
        self.started=time.monotonic(); self.owned=True; self.committed=False; self.normal_owned=False
        self.watch_pause('early FSD requested')
        self.log(f'ZONE READY: {off["afc_zone"]["angle"]:.2f}deg <= {self.afc.options["activation_angle"]:.1f}deg; early charge requested')
        self.ap.keys.send('HyperSuperCombination')
        deadline=time.monotonic()+4
        while time.monotonic()<deadline:
            d=self.status()
            if d and d['Flags']&FlagsFsdJump: self.committed=True; return True
            if d and d['Flags']&FlagsFsdCharging and d['Flags2']&Flags2FsdHyperdriveCharging:
                if not self.safe_flags(d) or not self.scoop_gate(d,self.ap.jn.ship_state()):
                    self.cancel('unsafe status at charge confirmation'); raise RuntimeError('AFC early charge unsafe')
                self.ap.set_throttle_100(); self.log('CHARGING: fine alignment allowed'); return True
            time.sleep(.12)
        self.log('Early charge not confirmed; recover without blind toggle')
        raise RecoverableChargeError(self.reason)

    def cancel(self,reason):
        if self.forced: return  # hard timeout sent once; user/game owns subsequent cancellation
        if not self.owned: return
        d=self.status()
        if d and d['Flags']&FlagsFsdJump: self.committed=True; return
        if self.committed: return
        # StartJump is a conservative commitment signal, never toggle if journal indicates transition.
        ship=self.ap.jn.ship_state()
        if ship.get('status')=='starting_hyperspace': self.committed=True; return
        if d and d['Flags']&FlagsFsdCharging and d['Flags2']&Flags2FsdHyperdriveCharging:
            self.ap.keys.send('HyperSuperCombination')
            self.log('Cancellation requested: '+reason)
            deadline=time.monotonic()+4
            while time.monotonic()<deadline:
                d=self.status()
                if d and d['Flags']&FlagsFsdJump: self.committed=True; return
                if d and not d['Flags']&FlagsFsdCharging:
                    self.owned=False; return
                time.sleep(.12)
            self.log('Cancellation not confirmed; manual check required')
        else:
            self.log('No confirmed cancelable charge; manual check: '+reason)
            if d and not d['Flags']&(FlagsFsdCharging|FlagsFsdJump): self.owned=False

    def reconcile_arrived_ownership(self):
        """Clear stale ownership only on exact journal arrival and confirmed idle FSD."""
        if not self.owned:return True
        ship=self.ap.jn.ship_state().copy();d=self.status()
        if not (self.target and self.origin and self.origin!=self.target and
                ship.get('cur_star_system')==self.target and ship.get('afc_arrival_epoch') and
                ship.get('status')=='in_supercruise' and d and d['Flags']&FlagsSupercruise and
                d['Flags']&FlagsInMainShip and d.get('GuiFocus')==0 and
                not d['Flags']&(FlagsFsdCharging|FlagsFsdJump) and not d['Flags2']&Flags2FsdHyperdriveCharging):
            return False
        with self.watch_lock:
            self.owned=False;self.committed=False;self.forced=False;self.force_error=None
            self.positioned=False;self.recovery=False;self.watch_reset('Confirmed prior arrival')
        self.log('Previous FSD ownership released after verified journal arrival')
        return True

    def check(self,refresh=False):
        if self.force_error and getattr(self.ap,'fsd_assist_enabled',False): raise RuntimeError(self.force_error)
        if self.forced and self.owned:
            with self.watch_lock:
                if self.force_error: raise RuntimeError(self.force_error)
                return True  # stop all steering, jump() waits for journal arrival
        if not self.owned: return False
        d=self.status(); ship=self.ap.jn.ship_state()
        if ship.get('cur_star_system')==self.target and self.origin!=self.target:
            self.committed=True; return True
        if d and d['Flags']&FlagsFsdJump or ship.get('status')=='starting_hyperspace':
            if not self.committed: self.log('Jump transition detected; stop all steering')
            self.committed=True; return True
        if self.committed: return True
        if not d or not d['Flags']&FlagsFsdCharging or not d['Flags2']&Flags2FsdHyperdriveCharging:
            # Status.json may temporarily clear charge flags before the journal
            # reader sees StartJump. Pause all route steering during this gap.
            self.log('FSD status gap: waiting for journal or charge confirmation')
            deadline=time.monotonic()+5.
            while time.monotonic()<deadline and getattr(self.ap,'fsd_assist_enabled',False):
                time.sleep(.15)
                ship=self.ap.jn.ship_state().copy();d=self.status()
                if (ship.get('cur_star_system')==self.target and self.origin!=self.target) or (d and d['Flags']&FlagsFsdJump) or ship.get('status')=='starting_hyperspace':
                    self.committed=True;self.log('Jump transition confirmed after status gap');return True
                if d and d['Flags']&FlagsFsdCharging and d['Flags2']&Flags2FsdHyperdriveCharging:break
            else:
                raise RecoverableChargeError('FSD charge status lost after journal grace period')
        if ((not self.normal_owned and not self.safe_flags(d)) or d['Flags']&FlagsScoopingFuel or self.refueling or ship.get('target')!=self.target):
            self.cancel('unsafe status/target (including overheat/scoop)'); raise RuntimeError('AFC early charge interrupted; inspect ship')
        # Numerical heat OCR is deliberately not a blocking requirement in 0.1.2.
        # safe_flags above still rejects the game's overheat flag; supervise this experiment.
        if time.monotonic()-self.started>40:
            raise RecoverableChargeError('early charging timeout')
        return False

    def recovery_left(self,now=None):
        if not self.forced or not self.owned or self.force_error or self.force_seen_jump or getattr(self,'lighthouse_active',False):return None
        return recovery_time_left(self.afc.options,self.started,time.monotonic() if now is None else now)

    def timeout_recovery(self):
        # Called by the route worker only, before restarting any flight routine.
        # Do not toggle an unconfirmed charge or a jump in progress.
        with self.watch_lock:
            ship=self.ap.jn.ship_state();d=self.status()
            if self.force_seen_jump or (d and d['Flags']&FlagsFsdJump) or ship.get('status')=='starting_hyperspace' or ship.get('cur_star_system')==self.target:
                self.force_seen_jump=True;return
            if not self.afc.options.get('recovery_timeout_auto',True) or self.afc.options.get('auto_recovery_limit',3)<=0:
                self.fail_watch('configured recovery timeout expired');raise RuntimeError(self.force_error)
            import win32gui
            if not self.recovery_status(True) or not d or not (d['Flags']&FlagsFsdCharging and d['Flags2']&Flags2FsdHyperdriveCharging) or win32gui.GetForegroundWindow()!=win32gui.FindWindow(None,'Elite - Dangerous (CLIENT)'):
                self.fail_watch('timeout: safe cancellation not confirmed');raise RuntimeError(self.force_error)
            self.watch_log('RECOVERY TIMEOUT: cancelling confirmed charge once before Auto Recovery')
            self.ap.keys.send('HyperSuperCombination')
            deadline=time.monotonic()+5
            idle_since=None
            while time.monotonic()<deadline:
                if not getattr(self.ap,'fsd_assist_enabled',False) or (self.watch_event and self.watch_event.is_set()):
                    raise RuntimeError('Watchdog interrupted')
                ship=self.ap.jn.ship_state();d=self.status()
                if (d and d['Flags']&FlagsFsdJump) or ship.get('status')=='starting_hyperspace' or ship.get('cur_star_system')==self.target:
                    self.force_seen_jump=True;return
                if d and self.safe_flags(d) and not d['Flags']&(FlagsFsdCharging|FlagsFsdJump) and not d['Flags2']&Flags2FsdHyperdriveCharging and (ship.get('cur_star_system'),ship.get('target'))==(self.origin,self.target) and (d.get('Destination') or {}).get('Name')==self.target and not d['Flags']&FlagsScoopingFuel:
                    if idle_since is None:idle_since=time.monotonic()
                    elif time.monotonic()-idle_since>=.5:
                        self.watch_stop_signal()
                        self.owned=False;self.committed=False;self.forced=False
                        self.afc.stats.add('watchdog_failed')
                        self.watch_log('RECOVERY TIMEOUT: FSD idle confirmed; handing off to Auto Recovery')
                        raise RecoveryTimeout('Configured FSD recovery timeout expired')
                else:idle_since=None
                time.sleep(.15)
            self.fail_watch('timeout: FSD cancellation not confirmed');raise RuntimeError(self.force_error)

    def finish(self):
        # Called in jump(), never issue another FSD key here.
        if self.forced:
            with self.watch_lock:
                if self.force_error: raise RuntimeError(self.force_error)
            # No alignment deadline unless enabled. Separate bounded transition/status checks.
            seen_jump=self.force_seen_jump; idle_since=None; invalid_since=None; transition_since=None
            while True:
                ship=self.ap.jn.ship_state(); d=self.status()
                if ship.get('cur_star_system')==self.target and self.origin!=self.target and d and not d['Flags']&FlagsFsdJump:
                    with self.watch_lock:
                        self.owned=False; self.forced=False; self.positioned=False; self.recovery=False
                        if getattr(self,'lighthouse_active',False):
                            self.afc.log('LIGHTHOUSE: JUMP COMPLETE: arrival verified by journal')
                        else:
                            self.afc.stats.add('watchdog_success')
                        # Preserve original FSD trigger classification for interval statistics.
                        self.afc.stats.watchdog_arrival(ship,self.origin,self.target)
                        self.watch_reset('Arrival')
                        if getattr(self,'optical_lighthouse',None):self.optical_lighthouse.close('arrival verified');self.lighthouse_active=False
                    return True
                if self.force_error: raise RuntimeError(self.force_error)
                if not getattr(self.ap,'fsd_assist_enabled',False): raise RuntimeError('Watchdog interrupted')
                if d and d['Flags']&FlagsFsdJump or ship.get('status')=='starting_hyperspace':
                    if not seen_jump:
                        if getattr(self,'lighthouse_active',False):self.afc.log('LIGHTHOUSE: JUMP TRANSITION confirmed')
                        else:self.watch_log('JUMP TRANSITION confirmed')
                    if getattr(self,'optical_lighthouse',None):self.optical_lighthouse.close('jump transition confirmed')
                    seen_jump=True
                    if d and d['Flags']&FlagsFsdJump:
                        reference=getattr(self.afc,'star_reference',None)
                        if reference:reference.start_in_jump()
                if getattr(self,'lighthouse_active',False) and not (seen_jump or self.force_seen_jump):
                    self.lighthouse_step(time.monotonic())
                    if self.force_error:raise RuntimeError(self.force_error)
                    time.sleep(.15)
                    continue
                if d and self.force_confirmed and not seen_jump and not self.force_seen_jump and not d['Flags']&(FlagsFsdCharging|FlagsFsdJump) and not d['Flags2']&Flags2FsdHyperdriveCharging:
                    if idle_since is None: idle_since=time.monotonic()
                    elif time.monotonic()-idle_since>=3.:
                        self.fail_watch('confirmed FSD charge ended before jump'); raise RuntimeError(self.force_error)
                else: idle_since=None
                if ship.get('cur_star_system') not in (self.origin,self.target):
                    self.fail_watch('unexpected arrival system'); raise RuntimeError(self.force_error)
                if seen_jump or self.force_seen_jump:
                    if transition_since is None:transition_since=time.monotonic()
                    if time.monotonic()-transition_since>=60:
                        self.fail_watch('jump transition without confirmed arrival');raise RuntimeError(self.force_error)
                else:
                    if d and (d['Flags']&(FlagsOverHeating|FlagsBeingInterdicted|FlagsIsInDanger|FlagsLowFuel|FlagsScoopingFuel) or d['Flags2']&Flags2FsdScoActive or d.get('GuiFocus')!=0 or not d['Flags']&FlagsSupercruise or not d['Flags']&FlagsInMainShip or (d.get('Destination') or {}).get('Name')!=self.target or ship.get('target')!=self.target or self.refueling):
                        self.fail_watch('unsafe flight state or changed destination during forced charge');raise RuntimeError(self.force_error)
                    if not d:
                        if invalid_since is None:invalid_since=time.monotonic()
                        elif time.monotonic()-invalid_since>=getattr(self,'recovery_policy',{}).get('forced_status_wait',20):
                            self.fail_watch('flight status unavailable during forced charge');raise RuntimeError(self.force_error)
                    else:invalid_since=None
                    if self.recovery_left()==0:self.timeout_recovery()
                    if not self.force_seen_jump:self.recover_step(charged=True)
                time.sleep(.15)
        deadline=time.monotonic()+365
        seen_jump=False;transition_since=None
        while time.monotonic()<deadline:
            ship=self.ap.jn.ship_state(); d=self.status()
            if ship.get('cur_star_system')==self.target and self.origin!=self.target and d and not d['Flags']&FlagsFsdJump:
                with self.watch_lock:
                    self.owned=False; self.positioned=False; self.recovery=False; self.watch_log('JUMP COMPLETE: early arrival verified by journal'); self.watch_reset('Arrival')
                self.log('Early jump arrival verified by journal'); return True
            if d and d['Flags']&FlagsFsdJump:
                seen_jump=True; self.committed=True
                reference=getattr(self.afc,'star_reference',None)
                if reference:reference.start_in_jump()
            if not self.committed:
                try:
                    if not self.check(refresh=True):self.recover_step(charged=True)
                except RecoverableChargeError as exc:
                    if self.fallback_wait(str(exc)): return self.finish()
                    raise
            elif seen_jump and d and not d['Flags']&FlagsFsdJump and ship.get('cur_star_system') not in (self.origin,self.target):
                raise RuntimeError('AFC arrival target mismatch')
            elif self.committed:
                if transition_since is None:transition_since=time.monotonic()
                if time.monotonic()-transition_since>60:
                    raise RuntimeError('AFC transition without confirmed arrival; inspect ship')
            time.sleep(.15)
        raise RuntimeError('AFC early jump arrival timeout; inspect ship')
