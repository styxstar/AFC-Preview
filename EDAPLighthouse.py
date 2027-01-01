"""Lighthouse 2: autonomous, isolated visual sky survey. No FSD/throttle changes."""
import math, time, threading, json, logging
from pathlib import Path
import numpy as np
import cv2

LOG=logging.getLogger(__name__)
# Normalized example cone, not a stored reference image.
ROI=(.35,.388,.65,.612)
W,H=720,360

def unit(v):
    return v/np.maximum(np.linalg.norm(v,axis=-1,keepdims=True),1e-12)

def direction(yaw,pitch):
    y,p=np.radians([yaw,pitch])
    return np.array([np.sin(y)*np.cos(p),np.sin(p),np.cos(y)*np.cos(p)])

def angles(v):
    return math.degrees(math.atan2(v[0],v[2])),math.degrees(math.asin(np.clip(v[1],-1,1)))

def rotation(a,b):
    # Previous camera rays a = R @ current camera rays b.
    u,_,vt=np.linalg.svd(a.T@b)
    d=np.eye(3);d[-1,-1]=np.linalg.det(u@vt)
    return u@d@vt

def angle(r):
    return math.degrees(math.acos(np.clip((np.trace(r)-1)/2,-1,1)))

def fit_rotation(a,b,tolerance=.0035):
    if len(a)<8:return None,0
    rng=np.random.default_rng(42);best=None;count=0
    for _ in range(90):
        ids=rng.choice(len(a),3,replace=False)
        r=rotation(a[ids],b[ids])
        err=np.linalg.norm(a-b@r.T,axis=1)
        good=err<tolerance
        if good.sum()>count:
            best=good;count=int(good.sum())
    if count<8 or count<.55*len(a):return None,count
    r=rotation(a[best],b[best])
    return r,count

