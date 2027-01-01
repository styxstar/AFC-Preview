"""Experimental Lighthouse: exclusive route-worker optical search.
No FSD toggle, no learning writes, no extra capture worker. Monitor is a reader.
"""
from collections import deque
from dataclasses import dataclass
import json
import logging
import math
from pathlib import Path
import queue
import re
import threading
import time
import uuid
import cv2
import numpy as np
from EDAPOptics import Camera, lens_map, pixel_rect
from EDAPLighthouse import fit_rotation, angle
from EDAPDeparturePhotos import cached_frame

LOG=logging.getLogger(__name__)
THRESHOLDS=(.75,.40,.25,.10,.05,.01)
DEFAULT_ROI=(.24,.12,.76,.62)
MAX_REFS=256
MAX_FAILURES=512
ATTEMPT_SECONDS=5.
# Experimental independent limits; actual game safety flags always take priority.
CENTER_STRONG=2.5
CENTER_WEAK=1.
LIGHTHOUSE_MAX_BRIGHT_AREA=10.

def brightness_trial_allowed(brightness, confidence):
    """Brightness alone is advisory for a strong centered candidate.
    Unknown measurement is not a brightness warning; actual game guards stay mandatory."""
    if brightness is None:return False
    return confidence>=.75 or brightness[1]<=min(5.,LIGHTHOUSE_MAX_BRIGHT_AREA)


def system_label(name):
    return re.sub(r'[^A-Za-z0-9._-]+','-',str(name or 'unknown')).strip('.-')[:80] or 'unknown'

def capture_name(system,stamp,frame):
    wall=time.time()-(time.monotonic()-stamp)
    return time.strftime('%Y%m%d-%H%M%S',time.localtime(wall))+'_'+system_label(system)+'_%06d'%frame

MAX_FRAME_AGE=8.
CONFIG=Path('configs/afc_lighthouse_regions.json')


def normalize_rect(rect):
    l,t,r,b=map(float,rect)
    if not (0<=l<r<=1 and 0<=t<b<=1 and r-l>=.025 and b-t>=.025):
        raise ValueError('Invalid Lighthouse rectangle')
    return (l,t,r,b)


def load_regions(ship,camera,path=CONFIG):
    try:
        p=json.loads(Path(path).read_text(encoding='utf-8')).get(str(ship),{})
        rects=[normalize_rect(r) for r in p.get('regions',[])]
        masks=[normalize_rect(r) for r in p.get('masks',[])]
        if not rects:raise ValueError('no configured areas')
        compatible=(abs(float(p['fov'])-camera.vfov)<.15 and
                    abs(float(p['aspect'])-camera.width/camera.height)<.005)
        return rects,masks,compatible and camera.reference_aspect
    except (OSError,ValueError,TypeError,KeyError,AttributeError):
        return [DEFAULT_ROI],[],False


def save_regions(ship,camera,rects,masks,path=CONFIG):
    from EDAPProgramSettings import save_json
    if not ship or not rects:raise ValueError('Ship and at least one rectangle required')
    try:data=json.loads(Path(path).read_text(encoding='utf-8'))
    except (OSError,ValueError):data={}
    if not isinstance(data,dict):raise ValueError('Invalid region file')
    data[str(ship)]=dict(regions=[normalize_rect(r) for r in rects],
                         masks=[normalize_rect(r) for r in masks],
                         fov=camera.vfov,aspect=camera.width/camera.height)
    save_json(Path(path),data)


def unit(ray):
    a=np.asarray(ray,dtype=np.float64)
    return a/max(1e-12,float(np.linalg.norm(a)))


def distance(a,b):
    return math.degrees(math.acos(float(np.clip(np.dot(unit(a),unit(b)),-1.,1.))))


def vector_angles(ray):
    x,y,z=unit(ray)
    return math.degrees(math.atan2(x,z)),math.degrees(math.atan2(-y,math.hypot(x,z)))


def aim_rotation(key,deg):
    # Approximation used only to follow a candidate after a short steering pulse;
    # never used as proof that a failed candidate was seen again.
    a=math.radians(deg);c,s=math.cos(a),math.sin(a)
    if key=='YawLeftButton':s=-s
    if key.startswith('Yaw'):return np.array([[c,0,s],[0,1,0],[-s,0,c]])
    if key=='PitchUpButton':s=-s
    return np.array([[1,0,0],[0,c,s],[0,-s,c]])


def color_lens(im,strength):
    """Same ordered CLAHE / stretch, original-colors blend as Lens Lab 0.1.4."""
    im=im.copy()
    for name in ('CLAHE','stretch'):
        gray=cv2.cvtColor(im,cv2.COLOR_BGR2GRAY)
        if name=='CLAHE':
            changed_gray=cv2.createCLAHE(clipLimit=2.5,tileGridSize=(8,8)).apply(gray)
        else:
            x=gray.astype(np.float32);lo,hi=np.percentile(x,[2,99.5])
            if hi-lo<1e-5:lo,hi=float(x.min()),float(x.max())
            changed_gray=np.clip((x-lo)*255/(hi-lo),0,255).astype(np.uint8) if hi-lo>=1e-5 else np.clip(x,0,255).astype(np.uint8)
        lum=gray.astype(np.float32)
        ratio=changed_gray.astype(np.float32)/np.maximum(lum,1.)
        changed=np.clip(im.astype(np.float32)*ratio[:,:,None],0,255).astype(np.uint8)
        im=cv2.addWeighted(im,1-strength,changed,strength,0)
    return np.ascontiguousarray(im)


