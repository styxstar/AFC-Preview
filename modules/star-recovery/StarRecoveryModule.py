"""SRS managed test worker. No route assist, no OCR, no autonomous handover."""
from __future__ import annotations
import base64,json,math,os,shutil,time,uuid,traceback,threading
from collections import deque
from pathlib import Path
from types import SimpleNamespace
from StarRecoveryDpi import initialize_dpi
from StarRecoveryCore import Recovery,Snapshot,angular_error,turn_duration,steering
from StarRecoveryLearning import AdaptiveRates,key_for,observed_rate
from StarRecoveryRetention import retain_local,collect_reference
from StarRecoveryPerformance import JournalLocator,ModelBackend,PulseRelease
from StarRecoveryVision import star_field,glare_fraction,escape_triangle,orientation_field
from StarRecoveryCapture import open_recovery_screen,input_window_ok

ROOT=Path(__file__).resolve().parent
VERSION="0.1.21"
VISION_OPTIONS={"preview":"Enable Live Preview","compass":"Show Compass Recognition","target":"Show Escape Vector Recognition","star":"Show Star Recognition","save":"Save Diagnostic Images","reference":"Collect Reference Images (128 MiB max)"}
class EliteUnavailable(RuntimeError):pass
class Cancelled(RuntimeError):pass
class FlightTransition(RuntimeError):pass
class StatusInterrupted(FlightTransition):pass

def load_json(p):
    d=json.loads(p.read_text(encoding="utf-8-sig"))
    if not isinstance(d,dict):raise ValueError("Invalid JSON: "+str(p))
    return d

def copy_calibration(root,source="A"):
    """Snapshot only selected local files. Never copy secrets or modify source."""
    from AFC2Registry import valid_id
    if not valid_id(source):raise ValueError("Invalid source FC")
    src=root.parent/source/"configs";dst=root/"configs"
    if src.resolve()==dst.resolve() or src.is_symlink():raise RuntimeError("Invalid FC-A calibration source")
    if not src.is_dir():raise RuntimeError("FC-A configuration folder missing")
    dst.mkdir(exist_ok=True)
    names=("ship_configs.json","ocr_calibration.json","afc_capture.json","afc_calibration_axes.json")
    for name in names:
        p=src/name
        if not p.is_file():
            if name=="ship_configs.json":raise RuntimeError("FC-A ship calibration missing")
            if (dst/name).exists() and name in ("ocr_calibration.json","afc_capture.json"):
                (dst/name).unlink()
            continue
        if p.is_symlink() or p.stat().st_size>16_000_000:raise RuntimeError("Invalid calibration source: "+name)
        load_json(p);tmp=dst/(name+".copy.tmp")
        shutil.copyfile(p,tmp);os.replace(tmp,dst/name)
    # AP.json contains unrelated settings, potentially private; use only these values.
    p=src/"AP.json"
    d=load_json(p) if p.is_file() and not p.is_symlink() else {}
    return {k:d[k] for k in ("ScreenScale","SunBrightThreshold") if k in d}


def load_heat_sink_option(path):
    try:
        value=load_json(path).get("use_heat_sinks")
        if type(value)==bool:return value
    except (OSError,ValueError):pass
    return True


def armed(core):
    return core.phase in ("OBSERVING","FAILED") or core.active

def toggle_recovery(core,now):
    if armed(core):core.stop()
    else:core.arm(now)

def observation_readiness(core,snapshot,now):
    if core.active:return "RECOVERY ACTIVE"
    if core.phase=="FAILED":return "WAITING - previous incident failed; awaiting confirmed Supercruise"
    if not armed(core):return "OFF - "+core.phase
    if core.reason and not core.last_sc:return "NOT READY - "+core.reason
    if (snapshot.valid and snapshot.sc and snapshot.journal_sc and not snapshot.jump and not snapshot.hyper
        and core.last_sc and core.last_sc[0]==snapshot.identity and 0<=now-core.last_sc[1]<=2):
        return "READY - observing confirmed Supercruise"
    if not snapshot.valid and snapshot.invalid_reason:return "WAITING - "+snapshot.invalid_reason
    return "WAITING - focus Elite cockpit in Supercruise"

def recovery_view(core,labels,readiness,lines,vision=None):
    layout=dict(manager="pack",anchor="w",padx=8,pady=4)
    children=[dict(id="recovery-enabled",kind="TCheckbutton",text="Star Emergency Recovery",checked=armed(core),layout=layout),
              dict(id="readiness",kind="TLabel",text=readiness,layout=layout),
              dict(id="use-heat-sinks",kind="TCheckbutton",text="Use Heat Sinks",checked=core.use_heat_sinks,layout=layout)]
    children.extend(dict(id=k,kind="TLabel",text=v,layout=layout) for k,v in labels)
    if vision is not None:
        children.append(dict(id="vision-title",kind="TLabel",text="Vision & Diagnostics",layout=layout))
        children.extend(dict(id="vision-"+k,kind="TCheckbutton",text=label,checked=bool(vision.get(k)),layout=layout) for k,label in VISION_OPTIONS.items())
    children.append(dict(id="fc-log-title",kind="TLabel",text="FC Log",layout=layout))
    children.append(dict(id="fc-log",kind="Listbox",flight_log=True,values=list(lines),selected=[],
                         layout=dict(manager="pack",fill="both",expand=True,padx=8,pady=4)))
    return dict(id="star-recovery",kind="TFrame",children=children)

