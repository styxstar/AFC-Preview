"""Experimental AFC 0.1.14: bounded two-axis learning and optional curve fitting."""
import json
import math
import os
from pathlib import Path
from statistics import median
from EDAPFlightStats import RouteETA
from EDAPAdaptiveVision import AdaptiveVision
import copy
from time import monotonic, sleep, time
import threading


def atomic_json(path, data):
    path = Path(path)
    tmp = path.with_name(path.name + '.afc.tmp')
    with tmp.open('w', encoding='utf-8') as f:
        json.dump(data, f, indent=2, allow_nan=False)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)


def ring_widget(image, box, center, confidence, occluded):
    """Conservative orange dot candidate in a tiny central ROI, not a trained detector."""
    import cv2
    import numpy as np
    if occluded or confidence < .65:
        return None
    l, t, r, b = map(float, box)
    w, h = r-l, b-t
    if min(w,h) < 14 or not .65 <= w/h <= 1.5:
        return None
    cx, cy = center
    rad = max(5, round(image.shape[1] * .009))
    x0, y0 = max(0, round(cx)-rad), max(0, round(cy)-rad)
    roi = image[y0:round(cy)+rad+1, x0:round(cx)+rad+1]
    if roi.size == 0:
        return None
    hsv = cv2.cvtColor(roi, cv2.COLOR_BGR2HSV)
    mask = cv2.inRange(hsv, np.array([3,100,125]), np.array([35,255,255]))
    n, _, stats, points = cv2.connectedComponentsWithStats(mask)
    candidates = []
    for i in range(1,n):
        _, _, sw, sh, area = stats[i]
        px,py = points[i]+[x0,y0]
        if 2 <= area <= 100 and max(sw,sh) <= rad and .45 <= sw/sh <= 2.2 and math.hypot(px-cx,py-cy) <= rad*.7:
            candidates.append((float(px),float(py)))
    if len(candidates) != 1:
        return None
    px,py = candidates[0]
    # Confirm colored arc support on the left and lower portions of the marker.
    # The game's target ring is open towards the text on its right.
    mx,my=(l+r)/2,(t+b)/2
    supported=0
    for angle in (70,90,110,130,150,170,190,210,230,250,270):
        a=math.radians(angle)
        hit=False
        for f in (.76,.86,.96,1.06,1.16):
            x=round(mx+math.cos(a)*w*.5*f); y=round(my+math.sin(a)*h*.5*f)
            if not (1<=x<image.shape[1]-1 and 1<=y<image.shape[0]-1): continue
            patch=image[y-1:y+2,x-1:x+2]
            if cv2.inRange(cv2.cvtColor(patch,cv2.COLOR_BGR2HSV),np.array([3,100,125]),np.array([35,255,255])).any():
                hit=True; break
        supported+=hit
    if supported<5:
        return {'x':px,'y':py,'ratio':None,'inside':False,'arc':False}
    # Bounding box is an approximation. Use only a conservative inner ellipse.
    d = math.hypot((px-(l+r)/2)/(w/2),(py-(t+b)/2)/(h/2))
    return {'x':px,'y':py,'ratio':d,'inside':d <= .82,'arc':True}


def activation_geometry(widget, box, origin, width, height, hfov, vfov):
    """Angular distance of the actual detected widget and target center, pinhole FOV."""
    if not widget or not widget.get('arc'): return None
    # EDAP legacy horizontal FOV is linear in aspect ratio, not a pinhole FOV.
    # Square screen pixels imply equal focal lengths; preserve legacy steering calibration.
    fy=height/(2*math.tan(math.radians(vfov/2)))
    fx=fy
    l,t,r,b=box; wx,wy=widget['x'],widget['y']; tx,ty=(l+r)/2,(t+b)/2
    cx,cy=width/2-origin[0],height/2-origin[1]
    a=((wx-cx)/fx,(wy-cy)/fy,1.); b=((tx-cx)/fx,(ty-cy)/fy,1.)
    dot=sum(x*y for x,y in zip(a,b))/(math.sqrt(sum(x*x for x in a))*math.sqrt(sum(y*y for y in b)))
    angle=math.degrees(math.acos(max(-1.,min(1.,dot))))
    return {'angle':angle,'widget':(wx,wy),'target':(tx,ty),'fx':fx,'fy':fy,'center':(cx,cy),'origin':tuple(origin)}


def zone_outline(geometry, angle, steps=72):
    """Project a cone about the measured mouse ray back onto the same image."""
    g=geometry; fx,fy=g['fx'],g['fy']; cx,cy=g['center']; wx,wy=g['widget']
    a=[(wx-cx)/fx,(wy-cy)/fy,1.]; norm=math.sqrt(sum(v*v for v in a)); a=[v/norm for v in a]
    u=[a[2],0.,-a[0]]; norm=math.sqrt(sum(v*v for v in u)); u=[v/norm for v in u]
    v=[a[1]*u[2]-a[2]*u[1],a[2]*u[0]-a[0]*u[2],a[0]*u[1]-a[1]*u[0]]
    c,d=math.cos(math.radians(angle)),math.sin(math.radians(angle)); out=[]
    for i in range(steps+1):
        t=2*math.pi*i/steps
        r=[c*a[j]+d*(math.cos(t)*u[j]+math.sin(t)*v[j]) for j in range(3)]
        if r[2]>0: out.append((cx+fx*r[0]/r[2],cy+fy*r[1]/r[2]))
    return out


def trusted(nav, tar):
    return bool(nav and tar and nav['z'] > 0 and not tar['occ'] and
                nav.get('afc_conf',0) >= .6 and tar.get('afc_conf',0) >= .65 and
                abs(nav['pit']-tar['pit']) <= 6 and abs(nav['yaw']-tar['yaw']) <= 6)