class SkyMap:
    def __init__(self,width,height,vfov):
        self.width=width;self.height=height
        if not 10<vfov<150:raise ValueError('Invalid vertical field of view')
        self.f=height/(2*math.tan(math.radians(vfov/2)))
        self.l,self.t,self.r,self.b=[round(v*s) for v,s in zip(ROI,(width,height,width,height))]
        self.cw=self.r-self.l;self.ch=self.b-self.t
        self.half_h=math.degrees(math.atan(self.cw/(2*self.f)))
        self.half_v=math.degrees(math.atan(self.ch/(2*self.f)))
        self.pose=np.eye(3);self.last=None;self.previous=None
        self.map=np.zeros((H,W,3),np.uint8);self.seen=np.zeros((H,W),bool)
        lon,lat=np.meshgrid(np.radians((np.arange(W)+.5)*360/W-180),np.radians(90-(np.arange(H)+.5)*180/H))
        self.rays=np.stack((np.sin(lon)*np.cos(lat),np.sin(lat),np.cos(lon)*np.cos(lat)),axis=-1).reshape(-1,3).astype(np.float32)
        self.weights=np.cos(lat);self.records=[];self.last_saved=None
        self.sift=cv2.SIFT_create(nfeatures=700,contrastThreshold=.006)
        self.match=cv2.BFMatcher(cv2.NORM_L2)
        self.keyframes=[];self.loop_closures=0;self.travel=0.;self.samples=0;self.last_angle=0.;self.inliers=0
        self.prev_feature=None
        self.current_feature=None;self.overlap=0;self.new_pixels=0;self.map_similarity=None;self.last_relocalized=False
    def crop(self,frame):
        if frame.shape[:2]!=(self.height,self.width):raise ValueError('Capture geometry changed')
        return frame[self.t:self.b,self.l:self.r,:3].copy()
    def mask(self,im):
        # Exclude fixed reticle and highly saturated HUD pixels from registration.
        m=np.full(im.shape[:2],255,np.uint8)
        x,y=self.width//2-self.l,self.height//2-self.t
        cv2.circle(m,(x,y),max(9,round(self.height*.014)),0,-1)
        hsv=cv2.cvtColor(im,cv2.COLOR_BGR2HSV)
        hud=((hsv[:,:,1]>170)&(hsv[:,:,2]>120)).astype(np.uint8)*255
        hud=cv2.dilate(hud,np.ones((3,3),np.uint8))
        m[hud>0]=0
        m[:4]=0;m[-4:]=0;m[:,:4]=0;m[:,-4:]=0
        return m
    def gray(self,im):
        g=cv2.cvtColor(im,cv2.COLOR_BGR2GRAY)
        return cv2.createCLAHE(clipLimit=3.,tileGridSize=(8,8)).apply(g)
    def ray(self,p):
        p=np.asarray(p).reshape(-1,2)
        return unit(np.column_stack(((p[:,0]+self.l-(self.width-1)/2)/self.f,((self.height-1)/2-p[:,1]-self.t)/self.f,np.ones(len(p)))))
    def features(self,im):
        return self.sift.detectAndCompute(self.gray(im),self.mask(im))
    def compare_features(self,old,new):
        ka,da=old;kb,db=new
        if da is None or db is None or len(db)<2:return None,0
        pairs=[m for pair in self.match.knnMatch(da,db,k=2) if len(pair)==2 for m,n in [pair] if m.distance<.72*n.distance]
        if len(pairs)<8:return None,len(pairs)
        a=np.array([ka[m.queryIdx].pt for m in pairs]);b=np.array([kb[m.trainIdx].pt for m in pairs])
        return fit_rotation(self.ray(a),self.ray(b))
    def compare(self,old,new):
        ga,gb=self.gray(old),self.gray(new)
        a=cv2.goodFeaturesToTrack(ga,400,.005,4,mask=self.mask(old))
        if a is not None and len(a)>=8:
            b,s,_=cv2.calcOpticalFlowPyrLK(ga,gb,a,None,winSize=(31,31),maxLevel=3)
            if b is not None:
                back,s2,_=cv2.calcOpticalFlowPyrLK(gb,ga,b,None,winSize=(31,31),maxLevel=3)
                if back is not None:
                    aa=a.reshape(-1,2);bb=b.reshape(-1,2)
                    x=np.rint(bb[:,0]).astype(int);y=np.rint(bb[:,1]).astype(int)
                    valid=(s.ravel()==1)&(s2.ravel()==1)&(np.linalg.norm(aa-back.reshape(-1,2),axis=1)<1.2)&(x>=4)&(x<self.cw-4)&(y>=4)&(y<self.ch-4)
                    idx=np.where(valid)[0];m=self.mask(new)
                    idx=idx[m[y[idx],x[idx]]>0]
                    if len(idx)>=8:
                        r,n=fit_rotation(self.ray(aa[idx]),self.ray(bb[idx]))
                        if r is not None and angle(r)<min(self.half_h,self.half_v)*1.5:return r,n
        return self.compare_features(self.features(old),self.features(new))
    def observe(self,frame):
        im=self.crop(frame);self.samples+=1;self.last_angle=0.;self.current_feature=None;self.last_relocalized=False
        if self.previous is None:
            self.previous=im;self.last=im
            self.current_feature=self.features(im)
            self.keyframes.append((self.pose.copy(),self.current_feature,0.))
            return True
        r,n=self.compare(self.previous,im)
        if r is None or angle(r)>max(self.half_h,self.half_v)*2:
            # Relocalize close to the last measured pose, never reset the survey
            # cursor from an unrelated distant frame. Prefer strong matches.
            new=self.features(im);best=None
            nearby=sorted(self.keyframes,key=lambda k:angle(self.pose.T@k[0]))[:16]
            for pose,feature,_ in nearby:
                rr,nn=self.compare_features(feature,new)
                if rr is None or nn<12:continue
                candidate=pose@rr
                distance=angle(self.pose.T@candidate)
                if distance>max(self.half_h,self.half_v)*1.6:continue
                if best is None or nn>best[0]:best=(nn,distance,candidate)
            if best is None:return False
            n,self.last_angle,self.pose=best
            self.previous=im;self.last=im;self.inliers=n
            self.current_feature=new;self.last_relocalized=True
            return True
        self.last_angle=angle(r);self.travel+=self.last_angle
        self.pose=self.pose@r;self.previous=im;self.last=im;self.inliers=n
        # The ordered survey owns loop closure; generic matches must not jump
        # the pose/cursor in the middle of a ring.
        return True
    def feature_now(self):
        if self.current_feature is None:self.current_feature=self.features(self.last)
        return self.current_feature
    def paint(self):
        self.overlap=0;self.new_pixels=0;self.map_similarity=None
        if self.last is None:return
        local=self.rays@self.pose
        z=local[:,2];x=local[:,0]*self.f/np.maximum(z,1e-8)+(self.width-1)/2-self.l
        y=-local[:,1]*self.f/np.maximum(z,1e-8)+(self.height-1)/2-self.t
        ids=np.where((z>0)&(x>=4)&(x<self.cw-4)&(y>=4)&(y<self.ch-4))[0]
        if not len(ids):return
        px=np.rint(x[ids]).astype(int);py=np.rint(y[ids]).astype(int)
        good=self.mask(self.last)[py,px]>0;ids=ids[good];px=px[good];py=py[good]
        # Compare every valid projected sample against the accumulated map.
        # Overlap is useful diagnostic evidence, not permission to repaint.
        existing=self.seen.ravel()[ids]
        self.overlap=int(existing.sum())
        colors=self.last[py,px]
        if self.overlap>=32:
            old=self.map.reshape(-1,3)[ids[existing]].astype(np.float32).mean(axis=1)
            new=colors[existing].astype(np.float32).mean(axis=1)
            old-=old.mean();new-=new.mean()
            den=float(np.linalg.norm(old)*np.linalg.norm(new))
            if den>1e-5:self.map_similarity=round(float(np.clip(old@new/den,-1,1)),4)
        fresh=~existing;self.new_pixels=int(fresh.sum())
        self.map.reshape(-1,3)[ids[fresh]]=colors[fresh]
        self.seen.ravel()[ids[fresh]]=True
    def coverage(self):
        return float(100*np.sum(self.weights*self.seen)/np.sum(self.weights))
    def save_frame(self,path):
        if self.last_saved is not None and angle(self.last_saved.T@self.pose)<max(1.,self.half_v*.55):return
        if len(self.records)>=4000:return
        name='frame_%05d.png'%len(self.records)
        if not cv2.imwrite(str(path/name),self.last,[cv2.IMWRITE_PNG_COMPRESSION,2]):raise OSError('Cannot save image')
        yaw,pitch=angles(self.pose[:,2])
        row=dict(file=name,time=time.time(),yaw=yaw,pitch=pitch,rotation=self.pose.tolist(),inliers=self.inliers,roi=list(ROI),focal_pixels=self.f,frame_size=[self.width,self.height],new_pixels=self.new_pixels,overlap_pixels=self.overlap,map_similarity=self.map_similarity)
        with (path/'frames.jsonl').open('a',encoding='utf-8') as f:f.write(json.dumps(row)+'\n')
        self.records.append(row);self.last_saved=self.pose.copy()
        self.keyframes.append((self.pose.copy(),self.feature_now(),self.travel))
    def preview(self):
        out=self.map.copy()
        out[~self.seen]=(23,19,15)
        yaw,pitch=angles(self.pose[:,2]);x=int(((yaw+180)%360)/360*W);y=int(np.clip((90-pitch)/180*H,0,H-1))
        cv2.drawMarker(out,(x,y),(0,195,255),cv2.MARKER_CROSS,13,1)
        return out
    def waypoints(self):
        # True sphere coordinates, not yaw-only circles after pitching.
        step=max(1.,self.half_v*1.15);lats=[0.]
        lats+=list(np.arange(-step,-90,-step))+[-90.]
        lats+=list(np.arange(step,90,step))+[90.]
        for i,p in enumerate(lats):
            n=max(1,math.ceil(360*max(0.,math.cos(math.radians(p)))/(self.half_h*1.2)))
            for j in range(n+1 if n>1 else 1):
                yield direction((j if i%2==0 else -j)*360/n,p),i+1
    def next_gap(self,exclude=None):
        ids=np.flatnonzero(~self.seen.ravel())
        if not len(ids):return None
        # Prefer substantial unobserved areas, not isolated masked reticle pixels.
        missing=(~self.seen).astype(np.float32)
        density=cv2.blur(missing,(9,9)).ravel()[ids]
        dist=self.rays[ids]@self.pose[:,2]
        score=density+.12*dist
        if exclude is not None:score-=2*(self.rays[ids]@exclude>.999)
        return self.rays[ids[np.argmax(score)]]

