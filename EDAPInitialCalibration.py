"""Supervised, opt-in initial steering measurement on the existing AP engine."""
import copy
import json
import logging
import math
import threading
import time
from pathlib import Path
from statistics import median

LOG=logging.getLogger(__name__)
DURATIONS=(50,100,150,250,400,600,1000,1500,2000)
AXIS_LABELS={'pit':'Pitch','yaw':'Yaw','roll':'Roll'}
RESULTS_PATH=Path('configs/afc_calibration_axes.json')

class ReferenceUnavailable(RuntimeError):
    pass
AXES={"pit":("PitchUpButton","PitchDownButton","PitchRate"),
      "yaw":("YawRightButton","YawLeftButton","YawRate"),
      "roll":("RollRightButton","RollLeftButton","RollRate")}
PROFILES=tuple(prefix+"Speed"+str(n) for prefix in ("","SC") for n in (0,50,100))
BUSY=("fsd_assist_enabled","sc_assist_enabled","waypoint_assist_enabled","robigo_assist_enabled",
      "afk_combat_assist_enabled","dss_assist_enabled","single_waypoint_enabled",
      "ship_tst_roll_enabled","ship_tst_pitch_enabled","ship_tst_yaw_enabled","afc_route_busy")

def angular_delta(a,b):
    return (a-b+180.)%360.-180.

def candidate_curves(samples):
    """One profile, pooled directions only when both are reproducible."""
    result={}
    for axis,(_,_,name) in AXES.items():
        points=[]
        for ms in sorted(set(s["ms"] for s in samples if s["axis"]==axis)):
            candidates=[s for s in samples if s['axis']==axis and s['ms']==ms and s.get('usable',True)]
            for source in sorted({s.get('source','legacy') for s in candidates},key=lambda s:(s!=('target' if ms<=400 else 'compass'),s)):
                group=[s for s in candidates if s.get('source','legacy')==source]
                sides=[]
                for direction in (1,-1):
                    values=[s["angle"] for s in group if s["direction"]==direction]
                    if len(values)<3:break
                    m=median(values)
                    if m<.25 or max(values)-min(values)>max(.5,.3*m):break
                    sides.append(m)
                if len(sides)!=2 or abs(sides[0]-sides[1])>max(.5,.3*median(sides)):
                    continue
                a=median(sides)
                holds=[v.get('hold_s',ms/1000.) for v in group]
                points.append((a,a/median(holds)))
                break
        if len(points)<2:continue
        result[name]={str(round(a,2)):round(rate,2) for a,rate in sorted(points)}
        if len(result[name])<2:del result[name]
    return result