def roi_image(im,camera,rect):
    l,t,r,b=pixel_rect(camera,rect)
    return im[t:b,l:r],(l,t,r,b)


@dataclass
class Reference:
    id: str
    rays: np.ndarray
    desc: object
    thumbnail: object
    frame: int


class VisualMemory:
    """Feature references over all configured regions, no panorama or pixel blacklist."""
    def __init__(self):
        self.sift=cv2.SIFT_create(nfeatures=320,contrastThreshold=.006)
        self.matcher=cv2.BFMatcher(cv2.NORM_L2)
        self.refs=[]
        self.failures=[]
        self.serial=0
        self.full=False
        self.previous=None
        self.index=None;self.indexed=0

    def feature(self,im,camera,regions,masks,frame):
        h,w=im.shape[:2]
        if w*h>1920*1080:
            scale=math.sqrt((1920*1080)/(w*h))
            w,h=max(8,round(w*scale)),max(8,round(h*scale))
            im=cv2.resize(im,(w,h),interpolation=cv2.INTER_AREA)
            camera=Camera(w,h,camera.vfov)
        mask=np.zeros((h,w),np.uint8)
        for r in regions:
            l,t,rr,b=pixel_rect(camera,r);mask[t:b,l:rr]=255
        for r in masks:
            l,t,rr,b=pixel_rect(camera,r);mask[t:b,l:rr]=0
        hsv=cv2.cvtColor(im,cv2.COLOR_BGR2HSV)
        hud=((hsv[:,:,1]>120)&(hsv[:,:,2]>90)).astype(np.uint8)
        mask[cv2.dilate(hud,np.ones((7,7),np.uint8))>0]=0
        cv2.circle(mask,(w//2,h//2),max(12,round(h*.025)),0,-1)
        gray=cv2.cvtColor(im,cv2.COLOR_BGR2GRAY)
        observations=[]
        for roi in regions:
            lens=lens_map(camera,pixel_rect(camera,roi))
            g=lens.apply(gray);m=lens.apply(mask)
            # A common virtual focal length makes features less resolution/FOV dependent.
            scale=min(1.5,480/camera.f)
            ih,iw=g.shape[:2];sw,sh=max(8,round(iw*scale)),max(8,round(ih*scale))
            g=cv2.resize(g,(sw,sh),interpolation=cv2.INTER_AREA if scale<1 else cv2.INTER_LINEAR)
            m=cv2.resize(m,(sw,sh),interpolation=cv2.INTER_NEAREST)
            m=cv2.erode((m==255).astype(np.uint8)*255,np.ones((5,5),np.uint8))
            g=cv2.createCLAHE(clipLimit=2.5,tileGridSize=(8,8)).apply(g)
            kp,desc=self.sift.detectAndCompute(g,m)
            if desc is None:continue
            for k,d in zip(kp,desc):
                p=lens.source_xy(k.pt[0]*iw/sw,k.pt[1]*ih/sh)
                if p is not None:observations.append((k.response,unit(camera.ray(*p)),d))
        observations.sort(key=lambda x:x[0],reverse=True)
        kept=[]
        for response,ray,d in observations:
            # Merge duplicate observations where sight rectangles overlap.
            if any(np.dot(ray,k[0])>.999999 for k in kept):continue
            kept.append((ray,d))
            if len(kept)>=320:break
        rays=np.array([r for r,d in kept],dtype=np.float64).reshape(-1,3)
        desc=np.ascontiguousarray([d for r,d in kept],dtype=np.float32) if kept else None
        return Reference('',rays,desc,cv2.resize(im,(320,max(1,round(320*h/w))),interpolation=cv2.INTER_AREA),frame)

    def shortlist(self,new):
        # Small sessions compare all references; larger ones use all retained
        # descriptors for coarse retrieval, then geometrically verify top views.
        if len(self.refs)<=16 or new.desc is None:return list(self.refs)
        try:
            if self.index is None or len(self.refs)-self.indexed>=8:
                index=cv2.FlannBasedMatcher(dict(algorithm=1,trees=4),dict(checks=48))
                index.add([r.desc for r in self.refs]);index.train()
                self.index=index;self.indexed=len(self.refs)
            votes={}
            for pair in self.index.knnMatch(new.desc,k=4):
                for idx in set(m.imgIdx for m in pair):
                    votes[idx]=votes.get(idx,0)+1
            top=sorted(votes,key=votes.get,reverse=True)[:12]
            return [self.refs[i] for i in sorted(set(top+list(range(self.indexed,len(self.refs)))+list(range(max(0,len(self.refs)-3),len(self.refs)))))]
        except cv2.error:
            # A failed index is not evidence that a view is new.
            return self.refs[-16:]

    def compare(self,old,new):
        if old is None or old.desc is None or new.desc is None or len(new.desc)<2 or len(old.desc)<8:return None,0
        pairs=[m for pair in self.matcher.knnMatch(old.desc,new.desc,k=2)
               if len(pair)==2 for m,n in [pair] if m.distance<.72*n.distance]
        # Multiple copies of the same star must not count as independent evidence.
        best={}
        for m in sorted(pairs,key=lambda m:m.distance):best.setdefault(m.trainIdx,m)
        pairs=list(best.values())
        if len(pairs)<12:return None,len(pairs)
        a=np.array([old.rays[m.queryIdx] for m in pairs])
        b=np.array([new.rays[m.trainIdx] for m in pairs])
        r,n=fit_rotation(a,b,tolerance=.0045)
        if r is None or n<12:return None,n
        valid=np.linalg.norm(a-b@r.T,axis=1)<.0045
        a=a[valid]; b=b[valid]
        # Reject a single small cluster; require meaningful angular spread.
        if len(a)<12 or min(np.linalg.svd(a-a.mean(0),compute_uv=False)[1],
                            np.linalg.svd(b-b.mean(0),compute_uv=False)[1])<.025:
            return None,n
        return r,n

    def observe(self,new):
        # Retrieve across all saved views, including left -> right, then verify.
        # Failed references stay resident for the session; no silent FIFO eviction.
        matches={}
        for old in self.shortlist(new):
            r,n=self.compare(old,new)
            if r is not None:matches[old.id]=(r,n)
        best=max(matches,key=lambda k:matches[k][1],default=None)
        delta=self.compare(self.previous,new)[0] if self.previous is not None else None
        self.previous=new
        close=any(angle(r)<7. for r,n in matches.values())
        if not close and new.desc is not None and len(new.desc)>=12:
            if len(self.refs)<MAX_REFS:
                self.serial+=1;new.id='R%04d'%self.serial;self.refs.append(new)
                matches[new.id]=(np.eye(3),len(new.desc))
            else:self.full=True
        return matches,best,delta

    def failed(self,c,matches):
        for f in self.failures:
            ref=f['ref']
            if ref in matches and f['kind']==c['kind']:
                r,n=matches[ref]
                if distance(r@c['ray'],f['ray'])<=1.5:return f
        return None

    def record(self,c,new,matches,attempt):
        if len(self.failures)>=MAX_FAILURES:self.full=True;return None
        if new.desc is None or len(new.desc)<12:return None
        if new.id:
            ref=new.id;r=np.eye(3)
        elif matches:
            ref=max(matches,key=lambda k:matches[k][1]);r=matches[ref][0]
        elif len(self.refs)<MAX_REFS:
            self.serial+=1;new.id='R%04d'%self.serial;self.refs.append(new)
            ref=new.id;r=np.eye(3)
        else:self.full=True;return None
        f=dict(ref=ref,kind=c['kind'],ray=unit(r@c['ray']),attempt=attempt)
        self.failures.append(f);return ref


def merge_candidates(rows):
    out=[]
    for c in sorted(rows,key=lambda c:c['confidence'],reverse=True):
        existing=next((x for x in out if x['kind']==c['kind'] and distance(x['ray'],c['ray'])<1.2),None)
        if existing:existing['sources'].extend(c['sources'])
        else:out.append(c)
    return out


class ImageWriter:
    """Optional diagnostic pictures, one bounded daemon queue, never a second log."""
    def __init__(self,emit,session):
        self.emit=emit;self.root=Path('logs/lighthouse')
        self.folder=self.root/session;self.q=queue.Queue(maxsize=3)
        self.stop=threading.Event()
        self.thread=threading.Thread(target=self.run,daemon=True,name='AFC Lighthouse pictures')
        self.thread.start()

    def submit(self,frame,images,name):
        try:self.q.put_nowait((frame,images,name))
        except queue.Full:self.emit('IMAGE_SKIPPED',frame=frame,reason='writer busy')

    def run(self):
        while not self.stop.is_set() or not self.q.empty():
            try:frame,images,prefix=self.q.get(timeout=.25)
            except queue.Empty:continue
            for name,im in images.items():
                try:
                    ok,raw=cv2.imencode('.png',im,[cv2.IMWRITE_PNG_COMPRESSION,1])
                    if not ok:raise OSError('encode failed')
                    self.folder.mkdir(parents=True,exist_ok=True)
                    path=self.folder/(prefix+'_'+name+'.png')
                    tmp=path.with_suffix('.tmp')
                    try:tmp.write_bytes(raw.tobytes());tmp.replace(path)
                    finally:tmp.unlink(missing_ok=True)
                    self.emit('IMAGE',frame=frame,view=name,path=path.as_posix())
                except Exception as exc:self.emit('IMAGE_ERROR',frame=frame,reason=str(exc)[:180])
            self.q.task_done()

    def close(self):self.stop.set()


class LighthouseSearch:
    def __init__(self,early):
        self.e=early;self.ap=early.ap;self.afc=early.afc
        self.system=early.origin
        self.session=time.strftime('%Y%m%d-%H%M%S')+'_'+system_label(self.system)+'-'+uuid.uuid4().hex[:8]
        self.started=time.monotonic();self.frame=0;self.attempt=0;self.failed_count=0
        self.memory=VisualMemory();self.events=deque(maxlen=80);self.lock=threading.Lock()
        self.packet=dict(phase='Übernahme',fsd='Geladen' if early.force_confirmed else 'Unbekannt',throttle=None);self.active=True;self.full=False;self.level=0
        self.sweep=0.;self.round=0;self.last_key=None;self.after=0.;self.current=None
        self.next_ray=None;self.centered=0;self.track_steps=0;self.missing=0
        self.commit_at=None;self.attempt_ref=None;self.candidate_serial=0
        self.writer=None;self.last_wait=None;self.last_wait_at=0.
        self.recent=[];self.blocked_at=None;self.blocked_reason=None
        self.profile=None;self.calibrated=False;self.last_geometry=None
        self.clearance_ready=False;self.clearance_since=None;self.clearance_last=None;self.clearance_samples=0
        self.capture_missing_since=None;self.capture_retry_at=-1e9;self.capture_fallback=False
        self.capture_reason='No frame yet';self.capture_backend=None;self.mss_seq=0
        self.emit('START',origin=early.origin,target=early.target,
                  ship=getattr(self.ap,'current_ship_type',None),reason='normal recovery stalled',
                  thresholds=THRESHOLDS,model='existing YOLO compass/target CPU',
                  capture_method=getattr(getattr(self.ap.scr,'capture_source',None),'method','unknown'))
        # Optional pictures controlled by the local FSD control setting.
        # Create lazily, so the option can change during an existing session.

    def save_images(self,im,shown,filtered):
        if not self.afc.options.get('lighthouse_images',True):return
        if self.writer is None:self.writer=ImageWriter(self.emit,self.session)
        self.writer.submit(self.frame,{'original':im,'candidate':shown,'active-filter':filtered},capture_name(self.system,self.capture_stamp,self.frame))

    def emit(self,event,**data):
        line='LIGHTHOUSE.%s session=%s %s'%(event,self.session,json.dumps(data,ensure_ascii=True,separators=(',',':'),default=str))
        # Central existing autopilot logger only; monitor reads the same events.
        self.afc.log(line)
        with self.lock:self.events.append(time.strftime('%H:%M:%S')+' '+line)

    def wait(self,reason):
        now=time.monotonic()
        if self.last_wait!=reason or now-self.last_wait_at>=5.:
            self.last_wait=reason;self.last_wait_at=now;self.emit('WAIT',reason=reason)
        self.e.watch_state='Lighthouse: '+reason
        with self.lock:self.packet=dict(self.packet,phase=reason,fsd='Unbekannt' if 'flight status' in reason else self.packet.get('fsd','Geladen'))

    def snapshot(self):
        with self.lock:return dict(self.packet,events=tuple(self.events),active=self.active,
                                    session=self.session,elapsed=time.monotonic()-self.started)

    def close(self,reason):
        if not self.active:return
        self.active=False
        if self.writer:self.writer.close()
        self.emit('END',reason=reason,seconds=round(time.monotonic()-self.started,3),
                  attempts=self.attempt,failed=self.failed_count,frames=self.frame,
                  references=len(self.memory.refs),rounds=self.round)

    def pulse(self,key,seconds):
        e=self.e
        if not e.lighthouse_guard():return False
        elapsed=self.ap.keys.recovery_pulse(key,seconds,e.lighthouse_guard,continuous=True)
        self.emit('INPUT',key=key,requested=round(seconds,3),actual=round(elapsed,3),
                  frame=self.frame,attempt=self.attempt)
        if e.lighthouse_transition():return False
        self.after=time.monotonic()+.30
        if elapsed+.025<seconds:
            # Partial motion is not a failure of the rescue. Reacquire from a
            # fresh image; never assume the full requested rotation happened.
            e.lighthouse_guard()
            reason=e.lighthouse_block_reason or 'input/focus interruption'
            self.emit('INPUT_INTERRUPTED',key=key,reason=reason,actual=round(elapsed,3))
            self.clear_candidate()
            self.wait('Interrupted input; reacquire: '+reason)
            return False
        return True

    def throttle(self,percent):
        key='SetSpeed100' if percent else 'SetSpeedZero'
        if self.ap.speed_demand=='SCSpeed'+str(percent):return True
        if not self.pulse(key,.20):return False
        self.ap.speed_demand='SCSpeed'+str(percent)
        with self.lock:self.packet=dict(self.packet,throttle=percent)
        self.emit('THROTTLE',percent=percent,frame=self.frame)
        return True

    def mss_frame(self,source):
        # Only the foreground Elite client and exactly the calibrated geometry.
        # MSS is local to this rescue; no persistent setting or competing key owner.
        import win32gui as g
        import mss
        from EDAPCapture import TITLE
        def geometry():
            h=g.FindWindow(None,TITLE)
            if not h or g.GetForegroundWindow()!=h or not g.IsWindowVisible(h) or g.IsIconic(h):return None
            l,t,r,b=g.GetClientRect(h);x,y=g.ClientToScreen(h,(0,0))
            return h,(x,y,r-l,b-t)
        before=geometry()
        if not before or before[1]!=tuple(source.expected):raise RuntimeError('MSS foreground/client geometry mismatch')
        x,y,w,h=before[1];generation=source.generation
        with mss.mss() as grab:
            im=np.array(grab.grab(dict(left=x,top=y,width=w,height=h)))
        if geometry()!=before or generation!=source.generation:raise RuntimeError('MSS geometry changed during grab')
        if im.shape!=(h,w,4) or not np.any(im[:,:,:3]):raise RuntimeError('MSS returned empty/black frame')
        self.mss_seq+=1
        return generation,('MSS',self.mss_seq),time.monotonic(),im

    def capture(self):
        source=self.ap.scr.capture_source;now=time.monotonic()
        if now<self.after:
            self.capture_reason='Waiting for post-motion frame';return None
        frame=cached_frame(source) if source.method=='WGC' else None
        backend='WGC'
        if frame is None and source.method=='WGC':
            if self.capture_missing_since is None:self.capture_missing_since=now
            if now-self.capture_missing_since>=2. and now-self.capture_retry_at>=30.:
                self.capture_retry_at=now
                self.emit('CAPTURE_RECOVERY',method='WGC',status=source.status())
                try:
                    source.restart_for_route()
                    frame=cached_frame(source)
                except Exception as exc:
                    self.emit('CAPTURE_RECOVERY_FAILED',error=str(exc))
                self.capture_fallback=frame is None
            if frame is None and not self.capture_fallback:
                self.capture_reason='WGC frame unavailable: '+str(source.status());return None
        if frame is None:
            backend='MSS'
            try:frame=self.mss_frame(source)
            except Exception as exc:
                self.capture_reason='MSS frame unavailable: '+str(exc);return None
        else:
            self.capture_missing_since=None;self.capture_fallback=False
        generation,seq,stamp,image=frame
        if (generation,seq)==self.last_key or stamp<self.after:
            self.capture_reason='Waiting for new post-motion '+backend+' frame';return None
        camera=self.ap.optics.snapshot(image.shape[1],image.shape[0])
        if camera is None:
            self.capture_reason='FOV unavailable (Settings.xml); '+backend+' frame available';return None
        if backend!=self.capture_backend:
            self.capture_backend=backend;self.clear_candidate();self.recent=[]
            self.clearance_ready=False;self.clearance_since=None;self.clearance_last=None;self.clearance_samples=0
            self.emit('CAPTURE_SOURCE',method=backend,configured=source.method,generation=generation)
        self.last_key=(generation,seq)
        self.capture_reason=''
        return generation,seq,stamp,cv2.cvtColor(image,cv2.COLOR_BGRA2BGR),camera

    def clearance_step(self,brightness,stamp):
        # Preserve the old 3s/3-frame brightness rule for initial propulsion,
        # but permit zero-throttle optical turns to obtain a clear direction.
        if self.clearance_ready:return True
        limit=self.afc.options['star_area']
        if brightness is None or brightness[1]>limit:
            self.clearance_since=None;self.clearance_last=None;self.clearance_samples=0
            if brightness is None:
                self.wait('Clearance: hazard image unavailable');return False
            self.wait('Clearance: bright region %.2f%% (limit %.2f%%); turning at zero throttle'%(brightness[1],limit))
            self.sweep_step();return False
        if self.clearance_last is None or stamp-self.clearance_last>1.5:
            self.clearance_since=stamp;self.clearance_samples=0
        self.clearance_last=stamp;self.clearance_samples+=1
        if self.clearance_samples>=3 and stamp-self.clearance_since>=3.:
            self.clearance_ready=True;self.level=0;self.sweep=0.;self.round=0
            self.emit('CLEARANCE',brightness=brightness,limit=limit,samples=self.clearance_samples)
            return True
        self.wait('Clearance: collecting fresh clear samples');return False

    def detect(self,im,camera,regions,masks):
        from MachineLearning import ModelType
        from EDAPEarlyFSD import compass_point_geometry
        rows=[];views={};threshold=THRESHOLDS[self.level]
        def run(model,img,name):
            started=time.monotonic()
            ih,iw=img.shape[:2];s=min(1.,640/iw,360/ih)
            preview=cv2.resize(img,(max(1,round(iw*s)),max(1,round(ih*s))),interpolation=cv2.INTER_AREA)
            with self.lock:self.packet=dict(self.packet,filter=name,filtered=preview,phase='Analyse '+name)
            found=self.ap.mach_learn.model_predict(model,img,'',conf=.01,device='cpu') or []
            self.emit('FILTER',frame=self.frame,filter=name,threshold=threshold,
                      ms=round((time.monotonic()-started)*1000,1),
                      detections=[dict(kind=x.class_name,confidence=round(x.match_pct,4),
                       box=[float(x.bounding_quad.left),float(x.bounding_quad.top),float(x.bounding_quad.right),float(x.bounding_quad.bottom)]) for x in found])
            views[name]=img
            return found
        # Compass HUD is not a world-space camera image; never perspective-warp it.
        crop,rect=roi_image(im,camera,self.ap.scrReg.reg_pct['compass']['rect'])
        for strength in (0.,.65,.85,1.):
            name='compass-original' if strength==0 else 'compass-CLAHE-%d'%round(strength*100)
            view=crop if strength==0 else color_lens(crop,strength)
            matches=run(ModelType.Compass,view,name)
            comp=max((m for m in matches if m.class_name=='compass'),key=lambda m:m.match_pct,default=None)
            if comp is None or comp.match_pct<.40:continue
            for m in matches:
                if m.class_name!='navpoint' or m.match_pct<.01:continue
                xy=compass_point_geometry(comp.bounding_quad,m.bounding_quad,
                    self.ap._nav_cor_x,self.ap._nav_cor_y)
                if xy is None:continue
                x,y=xy
                if x*x+y*y>1.:continue
                ray=unit([x,-y,math.sqrt(max(0.,1-x*x-y*y))])
                q=m.bounding_quad
                rows.append(dict(kind='compass',ray=ray,confidence=min(m.match_pct,comp.match_pct),
                                 pixel=(rect[0]+(q.left+q.right)/2,rect[1]+(q.top+q.bottom)/2),
                                 sources=[name]))
        def masked(p):
            x,y=p
            return any(l<=x/camera.width<=r and t<=y/camera.height<=b for l,t,r,b in masks)
        def targets(view,mapper,name):
            for m in run(ModelType.Target,view,name):
                if m.class_name!='target' or m.match_pct<.01:continue
                q=m.bounding_quad; x=(q.left+q.right)/2;y=(q.top+q.bottom)/2
                p=mapper(x,y)
                if p is None or masked(p) or not (0<=p[0]<camera.width and 0<=p[1]<camera.height):continue
                rows.append(dict(kind='target',ray=unit(camera.ray(*p)),
                                 confidence=m.match_pct,pixel=p,sources=[name]))
        crop,rect=roi_image(im,camera,self.ap.scrReg.reg_pct['target']['rect'])
        targets(crop,lambda x,y:(x+rect[0],y+rect[1]),'target-original')
        # Additional individually calibrated windows. Use normalized virtual cameras.
        # For very large captures, only the virtual views are downscaled; map
        # every candidate back into the real original coordinate system.
        pcamera,pimage=camera,im
        if camera.width*camera.height>4_000_000:
            scale=math.sqrt(3_900_000/(camera.width*camera.height))
            pw,ph=max(8,round(camera.width*scale)),max(8,round(camera.height*scale))
            pcamera=Camera(pw,ph,camera.vfov)
            pimage=cv2.resize(im,(pw,ph),interpolation=cv2.INTER_AREA)
        for i,roi in enumerate(regions):
            if not self.e.lighthouse_guard():break
            rect=pixel_rect(pcamera,roi)
            lens=lens_map(pcamera,rect)
            corrected=lens.apply(pimage)
            def mapped(x,y):
                p=lens.source_xy(x,y)
                return (p[0]*camera.width/pcamera.width,p[1]*camera.height/pcamera.height) if p else None
            targets(corrected,mapped,'perspective-%02d'%(i+1))
        return merge_candidates(rows),views

    def annotate(self,im,rows,regions,masks,camera):
        out=im.copy()
        for rect,color in [(r,(80,180,80)) for r in regions]+[(r,(80,80,200)) for r in masks]:
            l,t,r,b=pixel_rect(camera,rect);cv2.rectangle(out,(l,t),(r,b),color,1)
        for c in rows:
            x,y=map(round,c['pixel'])
            color=(80,80,220) if c.get('previous') else (80,220,100)
            if self.current and c.get('id')==self.current.get('id'):color=(20,190,255)
            cv2.circle(out,(x,y),12,color,2)
            cv2.putText(out,'%s %.0f%%'%(c.get('id','?'),c['confidence']*100),(x+12,y-8),cv2.FONT_HERSHEY_SIMPLEX,.45,color,1,cv2.LINE_AA)
        return out

    def update_packet(self,im,views,rows,camera,regions,masks,phase):
        # Fixed-size thumbnails only; GUI does no recognition/filtering.
        shown=self.annotate(im,rows,regions,masks,camera)
        selected=(self.current or {}).get('sources',[])
        name=next((n for n in selected if n in views),next(reversed(views),'Original'))
        filtered=views.get(name,im)
        def thumb(a):
            h,w=a.shape[:2];s=min(1.,640/w,360/h)
            return cv2.resize(a,(max(1,round(w*s)),max(1,round(h*s))),interpolation=cv2.INTER_AREA)
        with self.lock:
            self.packet=dict(original=thumb(shown),filtered=thumb(filtered),filter=name,
                  phase=phase,frame=self.frame,round=self.round+1,threshold=THRESHOLDS[self.level],
                  candidates=[dict(id=c.get('id'),confidence=c['confidence'],kind=c['kind'],
                      sources=c['sources'],previous=bool(c.get('previous'))) for c in rows],
                  refs=len(self.memory.refs),attempts=self.attempt,failed=self.failed_count,
                  throttle=100 if self.full else 0,fov=camera.vfov,calibrated=self.calibrated,
                  fsd='Geladen',frame_time=self.capture_stamp)
        self.e.watch_state='Lighthouse: '+phase
        return shown,filtered

    def select(self,rows,matches,delta):
        if delta is not None:
            self.recent=[(kind,unit(delta.T@ray),until,attempt) for kind,ray,until,attempt in self.recent if until>=self.frame]
        else:
            # No trustworthy transformation: never blacklist by an old pixel position.
            self.recent=[]
        for c in rows:
            self.candidate_serial+=1;c['id']='K%06d'%self.candidate_serial
            previous=self.memory.failed(c,matches) if self.calibrated else None
            if previous is None:
                for kind,ray,until,attempt in self.recent:
                    if kind==c['kind'] and distance(ray,c['ray'])<=1.5:
                        previous=dict(attempt=attempt);break
            # Reconsider a prior failure after a complete threshold cycle.
            c['previous']=previous if self.round% (len(THRESHOLDS)+1)!=len(THRESHOLDS) else None
        available=[c for c in rows if not c['previous']]
        if self.current is not None:
            expected=unit(delta.T@self.current['ray']) if delta is not None and not self.missing else self.next_ray
            if expected is not None:
                close=[c for c in available if c['kind']==self.current['kind'] and distance(c['ray'],expected)<=5.]
                if close:
                    c=min(close,key=lambda c:distance(c['ray'],expected))
                    c['id']=self.current['id'];return c
            return None
        while self.level<len(THRESHOLDS)-1 and not any(c['confidence']>=THRESHOLDS[self.level] for c in available):
            self.level+=1
            self.emit('THRESHOLD',frame=self.frame,threshold=THRESHOLDS[self.level])
        return max((c for c in available if c['confidence']>=THRESHOLDS[self.level]),key=lambda c:(c['kind']=='target' and c['confidence']>=.75,c['confidence']),default=None)

    def clear_candidate(self):
        self.current=None;self.next_ray=None;self.centered=0;self.track_steps=0;self.missing=0

    def sweep_step(self):
        axis='pit' if self.sweep>=360. else 'yaw'
        deg=5. if axis=='pit' else min(5.,360.-self.sweep)
        key='PitchDownButton' if axis=='pit' else ('YawLeftButton' if (self.round//36)%2 else 'YawRightButton')
        rate=self.afc.effective_rate(axis,deg) or (15. if axis=='yaw' else 25.)
        seconds=max(.05,min(.60,deg/max(.1,rate)))
        if self.pulse(key,seconds):
            if axis=='pit':
                self.round+=1;self.sweep=0.;self.level=min(len(THRESHOLDS)-1,self.round)
            else:self.sweep+=rate*seconds
            self.emit('SEARCH',round=self.round+1,axis=axis,estimated_degrees=round(self.sweep,2),
                      threshold=THRESHOLDS[self.level])

    def step(self,now):
        from EDAPEarlyFSD import structured_brightness,overlay_contaminated
        e=self.e
        if e.lighthouse_transition():self.close('jump transition');return
        if not e.lighthouse_guard():
            reason=e.lighthouse_block_reason
            if self.full:
                # A bounded trial must not silently become unbounded during a safety pause.
                # Existing route failure handling requests zero when flight state permits.
                e.fail_lighthouse('jump trial interrupted: '+reason);self.close(reason);return
            if reason!=getattr(self,'blocked_reason',None):
                self.blocked_reason=reason;self.blocked_at=now
            # No input during unknown/focus/unsafe state. Never toggle FSD blindly.
            if reason in ('manual stop / shutdown','terminal error','route changed','manual calibration active') or reason.startswith('game hazard') or (reason=='charge not confirmed' and now-self.blocked_at>=3.):
                e.fail_lighthouse(reason);self.close(reason);return
            self.wait('Safety pause: '+reason);return
        self.blocked_reason=None;self.blocked_at=None
        if self.full:
            if now-self.commit_at<ATTEMPT_SECONDS:return
            if not self.throttle(0):return
            self.full=False;self.failed_count+=1
            if self.attempt_ref:
                c,new,matches=self.attempt_ref
                ref=self.memory.record(c,new,matches,self.attempt)
                self.recent.append((c['kind'],c['ray'],self.frame+12,self.attempt))
                self.emit('RESULT',attempt=self.attempt,candidate=c['id'],result='no jump transition',
                          reference=ref,not_proven_false=True)
            self.clear_candidate();self.attempt_ref=None
            self.level=0
            self.wait('Attempt ended; search continues at zero throttle')
            return
        if self.ap.speed_demand!='SCSpeed0':
            self.throttle(0);return
        cap=self.capture()
        if cap is None:self.wait(self.capture_reason);return
        generation,seq,stamp,im,camera=cap
        if overlay_contaminated(im):self.wait('Own overlay in frame');return
        self.frame+=1;self.capture_stamp=stamp
        ih,iw=im.shape[:2];s=min(1.,640/iw,360/ih)
        thumbnail=cv2.resize(im,(max(1,round(iw*s)),max(1,round(ih*s))),interpolation=cv2.INTER_AREA)
        with self.lock:self.packet=dict(self.packet,original=thumbnail,frame=self.frame,frame_time=stamp,fsd='Geladen',throttle=0,phase='Bildgedächtnis')
        if not self.clearance_ready:
            sun,_=roi_image(im,camera,self.ap.scrReg.reg_pct['sun']['rect'])
            brightness=structured_brightness(sun,e.brightness_threshold())
            if not self.clearance_step(brightness,stamp):return
        geo=(camera.width,camera.height,camera.vfov,getattr(self.ap,'current_ship_type',None))
        if geo!=self.last_geometry:
            self.profile=load_regions(geo[3],camera);self.last_geometry=geo;self.clear_candidate();self.recent=[]
            self.emit('OPTICS',frame=self.frame,geometry=camera.metadata(),regions=self.profile[0],
                      masks=self.profile[1],calibration_matches=self.profile[2])
        regions,masks,self.calibrated=self.profile
        # A geometry mismatch suspends automatic prior-failure suppression, not the optical search.
        start=time.monotonic()
        new=self.memory.feature(im,camera,regions,masks,self.frame)
        matches,best,delta=self.memory.observe(new)
        self.emit('MEMORY',frame=self.frame,reference=best,matched=[(k,n) for k,(r,n) in matches.items()],
                  references=len(self.memory.refs),feature_count=len(new.rays),budget_full=self.memory.full,
                  reference_bytes=sum(r.rays.nbytes+(r.desc.nbytes if r.desc is not None else 0)+
                      (r.thumbnail.nbytes if r.thumbnail is not None else 0) for r in self.memory.refs),
                  image_queue=self.writer.q.qsize() if self.writer else 0)
        rows,views=self.detect(im,camera,regions,masks)
        c=self.select(rows,matches,delta)
        self.emit('CANDIDATES',frame=self.frame,ms=round((time.monotonic()-start)*1000,1),
                  rows=[dict(id=x['id'],kind=x['kind'],confidence=round(x['confidence'],4),
                        pixel=[round(v,2) for v in x['pixel']],ray=x['ray'].tolist(),sources=x['sources'],
                        previous_attempt=x['previous']['attempt'] if x['previous'] else None) for x in rows],
                  selected=c['id'] if c else None)
        if not e.lighthouse_guard() or e.lighthouse_transition():return
        if self.ap.scr.capture_source.generation!=generation or time.monotonic()-stamp>MAX_FRAME_AGE:
            self.wait('Analysis too old; fresh frame required');return
        if c is None:
            if self.current:
                self.missing+=1
                if self.missing<2:
                    self.update_packet(im,views,rows,camera,regions,masks,'Confirm / reacquire candidate');return
                self.emit('REJECT',candidate=self.current['id'],reason='tracking lost; not marked false')
                self.clear_candidate()
            self.update_packet(im,views,rows,camera,regions,masks,'Search sweep')
            if not rows or all(x['previous'] for x in rows):
                self.level=min(len(THRESHOLDS)-1,self.level+1)
            self.sweep_step();return
        self.missing=0;self.current=c
        yaw,pitch=vector_angles(c['ray'])
        self.next_ray=c['ray']
        shown,filtered=self.update_packet(im,views,rows,camera,regions,masks,'Align '+c['id'])
        center_limit=CENTER_STRONG if c['confidence']>=.75 else CENTER_WEAK
        if math.hypot(yaw,pitch)<=center_limit:
            self.centered+=1
            if self.centered<2:return
            sun,_=roi_image(im,camera,self.ap.scrReg.reg_pct['sun']['rect'])
            brightness=structured_brightness(sun,e.brightness_threshold())
            limit=LIGHTHOUSE_MAX_BRIGHT_AREA if c['confidence']>=.75 else min(5.,LIGHTHOUSE_MAX_BRIGHT_AREA)
            self.save_images(im,shown,filtered)
            if not brightness_trial_allowed(brightness,c['confidence']):
                self.emit('REJECT',candidate=c['id'],reason='brightness unavailable or weak candidate with warning',brightness=brightness,limit=limit)
                self.clear_candidate();self.sweep_step();return
            warning=brightness[1]>limit
            if warning:
                self.emit('BRIGHTNESS_WARNING',candidate=c['id'],brightness=brightness,limit=limit,
                          decision='bounded strong-candidate jump trial')
            if not e.lighthouse_guard() or e.lighthouse_transition():return
            self.attempt+=1
            self.emit('ATTEMPT',attempt=self.attempt,candidate=c['id'],frame=self.frame,
                      confidence=c['confidence'],yaw=yaw,pitch=pitch,brightness=brightness,
                      brightness_warning=warning,max_seconds=ATTEMPT_SECONDS)
            # Deadline starts before the key is issued, not after rendering previews.
            self.ap.speed_demand=None
            self.commit_at=time.monotonic()
            self.full=True;self.attempt_ref=(c,new,matches)
            if self.throttle(100):
                self.wait('Jump attempt '+c['id'])
            else:
                # A partially delivered key can still have changed the throttle.
                self.commit_at-=ATTEMPT_SECONDS
            return
        self.centered=0;self.track_steps+=1
        if self.track_steps>=18:
            self.save_images(im,shown,filtered)
            self.emit('REJECT',candidate=c['id'],reason='alignment did not converge; resume search')
            self.recent.append((c['kind'],c['ray'],self.frame+8,'alignment deferred'))
            # No permanent false classification without a real jump trial.
            self.clear_candidate();self.sweep_step();return
        axis='yaw' if abs(yaw)>=abs(pitch) else 'pit'
        error=yaw if axis=='yaw' else pitch
        key=('YawRightButton' if error>0 else 'YawLeftButton') if axis=='yaw' else ('PitchUpButton' if error>0 else 'PitchDownButton')
        deg=min(5.,abs(error)*.65)
        rate=self.afc.effective_rate(axis,deg) or (15. if axis=='yaw' else 25.)
        seconds=max(.05,min(.35,deg/max(.1,rate)))
        self.emit('ALIGN',candidate=c['id'],yaw=round(yaw,3),pitch=round(pitch,3),key=key)
        if self.pulse(key,seconds):self.next_ray=unit(aim_rotation(key,rate*seconds).T@c['ray'])
