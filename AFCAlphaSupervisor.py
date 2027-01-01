"""AFC 2.0 Alpha 3: independent supervisor, cold A/B slots and idle handover."""
from AFC2Registry import slot_title
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import time
import zipfile
import uuid
from EDAPUpdater import validate
from AFCAlphaChild import windows_mutex
from AFC2Control import Broker,DataBus,atomic,read,discard,isolate,best_effort
from AFC2Logs import CentralLogs,ResourceWatch
from AFC2Config import Config
from AFC2Registry import ids as module_ids,unloaded_ids,save_ids,next_id,manifest as module_manifest,legacy as legacy_module,digest as module_digest,compatible as compatible_modules,validate_archive,NAV_TYPE,MANIFEST

VERSION="2.0.0-alpha.52"
SWITCH_TIMEOUT=900.0
BOOT_TIMEOUT=180.0
SHUTDOWN_GRACE=8.0
ROOT=Path(__file__).resolve().parent
MARKER="AFC_ALPHA_SLOT_PROTOCOL = 1"

def valid_stamp(value):
    import math
    return (type(value) is int and value.bit_length()<1024 or
            type(value) is float and math.isfinite(value))

def package_version(archive):
    archive=Path(archive)
    expected=archive.with_name(archive.name+".sha256").read_text(encoding="utf-8-sig").split()[0].lower()
    if not re.fullmatch(r"[a-f0-9]{64}",expected) or hashlib.sha256(archive.read_bytes()).hexdigest()!=expected:
        raise ValueError("SHA256 mismatch")
    with zipfile.ZipFile(archive) as z:
        info=z.getinfo("EDAPGui.py")
        if info.file_size>2_000_000:raise ValueError("Invalid GUI source size")
        gui=z.read(info).decode("utf-8")
    match=re.search(r'^EDAP_VERSION = "AFC (\d+\.\d+\.\d+) ',gui,re.M)
    if not match or MARKER not in gui:raise ValueError("Not an AFC 2.0 alpha-compatible slot package")
    return match.group(1)

def copy_configs(source,destination):
    # Snapshot only; never share live writable paths or migrate cloud log destinations.
    source=Path(source)/"configs"
    if not source.is_dir() or source.is_symlink():return
    destination=Path(destination)/"configs"
    destination.mkdir(exist_ok=True)
    for p in source.iterdir():
        if p.is_file() and not p.is_symlink() and p.suffix.lower() in (".json",".jsonl") and p.name not in ("afc_remote.json","afc_log_destination.json"):
            shutil.copy2(p,destination/p.name)

def flight_script(args):
    """Match the Python entry script, not arbitrary arguments to other apps."""
    if not args:return None
    exe=Path(args[0]).name.lower()
    if not (re.fullmatch(r"pythonw?(?:\d+(?:\.\d+)*)?(?:\.exe)?",exe) or exe in ("py.exe","pyw.exe")):
        return None
    i=1
    while i<len(args):
        arg=args[i]
        if arg in ("-c","-m","-"):return None
        if arg=="--":i+=1;break
        if arg in ("-X","-W","--check-hash-based-pycs"):i+=2;continue
        if arg.startswith("-"):i+=1;continue
        break
    if i<len(args) and Path(args[i]).name.lower() in ("edapgui.py","afcalphachild.py"):
        return args[i]
    return None

def flight_process_details():
    import psutil
    found={}
    for p in psutil.process_iter(["pid","name","cmdline","create_time"]):
        try:
            if p.info["pid"]==os.getpid():continue
            script=flight_script(p.info["cmdline"] or [])
            if script:found[p.info["pid"]]=script
        except (psutil.NoSuchProcess,psutil.AccessDenied):continue
    return found

def running_flight_processes():
    return list(flight_process_details())

def managed_process_ids(proc):
    """Windows venv redirector can own another Python interpreter process.
    Trust descendants of this exact still-live Popen, not matching filenames.
    """
    import psutil
    ids=set()
    if proc.poll() is not None:return ids
    ids.add(proc.pid)
    try:
        p=psutil.Process(proc.pid)
        ids.update(child.pid for child in p.children(recursive=True))
    except (psutil.NoSuchProcess,psutil.AccessDenied):pass
    return ids

def atomic_message(path,data):
    path=Path(path)
    tmp=path.with_name(path.name+".tmp")
    tmp.write_text(json.dumps(data),encoding="utf-8")
    os.replace(tmp,path)

def read_message(path):
    try:return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError,ValueError):return {}