def wrap_degrees(value):
    return (value+180.)%360.-180.

def survey_latitudes(half_v):
    # Begin where the pilot parked; complete the southern hemisphere first,
    # then transfer once to the first northern ring. Poles are caps, not rings.
    step=max(1.,half_v*1.15)
    return [0.]+list(np.arange(-step,-90,-step))+[-90.]+list(np.arange(step,90,step))+[90.]

class RingSurvey:
    """Ordered world-coordinate sweep. Time controls pulse size, not progress."""
    def __init__(self,half_h,half_v):
        self.half_h=half_h;self.half_v=half_v
        self.lats=survey_latitudes(half_v);self.index=0;self.phase='transition'
        self.sign=1;self.transfer_lon=None;self.previous_lon=None
        self.progress=0.;self.ref_pose=None;self.ref_feature=None
        self.departed=False;self.return_votes=0;self.return_inliers=0
        self.completed=0;self.poles=0;self.last_delta=0.;self.last_event=''
        self.gap_target=None;self.last_gap_coverage=None;self.gap_attempts=0
    @property
    def ring(self):return self.index+1 if self.index<len(self.lats) else 0
    @property
    def latitude(self):return float(self.lats[self.index]) if self.ring else None
    def status(self):
        return dict(ring=self.ring,ring_total=len(self.lats),phase=self.phase,
            ring_latitude=self.latitude,ring_progress=round(self.progress,2),
            ring_direction='east' if self.sign>0 else 'west',rings_completed=self.completed,
            poles_completed=self.poles,return_inliers=self.return_inliers,
            return_votes=self.return_votes,last_event=self.last_event)
    def advance(self,lon,pole=False):
        if pole:self.poles+=1
        else:self.completed+=1
        self.last_event='Pole cap sampled' if pole else 'Visual ring closure confirmed'
        self.index+=1;self.phase='transition' if self.ring else 'gaps'
        self.transfer_lon=lon;self.progress=0.;self.previous_lon=None
        self.ref_pose=None;self.ref_feature=None;self.departed=False
        self.return_votes=0;self.return_inliers=0;self.last_delta=0.
        # Alternate only at an explicitly finished ring/cap.
        self.sign=1 if self.index%2==0 else -1
    def update(self,sky):
        """Called for every accepted distinct frame, returns next world target
        or None for a stationary additional confirmation / completed survey."""
        lon,lat=angles(sky.pose[:,2])
        tol=max(.6,self.half_v*.17)
        if self.phase=='gaps':
            if sky.coverage()>=99.5:self.phase='complete';return None
            if self.gap_target is None:self.gap_target=sky.next_gap()
            if self.gap_target is None:self.phase='complete';return None
            if math.degrees(math.acos(np.clip(sky.pose[:,2]@self.gap_target,-1,1)))<=tol:
                cov=sky.coverage()
                if self.last_gap_coverage is not None and cov<=self.last_gap_coverage+1e-6:self.gap_attempts+=1
                else:self.gap_attempts=0
                self.last_gap_coverage=cov
                # Avoid endlessly targeting a single masked reticle hole.
                self.gap_target=sky.next_gap(exclude=self.gap_target)
                if self.gap_attempts>=12:self.phase='gap_stalled';self.last_event='Residual gaps require review';return None
            return self.gap_target
        if self.phase in ('complete','gap_stalled'):return None
        latitude=self.latitude
        if self.phase=='transition':
            if self.transfer_lon is None:self.transfer_lon=lon
            goal=direction(self.transfer_lon,latitude)
            distance=math.degrees(math.acos(np.clip(sky.pose[:,2]@goal,-1,1)))
            if distance>tol:return goal
            if abs(latitude)==90.:
                self.advance(self.transfer_lon,pole=True);return None
            # Start each ring on the first well-localized frame, not a previous
            # ring or an elapsed-time guess. Require adequate star features.
            feature=sky.feature_now()
            if feature[1] is None or len(feature[1])<12:
                self.last_event='Waiting for textured ring reference';return None
            self.ref_pose=sky.pose.copy();self.ref_feature=feature
            self.previous_lon=lon;self.progress=0.;self.phase='sweep'
            self.last_event='Ring reference captured'
            self.departed=False;self.return_votes=0
        else:
            delta=wrap_degrees(lon-self.previous_lon)*self.sign
            self.previous_lon=lon
            # Reject discontinuities from uncertain pose jumps, not actual
            # signed progress. Near poles longitude changes faster than yaw.
            bound=min(90.,max(12.,self.half_h*2/max(.18,abs(math.cos(math.radians(lat))))))
            self.last_delta=delta
            if abs(delta)<=bound:self.progress+=delta
            if self.progress>=max(45.,self.half_h*3):self.departed=True
        # Compare every accepted frame with this ring's original reference.
        # A match at start or after a reversal is not a full rotation.
        r,n=sky.compare_features(self.ref_feature,sky.feature_now())
        self.return_inliers=n
        close=False
        if r is not None and n>=12:
            reference_direction=self.ref_pose[:,2]
            candidate=self.ref_pose@r
            center_error=math.degrees(math.acos(np.clip(candidate[:,2]@reference_direction,-1,1)))
            pose_error=angle(sky.pose.T@candidate)
            close=(center_error<=max(2.,self.half_v*.45) and pose_error<=max(12.,self.half_h*1.6))
        if self.departed and self.progress>=max(320.,360.-self.half_h*1.1) and abs(lat-latitude)<=tol*1.5 and close:
            self.return_votes+=1
            if self.return_votes>=2:
                sky.pose=candidate;sky.loop_closures+=1
                self.advance(angles(candidate[:,2])[0]);return None
            self.last_event='Ring start seen; confirming with another frame'
            return None
        self.return_votes=0
        # Track the latitude in the fixed world coordinate frame. A local
        # yaw alone after pitching is not a latitude circle.
        if abs(lat-latitude)>tol:
            self.last_event='Bounded cross-track latitude correction'
            return direction(lon,latitude)
        step=min(22.,max(2.,self.half_h*.6/max(.18,math.cos(math.radians(latitude)))))
        self.last_event='Sweeping current ring'
        return direction(lon+self.sign*step,latitude)