class Runtime:
    def __init__(self):
        if os.name!="nt" or os.environ.get("AFC_ALPHA_MANAGED")!="1" or not all(os.environ.get(k) for k in ("AFC_ALPHA_CONTROL_SESSION","AFC2_TOKEN","AFC2_PORT","AFC2_SLOT")):
            raise RuntimeError("Start this module only through the AFC 2.0 supervisor")
        # Set and verify this process/thread's physical-pixel context before
        # the first game-window query.  SRS WGC does not initialize MSS.
        self.dpi=initialize_dpi()
        self.integrated=os.environ.get("AFC_SRS_MANAGED")=="1"
        if os.environ.get("AFC2_STANDBY")=="1" and not self.integrated:raise RuntimeError("Use the compatible SRS supervisor for standby")
        self.activation=None;self.activation_sent=False;self.standby_ready=False;self.standby_sc=None;self.standby_checked=0.;self.source_slot=os.environ.get("AFC_SRS_SOURCE","A") if self.integrated else "A"
        from AFC2Control import atomic,read,owns,command
        self.atomic,self.read,self.owns,self.command=atomic,read,owns,command
        self.session=Path(os.environ["AFC_ALPHA_CONTROL_SESSION"])
        from AFC2RecoveryPolicy import load
        self.recovery_policy=load(self.session.parent.parent)
        self.slot=os.environ["AFC2_SLOT"];self.epoch=uuid.uuid4().hex;self.seen_cmd=None
        self.last_publish=0.;self.shutdown=False;self.held=set();self.core=None
        self.initialized=False;self.scr=None
        self.capture_generation=None;self.capture_log_state=None;self.capture_geometry_state=None
        self.input_lock=threading.RLock();self.last_hardpoints=None;self.guard_timings={};self.model_check_done=False
        self.last_frame=None;self.last_capture_ok=0.;self.preframes=deque(maxlen=10);self.last_image=0.;self.image_count=0;self.image_bytes=0;self.image_records=deque();self.incident_dir=None
        self.last_nav=None;self.last_snapshot=Snapshot();self.latest_ship={}
        self.last_nav_seq=0;self.nav_attempt_at=0.;self.nav_miss=False
        self.last_raw_compass=None;self.last_nav_at=0.;self.pending_learning=None
        self.compass_glare=None;self.compass_box=None;self.marker_frame=None;self.marker_at=0.
        self.ui_log=deque(maxlen=150);self.last_readiness=None
        self.vision={k:k in ("save","reference") for k in VISION_OPTIONS};self.frames={};self.last_preview=0.;self.last_bus_error=0.
        self.recovery_options_path=ROOT/"configs"/"star-recovery-options.json"
        self.adaptive=AdaptiveRates(ROOT/"configs"/"star-recovery-rates.json")
        self.learning_save_at=0.;self.throttle_changed_at=0.;self.retained_incident=-1
        self.vision_path=ROOT/"configs"/"star-recovery-vision.json"
        try:
            prefs=load_json(self.vision_path)
            self.vision.update({k:v for k,v in prefs.items() if k in self.vision and type(v)==bool})
        except (OSError,ValueError):pass
        self.logpath=ROOT/"logs"/"star-recovery.jsonl";self.logpath.parent.mkdir(exist_ok=True)
        self.settings=copy_calibration(ROOT,self.source_slot)
        from AFC2Config import read_schema,digest
        schema=read_schema(ROOT,allow_legacy=False)
        self.atomic(self.session/"config-schema.json",dict(slot=self.slot,digest=digest(schema),schema=schema))
        self.log("startup",version=VERSION,calibration_source="FC-"+self.source_slot)
        self.log("dpi_awareness",**self.dpi.diagnostics())
        self.core=Recovery(self,time.time(),use_heat_sinks=load_heat_sink_option(self.recovery_options_path),invalid_wait=self.recovery_policy["srs_invalid_wait"])
        self.log("recovery_policy",guard_retry=self.recovery_policy["srs_guard_retry"],invalid_wait=self.recovery_policy["srs_invalid_wait"])
        self.log("recovery_option",option="use_heat_sinks",enabled=self.core.use_heat_sinks)
        self.core.state("WAITING FOR ELITE","Launch Elite Dangerous; no flight authority requested")
        self.maintain_local()
        self.publish(force=True)
    def log(self,event,**data):
        entry=dict(at=time.time(),event=event,**data)
        with self.logpath.open("a",encoding="utf-8") as f:f.write(json.dumps(entry,default=str,ensure_ascii=False)+"\n")
        details=" | ".join(f"{k}={v}" for k,v in data.items() if k!="trace")
        self.ui_log.append((time.strftime("%H:%M:%S")+" "+event.replace("_"," ").upper()+" "+details)[:500])
    def set_heat_sink_option(self,enabled):
        # Persist before accepting the UI action, so a failed save does not
        # silently change the displayed or effective preference.
        self.atomic(self.recovery_options_path,dict(use_heat_sinks=bool(enabled)))
        self.core.use_heat_sinks=bool(enabled)
        self.log("recovery_option",option="use_heat_sinks",enabled=self.core.use_heat_sinks)
    def publish_recognition(self,kind,image,boxes):
        if kind=="compass":
            candidates=[b for b in boxes or [] if b.class_name=="compass" and b.match_pct>=.8]
            if candidates:
                q=max(candidates,key=lambda b:b.match_pct).bounding_quad
                h,w=image.shape[:2]
                l,t=max(0,int(q.left)),max(0,int(q.top));r,b=min(w,int(q.right)),min(h,int(q.bottom))
                if r-l>=12 and b-t>=12:self.compass_box=(l,t,r,b)
            if self.compass_box:
                l,t,r,b=self.compass_box
                patch=image[t:b,l:r]
                self.compass_glare=glare_fraction(patch,self.regions.sun_threshold)
        if not self.vision.get(kind) and not self.vision["save"]:return
        frame=image.copy()
        for box in boxes or []:
            q=box.bounding_quad;l,t,r,b=map(int,(q.left,q.top,q.right,q.bottom))
            color=(0,220,0) if box.match_pct>=.75 else (0,160,255)
            self.cv2.rectangle(frame,(l,t),(r,b),color,1)
            self.cv2.putText(frame,f"{box.class_name} {box.match_pct:.2f}",(max(0,l),max(12,t-3)),self.cv2.FONT_HERSHEY_SIMPLEX,.35,color,1)
        self.frames[kind]=(time.time(),frame)
    def publish_previews(self,now):
        if now-self.last_preview<1:return
        self.last_preview=now
        frames=[]
        for kind in ("preview","compass","target","star"):
            if not self.vision.get(kind):continue
            if kind=="preview":
                if self.last_frame is None:continue
                stamp=now-max(0.,time.monotonic()-self.last_capture_ok);image=self.last_frame[:,:,:3]
            elif kind in self.frames:stamp,image=self.frames[kind]
            else:continue
            h,w=image.shape[:2];scale=min(1.,640/w,360/h)
            if scale<1:image=self.cv2.resize(image,(max(1,int(w*scale)),max(1,int(h*scale))))
            ok,buf=self.cv2.imencode(".jpg",image,[self.cv2.IMWRITE_JPEG_QUALITY,75])
            if ok:frames.append(dict(kind=VISION_OPTIONS[kind],age=round(max(0.,now-stamp),1),at=stamp,width=image.shape[1],height=image.shape[0],image=base64.b64encode(buf.tobytes()).decode("ascii")))
        self.atomic(self.session/"ui-images.json",dict(at=now,epoch=self.epoch,frames=frames,image="",reason="Latest SRS recognition frames"))
    def cb(self,*args):self.log("original",message=" ".join(map(str,args))[:500])
    def setup(self):
        import cv2,numpy as np,win32gui,win32api
        import Screen_Regions,Image_Templates
        from EDJournal import EDJournal
        from StatusParser import StatusParser
        from EDKeys import EDKeys
        from MachineLearning import MachLearn,ModelType
        from EDGraphicsSettings import EDGraphicsSettings
        from EDAPAFC import rate_at
        import OriginalRecoveryNavigation as original
        self.cv2,self.np,self.win32gui,self.win32api=cv2,np,win32gui,win32api
        self.original,self.rate_at=original,rate_at;self.ModelType=ModelType
        self.hwnd=win32gui.FindWindow(None,"Elite - Dangerous (CLIENT)")
        if not self.hwnd:raise EliteUnavailable("Elite cockpit window not found")
        self.journal=EDJournal(self.cb);self.status_file=Path(StatusParser().file_path)
        self.journal.get_latest_log=JournalLocator(self.journal.get_latest_log,self.journal.current_log)
        self.bindings=EDKeys(self.cb).keys
        self.required=("PitchUpButton","PitchDownButton","YawLeftButton","YawRightButton","RollLeftButton","RollRightButton","SetSpeedZero","SetSpeed100","Supercruise")
        for key in self.required:self.codes(key)
        self.speed50_binding=False
        try:
            candidate=self.codes("SetSpeed50")
            if all(candidate!=self.codes(k) for k in self.required):
                self.required+=("SetSpeed50",);self.speed50_binding=True
        except RuntimeError:pass
        # Reject a combined high/low-wake binding or an alias of a steering key.
        if "HyperSuperCombination" in self.bindings and self.codes("Supercruise")==self.codes("HyperSuperCombination"):
            raise RuntimeError("Dedicated Supercruise binding required; combined FSD key refused")
        if any(self.codes(k)==self.codes("Supercruise") for k in self.required if k!="Supercruise"):
            raise RuntimeError("Supercruise binding conflicts with another action")
        self.scr=open_recovery_screen(self.cb,win32gui,self.hwnd,ROOT,dpi=self.dpi)
        self.capture_generation=self.scr.capture_source.generation
        if self.scr.capture_source.method=="MSS" and not self.scr.ed_rect:
            raise RuntimeError("Elite window geometry unavailable")
        if "ScreenScale" in self.settings:
            scale=float(self.settings["ScreenScale"])
            if math.isfinite(scale) and .1<=scale<=4:self.scr.scaleX=self.scr.scaleY=scale
        templates=Image_Templates.Image_Templates(self.scr.scaleX,self.scr.scaleY)
        self.regions=Screen_Regions.Screen_Regions(self.scr,templates)
        self.regions.sun_threshold=int(self.settings.get("SunBrightThreshold",125))
        self.ml=ModelBackend(MachLearn(None,self.cb),lambda:MachLearn(None,self.cb),self.log)
        # Warm existing model kernels before observing; synthetic image is not evidence.
        blank=np.zeros((192,192,3),np.uint8)
        for model in (ModelType.Compass,ModelType.Target):self.ml.model_predict(model,blank,"")
        gfx=EDGraphicsSettings();f=float(gfx.fov);aspect=self.scr.aspect_ratio
        self.vfov=f if aspect>=1.7777 else f*1.7777/aspect
        self.hfov=self.vfov*aspect
        self.ships=load_json(ROOT/"configs"/"ship_configs.json").get("Ship_Configs",{})
        self.profile=None
        self.nav_stub=SimpleNamespace(scr=self.scr,mach_learn=self.ml,live_vision=SimpleNamespace(publish=self.publish_recognition),
            debug_images=False,debug_overlay=False,cv_view=False,_nav_cor_x=0.,_nav_cor_y=0.,
            afc=SimpleNamespace(active=True,heat_crop=None,early=SimpleNamespace(owned=False,remember_compass=lambda *a:None)))
        self.log("preflight",capture=self.scr.capture_source.method,calibration="FC-A snapshot",models="original",
                 hwnd=self.hwnd,width=self.scr.screen_width,height=self.scr.screen_height,
                 coordinates="client" if self.scr.capture_source.method=="WGC" else "monitor")
        if self.scr.capture_source.method=="WGC":
            self.log("capture_geometry",**self.scr.diagnostics())
    def codes(self,name):
        b=self.bindings.get(name)
        if not isinstance(b,dict):raise RuntimeError("Missing keyboard binding: "+name)
        codes=[*b.get("mods",[]),b.get("key")]
        if not codes or any(type(c)!=int or not 1<=c<=255 for c in codes) or len(set(codes))!=len(codes):raise RuntimeError("Invalid binding: "+name)
        return codes
    def has_sink(self):
        try:return bool(self.codes("DeployHeatSink"))
        except RuntimeError:return False
    def check_model_backend(self):
        if self.model_check_done:return
        self.model_check_done=True
        try:
            import torch
            frame=self.last_frame
            if frame is None:raise ValueError("No real cockpit frame for comparison")
            h,w=frame.shape[:2]
            def crop(name):
                l,t,r,b=self.regions.reg_pct[name]["rect"]
                return frame[int(t*h):int(b*h),int(l*w):int(r*w),:3].copy()
            self.ml.select(self.ModelType.Compass,self.ModelType.Target,crop("compass"),crop("target"),torch)
        except Exception as exc:self.log("model_backend",device="cpu",reason=str(exc)[:200])
    def foreground(self):
        return input_window_ok(self.win32gui,self.hwnd,getattr(self,"scr",None))
    def snapshot(self):
        from EDAP_data import (FlagsInMainShip,FlagsSupercruise,FlagsFsdJump,FlagsFsdCharging,FlagsFsdCooldown,
            FlagsFsdMassLocked,FlagsOverHeating,FlagsDocked,FlagsLanded,FlagsBeingInterdicted,
            FlagsLandingGearDown,FlagsHardpointsDeployed,FlagsCargoScoopDeployed,FlagsFlightAssistOff,
            Flags2FsdHyperdriveCharging,Flags2OnFoot,Flags2InTaxi,Flags2InMulticrew)
        try:
            ship=dict(self.journal.ship_state());self.latest_ship=ship
            try:
                st=self.status_file.stat();d=load_json(self.status_file);st2=self.status_file.stat()
            except (OSError,json.JSONDecodeError,UnicodeDecodeError) as exc:
                return Snapshot(invalid_reason="Status.json read: "+str(exc),transient_status=True)
            if (st.st_mtime_ns,st.st_size)!=(st2.st_mtime_ns,st2.st_size):
                return Snapshot(invalid_reason="Status.json changed during read",transient_status=True)
            f,f2=d.get("Flags"),d.get("Flags2",0)
            if d.get("event")!="Status" or type(f)!=int or type(f2)!=int:return Snapshot(invalid_reason="Invalid Status.json schema")
            identity=(ship.get("afc_commander"),ship.get("ship_id"),ship.get("type"),ship.get("cur_star_system"))
            foreground=self.foreground()
            hardpoints=bool(f&FlagsHardpointsDeployed)
            if hardpoints!=getattr(self,"last_hardpoints",None):
                self.last_hardpoints=hardpoints
                self.log("hardpoints_status",reported=hardpoints,ignored_for_recovery=True,sc=bool(f&FlagsSupercruise))
            valid=bool(all(x is not None and x!="" for x in identity) and ship.get("afc_game_loaded") and foreground
                and d.get("GuiFocus")==0 and f&FlagsInMainShip
                and not f&(FlagsDocked|FlagsLanded|FlagsBeingInterdicted|FlagsLandingGearDown|FlagsCargoScoopDeployed|FlagsFlightAssistOff)
                and not f2&(Flags2OnFoot|Flags2InTaxi|Flags2InMulticrew)
                and ship.get("fuel_level",1)!=0 and ship.get("status") in ("in_space","in_supercruise","starting_supercruise","starting_hyperspace"))
            return Snapshot(identity,valid,bool(f&FlagsSupercruise),ship.get("status")=="in_supercruise",
                bool(f&FlagsFsdJump),bool(f&FlagsFsdCharging),bool(f2&Flags2FsdHyperdriveCharging),
                bool(f&FlagsFsdCooldown),bool(f&FlagsFsdMassLocked),bool(f&FlagsOverHeating),
                ship.get("afc_sc_exit_epoch") if ship.get("sc_exit_body_type")=="Star" else None,
                st2.st_mtime,invalid_reason="" if valid else f"foreground={foreground} GuiFocus={d.get('GuiFocus')} flags={f} flags2={f2} journal={ship.get('status')}")
        except (OSError,ValueError,TypeError,KeyError) as e:return Snapshot(invalid_reason="Journal/status evaluation: "+str(e))
    def service(self):
        p=self.read(self.session/"ui-command.json");now=time.time();ident=p.get("request")
        if self.read(self.session/"abort.json").get("abort"):
            self.shutdown=True
            if self.core:self.core.stop()
        # Independent local emergency stop; never seize focus.
        if getattr(self,"win32api",None) is not None and self.win32api.GetAsyncKeyState(0x23)&0x8000 and self.core and self.core.phase!="DISARMED" and (not getattr(self,"integrated",False) or self.core.active):self.core.stop()
        if ident and ident!=self.seen_cmd:
            self.seen_cmd=ident;ok=False;msg="No authority or expired request"
            passive=bool(getattr(self,"integrated",False) and self.core.phase=="STANDBY" and self.activation is None and p.get("action")=="invoke" and (p.get("id")=="use-heat-sinks" or str(p.get("id","")).startswith("vision-")))
            if p.get("epoch")==self.epoch and 0<=now-p.get("at",0)<=4 and (passive or self.owns()):
                try:
                    if p.get("action")=="stop-worker":self.shutdown=True;self.core.stop()
                    elif p.get("action")=="module-command" and p.get("value")=="flight.stop":self.core.stop()
                    elif p.get("action")=="module-command" and p.get("value")=="recovery.arm" and not getattr(self,"integrated",False):self.core.arm(now)
                    elif p.get("action")=="invoke" and p.get("id")=="recovery-enabled" and not getattr(self,"integrated",False):toggle_recovery(self.core,now)
                    elif p.get("action")=="invoke" and p.get("id")=="use-heat-sinks":self.set_heat_sink_option(not self.core.use_heat_sinks)
                    elif p.get("action")=="invoke" and str(p.get("id","")).startswith("vision-") and p["id"][7:] in self.vision:
                        k=p["id"][7:];self.vision[k]=not self.vision[k]
                        if k=="save" and not self.vision[k]:self.preframes.clear()
                        self.atomic(self.vision_path,self.vision)
                        self.log("vision_option",option=k,enabled=self.vision[k])
                    else:raise ValueError("Unsupported command")
                    ok=True;msg="OK"
                except Exception as e:msg=str(e)
            try:self.atomic(self.session/"ui-result.json",dict(request=ident,ok=ok,message=msg))
            except OSError as e:self.log("bus_result_error",error=str(e))
        # Outer loop publishes; UI work is not part of input authorization.
    def publish(self,force=False):
        try:self._publish(force)
        except OSError as e:
            now=time.monotonic()
            if now-self.last_bus_error>=2:
                self.last_bus_error=now;self.log("bus_publish_error",error=str(e),trace=traceback.format_exc())
    def _publish(self,force=False):
        if not self.core:return
        now=time.time()
        if not force and now-self.last_publish<.35:return
        self.last_publish=now;c=self.core
        initialized=getattr(self,"initialized",False)
        from EDAPCapture import counters
        capture_ready=bool(initialized and self.capture_readiness())
        self.atomic(self.session/"ready.json",dict(ready=True,at=now,engine_alive=True,flight_requested=False,
            srs_ready=bool(initialized and self.standby_ready and capture_ready),source=self.source_slot,
            performance=counters(getattr(self,"scr",None)),
            srs_capture_safe=bool(capture_ready and self.scr.capture_source.method=="WGC")))
        self.atomic(self.session/"mission.json",dict(protocol=1,mode="IDLE",created=now))
        self.atomic(self.session/"ui-flight.json",dict(epoch=self.epoch,at=now,commander=self.latest_ship.get("afc_commander"),
            recovery=dict(phase=c.phase,reason=c.reason,incidents=c.incident,success=c.success,failed=c.failed,sinks=c.sinks)))
        labels=[("title","SRS – Star Recovery System "+VERSION),("phase",c.phase),("reason",c.reason or "FC-A calibration snapshot | END = stop"),
            ("stats",f"Incidents {c.incident} | Recovered {c.success} | Failed {c.failed} | Interrupted {c.interrupted}"),
            ("heat",f"Overheat {self.last_snapshot.heat} | Heat sink key requests {c.sinks}"),
            ("sc",f"Supercruise {self.last_snapshot.sc} | Journal SC {self.last_snapshot.journal_sc} | Cockpit {self.last_snapshot.valid}"),
            ("nav",str(self.last_nav or "Compass awaiting confirmed escape triangle")[:220])]
        readiness=("STANDBY - ready for handover" if self.standby_ready and capture_ready else "STANDBY - awaiting valid cockpit/calibration") if getattr(self,"integrated",False) and c.phase=="STANDBY" else observation_readiness(c,self.last_snapshot,now)
        if c.phase in ("WAITING FOR ELITE","INITIALIZING"):readiness=c.phase+" - "+c.reason
        if readiness!=self.last_readiness:
            self.last_readiness=readiness;self.log("readiness",state=readiness)
        root=recovery_view(c,labels,readiness,self.ui_log,self.vision)
        if getattr(self,"integrated",False):root["children"][0]=dict(id="srs-mode",kind="TLabel",text="SRS — controlled by AFC Supervisor",layout=dict(manager="pack",anchor="w",padx=8,pady=4))
        self.atomic(self.session/"ui-view.json",dict(epoch=self.epoch,at=now,root=root,windows=[],authority=self.owns(),settings_only=bool(getattr(self,"integrated",False) and self.core.phase=="STANDBY" and self.activation is None)))
        policy=self.read(self.session/"config-policy.json")
        self.atomic(self.session/"config-state.json",dict(at=now,applied=policy.get("revision")))
        enabled=any(self.vision[k] for k in ("preview","compass","target","star"))
        if initialized and (enabled or getattr(self,"preview_was_enabled",False)):
            if now-self.last_preview>=1:
                self.publish_previews(now)
                self.preview_was_enabled=enabled
    def guard(self,allow_sc=False):
        start=time.monotonic()
        self.service()
        serviced=time.monotonic()
        if self.shutdown or not self.core or not self.core.active:raise Cancelled("Recovery stopped")
        s=self.snapshot();self.last_snapshot=s
        sampled=time.monotonic()
        transient=s.transient_status
        if not s.valid or s.jump or s.sc or s.hyper:self.pending_learning=None
        interrupted=bool(transient and self.held)
        had_gate=self.core.phase=="ALIGN ESCAPE VECTOR" and transient
        if transient:
            self.log("status_read_retry",reason=s.invalid_reason,held=bool(self.held))
            self.release()
            if self.held:raise Cancelled("Status read failed and input release unconfirmed")
            if interrupted:self.scr.capture_source.mark_motion()
            self.core.revoke_escape_gate("Temporary status read failure")
            self.marker_frame=None;self.marker_at=0.
        deadline=time.monotonic()+getattr(self,"recovery_policy",{}).get("srs_guard_retry",.6)
        while (not s.valid and not self.held and self.owns() and not self.shutdown and
               (not transient or s.transient_status) and
               (not s.identity or s.identity==self.core.identity) and not s.hyper and time.monotonic()<deadline):
            time.sleep(.045);self.service()
            if self.shutdown or not self.core.active:raise Cancelled("Recovery stopped")
            s=self.snapshot();self.last_snapshot=s
        authority=self.owns()
        self.guard_timings=dict(service_ms=round((serviced-start)*1000,1),snapshot_ms=round((sampled-serviced)*1000,1),authority_retry_ms=round((time.monotonic()-sampled)*1000,1))
        if not authority or not s.valid or s.identity!=self.core.identity or s.hyper:
            self.log("guard_refused",authority=authority,valid=s.valid,detail=s.invalid_reason,identity_changed=bool(s.identity and s.identity!=self.core.identity),hyper=s.hyper,sc=s.sc,jump=s.jump,charge=s.charge,phase=self.core.phase)
            raise Cancelled("Authority lost" if not authority else "Cockpit unavailable: "+s.invalid_reason if not s.valid else "Ship/system or hyperspace changed")
        if transient:self.log("status_read_recovered",interrupted=interrupted,phase=self.core.phase)
        if s.jump or (s.sc and not allow_sc):
            if self.core.requested is not None and not allow_sc and self.core.phase in ("WAIT FSD","WAIT CHARGE","WAIT ESCAPE VECTOR","ALIGN ESCAPE VECTOR","CONFIRM SC"):
                raise FlightTransition("Low-wake transition; release input and observe")
            raise Cancelled("Unexpected flight mode")
        if allow_sc and (not s.sc or not s.journal_sc or s.charge):
            raise Cancelled("SC no longer confirmed")
        if self.core.phase=="ALIGN ESCAPE VECTOR" and not s.charge:
            self.core.revoke_escape_gate("Charge lost during input or capture")
            self.marker_frame=None;self.marker_at=0.
            raise FlightTransition("Charge no longer active; release input")
        if (had_gate or interrupted) and not allow_sc:
            raise StatusInterrupted("Fresh status recovered; reobserve")
        return s
    def release(self):
        with self.input_lock:
            for code in tuple(self.held):
                if self.command("up",code):self.held.discard(code)
            if self.held:self.log("release_pending",codes=sorted(self.held))

    def _down(self,codes):
        with self.input_lock:
            if self.held.intersection(codes):raise RuntimeError("Overlapping held input")
            for code in codes:
                self.held.add(code)
                if not self.command("down",code):raise Cancelled("Input broker refused key")

    def _up(self,codes):
        with self.input_lock:
            for code in reversed(codes):
                if code in self.held and self.command("up",code):self.held.discard(code)
            if any(code in self.held for code in codes):raise RuntimeError("Key release not confirmed")

    def send(self,name,hold=.08,state=None):
        self.pending_learning=None
        allowed={*self.required,"DeployHeatSink"}
        if name not in allowed:raise ValueError("Action not allowed: "+name)
        codes=self.codes(name)
        if state==0:
            self._up(codes);self.scr.capture_source.mark_motion();return
        allow_sc=self.core.phase=="CLEAR STAR"
        s=self.guard(allow_sc=allow_sc)
        if name=="Supercruise" and (s.sc or s.charge or s.cooldown or s.masslock or self.core.phase!="WAIT FSD"):
            raise Cancelled("Low-wake conditions changed")
        if name in ("PitchUpButton","PitchDownButton","YawLeftButton","YawRightButton","RollLeftButton","RollRightButton") and self.core.phase=="ALIGN ESCAPE VECTOR" and not s.charge:
            raise Cancelled("Low-wake charge no longer active")
        if state==1 and all(c in self.held for c in codes):return
        start=time.monotonic();self.log("input",action=name,hold=hold,state=state)
        completed=True;pressed=None;held_seconds=0.;pulse=None;release_ack_ms=None
        try:
            self._down(codes)
            pressed=time.monotonic()
            if state==1:return
            # Preserve the old driver cap for every other action, including
            # original post-SC clearing. Only bounded recovery pitch/yaw changes.
            cap=1.6 if (name.startswith(("Pitch","Yaw")) and
                        self.core.phase in ("TURN AWAY","ALIGN ESCAPE VECTOR")) else .8
            duration=max(.035,min(float(hold),cap))
            deadline=pressed+duration
            pulse=PulseRelease(max(0.,deadline-time.monotonic()),lambda:self._up(codes),clock=time.monotonic)
            pulse.start()
            while time.monotonic()<deadline:
                try:self.guard(allow_sc=allow_sc)
                except FlightTransition:
                    completed=False;break  # own key was sent; accept observed transition
                time.sleep(min(.035,max(0.,deadline-time.monotonic())))
        finally:
            if state!=1 or not self.core.active or self.shutdown:
                if pulse is not None:
                    released,ack=pulse.close()
                    held_seconds=max(0.,released-pressed)
                    release_ack_ms=round((ack-released)*1000,1)
                    if pulse.error is not None:completed=False
                else:
                    held_seconds=max(0.,time.monotonic()-pressed) if pressed is not None else 0.
                    self._up(codes)
                if name.startswith(("Pitch","Yaw","Roll")):self.scr.capture_source.mark_motion()
                self.log("input_released",action=name,actual=time.monotonic()-start,held_seconds=round(held_seconds,4),completed=completed,release_ack_ms=release_ack_ms)
        if completed and name in ("SetSpeedZero","SetSpeed50","SetSpeed100"):
            self.throttle_changed_at=time.monotonic()
        return held_seconds,completed
    def frame(self):
        f=self.scr.get_screen(0,0,self.scr.screen_width,self.scr.screen_height,rgb=False)
        if f is None or f.ndim!=3 or f.shape[2]<3 or not f.size or (float(f[::8,::8,:3].std())<1. and float(f[:,:,:3].std())<1.):
            raise RuntimeError("Missing/blank cockpit capture")
        if f.shape[2]==3:f=self.cv2.cvtColor(f,self.cv2.COLOR_BGR2BGRA)
        self.last_frame=f;self.last_capture_ok=time.monotonic()
        return f
    def capture_retry_allowed(self):
        if self.shutdown or self.held or self.core.active:return False
        if self.integrated:
            return self.activation is None and self.core.phase=="STANDBY" and not self.owns()
        return self.core.phase in ("OBSERVING","FAILED") and self.owns()
    def capture_readiness(self):
        # Process/standby liveness alone never establishes rescue readiness.
        # Require a nonblank real frame checked by frame(), plus a currently
        # fresh capture stream; an old accepted image cannot mask an outage.
        if self.scr is None or getattr(self,"last_frame",None) is None:return False
        stamp=getattr(self,"last_capture_ok",0.)
        return bool(stamp>0 and 0<=time.monotonic()-stamp<=2.5 and
                    self.scr.capture_source.watchdog_available())
    def passive_capture(self):
        source=self.scr.capture_source
        if source.method!="WGC":return self.capture_readiness()
        self.scr.retry_initial(allowed=self.capture_retry_allowed)
        changed=getattr(self,"capture_generation",None)!=source.generation
        self.capture_generation=source.generation
        if changed or not source.watchdog_available():
            self.standby_ready=False
            self.last_capture_ok=0.;self.last_frame=None;self.last_image=0.
            self.core.reason=((source.error or "Preparing SRS WGC capture") if source.recovering else
                              self.scr.geometry_error(source.status().get("error") or "Waiting for fresh SRS capture"))[:180]
        diagnostics=self.scr.diagnostics()
        key=json.dumps(diagnostics,sort_keys=True)
        if key!=getattr(self,"capture_geometry_state",None):
            self.capture_geometry_state=key;self.log("capture_geometry",**diagnostics)
        return self.capture_readiness()
    def log_capture_state(self,reason):
        now=time.monotonic();state=getattr(self,"capture_log_state",None)
        reason=str(reason)[:240]
        if state and state[0]==reason and now-state[1]<30.:
            if reason:state[2]+=1
            return
        suppressed=state[2] if state else 0
        if reason:self.log("image_unavailable",reason=reason,suppressed=suppressed)
        elif state and state[0]:self.log("image_available",previous_reason=state[0],suppressed=suppressed)
        self.capture_log_state=[reason,now,0]
    def evidence(self):
        now=time.monotonic()
        if now-self.last_image<1.:return
        self.last_image=now
        captured=False
        try:
            # During charge alignment, reuse the already captured frame.
            if self.core and self.core.phase in ("WAIT ESCAPE VECTOR","ALIGN ESCAPE VECTOR"):
                f=self.last_frame
                if f is None:return
            else:f=self.frame()
            captured=True
            self.log_capture_state("")
            if not self.vision["save"]:return
            h,w=f.shape[:2];scale=min(1.,1280/w)
            if scale<1:f=self.cv2.resize(f,(int(w*scale),int(h*scale)))
            ok,data=self.cv2.imencode(".jpg",f[:,:,:3],[self.cv2.IMWRITE_JPEG_QUALITY,75])
            if not ok:return
            buf=data.tobytes()
            if self.core and self.core.active and self.incident_dir:
                self.write_image(buf)
                for kind,(stamp,image) in tuple(self.frames.items()):
                    if time.time()-stamp>1.2:continue
                    ok,roi=self.cv2.imencode(".jpg",image,[self.cv2.IMWRITE_JPEG_QUALITY,92])
                    if ok:self.write_image(roi.tobytes(),kind)
            else:self.preframes.append(buf)
        except Exception as e:
            if not captured and not (self.core and self.core.active):
                self.last_capture_ok=0.;self.last_frame=None
                self.standby_ready=False
            self.log_capture_state(str(e))
    def write_image(self,buf,kind="cockpit"):
        # Reserve the first twelve pre-drop samples and keep rolling recent
        # evidence, so a long charge cannot exhaust the budget before alignment.
        if len(buf)>20_000_000 or self.image_count>=100000:return
        while len(self.image_records)>=90 or self.image_bytes+len(buf)>20_000_000:
            idx=next((i for i,(p,n,keep) in enumerate(self.image_records) if not keep),None)
            if idx is None:return
            path,size,_=self.image_records[idx]
            path.unlink(missing_ok=True);del self.image_records[idx];self.image_bytes-=size
        path=self.incident_dir/f"{self.image_count:03}-{kind}.jpg"
        path.write_bytes(buf)
        self.image_records.append((path,len(buf),self.image_count<12))
        self.image_count+=1;self.image_bytes+=len(buf)
    def validate_profile(self,s):
        self.profile=self.ships.get(s.identity[2])
        if not isinstance(self.profile,dict):raise RuntimeError("No matching FC-A ship configuration: "+str(s.identity[2]))
        for speed in ("Speed0","Speed100","SCSpeed100"):
            for axis in ("pit","yaw"):self.rate(axis,10.,speed)
        self.rate("roll",15.,"Speed0")
        use50=self.speed50_binding
        if use50:
            try:
                for axis in ("pit","yaw","roll"):self.rate(axis,15.,"Speed50")
            except (RuntimeError,ValueError,TypeError):use50=False
        if self.core and self.core.use_speed50!=use50:
            self.core.use_speed50=use50
            self.log("speed50_availability",enabled=use50,ship=s.identity[2])
    def begin_incident(self,s):
        self.validate_profile(s)
        self.compass_box=None;self.compass_glare=None
        self.last_nav_seq=0;self.nav_attempt_at=0.;self.nav_miss=False
        self.last_raw_compass=None;self.last_nav_at=0.;self.pending_learning=None
        self.incident_dir=self.logpath.parent/("star-drop-"+str(int(time.time()))+"-"+uuid.uuid4().hex[:6])
        self.incident_dir.mkdir();self.image_count=0;self.image_bytes=0;self.image_records=deque()
        for b in self.preframes:self.write_image(b)
        self.preframes.clear()
        self.log("incident",ship_type=s.identity[2],body=self.latest_ship.get("body"),drop=s.star_drop,
            flags=dict(sc=s.sc,cooldown=s.cooldown,heat=s.heat,masslock=s.masslock),calibration="FC-"+getattr(self,"source_slot","A"))
    def rate(self,axis,angle,speed):
        key={"pit":"PitchRate","yaw":"YawRate","roll":"RollRate"}[axis]
        curve=(self.profile or {}).get(speed,{}).get(key,{})
        r=self.rate_at(curve,abs(angle)) if isinstance(curve,dict) else None
        if r is None or not math.isfinite(r) or not .1<=r<=360:
            raise RuntimeError("Missing valid ship/profile calibration: "+speed+"/"+key)
        return r
    def turn_budget(self):return 120/self.rate("pit",120,"Speed0")+3
    def turn(self,axis,angle,speed):
        base=self.rate(axis,angle,speed)
        learning_key=None;before=None
        # Learn measured normal-space pitch/yaw separately at 50/100%.
        # Initial brightness-based turns and SC retain base calibration.
        eligible=(self.core.phase=="ALIGN ESCAPE VECTOR" and speed in ("Speed50","Speed100") and
            axis in ("pit","yaw") and self.scr.capture_source.method=="WGC")
        if eligible:
            learning_key=key_for(self.core.identity,self.profile,axis,speed,angle)
            raw=self.last_raw_compass
            selected=self.last_nav
            if (raw and raw.get("afc_conf",0)>=.80 and selected and selected==raw and
                steering(raw)==(axis,angle) and time.monotonic()-self.last_nav_at<=1.5 and
                time.monotonic()-getattr(self,"throttle_changed_at",0.)>=.4):
                before=dict(raw)
        rate=self.adaptive.rate(learning_key,base) if learning_key else base
        duration=turn_duration(axis,angle,rate,self.core.phase)
        self.log("turn_plan",axis=axis,angle=angle,speed=speed,hold=duration,phase=self.core.phase,
                 base_rate=round(base,3),effective_rate=round(rate,3))
        key={"pit":("PitchUpButton","PitchDownButton"),"yaw":("YawRightButton","YawLeftButton"),"roll":("RollRightButton","RollLeftButton")}[axis][0 if angle>0 else 1]
        result=self.send(key,duration)
        if (before and result and result[1] and self.core.phase=="ALIGN ESCAPE VECTOR" and
            self.core.marker_hits>=2 and .15<=result[0]<=2.2 and result[0]<=max(duration*1.35,duration+.20)):
            self.pending_learning=dict(key=learning_key,before=before,axis=axis,angle=angle,
                seconds=result[0],base=base,seq=self.last_nav_seq,at=time.monotonic(),
                incident=self.core.incident)
        return duration
    def learn_navigation(self,raw):
        pending=self.pending_learning
        if not pending:return
        if (self.core.phase!="ALIGN ESCAPE VECTOR" or self.core.marker_hits<2 or
            self.core.incident!=pending["incident"] or time.monotonic()-pending["at"]>3.):
            self.pending_learning=None;return
        if self.last_nav_seq<=pending["seq"]:return
        # Retain a pair through weak pulse frames, never through another input.
        if not raw or raw.get("afc_conf",0)<.80:return
        self.pending_learning=None
        value=observed_rate(pending["before"],raw,pending["axis"],pending["angle"],pending["seconds"])
        if value is None:return
        result=self.adaptive.observe(pending["key"],pending["base"],value)
        if result:self.log("adaptive_rate_sample",key=pending["key"],axis=pending["axis"],**result)
    def maintain_local(self):
        if self.core.active or self.retained_incident==self.core.incident:return
        self.retained_incident=self.core.incident
        try:
            if self.incident_dir and self.vision.get("reference"):
                count=collect_reference(ROOT,self.incident_dir,self.latest_ship.get("afc_current_star_class") or self.latest_ship.get("star_class"),self.core.phase=="FAILED" or getattr(self,"activation_failed",False))
                if count:self.log("reference_images",added=count)
            result=retain_local(ROOT)
            if any(result.values()):self.log("local_retention",**result)
        except (OSError,ValueError) as exc:self.log("retention_error",error=str(exc))
    def save_learning(self,force=False):
        if not self.adaptive.dirty:return
        now=time.monotonic()
        if not force and now-self.learning_save_at<5.:return
        self.learning_save_at=now
        try:self.adaptive.flush(self.atomic)
        except (OSError,ValueError) as exc:self.log("adaptive_save_error",error=str(exc))
    def sun(self):
        self.guard(allow_sc=self.core.phase=="CLEAR STAR")
        # Use the inherited original star-region brightness detector.
        return self.sun_frame(self.frame())
    def sun_frame(self,frame):
        # Original Screen_Regions.sun_percent/filter_sun, now fed a checked
        # cockpit frame rather than an unchecked black/missing ROI.
        def region(rect,inv_col=True):
            image=frame[rect[1]:rect[3],rect[0]:rect[2]].copy()
            if self.vision["star"] or self.vision["save"]:
                self.frames["star"]=(time.time(),self.regions.filter_sun(image))
            return image
        proxy=SimpleNamespace(get_screen_region=region)
        value=self.regions.sun_percent(proxy)
        self.last_bright_percent=value
        self.log("sun",bright_percent=value,threshold=self.regions.sun_threshold)
        return value>5
    def escape_view(self,reuse=False):
        self.guard()
        frame=self.last_frame if reuse else self.frame()
        if frame is None:raise RuntimeError("No current escape observation")
        bright=self.sun_frame(frame)
        bright,bright_percent,field,source=orientation_field(
            frame,self.regions.sun_threshold,bright,self.last_bright_percent,
            not reuse and self.core.phase in ("TURN AWAY","WAIT FSD"))
        # Before the triangle gate, neither the compass model nor its point
        # is consulted; absence of a selected target is a normal condition.
        off=self.last_nav if reuse else None
        glare=self.compass_glare if reuse else None
        ready=angular_error(off) is not None
        view=dict(bright=bright,bright_percent=bright_percent,roll=field["roll"],below=field["below"],
                  orientation_source=source,original_bright_percent=self.last_bright_percent,
                  glare=glare is not None and glare>=.35,
                  glare_fraction=glare,ready=ready,field=field)
        self.log("escape_view",**view)
        return view
    def escape_marker(self):
        s=self.guard()
        self.marker_frame=None;self.marker_at=0.;self.last_nav=None;self.compass_glare=None
        if not s.charge or self.core.requested is None or self.core.phase not in ("WAIT ESCAPE VECTOR","ALIGN ESCAPE VECTOR"):return False
        frame=self.frame()
        seen=escape_triangle(frame)
        self.log("escape_triangle",visible=seen,charge=s.charge)
        if seen:self.marker_frame=frame;self.marker_at=time.monotonic()
        return seen
    def navigation(self):
        start=time.monotonic()
        s=self.guard();guard_done=time.monotonic()
        guard_before=dict(getattr(self,"guard_timings",{}))
        frame=self.marker_frame;at=self.marker_at
        self.marker_frame=None;self.marker_at=0.;self.last_nav=None;self.compass_glare=None
        if (not s.charge or self.core.phase!="ALIGN ESCAPE VECTOR" or
                self.core.marker_hits<2 or self.core.requested is None):
            return None
        if self.scr.capture_source.method=="WGC":
            sample=self.scr.next_navigation_frame(self.last_nav_seq)
            if sample is None:
                self.nav_miss=True
                raise FlightTransition("Await distinct WGC frame")
            self.last_nav_seq,frame=sample
            if float(frame[::12,::12,:3].std())<1.:
                raise RuntimeError("Missing/blank cockpit capture")
            self.last_frame=frame;self.last_capture_ok=time.monotonic()
        elif frame is None or time.monotonic()-at>2.:frame=self.frame()
        captured=time.monotonic()
        h,w=frame.shape[:2]
        def crop(name):
            l,t,r,b=self.regions.reg_pct[name]["rect"]
            return frame[int(t*h):int(b*h),int(l*w):int(r*w)].copy()
        proxy=SimpleNamespace(reg=self.regions.reg,reg_pct=self.regions.reg_pct,
            capture_region_percent=lambda _,name:crop(name))
        off=self.original.get_nav_offset(self.nav_stub,proxy)
        compass_done=time.monotonic()
        result=off
        # Optional fine marker: original target model plus blue color and compass
        # agreement. No unverified isolated blue blob can steer the ship.
        if off and off.get("afc_conf",0)>=.75 and off.get("z")==1 and max(abs(off["pit"]),abs(off["yaw"]))<=18:
            target=crop("target")[:,:,:3];cv2=self.cv2;np=self.np
            if target.size:
                hsv=cv2.cvtColor(target,cv2.COLOR_BGR2HSV)
                blue=cv2.inRange(hsv,np.array([78,65,125]),np.array([135,255,255]))
                if cv2.countNonZero(blue)>20:
                    matches=self.ml.model_predict(self.ModelType.Target,target,"") or []
                    self.publish_recognition("target",target,matches)
                    candidates=[];left,top,_,_=self.regions.reg_pct["target"]["rect"]
                    for m in matches:
                        if m.class_name!="target" or m.match_pct<.75:continue
                        q=m.bounding_quad;l,t,r,b=map(int,(q.left,q.top,q.right,q.bottom))
                        l,t=max(0,l),max(0,t);r,b=min(target.shape[1],r),min(target.shape[0],b)
                        if r-l<8 or b-t<8:continue
                        patch=blue[t:b,l:r]
                        if cv2.countNonZero(patch)<max(12,patch.size*.025):continue
                        yaw=((l+r)/2+left*w-w/2)/w*self.hfov
                        pit=-((t+b)/2+top*h-h/2)/h*self.vfov
                        if max(abs(yaw-off["yaw"]),abs(pit-off["pit"]))<=6:
                            candidates.append(dict(yaw=yaw,pit=pit,z=1.,afc_conf=min(off["afc_conf"],m.match_pct),source="blue+compass"))
                    if len(candidates)==1:result=candidates[0]
        if (self.vision["target"] or self.vision["save"]) and ("target" not in self.frames or time.time()-self.frames["target"][0]>1.):
            self.frames["target"]=(time.time(),crop("target")[:,:,:3])
        # Revalidate charge/authority after inference, before returning a
        # decision. A transition while processing cannot authorize input.
        before_final_guard=time.monotonic()
        self.guard()
        self.learn_navigation(off)
        self.last_raw_compass=off;self.last_nav_at=captured
        self.last_nav=result;self.nav_miss=not result or result.get("afc_conf",0)<.75
        done=time.monotonic()
        interval=round((start-self.nav_attempt_at)*1000,1) if self.nav_attempt_at else None
        self.nav_attempt_at=start
        self.log("navigation",compass=off,selected=result,frame_seq=self.last_nav_seq if self.scr.capture_source.method=="WGC" else None,
            interval_ms=interval,guard_ms=round((guard_done-start+done-before_final_guard)*1000,1),
            capture_ms=round((captured-guard_done)*1000,1),compass_ms=round((compass_done-captured)*1000,1),
            extras_ms=round((before_final_guard-compass_done)*1000,1),guard_before=guard_before,
            guard_after=dict(getattr(self,"guard_timings",{})),model_device=getattr(self.ml,"device","cpu"))
        return result
    def clear_star(self):
        # The escape vector has already brought the ship into SC. Do not
        # invoke original sun_avoid/position, turn, stop or align to a route.
        # Leave throttle at 100% for the eventual normal-flight handoff.
        try:
            self.release()
            if self.held:raise Cancelled("Input release not confirmed before straight passage")
            self.guard(allow_sc=True)
            result=self.send("SetSpeed100",.08)
            if isinstance(result,tuple) and not result[1]:
                raise Cancelled("Full throttle command interrupted")
            self.core.commanded_speed="Speed100"
            start=time.monotonic();extended=False
            self.log("straight_passage_started",minimum_seconds=30,throttle=100)
            while True:
                s=self.guard(allow_sc=True)
                self.core.cooling(s)
                elapsed=time.monotonic()-start
                if elapsed>=30.:
                    if not s.heat:
                        self.log("straight_passage_complete",seconds=round(elapsed,3),overheat=False)
                        return
                    if not extended:
                        extended=True
                        self.log("straight_passage_extended",seconds=round(elapsed,3),overheat=True)
                self.evidence()
                self.publish()
                time.sleep(.1)
        finally:self.release()

    def load_source_profile(self,request,s):
        from AFC2Registry import valid_id,manifest,NAV_TYPE
        slot=request.get("source")
        if not valid_id(slot):raise ValueError("Invalid source FC")
        source=ROOT.parent/slot
        if source.resolve().parent!=ROOT.parent.resolve() or manifest(source)["type"]!=NAV_TYPE:
            raise ValueError("Source is not a navigation FC")
        path=source/"configs"/"ship_configs.json"
        if path.is_symlink() or path.stat().st_size>16_000_000:raise ValueError("Unsafe source calibration")
        self.ships=load_json(path).get("Ship_Configs",{})
        self.validate_profile(s);self.source_slot=slot
    def integrated_tick(self,s):
        now=time.time();owner=self.owns()
        if self.activation is not None and not owner:
            if self.core.active:self.core.fail("SRS authority revoked")
            self.save_learning(force=True);self.maintain_local()
            self.activation=None;self.activation_sent=False;self.standby_ready=False;self.standby_sc=None
            self.core.state("STANDBY" if not self.held else "ERROR","Awaiting new handover")
        if self.activation is None and not owner:
            if self.core.phase not in ("STANDBY","ERROR"):self.core.state("STANDBY")
            if s.jump or s.hyper or s.charge:self.standby_sc=None
            if now-self.standby_checked>=.5:
                self.standby_checked=now
                try:
                    if self.held:raise RuntimeError("Previous input release not confirmed")
                    source=self.read(self.session/"srs-standby.json").get("source",self.source_slot)
                    if source!=self.source_slot and s.valid:
                        self.load_source_profile(dict(source=source),s);self.standby_sc=None
                    self.passive_capture()
                    if s.valid and s.sc and s.journal_sc and not (s.jump or s.hyper or s.charge):
                        self.validate_profile(s);self.evidence()
                        if self.capture_readiness() and not self.model_check_done:
                            self.check_model_backend()
                            self.standby_sc=None;self.standby_ready=False;return
                        if self.capture_readiness():
                            self.standby_sc=(s.identity,now)
                    elif (s.valid and self.standby_sc and now-self.standby_sc[1]<=45 and
                          not (s.jump or s.hyper or s.charge)):
                        # Preserve the existing 45s handover eligibility after
                        # SC is lost.  Refresh passive image evidence while
                        # awaiting the supervisor; never start a rescue here.
                        self.evidence()
                    self.standby_ready=bool(self.source_slot==source and s.valid and self.standby_sc and self.standby_sc[0]==s.identity and
                        now-self.standby_sc[1]<=45 and self.capture_readiness())
                    if self.standby_ready:self.core.reason=""
                except Exception as exc:
                    self.standby_ready=False;self.core.reason=str(exc)[:180]
            return
        if self.activation is None and owner:
            request=self.read(self.session/"srs-activate.json")
            token=request.get("token")
            if request.get("cancel") or not isinstance(token,str) or len(token)!=32:return
            if request.get("protocol")!=1 or not 0<=now-request.get("at",0)<=10:return
            self.activation=request;self.activation_sent=False;self.activation_failed=False
            self.activation_success=self.core.success
            self.standby_ready=False
            try:
                self.load_source_profile(request,s)
                self.core.state("STANDBY")
                if not self.core.begin_handoff(s,now,request):raise Cancelled("Exact live star-drop context not confirmed")
            except Exception as exc:self.core.fail(exc)
        elif self.activation is not None and not self.activation_sent and self.core.active:
            try:self.core.step(s,now)
            except FlightTransition:self.release()
            except Cancelled as exc:
                if self.core.active:self.core.fail(exc)
            except Exception as exc:
                self.log("exception",error=str(exc),trace=traceback.format_exc());self.core.fail(exc)
        if self.activation is not None and not self.activation_sent and not self.core.active:
            self.release()
            if self.held:raise Cancelled("SRS input release not confirmed")
            latest=self.snapshot();self.last_snapshot=latest
            success=(self.core.success>self.activation_success and latest.valid and latest.sc and latest.journal_sc
                and not (latest.heat or latest.jump or latest.hyper or latest.charge) and list(latest.identity)==self.activation["identity"])
            self.atomic(self.session/"srs-result.json",dict(token=self.activation["token"],result="success" if success else "failed",
                identity=list(latest.identity),sc=latest.sc and latest.journal_sc,heat=latest.heat,released=True,
                reason=self.core.reason,at=time.time()))
            self.activation_sent=True;self.activation_failed=not success
            self.core.state("HANDOVER","Recovery completed" if success else "Recovery failed")
        if self.core.active and s.valid:self.evidence()
    def _stream_delivery(self,active=False):
        source=getattr(getattr(self,"scr",None),"capture_source",None)
        delivery=getattr(source,"delivery",None)
        if not callable(delivery) or source.method!="WGC":return
        if active:
            delivery()
        elif self.activation is None and self.core.phase=="STANDBY":
            # evidence() already has a 1s minimum period. A callback older
            # than 350ms at its next opportunity can never supply that check.
            # Geometry, window, drop, journal and status checks stay live.
            delivery(self.last_image+1.-.35)

    def integrated_loop(self):
        while not self.shutdown:
            self.service()
            if self.shutdown:break
            s=self.snapshot();self.last_snapshot=s
            if self.core.phase!="ALIGN ESCAPE VECTOR" or not s.valid or not s.charge or s.jump or s.sc or s.hyper:
                self.pending_learning=None
            # A handoff requires loss of SC. Restore continuous delivery
            # already on that observation, before the original rescue tick.
            if not s.sc:self._stream_delivery(active=True)
            idle=self.activation is None
            before=time.monotonic()
            self.integrated_tick(s)
            if idle and self.activation is not None:
                # The preframe history is evidence, never a steering image.
                self._stream_delivery(active=True)
                if self.last_capture_ok<before:
                    self.last_frame=None;self.last_capture_ok=0.
                self.marker_frame=None;self.marker_at=0.
            if s.sc and self.activation is None:self._stream_delivery()
            self.publish()
            time.sleep(.005 if self.core.phase=="ALIGN ESCAPE VECTOR" and self.nav_miss and self.scr.capture_source.method=="WGC" else .045 if self.core.active else .15)
    def setup_with_heartbeat(self):
        # The supervisor already registered this process. Keep its process
        # heartbeat fresh while model initialization blocks; NEVER announce
        # SRS rescue readiness until actual setup and live cockpit checks pass.
        stop=threading.Event()
        def heartbeat():
            while not stop.is_set():
                try:self.atomic(self.session/"ready.json",dict(ready=True,at=time.time(),engine_alive=True,
                    flight_requested=False,srs_ready=False,source=self.source_slot,srs_capture_safe=False))
                except OSError:pass
                if stop.wait(.75):break
        worker=threading.Thread(target=heartbeat,name="SRS-StartupHeartbeat",daemon=True)
        worker.start()
        try:self.setup()
        finally:
            stop.set();worker.join()
    def initialize_when_elite_ready(self,find_window):
        # Wait indefinitely before startup, with ordinary abort handling.
        # No capture, model inference, focus request or flight key in this loop.
        while not self.shutdown:
            self.service()
            if self.shutdown:return False
            if not find_window():
                self.publish()
                time.sleep(.5)
                continue
            self.core.state("INITIALIZING","Preparing cockpit capture and models")
            self.publish(force=True)
            try:self.setup_with_heartbeat()
            except EliteUnavailable:
                # The window disappeared between discovery and the setup's
                # first FindWindow check. No resources were initialized.
                self.core.state("WAITING FOR ELITE","Elite window not available")
                self.publish(force=True);time.sleep(.5);continue
            self.service()
            if self.shutdown:return False
            self.initialized=True
            self.core.armed_at=time.time()
            if self.integrated:self.core.state("STANDBY","Awaiting exclusive supervisor handover")
            else:self.core.state("OBSERVING","Automatic observation enabled")
            self.publish(force=True)
            return True
        return False
    def run(self):
        try:
            import win32gui
            if not self.initialize_when_elite_ready(lambda:win32gui.FindWindow(None,"Elite - Dangerous (CLIENT)")):return
            if self.integrated:
                self.integrated_loop();return
            while not self.shutdown:
                self.service()
                if self.shutdown:break
                s=self.snapshot();self.last_snapshot=s
                if self.core.phase!="ALIGN ESCAPE VECTOR" or not s.valid or not s.charge or s.jump or s.sc or s.hyper:
                    self.pending_learning=None
                if self.core.phase in ("OBSERVING","FAILED") and s.valid and s.sc and s.journal_sc and not (s.jump or s.hyper or s.charge):
                    try:
                        if self.held:
                            self.release()
                            if self.held:raise RuntimeError("Previous input release not confirmed")
                        self.validate_profile(s)
                        self.passive_capture()
                        self.evidence()
                        if not self.capture_readiness():
                            detail=self.scr.capture_source.status().get("error") or "no fresh frame"
                            raise RuntimeError("Capture not ready: "+str(detail))
                    except Exception as e:
                        self.core.last_sc=None;self.core.reason=str(e)
                        self.publish();time.sleep(.2);continue
                    if not self.model_check_done:
                        self.core.last_sc=None;self.core.reason="Checking local model backend"
                        self.publish(force=True);self.check_model_backend()
                        continue # refresh state before arming, never use pre-warmup status
                    if self.core.phase=="OBSERVING":self.core.reason=""
                elif self.scr.capture_source.method=="WGC":self.scr.cancel_retry()
                try:self.core.step(s,time.time())
                except FlightTransition:
                    self.release()
                except Cancelled as e:
                    if self.core.active:self.core.fail(e)
                except Exception as e:
                    self.log("exception",error=str(e),trace=traceback.format_exc());self.core.fail(e)
                if not self.core.active:
                    self.save_learning();self.maintain_local()
                if s.valid:self.evidence()
                self.publish()
                time.sleep(.005 if self.core.phase=="ALIGN ESCAPE VECTOR" and self.nav_miss and self.scr.capture_source.method=="WGC" else .045)
        except Exception as e:
            self.log("fatal_exception",error=str(e),trace=traceback.format_exc())
            raise
        finally:
            try:self.release()
            except Exception as e:self.log("cleanup_error",stage="release",error=str(e))
            try:
                if self.scr is not None:
                    if self.scr.capture_source.method=="WGC":self.scr.close()
                    else:self.scr.capture_source.close()
            except Exception as e:self.log("cleanup_error",stage="capture_close",error=str(e))
            try:self.save_learning(force=True)
            except Exception as e:self.log("cleanup_error",stage="learning_save",error=str(e))
            self.log("shutdown",requested=self.shutdown)
def main():
    runtime=None
    try:
        runtime=Runtime();runtime.run()
    except Exception as e:
        if runtime:
            try:runtime.release()
            except Exception:pass
        else:
            try:
                path=ROOT/"logs"/"star-recovery.jsonl";path.parent.mkdir(exist_ok=True)
                with path.open("a",encoding="utf-8") as f:f.write(json.dumps(dict(at=time.time(),event="fatal_startup",error=str(e),trace=traceback.format_exc()))+"\n")
            except Exception:pass
        try:
            from AFC2Control import atomic
            atomic(Path(os.environ["AFC_ALPHA_CONTROL_SESSION"])/"ready.json",dict(ready=False,error=str(e),at=time.time()))
        except Exception:pass
        raise
if __name__=="__main__":main()
