"""Non-Tk health sampling and coalesced persistence. No automatic restart or key injection."""
import copy, logging, queue, threading, time
from pathlib import Path

class GuiMailbox:
    def __init__(self):
        self.owner=threading.get_ident(); self.messages=queue.SimpleQueue()
    def post(self, msg, body):
        if threading.get_ident()==self.owner:return False
        self.messages.put((msg,body));return True
    def drain(self, dispatch, limit=150):
        for _ in range(limit):
            try: msg,body=self.messages.get_nowait()
            except queue.Empty:break
            dispatch(msg,body)

class DeferredJSON:
    """One writer; submit immutable snapshots, never wait for I/O under model locks."""
    def __init__(self,write):
        self.write=write;self.cv=threading.Condition();self.pending={};self.busy=False;self.closed=False
        self.worker=threading.Thread(target=self.run,name='AFC-JSON-writer',daemon=True);self.worker.start()
    def submit(self,path,value):
        data=copy.deepcopy(value)
        with self.cv:
            if self.closed:return
            self.pending[Path(path)]=data;self.cv.notify()
    def run(self):
        while True:
            with self.cv:
                self.cv.wait_for(lambda:self.pending or self.closed)
                if not self.pending:return
                path,value=self.pending.popitem();self.busy=True
            try:self.write(path,value)
            except Exception:logging.getLogger(__name__).exception('AFC persistence failed: %s',path)
            finally:
                with self.cv:self.busy=False;self.cv.notify_all()
    def close(self,timeout=3):
        with self.cv:self.closed=True;self.cv.notify_all()
        self.worker.join(timeout);return not self.worker.is_alive()