def command_motion(old_pose,new_pose,name):
    """Signed actual camera-axis rotation, not the norm of an arbitrary move."""
    r=old_pose.T@new_pose
    yaw,pitch=angles(r[:,2])
    if name=='YawRightButton':return yaw
    if name=='YawLeftButton':return -yaw
    if name=='PitchUpButton':return pitch
    if name=='PitchDownButton':return -pitch
    return 0.

class LighthouseTest:
    def __init__(self,afc):
        self.afc=afc;self.busy=False;self.pending=False;self.stop=threading.Event()
        self.lock=threading.RLock();self.state='Idle';self.image=None;self.stats={};self.folder=None;self.mode='mapping';self.vision_packet=None
    def request(self,mode='mapping'):
        from EDAPCapture import busy_reasons
        with self.lock:
            reasons=busy_reasons(self.afc.ap,exclude=self)
            if self.busy or reasons or getattr(self.afc.early,'owned',False):
                self.state='Stop all assists first: '+', '.join(reasons);return self.state
            if mode not in ('mapping','continuous','guided'):raise ValueError('Unknown Lighthouse test mode')
            self.mode=mode;self.stop.clear();self.busy=True;self.pending=True;self.state='Starting '+mode+' test';self.image=None;self.stats={};self.folder=None;self.vision_packet=None
            return self.state
    def cancel(self):
        self.stop.set()
        with self.lock:
            if self.pending:self.pending=False;self.busy=False;self.state='Stopped'
    def snapshot(self):
        with self.lock:return dict(busy=self.busy,state=self.state,**self.stats)
    def publish(self,sky,**extra):
        with self.lock:
            self.image=sky.preview()
            yaw,pitch=angles(sky.pose[:,2])
            self.stats=dict(coverage=round(sky.coverage(),2),frames=len(sky.records),samples=sky.samples,loop_closures=sky.loop_closures,yaw=round(yaw,2),pitch=round(pitch,2),inliers=sky.inliers,folder=str(self.folder),overlap=sky.overlap,new_pixels=sky.new_pixels,map_similarity=sky.map_similarity,**extra)
    def run_pending(self):
        with self.lock:
            if not self.pending:return
            self.pending=False
        if self.mode=='continuous':
            self.run_continuous();return
        if self.mode=='guided':
            from EDAPLighthouseGuided import run_guided
            run_guided(self);return
        ap=self.afc.ap;sky=None;grabber=None;survey=None;confirmed=0;sent=0
        def alive():return not self.stop.is_set() and not getattr(ap,'terminate',False)
        def pause(s):
            self.state=s;self.stop.wait(.5)
        try:
            import win32gui
            from Screen import set_focus_elite_window
            from directinput import PressKey,ReleaseKey
            source=ap.scr.capture_source
            from EDAP_data import FlagsInMainShip,FlagsDocked,FlagsLanded,FlagsFsdJump,FlagsFsdCharging
            def cockpit():
                try:
                    d=json.loads(Path(ap.status.file_path).read_text(encoding='utf-8'))
                    flags=d['Flags']
                    return d.get('GuiFocus')==0 and bool(flags&FlagsInMainShip) and not bool(flags&(FlagsDocked|FlagsLanded|FlagsFsdJump|FlagsFsdCharging))
                except (OSError,ValueError,TypeError,KeyError):return False
            self.folder=Path('logs/lighthouse')/(time.strftime('%Y%m%d-%H%M%S')+'-%03d'%int(time.time()%1*1000))
            self.folder.mkdir(parents=True,exist_ok=False)
            def focus():
                hwnd=win32gui.FindWindow(None,'Elite - Dangerous (CLIENT)')
                if not hwnd or win32gui.IsIconic(hwnd):return None
                if win32gui.GetForegroundWindow()!=hwnd:
                    set_focus_elite_window();self.stop.wait(.2)
                return hwnd if win32gui.GetForegroundWindow()==hwnd else None
            def frame(hwnd):
                nonlocal grabber
                if not hwnd or win32gui.GetForegroundWindow()!=hwnd:raise RuntimeError('Waiting for Elite focus')
                if source.method=='WGC':return source.frame(flight=False)
                import mss
                if grabber is None:grabber=mss.mss()
                l,t,r,b=win32gui.GetClientRect(hwnd);x,y=win32gui.ClientToScreen(hwnd,(0,0))
                return np.asarray(grabber.grab(dict(left=x,top=y,width=r-l,height=b-t)))
            def pulse(hwnd,name,seconds):
                if not cockpit():return False
                key=ap.keys.keys.get(name)
                if not key:raise RuntimeError('Missing binding: '+name)
                pressed=[]
                try:
                    for k in [*key.get('mods',[]),key['key']]:
                        if not alive() or win32gui.GetForegroundWindow()!=hwnd:return False
                        if PressKey(k)==0:raise RuntimeError('Windows rejected SendInput: '+name)
                        pressed.append(k)
                    end=time.monotonic()+seconds
                    while alive() and win32gui.GetForegroundWindow()==hwnd and time.monotonic()<end:
                        self.stop.wait(min(.02,max(0.,end-time.monotonic())))
                    return alive() and win32gui.GetForegroundWindow()==hwnd
                finally:
                    for k in reversed(pressed):
                        if ReleaseKey(k)==0:ReleaseKey(k)
            last_command=None;misses=0;rate={'yaw':10.,'pitch':10.};last_frame=None
            recovery_used=0.;wrong_direction=0
            while alive():
                try:
                    hwnd=focus()
                    if not hwnd:pause('Waiting for Elite foreground');continue
                    if not cockpit():pause('Waiting for steerable cockpit (no status age limit)');continue
                    im=frame(hwnd)
                    if source.method=='WGC' and im is last_frame:
                        self.stop.wait(.04);continue
                    last_frame=im
                    if sky is None:
                        h,w=im.shape[:2];sky=SkyMap(w,h,float(ap.ver_fov))
                        survey=RingSurvey(sky.half_h,sky.half_v)
                    ok=sky.observe(im)
                    if not ok:
                        misses+=1;self.state='Orientation uncertain - map and ring retained'
                        # Bounded recovery of the previous view, never advance
                        # the ring or discard the panorama on a failed match.
                        if last_command and misses%5==0 and recovery_used<last_command[1]:
                            opposite={'YawLeftButton':'YawRightButton','YawRightButton':'YawLeftButton','PitchUpButton':'PitchDownButton','PitchDownButton':'PitchUpButton'}
                            hold=min(.12,last_command[1]-recovery_used)
                            if hold>=.03:
                                recovery_used+=hold;sent+=1
                                LOG.info('LIGHTHOUSE MAP bounded relocalization ring=%s hold=%.3f',survey.ring,hold)
                                pulse(hwnd,opposite[last_command[0]],hold);self.stop.wait(.18)
                        self.stop.wait(.12);continue
                    misses=0
                    if last_command:
                        movement=command_motion(last_command[3],sky.pose,last_command[0])
                        if movement>.10:
                            confirmed+=1;axis=last_command[2];wrong_direction=0
                            measured=movement/max(.05,last_command[1])
                            rate[axis]=max(.5,min(120.,.75*rate[axis]+.25*measured))
                        elif movement<-.10:
                            wrong_direction+=1
                            LOG.warning('LIGHTHOUSE MAP wrong-direction response %s %.3f degrees',last_command[0],movement)
                            self.state='Wrong-direction response - checking orientation'
                        else:
                            rate[last_command[2]]=max(.5,rate[last_command[2]]*.85)
                            self.state='No motion confirmed - retrying input'
                        last_command=None;recovery_used=0.
                    old_ring=survey.ring;old_phase=survey.phase
                    target=survey.update(sky)
                    sky.paint();sky.save_frame(self.folder)
                    if survey.ring!=old_ring or survey.phase!=old_phase:
                        LOG.info('LIGHTHOUSE MAP phase %s',survey.status())
                    self.publish(sky,sent=sent,confirmed=confirmed,**survey.status())
                    if not alive():break
                    if survey.phase=='complete':
                        self.state='Survey complete (>=99.5% projected coverage)';break
                    if survey.phase=='gap_stalled':
                        self.state='Ordered survey complete - residual gaps retained for review';break
                    if target is None:
                        self.state=f'Ring {survey.ring or "gap"} | {survey.last_event}'
                        self.stop.wait(.08);continue
                    local=sky.pose.T@target
                    yaw,pitch=angles(local)
                    if abs(yaw)>max(.7,abs(pitch)*1.15):
                        axis='yaw';err=yaw;name='YawRightButton' if err>0 else 'YawLeftButton';limit=sky.half_h
                    else:
                        axis='pitch';err=pitch;name='PitchUpButton' if err>0 else 'PitchDownButton';limit=sky.half_v
                    # Keep steps short to retain overlap and re-observe after
                    # every impulse. Rates are only a pacing estimate.
                    seconds=max(.045,min(.35,min(abs(err)*.65,limit*.28)/rate[axis]))
                    if wrong_direction>=2:seconds=min(seconds,.08)
                    self.state=f'Ring {survey.ring or "gap"} | {survey.phase} | {survey.progress:.1f} deg | {name} | {seconds:.2f}s'
                    sent+=1;last_command=(name,seconds,axis,sky.pose.copy())
                    pulse(hwnd,name,seconds);self.stop.wait(.12)
                except Exception as exc:
                    LOG.warning('LIGHTHOUSE MAP retry: %s',exc)
                    pause('Retry: '+str(exc))
        except Exception as exc:
            self.state='Cannot initialize: '+str(exc);LOG.exception('LIGHTHOUSE MAP')
        finally:
            if sky is not None and self.folder:
                try:
                    cv2.imwrite(str(self.folder/'sky-map.png'),sky.map)
                    cv2.imwrite(str(self.folder/'coverage.png'),sky.seen.astype(np.uint8)*255)
                    self.publish(sky,sent=sent,confirmed=confirmed,**(survey.status() if survey else {}))
                except Exception:LOG.exception('Lighthouse final export')
            if grabber:
                try:grabber.close()
                except Exception:pass
            if self.stop.is_set():self.state='Stopped - map retained'
            with self.lock:self.busy=False
            LOG.info('LIGHTHOUSE MAP %s',self.snapshot())

