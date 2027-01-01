"""Conservative adaptive workload controller. No additional detector jobs, no FSD gate changes."""
import json, math, os, platform, threading, time
from collections import deque
from pathlib import Path
from EDAPVersion import version

MODES=('Standard','Manual','Adaptive')
class PerformanceControl:
    def __init__(self,afc):
        self.afc=afc;self.path=Path('configs/afc_performance.json');self.lock=threading.RLock()
        self.mode='Adaptive';self.manual_hz=5.;self.manual_preview=2.5;self.manual_skip_ocr=True
        self.fallback_enabled=True;self.fallback_failures=2;self.fallback_jumps=3;self.fallback_active=False;self.fallback_locked=False;self.failure_count=0;self.recovery_jumps=0;self.fallback_count=0;self.leg_modes=set();self.leg_failures=0;self.leg_start_mode=None
        self.cap=5.;self.preview=2.5;self.stable=0;self.reason='Conservative start';self.last_tick=0.;self.last_start=0.;self.last_log=0.
        self.events={k:deque(maxlen=240) for k in ('pair','compass','target','ocr')};self.skipped_ocr=0;self.last_adjust=0.;self.last_save=0.;self.last_cpu=None;self.cpu_system=None;self.cpu_core=None;self.cpu_process=None;self.gui_lag=0.;self.last_gui=0.;self.last_gui_peak=0.
        self.hardware=f'{platform.node()}|{platform.machine()}|{platform.processor()}|{os.cpu_count()}'
        self.ps=None
        try:
            import psutil
            self.ps=psutil;self.process=psutil.Process();self.process.cpu_percent();psutil.cpu_percent(percpu=True)
        except (ImportError,OSError,RuntimeError):pass
        try:
            d=json.loads(self.path.read_text(encoding='utf-8'))
            if d.get('mode') in MODES:self.mode=d['mode']
            self.manual_hz=self.number(d.get('manual_hz'),5.,2.,10.)
            self.manual_preview=self.number(d.get('manual_preview'),2.5,1.,5.)
            self.manual_skip_ocr=d.get('manual_skip_ocr',True) is True
            self.fallback_enabled=d.get('fallback_enabled',True) is True
            self.fallback_failures=int(self.number(d.get('fallback_failures'),2,1,5))
            self.fallback_jumps=int(self.number(d.get('fallback_jumps'),3,1,10))
            if d.get('hardware')==self.hardware:
                self.cap=self.number(d.get('stable_cap'),5.,2.,10.);self.preview=self.number(d.get('stable_preview'),2.5,1.,5.)
        except (OSError,ValueError,TypeError,AttributeError):pass
    @staticmethod
    def number(v,default,lo,hi):
        return max(lo,min(hi,float(v))) if type(v) in (int,float) and math.isfinite(v) else default
    def save(self):
        from EDAPAFC import atomic_json
        d=dict(mode=self.mode,manual_hz=self.manual_hz,manual_preview=self.manual_preview,manual_skip_ocr=self.manual_skip_ocr,hardware=self.hardware,stable_cap=self.cap,stable_preview=self.preview,fallback_enabled=self.fallback_enabled,fallback_failures=self.fallback_failures,fallback_jumps=self.fallback_jumps)
        try:(self.afc.writer.submit if self.afc.writer else atomic_json)(self.path,d);self.last_save=time.monotonic()
        except (OSError,ValueError) as e:self.afc.log('APC save failed: '+str(e))
    def configure(self,mode=None,hz=None,preview=None,skip=None,fallback=None,failures=None,jumps=None):
        with self.lock:
            if mode in MODES:
                self.mode=mode;self.clear_fallback();self.leg_modes.add(self.effective_mode())
            if fallback is not None:
                self.fallback_enabled=bool(fallback)
                if not self.fallback_enabled:self.clear_fallback()
            if failures is not None:self.fallback_failures=int(self.number(failures,self.fallback_failures,1,5))
            if jumps is not None:self.fallback_jumps=int(self.number(jumps,self.fallback_jumps,1,10))
            if hz is not None:self.manual_hz=self.number(hz,self.manual_hz,2.,10.)
            if preview is not None:self.manual_preview=self.number(preview,self.manual_preview,1.,5.)
            if skip is not None:self.manual_skip_ocr=bool(skip)
            self.stable=0;self.reason='Mode: '+self.mode;self.save()
    def reset(self):
        with self.lock:
            self.cap=5.;self.preview=2.5;self.manual_hz=5.;self.manual_preview=2.5;self.manual_skip_ocr=True;self.stable=0;self.reason='Profile reset';self.save()
    def clear_fallback(self):
        self.fallback_active=False;self.fallback_locked=False;self.failure_count=0;self.recovery_jumps=0;self.fallback_count=0
    def effective_mode(self):
        return 'Standard' if self.mode=='Adaptive' and self.fallback_active else self.mode
    def alignment_failed(self):
        if not getattr(self.afc.ap,'fsd_assist_enabled',False):return
        with self.lock:
            self.leg_failures+=1
            if self.mode!='Adaptive' or not self.fallback_enabled or self.fallback_active:return
            self.failure_count+=1
            if self.failure_count>=self.fallback_failures:
                self.fallback_count+=1;self.fallback_active=True;self.fallback_locked=self.fallback_count>=2;self.recovery_jumps=0
                self.leg_modes.add('Standard');self.afc.log(f'APC fallback: Standard after {self.failure_count} failed alignments; locked={self.fallback_locked}; count={self.fallback_count}')
    def start_route(self):
        with self.lock:
            self.failure_count=0;self.recovery_jumps=0;self.leg_modes={self.effective_mode()};self.leg_failures=0;self.leg_start_mode=self.effective_mode()
    def confirmed_arrival(self,ship,stats):
        with self.lock:
            self.leg_modes.add(self.effective_mode())
            stamp=ship.get('afc_arrival_epoch');record=next((x for x in reversed(stats.history) if x.get('time')==stamp and x.get('system')==ship.get('cur_star_system')),None)
            sample=dict(event='arrival',timestamp=stamp,version=version(),mode=self.mode,effective_modes=sorted(self.leg_modes),alignment_failures=self.leg_failures,fallback_count=self.fallback_count,interval_seconds=record.get('seconds') if record else None,refuel_seconds=record.get('refuel_seconds') if record else None,watchdog=record.get('watchdog') if record else None,ship=ship.get('type'),pair_cap=self.pair_hz(),preview_hz=self.preview_hz(),cpu=self.cpu_system)
            self.afc.log('APC LEG '+json.dumps(sample,separators=(',',':')))
            self.failure_count=0
            if self.fallback_active and not self.fallback_locked:
                self.recovery_jumps=self.recovery_jumps+1 if not self.leg_failures and not (record and record.get('watchdog')) and not getattr(self.afc.auto_recovery,'failsafe',False) else 0
                if self.recovery_jumps>=self.fallback_jumps:
                    self.fallback_active=False;self.recovery_jumps=0;self.stable=0;self.cap=max(5.,self.cap);self.afc.log('APC fallback: confirmed stable jumps; returning to Adaptive')
            self.leg_modes={self.effective_mode()};self.leg_failures=0;self.leg_start_mode=self.effective_mode()
    def preview_hz(self, enabled=None):
        if enabled is None:enabled=self.afc.options.get('preview_enabled',True)
        if not enabled:return 0.
        if getattr(getattr(self.afc,'auto_recovery',None),'failsafe',False):return 1.
        configured=float(self.afc.options.get('preview_fps',2.5))
        if self.effective_mode()=='Standard':return configured
        return min(configured,self.manual_preview if self.mode=='Manual' else self.preview)
    def pair_hz(self):return 2. if getattr(getattr(self.afc,'auto_recovery',None),'failsafe',False) else None if self.effective_mode()=='Standard' else self.manual_hz if self.mode=='Manual' else self.cap
    def before_pair(self,critical=False):
        # Demand-driven. Never reuse a detection or delay an owned charge/recovery.
        now=time.monotonic();hz=self.pair_hz()
        if hz and not critical:
            wait=min(.5,max(0.,1/hz-(now-self.last_start)))
            if wait:time.sleep(wait)
        self.last_start=time.monotonic();return self.last_start
    def record(self,kind,start):
        now=time.monotonic()
        with self.lock:self.events[kind].append((now,max(0.,now-start)*1000))
    def skip_route_ocr(self):
        # In 0.1.11 sc_disengage_ocr returns False and cannot send J with FSD Assist on.
        # The SCO status/heat/fuel monitor still runs every second. SC Assist is unaffected.
        skip=bool(getattr(self.afc.ap,'fsd_assist_enabled',False) and (getattr(getattr(self.afc,'auto_recovery',None),'failsafe',False) or self.effective_mode()=='Adaptive' or self.mode=='Manual' and self.manual_skip_ocr))
        if skip:self.skipped_ocr+=1
        return skip
    def gui_beat(self):
        now=time.monotonic()
        if self.last_gui:self.last_gui_peak=max(self.last_gui_peak,now-self.last_gui)
        self.last_gui=now
    def metrics(self,now):
        out={}
        for k,v in self.events.items():
            recent=[x for x in v if now-x[0]<=10]
            out[k]=dict(hz=len(recent)/10,ms=sum(x[1] for x in recent)/len(recent) if recent else None,count=len(recent))
        return out
    def cpu(self,now):
        if self.ps:
            try:
                cores=self.ps.cpu_percent(percpu=True);self.cpu_system=sum(cores)/len(cores) if cores else None;self.cpu_core=max(cores) if cores else None
                self.cpu_process=self.process.cpu_percent()/max(1,os.cpu_count() or 1);return
            except Exception:pass
        # Fallback still measures process CPU, normalized to whole machine.
        c=time.process_time();old=self.last_cpu;self.last_cpu=(now,c)
        if old and now>old[0]:self.cpu_process=max(0,100*(c-old[1])/(now-old[0])/max(1,os.cpu_count() or 1))
    def tune(self,metrics,load,gui_lag,active,now):
        if getattr(getattr(self.afc,'auto_recovery',None),'failsafe',False) or self.effective_mode()!='Adaptive' or not active or metrics['pair']['count']<3:return
        slow=gui_lag>.35 or (load is not None and load>=85)
        healthy=gui_lag<.18 and (load is None or load<65)
        old=(self.cap,self.preview)
        if slow:
            self.stable=0
            # Remove GUI work first; never slow required FSD/Watchdog checks.
            if self.preview>1:self.preview=1. if self.preview<=2.5 else 2.5
            else:self.cap=max(2.,self.cap-1)
            self.reason='High load / GUI delay: reduced optional work or ordinary pair cap'
        elif healthy:
            self.stable+=1
            if self.stable>=3:
                self.stable=0
                # Don't increase a cap the detector cannot reach. Recover preview only when pair throughput is not saturated.
                if metrics['pair']['ms'] is not None and metrics['pair']['ms']<1000/self.cap*.85:self.cap=min(10.,self.cap+1)
                elif self.preview<min(2.5,self.afc.options.get('preview_fps',2.5)):self.preview=min(2.5,self.preview+.5)
                self.reason='Stable load; bounded adjustment'
        else:self.stable=0;self.reason='Holding profile'
        if old!=(self.cap,self.preview):
            self.last_adjust=now;self.afc.log(f'APC adjusted: pair cap {old[0]:.1f}->{self.cap:.1f} Hz, preview {old[1]:.1f}->{self.preview:.1f} Hz; {self.reason}')
        # Save only after a sustained healthy period, not every transient load spike.
        if healthy and self.stable>=2 and now-self.last_adjust>=10 and now-self.last_save>=60:self.save()
    def tick(self):
        now=time.monotonic()
        if now-self.last_tick<5:return
        with self.lock:
            self.last_tick=now;self.cpu(now);self.gui_lag=self.last_gui_peak;self.last_gui_peak=0.
            m=self.metrics(now);active=bool(getattr(self.afc.ap,'fsd_assist_enabled',False));self.tune(m,self.cpu_system,self.gui_lag,active,now)
            if active and now-self.last_log>=30:
                self.last_log=now
                self.afc.log(f'APC {self.mode} (effective={self.effective_mode()}, fallback={self.fallback_count}, locked={self.fallback_locked}): pair={m["pair"]["hz"]:.1f} Hz/{m["pair"]["ms"]}ms; compass={m["compass"]["hz"]:.1f} Hz; target={m["target"]["hz"]:.1f} Hz; OCR={m["ocr"]["hz"]:.1f} Hz; skipped OCR={self.skipped_ocr}; system CPU={self.cpu_system}; max core={self.cpu_core}; process CPU={self.cpu_process}; GUI gap={self.gui_lag:.3f}s; pair cap={self.pair_hz()}; preview={self.preview_hz():.1f} Hz')
    def snapshot(self):
        with self.lock:
            return dict(mode=self.mode,effective_mode=self.effective_mode(),fallback_count=self.fallback_count,fallback_active=self.fallback_active,fallback_locked=self.fallback_locked,recovery_jumps=self.recovery_jumps,reason=self.reason,cap=self.pair_hz(),preview=self.preview_hz(),metrics=self.metrics(time.monotonic()),cpu_system=self.cpu_system,cpu_core=self.cpu_core,cpu_process=self.cpu_process,gui_lag=self.gui_lag,skipped_ocr=self.skipped_ocr)