class Supervisor:
    def __init__(self,root=ROOT,scan=running_flight_processes,spawn=subprocess.Popen,broker=None):
        self.root=Path(root).resolve();self.slots=self.root/"flight-computers"
        self.slots.mkdir(parents=True,exist_ok=True)
        self.scan=scan;self.spawn=spawn;self.broker=broker;self.bus=None
        self.workers={};self.active=None;self.pending=None;self.switch_count=0;self.notice="";self._versions={};self._slot_releases={}
        self.updating=set()
        self.slot_ids=module_ids(self.root);self._module_cache={}
        self.config=Config(self.root,self.slot_ids)
        from AFC2SRS import Coordinator
        self.srs=Coordinator(self)
        from AFC2SurveyCoordinator import Coordinator as Survey
        self.survey=Survey(self)
        from AFC2SubMode import Modes
        self.modes=Modes(self)
        self.log("Supervisor started "+VERSION)
    def _write_log(self,name,message):
        try:
            with (self.root/name).open("a",encoding="utf-8") as f:
                f.write(time.strftime("%Y-%m-%d %H:%M:%S")+" "+message+"\n")
        except OSError as exc:
            self.notice="Protokoll nicht verfügbar · "+str(exc)[:160]
    def log(self,message):
        self._write_log("supervisor.log",message)
    def event(self,message):
        self.notice=message
        self._write_log("handover.log",message)
    def path(self,slot):
        if slot not in self.slot_ids:raise ValueError("Unknown slot")
        return self.slots/slot
    def module(self,slot):
        # Presentation cache exists for one GUI pass only. Every launch,
        # authority decision and control poll runs outside this scope.
        cache=getattr(self,"_painting",None)
        if cache is None:return self._read_module(slot)
        if slot not in cache:cache[slot]=self._read_module(slot)
        return cache[slot]
    def _read_module(self,slot):
        path=self.path(slot)
        def stamp(p):
            try:
                st=p.stat();return (st.st_mtime_ns,st.st_size,st.st_ino)
            except OSError:return None
        key=(stamp(path/MANIFEST),stamp(path/"EDAPGui.py"))
        cached=self._module_cache.get(slot)
        if cached and cached[0]==key:return cached[1]
        m=module_manifest(path);self._module_cache[slot]=(key,m);return m
    def srs_slot(self):return self.srs.slot()
    def slot_label(self,slot):
        if slot=="VSS":return "VSS"
        try:
            from AFC2SRS import SRS_TYPE
            if self.module(slot)["type"]==SRS_TYPE:return "SRS"
        except (OSError,ValueError,TypeError):pass
        return slot_title(slot)
    def registration(self,slot):
        try:
            m=self.module(slot);w=self.workers.get(slot)
            if m==legacy_module():return m
            if not w:return None
            packet=read(w["session"]/"module-register.json")
            return m if packet.get("slot")==slot and packet.get("digest")==module_digest(m) and packet.get("manifest")==m else None
        except (OSError,ValueError,TypeError,KeyError):return None
    def module_commands(self,slot):
        m=self.registration(slot) if slot in self.workers else None
        return m.get("commands",[]) if m else []
    def compatible_target(self,source,target,mode=None):
        if source==target or source not in self.slot_ids or target not in self.slot_ids or target in self.updating:return False
        try:
            if not self.version(target):return False
            if mode is None:
                w=self.workers.get(source);mode=read(w["session"]/"mission.json").get("mode","IDLE") if w else "IDLE"
            return compatible_modules(self.module(source),self.module(target),mode)
        except (OSError,ValueError,KeyError,TypeError):return False
    def add_module(self,archive):
        # Registry changes only while no FC can issue commands.
        if self.workers or self.pending or self.updating:raise RuntimeError("Stop all FCs before adding a module")
        self.require_no_unmanaged()
        slot=next_id(self.root);dest=self.slots/slot
        tmp=Path(tempfile.mkdtemp(prefix=".module-",dir=self.slots))
        try:
            m,_=validate_archive(archive,tmp)
            from AFC2Survey import TYPE,SLOT,program_payload
            program_payload(self.root,tmp,m)
            if m["type"]==TYPE:
                slot=SLOT;dest=self.slots/slot
                if slot in (*self.slot_ids,*self.unloaded()) or dest.exists():
                    raise ValueError("VSS already installed; update or reload existing module")
            from AFC2SRS import SRS_TYPE
            if m["type"]==SRS_TYPE:
                slot="SRS";dest=self.slots/slot
                if slot in (*self.slot_ids,*self.unloaded()) or dest.exists():raise ValueError("SRS already installed; update or reload existing module")
                for existing in (*self.slot_ids,*self.unloaded()):
                    if module_manifest(self.slots/existing,allow_legacy=False)["type"]==SRS_TYPE:raise ValueError("SRS already installed; update or reload existing module")
            if m["type"]==NAV_TYPE:
                base=next((self.path(x)/"requirements.txt" for x in self.slot_ids if (self.path(x)/"requirements.txt").is_file() and self.module(x)["type"]==NAV_TYPE),None)
                if base and base.read_bytes()!=(tmp/"requirements.txt").read_bytes():raise ValueError("Navigation dependencies differ; update supervisor first")
            for name in ("configs","waypoints","logs"):(tmp/name).mkdir(exist_ok=True)
            tmp.rename(dest)
            try:save_ids(self.root,(*self.slot_ids,slot))
            except BaseException:
                dest.rename(tmp);raise
            self.slot_ids=module_ids(self.root)
            self.config.add_slot(slot)
            self.log("Added "+slot_title(slot)+" | "+m["type"]+" "+m["version"])
            return slot
        finally:
            if tmp.exists():shutil.rmtree(tmp,ignore_errors=True)
    def unloaded(self):return unloaded_ids(self.root)
    def module_change_guard(self):
        if self.workers or self.active or self.pending or self.updating:raise RuntimeError("Stop all FCs and finish handover/update first")
        self.require_no_unmanaged()
    def _retained_path(self,slot):
        if slot in ("A","B") or slot not in self.unloaded():raise ValueError("Not an unloaded auxiliary module")
        p=self.slots/slot
        if not p.is_dir() or p.is_symlink() or p.resolve()!=p or getattr(p.lstat(),"st_file_attributes",0)&1024:raise ValueError("Unsafe or missing module folder")
        if (p/".afc-updates/pending.json").exists():raise RuntimeError("Recover interrupted module update before proceeding")
        return p
    def unload_module(self,slot):
        self.module_change_guard()
        if slot in ("A","B") or slot not in self.slot_ids:raise ValueError("Base or unknown FC cannot be unloaded")
        p=self.path(slot)
        if not p.is_dir() or p.is_symlink() or p.resolve()!=p or getattr(p.lstat(),"st_file_attributes",0)&1024:raise ValueError("Unsafe module folder")
        if (p/".afc-updates/pending.json").exists():raise RuntimeError("Recover interrupted module update first")
        old=self.slot_ids;inactive=self.unloaded()
        # The module directory stays untouched and its slot ID remains reserved.
        save_ids(self.root,tuple(x for x in old if x!=slot),(*inactive,slot))
        try:self.config.remove_slot(slot)
        except BaseException:
            save_ids(self.root,old,inactive);self.config.__dict__.update(Config(self.root,old).__dict__);raise
        self.slot_ids=module_ids(self.root)
        for cache in (self._module_cache,self._versions,self._slot_releases):cache.pop(slot,None)
        self.log("Unloaded "+slot_title(slot)+"; program, logs and data retained")
        return slot
    def reload_module(self,slot):
        self.module_change_guard()
        p=self._retained_path(slot)
        self._service_identity(slot,module_manifest(p,allow_legacy=False))
        if slot=="VSS":
            from AFC2Survey import program_payload
            program_payload(self.root,p,module_manifest(p,allow_legacy=False))
        old=self.slot_ids;inactive=self.unloaded()
        save_ids(self.root,(*old,slot),tuple(x for x in inactive if x!=slot))
        try:self.config.add_slot(slot)
        except BaseException:
            save_ids(self.root,old,inactive);self.config.__dict__.update(Config(self.root,old).__dict__);raise
        self.slot_ids=module_ids(self.root)
        self.log("Reloaded "+slot_title(slot)+"; retained data")
        return slot
    def delete_unloaded_module(self,slot):
        self.module_change_guard()
        p=self._retained_path(slot);inactive=self.unloaded()
        quarantine=self.slots/(".removed-"+slot+"-"+uuid.uuid4().hex)
        p.rename(quarantine)
        try:save_ids(self.root,self.slot_ids,tuple(x for x in inactive if x!=slot))
        except BaseException:quarantine.rename(p);raise
        for mapping in (self.config.backups,self.config.backup_contract,self.config.local_pending,self.config.quarantined):mapping.pop(slot,None)
        self.config.bump()
        try:shutil.rmtree(quarantine)
        except OSError as exc:
            self.log(slot_title(slot)+" removal incomplete: "+str(quarantine)+" | "+str(exc))
            return "Removed from registry; retained files at "+str(quarantine)
        self.log("Deleted unloaded "+slot_title(slot)+" including local data")
        return "Deleted "+slot_title(slot)
    def version(self,slot):
        try:
            m=self.module(slot)
            if m["type"]!=NAV_TYPE:return m["version"] if (self.path(slot)/m["entrypoint"]).is_file() else None
        except (OSError,ValueError,KeyError,TypeError):return None
        p=self.path(slot)/"EDAPGui.py"
        try:
            st=p.stat();stamp=(st.st_mtime_ns,st.st_size,st.st_ino)
            cached=self._versions.get(slot)
            if cached and cached[0]==stamp:return cached[1]
            text=p.read_text(encoding="utf-8")
        except OSError:
            self._versions.pop(slot,None);return None
        m=re.search(r'^EDAP_VERSION = "AFC (\d+\.\d+\.\d+) ',text,re.M)
        value=m.group(1) if m and MARKER in text else None
        self._versions[slot]=(stamp,value)
        return value
    def _broker(self):
        if self.broker is None:self.broker=Broker()
        return self.broker
    def _bus(self):
        if self.bus is None:self.bus=DataBus(self.root/"data-bus.log")
        return self.bus
    def other(self):
        if self.active not in self.slot_ids:raise RuntimeError("No active flight computer")
        candidates=[x for x in self.slot_ids if self.compatible_target(self.active,x)]
        candidates.sort(key=lambda x:0 if self.workers.get(x,{}).get("state")=="READY" else 1)
        if not candidates:raise RuntimeError("No compatible standby module")
        return candidates[0]
    def unmanaged(self):
        allowed=set()
        for w in self.workers.values():allowed.update(managed_process_ids(w["proc"]))
        return sorted(set(self.scan())-allowed)
    def require_no_unmanaged(self):
        other=self.unmanaged()
        if other:
            details=flight_process_details()
            description="; ".join("PID "+str(pid)+" | "+details.get(pid,"unknown script") for pid in other)
            self.log("Unmanaged AFC start blocked: "+description)
            raise RuntimeError("Close existing unmanaged AFC first:\n"+description)
    def _spawn_worker(self,slot,exe,env):
        # The console interpreter used by the desktop venv opens a permanent
        # black window when inherited from a pythonw supervisor without a console.
        flags=getattr(subprocess,"CREATE_NEW_PROCESS_GROUP",0)|getattr(subprocess,"CREATE_NO_WINDOW",0)
        env["AFC2_PARENT_PID"]=str(os.getpid())
        args=[str(exe),str(self.root/"AFCAlphaChild.py"),str(self.path(slot))]
        if slot!="VSS":
            return self.spawn(args,cwd=str(self.path(slot)),env=env,creationflags=flags)
        from AFC2Survey import data_dir
        logs=data_dir(self.root)/"Diagnose"
        logs.mkdir(exist_ok=True,parents=True)
        path=logs/"VSS.log"
        if path.exists() and path.stat().st_size>2*1024*1024:
            try:os.replace(path,logs/"VSS-vorher.log")
            except OSError as exc:self.log("VSS log rotation: "+str(exc))
        # Spawned F7 processes reuse sys.executable. A console fallback in
        # this parent would reintroduce a console in those descendants.
        gui=Path(exe).with_name("pythonw.exe")
        if not gui.is_file() or gui.resolve()!=gui:
            raise RuntimeError("VSS-Laufzeit unvollständig · pythonw.exe fehlt")
        args[0]=str(gui)
        env.update(PYTHONUTF8="1",PYTHONUNBUFFERED="1",AFC2_VSS_LOG=str(path))
        with path.open("ab",buffering=0) as stream:
            stream.write((time.strftime("%Y-%m-%d %H:%M:%S")+" | VSS start\n").encode())
            return self.spawn(args,cwd=str(self.path(slot)),env=env,creationflags=flags,
                              stdin=subprocess.DEVNULL,stdout=stream,stderr=subprocess.STDOUT)

    def _service_identity(self,slot,manifest):
        """A service has exactly one runnable slot, including after reload."""
        from AFC2SRS import SRS_TYPE,integrated
        from AFC2Survey import TYPE
        if slot=="SRS" or manifest["type"]==SRS_TYPE:
            if slot!="SRS" or not integrated(manifest):
                raise ValueError("SRS · inkonsistente Modulkennung, reguläres Update prüfen")
        if (slot=="VSS")!=(manifest["type"]==TYPE):
            raise ValueError("VSS · inkonsistente Modulkennung, reguläres Update prüfen")

    def _launch(self,slot,standby,source=None):
        if slot in self.updating:raise RuntimeError(slot_title(slot)+" update in progress")
        if (self.path(slot)/".afc-updates/pending.json").exists():raise RuntimeError("Recover interrupted FC update first")
        if slot in self.workers:raise RuntimeError("Slot already running")
        self.require_no_unmanaged()
        m=self.module(slot)
        self._service_identity(slot,m)
        if not self.version(slot):raise RuntimeError("Module not installed")
        if m["type"]==NAV_TYPE:
            code=(self.path(slot)/m["entrypoint"]).read_text(encoding="utf-8")
            if any(marker not in code for marker in ("AFC_ALPHA_WARM_PROTOCOL = 1","AFC_ALPHA_UNIFIED_UI = 1","AFC_ALPHA_PERSISTENT_STANDBY = 1","AFC_ALPHA_DATA_BUS = 1")):
                raise RuntimeError("Prepare a unified-interface compatible slot")
        if source is not None:copy_configs(self.path(source),self.path(slot))
        self.config.prepare(slot)
        session=self.root/"control-sessions"/uuid.uuid4().hex;session.mkdir(parents=True)
        token=uuid.uuid4().hex
        bus=self._bus();bus.register(session,slot,token)
        atomic(session/"config-policy.json",self.config.policy(slot))
        env=os.environ.copy();env.update(AFC_ALPHA_CONTROL_SESSION=str(session),AFC2_TOKEN=token,AFC2_PORT=str(self._broker().port),AFC2_BUS_PORT=str(bus.port),AFC2_DATA_STREAM="1",AFC2_STANDBY="1" if standby else "0",AFC2_SLOT=slot)
        from AFC2SRS import integrated
        env["AFC_SRS_AVAILABLE"]="1" if self.srs_slot() else "0"
        if integrated(m):
            env["AFC_SRS_MANAGED"]="1"
            env["AFC_SRS_SOURCE"]=self.active or "A"
        try:
            exe=self.survey.launch(slot,standby,token,env)
            if not standby:self._broker().gate.grant(token)
            proc=self._spawn_worker(slot,exe,env)
        except BaseException as exc:
            bus.unregister(session)
            if slot=="VSS":
                self.survey.health="Start fehlgeschlagen · "+str(exc)
                self.log("VSS · "+self.survey.health)
            with self._broker().gate.lock:
                self.broker.gate.scoped.discard(token)
                self.broker.gate.timed.discard(token)
            if not standby:self._broker().gate.grant(None)
            raise
        self.workers[slot]={"service":m["type"]!=NAV_TYPE,"proc":proc,"session":session,"token":token,"state":"BOOTING","started":time.time()}
        if slot=="VSS" or env.get("AFC_VSS_ROUTE")=="1":
            self.workers[slot]["vss_right"]=self.survey.ticket
        if slot=="VSS":
            from AFC2Survey import MODULE as service_version
            if m.get("version")==service_version:
                self.workers[slot]["vss_launch"]=(self.root/"AFCAlphaChild.py",self.path(slot))
        if not standby:bus.authority_event(None,slot)
        self.event(slot_title(slot)+" booting "+("standby" if standby else "active"))
        return proc.pid
    def start(self,slot=None):
        if slot=="VSS" and self.survey.job:raise RuntimeError("VSS-Datentransfer läuft")
        slot=slot or self.slot_ids[0]
        if slot not in self.slot_ids:raise ValueError("Unknown slot")
        if self.pending and not self.survey.can_rebind(slot):
            raise RuntimeError("Handover in progress")
        if slot in self.workers:raise RuntimeError(slot_title(slot)+" already running")
        from AFC2SRS import integrated
        if slot=="VSS":
            self._launch(slot,True);return "VSS startet in Bereitschaft"
        if integrated(self.module(slot)):
            self._launch(slot,True);return "SRS starting in standby"
        if self.active:return self.prepare(slot)
        if any(k!="VSS" and not integrated(self.module(k)) for k in self.workers):raise RuntimeError("No current flight authority; shut down remaining standby before starting")
        pid=self._launch(slot,False);self.active=slot
        return slot_title(slot)+" starting (PID "+str(pid)+")"
    def prepare(self,target=None):
        if self.pending:raise RuntimeError("Handover in progress")
        source=self.active;target=target or self.other()
        if target not in self.slot_ids or target==source:raise ValueError("Choose a different flight computer")
        if target in self.workers:return ""+slot_title(target)+" already running"
        from AFC2SRS import integrated
        if target=="VSS":
            self._launch(target,True);return "VSS startet in Bereitschaft"
        if integrated(self.module(target)):
            self._launch(target,True);return "SRS starting in standby"
        # Retain independent slot configuration. Mission and learning state are
        # transferred at the verified checkpoint, not copied over live at boot.
        self._launch(target,True)
        src=self.workers[source]["session"];dst=self.workers[target]["session"]
        record=read(src/"mission.json")
        atomic(dst/"source-snapshot.json",record)
        # Preserve log context separately; never overwrite running log files.
        p=self.path(source)/"logs"/"autopilot.log"
        try:
            with p.open("rb") as h:
                h.seek(max(0,p.stat().st_size-65536));tail=h.read(65536)
            atomic(dst/"source-log-tail.json",{"text":tail.decode("utf-8",errors="replace")})
        except OSError:pass
        self._broker().gate.execute(self.workers[source]["token"],"focus",[])
        return "Preparing FC-"+target
    def _kill_worker(self,w):
        """Terminate only this managed process tree (including the venv redirector)."""
        proc=w["proc"]
        if proc.poll() is not None:return
        if isinstance(proc,subprocess.Popen):
            import psutil
            try:children=psutil.Process(proc.pid).children(recursive=True)
            except (psutil.NoSuchProcess,psutil.AccessDenied):children=[]
            for child in reversed(children):
                try:child.kill()
                except psutil.NoSuchProcess:pass
                except psutil.AccessDenied as exc:self.log("Child kill refused: "+str(exc))
        if proc.poll() is None:proc.kill()

    def _service(self,slot):
        if slot in ("A","B"):return False
        worker=self.workers.get(slot,{})
        if "service" in worker:return worker["service"]
        if slot in ("SRS","VSS"):return True
        try:return self.module(slot)["type"]!=NAV_TYPE
        except (ValueError,OSError,KeyError,TypeError):return True

    def _hold_status(self):
        p=self.pending
        if not p or p.get("kind")!="hold":return ""
        tx=p["tx"]
        gate=self._broker().gate
        free=not (gate.held or gate.mouse or gate.releasing)
        stamp=time.strftime("%H:%M:%S",time.localtime(tx["failed_at"]))
        return (f"{stamp} {p['target']} · FC-{p['source']} · {tx.get('phase','Anfrage')} · "
                +tx["failure"]+" · "+("Eingaben frei" if free else "Lösen ausstehend")
                +" · Rückgabe offen · Cockpit und Kurs prüfen")

    def resume_service(self):
        """Operator request, never a grant. Reuse the FC's original checkpoint."""
        p=self.pending
        if not p or p.get("kind")!="hold":raise RuntimeError("Kein wartender Modulauftrag")
        tx=p["tx"]
        gate=self._broker().gate
        src=p["source"]
        sw=self.workers.get(src)
        if (self.active or not sw or sw["proc"].poll() is not None or not self.registration(src)
                or sw["token"]!=tx.get("source_key") or sw["state"]!="SERVICE_WAIT"
                or gate.releasing or gate.owner or gate.held or gate.mouse or gate.generation!=tx["generation"]):
            raise RuntimeError("Ursprünglicher FC oder Eingabefreigabe noch nicht bestätigt")
        blocked=self.survey.stop_reason(tx)
        if blocked:
            self._end_hold(blocked)
            raise RuntimeError(blocked)
        if tx.get("kind")=="vss":self.survey.recover(tx)
        elif tx.get("kind")=="srs":self.srs.recover(tx)
        else:raise RuntimeError("Kein gültiger Rückgabevertrag")
        self.event("Rücknahme angefordert · ursprünglichen Flug in FC-"+src+" prüfen")
        return self.notice

    def _end_hold(self,why):
        p=self.pending
        tx=p["tx"]
        self.pending=None
        if tx.get("kind")=="srs":
            self.srs.tx=self.pending=tx
            self.srs.cancel(why,stop=True)
        elif tx.get("kind")=="vss":
            self.survey.tx=self.pending=tx
            self.survey.cancel(why,manual=True)
        else:isolate(self,tx,why,stop=True)
        return "Modulauftrag gestoppt · keine automatische Fortsetzung"

    def _service_poll(self):
        # A manual stop is terminal even if the FC missed the first receipt.
        # Publish only a refusal for THIS outstanding ticket, never a command.
        for worker in tuple(self.workers.values()):
            if "service_stop" not in worker:continue
            service,token=worker["service_stop"]
            key,field,state=("ticket","state","cancel") if service=="vss" else ("token","result","failed")
            msg=read(worker["session"]/(service+"-request.json"))
            if msg.get(key) and (msg.get(key)!=token or msg.get("state") in ("cancel","cancelled")):
                worker.pop("service_stop",None)
            elif (msg.get(key)==token and valid_stamp(msg.get("at")) and
                  time.time()-msg["at"]<=5 and time.time()-worker.get("last_stop_sent",0)>=1.):
                worker["last_stop_sent"]=time.time()
                best_effort(self,"Stoppquittung",atomic,worker["session"]/(service+"-reply.json"),
                            {key:token,field:state,"reason":"Auftrag gestoppt","at":time.time()})
        p=self.pending
        if p and p.get("kind")=="hold":
            sw=self.workers.get(p["source"])
            blocked=self.survey.stop_reason(p["tx"])
            if blocked or not sw or sw["proc"].poll() is not None:
                self._end_hold(blocked or "Aufrufer beendet")
                return
            tx=p["tx"]
            if tx.get("kind") in ("srs","vss"):
                service=tx["kind"]
                key="ticket" if service=="vss" else "token"
                msg=read(sw["session"]/(service+"-request.json"))
                if msg.get(key)==tx["token"] and msg.get("state") in ("cancel","cancelled"):
                    self._end_hold("Auftrag widerrufen")
                    return
            gate=self._broker().gate
            if not gate.releasing and not tx.get("release_logged"):
                tx["release_logged"]=True
                self.event(self._hold_status())
        w=self.workers.get(self.active)
        if w and "receipt" in w:
            # Refresh only the *same* return receipt for a lost read, never
            # an action or a permission from an earlier generation.
            service,token,nonce,generation=w["receipt"]
            gate=self._broker().gate
            key,field=("ticket","state") if service=="vss" else ("token","result")
            msg=read(w["session"]/(service+"-request.json"))
            if (p or generation!=gate.generation or gate.owner!=w["token"]
                    or msg and (msg.get(key)!=token or msg.get("state") in ("cancel","cancelled","resumed"))):
                w.pop("receipt",None)
            elif (msg.get("resume")==nonce and time.time()-w.get("last_receipt",0.)>=1.
                  and valid_stamp(msg.get("at")) and 0<=time.time()-msg["at"]<=2):
                w["last_receipt"]=time.time()
                atomic(w["session"]/(service+"-reply.json"),
                       {key:token,field:"committed","at":time.time(),"nonce":nonce})

    def _lost_service(self,slot,reason):
        p=self.pending
        if p and p.get("target")==slot and p.get("phase") in ("RETURNING","RETURNED","CHECKING"):
            self.event(slot+" · "+reason+" · bereits ohne Berechtigung")
            return
        if p and p["target"]==slot and p["kind"] not in ("warm","cold","hold"):
            if self.survey.tx and p is self.survey.tx:
                if p.get("renew") and (not self.survey.guard or self.survey.guard.phase=="flight"):
                    self.survey.renewal.decide(p,reason)
                else:self.survey.cancel(reason)
            elif self.srs.tx and p is self.srs.tx:self.srs.cancel(reason)
            else:isolate(self,p,reason)
        elif slot==self.active and self._service(slot):
            self._revoke_for_stop()
            self.event(slot+" · "+reason+" · keine Steuerungsautorität")
        elif not p or slot not in (p["source"],p["target"]):
            self.event(slot+" · "+reason+" · anderer Auftrag unverändert")

    def _revoke_for_stop(self):
        old=self.active
        self.active=None
        if self.broker:
            try:self.broker.gate.grant(None)
            except Exception as exc:self.event("FAILSAFE: input release failed; manual check required: "+str(exc))
        if old and self.bus:self.bus.authority_event(old,None)

    def _cancel_for_stop(self):
        if self.pending and self.pending["kind"]=="hold":self._end_hold("Bedienerstopp");return
        if self.survey.tx or self.survey.pending_rescue:self.survey.cancel("Bedienerstopp",manual=True);return
        self.survey.disarm()
        if self.srs.tx:self.srs.cancel("Operator shutdown",stop=True);return
        if self.pending:
            p=self.pending
            if p["kind"]=="warm" and p["phase"]!="TRANSFERRED":self._cancel("Operator shutdown")
            else:
                dst=self.workers.get(p["target"])
                if dst:self._clear_candidate(dst["session"])
                self.pending=None

    def hard_stop(self,slot):
        if slot not in self.slot_ids:raise ValueError("Unknown FC")
        w=self.workers.get(slot)
        if not w:return slot_title(slot)+" already offline"
        if self.pending and self.pending["kind"]=="hold" and slot==self.pending["source"]:
            self._end_hold("Bedienerstopp")
        if self.survey.involved(slot):
            self.survey.cancel("Bedienerstopp",manual=True)
        if slot=="VSS":
            w["state"]="STOPPING";w.pop("stop_deadline",None)
            if not best_effort(self,"VSS-Stopp",atomic,w["session"]/"abort.json",dict(abort=True,shutdown=True)):
                w["abort_due"]=time.monotonic()+.25
                self.event("VSS · Stoppzustellung offen · Eingaben gesperrt")
                return self.notice
            return "VSS · sichere laufende Sitzung"
        if self.srs.tx and slot in (self.srs.tx["source"],self.srs.tx["target"]):self.srs.cancel("Operator force shutdown",stop=True)
        if self.pending and self.pending["kind"]!="hold" and slot in (self.pending["source"],self.pending["target"]):
            if self.pending["phase"]!="TRANSFERRED" or slot==self.active:self._cancel_for_stop()
        if slot==self.active:self._revoke_for_stop()
        w["state"]="STOPPING";w["stop_deadline"]=time.time()+1
        self._kill_worker(w)
        self.event(slot_title(slot)+" force shutdown requested; no automatic takeover")
        return self.notice

    def begin_shutdown(self):
        """Operator exit: prevent new takeover, release input, request clean exit."""
        self._cancel_for_stop()
        self._revoke_for_stop()
        for slot,w in list(self.workers.items()):
            w["state"]="STOPPING"
            if slot!="VSS":w["stop_deadline"]=time.time()+SHUTDOWN_GRACE
            try:atomic(w["session"]/"abort.json",{"abort":True,"shutdown":True})
            except Exception as exc:
                if slot=="VSS":w["abort_due"]=time.monotonic()+.25
                self.log(slot_title(slot)+" shutdown signal failed: "+str(exc))
        self.event("Supervisor shutdown requested")

    def idle_service(self,slot):
        return (slot in ("SRS","VSS") and slot!=self.active and not self.survey.involved(slot)
                and (not self.pending or slot not in (self.pending["source"],self.pending["target"])))

    def shutdown_standby(self,slot):
        if self.pending and not self.idle_service(slot):raise RuntimeError("Cancel or finish handover first")
        if slot==self.active:raise RuntimeError("Use active shutdown or transfer authority first")
        w=self.workers.get(slot)
        if not w:return slot_title(slot)+" already offline"
        atomic(w["session"]/"abort.json",{"abort":True,"shutdown":True})
        w["state"]="STOPPING"
        if slot!="VSS":w["stop_deadline"]=time.time()+20
        elif self.survey.involved(slot):self.survey.cancel("VSS angehalten",manual=True)
        return slot_title(slot)+" shutting down"
    def abort(self):
        if self.pending and self.pending["kind"]=="hold":return self._end_hold("Bedienerstopp")
        if self.survey.tx or self.survey.pending_rescue:return self.survey.cancel("VSS manuell gestoppt",manual=True)
        if self.srs.tx:self.srs.cancel("Operator abort",stop=True);return "SRS stopped"
        if self.pending:
            p=self.pending
            if p["kind"]!="warm" or p["phase"]=="TRANSFERRED":raise RuntimeError("Authority already revoked")
            self._cancel("Aborted by operator")
            return "Warm handover cancelled; all computers remain running"
        targets=[slot for slot in self.workers if slot!=self.active]
        for target in targets:
            w=self.workers[target]
            if w["state"]!="STOPPING":
                atomic(w["session"]/"abort.json",{"abort":True})
                if target=="VSS":
                    w["state"]="STOPPING"
                    if self.survey.involved(target):return self.survey.cancel("VSS angehalten",manual=True)
                    continue
                # No authority: abort even if initialization is hung.
                if w["proc"].poll() is None:w["proc"].kill()
                w["state"]="STOPPING"
        return "Standby aborted"
    def warm(self,source=None,target=None):
        if self.survey.pending_rescue:raise RuntimeError("Nur Rettungsanforderung möglich")
        if self.pending:raise RuntimeError("Handover in progress")
        src=self.active;dst=target or self.other()
        if source is not None and source!=src or dst==src or dst not in self.slot_ids:
            raise RuntimeError("Handover direction no longer matches active authority")
        if self.workers[src]["state"]!="ACTIVE":raise RuntimeError("Source not active")
        if dst not in self.workers or self.workers[dst]["state"]!="READY":raise RuntimeError("Prepare standby and wait for READY")
        heartbeat=read(self.workers[dst]["session"]/"ready.json")
        if heartbeat.get("ready") is not True or not 0<=time.time()-heartbeat.get("at",0)<=5:raise RuntimeError("Standby readiness expired")
        mission=read(self.workers[src]["session"]/"mission.json")
        mode=mission.get("mode")
        if not self.compatible_target(src,dst,mode) or not self.registration(dst) or not self.registration(src):raise RuntimeError("Incompatible or unregistered module handover")
        self._clear_candidate(self.workers[dst]["session"])
        for name in ("boundary.json","quiesced.json","decision.json"):
            discard(self.workers[src]["session"]/name)
        self.pending=dict(kind="warm",phase="WAIT_BOUNDARY",mode=mode,source=src,target=dst,token=uuid.uuid4().hex,started=time.time(),deadline=time.time()+SWITCH_TIMEOUT)
        atomic(self.workers[src]["session"]/"request.json",self.pending)
        self._broker().gate.execute(self.workers[src]["token"],"focus",[])
        self.event("Warm "+src+" -> "+dst+" requested; source continues flying")
        return self.notice
    def _clear_candidate(self,session):
        for name in ("candidate.json","accept.json","activate.json","resume-result.json"):
            discard(session/name)
    def handover_progress(self):
        p=self.pending
        if not p:return ""
        if p.get("kind")=="hold":return self._hold_status()
        if p.get("kind") in ("vss","srs") and p.get("check"):
            return " · ".join(self.survey.communication()["lines"])
        if p.get("kind")=="vss" and self.survey.health:return self.survey.health
        if p.get("kind")=="vss":return "VSS · "+str(self.survey.view().get("phase","Übergabe"))
        if p.get("kind")=="srs":return "SRS active; original flight worker quiesced"
        if p["phase"]=="TRANSFERRED":return "Authority transferred; waiting for resume confirmation"
        target=self.workers.get(p["target"]);source=self.workers.get(p["source"])
        if not target or target["state"]!="READY":return "Waiting for target standby readiness"
        for w in ([target,source] if p["phase"]=="VALIDATING" else [source]):
            if not w:continue
            info=read(w["session"]/"handover-progress.json")
            if info.get("token")==p["token"] and info.get("reason"):
                return info["reason"]
        return "Waiting for a confirmed module checkpoint"
    def _cancel(self,reason):
        p=self.pending
        if not p:return
        src=self.workers.get(p["source"])
        if src:
            atomic(src["session"]/"decision.json",{"token":p["token"],"action":"cancel"})
            discard(src["session"]/"request.json")
        dst=self.workers.get(p["target"])
        if dst:self._clear_candidate(dst["session"])
        self.pending=None;self.event("Warm handover cancelled: "+reason)
    def _cold_zero(self,record):
        # Independent fallback: release keys first, optionally command zero throttle
        # only in a freshly verified foreground cockpit with no charge/jump/scoop.
        try:
            path=Path(record["status_path"])
            if not -2<=time.time()-path.stat().st_mtime<=3:return
            d=read(path);flags=d.get("Flags",0);f2=d.get("Flags2",0)
            if d.get("event")!="Status" or d.get("GuiFocus")!=0 or not flags&(1<<24) or not flags&(1<<4):return
            if flags&((1<<17)|(1<<30)|(1<<11)|(1<<20)|(1<<22)|(1<<23)) or f2&((1<<19)|(1<<20)):return
            bind=record.get("zero_binding",{});codes=[*bind.get("mods",[]),bind.get("key")]
            if not codes or any(type(c)!=int or not 1<=c<=255 for c in codes):return
            gate=self._broker().gate;token=uuid.uuid4().hex
            gate.grant(token)
            try:
                gate.execute(token,"focus",[])
                for c in codes:
                    if not gate.execute(token,"down",[c]):break
                else:time.sleep(.08);self.event("FAILSAFE: zero-throttle command sent")
            finally:gate.grant(None)
        except Exception as exc:self.event("FAILSAFE: no verified zero-throttle command: "+str(exc))
    def cold(self,reason="operator test",target=None):
        if self.pending and self.pending["kind"]=="hold":raise RuntimeError("Modulrückgabe offen")
        if self.survey.tx or self.survey.pending_rescue:raise RuntimeError("VSS-Übergabe aktiv")
        if self.srs.tx:raise RuntimeError("SRS is active; stop it first")
        if not self.active:raise RuntimeError("No active computer")
        src=self.active;dst=target or self.other();old=self.workers[src]
        if not self.compatible_target(src,dst):raise RuntimeError("No compatible target for the current mission")
        if self.pending and self.pending["phase"]=="TRANSFERRED":raise RuntimeError("Transfer already committed")
        if self.pending:self._cancel("Cold switch requested")
        record=read(old["session"]/"mission.json")
        release_error=None
        try:self._broker().gate.grant(None)
        except Exception as exc:release_error=exc
        self.active=None
        if self.bus:self.bus.authority_event(src,None)
        target=self.workers.get(dst)
        if target:self._clear_candidate(target["session"])
        if old["proc"].poll() is None:old["proc"].kill()
        old["state"]="STOPPING"
        if release_error:
            self.event("FAILSAFE: old process killed but input release failed; no takeover: "+str(release_error))
            return self.notice
        self.event("COLD "+src+" -> "+dst+"; authority revoked; "+reason)
        if self.module(src)["type"]==NAV_TYPE:self._cold_zero(record)
        self.pending=dict(kind="cold",phase="BOOT",source=src,target=dst,token=uuid.uuid4().hex,started=time.time(),deadline=time.time()+BOOT_TIMEOUT,record=record)
        # No waiting for old-process acknowledgement. Process exit is observed asynchronously.
        return self.notice
    def _transfer(self,p,record):
        dst=self.workers[p["target"]];src=self.workers.get(p["source"])
        # Commit exclusive input ownership before activation; no overlapping lease.
        self._broker().gate.grant(dst["token"])
        if self.bus:self.bus.authority_event(p["source"] if p["kind"]=="warm" else None,p["target"])
        self.active=p["target"];dst["state"]="ACTIVE"
        p["phase"]="TRANSFERRED";p["deadline"]=time.time()+90
        record=dict(record,transfer_learning=self.config.mode!="Independent" and self.config.learning and self.module(p["source"])["type"]==self.module(p["target"])["type"])
        atomic(dst["session"]/"activate.json",{"token":p["token"],"kind":p["kind"],"record":record})
        if src and p["kind"]=="warm":
            # Source stops its engine thread but retains its independent process,
            # capture, models and GUI. No second grant until it confirms parked.
            atomic(src["session"]/"decision.json",{"token":p["token"],"action":"retire"})
            atomic(src["session"]/"park.json",{"token":p["token"]})
            discard(src["session"]/"request.json")
            src["state"]="PARKING";src["park_token"]=p["token"];src["started"]=time.time()
            discard(src["session"]/"ready.json")
        self.event("Authority transferred "+p["source"]+" -> "+p["target"])
    def poll(self):
        try:self._service_poll()
        except Exception as exc:self.log("Rücknahmeprüfung · "+str(exc))
        try:self.survey.poll()
        except OSError as exc:
            if self.survey.tx:
                self.survey.renewal.decide(self.survey.tx,"VSS-Verbindung · "+str(exc))
            elif self.survey.pending_rescue:self.survey.cancel("Rettungsübergabe · "+str(exc))
            else:self.log("Sub Mode · "+str(exc))
        except Exception as exc:
            if self.survey.tx or self.survey.pending_rescue:self.survey.cancel("VSS-Koordination: "+str(exc))
            else:self.log("Sub Mode · "+str(exc))
        try:self.srs.poll()
        except Exception as exc:
            if self.srs.tx:self.srs.cancel("SRS coordinator failure: "+str(exc))
            else:self.log("SRS coordinator unavailable: "+str(exc))
        now=time.time()
        for slot,w in list(self.workers.items()):
            code=w["proc"].poll()
            if code is not None:
                self.log(slot_title(slot)+" exit "+str(code))
                if self._service(slot):
                    if w["state"]!="STOPPING":self._lost_service(slot,"Prozessende "+str(code))
                elif slot==self.active:
                    if code!=0 and (not self.pending or self.pending["phase"]!="TRANSFERRED"):
                        try:self.cold("unexpected process exit")
                        except Exception as exc:
                            self._broker().gate.grant(None);self.active=None;self.event("Crash failover refused: "+str(exc))
                    else:
                        self._broker().gate.grant(None);self.active=None
                        if self.pending:
                            if self.pending["kind"]=="warm" and self.pending["phase"]!="TRANSFERRED":self._cancel("Source exited")
                            else:self.pending=None
                if slot=="VSS" and code:
                    # Preserve the last diagnostic before unregistering the session.
                    last=self.survey.read("VSS","ready").get("error") or self.survey.read("VSS","vss-status").get("problem")
                    detail=str(last or ("Prozessende "+str(code)))[:320]
                    self.survey.health=detail+" · afc2-vss/Diagnose/VSS.log"
                    self.event("VSS · "+self.survey.health)
                if self.bus:self.bus.unregister(w["session"])
                if self.broker:
                    with self.broker.gate.lock:
                        self.broker.gate.scoped.discard(w["token"])
                        self.broker.gate.timed.discard(w["token"])
                del self.workers[slot]
                if self.pending and self.pending["kind"]=="warm" and self.pending["phase"]!="TRANSFERRED" and slot==self.pending["target"]:
                    self._cancel("Standby exited before takeover")
                continue
            if w["state"]=="STOPPING" and slot=="VSS":
                if "abort_due" in w and w["abort_due"]<=time.monotonic():
                    w["abort_due"]=time.monotonic()+1.
                    if best_effort(self,"VSS-Stopp",atomic,w["session"]/"abort.json",dict(abort=True,shutdown=True)):
                        w.pop("abort_due",None)
                continue
            if w["state"]=="STOPPING" and w.get("stop_deadline",float("inf"))<now:
                try:self._kill_worker(w)
                except Exception as exc:
                    w["stop_deadline"]=now+1;self.log(slot_title(slot)+" force shutdown failed: "+str(exc))
                continue
            ready=read(w["session"]/"ready.json")
            # A responsive GUI is not proof of a healthy engine. Never use a
            # no-progress timer to override a working Lighthouse or a user stop.
            if not isinstance(ready,dict) or not valid_stamp(ready.get("at")):
                ready={"at":0,"error":ready.get("error")} if isinstance(ready,dict) else {}
            if slot==self.active and w["state"]=="ACTIVE" and now-ready.get("at",0)<=5 and ready.get("engine_alive") is False:
                if self._service(slot):
                    self._lost_service(slot,"Dienst-Thread beendet")
                    continue
                if not w.get("engine_fault_reported"):
                    self.event(slot_title(slot)+" engine thread not running");w["engine_fault_reported"]=True
                record=read(w["session"]/"mission.json")
                m=self.registration(slot)
                if not self.pending and m and ready.get("flight_requested") is True and record.get("mode")!="IDLE" and record.get("mode") in m["handover_modes"] and now-record.get("created",0)<=5:
                    try:self.cold("confirmed engine thread exit during requested mission")
                    except Exception as exc:
                        self._broker().gate.grant(None);self.active=None;w["proc"].kill();w["state"]="STOPPING";self.event("FAILSAFE: "+str(exc))
                    return self.active
            elif ready.get("engine_alive") is True:w.pop("engine_fault_reported",None)
            if w["state"]=="PARKING":
                parked=read(w["session"]/"parked.json")
                if parked.get("token")==w.get("park_token"):
                    w["state"]="BOOTING";w["started"]=now
                elif now-w["started"]>BOOT_TIMEOUT:
                    self.event(slot_title(slot)+" failed to park; no flight authority")
                    w["proc"].kill();w["state"]="STOPPING"
                continue
            now=time.time()
            fresh_ready=0<=now-ready.get("at",0)<=5 and (not w.get("park_token") or ready.get("park_token")==w["park_token"])
            busy=(slot=="VSS" and ready.get("service_busy") and not self.survey.tx)
            # A quiet Status.json is a data pause, not a module restart.
            # PASSIVE is never a candidate for warm, cold or final transfer.
            if (slot!=self.active and w["state"] in ("BOOTING","READY","PASSIVE")
                    and ready.get("quiet_status") is True and ready.get("ready") is False
                    and ready.get("standby_waiting") is True and fresh_ready and not ready.get("error")
                    and self.registration(slot) and self.module(slot)["type"]==NAV_TYPE):
                if w["state"]!="PASSIVE":
                    discard(w["session"]/"accept.json")
                    w["state"]="PASSIVE"
                    w["standby_reason"]="Status.json unverändert · Übernahme gesperrt"
                    self.event(slot_title(slot)+" · "+w["standby_reason"])
                continue
            if w["state"]=="PASSIVE":
                # Only a new positive, registered heartbeat can re-arm READY.
                w["state"]="BOOTING";w["started"]=now
                w.pop("standby_reason",None)
            if slot=="VSS" and (self.survey.tx or {}).get("renew") and (
                    self.survey.tx.get("check") and not self.survey.renewal.returning(self.survey.tx)):
                # After preparation, heartbeat loss is never a new boot.
                if fresh_ready and ready.get("ready") is True and self.registration(slot):
                    w["state"]="VSS_PAUSED"
                continue
            if slot=="VSS" and not self.survey.tx:
                if ("vss_launch" in w and fresh_ready and ready.get("ready") is True
                        and not self.survey.renewal.peer(w,ready) and w["state"]!="STOPPING"):
                    if w["state"]!="VSS_LINK_WAIT":
                        w.update(state="VSS_LINK_WAIT",standby_reason="VSS-Prozessbindung unbestätigt")
                        self.event("VSS · WAITING · Prozessbindung unbestätigt")
                    continue
                if not (busy and fresh_ready) and self.survey.awaiting_peer():
                    if w["state"]!="VSS_LINK_WAIT":
                        w.update(state="VSS_LINK_WAIT",standby_reason="Warte auf VSS-Lebenszeichen")
                        self.event("VSS · WAITING · keine aktuelle Antwort")
                    continue
                if w.get("survey_peer") and busy and w["state"] in ("READY","VSS_PAUSED"):
                    w.update(state="VSS_DRAIN",standby_reason="Vorigen Auftrag abschließen")
                    continue
                if (w["state"] in ("VSS_LINK_WAIT","VSS_DRAIN","VSS_PAUSED") and not busy and
                        fresh_ready and ready.get("ready") is True and self.registration(slot)):
                    w["state"]="READY"
                    w.pop("standby_reason",None)
                    self.event("VSS · STANDBY · Antwort wieder aktuell")
            if w["state"]=="READY" and slot!=self.active and (not fresh_ready or ready.get("ready") is not True or busy):
                w["state"]="BOOTING";w["started"]=now
                discard(w["session"]/"accept.json")
                self.event(slot_title(slot)+" readiness withdrawn")
            if w["state"]=="BOOTING":
                if busy and fresh_ready and ready.get("ready") is True and self.registration(slot):
                    w["standby_reason"]="Vorigen VSS-Auftrag abschließen"
                    w["started"]=now
                elif ready.get("ready") is True and fresh_ready and self.registration(slot):
                    w.pop("standby_reason",None)
                    w["state"]="ACTIVE" if slot==self.active else "READY";self.event(slot_title(slot)+" "+w["state"])
                elif (slot!=self.active and not ready.get("error") and ready.get("ready") is False and
                      ready.get("standby_waiting") is True and fresh_ready and
                      self.registration(slot) and (self.module(slot)["type"]==NAV_TYPE or slot in ("SRS","VSS"))):
                    # A registered, responsive passive navigator may wait for
                    # the game/capture indefinitely, never become READY from liveness.
                    reason=str(ready.get("reason") or "Waiting for standby prerequisites")[:300]
                    if w.get("standby_reason")!=reason:
                        w["standby_reason"]=reason;self.event(slot_title(slot)+" waiting: "+reason)
                    w["started"]=now
                elif ready.get("error") or now-w["started"]>BOOT_TIMEOUT:
                    if slot==self.active:
                        try:self._broker().gate.grant(None)
                        finally:self.active=None
                        if self.bus:self.bus.authority_event(slot,None)
                    if slot=="VSS":
                        self.hard_stop(slot)
                    else:w["proc"].kill()
                    w["state"]="STOPPING"
                    detail=ready.get("error") or w.get("standby_reason") or "no fresh readiness heartbeat"
                    if slot=="VSS":self.survey.health=str(detail)+" · afc2-vss/Diagnose/VSS.log"
                    self.event(slot_title(slot)+" boot/registration failed: "+str(detail))
        p=self.pending
        if not p or p.get("kind") not in ("warm","cold"):return self.active
        src=self.workers.get(p["source"]);dst=self.workers.get(p["target"])
        if p["kind"]=="warm" and p["phase"]!="TRANSFERRED" and src and p.get("mode")!="IDLE" and read(src["session"]/"mission.json").get("mode")=="IDLE":
            boundary=read(src["session"]/"boundary.json")
            if not boundary.get("record") or boundary.get("cancelled"):
                self._cancel("Mission ended or stopped");return self.active
        if now>p["deadline"]:
            if p["kind"]=="warm" and p["phase"]!="TRANSFERRED":self._cancel("Timeout; source retains authority")
            else:
                self._broker().gate.grant(None);self.active=None;self.pending=None;self.event("FAILSAFE: takeover timeout; manual inspection required")
            return self.active
        if p["phase"]=="TRANSFERRED":
            result=read(dst["session"]/"resume-result.json") if dst else {}
            if result.get("token")==p["token"]:
                if result.get("result")=="resumed":
                    self.switch_count+=1;self.event("Mission resumed on FC-"+p["target"]+"; %.2fs since request"%(now-p["started"]))
                else:
                    self._broker().gate.grant(None);self.active=None;self.event("FAILSAFE: resume refused: "+str(result.get("reason")))
                self.pending=None
            return self.active
        if p["kind"]=="cold":
            if not dst and not src:
                if p["target"] in self.updating:return self.active
                try:self._launch(p["target"],True)
                except Exception as exc:self.pending=None;self.event("FAILSAFE: target boot failed "+str(exc))
                return self.active
            if not dst or dst["state"]!="READY":return self.active
            record=p["record"]
            if not self.compatible_target(p["source"],p["target"],record.get("mode")) or not self.registration(p["target"]):
                self.pending=None;self.event("FAILSAFE: no valid mission checkpoint");return self.active
        else:
            if not src or not dst:return self.active
            if dst["state"]!="READY":return self.active
            boundary=read(src["session"]/"boundary.json")
            if boundary.get("token")!=p["token"] or boundary.get("cancelled"):
                if p["phase"]=="VALIDATING":self._cancel("Source left checkpoint")
                return self.active
            record=boundary.get("record",{})
            if now-record.get("created",0)>8:self._cancel("Checkpoint expired: "+self.handover_progress());return self.active
            if read(src["session"]/"quiesced.json").get("token")!=p["token"]:return self.active
        if not self.compatible_target(p["source"],p["target"],record.get("mode")):
            if p["kind"]=="warm":self._cancel("Checkpoint is incompatible with target")
            else:self.pending=None;self.event("FAILSAFE: incompatible checkpoint")
            return self.active
        if p["phase"]!="VALIDATING":
            # The receiver receives a fresh mission checkpoint at actual transfer, not only boot-time state.
            atomic(dst["session"]/"candidate.json",{"token":p["token"],"kind":p["kind"],"record":record})
            p["phase"]="VALIDATING";self.event("Warm/cold checkpoint sent to FC-"+p["target"]);return self.active
        accept=read(dst["session"]/"accept.json")
        if accept.get("token")==p["token"] and accept.get("accepted") and 0<=now-accept.get("at",0)<2:
            # Final live readiness check; a waiting process is never a takeover target.
            latest=read(dst["session"]/"ready.json")
            if latest.get("ready") is not True or not 0<=time.time()-latest.get("at",0)<=5 or (dst.get("park_token") and latest.get("park_token")!=dst["park_token"]):return self.active
            try:self._transfer(p,record)
            except Exception as exc:
                self._broker().gate.grant(None);self.active=None;self.pending=None;self.event("FAILSAFE: transfer failed "+str(exc))
        return self.active

    def slot_release(self,slot):
        # Each verified payload carries its own supervisor source/version.
        # Read it from the slot, never infer from the running supervisor.
        try:
            if self.module(slot)["type"]!=NAV_TYPE:return None
            path=self.path(slot)/"AFCAlphaSupervisor.py"
            st=path.stat();stamp=(st.st_mtime_ns,st.st_size,st.st_ino)
            cached=self._slot_releases.get(slot)
            if cached and cached[0]==stamp:return cached[1]
            code=path.read_text(encoding="utf-8")
            m=re.search(r'^VERSION="(2\.0\.0-alpha\.\d+)"',code,re.M)
            value=m.group(1) if m else None
            self._slot_releases[slot]=(stamp,value)
            return value
        except OSError:self._slot_releases.pop(slot,None);return None
    def reserve_slot(self,slot):
        self.path(slot)
        if getattr(self,"whole_update",False):raise RuntimeError("AFC-Aktualisierung läuft")
        if slot in self.workers or slot in self.updating or self.pending:raise RuntimeError("Stop this FC and finish handover before updating")
        self.require_no_unmanaged()
        self.updating.add(slot)
    def slot_update(self,slot,archive,tag=None):
        """Background file transaction; caller reserves the stopped slot on UI thread."""
        from EDAPUpdater import install
        if slot not in self.updating:raise RuntimeError("Slot update not reserved")
        target=self.path(slot)
        if not target.is_dir() or target.resolve()!=target:raise ValueError("Invalid slot path")
        state=target/".afc-updates"
        state.mkdir(exist_ok=True)
        if state.resolve()!=state or (state/"pending.json").exists():raise RuntimeError("Recover interrupted FC update first")
        if self.module(slot)["type"]!=NAV_TYPE:
            with tempfile.TemporaryDirectory(prefix="stage-",dir=state) as d:
                work=Path(d);files=work/"files";files.mkdir()
                m,paths=validate_archive(archive,files)
                if m["type"]!=self.module(slot)["type"]:raise ValueError("Cannot replace a module with another type")
                from AFC2Survey import program_payload
                program_payload(self.root,files,m)
                if slot in ("SRS","VSS"):
                    from EDAPUpdater import version
                    if slot=="SRS" and m.get("srs_protocol")!=1:
                        raise ValueError("Unbekannter SRS-Vertrag")
                    if version(m["version"])<=version(self.module(slot)["version"]):
                        raise ValueError("Keine neuere Modulversion")
                    if tag:
                        from AFC2Packages import check_origin
                        check_origin(files,tag)
                elif tag:raise ValueError("Unknown module channel")
                (work/"manifest.json").write_text(json.dumps(paths),encoding="utf-8")
                install(target,work)
            self._module_cache.pop(slot,None);return m["version"]
        ver=package_version(archive)
        with tempfile.TemporaryDirectory(prefix="stage-",dir=state) as d:
            work=Path(d);files=work/"files";files.mkdir()
            paths=validate(archive,files,ver)
            code=(files/"EDAPGui.py").read_text(encoding="utf-8")
            self._survey_upgrade(slot,files)
            for marker in ("AFC_ALPHA_SLOT_PROTOCOL = 1","AFC_ALPHA_WARM_PROTOCOL = 1","AFC_ALPHA_UNIFIED_UI = 1","AFC_ALPHA_PERSISTENT_STANDBY = 1","AFC_ALPHA_DATA_BUS = 1"):
                if marker not in code:raise ValueError("Incompatible slot protocol")
            for name in ("EDAPUpdater.py","requirements.txt","Yolo/compass-model/weights/best.pt","Yolo/target-model/weights/best.pt"):
                if name not in paths:raise ValueError("Incomplete FC package: "+name)
            if (target/"requirements.txt").read_bytes()!=(files/"requirements.txt").read_bytes():
                raise ValueError("Runtime dependencies changed; use full AFC 2.0 update")
            if isinstance(tag,dict):
                from AFC2Packages import check_origin
                check_origin(files,tag)
                from EDAPUpdater import version
                if version(ver)<=version(self.version(slot)):raise ValueError("Keine neuere FC-Version")
            elif tag:
                from AFC2Upgrade import alpha
                m=re.search(r'^VERSION="(2\.0\.0-alpha\.\d+)"',(files/"AFCAlphaSupervisor.py").read_text(encoding="utf-8"),re.M)
                if not m or alpha(m.group(1))!=alpha(tag):raise ValueError("FC package release mismatch")
                old=self.slot_release(slot)
                if old and alpha(tag)<=alpha(old):raise ValueError("FC already on this or newer release")
            (work/"manifest.json").write_text(json.dumps(paths),encoding="utf-8")
            install(target,work)
        self._module_cache.pop(slot,None)
        self.log(slot_title(slot)+" independently updated to "+ver)
        return ver
    def slot_rollback(self,slot):
        from EDAPUpdater import rollback
        if slot not in self.updating:raise RuntimeError("Slot update not reserved")
        target=self.path(slot);state=target/".afc-updates"
        if target.resolve()!=target or state.resolve()!=state:raise ValueError("Invalid slot update path")
        rollback(target);self._module_cache.pop(slot,None);self.log(slot_title(slot)+" previous version restored")
        return slot_title(slot)+" restored"
    def _survey_upgrade(self,slot,stage):
        if self.module(slot)["type"]!=NAV_TYPE:return
        # A navigation slot can fly without VSS. Never advertise integration
        # when only half the handover contract was supplied.
        code=(stage/"EDAPGui.py").read_text("utf-8")
        if "AFC2_SUB_MODES" in code and not all((stage/name).is_file() for name in (
                "AFC2Survey.py","AFC2Control.py","AFC2SurveyFlight.py","AFC2UiBridge.py","AFC2SRS.py")):
            raise ValueError("Unvollständiger Sub-Mode-Vertrag")

    def stage(self,slot,archive,config_source=None):
        self.poll()
        if self.pending:raise RuntimeError("Wait for switch to finish")
        target=self.path(slot)
        if slot in self.workers:raise RuntimeError("Cannot replace a running flight computer")
        # A previous supervisor may have exited while its child survived.
        self.require_no_unmanaged()
        if config_source is not None and self.active is not None:
            raise RuntimeError("Import personal configuration only when all computers are stopped")
        if target.is_dir() and config_source is None:
            self.reserve_slot(slot)
            try:return self.slot_update(slot,archive)
            finally:self.updating.discard(slot);self._versions.pop(slot,None)
        ver=package_version(archive)
        tmp=Path(tempfile.mkdtemp(prefix=".stage-",dir=self.slots))
        backup=None
        try:
            validate(archive,tmp,ver)
            self._survey_upgrade(slot,tmp)
            required=("EDAPGui.py","EDAPUpdater.py","requirements.txt","Yolo/compass-model/weights/best.pt","Yolo/target-model/weights/best.pt")
            if not all((tmp/p).is_file() for p in required):raise ValueError("Incomplete flight package")
            if config_source is not None:copy_configs(config_source,tmp)
            elif target.is_dir():copy_configs(target,tmp)
            if target.exists():
                backup=Path(tempfile.mkdtemp(prefix=slot+"-previous-",dir=self.slots))
                backup.rmdir()
                target.rename(backup)
            self._versions.pop(slot,None)
            try:tmp.rename(target)
            except BaseException:
                if backup is not None and not target.exists():backup.rename(target)
                raise
            self.log(slot_title(slot)+" staged engine "+ver)
        finally:
            if tmp.exists():shutil.rmtree(tmp,ignore_errors=True)
        return ver