def continuous_hold(binding,seconds,press,release,stop_reason,wait,clock=time.monotonic,on_tick=None):
    """Exactly one key-down per binding component; no optical/navigation gates."""
    pressed=[];started=None
    try:
        if stop_reason():return 0.
        for key in [*binding.get('mods',[]),binding['key']]:
            if stop_reason():return 0.
            if press(key)==0:raise RuntimeError('SendInput key-down failed')
            pressed.append(key)
        started=clock()
        while not stop_reason():
            elapsed=clock()-started
            if on_tick:on_tick(elapsed)
            if elapsed>=seconds:break
            wait(min(.05,seconds-elapsed))
        return clock()-started
    finally:
        for key in reversed(pressed):
            if release(key)==0:
                if release(key)==0:LOG.error('Continuous rotation key-up failed: %s',key)

def continuous_cycle(bindings,hold,stop_reason,on_phase,on_completed):
    """No overall limit. Throttle once, then left 60 s / down 0.30 s."""
    if stop_reason():return
    on_phase('throttle',0,.20)
    if hold(bindings['SetSpeed100'],.20)<.19 or stop_reason():return
    cycle=1
    while not stop_reason():
        for phase,name,seconds in [('yaw','YawLeftButton',60.),('pitch','PitchDownButton',.30)]:
            if stop_reason():return
            on_phase(phase,cycle,seconds)
            actual=hold(bindings[name],seconds)
            on_completed(phase,cycle,actual)
            if stop_reason():return
            if actual<seconds-.02:raise RuntimeError('Unexpected incomplete key hold')
        cycle+=1

