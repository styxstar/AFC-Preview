"""Central optional diagnostics mirror, preserving AFC 0.1.x file formats."""
from AFC2Registry import slot_title
import functools,os,threading,time,uuid
from pathlib import Path
from EDAPProgramSettings import source_files,copy_snapshot,host_name,load_json,save_json,is_within,regular_file
from AFC2Registry import ids as module_ids

class CentralLogs:
    def __init__(self,root,start=True):
        self.root=Path(root).resolve()
        self.path=self.root/"afc2-log-settings.json"
        prefs=load_json(self.path)
        self.id=prefs.get("id") or uuid.uuid4().hex
        self.base=prefs.get("base","")
        self.host=host_name()
        self.lock=threading.RLock();self.stop=threading.Event();self.sent={}
        self.status="Local logs retained"
        if start:threading.Thread(target=self.run,daemon=True,name="AFC2-CentralLogs").start()
    def target(self,base=None):
        value=self.base if base is None else base
        p=Path(os.path.expandvars(value)).expanduser()
        p=(p if p.is_absolute() else self.root/p).resolve()
        if p.name.casefold()==self.host.casefold():p=p.parent
        return p/self.host/"AFC-2.0"
    def configure(self,value):
        value=value.strip().strip('"')
        if value:
            resolved=self.target(value).resolve()
            if resolved==self.root or is_within(resolved,self.root) or is_within(self.root,resolved):raise ValueError("Destination overlaps installation; use local logs or an external folder")
        with self.lock:
            self.base=value;self.sent={}
            save_json(self.path,{"id":self.id,"base":value})
        self.status="Destination saved; background check pending" if value else "Local logs retained"
        return str(self.target(value)) if value else "Local only"
    def cycle(self):
        with self.lock:base=self.base
        if not base:self.status="Local logs retained (all modules)";return
        target=self.target(base)
        resolved=target.resolve()
        if resolved==self.root or is_within(resolved,self.root) or is_within(self.root,resolved):
            raise ValueError("Destination overlaps installation")
        target.mkdir(parents=True,exist_ok=True)
        marker=target/".afc2-log-owner.json"
        if marker.exists():
            if load_json(marker).get("id")!=self.id:raise ValueError("Log destination belongs to another AFC 2.0 installation")
        else:
            if any(target.iterdir()):raise ValueError("Existing unclaimed AFC 2.0 log destination")
            import json
            with marker.open("x",encoding="utf-8") as file:json.dump({"id":self.id,"host":self.host},file)
        pairs=[]
        for slot in module_ids(self.root):
            src=self.root/"flight-computers"/slot
            if src.is_dir():
                pairs.extend((p,Path(slot_title(slot))/rel) for p,rel,_ in source_files(src))
        for name in ("supervisor.log","handover.log","data-bus.log","AFC2-install.log","AFC2-runtime-repair.log"):
            p=self.root/name
            if regular_file(p):pairs.append((p,Path(name)))
        errors=[]
        for src,rel in pairs:
            if self.stop.is_set():break
            with self.lock:
                if self.base!=base:break
            try:
                st=src.stat();sig=(st.st_size,st.st_mtime_ns)
                key=(str(target),str(rel))
                dest=target/rel
                if not is_within(dest.resolve(),resolved):raise ValueError("Log path escapes destination")
                if self.sent.get(key)==sig:continue
                if copy_snapshot(src,dest,sig):self.sent[key]=sig
                elif len(errors)<3:errors.append(str(rel)+": changed during copy; will retry")
            except (OSError,ValueError) as exc:
                if len(errors)<3:errors.append(str(exc))
        self.status=("Local logs safe; retry: "+"; ".join(errors)) if errors else "Synchronized: "+str(target)
    def run(self):
        while not self.stop.is_set():
            try:self.cycle()
            except Exception as exc:self.status="Local logs safe; destination unavailable: "+str(exc)[:180]
            self.stop.wait(10)
    def close(self):self.stop.set()