def stable(a,b, limit=1.0):
    return bool(a and b and a.get('afc_trusted') and b.get('afc_trusted') and
                abs(a['yaw']-b['yaw']) <= limit and abs(a['pit']-b['pit']) <= limit)


def rate_at(curve, angle):
    p=sorted((float(k),float(v)) for k,v in curve.items() if float(k)>0 and float(v)>0)
    if not p: return None
    if angle<=p[0][0]: return p[0][1]
    for (a,x),(b,y) in zip(p,p[1:]):
        if angle<=b: return x+(y-x)*(angle-a)/(b-a)
    return p[-1][1]


def curve_points(curve):
    return sorted((float(k),float(v)) for k,v in curve.items()
                  if math.isfinite(float(k)) and math.isfinite(float(v)) and float(k)>0 and float(v)>0)


def smooth_curve(curve, weights=None):
    """Weighted isotonic fit (nondecreasing effective rate); never overwrite raw points.
    A physical working hypothesis, not a guarantee. Pool adjacent violations.
    """
    points=curve_points(curve); blocks=[]; weights=weights or {}
    for i,(a,r) in enumerate(points):
        w=max(1.,min(8.,float(weights.get(str(a),1))))
        blocks.append([i,i,r*w,w])
        while len(blocks)>1 and blocks[-2][2]/blocks[-2][3]>blocks[-1][2]/blocks[-1][3]:
            b=blocks.pop(); c=blocks.pop(); blocks.append([c[0],b[1],c[2]+b[2],c[3]+b[3]])
    result={}
    for i,j,total,w in blocks:
        for a,_ in points[i:j+1]: result[str(a)]=round(total/w,6)
    return result