def _run_continuous(self):
    ap=self.afc.ap
    reason='';phase='starting';cycle=0;duration=0.;elapsed=0.
    try:
        import win32gui
        from Screen import set_focus_elite_window
        from directinput import PressKey,ReleaseKey
        from EDAP_data import FlagsInMainShip,FlagsSupercruise,FlagsFsdCharging,FlagsFsdJump,Flags2FsdHyperdriveCharging
        def status():
            try:return json.loads(Path(ap.status.file_path).read_text(encoding='utf-8'))
            except (OSError,ValueError,TypeError):return {}
        def ship():return dict(getattr(ap.jn,'ship',{}) or {})
        d=status();flags=d.get('Flags',0)
        if not (flags&FlagsInMainShip and flags&FlagsSupercruise and d.get('GuiFocus')==0):
            self.state='Start refused: park in the supercruise cockpit';return
        if flags&FlagsFsdJump or not (flags&FlagsFsdCharging or d.get('Flags2',0)&Flags2FsdHyperdriveCharging):
            self.state='Start refused: charge FSD for the selected star first';return
        keys={name:ap.keys.keys[name] for name in ('SetSpeed100','YawLeftButton','PitchDownButton')}
        hwnd=win32gui.FindWindow(None,'Elite - Dangerous (CLIENT)')
        if not hwnd: self.state='Start refused: Elite window unavailable';return
        if win32gui.GetForegroundWindow()!=hwnd:
            set_focus_elite_window();self.stop.wait(.2)
        origin=ship().get('cur_star_system')
        def stopped():
            nonlocal reason
            if reason:return reason
            if self.stop.is_set() or getattr(ap,'terminate',False):reason='Manual stop / shutdown'
            elif win32gui.GetForegroundWindow()!=hwnd:reason='Elite focus lost'
            else:
                d=status();j=ship()
                if d.get('Flags',0)&FlagsFsdJump or j.get('status')=='starting_hyperspace' or (origin and j.get('cur_star_system') and j['cur_star_system']!=origin):
                    reason='Hyperspace jump detected'
            return reason
        def publish():
            with self.lock:
                self.stats=dict(mode='continuous',phase=phase,cycle=cycle,elapsed=round(elapsed,2),duration=duration)
                self.state=f'Continuous rotation | round {cycle} | {phase} | {elapsed:.1f}/{duration:.1f}s'
        def on_phase(p,c,s):
            nonlocal phase,cycle,duration,elapsed
            phase,cycle,duration,elapsed=p,c,s,0.
            publish();LOG.info('LIGHTHOUSE CONTINUOUS round=%d phase=%s requested=%.3fs',c,p,s)
        def tick(t):
            nonlocal elapsed
            elapsed=t;publish()
        def hold(binding,seconds):
            return continuous_hold(binding,seconds,PressKey,ReleaseKey,stopped,self.stop.wait,on_tick=tick)
        def completed(p,c,t):
            LOG.info('LIGHTHOUSE CONTINUOUS round=%d phase=%s actual_hold=%.3fs interrupted=%s',c,p,t,stopped() or 'no')
        LOG.info('LIGHTHOUSE CONTINUOUS START origin=%s; exclusive input, no recognition, no watchdog, no charge-loss gate',origin)
        continuous_cycle(keys,hold,stopped,on_phase,completed)
        self.state=reason or 'Stopped'
    except Exception as exc:
        self.state='Continuous rotation error: '+str(exc);LOG.exception('LIGHTHOUSE CONTINUOUS')
    finally:
        with self.lock:self.busy=False
        LOG.info('LIGHTHOUSE CONTINUOUS END %s',self.snapshot())