class ResourceWatch:
    """Optional sampler. Observes the supervisor, never polled by a worker.

    At most one outstanding item. No process enumeration, file access, broker
    RPC or waits on the GUI/flight path. All rates use measured intervals.
    """
    def __init__(self,writer,interval=10.):
        import queue
        self.writer=writer
        self.interval=interval
        self.next=0.
        self.jobs=queue.Queue(1)
        self.closed=threading.Event()
        self.previous={}
        self.previous_io={}
        self.started=False
        self.thread=None
        self.errors=0

    def observe(self,s):
        now=time.monotonic()
        if now<self.next or self.closed.is_set():return
        self.next=now+self.interval
        try:
            if self.thread is None:
                t=threading.Thread(target=self._serve,daemon=True,name="AFC2-Statistics")
                t.start()
                self.thread=t
            gate=getattr(s.broker,"gate",None)
            owner=getattr(gate,"owner",None)
            slots={slot:(w["proc"].pid,w["state"],bool(owner and owner==w.get("token")))
                   for slot,w in tuple(s.workers.items())}
            if not self.jobs.full():self.jobs.put_nowait((slots,s.bus))
        except Exception:
            self.errors+=1

    def close(self):
        self.closed.set()
        try:self.jobs.put_nowait(None)
        except Exception:pass
        if self.thread:self.thread.join(timeout=.5)

    def _serve(self):
        import json
        while not self.closed.is_set():
            item=self.jobs.get()
            if item is None or self.closed.is_set():break
            try:
                row=self.sample(*item)
                if not self.closed.is_set():
                    self.writer("RESOURCES "+json.dumps(row,separators=(",",":"),allow_nan=False))
            except Exception as exc:
                self.errors+=1
                if self.errors==1:
                    try:self.writer("RESOURCES unavailable "+type(exc).__name__)
                    except Exception:pass

    @staticmethod
    def _bus(bus):
        import json
        if bus is None:return {},{}
        if not bus.lock.acquire(False):return None,{}
        try:
            totals=dict(bus.totals)
            sources={}
            for peer in bus.peers.values():
                slot=peer["slot"]
                keys=(("vss-status.json",) if slot=="VSS" else
                      ("ready.json","srs-quiesced.json","vss-quiesced.json"))
                # During a handover the original FC stops publishing readiness.
                # Select its newest heartbeat by bus revision, never by clock.
                topics=peer["topics"]
                sources[slot]=max((topics[k] for k in keys if k in topics),
                                  default=None,key=lambda pair:pair[0])
        finally:bus.lock.release()
        metrics={}
        for slot,raw in sources.items():
            if not raw or len(raw[1])>262144:continue
            try:
                data=json.loads(raw[1])
                counters=data["performance"]
                raw_counts={k:v for k,v in counters.items() if k in (
                    "received","copied","skipped","analyzed","wake_ms","ocr_pending",
                    "ocr_completed","ocr_processes","ocr_reused","ocr_seconds","stream_only")
                    and isinstance(v,(float,int)) and abs(v)<1e16}
                # Generation/session used for local resets only, not for export.
                metrics[slot]=(counters.get("generation",counters.get("session")),float(data["at"]),raw_counts)
            except (KeyError,AttributeError,TypeError,ValueError,OverflowError):continue
        return totals,metrics

    def _counters(self,now,slots,bus):
        totals,streams=self._bus(bus)
        rates={}
        rows={}
        current={}
        for slot,(generation,at,values) in streams.items():
            if slot not in slots:continue
            ident=(slot,slots[slot][0],generation)
            if not isinstance(generation,(str,int)):continue
            prev=self.previous_io.get(ident)
            row={**values,"sample_age_s":round(time.time()-at,3)}
            if prev and at>prev[0]:
                for k in ("received","copied","skipped","analyzed","ocr_completed","ocr_processes","ocr_reused"):
                    if k in values and k in prev[1] and values[k]>=prev[1][k]:
                        row[k+"_hz"]=round((values[k]-prev[1][k])/(at-prev[0]),3)
            current[ident]=(at,values)
            rows[slot]=row
        if totals is not None:
            prev=self.previous_io.get("bus")
            if prev and now>prev[0]:
                for k,val in totals.items():
                    if val>=prev[1].get(k,0):
                        rates[k]=round((val-prev[1].get(k,0))/(now-prev[0]),3)
            current["bus"]=(now,totals)
        self.previous_io=current
        return dict(total=totals,per_second=rates),rows

    @staticmethod
    @functools.lru_cache(maxsize=1)
    def _snapshot_api():
        # Resolve lazily on the sampler only. One Windows process snapshot
        # supplies parent IDs and the game image name without opening every
        # unrelated process on a busy desktop. See tlhelp32.h, PROCESSENTRY32W.
        import ctypes as c
        from ctypes import wintypes as w
        class Entry(c.Structure):
            _fields_=[("size",w.DWORD),("unused",w.DWORD),("pid",w.DWORD),
                      ("heap",c.c_size_t),("module",w.DWORD),("threads",w.DWORD),
                      ("parent",w.DWORD),("priority",w.LONG),("flags",w.DWORD),
                      ("image",w.WCHAR*260)]
        api=c.WinDLL("kernel32",use_last_error=True)
        take=api.CreateToolhelp32Snapshot
        take.argtypes=(w.DWORD,w.DWORD)
        take.restype=w.HANDLE
        first,nxt=api.Process32FirstW,api.Process32NextW
        for proc in (first,nxt):
            proc.argtypes=(w.HANDLE,c.POINTER(Entry))
            proc.restype=w.BOOL
        close=api.CloseHandle
        close.argtypes=(w.HANDLE,)
        close.restype=w.BOOL

        def read():
            rows=[]
            handle=take(2,0)  # TH32CS_SNAPPROCESS
            if handle in (None,w.HANDLE(-1).value):raise c.WinError(c.get_last_error())
            try:
                entry=Entry()
                entry.size=c.sizeof(entry)
                ok=first(handle,c.byref(entry))
                while ok:
                    # Use cntThreads from this same snapshot. On Windows,
                    # requesting a thread count per PID repeats a costly lookup.
                    rows.append((entry.pid,entry.parent,entry.image.casefold()=="elitedangerous64.exe",
                                 entry.threads))
                    ok=nxt(handle,c.byref(entry))
                if c.get_last_error()!=18:raise c.WinError(c.get_last_error())  # ERROR_NO_MORE_FILES
            finally:close(handle)
            return rows
        return read

    @staticmethod
    def _process_tree(ps):
        if os.name=="nt":return ResourceWatch._snapshot_api()()
        return [(p.pid,p.info.get("ppid"),(p.info.get("name") or "").casefold()=="elitedangerous64.exe",None)
                for p in ps.process_iter(["name","ppid"])]

    @staticmethod
    def _roots(ps,slots,thread_counts=None):
        # Include interpreter launchers and their descendants, once each.
        # Only identify the game by its running image name. No paths or CLI.
        roots={r[0]:slot for slot,r in slots.items()}
        roots[os.getpid()]="Supervisor"
        children={}
        for pid,parent,elite,threads in ResourceWatch._process_tree(ps):
            if thread_counts is not None and threads is not None:thread_counts[pid]=threads
            if elite:roots.setdefault(pid,"Elite")
            children.setdefault(parent,[]).append(pid)
        for pid,slot in list(roots.items()):
            if slot in ("Elite","Supervisor"):continue
            pending=[pid]
            while pending:
                for child in children.get(pending.pop(),()):
                    if child not in roots:
                        roots[child]=slot
                        pending.append(child)
        return roots

    def sample(self,slots,bus):
        import psutil as ps
        started=time.perf_counter()
        t=time.monotonic()
        cpu=ps.cpu_percent(interval=None)
        logical=ps.cpu_count() or 1
        data={"logical":logical,"system_pct":cpu if self.started else None,"errors":self.errors}
        self.started=True
        data["bus"],data["streams"]=self._counters(t,slots,bus)
        data["roles"]={k:dict(state=v[1],authorized=v[2]) for k,v in slots.items()}
        processes=[]
        current={}
        thread_counts={}
        for pid,slot in self._roots(ps,slots,thread_counts).items():
            try:
                proc=ps.Process(pid)
                with proc.oneshot():
                    ident=(pid,proc.create_time(),slot)
                    times=proc.cpu_times()
                    stamp=time.monotonic()
                    seconds=times.user+times.system
                    info=proc.memory_info()
                    row=dict(pid=pid,slot=slot,rss_mib=round(info.rss/1048576,2),
                             threads=thread_counts.get(pid) if os.name=="nt" else proc.num_threads(),
                             handles=proc.num_handles() if hasattr(proc,"num_handles") else None)
                    if hasattr(info,"private"):row["private_mib"]=round(info.private/1048576,2)
                    previous=self.previous.get(ident)
                    if previous and stamp>previous[0] and seconds>=previous[1]:
                        core=100*(seconds-previous[1])/(stamp-previous[0])
                        row.update(core_pct=round(core,2),machine_pct=round(core/logical,3))
                    current[ident]=(stamp,seconds)
                    processes.append(row)
            except (ps.Error,OSError):pass
        self.previous=current
        data["processes"]=processes
        data["sample_ms"]=round((time.perf_counter()-started)*1000,3)
        return data