class FlightStats:
    defaults={'jumps':0,'watchdog_starts':0,'watchdog_expired':0,'watchdog_success':0,'watchdog_failed':0,'warning_recoveries':0,'lighthouse_starts':0,'lighthouse_success':0,'lighthouse_failed':0,'lighthouse_interrupted':0,'lighthouse_seconds':0.,'lighthouse_max_seconds':0.,'auto_recovery_attempts':0,'auto_recovery_success':0,'auto_recovery_failed':0,'interval_count':0,'interval_seconds':0.,'last_arrival':None,'active_seconds':0.}
    def __init__(self):
        self.writer=None; self.session={k:0 for k in self.defaults if k.startswith(("watchdog_","auto_recovery_","lighthouse_"))}; self.session_since=None;self.session_elapsed=0.; self.session_jumps=0; self.session_intervals=[]; self.session_count=0; self.session_sum=0.; self.session_net=0.; self.session_extrema=[None,None]; self.watch_arrival=None;self.lighthouse_arrival=None; self.refuel_seconds=0.; self.refuel_seen=False;self.refuel_attempt=False
        self.lighthouse_since=None
        self.path=Path('configs/afc_flight_stats.json'); self.lock=threading.RLock(); self.data=dict(self.defaults); self.last=None; self.route_started=None; self.history=[]; self.first_legs=[]; self.alignments=[]; self.active_since=None; self.last_save=monotonic(); self.extrema=[None,None]
        try:
            saved=json.loads(self.path.read_text(encoding='utf-8'))
            self.history=[x for x in saved.get('history',[]) if isinstance(x,dict) and type(x.get('seconds')) in (int,float) and math.isfinite(x['seconds']) and x['seconds']>0][-1000:]
            self.first_legs=[x for x in saved.get('first_legs',[]) if isinstance(x,dict) and type(x.get('seconds')) in (int,float) and math.isfinite(x['seconds']) and x['seconds']>=0 and type(x.get('time')) in (int,float)][-1000:]
            self.alignments=[x for x in saved.get('alignments',[]) if isinstance(x,dict) and type(x.get('seconds')) in (int,float) and math.isfinite(x['seconds']) and x['seconds']>=0 and type(x.get('pulses')) is int and x['pulses']>=0][-1000:]
            for k,v in self.defaults.items():
                if k=='last_arrival':
                    a=saved.get(k)
                    if isinstance(a,list) and len(a)==2: self.data[k]=a
                elif type(saved.get(k)) in (int,float) and math.isfinite(saved[k]) and saved[k]>=0: self.data[k]=saved[k]
        except (OSError,ValueError,TypeError): pass
        vals=[x['seconds'] for x in self.history]
        self.extrema=[min(vals),max(vals)] if vals else [None,None]
        try:
            ext=saved.get('extrema',[])
            if len(ext)==2 and all(type(v) in (int,float) and math.isfinite(v) and v>0 for v in ext) and ext[0]<=ext[1]:self.extrema=[min(ext[0],self.extrema[0]) if vals else ext[0],max(ext[1],self.extrema[1]) if vals else ext[1]]
        except (NameError,TypeError,AttributeError):pass
    def set_active(self,active):
        with self.lock:
            now=monotonic()
            if active and self.active_since is None:
                self.active_since=now
                if self.session_since is None:self.session_since=now
            elif not active and self.active_since is not None:
                self.data['active_seconds']+=max(0,now-self.active_since);self.active_since=None;self.session_elapsed=max(0,now-self.session_since) if self.session_since is not None else 0;self.save()
    def checkpoint(self):
        with self.lock:
            now=monotonic()
            if self.active_since is not None and now-self.last_save>=10:
                self.data['active_seconds']+=max(0,now-self.active_since);self.active_since=now;self.save()
    def save(self):
        try:
            saved=dict(self.data,history=self.history,first_legs=self.first_legs,alignments=self.alignments,extrema=self.extrema)
            if self.active_since is not None:saved['active_seconds']+=max(0,monotonic()-self.active_since)
            (self.writer.submit if self.writer else atomic_json)(self.path,saved); self.last_save=monotonic()
        except (OSError,ValueError): pass
    def add(self,key):
        with self.lock:
            self.data[key]+=1
            if key in self.session:self.session[key]+=1
            self.save()
    def lighthouse_start(self):
        with self.lock:
            if self.lighthouse_since is not None:return
            self.lighthouse_since=monotonic()
            self.data["lighthouse_starts"]+=1;self.session["lighthouse_starts"]+=1;self.save()
    def lighthouse_end(self,outcome):
        with self.lock:
            if self.lighthouse_since is None:return
            elapsed=max(0.,monotonic()-self.lighthouse_since);self.lighthouse_since=None
            key={"success":"lighthouse_success","failed":"lighthouse_failed","interrupted":"lighthouse_interrupted"}[outcome]
            self.data[key]+=1;self.session[key]+=1
            if outcome=="success":
                for d in (self.data,self.session):
                    d["lighthouse_seconds"]+=elapsed;d["lighthouse_max_seconds"]=max(d["lighthouse_max_seconds"],elapsed)
            self.save()
    def start_route(self):
        with self.lock:
            self.last=None; self.route_started=time(); self._reset_session(); self.session_since=monotonic()
    def _reset_session(self):
        self.lighthouse_since=None
        self.session={k:0 for k in self.session}; self.session_since=None;self.session_elapsed=0.; self.session_jumps=0;self.session_intervals=[];self.session_count=0;self.session_sum=0.;self.session_net=0.;self.session_extrema=[None,None];self.watch_arrival=None;self.lighthouse_arrival=None;self.refuel_seconds=0.;self.refuel_seen=False;self.refuel_attempt=False
    def watchdog_arrival(self,ship,origin,target,lighthouse=False):
        # Bind evidence to the exact journal arrival, never to the following leg.
        with self.lock:
            stamp=ship.get('afc_arrival_epoch')
            if ship.get('cur_star_system')==target and origin!=target and isinstance(stamp,(int,float)) and math.isfinite(stamp):
                self.watch_arrival=(origin,target,stamp)
                if lighthouse:self.lighthouse_arrival=self.watch_arrival
    def refuel(self,seconds,success=True):
        with self.lock:
            self.refuel_seconds+=max(0,seconds);self.refuel_attempt=True;self.refuel_seen=self.refuel_seen or success
    def alignment(self,seconds,pulses,ship):
        if not math.isfinite(seconds) or seconds<0: return
        with self.lock:
            self.alignments.append(dict(time=time(),seconds=round(seconds,3),pulses=int(pulses),ship=ship)); del self.alignments[:-1000]; self.save()
    def arrival(self,ship,origin,target,route_started,failsafe=None):
        stamp=ship.get('afc_arrival_epoch'); system=ship.get('cur_star_system')
        if not isinstance(stamp,(int,float)) or not math.isfinite(stamp) or stamp<route_started-2 or system!=target or origin==target: return False
        with self.lock:
            ident=[system,stamp]
            if self.data['last_arrival']==ident: return False
            self.data['jumps']+=1;self.session_jumps+=1
            forced=self.watch_arrival==(origin,target,stamp);self.watch_arrival=None
            lighthouse=True if self.lighthouse_arrival==(origin,target,stamp) else None;self.lighthouse_arrival=None
            if self.last is not None and stamp>self.last:
                self.data['interval_count']+=1; self.data['interval_seconds']+=stamp-self.last
                elapsed=stamp-self.last
                self.extrema=[min(self.extrema[0],elapsed) if self.extrema[0] is not None else elapsed,max(self.extrema[1],elapsed) if self.extrema[1] is not None else elapsed]
                record=dict(time=stamp,start=self.last,seconds=elapsed,ship=ship.get('type'),origin=origin,system=system,refuel_seconds=min(elapsed,self.refuel_seconds),refuel=self.refuel_seen,refuel_attempt=self.refuel_attempt,watchdog=forced,lighthouse=lighthouse,failsafe=failsafe)
                self.history.append(record); del self.history[:-1000]
                self.session_intervals.append(record);del self.session_intervals[:-10]
                self.session_count+=1;self.session_sum+=elapsed;self.session_net+=elapsed-record['refuel_seconds']
                lo,hi=self.session_extrema;self.session_extrema=[elapsed if lo is None else min(lo,elapsed),elapsed if hi is None else max(hi,elapsed)]
            elif self.last is None:
                # First leg begins at activation, not the previous journal arrival.
                elapsed=max(0.,stamp-route_started)
                record=dict(time=stamp,start=route_started,seconds=elapsed,ship=ship.get('type'),origin=origin,system=system,refuel_seconds=min(elapsed,self.refuel_seconds),refuel=self.refuel_seen,refuel_attempt=self.refuel_attempt,watchdog=forced,lighthouse=lighthouse,failsafe=failsafe,partial=True)
                self.first_legs.append(record);del self.first_legs[:-1000];self.session_intervals.append(record)
            self.last=stamp; self.refuel_seconds=0.;self.refuel_seen=False;self.refuel_attempt=False; self.data['last_arrival']=ident; self.save(); return True
    def snapshot(self):
        with self.lock:
            d=dict(self.data)
            # The restored Alpha 27 flight code does not emit separate Lighthouse/Failsafe measurements.
            d['flight_baseline']='alpha.27'
            d['watchdog_session']={k:v for k,v in self.session.items() if k.startswith('watchdog_')}
            d['auto_recovery_session']={k:v for k,v in self.session.items() if k.startswith('auto_recovery_')}
            d['lighthouse_session']={**{k:v for k,v in self.session.items() if k.startswith('lighthouse_')},'active':self.lighthouse_since is not None}
            recent=list(reversed(self.session_intervals));sv=[x['seconds'] for x in recent];full=[x['seconds'] for x in recent if not x.get('partial')]
            d.update(session_jumps=self.session_jumps,session_interval_count=self.session_count,session_average_seconds=self.session_sum/self.session_count if self.session_count else None,session_flight_average_seconds=self.session_net/self.session_count if self.session_count else None,session_min_seconds=self.session_extrema[0],session_max_seconds=self.session_extrema[1],session_recent_intervals=sv,session_recent10_seconds=sum(full)/len(full) if full else None,session_recent_partial=[bool(x.get('partial')) for x in recent],session_recent_refuel=[x['refuel_seconds'] if x['refuel_attempt'] else None for x in recent],session_recent_refuel_ok=[x['refuel'] for x in recent],session_recent_watchdog=[x['watchdog'] for x in recent],session_recent_lighthouse=[bool(x.get('lighthouse')) for x in recent],session_recent_failsafe=[bool(x.get('failsafe')) for x in recent],session_recent_records=copy.deepcopy(recent))
            d['session_active_seconds']=max(0,monotonic()-self.session_since) if self.active_since is not None and self.session_since is not None else self.session_elapsed
            measured=[x for x in self.history if type(x.get('refuel_seconds')) in (int,float) and 0<=x['refuel_seconds']<=x['seconds']]
            d['flight_average_seconds']=sum(x['seconds']-x['refuel_seconds'] for x in measured)/len(measured) if measured else None
            d['refuel_measured_count']=len(measured);d['recent_refuel']=[x.get('refuel_seconds') if x.get('refuel_attempt',x.get('refuel')) else None for x in self.history[-10:]];d['recent_refuel_ok']=[bool(x.get('refuel')) for x in self.history[-10:]]
            d['average_seconds']=round(d['interval_seconds']/d['interval_count'],1) if d['interval_count'] else None
            vals=[x['seconds'] for x in self.history]
            d.update(active_seconds=self.data['active_seconds']+(max(0,monotonic()-self.active_since) if self.active_since is not None else 0),active=self.active_since is not None,min_seconds=self.extrema[0],max_seconds=self.extrema[1],last_seconds=vals[-1] if vals else None,recent_intervals=vals[-10:],
                     recent10_seconds=sum(vals[-10:])/len(vals[-10:]) if vals else None,
                     recent50_seconds=sum(vals[-50:])/len(vals[-50:]) if vals else None,
                     median_seconds=median(vals) if vals else None,history_count=len(vals),
                     route_last_arrival=self.last,route_started=self.route_started)
            return d
    def histories(self):
        with self.lock: return copy.deepcopy(self.history),copy.deepcopy(self.alignments)
    def first_leg_history(self):
        with self.lock:return copy.deepcopy(self.first_legs)
    def reset(self):
        with self.lock:
            self._reset_session(); self.session_since=monotonic() if self.active_since is not None else None
            last=self.data['last_arrival']; self.data=dict(self.defaults,last_arrival=last); self.last=None; self.route_started=time(); self.history=[]; self.first_legs=[]; self.alignments=[]; self.extrema=[None,None]; self.active_since=monotonic() if self.active_since is not None else None; self.save()


