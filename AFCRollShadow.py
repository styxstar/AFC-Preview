"""Read-only roll observer. Never issues input or changes active calibration.
Training and subsequent validation use different measurements. No auto activation.
"""
import hashlib,json,math,time
from pathlib import Path
from statistics import median,mean
from threading import RLock,get_ident

FILE=Path("configs/afc_roll_learning.json")
TRAIN=30
VALIDATE=20
MAX_VALID=50
MAX_PROFILES=128
def finite(x):return type(x) in (int,float) and math.isfinite(x)
def angle_diff(a,b):return (a-b+180.)%360.-180.
def band(a):
    return "10-30" if a<=30 else "30-60" if a<=60 else "60-90" if a<=90 else "90-170"
def context(ap):
    ship=getattr(ap.jn,"ship",{})
    return (ship.get("afc_commander"),ship.get("ship_id"),ap.current_ship_type,ship.get("cur_star_system"),ship.get("target"),ap.speed_demand,ship.get("status"),ap.scr.capture_source.generation)
def observe_frame(ap,nav):
    # Existing recognition output only; no extra inference or journal reads.
    ap._afc_roll_frame=None
    if not nav or not getattr(ap,"fsd_assist_enabled",False) or ap.scr.capture_source.method!="WGC":return
    values=[nav.get(k) for k in ("x","y","z","roll","afc_conf")]
    if not all(map(finite,values)):return
    x,y,z,roll,confidence=values
    if confidence<.85 or z not in (-1,1) or not .20<=math.hypot(x,y)<=.90:return
    c=context(ap)
    if any(v is None or v=="" for v in c[:6]) or c[3]==c[4] or c[6]!="in_supercruise":return
    ap._afc_roll_frame=dict(at=time.monotonic(),thread=get_ident(),context=c,roll=roll,radius=math.hypot(x,y),z=z,confidence=confidence)
def safe_context(ap):
    e=ap.afc.early
    return bool(ap.fsd_assist_enabled and not ap.terminate and not (e.owned or e.recovery or e.refueling or e.force_error or ap.afc.auto_recovery.failsafe))
def begin(ap,deg,cur_deg,hold,auto_tune):
    if auto_tune or not safe_context(ap):return None
    if not all(map(finite,(deg,cur_deg,hold))) or not 10<=abs(deg)<=170 or not .06<=hold<=10 or abs(angle_diff(deg,cur_deg))>.1:return None
    if ap.speed_demand not in ("SCSpeed0","SCSpeed50","SCSpeed100"):return None
    before=getattr(ap,"_afc_roll_frame",None)
    if not before or before.get("thread")!=get_ident() or before["context"]!=context(ap) or not 0<=time.monotonic()-before["at"]<=2.5 or abs(angle_diff(before["roll"],cur_deg))>5:return None
    curve=(ap.current_ship_cfg or {}).get(ap.speed_demand,{}).get("RollRate",{})
    if not isinstance(curve,dict) or not curve:return None
    c=before["context"]
    fingerprint=hashlib.sha256(json.dumps([c[:3],curve],sort_keys=True,separators=(",",":")).encode()).hexdigest()[:20]
    key=f"{c[2]}/{c[5]}/{fingerprint}/{band(abs(deg))}/"+("right" if deg>0 else "left")
    return dict(before=before,demand=deg,hold=hold,key=key,baseline=dict(curve),started=time.monotonic())
def measurement(token,after,now):
    if not token or not after:return None,"missing reliable compass"
    b=token["before"];a=after;deg=token["demand"]
    if a.get("thread")!=b.get("thread") or a["context"]!=b["context"] or a["z"]!=b["z"]:return None,"context changed"
    if not token["started"]<a["at"]<=now or now-a["at"]>2.5:return None,"stale observation"
    if abs(a["radius"]-b["radius"])>max(.04,b["radius"]*.12):return None,"radial geometry changed"
    d=angle_diff(b["roll"],a["roll"])
    if d*deg<=0 or not 4<=abs(d)<=170:return None,"ambiguous or wrong-direction rotation"
    ratio=abs(d/deg)
    if not .5<=ratio<=2.:return None,"implausible displacement"
    return dict(time=time.time(),demand=deg,requested_hold=token["hold"],before=b["roll"],after=a["roll"],actual=d,
                confidence=min(a["confidence"],b["confidence"]),radius_before=b["radius"],radius_after=a["radius"],ratio=ratio),""