LighthouseTest.run_continuous=_run_continuous

def open_continuous(gui):
    import tkinter as tk
    from tkinter import ttk
    test=gui.ed_ap.afc.lighthouse_test
    old=getattr(gui,'lighthouse_rotation_window',None)
    if old is not None and old.winfo_exists():
        old.deiconify();old.lift();return
    w=tk.Toplevel(gui.root);gui.lighthouse_rotation_window=w
    w.title('Lighthouse - Continuous Rotation');w.geometry('510x210')
    ttk.Label(w,text='100% throttle | 60 s left | 0.30 s down | unlimited cycles').pack(padx=8,pady=8)
    ttk.Label(w,text='Select star, enter supercruise and charge FSD before starting.\nNo visual checks or navigation timeouts. Manual stop / focus loss / jump ends test.').pack(padx=8)
    label=ttk.Label(w,text='',wraplength=480);label.pack(padx=8,pady=8)
    bar=ttk.Progressbar(w,maximum=60);bar.pack(fill='x',padx=8,pady=4)
    row=ttk.Frame(w);row.pack(pady=5)
    ttk.Button(row,text='Start rotation',command=lambda:test.request('continuous')).pack(side='left',padx=4)
    ttk.Button(row,text='Stop rotation',command=lambda:test.cancel() if test.mode=='continuous' else None).pack(side='left',padx=4)
    def close():
        if test.mode=='continuous':test.cancel()
        w.destroy()
    w.protocol('WM_DELETE_WINDOW',close)
    def refresh():
        if not w.winfo_exists():return
        s=test.snapshot()
        label.configure(text=s['state'] if test.mode=='continuous' or not test.busy else 'Sky mapping test is running')
        bar['maximum']=max(.1,s.get('duration',60));bar['value']=s.get('elapsed',0)
        w.after(150,refresh)
    test.request('continuous');refresh()