class AutoRecovery:
    """One route worker, bounded recovery epochs; no statistics or config reset."""
    def __init__(self,afc):self.afc=afc;self.reset()
    def reset(self):
        self.attempt=0;self.failsafe=False;self.state='Idle';self.reason='';self.emergency=False
    def set_state(self,state,reason=''):
        self.state=state;self.reason=str(reason);self.afc.log('AUTO RECOVERY: '+state+(' | '+self.reason if self.reason else ''))
    def arrived(self):
        if self.failsafe:
            self.afc.stats.add('auto_recovery_success');self.attempt=0;self.failsafe=False;self.set_state('Recovered','confirmed journal arrival; normal settings restored')
            return True
        return False
    def run(self,fly,prepare,running):
        from EDAPCapture import is_capture_failure,UnsafeRecovery
        from EDAPEarlyFSD import RecoveryTimeout
        while running():
            try:
                result=fly()
                if self.failsafe and running():
                    self.fail('route ended before confirmed recovery jump');raise UnsafeRecovery('No confirmed recovery jump')
                return result
            except Exception as exc:
                if not running():raise
                if not isinstance(exc,RecoveryTimeout) and not is_capture_failure(exc):
                    if self.failsafe and not self.emergency:self.fail(exc)
                    raise
                self.failsafe=True;self.set_state('FSD recovery timeout' if isinstance(exc,RecoveryTimeout) else 'Capture lost',exc)
                while running():
                    limit=self.afc.options.get('auto_recovery_limit',3)
                    if self.attempt>=limit:self.fail('restart limit exhausted');raise UnsafeRecovery('AUTO RECOVERY: restart limit exhausted') from exc
                    self.attempt+=1;self.afc.stats.add('auto_recovery_attempts');self.set_state('Restarting',f'{self.attempt}/{limit}')
                    try:prepare()
                    except Exception as err:
                        if not running():raise
                        if not is_capture_failure(err):self.fail(err);raise
                        self.set_state('Retry failed',err)
                        sleep(.25)
                        continue
                    if not running():break
                    self.set_state('Failsafe flight',f'attempt {self.attempt}; until confirmed next jump')
                    break
        return None
    def fail(self,reason):
        if not self.emergency:self.afc.stats.add('auto_recovery_failed')
        self.emergency=True;self.set_state('EMERGENCY MODE',reason)
    def snapshot(self):
        return dict(state=self.state,reason=self.reason,failsafe=self.failsafe,emergency=self.emergency,attempt=self.attempt,limit=self.afc.options.get('auto_recovery_limit',3))