def metrics(entry):
    tr=entry["train"];va=entry["validation"]
    factor=entry.get("factor")
    result=dict(train=len(tr),validation=len(va),factor=factor,eligible=False)
    if not va or factor is None:return result
    old=[abs(abs(x["demand"])-abs(x["actual"])) for x in va]
    new=[abs(abs(x["demand"])*factor-abs(x["actual"])) for x in va]
    b,n=mean(old),mean(new);improvement=(b-n)/b if b>0 else 0.
    result.update(baseline_mae=round(b,3),shadow_mae=round(n,3),improvement=round(improvement*100,2),
                  baseline_large=sum(x>8 for x in old),shadow_large=sum(x>8 for x in new),
                  eligible=len(tr)>=TRAIN and len(va)>=VALIDATE and b>0 and improvement>=.15 and sum(x>8 for x in new)<=sum(x>8 for x in old))
    return result

class RollShadow:
    def __init__(self,path=FILE):
        self.path=Path(path);self.lock=RLock()
        self.data=dict(schema=1,mode="shadow-only",accepted=0,rejected=0,reasons={},profiles={})
        try:
            if self.path.stat().st_size>8*1024**2:raise ValueError("size")
            saved=json.loads(self.path.read_text(encoding="utf-8"))
            if saved.get("schema")!=1 or not isinstance(saved.get("profiles"),dict) or len(saved["profiles"])>MAX_PROFILES:raise ValueError("schema")
            for key,entry in saved["profiles"].items():
                if not isinstance(key,str) or len(key)>200:raise ValueError("key")
                for name,limit in (("train",TRAIN),("validation",MAX_VALID)):
                    rows=entry[name]
                    if not isinstance(rows,list) or len(rows)>limit or any(not all(finite(x.get(k)) for k in ("demand","actual","ratio","requested_hold")) for x in rows):raise ValueError("samples")
                if entry.get("factor") is not None and (not finite(entry["factor"]) or not .5<=entry["factor"]<=2.):raise ValueError("factor")
                entry["metrics"]=metrics(entry)
            self.data=saved
        except (OSError,ValueError,TypeError,KeyError,AttributeError):pass
        self.summary=self.summarize()
    def summarize(self):
        rows=[x.get("metrics",{}) for x in self.data["profiles"].values()]
        return dict(accepted=self.data.get("accepted",0),rejected=self.data.get("rejected",0),
                    training=sum(x.get("train",0) for x in rows),validation=sum(x.get("validation",0) for x in rows),
                    profiles=len(rows),eligible=sum(bool(x.get("eligible")) for x in rows))
    def record(self,token,after,now,writer):
        sample,reason=measurement(token,after,now)
        with self.lock:
            if sample is None:
                self.data["rejected"]+=1
                reasons=self.data["reasons"];reasons[reason]=reasons.get(reason,0)+1
            else:
                profiles=self.data["profiles"];key=token["key"]
                if key not in profiles and len(profiles)>=MAX_PROFILES:return
                entry=profiles.setdefault(key,dict(baseline=token["baseline"],train=[],validation=[],factor=None))
                if len(entry["train"])<TRAIN:
                    entry["train"].append(sample)
                    if len(entry["train"])==TRAIN:entry["factor"]=median(x["ratio"] for x in entry["train"])
                else:
                    entry["validation"].append(sample);del entry["validation"][:-MAX_VALID]
                self.data["accepted"]+=1;entry["metrics"]=metrics(entry)
            self.summary=self.summarize()
            if writer:writer.submit(self.path,self.data)
def finish(ap,token):
    if token is None:return
    observer=getattr(ap,"roll_shadow",None)
    if observer is None:return
    after=getattr(ap,"_afc_roll_frame",None) if safe_context(ap) and context(ap)==token["before"]["context"] else None
    observer.record(token,after,time.monotonic(),ap.afc.writer)