def tab_icon_artwork():
    """Small monochrome avionics pictograms; existing button colors remain authoritative."""
    from PIL import Image,ImageDraw
    icons={}
    for name in ("Main","Mission Timer","Data Bus","Configuration","A","B"):
        im=Image.new("RGBA",(64,64));draw=ImageDraw.Draw(im);fg="#eeeeee"
        def line(points,width=4):draw.line(points,fill=fg,width=width,joint="curve")
        def rect(coords,width=3):draw.rectangle(coords,outline=fg,width=width)
        if name=="Main":
            rect((7,10,57,54));rect((13,16,51,36))
            line([(17,27),(25,27),(30,21),(36,31),(42,25),(47,25)],3)
            for x in (14,25,36,47):draw.rectangle((x,42,x+5,47),fill=fg)
        elif name=="Mission Timer":
            rect((6,16,58,50));line([(24,9),(40,9)],4)
            line([(15,23),(33,23)],3);line([(24,23),(24,42)],4)
            line([(39,32),(51,32)],3);line([(45,26),(45,38)],3)
        elif name=="Data Bus":
            rect((5,7,24,24));rect((40,7,59,24));rect((22,43,42,59))
            line([(15,24),(15,33),(49,33),(49,24)],3);line([(32,33),(32,43)],3)
            draw.ellipse((29,30,35,36),fill=fg)
        elif name=="Configuration":
            rect((6,7,58,57));draw.ellipse((12,14,34,36),outline=fg,width=3)
            line([(23,25),(29,18)],4);line([(44,13),(44,50)],3)
            draw.rectangle((38,30,50,37),fill=fg);line([(20,44),(20,51)],5)
        else:
            rect((10,5,54,59))
            for x in (17,26,35):draw.ellipse((x,11,x+4,15),fill=fg)
            if name=="A":
                line([(21,44),(32,22),(43,44)],5);line([(25,35),(39,35)],4)
            else:
                line([(22,44),(22,22),(34,22),(41,27),(34,33),(22,33),(35,33),(42,39),(35,44),(22,44)],4)
            for x in (17,25,33,41):line([(x,50),(x,54)],2)
        # Equal *visible* outer dimensions, not merely equal transparent canvases.
        artwork=im.crop(im.getbbox()).resize((18,18),Image.Resampling.LANCZOS)
        canvas=Image.new("RGBA",(22,22));canvas.paste(artwork,(2,2))
        icons[name]=canvas
    return icons