def open_test(gui):
    """One click opens independent live map and queues the autonomous test."""
    import tkinter as tk
    from tkinter import ttk
    test=gui.ed_ap.afc.lighthouse_test
    old=getattr(gui,'lighthouse_map_window',None)
    if old is not None and old.winfo_exists():
        old.deiconify();old.lift()
        if not test.busy:test.request()
        return
    w=tk.Toplevel(gui.root);gui.lighthouse_map_window=w
    w.title('Lighthouse 2.0 - Sky mapping test')
    w.geometry('820x540');w.minsize(420,300)
    ttk.Label(w,text='Autonomous sky survey | No FSD or throttle changes').pack(anchor='w',padx=8,pady=4)
    status=ttk.Label(w,text='',wraplength=760);status.pack(fill='x',padx=8)
    stats=ttk.Label(w,text='');stats.pack(fill='x',padx=8,pady=4)
    bar=ttk.Progressbar(w,maximum=100);bar.pack(fill='x',padx=8,pady=4)
    image=ttk.Label(w,anchor='center');image.pack(fill='both',expand=True,padx=8,pady=4)
    row=ttk.Frame(w);row.pack(fill='x',padx=8,pady=6)
    ttk.Button(row,text='Start survey',command=test.request).pack(side='left')
    ttk.Button(row,text='Stop test',command=lambda:test.cancel() if test.mode=='mapping' else None).pack(side='left',padx=8)
    folder=ttk.Label(w,text='');folder.pack(fill='x',padx=8,pady=3)
    def close():
        if test.mode=='mapping':test.cancel()
        w.destroy()
    w.protocol('WM_DELETE_WINDOW',close)
    w.bind('<Destroy>',lambda e:test.cancel() if e.widget is w and test.mode=='mapping' else None)
    def refresh():
        if not w.winfo_exists():return
        s=test.snapshot();status.configure(text=s['state']);bar['value']=s.get('coverage',0)
        stats.configure(text='Coverage %.2f%% | Images %d | Ring %s/%s | %.1f deg | %s\nNew pixels %d | Overlap %d | Match %s | Confirmed commands %d/%d | Visual closures %d'%(s.get('coverage',0),s.get('frames',0),s.get('ring','-'),s.get('ring_total','-'),s.get('ring_progress',0),s.get('phase',''),s.get('new_pixels',0),s.get('overlap',0),s.get('map_similarity','-'),s.get('confirmed',0),s.get('sent',0),s.get('loop_closures',0)))
        folder.configure(text=s.get('folder',''))
        im=test.image
        if im is not None:
            ww=max(320,w.winfo_width()-20);hh=max(160,w.winfo_height()-140)
            scale=min(ww/W,hh/H,1.);out=cv2.resize(im,(int(W*scale),int(H*scale)),interpolation=cv2.INTER_NEAREST)
            rgb=cv2.cvtColor(out,cv2.COLOR_BGR2RGB);h,wi=rgb.shape[:2]
            photo=tk.PhotoImage(data=('P6\n%d %d\n255\n'%(wi,h)).encode('ascii')+rgb.tobytes(),format='PPM')
            image.configure(image=photo);image.image=photo
        w.after(450,refresh)
    test.request();refresh()
