"""Small SRS-only effective turn-rate adaptation; no new flight decisions."""
import hashlib
import json
import math
from pathlib import Path

def key_for(identity,profile,axis,speed,angle):
    # Separate physical ships and changed base calibrations; do not retain
    # commander name or ship ID in clear text in the local learning file.
    ship=hashlib.sha256(json.dumps([identity[:3],profile],sort_keys=True,separators=(",",":")).encode()).hexdigest()[:24]
    band="small" if abs(angle)<=10 else "medium" if abs(angle)<=30 else "large" if abs(angle)<=60 else "wide"
    return f"{identity[2]}:{ship}:normal:{speed}:{axis}:{band}"

def vector(off):
    try:
        if float(off.get("afc_conf",0))<.80:return None
        x,y,z=map(float,(off["x"],off["y"],off["z"]))
        if not all(map(math.isfinite,(x,y,z))) or z not in (-1.,1.) or x*x+y*y>1.01:return None
        return x,y,z*math.sqrt(max(0.,1.-x*x-y*y))
    except (AttributeError,KeyError,ValueError,TypeError):return None

def observed_rate(before,after,axis,angle,seconds):
    # Rotation about one ship axis preserves the perpendicular component.
    # Measure signed angular displacement in the rotation plane, including
    # rear-to-front crossing. Do not equate total target-error reduction with
    # ship rotation; reject ambiguous, weak or implausible observations.
    a,b=vector(before),vector(after)
    if a is None or b is None or axis not in ("pit","yaw") or not .15<=seconds<=2.2 or not angle:return None
    i,j=(1,0) if axis=="pit" else (0,1)
    if abs(a[j]-b[j])>.10:return None
    if min(math.hypot(a[i],a[2]),math.hypot(b[i],b[2]))<.45:return None
    first=math.degrees(math.atan2(a[i],a[2]));last=math.degrees(math.atan2(b[i],b[2]))
    change=((first-last+180)%360-180)*math.copysign(1.,angle)
    if not 4<=change<=110:return None
    rate=change/seconds
    return rate if 2<=rate<=180 else None

class AdaptiveRates:
    def __init__(self,path):
        self.path=Path(path);self.entries={};self.dirty=False
        try:
            if self.path.stat().st_size>1_000_000:return
            d=json.loads(self.path.read_text(encoding="utf-8"))
            if d.get("schema")!=1 or not isinstance(d.get("entries"),dict):return
            for k,v in d["entries"].items():
                if not isinstance(k,str) or len(k)>200 or not isinstance(v,dict):continue
                factor,n=v.get("factor"),v.get("samples")
                if type(n)==int and 1<=n<=10000 and type(factor) in (float,int) and math.isfinite(factor) and .5<=factor<=2.:
                    self.entries[k]=dict(factor=float(factor),samples=n)
        except (OSError,ValueError,TypeError,AttributeError):pass
    def rate(self,key,base):
        entry=self.entries.get(key,{})
        # At least three valid observations before learning can affect steering.
        if entry.get("samples",0)<3:return base
        return max(.1,min(360.,base*entry["factor"]))
    def observe(self,key,base,measured):
        if not math.isfinite(base) or base<=0 or measured is None or not math.isfinite(measured):return None
        ratio=measured/base
        if not .5<=ratio<=2.:return None
        old=self.entries.get(key,dict(factor=1.,samples=0))
        prior=old["factor"]
        # Gentle EMA; a single observation may move the estimate by at most 10%.
        change=max(-.10*prior,min(.10*prior,.20*(ratio-prior)))
        entry=dict(factor=round(max(.5,min(2.,prior+change)),6),samples=min(10000,old["samples"]+1))
        if len(self.entries)>=2000 and key not in self.entries:return None
        self.entries[key]=entry;self.dirty=True
        return dict(entry,measured=round(measured,3),base=round(base,3),effective=round(self.rate(key,base),3))
    def flush(self,atomic):
        if not self.dirty:return
        atomic(self.path,dict(schema=1,entries=self.entries))
        self.dirty=False