class HealthMonitor:
    def __init__(self,afc,path='afc_threads.log',start=True):
        self.afc=afc;self.beats={};self.active={};self.report={};self.stop=threading.Event()
        self.last_dump=0.;self.bad=();self.waits={};self.file=None
        try:self.file=open(path,'a',encoding='utf-8',buffering=1)
        except (OSError,ValueError):logging.getLogger(__name__).exception('AFC health log unavailable')
        self.thread=None; self.last_memory=-1e9; self.process=None
        try:
            import psutil
            self.process=psutil.Process()
        except Exception:logging.getLogger(__name__).debug('Process measurements unavailable',exc_info=True)
        self.beat('GUI');self.beat('Flight stage')
        if start:
            self._write('=== AFC health session '+time.strftime('%Y-%m-%d %H:%M:%S')+' ===')
            try:
                monitor=threading.Thread(target=self.run,name='AFC-Health',daemon=True)
                monitor.start()
                self.thread=monitor
            except Exception:
                logging.getLogger(__name__).exception('Health worker could not start')

    def _write(self,line):
        # A full disk or unavailable diagnostic path cannot terminate an FC.
        try:
            if self.file is not None:
                self.file.write(line+'\n')
                return
        except (ValueError,OSError):pass
        logging.getLogger(__name__).warning('Health fallback: %s',line[:1800])

    def module_beat(self,service,binding,phase):
        # One immutable sample per service, written only by the actual wait loop.
        self.waits[service]=(binding,time.monotonic(),phase[:40] if isinstance(phase,str) else 'no fresh reply')

    def _wait(self):
        ap=self.afc.ap
        for service,token in (('VSS','vss_ticket'),('SRS','srs_token')):
            if getattr(ap,service.lower()+'_waiting',False):
                binding=getattr(ap,token,None)
                beat=self.waits.get(service)
                if binding and beat and beat[0]==binding:
                    return service,beat[1],beat[2]
        return None

    def beat(self,name):self.beats[name]=time.monotonic()
    def key(self,name):return (name,0 if name=='Overlay' else threading.get_ident())
    def begin(self,name):self.active[self.key(name)]=time.monotonic();self.beat(name)
    def end(self,name):self.active.pop(self.key(name),None);self.beat(name)
    def pending(self,name):
        # Snapshot first; independent producer threads may be writing their own key.
        return min((v for (n,_),v in self.active.copy().items() if n==name),default=None)
    def sample(self,now=None):
        now=time.monotonic() if now is None else now
        a=self.afc;e=a.early;ap=a.ap
        r={}
        def item(name,stamp,limit,expected=True):
            age=max(0,now-stamp) if stamp is not None else None
            r[name]=('STALE' if expected and age is not None and age>limit else 'Running' if expected and age is not None else 'Idle / unavailable',age)
        item('GUI',self.beats.get('GUI'),8)
        pending=self.pending('Recognition');item('Recognition',pending if pending is not None else self.beats.get('Recognition'),15,pending is not None)
        stage=getattr(ap,'ap_state','');limit=420 if stage=='Jump' else max(45,2*float(getattr(ap,'config',{}).get('FuelScoopTimeOut',60))+30) if 'refuel' in stage.lower() else 60 if stage=='Maneuvering' else 35
        if getattr(getattr(a,'star_recovery',None),'active',False):limit=180
        waiting=self._wait()
        item('Flight stage',self.beats.get('Flight stage'),limit,
             not waiting and bool(getattr(ap,'fsd_assist_enabled',False)))
        if waiting:
            service,stamp,phase=waiting
            item(service+' wait',stamp,35)
        pending=self.pending('Keys');item('Key output',pending if pending is not None else self.beats.get('Keys'),20,pending is not None)
        event=getattr(e,'watch_event',None);item('FSD Watchdog',self.beats.get('FSD Watchdog'),12,bool(event and not event.is_set() and not getattr(e,'lighthouse_active',False)))
        pending=self.pending('OCR / radar');item('OCR / radar',pending if pending is not None else self.beats.get('OCR / radar'),20,pending is not None)
        pending=self.pending('Overlay');item('Overlay',pending if pending is not None else self.beats.get('Overlay'),12,pending is not None)
        source=getattr(getattr(ap,'scr',None),'capture_source',None);session=getattr(source,'session',None)
        if session is not None:item('WGC',getattr(session,'last',None),5,True)
        else:
            pending=self.pending('Capture');item('MSS capture',pending if pending is not None else self.beats.get('Capture'),12,pending is not None)
        self.report=r;return r
    def memory_sample(self,now):
        if self.process is None or now-self.last_memory<10:return
        self.last_memory=now
        try:
            info=self.process.memory_info()
            mib=lambda x:round(x/1048576,1)
            fields={'rss_mib':mib(info.rss),'vms_mib':mib(info.vms),
                    'private_mib':mib(info.private) if hasattr(info,'private') else None,
                    'threads':self.process.num_threads()}
            if hasattr(self.process,'num_handles'):fields['handles']=self.process.num_handles()
            waiting=self._wait()
            if waiting:fields.update(service=waiting[0],phase=waiting[2])
            e=self.afc.early
            fields['lighthouse']=bool(getattr(e,'lighthouse_active',False))
            self._write(time.strftime('%Y-%m-%d %H:%M:%S')+' MEMORY '+repr(fields))
            self.afc.log('AFC MEMORY '+repr(fields))
        except Exception:
            logging.getLogger(__name__).exception('AFC memory sampling failed')

    def inspect_once(self,now=None):
        now=time.monotonic() if now is None else now
        r=self.sample(now)
        bad=tuple(k for k,(state,_) in r.items() if state=='STALE')
        if bad!=self.bad or (bad and now-self.last_dump>=60):
            # No asynchronous Python stack walks, even for an indefinitely
            # blocked worker. Worker-provided data only. Preserve transition,
            # heartbeat ages, last known handover and bounded thread inventory.
            waiting=self._wait()
            detail=dict(stage=str(getattr(self.afc.ap,'ap_state',''))[:96],
                        module=(waiting[0],waiting[2]) if waiting else None,
                        threads=[t.name[:60] for t in threading.enumerate()[:64]])
            self._write(time.strftime('%Y-%m-%d %H:%M:%S')+
                        (' STALL ' if bad else ' RECOVERED ')+repr(r)+' '+repr(detail))
            self.last_dump=now
        self.bad=bad
        self.memory_sample(now)

    def run(self):
        while not self.stop.wait(1):
            try:self.inspect_once()
            except Exception:logging.getLogger(__name__).exception('AFC health sampling failed')
    def text(self):return ' | '.join(f'{k}: {s}'+(f' ({age:.0f}s)' if s=='STALE' and age is not None else '') for k,(s,age) in self.report.items()) or 'Starting monitor'
    def close(self):
        self.stop.set()
        if self.thread:self.thread.join(2)
        if self.file and (not self.thread or not self.thread.is_alive()):
            try:self.file.close()
            except OSError:logging.getLogger(__name__).warning('Health log close failed')
