"""Local SRS latency helpers, without modifying original navigation."""
import threading,time
from pathlib import Path
from statistics import median

class JournalLocator:
    # Cache only directory discovery, never journal contents or Status.json.
    def __init__(self,original,current,clock=time.monotonic):
        self.original=original;self.current=current;self.clock=clock
        self.parent=Path(current).parent if current else None
        self.stamp=None;self.until=0.
    def __call__(self,path_logs=None):
        if path_logs is not None:return self.original(path_logs)
        now=self.clock()
        try:
            stamp=self.parent.stat().st_mtime_ns if self.parent else None
            if self.current and stamp==self.stamp and now<self.until and Path(self.current).is_file():
                return self.current
        except OSError:pass
        self.current=self.original()
        self.parent=Path(self.current).parent if self.current else None
        try:self.stamp=self.parent.stat().st_mtime_ns if self.parent else None
        except OSError:self.stamp=None
        self.until=now+.5
        return self.current

def comparable_matches(a,b):
    def relevant(items):
        return sorted([m for m in items or [] if m.match_pct>=.65],
            key=lambda m:(m.class_name,-m.match_pct,m.bounding_quad.left,m.bounding_quad.top))
    aa,bb=relevant(a),relevant(b)
    if len(aa)!=len(bb):return False
    for x,y in zip(aa,bb):
        if x.class_name!=y.class_name or abs(x.match_pct-y.match_pct)>.025:return False
        if any((x.match_pct>=t)!=(y.match_pct>=t) for t in (.70,.75,.80)):return False
        if any(abs(getattr(x.bounding_quad,k)-getattr(y.bounding_quad,k))>2
               for k in ("left","top","right","bottom")):return False
    return True

class ModelBackend:
    def __init__(self,cpu,factory,log):
        self.cpu=cpu;self.factory=factory;self.log=log
        self.gpu=None;self.device="cpu";self.checked=False
    def select(self,compass_model,target_model,compass,target,torch):
        if self.checked:return
        self.checked=True
        try:
            if not torch.cuda.is_available():
                self.log("model_backend",device="cpu",reason="CUDA unavailable in installed PyTorch");return
            free,_=torch.cuda.mem_get_info(0)
            if free<1024**3:
                self.log("model_backend",device="cpu",reason="less than 1 GiB CUDA memory free");return
            gpu=self.factory();times={"cpu":[],"cuda:0":[]};evidence=False
            for model,image in ((compass_model,compass),(target_model,target)):
                if image is None or not image.size:raise ValueError("No current calibration crop")
                reference=self.cpu.model_predict(model,image,"",device="cpu",half=False)
                gpu.model_predict(model,image,"",device="cuda:0",half=False)
                torch.cuda.synchronize(0)
                for _ in range(2):
                    start=time.perf_counter()
                    a=self.cpu.model_predict(model,image,"",device="cpu",half=False)
                    times["cpu"].append(time.perf_counter()-start)
                    start=time.perf_counter()
                    b=gpu.model_predict(model,image,"",device="cuda:0",half=False)
                    torch.cuda.synchronize(0)
                    times["cuda:0"].append(time.perf_counter()-start)
                    if not comparable_matches(reference,a) or not comparable_matches(a,b):
                        raise ValueError("CPU/CUDA detection comparison differs")
                    if model==compass_model and any(x.class_name=="compass" and x.match_pct>=.80 for x in a or []) and any(x.class_name in ("navpoint","navpoint-behind") and x.match_pct>=.75 for x in a or []):
                        evidence=True
            cpu_ms=median(times["cpu"])*1000;gpu_ms=median(times["cuda:0"])*1000
            if evidence and gpu_ms<.85*cpu_ms:
                self.gpu=gpu;self.device="cuda:0"
            self.log("model_backend",device=self.device,cpu_ms=round(cpu_ms,2),cuda_ms=round(gpu_ms,2),compass_evidence=evidence,reason="paired live-crop check")
        except Exception as exc:
            self.gpu=None;self.device="cpu"
            self.log("model_backend",device="cpu",reason=str(exc)[:200])
    def model_predict(self,model,image,class_name,**options):
        if self.device=="cpu":return self.cpu.model_predict(model,image,class_name,**options)
        try:
            return self.gpu.model_predict(model,image,class_name,**dict(options,device="cuda:0",half=False))
        except Exception as exc:
            self.gpu=None;self.device="cpu"
            self.log("model_backend_fallback",device="cpu",reason=str(exc)[:200])
            return None

class PulseRelease:
    # Independent deadline, release-only; join before another input.
    def __init__(self,seconds,release,clock=time.monotonic):
        self.release=release;self.clock=clock;self.lock=threading.Lock()
        self.released_at=None;self.ack_at=None;self.error=None
        self.timer=threading.Timer(max(0.,seconds),self.finish);self.timer.daemon=True
    def start(self):self.timer.start()
    def finish(self):
        with self.lock:
            if self.released_at is not None:return
            at=self.clock()
            try:
                self.release()
                self.released_at=at;self.ack_at=self.clock()
            except Exception as exc:self.error=exc
    def close(self):
        self.timer.cancel();self.timer.join()
        self.finish()
        if self.released_at is None:raise RuntimeError("Timed key release failed") from self.error
        return self.released_at,self.ack_at
