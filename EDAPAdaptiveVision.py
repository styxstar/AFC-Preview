"""Bounded experimental confidence calibration for steering, never FSD permission."""
import json, math, threading, time
from pathlib import Path

DEFAULTS={'compass_only':.75,'dual_compass':.60,'dual_target':.65}
FLOORS={'compass_only':.65,'dual_compass':.55,'dual_target':.60}

class AdaptiveVision:
    def __init__(self,afc):
        self.afc=afc; self.lock=threading.RLock(); self.path=Path('configs/afc_vision.json'); self.live={}; self.stable_prior=None; self.last_static=0.; self.last_trial=0.;self.reject_reason=""; self.last_log=0.; self.last_reason=None; self.generation=0
        self.data=self.fresh()
        try:
            saved=json.loads(self.path.read_text(encoding='utf-8'))
            for k in DEFAULTS:
                v=saved['thresholds'][k]
                if type(v) in (int,float) and math.isfinite(v): self.data['thresholds'][k]=max(FLOORS[k],min(DEFAULTS[k],v))
                self.data['samples'][k]=[v for v in saved.get('samples',{}).get(k,[]) if type(v) in (int,float) and math.isfinite(v) and FLOORS[k]<=v<=1][-30:]
                count=saved.get('counts',{}).get(k,len(self.data['samples'][k]))
                if type(count) is int and count>=0:self.data['counts'][k]=count
            for k in ('confirmed','rejected','updates'):
                v=saved.get(k,0)
                if type(v) is int and v>=0:self.data[k]=v
            self.data['last']=str(saved.get('last',''))[:80]
            for k in DEFAULTS:
                self.data['pending'][k]=[v for v in saved.get('pending',{}).get(k,[]) if type(v) in (int,float) and FLOORS[k]<=v<self.data['thresholds'][k]][-4:]
                f=saved.get('failures',{}).get(k,0)
                if type(f) is int and 0<=f<2:self.data['failures'][k]=f
            for k in self.data['effect']:
                v=saved.get('effect',{}).get(k,0)
                if type(v) is int and v>=0:self.data['effect'][k]=v
            # A process interruption is not proof of a failed correction.
            e=self.data['effect'];e['unknown']=max(e['unknown'],e['extra']-e['success']-e['failed'])
        except (OSError,ValueError,TypeError,KeyError,AttributeError):pass
    @staticmethod
    def fresh():return dict(thresholds=dict(DEFAULTS),samples={k:[] for k in DEFAULTS},counts={k:0 for k in DEFAULTS},confirmed=0,rejected=0,updates=0,last='',pending={k:[] for k in DEFAULTS},failures={k:0 for k in DEFAULTS},effect=dict(extra=0,trial=0,success=0,failed=0,unknown=0))
    def enabled(self):return bool(self.afc.options.get('adaptive_vision',False) and not getattr(getattr(self.afc,'auto_recovery',None),'failsafe',False))
    def active(self):return self.data['thresholds'] if self.enabled() else DEFAULTS
    def save(self):
        from EDAPAFC import atomic_json
        try:(self.afc.writer.submit if self.afc.writer else atomic_json)(self.path,self.data)
        except (OSError,ValueError) as e:self.afc.log('Vision save failed: '+str(e))
    def reset(self):
        with self.lock:self.data=self.fresh(); self.generation+=1;self.stable_prior=None;self.reject_reason=""; self.save()
    def snapshot(self):
        with self.lock:return dict(default=dict(DEFAULTS),learned=dict(self.data['thresholds']),active=dict(self.active()),enabled=self.enabled(),confirmed=self.data['confirmed'],rejected=self.data['rejected'],updates=self.data['updates'],last=self.data['last'],live=dict(self.live),counts=dict(self.data['counts']),progress={k:len(v) for k,v in self.data['pending'].items()},effect=dict(self.data['effect']),reject_reason=self.reject_reason)
    def evaluate(self,nav,tar):
        # Preserve raw observations for diagnostics and independently corroborated motion pairs.
        def raw(o,isnav):
            if not o:return None
            try:
                v=dict(conf=float(o['afc_conf']),yaw=float(o['yaw']),pit=float(o['pit']),valid=(o['z']>0 if isnav else not o['occ']))
                return v if all(math.isfinite(v[k]) for k in ('conf','yaw','pit')) and 0<=v['conf']<=1 else None
            except (KeyError,TypeError,ValueError):return None
        n,t=raw(nav,True),raw(tar,False)
        with self.lock:
            a=self.active(); agree=bool(n and t and n['valid'] and t['valid'] and max(abs(n[k]-t[k]) for k in ('yaw','pit'))<=6)
            dual=bool(agree and n['conf']>=a['dual_compass'] and t['conf']>=a['dual_target'] and (n['conf']>=.75 or t['conf']>=.85))
            reason='Dual corroborated' if dual else 'No valid compass' if not n or not n['valid'] else 'Compass / target conflict' if t and not agree else 'Compass below steering threshold' if n['conf']<a['compass_only'] else 'Compass steering threshold passed'
            self.live=dict(nav=n,tar=t,dual=dual,reason=reason,stamp=time.monotonic(),generation=self.generation)
            now=time.monotonic()
            if self.enabled() and (now-self.last_log>=15 or (reason!=self.last_reason and now-self.last_log>=3)):
                self.last_log=now;self.last_reason=reason;self.afc.log(f'Vision: {reason}; compass={n["conf"] if n else None}; target={t["conf"] if t else None}; active={dict(a)}')
            return dict(self.live)
    def steering(self,off):
        # No modification to afc_trusted, FSD zone or original raw angles.
        if not off or not self.enabled():return off
        v=off.get('afc_vision',{}); n=v.get('nav');t=v.get('tar')
        if v.get('generation')!=self.generation or time.monotonic()-v.get('stamp',0)>3:return off
        if off.get('tar_behind') or off.get('tar_occ'):return off
        if v.get('dual') and t and n and n['conf']>=self.active()['dual_compass'] and t['conf']>=self.active()['dual_target']:
            return dict(off,afc_vision_steer=True) # steer using original selected source, not a new FSD classification
        return off
    def compass_threshold(self,off):
        # Never lower on an explicit conflict, behind/occluded target or active charge.
        if not self.enabled() or not off or off.get('afc_conflict') or off.get('tar_behind') or off.get('tar_occ'):return .75
        v=off.get('afc_vision',{}); n=v.get('nav')
        if v.get('generation')!=self.generation or time.monotonic()-v.get('stamp',0)>3 or not n or not n['valid']:return .75
        return self.active()['compass_only']
    def probation(self,before,after):
        # Limited, verified trial when compass-only observations are too weak to start learning.
        # Caller applies the same strict real flight gates and a <=0.45s pulse cap.
        if not self.enabled() or time.monotonic()-self.last_trial<3:return False
        obs=[]
        for o in (before,after):
            if not o or not o.get('used_nav') or o.get('afc_conflict') or o.get('tar_occ') or o.get('tar_behind'):return False
            v=o.get('afc_vision',{});n=v.get('nav');t=v.get('tar')
            if not n or not n['valid'] or n['conf']<FLOORS['compass_only'] or t or v.get('generation')!=self.generation or time.monotonic()-v.get('stamp',0)>2:return False
            obs.append(n)
        ok=max(abs(obs[0][k]-obs[1][k]) for k in ('yaw','pit'))<=2 and 3<=math.hypot(obs[1]['yaw'],obs[1]['pit'])<=30
        if ok:self.last_trial=time.monotonic()
        return ok
    def reject(self,reason):
        self.data['rejected']+=1;self.reject_reason=reason
        now=time.monotonic()
        if now-getattr(self,"last_reject_log",0)>10:
            self.last_reject_log=now;self.afc.log("Vision learning refused: "+reason)
    def learn(self,eligible,reason):
        accepted=False
        for k,v in eligible.items():
            if not FLOORS[k]<=v<=1:continue
            accepted=True;samples=self.data['samples'][k];samples.append(v);del samples[:-30];self.data['counts'][k]+=1
            # Ordinary high-confidence readings are not contrary evidence.
            old=self.data['thresholds'][k];pending=self.data['pending'][k]
            if v>=old:continue
            pending.append(v)
            if len(pending)<5:continue
            proposed=max(FLOORS[k],sorted(pending)[3]);new=round(max(old-.01,min(old,proposed)),3);pending.clear()
            if new!=old:
                self.change_threshold(k,new,reason)
        if accepted:self.data['confirmed']+=1
        else:self.reject('No independently verified confidence above floor')
        self.save()
    def change_threshold(self,k,new,reason):
        old=self.data['thresholds'][k]
        if old==new:return
        self.data['thresholds'][k]=new;self.data['updates']+=1;self.data['last']=time.strftime('%Y-%m-%d %H:%M:%S')
        self.afc.log(f'Vision threshold {k}: {old:.3f} -> {new:.3f}; {reason}')
    def begin_extra(self,before,axis,actual,hold,rate,probation):
        with self.lock:
            v=before.get('afc_vision',{});n=v.get('nav') or {};t=v.get('tar') or {};keys=[]
            if n.get('conf',1)<.75:keys.append('compass_only')
            if v.get('dual'):
                if n.get('conf',1)<.60:keys.append('dual_compass')
                if t.get('conf',1)<.65:keys.append('dual_target')
            e=self.data['effect'];e['extra']+=1;e['trial']+=int(bool(probation))
            record=dict(id=e['extra'],before=before,keys=keys,generation=self.generation,epoch=id(self.data),expected=hold*rate*(1 if actual>0 else -1),done=False)
            self.afc.log(f'Vision extra #{record["id"]}: {axis}={actual:+.2f}; expected={record["expected"]:+.2f}; trial={probation}; compass={n.get("conf")}; target={t.get("conf")}; parameters={keys}')
            self.save();return record
    def finish_extra(self,record,after,axis,verified=False,reason=''):
        # Missing/ambiguous follow-up is not an error and never raises a threshold.
        with self.lock:
            if record['done'] or record['epoch']!=id(self.data):return
            if record['generation']!=self.generation:after=None;verified=False;reason='generation changed'
            record['done']=True;b=record['before'];before=b.get('afc_vision',{});a=after.get('afc_vision',{}) if after else {}
            result='unknown';bv=b.get(axis);av=after.get(axis) if after else None
            if a.get('generation')==self.generation and bv is not None and av is not None:
                # A real correction must improve angular distance, not just change pixels.
                norm0=math.hypot(b['yaw'],b['pit']);norm1=math.hypot(after['yaw'],after['pit'])
                if verified and norm1<norm0-.25:result='success'
                else:
                    def agreement(v):
                        n,t=v.get('nav'),v.get('tar')
                        return bool(n and t and n['valid'] and t['valid'] and n['conf']>=.75 and t['conf']>=.85 and max(abs(n[k]-t[k]) for k in ('yaw','pit'))<=6)
                    # Post-motion high-confidence dual evidence, and independent agreement before motion.
                    n,t=before.get('nav'),before.get('tar')
                    pre=bool(n and t and n['valid'] and t['valid'] and (n['conf']>=.75 or t['conf']>=.85) and max(abs(n[k]-t[k]) for k in ('yaw','pit'))<=6)
                    if pre and agreement(a) and norm1>norm0+1.5:result='failed'
            self.data['effect'][result]+=1
            if result=='failed':
                for k in record['keys']:
                    self.data['failures'][k]+=1
                    if self.data['failures'][k]>=2:
                        self.data['failures'][k]=0;self.data['pending'][k].clear();self.change_threshold(k,round(min(DEFAULTS[k],self.data['thresholds'][k]+.01),3),'two verified worsening corrections')
            elif result=='success':
                for k in record['keys']:self.data['failures'][k]=0
            self.afc.log(f'Vision extra #{record["id"]} result={result}; {axis} before={bv}; after={av}; {reason}')
            self.save();return result
    def observe_stable(self,off,context):
        # Independent strong other source plus two separated, agreeing samples; never learn from mere repeated pixels.
        if not self.enabled():return
        v=off.get('afc_vision',{}) if off else {};now=time.monotonic()
        with self.lock:
            if v.get('generation')!=self.generation or now-v.get('stamp',0)>2:return
            n,t=v.get('nav'),v.get('tar');prev=self.stable_prior
            if not n or not t or not n['valid'] or not t['valid'] or max(abs(n[k]-t[k]) for k in ('yaw','pit'))>6:
                self.stable_prior=None
                if now-self.last_static>=3:self.last_static=now;self.reject('Stable: missing/discordant independent source');self.save()
                return
            if not prev or prev[0]!=context or prev[1].get('generation')!=self.generation:
                self.stable_prior=(context,v);return
            old=prev[1];dt=v['stamp']-old['stamp']
            if dt<.5:return
            self.stable_prior=(context,v)
            if dt>4 or now-self.last_static<2:return
            self.last_static=now;n0,t0=old['nav'],old['tar']
            if max(abs(x[k]-y[k]) for x,y in ((n,n0),(t,t0)) for k in ('yaw','pit'))>2:
                self.reject('Stable: angular change');self.save();return
            eligible={}
            if min(t['conf'],t0['conf'])>=.85:eligible.update(compass_only=min(n['conf'],n0['conf']),dual_compass=min(n['conf'],n0['conf']))
            if min(n['conf'],n0['conf'])>=.75:eligible['dual_target']=min(t['conf'],t0['conf'])
            self.learn(eligible,'stable dual source')
    def observe_motion(self,before,after,axis,expected=None,extra=None):
        if not self.enabled():return
        b=before.get('afc_vision',{}) if before else {};a=after.get('afc_vision',{}) if after else {}
        with self.lock:
            if not self.enabled() or b.get('generation')!=self.generation or a.get('generation')!=self.generation:
                if extra:self.finish_extra(extra,None,axis,reason='stale or disabled')
                return
            n,t,n2,t2=b.get('nav'),b.get('tar'),a.get('nav'),a.get('tar');other='pit' if axis=='yaw' else 'yaw'
            def valid(x,y):
                if not x or not y or not x['valid'] or not y['valid']:return False
                d=x[axis]-y[axis]
                return .6<=abs(d)<=65 and d*x[axis]>0 and abs(x[other]-y[other])<=3
            nv,tv=valid(n,n2),valid(t,t2);eligible={}
            if nv and tv:
                dn=n[axis]-n2[axis];dt=t[axis]-t2[axis]
                if dn*dt>0 and abs(dn-dt)<=max(2.,abs(dt)*.35) and all(max(abs(x[k]-y[k]) for k in ('yaw','pit'))<=6 for x,y in ((n,t),(n2,t2))):
                    if min(t['conf'],t2['conf'])>=.85:eligible.update(compass_only=min(n['conf'],n2['conf']),dual_compass=min(n['conf'],n2['conf']))
                    if min(n['conf'],n2['conf'])>=.75:eligible['dual_target']=min(t['conf'],t2['conf'])
            # Compass-only motion: require actual calibrated command response, plausible geometry, no contradictory target.
            if not eligible and nv and expected is not None and abs(expected)>=1 and not (t and t['valid']) and not (t2 and t2['valid']):
                dn=n[axis]-n2[axis]
                if dn*expected>0 and abs(dn-expected)<=max(1.5,abs(expected)*.35) and min(n['conf'],n2['conf'])>=FLOORS['compass_only']:
                    eligible['compass_only']=min(n['conf'],n2['conf'])
            if extra and self.finish_extra(extra,after,axis,verified=bool(eligible))=='failed':
                self.reject('Verified worsening adaptive motion');self.save();return
            if not eligible:self.reject('Motion: missing reference, discordant response or weak confidence');self.save();return
            self.learn(eligible,'corroborated motion')
