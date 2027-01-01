"""Passive AFC star-reference pilot. Never sends keys or changes FSD gates."""
import json
import logging
import math
import threading
import time
from pathlib import Path
from statistics import median
import numpy as np
import cv2

LOG = logging.getLogger(__name__)
MAX_ROWS = 2000
MAX_IMAGES = 128

def features(image):
    # BGRA from WGC; central crop is a proxy, not a validated star mask.
    h, w = image.shape[:2]
    crop = image[h//4:3*h//4, w//4:3*w//4, :3]
    if not crop.size:
        raise ValueError("empty image")
    gray = cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY)
    hist = np.bincount(gray.ravel(), minlength=256)
    # Relative central/outer contrast; not a physically calibrated star segmentation.
    outer=image[:,:,:3]
    background=np.concatenate((outer[:h//4].reshape(-1,3),outer[3*h//4:].reshape(-1,3),
                               outer[h//4:3*h//4,:w//4].reshape(-1,3),
                               outer[h//4:3*h//4,3*w//4:].reshape(-1,3)))
    bg=cv2.cvtColor(background.reshape(-1,1,3),cv2.COLOR_BGR2GRAY)
    mask=(gray>=125).astype(np.uint8)
    n,_,stats,_=cv2.connectedComponentsWithStats(mask,connectivity=8)
    area=max(stats[1:,cv2.CC_STAT_AREA],default=0) if n>1 else 0
    return dict(hist=hist.tolist(), rgb=[float(np.median(crop[:,:,i])) for i in (2,1,0)],
                p90=float(np.percentile(gray,90)),background_p90=float(np.percentile(bg,90)),
                bright125=float(100*np.count_nonzero(gray>=125)/gray.size),
                connected_bright_area=float(100*area/(h*w)))

def physical_vector(meta):
    scan=meta.get("scan") or {}
    try:
        t=float(scan["SurfaceTemperature"]);r=float(scan["Radius"])
        if not (math.isfinite(t) and math.isfinite(r) and t>0 and r>0):return None
        return [math.log(t/5772.),math.log(r/6.957e8)]
    except (ValueError,TypeError,KeyError,OverflowError):
        return None

def regression(x,y,point):
    mean=x.mean(axis=0)
    scale=np.maximum(x.std(axis=0),1e-6)
    design=np.column_stack((np.ones(len(x)),(x-mean)/scale))
    ridge=np.diag([0.,2.,2.])
    beta=np.linalg.solve(design.T@design+ridge,design.T@y)
    return np.column_stack((np.ones(len(point)),(point-mean)/scale))@beta

def prediction(rows, meta):
    # Distinct systems, matching rendering context, no training on the test star.
    by_system = {}
    for row in rows:
        if all(row.get(k)==meta.get(k) for k in ("star_class","ship","shape","fov")) and row.get("system") != meta.get("system"):
            if row.get("system") and isinstance(row.get("p90"),(float,int)) and math.isfinite(row["p90"]):
                by_system[row["system"]] = row
    values = [r["p90"] for r in by_system.values()]
    if len(values)<5:
        return dict(n=len(values),p90=None,mad=None,method="insufficient")
    m=median(values)
    result=dict(n=len(values),p90=float(m),mad=float(median(abs(x-m) for x in values)),method="class_median")
    # Small pilot samples support a class median only. Physical features are
    # additional predictors, not a claimed photometric transfer function.
    pairs=[(physical_vector(r),r["p90"]) for r in by_system.values()]
    pairs=[(x,y) for x,y in pairs if x is not None]
    point=physical_vector(meta)
    if point is not None and len(pairs)>=15:
        try:
            x=np.asarray([v for v,_ in pairs]);y=np.asarray([v for _,v in pairs])
            if not np.all((np.asarray(point)>=x.min(axis=0))&(np.asarray(point)<=x.max(axis=0))):
                return result
            # Deterministic leave-one-group-out folds (unique systems already).
            errors=[];baseline=[]
            for k in range(5):
                test=np.arange(len(x))%5==k
                train=~test
                fit=np.clip(regression(x[train],y[train],x[test]),0,255)
                errors.extend(abs(y[test]-fit).tolist())
                baseline.extend(abs(y[test]-np.median(y[train])).tolist())
            mae=float(np.mean(errors));base=float(np.mean(baseline))
            result.update(validation_mae=mae,baseline_mae=base,physical_n=len(x))
            if mae+1<base:
                result.update(p90=float(np.clip(regression(x,y,np.asarray([point]))[0],0,255)),method="validated_ridge")
        except (ValueError,np.linalg.LinAlgError,FloatingPointError):
            pass
    return result

class StarReference:
    def __init__(self, afc, root="configs/afc_star_reference"):
        self.afc=afc
        self.root=Path(root)
        self.lock=threading.Lock()
        self.pending=None
        self.worker=None
        self.last_key=None
        self.last="No reference yet"
        self.count=0
        self.dropped=0
        self.last_ms=None

    def snapshot(self):
        return dict(state=self.last,processed=self.count,dropped=self.dropped,ms=self.last_ms)

    def arm_arrival(self):
        try:
            if self.afc.options.get("star_reference",False):
                self.afc.ap.scr.capture_source.reference_start()
        except Exception:
            LOG.exception("AFC star reference arm skipped")

    def capture(self, ship):
        # Only existing immutable WGC memory. Never invoke capture/recovery here.
        try:
            if not self.afc.options.get("star_reference",False):
                return
            ap=self.afc.ap
            arrival=ship.get("afc_arrival_epoch")
            key=(ship.get("cur_star_system"),arrival)
            if not key[0] or arrival is None or not -1<=time.time()-arrival<=5 or key==self.last_key:
                return
            source=ap.scr.capture_source
            frames=source.reference_take()
            if not frames:return
            wall=time.time()
            mono=time.monotonic()
            frames=tuple(f for f in frames if wall-arrival-(mono-f[1])>=0)
            if not frames:return
            frame=frames[0]
            image=frame[2]
            meta=dict(system=key[0],arrival=arrival,star_class=ship.get("afc_current_star_class"),
                      ship=ship.get("type"),shape=list(image.shape),fov=getattr(ap,"ver_fov",None),
                      scan=dict(ship.get("afc_arrival_scan") or {}),
                      capture_offset_s=round(wall-arrival-(mono-frame[1]),3),
                      frame_count=len(frames),frame_offsets=[round(wall-arrival-(mono-f[1]),3) for f in frames])
            if not meta["star_class"] or meta["capture_offset_s"]<0:
                return
            with self.lock:
                if self.pending is not None:
                    self.dropped+=1
                self.pending=(meta,tuple(f[2] for f in frames))
                self.last_key=key
                self.last="Reference queued"
        except Exception:
            LOG.exception("AFC star reference capture skipped")

    def start_in_jump(self):
        try:
            if not self.afc.options.get("star_reference",False):
                return
            if self.worker and self.worker.is_alive():
                return
            with self.lock:
                if self.pending is None:
                    return
                job=self.pending
                self.pending=None
            self.worker=threading.Thread(target=self._process,args=(job,),daemon=True,name="AFC-star-reference")
            self.worker.start()
        except Exception:
            LOG.exception("AFC star reference worker skipped")

    def _in_jump(self):
        from EDAP_data import FlagsFsdJump
        ap=self.afc.ap
        d=ap.afc.early.status()
        return bool(self.afc.options.get("star_reference",False) and not ap.terminate and ap.fsd_assist_enabled and d and d["Flags"]&FlagsFsdJump)

    def _process(self, job):
        started=time.monotonic()
        completed=False
        try:
            # Low priority thread; no GPU model.
            try:
                import ctypes
                ctypes.windll.kernel32.SetThreadPriority(ctypes.windll.kernel32.GetCurrentThread(),-2)
            except (AttributeError,OSError):
                pass
            if not self._in_jump():
                return
            meta,images=job
            image=images[0]
            # Additional Scan events may have arrived after the reference capture.
            ship=dict(self.afc.ap.jn.ship)
            if ship.get("cur_star_system")==meta["system"] and ship.get("afc_arrival_epoch")==meta["arrival"]:
                meta["scan"]=dict(ship.get("afc_arrival_scan") or meta["scan"])
            series=[]
            for im in images:
                if not self._in_jump():return
                series.append(features(im))
            result=dict(series[0],exposure_p90=[f['p90'] for f in series],exposure_bright125=[f['bright125'] for f in series])
            if not self._in_jump():
                return
            self.root.mkdir(parents=True,exist_ok=True)
            path=self.root/"measurements.json"
            try:
                rows=json.loads(path.read_text(encoding="utf-8"))
                if not isinstance(rows,list): raise ValueError("invalid measurements")
            except FileNotFoundError:
                rows=[]
            estimate=prediction(rows,meta)
            row=dict(meta,**result,prediction=estimate,quality="unvalidated_central_crop")
            row["prediction_error"]=None if estimate["p90"] is None else result["p90"]-estimate["p90"]
            if not self._in_jump():
                return
            # Full screenshot kept locally; limit storage and no overwrite of learning files.
            jpgpath=self.root/("reference-%d.jpg"%int(meta["arrival"]*1000))
            ok,encoded=cv2.imencode(".jpg",image[:,:,:3],[cv2.IMWRITE_JPEG_QUALITY,88])
            if not self._in_jump():
                return
            if ok:
                jpgpath.write_bytes(encoded.tobytes())
                row["image"]=jpgpath.name
            from EDAPAFC import atomic_json
            atomic_json(path,(rows+[row])[-MAX_ROWS:])
            for old in sorted(self.root.glob("reference-*.jpg"))[:-MAX_IMAGES]:
                old.unlink(missing_ok=True)
            completed=True
            self.count+=1
            self.last="Observation only: %s; n=%d"%(meta["star_class"],estimate["n"])
        except Exception:
            LOG.exception("AFC star reference analysis failed")
            self.last="Analysis failed (flight unaffected)"
        finally:
            if not completed and self.afc.options.get("star_reference",False):
                # Preserve at most one job; newer arrival wins. Never build an unbounded queue.
                with self.lock:
                    if self.pending is None:
                        self.pending=job
            self.last_ms=round((time.monotonic()-started)*1000,1)
            LOG.info("AFC STAR REFERENCE: %s, %.1f ms",self.last,self.last_ms)
