"""One-shot live test latch. Never persists across sessions or changes game flags."""
import threading
import time

class FaultTest:
    def __init__(self):
        self.lock=threading.Lock();self.deadline=None;self.state='Inactive'
    def arm(self,now=None):
        with self.lock:
            self.deadline=(time.monotonic() if now is None else now)+300
            self.state='Armed: waiting for safe post-star alignment'
    def cancel(self):
        with self.lock:
            self.deadline=None;self.state='Inactive'
    def pending(self,now=None):
        with self.lock:
            if self.deadline is not None and (time.monotonic() if now is None else now)>=self.deadline:
                self.deadline=None;self.state='Expired without safe injection'
            return self.deadline is not None
    def consume(self,now=None):
        with self.lock:
            if self.deadline is None:return False
            if (time.monotonic() if now is None else now)>=self.deadline:
                self.deadline=None;self.state='Expired without safe injection';return False
            self.deadline=None;self.state='Injected one capture failure';return True

def simulate_recovery(kind,limit=3):
    """Actual recovery controller with synthetic flight callbacks; no real AP or inputs."""
    from types import SimpleNamespace
    from EDAPAFC import AutoRecovery
    from EDAPCapture import CaptureUnavailable,UnsafeRecovery
    from EDAPEarlyFSD import RecoveryTimeout
    if kind=='alignment':
        from EDAPPerformance import PerformanceControl
        logs=[];fake=SimpleNamespace(ap=SimpleNamespace(fsd_assist_enabled=True),log=logs.append)
        p=PerformanceControl(fake);p.mode='Adaptive';p.fallback_enabled=True;p.clear_fallback();p.start_route()
        for _ in range(p.fallback_failures):p.alignment_failed()
        return {'state':p.effective_mode()}, {'fallbacks':p.fallback_count}, logs
    if kind not in ('capture','persistent','timeout'):raise ValueError('Unknown test')
    counts={};logs=[]
    def add(k):counts[k]=counts.get(k,0)+1
    fake=SimpleNamespace(options={'auto_recovery_limit':limit},stats=SimpleNamespace(add=add),log=logs.append)
    r=AutoRecovery(fake);n=0
    def fly():
        nonlocal n
        n+=1
        if kind=='persistent' or n==1:
            if kind=='timeout':raise RecoveryTimeout('SIMULATED timeout after confirmed idle')
            raise CaptureUnavailable('SIMULATED capture loss')
        r.arrived();return True
    try:r.run(fly,lambda:None,lambda:True)
    except UnsafeRecovery:pass
    return r.snapshot(),counts,logs