class AFC:
    def __init__(self, ap):
        self.ap=ap
        self.active=False
        from EDAPFlightDisplay import FSDIndicator
        self.fsd_indicator=FSDIndicator()
        from EDAPFaultTest import FaultTest
        self.fault_test=FaultTest()
        self.stats=FlightStats(); self.eta=RouteETA(); self.alignment_start=None; self.alignment_pulses=0
        self.enabled=os.getenv('EDAP_AFC_DISABLED') != '1'
        self.widget=os.getenv('EDAP_AFC_WIDGET_DISABLED') != '1'
        self.path=Path('configs/afc_learning.json')
        self.settings_path=Path('configs/afc_options.json')
        self.options={'smooth':False,'early_fsd':True,'activation_angle':10.0,'fsd_overlay':True,'star_threshold':125,'star_area':5.0,'star_default_threshold':True,'star_learning':True,'star_reference':False,'watchdog_enabled':True,'watchdog_seconds':30,'recovery_timeout_enabled':False,'recovery_timeout_seconds':120,'recovery_timeout_auto':True,'ahc_collect':True,'ahc_limit_mb':128,'preview_enabled':True,'preview_percent':50,'preview_fps':2.5,'warning_rescue':True,'lighthouse_enabled':True,'lighthouse_images':True,'warning_radius':14,'adaptive_vision':False,'star_emergency':False,'vss_enabled':False,'auto_recovery_limit':3}
        if self.settings_path.exists():
            try:
                saved=json.loads(self.settings_path.read_text(encoding='utf-8'))
                for k in self.options:
                    if k=='activation_angle':
                        val=saved.get(k)
                        if type(val) in (float,int) and math.isfinite(val): self.options[k]=max(1.,min(10.,round(val*2)/2))
                    elif k in ('preview_percent','preview_fps'):
                        val=saved.get(k)
                        if val in ((25,50,75,100) if k=='preview_percent' else (1,2.5,5)): self.options[k]=val
                    elif k=='warning_radius':
                        val=saved.get(k)
                        if type(val) in (int,float) and math.isfinite(val): self.options[k]=int(max(6,min(24,val)))
                    elif k=='auto_recovery_limit':
                        val=saved.get(k)
                        if type(val) in (int,float) and math.isfinite(val): self.options[k]=int(max(0,min(10,val)))
                    elif k=='ahc_limit_mb':
                        if saved.get(k) in (32,64,128,256):self.options[k]=int(saved[k])
                    elif k=='recovery_timeout_seconds':
                        val=saved.get(k)
                        if type(val) in (float,int) and math.isfinite(val) and val>=1:self.options[k]=int(val)
                    elif k=='watchdog_seconds':
                        val=saved.get(k)
                        if type(val) in (float,int) and math.isfinite(val): self.options[k]=int(max(30,min(300,round(val/15)*15)))
                    elif k in ('star_threshold','star_area'):
                        val=saved.get(k)
                        if type(val) in (float,int) and math.isfinite(val): self.options[k]=int(max(0,min(255,round(val)))) if k=='star_threshold' else max(1.,min(100.,round(val,1)))
                    elif isinstance(saved.get(k),bool): self.options[k]=saved[k]
            except (OSError,ValueError,TypeError): pass
        if os.environ.get("AFC2_SUB_MODES")!="1" and os.environ.get("AFC_SRS_AVAILABLE")!="1":self.options["star_emergency"]=False
        self.writer=None;self.health=None
        self.auto_recovery=AutoRecovery(self)
        self.vision=AdaptiveVision(self)
        from EDAPPerformance import PerformanceControl
        self.performance=PerformanceControl(self)
        from EDAPStarRecovery import StarRecovery
        self.star_recovery=StarRecovery(self)
        self.data={'profiles':{},'accepted':0,'rejected':0,'updates':0,'reasons':{},'reference_curves':{},'quality':{},'last_updates':{}}
        if self.path.exists():
            try:
                loaded=json.loads(self.path.read_text(encoding='utf-8'))
                if isinstance(loaded.get('profiles'),dict):
                    self.data.update(loaded)
                    for key in ('reference_curves','quality','last_updates'):
                        if not isinstance(self.data.get(key),dict): self.data[key]={}
                else: self.enabled=False
            except (OSError,ValueError,TypeError): self.enabled=False
        self.gains={'yaw':1.,'pit':1.}; self.gain=1.
        self.last={}; self.last_used={}; self.detail='Ready'; self.alignment_ready=False
        self.heat_crop=None
        self.early=None
        from EDAPStarReference import StarReference
        self.star_reference=StarReference(self)
        from EDAPInitialCalibration import InitialCalibration
        self.calibration=InitialCalibration(self)
        from EDAPLighthouse import LighthouseTest
        self.lighthouse_test=LighthouseTest(self)

    def enable_async(self):
        from EDAPHealth import DeferredJSON
        self.writer=DeferredJSON(atomic_json);self.stats.writer=self.writer

    def begin(self):
        self.gains={'yaw':1.,'pit':1.}; self.gain=1.; self.last={}; self.active=self.enabled
        self.alignment_ready=False

    def set_option(self,key,value):
        if key not in self.options: return
        if key=='star_emergency' and value:
            from AFC2SRS import enabled_here
            if not enabled_here():return
        # Changes affect the next charge decision, never toggle an owned charge.
        new=dict(self.options)
        if key=='activation_angle':
            try: val=float(value)
            except (ValueError,TypeError): return
            if not math.isfinite(val): return
            new[key]=max(1.,min(10.,round(val*2)/2))
        elif key in ('preview_percent','preview_fps'):
            try: val=float(value)
            except (ValueError,TypeError): return
            if val not in ((25,50,75,100) if key=='preview_percent' else (1,2.5,5)): return
            new[key]=int(val) if key=='preview_percent' else val
        elif key=='ahc_limit_mb':
            if value not in (32,64,128,256):return
            new[key]=int(value)
        elif key=='warning_radius':
            try: val=float(value)
            except (ValueError,TypeError): return
            if not math.isfinite(val): return
            new[key]=int(max(6,min(24,val)))
        elif key=='auto_recovery_limit':
            try: val=float(value)
            except (ValueError,TypeError): return
            if not math.isfinite(val): return
            new[key]=int(max(0,min(10,val)))
        elif key=='recovery_timeout_seconds':
            try: val=int(value)
            except (ValueError,TypeError,OverflowError): return
            if val<1:return
            new[key]=val
        elif key=='watchdog_seconds':
            try: val=float(value)
            except (ValueError,TypeError): return
            if not math.isfinite(val): return
            new[key]=int(max(30,min(300,round(val/15)*15)))
        elif key in ('star_threshold','star_area'):
            try: val=float(value)
            except (ValueError,TypeError): return
            if not math.isfinite(val): return
            new[key]=int(max(0,min(255,round(val)))) if key=='star_threshold' else max(1.,min(100.,round(val,1)))
            if key=='star_threshold': new['star_default_threshold']=False
        else: new[key]=bool(value)
        if new==self.options: return
        hook=getattr(self,"alpha_config_hook",None)
        if hook and hook({k:v for k,v in new.items() if self.options.get(k)!=v}):return
        try: atomic_json(self.settings_path,new)
        except (OSError,ValueError) as e: self.log('Settings save failed: '+str(e)); return
        if key=='adaptive_vision':
            with self.vision.lock:
                self.options=new; self.vision.generation+=1
        else: self.options=new
        self.log(f'{key}: {new[key]}')

    def log(self,msg):
        self.detail=msg
        self.ap.ap_ckb('log','AFC: '+msg)

    def persist(self):
        try: (self.writer.submit if self.writer else atomic_json)(self.path,self.data)
        except (OSError,ValueError) as e: self.log('Learning history save failed: '+str(e))

    def profile(self,axis,speed=None):
        return f'{self.ap.current_ship_type}/{speed or self.ap.speed_demand}/{"YawRate" if axis=="yaw" else "PitchRate" if axis=="pit" else "RollRate"}'

    def curve(self,axis,speed=None):
        return (self.ap.current_ship_cfg or {}).get(speed or self.ap.speed_demand,{}).get(self.profile(axis,speed).rsplit('/',1)[1],{})

    def effective_curve(self,axis,curve=None,speed=None):
        raw=self.curve(axis,speed) if curve is None else curve
        if self.auto_recovery.failsafe or not self.options['smooth'] or not self.enabled: return dict(raw)
        profile=self.data['profiles'].get(self.profile(axis,speed),{})
        weights={k:1+min(7,e.get('confirmed',0)/5) for k,e in list(profile.items())}
        return smooth_curve(raw,weights)

    def effective_rate_for_profile(self,axis,angle,speed):
        return rate_at(self.effective_curve(axis,speed=speed),abs(angle))

    def effective_rate(self,axis,angle):
        return rate_at(self.effective_curve(axis),abs(angle))

    def save_references(self):
        # Reference is explicitly the installed curve at first use of 0.1.9, not a factory curve.
        if not self.enabled or self.auto_recovery.failsafe: return
        try:
            changed=False
            for speed, cfg in (self.ap.current_ship_cfg or {}).items():
                if not isinstance(cfg,dict): continue
                for axis in ('yaw','pit','roll'):
                    key=self.profile(axis,speed); raw=self.curve(axis,speed)
                    if raw and key not in self.data['reference_curves']:
                        self.data['reference_curves'][key]=dict(raw); changed=True
            if changed: self.persist()
        except (ValueError,TypeError,AttributeError,RuntimeError): pass

    def snapshot(self,speed=None):
        result={}
        for axis in ('yaw','pit','roll'):
            raw=self.curve(axis,speed); active=self.effective_curve(axis,raw,speed)
            profile=self.data['profiles'].get(self.profile(axis,speed),{})
            samples=[(float(k),float(v)) for k,e in list(profile.items()) for v in list(e.get('history',e.get('samples',[])))]
            last=self.last_used.get(axis)
            key=self.profile(axis,speed)
            quality=list(self.data['quality'].get(key,[]))
            result[axis]={'reference':dict(self.data['reference_curves'].get(key,{})),'quality':quality,'update':self.data['last_updates'].get(key),'raw':dict(raw),'active':active,'samples':samples,'last':last if last and last['profile']==self.profile(axis,speed) else None}
        return result

    def reject(self,reason,axis,**extra):
        self.data['rejected']+=1
        reasons=self.data.setdefault('reasons',{}); reasons[reason]=reasons.get(reason,0)+1
        self.record(axis,False,reason,extra); self.persist()
        self.log(f'{axis} sample rejected: {reason}')

    def record(self,axis,ok,reason,extra):
        try:
            with Path('configs/afc_samples.jsonl').open('a',encoding='utf-8') as f:
                f.write(json.dumps({'time':time(),'profile':self.profile(axis),'accepted':ok,'reason':reason,**extra},allow_nan=False)+'\n')
        except (OSError,ValueError) as e: self.log('Sample log failed: '+str(e))

    def observe(self,before,after,hold,curve,axis='yaw'):
        if self.auto_recovery.failsafe:return False
        other='pit' if axis=='yaw' else 'yaw'
        delta=before[axis]-after[axis]; angle=abs(delta)
        info={'before':before[axis],'after':after[axis],'hold':hold,'angle':angle}
        if hold<.06 or angle<.8 or angle>65:
            return self.reject('displacement/hold outside learning range',axis,**info)
        if delta*before[axis]<=0 or abs(before[other]-after[other])>3:
            return self.reject('wrong direction or cross-axis movement',axis,**info)
        dual=before.get('afc_trusted') and after.get('afc_trusted')
        if dual:
            k='afc_nav_'+axis
            if before.get(k) is None or after.get(k) is None:
                return self.reject('missing compass axis',axis,**info)
            nd=before[k]-after[k]
            if delta*nd<=0 or abs(delta-nd)>max(2.,angle*.3):
                return self.reject('compass/target displacement conflict',axis,**info)
        elif not (before.get('afc_target_good') and after.get('afc_target_good')):
            return self.reject('no reliable paired target',axis,**info)
        rate=angle/hold; info['rate']=rate
        if not math.isfinite(rate) or not 1<=rate<=120:
            return self.reject('rate outside bounds',axis,**info)
        bins=(1.,2.,4.,7.,10.,15.,20.,30.,45.,60.)
        node=min(bins,key=lambda x:abs(x-angle)); key=str(node)
        if abs(node-angle)>max(1.,node*.20): return self.reject('outside angle bin',axis,**info)
        profile=self.profile(axis); p=self.data['profiles'].setdefault(profile,{})
        entry=p.setdefault(key,{'samples':[],'baseline':rate_at(curve,node),'previous':None})
        samples=entry['samples']; history=entry.setdefault('history',list(samples)); history.append(round(rate,3)); del history[:-100]
        samples.append(round(rate,3)); del samples[:-5]
        self.data['accepted']+=1
        entry['confirmed']=entry.get('confirmed',0)+1
        # Compare predictions on the SAME accepted measurement, before changing the curve.
        try:
            if profile not in self.data['reference_curves']: self.data['reference_curves'][profile]=dict(curve)
            used=self.last_used.get(axis); demand=abs(before[axis])
            if used and used.get('profile')==profile and abs(used.get('hold',0)-hold)<1e-6:
                ref=rate_at(self.data['reference_curves'][profile],demand); active=used['rate']
                if ref and active:
                    q=self.data['quality'].setdefault(profile,[])
                    q.append(dict(time=time(),reference_error=round(abs(angle-ref*hold),3),active_error=round(abs(angle-active*hold),3),residual=round(abs(after[axis]),3),overshoot=bool(before[axis]*after[axis]<0))); del q[:-100]
        except (KeyError,ValueError,TypeError,AttributeError): pass
        self.record(axis,True,'dual' if dual else 'stable high-confidence target',info)
        self.log(f'{axis} sample accepted {angle:.2f}deg / {hold:.3f}s = {rate:.2f}deg/s; bin {node:g}: {len(samples)}/5')
        if len(samples)==5:
            m=median(samples); mad=median(abs(x-m) for x in samples)
            if mad<=max(.5,m*.15) and max(samples)-min(samples)<=m*.6:
                old=rate_at(curve,node); base=entry['baseline'] or old
                if old and base:
                    prev=entry.get('previous')
                    rollback=prev is not None and abs(m-prev)+.5<abs(m-old)*.7
                    new=prev if rollback else min(old*1.12,max(old*.88,old*.75+m*.25))
                    new=min(base*3,max(base*.5,new))
                    if abs(new-old)>=.15:
                        cfg=self.ap.current_ship_cfg[self.ap.speed_demand]; name=profile.rsplit('/',1)[1]
                        revised={str(float(k)):float(v) for k,v in curve.items()}; revised[key]=round(new,2)
                        cfg[name]=dict(sorted(revised.items(),key=lambda v:float(v[0])))
                        canonical=self.ap.ship_configs['Ship_Configs'][self.ap.current_ship_type]
                        canonical[self.ap.speed_demand]=cfg
                        try: atomic_json('configs/ship_configs.json',self.ap.ship_configs)
                        except (OSError,ValueError) as e:
                            cfg[name]=dict(curve); self.log('Curve save failed: '+str(e))
                        else:
                            entry['previous']=None if rollback else old; self.data['updates']+=1
                            self.data['last_updates'][profile]=dict(time=time(),angle=node,old=old,new=new,rollback=rollback)
                            self.log(f"{'Rollback' if rollback else 'Curve update'} {profile} {node:g}deg: {old:.2f} -> {new:.2f} deg/s")
                samples.clear()
        self.persist()

    @staticmethod
    def credible(off):
        return bool(off and not off.get('tar_occ') and not off.get('tar_behind') and
                    (off.get('afc_trusted') or off.get('afc_target_good')))

    def stable_pair(self,a,b,limit=1.):
        return bool(self.credible(a) and self.credible(b) and abs(a['yaw']-b['yaw'])<=limit and abs(a['pit']-b['pit'])<=limit)

    def yaw(self,deg,htime): return self.move('yaw',deg,htime)
    def pitch(self,deg,htime): return self.move('pit',deg,htime)

    def move(self,axis,deg,htime):
        ap=self.ap; before=ap.get_compass_target_offset()
        if self.alignment_ready or (self.early and self.early.check()): return before
        if not before or before['tar_occ']: self.last.pop(axis,None); return before
        if self.early and self.early.fine and not self.early.owned and self.early.try_start(before): return before
        if self.aligned(before): return before
        actual=before[axis]
        if abs(actual)<.45: return before
        context=(ap.current_ship_type,ap.speed_demand,ap.jn.ship_state().get('target'))
        curve=self.curve(axis); prev=self.last.get(axis); gain=self.gains[axis]
        if prev and prev[0]==context and actual*prev[1]<0: gain=max(.22,gain*.65)
        elif prev and prev[0]==context and abs(actual)<abs(prev[1])*.65: gain=min(1.,gain+.05)
        if before.get('afc_conflict'): gain=min(gain,.45)
        if before['tar_behind']: gain=min(gain,.7)
        # Fine pulses are conservative even before the first reversal.
        if abs(actual)<4: gain=min(gain,.65)
        vision_extra=False; extra_trial=None; probation=False; vision_generation=self.vision.generation
        check=ap.get_compass_target_offset() if self.credible(before) and abs(actual)>=.8 else None
        learning=self.stable_pair(before,check)
        if check:
            if check['tar_occ'] or check['tar_behind']!=before['tar_behind']: return check
            if not learning:
                self.reject('pre-measurements unstable',axis)
                return check  # never steer from one conflicting replacement measurement
            before=check; actual=before[axis]
        elif not self.credible(before):
            # Compass-only coarse motion needs corroboration as well, particularly +/-90.
            check=ap.get_compass_target_offset()
            vision_on=self.vision.enabled() and getattr(ap,'fsd_assist_enabled',False) and self.early and self.early.positioned and not self.early.owned and not self.early.recovery
            t1=self.vision.compass_threshold(before) if vision_on else .75
            t2=self.vision.compass_threshold(check) if vision_on else .75
            dual=bool(vision_on and check and self.vision.steering(before).get('afc_vision_steer') and self.vision.steering(check).get('afc_vision_steer'))
            probation=bool(vision_on and check and not dual and (before.get('afc_nav_conf',0)<t1 or check.get('afc_nav_conf',0)<t2) and self.vision.probation(before,check))
            if not check or check.get('tar_occ') or check.get('tar_behind')!=before.get('tar_behind') or check.get('used_tar')!=before.get('used_tar') or (not dual and not probation and (before.get('afc_nav_conf',0)<t1 or check.get('afc_nav_conf',0)<t2)) or max(abs(check[k]-before[k]) for k in ('yaw','pit'))>5:
                if monotonic()-getattr(self,'vision_block_log',0)>5:
                    self.vision_block_log=monotonic();self.log(f'Vision steering refused: compass {before.get("afc_nav_conf",0):.3f}/{t1:.3f}, second {check.get("afc_nav_conf",0) if check else None}/{t2:.3f}; dual={dual}; positioned={self.early.positioned if self.early else False}; adaptive_gate={vision_on}')
                return check or before
            vision_extra=bool(vision_on and min(before.get('afc_nav_conf',0),check.get('afc_nav_conf',0))<.75)
            if vision_extra:
                self.log(f'Vision steering: paired compass/dual; thresholds {t1:.3f}/{t2:.3f}; dual={dual}')
            before=check; actual=before[axis]
            gain=min(gain,.55)
        elif abs(actual)>=.8:
            return before  # second target sample missing

        if self.early and self.early.fine and not self.early.owned and self.early.try_start(before):
            return before  # throttle/profile may have changed; outer loop remeasures before steering
        if self.aligned(before) or (self.early and self.early.check()): return before
        if abs(actual)<.45: return before
        rate=self.effective_rate(axis,actual) or abs(deg)/max(htime,.01)
        maxhold=.45 if vision_extra or (self.early and self.early.owned) else 3.
        hold=max(.025,min(maxhold,abs(actual)/max(rate,1.)*gain))
        self.last[axis]=(context,actual); self.gains[axis]=gain; self.gain=gain
        self.last_used[axis]={'profile':self.profile(axis),'angle':abs(actual),'rate':rate,'hold':hold,'gain':gain,'time':time()}
        self.log(f'{axis} {actual:+.2f} deg | {rate:.2f} deg/s | {hold:.3f}s | gain {gain:.2f} | {"smooth" if self.options["smooth"] else "linear"}')
        keys=('YawRightButton','YawLeftButton') if axis=='yaw' else ('PitchUpButton','PitchDownButton')
        if vision_extra:
            # Recheck real route and flight state before any newly permitted pulse.
            with self.early.watch_lock, self.vision.lock:
                d=self.early.status(); ship=ap.jn.ship_state(); target=ship.get('target')
                from EDAP_data import FlagsFsdCharging, FlagsFsdJump, Flags2FsdHyperdriveCharging
                if (not self.vision.enabled() or self.vision.generation!=vision_generation or self.early.owned or not getattr(ap,'fsd_assist_enabled',False) or not self.early.safe_flags(d) or not self.early.scoop_gate(d,ship) or not target or target!=context[2] or (d.get('Destination') or {}).get('Name')!=target or d['Flags']&(FlagsFsdCharging|FlagsFsdJump) or d['Flags2']&Flags2FsdHyperdriveCharging):return before
                if not self.early.motion(keys[0 if actual>0 else 1],hold,actual,axis): return before
        elif self.early:
            if not self.early.motion(keys[0 if actual>0 else 1],hold,actual,axis): return before
        else: ap.keys.send(keys[0 if actual>0 else 1],hold=hold)
        if vision_extra:
            extra_trial=self.vision.begin_extra(before,axis,actual,hold,rate,probation)
        if self.alignment_start is not None: self.alignment_pulses+=1
        try:
            sleep(.55)
            if self.early and self.early.check():
                if extra_trial:self.vision.finish_extra(extra_trial,None,axis,reason="charge started")
                return before
            after=ap.get_compass_target_offset()
        except BaseException:
            if extra_trial:self.vision.finish_extra(extra_trial,None,axis,reason="interrupted")
            raise
        if self.vision.enabled() and not (self.early and self.early.owned) and context==(ap.current_ship_type,ap.speed_demand,ap.jn.ship_state().get('target')):
            self.vision.observe_motion(before,after,axis,expected=hold*rate*(1 if actual>0 else -1),extra=extra_trial)
        elif extra_trial:
            self.vision.finish_extra(extra_trial,None,axis,reason="context changed or charge started")
        if learning and curve and not (self.early and self.early.owned):
            if self.credible(after):
                sleep(.12); verify=ap.get_compass_target_offset()
                if self.stable_pair(after,verify) and context==(ap.current_ship_type,ap.speed_demand,ap.jn.ship_state().get('target')):
                    self.observe(before,verify,hold,curve,axis); after=verify
                else: self.reject('post-measurements unstable or context changed',axis); after=verify or after
            else: self.reject('post-measurement missing/untrusted',axis)
        return after

    def aligned(self,off):
        if self.alignment_ready: return True
        if not self.widget or not self.credible(off) or not off.get('afc_inside'): return False
        sleep(.12); second=self.ap.get_compass_target_offset()
        ok=bool(self.stable_pair(off,second,1.5) and second.get('afc_inside') and
                abs(second['yaw'])<=3 and abs(second['pit'])<=3)
        if ok:
            self.alignment_ready=True; self.log('Widget inside target; stable, stop ALL corrections')
        return ok