class InitialCalibration:
    def __init__(self,afc):
        self.afc=afc
        self.cancelled=threading.Event()
        self.pending=None
        self.busy=False
        self.state="Idle"
        self.samples=[]
        self.rejected_samples=[]
        self.measurement_ms=100
        self.curves={}
        self.context=None
        self.reference=""
        self.check_only=False
        self.lock=threading.RLock()
        self.axis='pit'
        self.run_key=None
        self.results_path=RESULTS_PATH
        try:
            self.results=json.loads(self.results_path.read_text(encoding='utf-8'))
            if not isinstance(self.results,dict):self.results={}
        except (OSError,ValueError):self.results={}
        self.results={k:v for k,v in self.results.items() if isinstance(v,dict)}
        for entry in self.results.values():
            if not isinstance(entry,dict):continue
            for axis,row in list(entry.items()):
                if not isinstance(row,dict):
                    del entry[axis];continue
                if isinstance(row,dict) and row.get('status')=='running':
                    row.update(status='failed',message='Interrupted by application restart')

    def identity(self,profile):
        ap=self.afc.ap
        ship=getattr(getattr(ap,'jn',None),'ship',{})
        return json.dumps([ship.get('afc_commander'),ship.get('ship_id'),getattr(ap,'current_ship_type',None),profile],ensure_ascii=False)

    def summaries(self,profile):
        data=self.results.get(self.identity(profile),{})
        return {axis:{'status':row.get('status','idle'),'count':len(row.get('samples',[])),
                      'message':row.get('message',''),'curve':copy.deepcopy(row.get('curve',{})),
                      'applied':row.get('applied',False),'ready':row.get('status')=='success' and bool(row.get('curve'))}
                for axis in AXES for row in [data.get(axis,{})]}

    def snapshot(self,profile=None):
        with self.lock:
            selected=profile or (self.context[1] if self.context else getattr(self.afc.ap,'speed_demand',None)) or 'SCSpeed0'
            return dict(busy=self.busy,state=self.state,count=len(self.samples),curves=copy.deepcopy(self.curves),
                        profile=selected,reference=self.reference,axis=self.axis,axes=self.summaries(selected),
                        profiles={p:self.summaries(p) for p in PROFILES})

    def persist(self):
        from EDAPAFC import atomic_json
        self.results_path.parent.mkdir(parents=True,exist_ok=True)
        atomic_json(self.results_path,self.results)

    def request(self,profile,check_only=False,axis='pit'):
        ap=self.afc.ap
        with self.lock:
            if self.busy or getattr(getattr(self.afc,'lighthouse_test',None),'busy',False) is True:return "Refused: calibration or Lighthouse test already running"
            if any(getattr(ap,k,False) for k in BUSY) or profile not in PROFILES or axis not in AXES or not ap.current_ship_type:
                self.state="Refused: stop all assists; select a valid ship, axis and profile"
                return self.state
            if ap.scr.capture_source.method!="WGC" or not ap.scr.capture_source.watchdog_available():
                self.state="Refused: fresh WGC required; select WGC first"
                return self.state
            if ap.speed_demand!=profile:
                self.state="Refused: select matching throttle first (current: %s)"%ap.speed_demand
                return self.state
            self.cancelled.clear()
            self.busy=True
            self.pending=profile
            self.axis=axis
            self.run_key=self.identity(profile)
            self.check_only=bool(check_only)
            self.reference=""
            self.state="Requested: reference check" if check_only else "Requested: "+AXIS_LABELS[axis]+" calibration"
            if not check_only:
                self.samples=[]
                self.rejected_samples=[]
                self.measurement_ms=100
                self.curves={}
                self.results.setdefault(self.run_key,{})[axis]={'status':'running','message':self.state,'samples':[],'curve':{},'applied':False}
                try:self.persist()
                except Exception as exc:
                    self.results[self.run_key][axis]['status']='failed'
                    self.pending=None;self.busy=False
                    self.state="Save failed: "+str(exc)
            self.context=None
        return self.state

    def cancel(self):
        self.cancelled.set()

    def guard(self):
        from EDAP_data import (FlagsInMainShip,FlagsSupercruise,FlagsDocked,FlagsLanded,
          FlagsFsdCharging,FlagsFsdJump,FlagsOverHeating,FlagsIsInDanger,FlagsBeingInterdicted,
          FlagsFlightAssistOff,FlagsLowFuel,FlagsScoopingFuel,Flags2FsdHyperdriveCharging,Flags2FsdScoActive)
        import win32gui
        ap=self.afc.ap
        d=self.afc.early.status()
        ship=ap.jn.ship_state()
        hwnd=win32gui.FindWindow(None,"Elite - Dangerous (CLIENT)")
        if self.cancelled.is_set() or ap.terminate or any(getattr(ap,k,False) for k in BUSY):
            raise RuntimeError("Stopped or competing assist")
        # Report the exact guard; do not relax any existing flight protections.
        issues=[]
        if not hwnd:issues.append("Elite window missing")
        elif win32gui.GetForegroundWindow()!=hwnd:issues.append("Elite not foreground")
        if not d:issues.append("Status.json unavailable or stale")
        else:
            if d.get("GuiFocus")!=0:issues.append("GuiFocus="+str(d.get("GuiFocus")))
            if "Flags" not in d or "Flags2" not in d:issues.append("Incomplete Status.json flags")
            flags=d.get("Flags",0);flags2=d.get("Flags2",0)
            if not flags&FlagsInMainShip:issues.append("not InMainShip")
            for flag,label in ((FlagsDocked,"Docked"),(FlagsLanded,"Landed"),(FlagsFsdCharging,"FSD charging"),
                (FlagsFsdJump,"FSD jump"),(FlagsOverHeating,"Overheating"),(FlagsIsInDanger,"In danger"),
                (FlagsBeingInterdicted,"Interdicted"),(FlagsFlightAssistOff,"Flight assist off"),
                (FlagsLowFuel,"Low fuel"),(FlagsScoopingFuel,"Scooping fuel")):
                if flags&flag:issues.append(label)
            for flag,label in ((Flags2FsdHyperdriveCharging,"Hyperdrive charging"),(Flags2FsdScoActive,"SCO active")):
                if flags2&flag:issues.append(label)
        if ship.get("is_scooping"):issues.append("Journal scooping")
        if self.afc.early.owned:issues.append("AFC owns FSD")
        if issues:raise RuntimeError("Unsafe cockpit state/focus: "+", ".join(issues))
        typ,profile,system,target=self.context
        if (ship.get("type")!=typ or self.identity(profile)!=self.run_key or ap.speed_demand!=profile or ship.get("cur_star_system")!=system or ship.get("target")!=target or
            not target or target==system or (d.get("Destination") or {}).get("Name")!=target or
            bool(d["Flags"]&FlagsSupercruise)!=profile.startswith("SC") or
            ship.get("status") not in ("in_space","in_supercruise")):
            raise RuntimeError("Ship, mode or reference target changed")
        source=ap.scr.capture_source
        if source.method!="WGC" or not source.watchdog_available():
            raise RuntimeError("Fresh WGC required")

    def observe(self,axis,required=None):
        ap=self.afc.ap
        previous=None
        reason='No reference'
        for attempt in range(6):
            self.guard()
            generation=ap.scr.capture_source.generation
            nav=ap.get_nav_offset(ap.scrReg)
            tar=ap.get_target_offset(ap.scrReg,True)
            nc=nav.get("afc_conf",0) if nav else 0
            tc=tar.get("afc_conf",0) if tar else 0
            delta=max(abs(nav[k]-tar[k]) for k in ("pit","yaw")) if nav and tar else None
            radii={label:math.hypot(v["pit"],v["yaw"]) for label,v in (("compass",nav),("target",tar)) if v}
            detail="Compass %.0f%% | Target %.0f%% | Difference %s"%(nc*100,tc*100,'—' if delta is None else '%.2f°'%delta)
            if axis=="roll":
                detail+=" | Off-centre: "+", ".join("%s %.1f°"%(label,r) for label,r in radii.items())+" (need 5°)"
            if tar and tar.get('afc_box_px'):
                box=tar['afc_box_px'];detail+=" | Target %.0f×%.0f px"%(box[0],box[1])
            self.reference=detail
            choices={}
            if nav and nav["z"]>0 and nc>=.75:choices["compass"]=nav
            if tar and not tar["occ"] and tc>=.85 and not (nav and nc>=.75 and nav["z"]<=0):choices["target"]=tar
            if axis=="roll":choices={k:v for k,v in choices.items() if math.hypot(v["pit"],v["yaw"])>=5}
            # Fine movements: prefer a strong, unoccluded target if the compass agrees.
            # Larger movements: prefer compass coverage. Never switch inside a pulse/pair.
            fine=self.measurement_ms<=400
            target_preferred=("target" in choices and tc>=.90 and (delta is None or nc<.75 or delta<=3.))
            source=required or ("target" if fine and target_preferred else "compass" if "compass" in choices else "target")
            reading=choices.get(source)
            if ap.scr.capture_source.generation!=generation:
                reason="Capture changed";reading=None
            elif not reading:
                reason="Required reference unavailable: "+source+(" (Roll needs off-centre reference, 5°)" if axis=="roll" else "")
            elif axis=="roll" and math.hypot(reading["pit"],reading["yaw"])<5:
                reason="Roll needs off-centre reference (5°)";reading=None
            if reading:
                reading=dict(reading,source=source)
                if previous and previous["source"]==source:
                    if max(abs(previous[k]-reading[k]) for k in ("pit","yaw"))<=.5 and (axis!="roll" or abs(angular_delta(previous["roll"],reading["roll"]))<=2):
                        self.state="Reference stable: "+source+" | "+detail
                        return reading
                    reason="Ship/reference not settled"
                else:reason="Waiting for second stable reading"
            previous=reading
            self.state="Reference %d/6: %s | %s"%(attempt+1,reason,detail)
            if self.cancelled.wait(.15):raise RuntimeError("Stopped")
        raise ReferenceUnavailable(reason+" | "+detail)

    def pulse(self,key,ms):
        ap=self.afc.ap
        self.guard()
        if key not in ap.keys.keys:raise RuntimeError("Missing key binding: "+key)
        try:
            elapsed=ap.keys.calibration_pulse(key,ms/1000.,self.cancelled)
        finally:
            ap.keys.release_all_keys()
        # Do not block the stop button for the settling period.
        if self.cancelled.wait(1.):raise RuntimeError("Stopped")
        self.guard()
        return elapsed

    def pulse_margin(self,axis,before,ms):
        if axis=="roll":return
        ap=self.afc.ap
        # The compass reports a front-hemisphere direction; the target reports a screen-FOV angle.
        bound=90. if before['source']=='compass' else (ap.ver_fov if axis=="pit" else ap.hor_fov)/2
        rates=[s['angle']/max(.001,s['hold_s']) for s in self.samples
               if s['axis']==axis and s['source']==before['source'] and s['angle']>0]
        reserve=max(5.,(max(rates)*ms/1000.*1.5+3.) if rates else 5.)
        if bound-abs(before[axis])<reserve:
            raise ReferenceUnavailable("Reference near edge for planned pulse; reposition manually")

    def record_result(self,success):
        with self.lock:
            row=self.results.setdefault(self.run_key,{}).setdefault(self.axis,{})
            row.update(status='success' if success else 'failed',message=self.state,
                       samples=copy.deepcopy(self.samples),rejected_samples=copy.deepcopy(self.rejected_samples),curve=copy.deepcopy(self.curves.get(AXES[self.axis][2],{})) if success else {},applied=False)
            try:self.persist()
            except Exception as exc:
                row.update(status='failed',curve={},message="Save failed: "+str(exc))
                self.state=row['message']

    def run_pending(self):
        with self.lock:
            profile=self.pending
            self.pending=None
        if profile is None:return
        ap=self.afc.ap
        success=False
        try:
            if self.cancelled.is_set():raise RuntimeError("Stopped")
            import win32gui
            hwnd=win32gui.FindWindow(None,"Elite - Dangerous (CLIENT)")
            if hwnd and win32gui.GetForegroundWindow()!=hwnd:
                win32gui.SetForegroundWindow(hwnd)
            ship=ap.jn.ship_state()
            self.context=(ap.current_ship_type,profile,ship.get("cur_star_system"),ship.get("target"))
            self.guard()
            if self.check_only:
                reading=self.observe(self.axis)
                self.state="Reference ready: "+reading["source"]+" | "+self.reference+" | No movement"
                return
            axis=self.axis
            pos,neg,name=AXES[axis]
            large_limit=2000
            for ms in DURATIONS:
                if ms>large_limit:continue
                self.measurement_ms=ms
                accepted=0
                rejected=0
                for trial in range(7):
                    if accepted>=3:
                        recent=[v for v in self.samples if v['ms']==ms and v.get('usable',True)]
                        stable=True
                        for direction in (1,-1):
                            vals=[v['angle'] for v in recent if v['direction']==direction]
                            if len(vals)<3 or max(vals)-min(vals)>max(.5,.3*median(vals)):stable=False
                        if stable or accepted>=5:break
                    pair=[]
                    try:
                        before=self.observe(axis)
                        order=(1,-1) if before[axis]>=0 else (-1,1)
                        for direction in order:
                            before=self.observe(axis,pair[0]["source"] if pair else None)
                            self.pulse_margin(axis,before,ms)
                            self.state="%s %d ms (%d/5) %s | %s"%(AXIS_LABELS[axis],ms,accepted+1,"+" if direction==1 else "-",before['source'])
                            hold=self.pulse(pos if direction==1 else neg,ms)
                            after=self.observe(axis,before['source'])
                            angle=angular_delta(before[axis],after[axis])*direction
                            cross=abs(angular_delta(before['yaw' if axis=='pit' else 'pit'],after['yaw' if axis=='pit' else 'pit'])) if axis!='roll' else None
                            sample=dict(axis=axis,ms=ms,direction=direction,key=pos if direction==1 else neg,
                                        angle=max(0.,angle),signed_angle=angle,hold_s=hold,source=before['source'],cross_axis=cross,
                                        before={k:before[k] for k in ('pit','yaw','roll')},after={k:after[k] for k in ('pit','yaw','roll')},
                                        before_conf=float(before["afc_conf"]) if before.get("afc_conf") is not None else None,
                                        after_conf=float(after["afc_conf"]) if after.get("afc_conf") is not None else None,
                                        before_box_px=before.get('afc_box_px'),after_box_px=after.get('afc_box_px'),
                                        before_deg_per_px=before.get('afc_deg_per_px'),after_deg_per_px=after.get('afc_deg_per_px'))
                            problem=None
                            if angle<-.5 or angle>90:problem="Unexpected movement: %.2f° (%s %d ms %s)"%(angle,AXIS_LABELS[axis],ms,before['source'])
                            elif axis=="roll" and abs(math.hypot(before["pit"],before["yaw"])-math.hypot(after["pit"],after["yaw"]))>max(2.,.25*math.hypot(before["pit"],before["yaw"])):
                                problem="Roll reference radius changed"
                            if problem:
                                sample.update(usable=False,rejection=problem)
                                self.rejected_samples.append(sample)
                                LOG.warning("AFC calibration rejected movement %s",json.dumps(sample))
                                if angle<-.5 or angle>90:raise RuntimeError(problem)
                                raise ReferenceUnavailable(problem)
                            sample["usable"]=angle>=.25 and (cross is None or cross<=max(.75,.5*abs(angle)))
                            if not sample["usable"]:
                                sample["rejection"]="Below reliable motion threshold" if angle<.25 else "Cross-axis drift"
                            LOG.info("AFC calibration sample %s",json.dumps(sample))
                            pair.append(sample)
                            if angle>20:large_limit=min(large_limit,ms)
                        if pair[0]['source']!=pair[1]['source']:
                            raise ReferenceUnavailable("Mixed reference across direction pair")
                    except ReferenceUnavailable as exc:
                        rejected+=1
                        self.state="Retry %s %d ms (%d/3): %s"%(AXIS_LABELS[axis],ms,rejected,exc)
                        self.rejected_samples.append(dict(axis=axis,ms=ms,reason=str(exc),partial_pair=copy.deepcopy(pair)))
                        LOG.info("AFC calibration rejected %s",self.state)
                        if rejected>=3:raise
                        self.guard()
                        continue
                    self.samples.extend(pair)
                    accepted+=1
                    self.curves=candidate_curves(self.samples)
            if name not in self.curves:
                raise RuntimeError("Insufficient reproducible points for "+AXIS_LABELS[axis])
            self.state="Candidate complete: "+AXIS_LABELS[axis]+"; review and explicitly save"
            success=True
        except Exception as exc:
            self.state="Stopped: "+str(exc)
            if not self.check_only:self.curves=candidate_curves(self.samples)
            LOG.info("AFC calibration: %s",self.state)
        finally:
            try:
                if not self.check_only:
                    try:ap.keys.release_all_keys()
                    finally:self.record_result(success)
            finally:self.busy=False

    def apply(self,profile=None,axis=None):
        ap=self.afc.ap
        with self.lock:
            if self.busy or any(getattr(ap,k,False) for k in BUSY):
                return "Refused: calibration or assist running"
            profile=profile or (self.context[1] if self.context else None)
            if profile not in PROFILES or not ap.current_ship_type or (axis is not None and axis not in AXES):
                return "Refused: no complete idle candidate"
            key=self.identity(profile)
            data=self.results.get(key,{})
            rows={a:r for a,r in data.items() if a in AXES and (axis is None or a==axis) and r.get('status')=='success' and r.get('curve') and not r.get('applied')}
            if not rows:return "Refused: no complete idle candidate"
            from EDAPAFC import atomic_json
            ship=ap.current_ship_type
            updated=copy.deepcopy(ap.ship_configs)
            cfg=updated["Ship_Configs"][ship].setdefault(profile,{})
            previous={AXES[a][2]:copy.deepcopy(cfg.get(AXES[a][2])) for a in rows}
            for a,r in rows.items():cfg[AXES[a][2]]=copy.deepcopy(r['curve'])
            atomic_json(Path("configs/afc_calibration_previous-%d.json"%time.time_ns()),dict(ship=ship,profile=profile,curves=previous))
            atomic_json(Path("configs/ship_configs.json"),updated)
            ap.ship_configs=updated
            ap.current_ship_cfg=updated["Ship_Configs"][ship]
            for r in rows.values():r['applied']=True
            self.persist()
            self.state="Candidate applied: "+", ".join(AXIS_LABELS[a] for a in rows)
            return self.state