def tab_icon_images(root):
    from PIL import ImageTk
    return {name:ImageTk.PhotoImage(im,master=root) for name,im in tab_icon_artwork().items()}


def gui():
    import tkinter as tk
    from tkinter import ttk,filedialog,messagebox
    from AFC2NativeUI import ScrollPage,SlotChannel,NativeProjection,MissionCache,state_for,status_color,visual_state_for,matrix_direction_state,matrix_color
    from AFC2NativeUI import SnapshotReader,configure_changed,set_changed,InterfaceScale
    from AFC2UiBridge import status_color,identity_heading,commander_label
    started=time.perf_counter()
    with windows_mutex(r"Local\AFC2AlphaSupervisor"):
        s=Supervisor();logs=CentralLogs(s.root)
        resources=ResourceWatch(s.log)
        if (s.root/".afc2-updates/pending.json").exists():
            logs.close();raise RuntimeError("Interrupted AFC 2.0 update; run recovery before starting")
        heading=identity_heading(VERSION)
        root=tk.Tk();root.withdraw();root.title(heading)
        import sv_ttk
        sv_ttk.set_theme("dark")
        root.configure(background="#1c1c1c")
        ttk.Style(root).configure("TNotebook.Tab",focuscolor="#1c1c1c")
        try:
            root.iconbitmap(default=str(s.root/"AFC-Desktop-0.1.0.ico"))
            import ctypes
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("EDAPGui.AFC.2")
        except Exception:pass
        root.minsize(630,430);root.geometry("890x730")
        last_geometry=[None];last_move=[0.]
        def moving(event):
            if event.widget!=root:return
            g=(event.x,event.y,event.width,event.height)
            if last_geometry[0] is not None and g!=last_geometry[0]:last_move[0]=time.monotonic()
            last_geometry[0]=g
        root.bind("<Configure>",moving,add="+")
        frame=ttk.Frame(root,padding=10);frame.pack(fill="both",expand=True)
        titlebar=ttk.Frame(frame);titlebar.pack(fill="x")
        ttk.Label(titlebar,text=heading,font=("Segoe UI",16,"bold")).pack(anchor="w",fill="x")
        header_details=ttk.Frame(titlebar);header_details.pack(fill="x")
        commander_text=tk.StringVar(master=root,value=commander_label(None))
        ttk.Label(header_details,textvariable=commander_text,wraplength=280).pack(side="left",fill="x",expand=True)
        quickbar=ttk.Frame(header_details);quickbar.pack(side="right")
        interface_scale=InterfaceScale(root,s.root/"afc2-display-settings.json")
        # Keep the existing quick actions and scale in the compact second row.
        interface_scale.frame.pack(in_=header_details,side="right",padx=8)
        tabbar=ttk.Frame(frame);tabbar.pack(fill="x",pady=6)
        body=ttk.Frame(frame);body.pack(fill="both",expand=True)
        pages={};tabs={};selected=["Main"]
        names=("Main","Mission Timer","Data Bus","Configuration",*s.slot_ids)
        mainbar=ttk.Frame(tabbar);mainbar.pack(side="top",fill="x")
        fcbar=ttk.Frame(tabbar);fcbar.pack(side="top",fill="x")
        for key in names:
            pages[key]=ttk.Frame(body)
        def select(key):
            selected[0]=key
            for name,page in pages.items():
                if name==key:page.pack(fill="both",expand=True)
                else:page.pack_forget()
            paint()
        try:tab_icons=tab_icon_images(root)
        except Exception as exc:s.log("Tab icon fallback: "+str(exc));tab_icons={}
        def add_tab(key):
            is_fc=key in s.slot_ids
            tabs[key]=tk.Button(fcbar if is_fc else mainbar,text=key if not is_fc else s.slot_label(key),
                image=tab_icons.get(key,""),compound="left",
                bg="#393939",fg="#ffffff",activeforeground="#ffffff",bd=1,relief="flat",
                font=("Segoe UI",10,"bold"),command=lambda k=key:select(k))
            tabs[key]._afc_web_static_icon=True
            if is_fc:
                i=s.slot_ids.index(key);fcbar.columnconfigure(i%4,weight=1,uniform="fc")
                tabs[key].grid(row=i//4,column=i%4,sticky="ew",padx=2,pady=2,ipady=4)
            else:tabs[key].pack(side="left",fill="both",expand=True,padx=2,ipady=6)
        for key in names:add_tab(key)
        def paint():
            blink=int(time.monotonic())%2==0
            for key,button in tabs.items():
                state=visual_state_for(s,key) if key in s.slot_ids else ""
                color=matrix_color(state,blink) if state=="HANDOVER" else status_color(state,blink) if state else "#393939"
                label=(s.slot_label(key)+"\n"+("STANDBY" if state=="READY" else state)) if state else key
                configure_changed(button,text=label,bg=color,activebackground=color,relief="sunken" if selected[0]==key else "flat",
                    highlightthickness=2,highlightbackground="#dddddd" if selected[0]==key else "#1c1c1c")
        status=tk.StringVar(value="Flight computers offline. Select a module to start.")
        def notify(message):status.set(str(message))
        def action(fn):
            try:
                root._afc_calibration_remote=web.executing
                result=fn();notify(result if result is not None else "OK")
            except Exception as exc:
                notify(exc)
                if web.executing:raise
                messagebox.showerror("AFC 2.0",str(exc),parent=root)
            finally:root._afc_calibration_remote=False
        channels={slot:SlotChannel(s,slot,notify) for slot in s.slot_ids}
        from AFC2NativeUI import BusView
        bus_view=[None]
        from AFC2Web import Web
        web=Web(root,s,channels,VERSION)
        root._afc_calibration_remote=False
        def dispatch(action_name,value=None):
            if s.survey.armed and action_name=="module-command" and value=="flight.stop":
                return s.abort()
            if s.active not in s.slot_ids:raise ValueError("No active flight computer")
            channels[s.active].send(action_name,value=value)
        main_scroll=ScrollPage(pages["Main"]);main_scroll.pack(fill="both",expand=True)
        main=main_scroll.content
        rows=ttk.Frame(main);rows.pack(fill="x",pady=6)
        labels={};start_buttons={};stop_buttons={};views={};fcstatus={};matrix_start={};matrix_stop={};hard_buttons={};matrix_hard={};warm_buttons={};cold_buttons={};slot_settings={};slot_updates={};matrix_panels={}
        from AFC2ConfigView import SlotSettingsView,SlotUpdatesView,DeveloperOptionsWindow,CalibrationView,SettingsTransferView
        developer=DeveloperOptionsWindow(root,s,action)
        config_shell=ttk.Frame(pages["Configuration"]);config_shell.pack(fill="both",expand=True)
        nav_scroll=ScrollPage(config_shell);nav_scroll.pack(side="left",fill="y",padx=(0,6))
        nav_scroll.canvas.configure(width=190)
        config_body=ttk.Frame(config_shell);config_body.pack(side="left",fill="both",expand=True)
        config_pages={};config_nav={};calibration_views={};settings_transfers={};central_live={};gear_buttons=[];config_selected=[None];nav_stamp=[None]
        def config_page(key,scroll=True):
            holder=ttk.Frame(config_body);config_pages[key]=holder
            if scroll:
                sc=ScrollPage(holder);sc.pack(fill="both",expand=True);return sc.content
            return holder
        def choose_config(key,group=None):
            if key not in config_pages:return
            if config_selected[0]!=key:
                for k,p in config_pages.items():
                    if k==key:p.pack(fill="both",expand=True)
                    else:p.pack_forget()
                config_selected[0]=key
            if group is not None:
                view=slot_settings[key[1]]
                if view.group.get()!=group:
                    view.group.set(group);view.load()
            if key[0]=="calibration":calibration_views[key[1]].refresh(True)
            if key[0]=="settings-transfer":settings_transfers[key[1]].refresh(True)
            paint_config_nav()
        def paint_config_nav():
            for (key,group),btn in config_nav.items():
                active=key==config_selected[0] and (group is None or slot_settings[key[1]].group.get()==group)
                configure_changed(btn,bg="#42536a" if active else "#303030",activebackground="#42536a" if active else "#414141")
        def rebuild_config_nav():
            signature=tuple((slot,tuple(dict.fromkeys(x["group"] for x in slot_settings[slot].visible().values())) if slot in slot_settings else ()) for slot in s.slot_ids)
            if signature==nav_stamp[0]:return
            nav_stamp[0]=signature
            for child in nav_scroll.content.winfo_children():child.destroy()
            config_nav.clear()
            def nav(label,key,group=None):
                b=tk.Button(nav_scroll.content,text=label,anchor="w",bg="#303030",fg="#eeeeee",activeforeground="#ffffff",bd=0,padx=6,pady=3,command=lambda:choose_config(key,group));b.pack(fill="x",padx=2,pady=1)
                config_nav[(key,group)]=b
            ttk.Label(nav_scroll.content,text="SUPERVISOR",font=("Segoe UI",10,"bold")).pack(anchor="w",pady=(4,2))
            for label,key in (("Configuration Management","management"),("Flight Computer Modules","modules"),("Logging","logging"),("On-Screen Display","osd"),("Arrival Recovery","arrival"),("Web Interface","web"),("Updates","updates"),("Developer Options","developer")):nav(label,(key,))
            for slot,groups in signature:
                ttk.Separator(nav_scroll.content).pack(fill="x",pady=4)
                ttk.Label(nav_scroll.content,text=s.slot_label(slot),font=("Segoe UI",10,"bold")).pack(anchor="w",pady=2)
                if slot in ("SRS","VSS"):
                    nav(slot+" · Updates",("updates",slot))
                    continue
                for group in groups:nav(group,("settings",slot),group)
                nav("Settings Transfer",("settings-transfer",slot))
                for label in ("Settings","Debug/Test","Calibration"):
                    nav("Live "+label,("live",slot,label))
                nav("Calibration Management",("calibration",slot));nav("FC Updates",("updates",slot))
            paint_config_nav()
        def go_config(slot):
            if slot in ("VSS","SRS"):select(slot);return
            select("Configuration")
            choose_config(("settings",slot))
        management_parent=config_page(("management",))
        logging_parent=config_page(("logging",))
        osd_parent=config_page(("osd",))
        from AFC2OSD import OSDSettingsView
        osd_settings=OSDSettingsView(osd_parent,s.root,action)
        from AFC2ArrivalRecovery import SettingsView as ArrivalRecoverySettings
        arrival_settings=ArrivalRecoverySettings(config_page(("arrival",)),s.root,action)
        web_parent=config_page(("web",))
        updates_parent=config_page(("updates",))
        modules_parent=config_page(("modules",))
        developer_parent=config_page(("developer",))
        ttk.Label(developer_parent,text="Advanced diagnostics and collection settings",wraplength=450).pack(anchor="w",pady=6)
        ttk.Button(developer_parent,text="Developer Options…",command=lambda:action(lambda:developer.open(remote=web.executing))).pack(anchor="w",padx=6,pady=(4,8))
        from AFC2SurveyPanel import Panel
        def shutdown_slot(slot):
            if s.survey.involved(slot):
                return s.abort()
            if slot!=s.active:return s.shutdown_standby(slot)
            if any(k not in (slot,s.srs_slot(),"VSS") for k in s.workers):raise RuntimeError("Transfer authority first or shut down standby before stopping active FC")
            return channels[slot].send("stop-worker")
        def hard_slot(slot):
            if not web.executing and not messagebox.askyesno("Force shutdown","Force shutdown "+slot_title(slot)+"? Unsaved session data may be lost. No automatic handover.",parent=root):return "Cancelled"
            return s.hard_stop(slot)
        def add_slot_widgets(slot):
            i=s.slot_ids.index(slot)
            rows.columnconfigure(i%2,weight=1,uniform="fc_matrix")
            panel=ttk.LabelFrame(rows,text=s.slot_label(slot),padding=8);matrix_panels[slot]=panel;panel.grid(row=i//2,column=i%2,sticky="nsew",padx=4,pady=3)
            try:m=s.module(slot);ttk.Label(panel,text=m["name"],wraplength=280).pack(anchor="w")
            except Exception as exc:ttk.Label(panel,text="Module error: "+str(exc),wraplength=280).pack(anchor="w")
            labels[slot]=tk.StringVar();ttk.Label(panel,textvariable=labels[slot],font=("Segoe UI",11,"bold")).pack(anchor="w")
            matrix_start[slot]=ttk.Button(panel,text="Start "+s.slot_label(slot),command=lambda slot=slot:action(lambda:s.start(slot)));matrix_start[slot].pack(anchor="center",pady=3)
            matrix_stop[slot]=ttk.Button(panel,text="Shutdown "+s.slot_label(slot),command=lambda slot=slot:action(lambda:shutdown_slot(slot)));matrix_stop[slot].pack(anchor="center",pady=3)
            matrix_hard[slot]=ttk.Button(panel,text="Force shutdown "+s.slot_label(slot),command=lambda slot=slot:action(lambda:hard_slot(slot)));matrix_hard[slot].pack(anchor="center",pady=3)
            matrix_hard[slot]._afc_web_confirm=True
            top=ttk.Frame(pages[slot]);top.pack(fill="x",pady=4)
            fcstatus[slot]=tk.StringVar();ttk.Label(top,textvariable=fcstatus[slot],font=("Segoe UI",11,"bold")).pack(side="left")
            gear=tk.Button(top,text="⚙",font=("Segoe UI Symbol",13),bd=0,bg="#1c1c1c",fg="#bbbbbb",activebackground="#353535",command=lambda slot=slot:go_config(slot));gear.pack(side="right",padx=3)
            gear._afc_web_tooltip=s.slot_label(slot)+" configuration";gear_buttons.append(gear)
            if slot in s.modes.auto:
                auto=tk.BooleanVar(value=s.modes.auto[slot])
                def autostart():
                    try:return s.modes.configure_start(slot,auto.get())
                    finally:auto.set(s.modes.auto[slot])
                toggle=ttk.Checkbutton(top,text="Autostart",variable=auto,command=lambda:action(autostart))
                toggle._afc_web_local_only=True
                toggle.pack(side="left",padx=8)
            if "tooltip" in locals():tooltip(gear)
            stop_buttons[slot]=ttk.Button(top,text="Shutdown "+s.slot_label(slot),command=lambda slot=slot:action(lambda:shutdown_slot(slot)));stop_buttons[slot].pack(side="right",padx=2)
            hard_buttons[slot]=ttk.Button(top,text="Force shutdown "+s.slot_label(slot),command=lambda slot=slot:action(lambda:hard_slot(slot)));hard_buttons[slot].pack(side="right",padx=2)
            hard_buttons[slot]._afc_web_confirm=True
            start_buttons[slot]=ttk.Button(top,text="Start "+s.slot_label(slot),command=lambda slot=slot:action(lambda:s.start(slot)));start_buttons[slot].pack(side="right",padx=2)
            flight=ttk.Frame(pages[slot]);flight.pack(fill="both",expand=True)
            if slot=="VSS":
                views[slot]=Panel(flight,s,action,web,notify)
                start_buttons[slot]._afc_web_local_only=matrix_start[slot]._afc_web_local_only=True
            else:
                views[slot]=NativeProjection(flight,channels[slot],notify,mode="operations")
            slot_updates[slot]=SlotUpdatesView(config_page(("updates",slot)),s,slot,action,root)
            if slot in ("VSS","SRS"):return
            slot_settings[slot]=SlotSettingsView(config_page(("settings",slot),False),s,slot,action,central=True)
            calibration_views[slot]=CalibrationView(config_page(("calibration",slot)),s,slot,action,root,live=lambda slot=slot:choose_config(("live",slot,"Calibration")))
            settings_transfers[slot]=SettingsTransferView(config_page(("settings-transfer",slot)),s,slot,action,root)
            for label in ("Settings","Debug/Test","Calibration"):
                host=config_page(("live",slot,label),False)
                ttk.Label(host,text=slot_title(slot)+" · "+label+" | Live FC required",wraplength=500).pack(anchor="w",pady=4)
                central_live[(slot,label)]=NativeProjection(host,channels[slot],notify,mode=label)
        for slot in s.slot_ids:add_slot_widgets(slot)
        from AFC2ConfigView import ConfigView
        config_view=ConfigView(management_parent,s,action)
        rebuild_config_nav();choose_config(("management",))
        controls=ttk.LabelFrame(main,text="Handover (active → selected target)",padding=8);controls.pack(fill="x",pady=4)
        handover_source=tk.StringVar(value="Active: none")
        ttk.Label(controls,textvariable=handover_source).pack(anchor="w")
        target_var=tk.StringVar(value="")
        target_row=ttk.Frame(controls);target_row.pack(fill="x")
        ttk.Label(target_row,text="Target FC").pack(side="left")
        target_combo=ttk.Combobox(target_row,textvariable=target_var,state="readonly",width=16)
        target_combo.pack(side="left",padx=4)
        warm=ttk.Button(target_row,text="Warm handover",command=lambda:action(lambda:s.warm(s.active,target_var.get())))
        warm.pack(side="left",padx=3)
        cold=ttk.Button(target_row,text="Cold handover",command=lambda:action(lambda:s.cold(target=target_var.get())))
        cold.pack(side="left",padx=3)
        resume_service=ttk.Button(controls,text="Rücknahme prüfen",command=lambda:action(s.resume_service),state="disabled")
        resume_service._afc_web_local_only=True
        service_notice=ttk.Label(controls,text="",wraplength=665,justify="left")
        abort=ttk.Button(controls,text="Cancel pending warm handover",command=lambda:action(s.abort));abort.pack(fill="x",pady=3)
        ttk.Label(controls,text="Only compatible checkpoint contracts and mission modes can transfer. Cold: immediate authority revocation.",wraplength=680).pack(anchor="w")
        flight=ttk.LabelFrame(main,text="Active module capabilities",padding=8);flight.pack(fill="x",pady=4)
        flightmode=tk.StringVar(value="No active flight computer");ttk.Label(flight,textvariable=flightmode).pack(anchor="w")
        capability_bar=ttk.Frame(flight);capability_bar.pack(fill="x")
        command_buttons={};command_key=[None]
        def module_command(command):
            if s.active not in s.slot_ids:raise ValueError("No active flight computer")
            m=s.registration(s.active)
            if not m or command not in {x["id"] for x in m["commands"]}:raise ValueError("Module does not advertise this command")
            if m==legacy_module():
                # Explicit compatibility adapter for pre-module navigation FCs.
                old={"fsd.route.toggle":("assist","FSD Route Assist"),"flight.stop":("assist","stop"),"flight.stats.reset":("reset-stats",None)}
                a,v=old[command];dispatch(a,v)
            else:dispatch("module-command",command)
        def paint_commands(ready):
            entries=s.module_commands(s.active) if ready and s.active else []
            key=(s.active,tuple((x["id"],x["label"]) for x in entries))
            if key!=command_key[0]:
                for child in capability_bar.winfo_children():child.destroy()
                command_buttons.clear()
                for i,x in enumerate(entries):
                    ident=x["id"]
                    btn=ttk.Button(capability_bar,text=x["label"],command=lambda ident=ident:action(lambda:module_command(ident)))
                    btn.grid(row=i//2,column=i%2,sticky="ew",padx=2,pady=2);capability_bar.columnconfigure(i%2,weight=1);command_buttons[ident]=btn
                command_key[0]=key
            for btn in command_buttons.values():configure_changed(btn,state="normal" if ready and not s.pending else "disabled")
        shutdown=ttk.Button(flight,text="Shutdown active FC",command=lambda:action(lambda:shutdown_slot(s.active)));shutdown.pack(anchor="w",padx=3,pady=3)
        logframe=ttk.LabelFrame(logging_parent,text="Log destination (all modules)",padding=6);logframe.pack(fill="x",pady=4)
        logpath=tk.StringVar(value=logs.base or str(s.root));logstatus=tk.StringVar()
        ttk.Entry(logframe,textvariable=logpath).pack(fill="x")
        ttk.Label(logframe,text="Local logs: "+str(s.root),wraplength=750).pack(fill="x")
        logbar=ttk.Frame(logframe);logbar.pack(fill="x")
        def browse_logs():
            value=filedialog.askdirectory(parent=root,title="Log destination folder")
            if value:logpath.set(value)
        def apply_logs():
            value=logpath.get().strip()
            if value and Path(value).resolve()==s.root:value=""
            return logs.configure(value)
        ttk.Button(logbar,text="Browse",command=browse_logs).pack(side="left")
        ttk.Button(logbar,text="Apply",command=lambda:action(apply_logs)).pack(side="left",padx=4)
        ttk.Button(logbar,text="Local only",command=lambda:(logpath.set(str(s.root)),action(lambda:logs.configure("")))).pack(side="left")
        ttk.Label(logframe,textvariable=logstatus,wraplength=750).pack(fill="x")
        def export_learning(mode):
            from AFC2Web import files
            from EDAPDiagnosticFiles import safe_file
            rows=files(s.root,mode)
            if sum(m['size'] for m,p,b in rows.values())>512*1024**2:raise ValueError('Learning export exceeds 512 MiB')
            target=filedialog.asksaveasfilename(parent=root,defaultextension='.zip',initialfile='AFC2-'+mode+'-learning.zip',filetypes=[('ZIP','*.zip')])
            if not target:return 'Cancelled'
            import threading
            def worker():
                try:
                    with zipfile.ZipFile(target,'w',zipfile.ZIP_DEFLATED,compresslevel=1) as z:
                        for m,p,b in rows.values():
                            if not safe_file(b,p):continue
                            with p.open('rb') as src,z.open(m['group'].replace('/','-')+'/'+p.name,'w') as dst:
                                remaining=m['size']
                                while remaining:
                                    chunk=src.read(min(remaining,1024*1024))
                                    if not chunk:break
                                    dst.write(chunk);remaining-=len(chunk)
                    s.log('Learning export complete: '+target)
                except Exception as exc:s.log('Learning export failed: '+str(exc))
            threading.Thread(target=worker,daemon=True,name='AFC2-learning-export').start()
            return 'Learning export started; result in Supervisor Log'
        for title,mode in (('Star Learning Data','star'),('Complete Learning Data','complete')):
            btn=ttk.Button(logframe,text='Export '+title,command=lambda mode=mode:action(lambda:export_learning(mode)))
            btn._afc_web_local_only=True;btn.pack(anchor='w',pady=2)
        webframe=ttk.LabelFrame(web_parent,text="Supervisor Web (private network)",padding=6);webframe.pack(fill="x",pady=4)
        webenabled=tk.BooleanVar(value=web.enabled);webport=tk.StringVar(value=str(web.port));webstatus=tk.StringVar(value=web.status)
        ttk.Checkbutton(webframe,text="Enable Web",variable=webenabled).pack(side="left")
        ttk.Entry(webframe,textvariable=webport,width=7).pack(side="left",padx=4)
        webapply=ttk.Button(webframe,text="Apply Web",command=lambda:action(lambda:web.configure(webenabled.get(),webport.get())))
        webapply._afc_web_local_only=True;webapply.pack(side="left")
        ttk.Label(webframe,textvariable=webstatus,wraplength=460).pack(side="left",padx=4)
        logview=ttk.LabelFrame(main,text="Supervisor / handover log",padding=6);logview.pack(fill="both",expand=True,pady=4)
        from EDAPProgramSettings import load_json,save_json
        logprefs=s.root/"afc2-display-settings.json"
        from AFC2NativeUI import LogPanel
        def change_log_order(value):
            data=load_json(logprefs);data["log_order"]=value;save_json(logprefs,data)
        log_panel=LogPanel(logview,height=18,order="Oldest first" if load_json(logprefs).get("log_order")=="Oldest first" else "Newest first",on_order=change_log_order)
        log_panel.frame.pack(fill="both",expand=True)
        last_log=[None]
        def read_tail(p):
            try:
                with p.open("rb") as h:
                    size=p.stat().st_size;h.seek(max(0,size-12000))
                    if size>12000:h.readline()
                    return h.read().decode("utf-8","replace")
            except OSError:return ""
        def draw_log(force=False):
            from AFC2ConfigView import ordered_log
            raw=(read_tail(s.root/"supervisor.log"),read_tail(s.root/"handover.log"))
            if not force and raw==last_log[0]:return
            last_log[0]=raw
            log_panel.set_lines(ordered_log(raw,False).splitlines())
        # Build the expensive history widgets only on first visit. Continue
        # recording the mission independently of the visible tab.
        timer=[None];cache=[None];mission_reader=SnapshotReader()
        latest_timer=[{}, "Waiting for flight data"]
        last_mission_render=[None];last_log_at=[0.]
        def draw_timer():
            if timer[0] is None:
                from AFC2TimerView import TimerView
                timer[0]=TimerView(pages["Mission Timer"],lambda:action(lambda:module_command("flight.stats.reset")))
            p,label=latest_timer
            if last_mission_render[0]!=(id(p),label):
                timer[0].update(p,label);last_mission_render[0]=(id(p),label)
        updatearea=ttk.LabelFrame(updates_parent,text="Supervisor updates",padding=6);updatearea.pack(fill="x",pady=4)
        ttk.Label(updatearea,text="Installed: "+VERSION).pack(anchor="w")
        import threading,queue
        from AFC2Upgrade import download,launch,launch_rollback
        import AFC2Packages as releases
        update_result=queue.Queue();update_busy=[False];available=[None];prepared=[None]
        update_text=tk.StringVar(value="Check for AFC 2.0 updates")
        ttk.Label(updatearea,textvariable=update_text,wraplength=740).pack(anchor="w")
        ttk.Label(updatearea,text="Install Update downloads and verifies the update, then restarts AFC 2.0 automatically. Stop all flight computers first.",wraplength=740).pack(anchor="w")
        update_buttons=ttk.Frame(updatearea);update_buttons.pack(fill="x")
        def update_notice(message):
            update_text.set(message);notify(message);s.log("Update · "+message)
        def background(fn,kind):
            if update_busy[0]:return
            update_busy[0]=s.whole_update=True
            update_text.set("Working…")
            def task():
                try:update_result.put((kind,fn(),None))
                except Exception as exc:update_result.put((kind,None,str(exc)))
            try:threading.Thread(target=task,daemon=True,name="AFC2-Update").start()
            except Exception as exc:
                update_busy[0]=s.whole_update=False
                update_notice("Update konnte nicht gestartet werden · "+str(exc))
        module_area=ttk.LabelFrame(modules_parent,text="Flight computer modules",padding=6);module_area.pack(fill="x",pady=4)
        ttk.Label(module_area,text="Add independent FC instances. Stop all FCs first. Only install trusted, checksum-verified module ZIPs.",wraplength=740).pack(anchor="w")
        module_status=tk.StringVar(value="Installed: "+", ".join(s.slot_ids))
        ttk.Label(module_area,textvariable=module_status,wraplength=740).pack(anchor="w")
        module_table=ttk.Frame(module_area);module_table.pack(fill="x",pady=6)
        module_signature=[None];module_status_vars={};module_buttons=[]
        def management_busy():
            return bool(s.workers or s.active or s.pending or s.updating or update_busy[0] or s.survey.job or any(v.busy for v in slot_updates.values()) or (s.broker and s.broker.gate.releasing))
        def update_page(slot):
            select("Configuration");choose_config(("updates",slot))
        def remove_widgets(slot):
            if selected[0]==slot:select("Configuration")
            choose_config(("modules",))
            for key in list(config_pages):
                if len(key)>1 and key[1]==slot:config_pages.pop(key).destroy()
            for key in list(central_live):
                if key[0]==slot:central_live.pop(key,None)
            tabs.pop(slot).destroy();pages.pop(slot).destroy();matrix_panels.pop(slot).destroy()
            for mapping in (labels,start_buttons,stop_buttons,views,fcstatus,matrix_start,matrix_stop,hard_buttons,matrix_hard,slot_settings,slot_updates,calibration_views,settings_transfers,channels):mapping.pop(slot,None)
            gear_buttons[:]=[g for g in gear_buttons if g.winfo_exists()]
            with web.lock:
                for mapping in (web.leases,web.image_leases,web.images_cache,web.views):mapping.pop(slot,None)
            for i,x in enumerate(s.slot_ids):
                tabs[x].grid_configure(row=i//4,column=i%4)
                matrix_panels[x].grid_configure(row=i//2,column=i%2)
            config_view.refresh();rebuild_config_nav();developer.refresh()
        def add_widgets(slot):
            channels[slot]=SlotChannel(s,slot,notify);pages[slot]=ttk.Frame(body)
            add_tab(slot);add_slot_widgets(slot)
            config_view.refresh();rebuild_config_nav();developer.refresh()
        def unload_click(slot):
            if management_busy():raise ValueError("Stop all FCs and finish updates first")
            if not web.executing and not messagebox.askyesno("Unload module","Unload "+slot_title(slot)+"? Program, settings and logs will be retained.",parent=root):return "Cancelled"
            s.unload_module(slot);remove_widgets(slot);refresh_modules();return "Unloaded "+slot_title(slot)
        def reload_click(slot):
            if management_busy():raise ValueError("Stop all FCs and finish updates first")
            s.reload_module(slot);add_widgets(slot);refresh_modules();return "Reloaded "+slot_title(slot)
        def delete_click(slot):
            if management_busy():raise ValueError("Stop all FCs and finish updates first")
            if web.executing:raise ValueError("Permanent removal is local only")
            if not messagebox.askyesno("Delete module and data","Permanently delete "+slot_title(slot)+" and its local logs, settings and calibration? This cannot be undone.",parent=root,icon="warning"):return "Cancelled"
            result=s.delete_unloaded_module(slot);refresh_modules();return result
        def refresh_modules():
            installed=tuple(s.slot_ids);inactive=s.unloaded()
            signature=(installed,inactive,tuple(s.version(x) for x in installed))
            if signature!=module_signature[0]:
                module_signature[0]=signature
                for child in module_table.winfo_children():child.destroy()
                module_status_vars.clear();module_buttons.clear()
                module_table.columnconfigure(1,weight=1)
                for col,label in enumerate(("Module","Module / version","Status","Actions")):ttk.Label(module_table,text=label,font=("Segoe UI",10,"bold")).grid(row=0,column=col,sticky="w",padx=4)
                for i,slot in enumerate(installed,1):
                    try:m=s.module(slot);name=m["name"]+" | "+(s.version(slot) or "--")
                    except Exception as exc:name="Invalid module: "+str(exc)
                    ttk.Label(module_table,text=s.slot_label(slot)).grid(row=i,column=0,sticky="w",padx=4,pady=3)
                    ttk.Label(module_table,text=name,wraplength=240).grid(row=i,column=1,sticky="w",padx=4)
                    var=tk.StringVar();module_status_vars[slot]=var;ttk.Label(module_table,textvariable=var).grid(row=i,column=2,sticky="w",padx=4)
                    bar=ttk.Frame(module_table);bar.grid(row=i,column=3,sticky="w")
                    ttk.Button(bar,text="Update",command=lambda slot=slot:update_page(slot)).pack(side="left",padx=2)
                    if slot in ("A","B"):ttk.Label(bar,text="Protected").pack(side="left",padx=2)
                    else:
                        btn=ttk.Button(bar,text="Unload",command=lambda slot=slot:action(lambda:unload_click(slot)));btn.pack(side="left",padx=2);btn._afc_web_confirm=True;module_buttons.append(btn)
                i=len(installed)+1
                ttk.Separator(module_table).grid(row=i,column=0,columnspan=4,sticky="ew",pady=8)
                ttk.Label(module_table,text="Unloaded modules (data retained)",font=("Segoe UI",10,"bold")).grid(row=i+1,column=0,columnspan=4,sticky="w")
                if not inactive:ttk.Label(module_table,text="None").grid(row=i+2,column=0,columnspan=4,sticky="w",padx=4)
                for n,slot in enumerate(inactive,i+2):
                    try:m=module_manifest(s.slots/slot,allow_legacy=False);name=m["name"]+" | "+m["version"]
                    except Exception as exc:name="Retained folder | "+str(exc)
                    ttk.Label(module_table,text=s.slot_label(slot)).grid(row=n,column=0,sticky="w",padx=4)
                    ttk.Label(module_table,text=name,wraplength=240).grid(row=n,column=1,sticky="w",padx=4)
                    ttk.Label(module_table,text="UNLOADED").grid(row=n,column=2,sticky="w",padx=4)
                    bar=ttk.Frame(module_table);bar.grid(row=n,column=3,sticky="w")
                    btn=ttk.Button(bar,text="Reload",command=lambda slot=slot:action(lambda:reload_click(slot)));btn.pack(side="left",padx=2);module_buttons.append(btn)
                    btn=ttk.Button(bar,text="Delete…",command=lambda slot=slot:action(lambda:delete_click(slot)));btn.pack(side="left",padx=2);btn._afc_web_local_only=True;module_buttons.append(btn)
            retained_services.clear();retained_services.update(inactive)
            set_changed(module_status,"Installed: "+str(len(installed))+" | Unloaded: "+str(len(inactive)))
            for slot,var in module_status_vars.items():set_changed(var,visual_state_for(s,slot))
            for btn in module_buttons:configure_changed(btn,state="disabled" if management_busy() else "normal")
        def install_module_archive(archive):
            if s.workers or s.pending or s.updating:raise ValueError("Stop all FCs before adding a module")
            slot=s.add_module(archive)
            add_widgets(slot);refresh_modules()
            select(slot);return "Added "+slot_title(slot)
        def add_navigation():
            if s.workers or s.pending or s.updating:raise ValueError("Stop all FCs first")
            background(lambda:download(s.root,"v"+VERSION),"add-module")
        def add_local_module():
            if s.workers or s.pending or s.updating or update_busy[0]:raise ValueError("Stop all FCs and finish updates first")
            archive=filedialog.askopenfilename(parent=root,title="Trusted single-file module package or ZIP + SHA256",filetypes=[("ZIP","*.zip")])
            if not archive:return "Cancelled"
            if not messagebox.askyesno("Trusted code","Install this trusted module? It contains executable Python code.",parent=root):return "Cancelled"
            return install_module_archive(Path(archive))
        module_row=ttk.Frame(module_area);module_row.pack(fill="x")
        add_nav=ttk.Button(module_row,text="Add navigation FC",command=lambda:action(add_navigation));add_nav.pack(side="left",padx=2)
        add_zip=ttk.Button(module_row,text="Add module ZIP",command=lambda:action(add_local_module));add_zip.pack(side="left",padx=2);add_zip._afc_web_local_only=True
        add_service={}
        retained_services=set(s.unloaded())
        def add_official(name):
            if management_busy():raise ValueError("Stop modules before changing the registry")
            if name in (*s.slot_ids,*s.unloaded()):raise ValueError("Bereits vorhanden · Modulverwaltung verwenden")
            def obtain():
                offer=releases.check_module(s.root,name,VERSION)
                return releases.fetch(s.root,offer)
            background(obtain,"add-service")
            module_status.set(name+" · GitHub-Paket wird geprüft")
        for name in ("SRS","VSS"):
            btn=ttk.Button(module_row,text=name+" installieren",command=lambda n=name:action(lambda:add_official(n)))
            btn._afc_web_local_only=True
            btn.pack(side="left",padx=2)
            add_service[name]=btn
        def check_update():
            if update_busy[0]:return
            available[0]=None
            background(lambda:releases.check_update(s.root,VERSION),"check")
        blocked_msg="Zum Installieren alle FCs und Dienste beenden und laufende Wartung abschließen."
        def install_update():
            if management_busy():notify(blocked_msg);return
            if not available[0]:return
            proposal=available[0]
            background(lambda:releases.fetch(s.root,proposal),"download")
        def install_local():
            if management_busy():notify(blocked_msg);return
            value=filedialog.askopenfilename(parent=root,title="Verified AFC 2.0 update ZIP",filetypes=[("ZIP","*.zip")])
            if value:finish_update(Path(value))
        def finish_update(archive,confirmed=False):
            if management_busy():
                update_notice(blocked_msg+(" Download behalten · "+str(archive) if archive else ""));return
            if not confirmed and not messagebox.askyesno("AFC 2.0 Update","Install verified update and restart AFC 2.0? Flight computers must remain stopped.",parent=root):return
            try:
                if management_busy():update_notice(blocked_msg);return
                if archive is None:launch_rollback(s.root)
                else:launch(s.root,archive)
            except Exception as exc:
                update_notice("Aktualisierung fehlgeschlagen · "+str(exc))
                return
            closing[0]=True
            finish_close()
        def rollback_all():
            if not messagebox.askyesno("AFC-Rückweg","Gesicherten Programmstand einschließlich Modulzuordnung wiederherstellen und AFC neu starten?",parent=root):return
            finish_update(None,confirmed=True)
        restore_btn=ttk.Button(update_buttons,text="Vorversion",command=lambda:action(rollback_all))
        restore_btn._afc_web_local_only=True
        restore_btn.pack(side="right",padx=2)
        rollback_available=(s.root/".afc2-updates/previous.json").is_file()
        check_btn=ttk.Button(update_buttons,text="Check for Updates",command=check_update);check_btn.pack(side="left",padx=2)
        install_btn=ttk.Button(update_buttons,text="Install Update",command=install_update);install_btn.pack(side="left",padx=2)
        local_btn=ttk.Button(update_buttons,text="Install local ZIP",command=install_local);local_btn.pack(side="left",padx=2);local_btn._afc_web_local_only=True
        quick_check=tk.Button(quickbar,text="⟳",font=("Segoe UI",14),bd=0,bg="#1c1c1c",fg="#bbbbbb",activebackground="#353535",command=check_update);quick_check.pack(side="left",padx=3)
        quick_install=tk.Button(quickbar,text="↓",font=("Segoe UI",14),bd=0,bg="#1c1c1c",fg="#666666",activebackground="#353535",command=install_update);quick_install.pack(side="left",padx=3)
        quick_check._afc_web_tooltip="Check for Updates";quick_install._afc_web_tooltip="Install Update"
        quick_install._afc_web_confirm=True;quick_install.configure(state="disabled")
        def tooltip(w):
            popup=[None]
            def show(_):
                if popup[0] is not None:return
                p=tk.Toplevel(w);p.wm_overrideredirect(True);p.wm_geometry("+%d+%d"%(w.winfo_rootx(),w.winfo_rooty()+w.winfo_height()))
                tk.Label(p,text=w._afc_web_tooltip,bg="#333333",fg="#eeeeee",padx=7,pady=3).pack();popup[0]=p
            def hide(_=None):
                if popup[0] is not None:popup[0].destroy();popup[0]=None
            w.bind("<Enter>",show);w.bind("<Leave>",hide);w.bind("<Destroy>",hide)
        tooltip(quick_check);tooltip(quick_install)
        for gear in gear_buttons:tooltip(gear)
        def poll_update():
            try:kind,value,error=update_result.get_nowait()
            except queue.Empty:return
            update_busy[0]=s.whole_update=False
            if error:
                if kind in ("check","download"):available[0]=None
                update_notice("Update · "+error)
                return
            if kind=="check":
                if value is not None and (not isinstance(value,dict) or not all(value.get(k) for k in ("tag","changes","sha256","commit"))):
                    available[0]=None
                    update_notice("Unvollständiges GitHub-Angebot · Installation gesperrt")
                    return
                available[0]=value
                update_notice("Verfügbar · "+value["tag"]+" · "+value["changes"] if value else "Aktuell")
            elif kind in ("add-module","add-service"):
                try:update_text.set(install_module_archive(value))
                except Exception as exc:update_text.set(str(exc));notify(exc)
            else:
                finish_update(value,confirmed=True)

        count=tk.StringVar();ttk.Label(frame,textvariable=count,wraplength=780).pack(anchor="w")
        ttk.Label(frame,textvariable=status,wraplength=780).pack(anchor="w",pady=3)
        last_mission=[0.];last_handover_progress=[""];last_log_error=[""]
        def refresh():
            try:
                # Control polling and update results always run, even during
                # window movement. Only expensive presentation work is deferred.
                poll_update()
                if closing[0]:return
                s.poll()
                resources.observe(s)
                s._painting={}
                paint()
                key=config_selected[0] if selected[0]=="Configuration" else None
                for slot in s.slot_ids:
                    if slot_updates[slot].busy or key==("updates",slot):
                        slot_updates[slot].refresh()
                    if key==("settings",slot) and slot in slot_settings:
                        slot_settings[slot].refresh()
                developer.refresh()
                try:
                    s.config.tick(s)
                    if selected[0]=="Configuration":
                        config_view.refresh();rebuild_config_nav()
                except Exception as exc:
                    error="Configuration: "+str(exc)
                    if getattr(s,"config_error",None)!=error:s.config_error=error;s.log(error)
                moving_now=time.monotonic()-last_move[0]<.20
                configure_changed(restore_btn,state="normal" if rollback_available and not management_busy() else "disabled")
                configure_changed(check_btn,state="disabled" if update_busy[0] else "normal")
                blocked=management_busy()
                configure_changed(install_btn,state="normal" if available[0] and not blocked else "disabled")
                configure_changed(local_btn,state="normal" if not blocked else "disabled")
                configure_changed(quick_check,state="disabled" if update_busy[0] else "normal",text=("◴","◷","◶","◵")[int(time.monotonic()*4)%4] if update_busy[0] else "⟳")
                configure_changed(quick_install,state="normal" if available[0] and not blocked and not update_busy[0] else "disabled",fg="#55db91" if available[0] and not blocked else "#ffab53" if available[0] else "#666666",disabledforeground="#ffab53" if available[0] and blocked else "#666666")
                quick_install._afc_web_tooltip=("Install "+available[0]["tag"]+(" · "+blocked_msg if blocked else "") if available[0] else "No update available")
                if selected[0]=="Configuration" and config_selected[0]:
                    key=config_selected[0]
                    if key[0]=="calibration":calibration_views[key[1]].refresh()
                    if key[0]=="settings-transfer":settings_transfers[key[1]].refresh()
                for slot in s.slot_ids:
                    w=s.workers.get(slot);ver=s.version(slot);state=state_for(s,slot)
                    visual=visual_state_for(s,slot)
                    set_changed(labels[slot],("STANDBY" if visual in ("READY","PASSIVE") else visual)+" | "+(ver or "--"))
                    reason=w.get("standby_reason") if w and visual in ("WAITING","PASSIVE") else None
                    set_changed(fcstatus[slot],s.slot_label(slot)+" | "+labels[slot].get()+(" | "+reason if reason else ""))
                    can_start=bool((slot!="VSS" or not s.survey.job) and not update_busy[0] and not w and (not s.pending or s.survey.can_rebind(slot)) and slot not in s.updating and not (s.path(slot)/".afc-updates/pending.json").exists() and ver and (s.survey.can_rebind(slot) or s.active or not s.workers or all(k in ("VSS",s.srs_slot()) for k in s.workers)))
                    can_stop=bool(w and state!="STOPPING" and (s.survey.involved(slot) or s.idle_service(slot) or
                                  not s.pending and (slot!=s.active or state=="ACTIVE" and all(k in (slot,s.srs_slot(),"VSS") for k in s.workers))))
                    for btn in (start_buttons[slot],matrix_start[slot]):configure_changed(btn,state="normal" if can_start else "disabled")
                    for btn in (stop_buttons[slot],matrix_stop[slot]):configure_changed(btn,state="normal" if can_stop else "disabled")
                    for btn in (hard_buttons[slot],matrix_hard[slot]):configure_changed(btn,state="normal" if w else "disabled")
                    key=config_selected[0]
                    live=selected[0]=="Configuration" and key and key[0]=="live" and key[1]==slot
                    if slot=="VSS":
                        if selected[0]=="VSS" or s.survey.job:views[slot].refresh()
                        continue
                    p=channels[slot].poll(selected[0]==slot or live or web.subscribed(slot),web.wants_images(slot))
                    if (selected[0]==slot or live) and not moving_now:
                        projection=central_live[(slot,key[2])] if live else views[slot]
                        try:
                            projection.show(p)
                            if s.module(slot)["type"]!=NAV_TYPE and not live:projection.show_previews(p)
                        except Exception as exc:
                            # A display error must never prevent supervisor,
                            # mission timer or lifecycle controls from updating.
                            error=slot_title(slot)+" display error: "+str(exc)
                            if getattr(projection,"last_error",None)!=error:
                                s.log(error);projection.last_error=error
                            notify(error)
                ready=bool(s.active and state_for(s,s.active)=="ACTIVE")
                targets=tuple(x for x in s.slot_ids if ready and s.compatible_target(s.active,x))
                configure_changed(target_combo,values=targets)
                if target_var.get() not in targets:target_var.set(targets[0] if targets else "")
                target=target_var.get();target_ready=bool(target and state_for(s,target)=="READY")
                set_changed(handover_source,"Active: "+(s.slot_label(s.active) if s.active else "none"))
                configure_changed(warm,state="normal" if ready and target_ready and not s.pending else "disabled")
                configure_changed(cold,state="normal" if ready and target and not s.pending else "disabled")
                holding=bool(s.pending and s.pending.get("kind")=="hold")
                if holding:
                    configure_changed(service_notice,text=s._hold_status()+" · Rücknahme lokal im Supervisor prüfen")
                    if not service_notice.winfo_manager():service_notice.pack(fill="x",pady=3)
                    if not resume_service.winfo_manager():resume_service.pack(fill="x",pady=3)
                else:
                    if resume_service.winfo_manager():resume_service.pack_forget()
                    communication=s.survey.communication()
                    if communication:
                        configure_changed(service_notice,text="\n".join(communication["lines"]))
                        if not service_notice.winfo_manager():service_notice.pack(fill="x",pady=3)
                    elif service_notice.winfo_manager():service_notice.pack_forget()
                configure_changed(resume_service,state="normal" if holding else "disabled")
                configure_changed(abort,text="Modulauftrag stoppen" if s.pending and s.pending["kind"] in ("hold","srs","vss") else "Cancel pending warm handover",
                                  state="normal" if s.pending and (s.pending["kind"] in ("hold","srs","vss") or s.pending["kind"]=="warm" and s.pending["phase"]!="TRANSFERRED") else "disabled")
                paint_commands(ready)
                configure_changed(shutdown,state="normal" if s.survey.tx or ready and not s.pending and all(k in (s.active,s.srs_slot(),"VSS") for k in s.workers) else "disabled")
                for name,btn in add_service.items():
                    configure_changed(btn,state="disabled" if management_busy() or name in s.slot_ids or name in retained_services else "normal")
                for btn in (add_nav,add_zip):configure_changed(btn,state="disabled" if management_busy() else "normal")
                if selected[0]=="Configuration" and key==("modules",):refresh_modules()
                mission=mission_reader.get(s.workers[s.active]["session"]/"mission.json") if ready and selected[0]=="Main" and not moving_now else None
                if mission is not None or not ready:
                    mission=mission or {};ship=mission.get("ship",{})
                    set_changed(flightmode,(s.slot_label(s.active) if s.active else "NONE")+" | "+str(mission.get("mode","--"))+" | "+str(ship.get("cur_star_system") or "--")+" → "+str(ship.get("target") or "--"))
                reason=s.handover_progress()
                if reason!=last_handover_progress[0]:
                    last_handover_progress[0]=reason
                    if reason and not (s.pending or {}).get("check"):s.log("Handover: "+reason)
                set_changed(count,"Active: "+(s.slot_label(s.active) if s.active else "NONE")+" | Successful switches: "+str(s.switch_count)+" | "+(s.pending["phase"]+" | "+reason if s.pending else ""))
                set_changed(webstatus,web.status)
                set_changed(logstatus,logs.status)
                log_error=logs.status if "unavailable:" in logs.status or "retry:" in logs.status else ""
                if log_error!=last_log_error[0]:
                    last_log_error[0]=log_error
                    if log_error:s.log("Central logs: "+log_error)
                if s.notice:notify(s.notice);s.notice=""
                now=time.time()
                if now-last_mission[0]>=1 and not moving_now:
                    if cache[0] is None:cache[0]=MissionCache(s.root)
                    latest_timer[:]=cache[0].update(s,now);last_mission[0]=now
                    # Reuse the same fresh, active-only identity selection as the web header.
                    set_changed(commander_text,commander_label(web.header_status()["commander"]))
                if selected[0]=="Mission Timer" and not moving_now:draw_timer()
                if selected[0]=="Data Bus" and not moving_now:
                    if bus_view[0] is None:bus_view[0]=BusView(pages["Data Bus"])
                    bus_view[0].update(s,now)
                if selected[0]=="Main" and not moving_now and now-last_log_at[0]>=2:
                    last_log_at[0]=now
                    draw_log()
                if first_boot[0]:
                    from AFC2Upgrade import startup_receipt
                    startup_receipt(s.root,VERSION,s.slot_ids)
                    first_boot[0]=False
                    root.after_idle(s.modes.start_services)
            except Exception as exc:
                notify("Supervisor error: "+str(exc))
                if getattr(s,"_ui_failure",None)!=str(exc):
                    s._ui_failure=str(exc)
                    s.log("Supervisor error: "+s._ui_failure)
                if first_boot[0]:
                    closing[0]=True
                    finish_close()
            finally:s._painting=None
        slow_refresh_at=[0.];closing=[False]
        def tick():
            if closing[0]:return
            started=time.monotonic()
            refresh()
            if closing[0]:return
            if time.monotonic()-last_move[0]>=.20:
                try:web.tick()
                except Exception as exc:
                    error="Supervisor Web: "+str(exc)
                    if getattr(web,"last_tick_error",None)!=error:
                        web.last_tick_error=error;s.log(error)
            elapsed=time.monotonic()-started
            if elapsed>.10 and started-slow_refresh_at[0]>=10:
                slow_refresh_at[0]=started;s.log("UI refresh slow: %.0f ms | tab %s"%(elapsed*1000,selected[0]))
            root.after(250,tick)
        def finish_close():
            for service in (resources,web,logs,s.broker,s.bus):
                if service:
                    try:
                        if service is web:service.stop()
                        else:service.close()
                    except Exception as exc:s.log("Shutdown service: "+str(exc))
            root.destroy()
        def close_progress(deadline):
            try:s.poll()
            except Exception as exc:s.log("Shutdown poll: "+str(exc))
            if s.survey.job:
                s.survey.reap_transfer()
                if s.survey.job and not s.workers:
                    root.after(100,lambda:close_progress(deadline))
                    return
            if not s.workers:
                if s.broker and s.broker.gate.releasing:
                    notify("AFC wartet auf bestätigtes Loslassen der eigenen Eingaben")
                    root.after(100,lambda:close_progress(deadline))
                    return
                finish_close()
                return
            if time.monotonic()>=deadline:
                for slot in list(s.workers):
                    try:s.hard_stop(slot)
                    except Exception as exc:s.log("Final "+slot_title(slot)+" kill failed: "+str(exc))
                try:s.poll()
                except Exception as exc:s.log("Shutdown poll: "+str(exc))
                if "VSS" in s.workers or s.survey.job:
                    notify("VSS · Eingaben gesperrt. Erfahrungen und Transfer werden abgeschlossen.")
                    root.after(350,lambda:close_progress(time.monotonic()+2))
                    return
                if s.workers:s.log("Closing with unconfirmed FC exit; input authority revoked")
                finish_close();return
            root.after(100,lambda:close_progress(deadline))
        def close():
            if closing[0]:return
            if s.updating-({"VSS"} if s.survey.job else set()) or update_busy[0]:
                messagebox.showwarning("AFC 2.0","Finish FC file updates before closing.",parent=root)
                return
            if s.survey.job:
                if not messagebox.askyesno("VSS","Den laufenden privaten Datentransfer abbrechen und AFC schließen?",parent=root):
                    return
                s.survey.cancel_transfer()
            closing[0]=True
            if s.workers or s.survey.job or (s.broker and s.broker.gate.releasing):
                notify("AFC wird beendet · sichere Freigabe und Abschluss laufen …")
                s.begin_shutdown()
                for btn in (*start_buttons.values(),*matrix_start.values(),*stop_buttons.values(),*matrix_stop.values(),warm,cold,abort,shutdown):btn.configure(state="disabled")
                root.after(100,lambda:close_progress(time.monotonic()+SHUTDOWN_GRACE+2))
            else:finish_close()
        install_btn._afc_web_confirm=True
        local_btn._afc_web_local_only=True
        for child in logbar.winfo_children():child._afc_web_local_only=True
        root.protocol("WM_DELETE_WINDOW",close)
        for btn in (shutdown,abort,install_btn,warm,cold,*stop_buttons.values(),*matrix_stop.values(),*hard_buttons.values(),*matrix_hard.values()):btn.configure(state="disabled")
        first_boot=[(s.root/".afc2-updates/first-start.json").is_file()]
        select("Main");root.deiconify();root.after(100,tick)
        if not first_boot[0]:root.after_idle(s.modes.start_services)
        root.after_idle(lambda:s.log("UI initial layout: %.0f ms (from gui entry)"%((time.perf_counter()-started)*1000)))
        if web.enabled:
            def start_web():
                try:web.start()
                except Exception as exc:web.status="Web unavailable: "+str(exc);s.log(web.status)
            root.after(350,start_web)
        root.mainloop()

if __name__=="__main__":gui()
