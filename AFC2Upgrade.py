"""AFC 2.0 offline program update: verified ZIP, existing Python, no config/log migration.
Both workers and supervisor must be stopped. Backups and an interrupted-update
pointer are retained, and application files are restored on failure.
"""
import argparse,hashlib,json,os,re,shutil,subprocess,sys,tempfile,time
from pathlib import Path
from contextlib import contextmanager,ExitStack
import zipfile,ctypes
REPO="styxstar/EDAPGui-AFC-2"
ROOT_FILES=('AFC2Packages.py','AFC2SubMode.py','AFC2Survey.py','AFC2SurveyGate.py','AFC2SurveyFlight.py','AFC2SurveyCoordinator.py','AFC2SurveyStats.py','AFC2SurveyPanel.py','AFC2VSSRuntime.py','AFC2SurveyDeadline.py',
 "AFCAlphaSupervisor.py","AFCAlphaChild.py","AFC2Control.py","AFC2Logs.py",
 "AFC2Registry.py","AFC2NativeUI.py","AFC2TimerView.py","AFC2UiBridge.py","AFC2Observation.py","AFC2OSD.py","AFC2SRS.py","AFC2RecoveryPolicy.py","AFC2ArrivalRecovery.py","AFC2Upgrade.py","EDAPFlightStats.py","AFC2Web.py","AFC2Diagnostics.py","AFC2Config.py","AFC2ConfigView.py","AFC2Portable.py","Install-AFC2-Runtime.ps1","EDAPWebMirror.py","EDAPWebDesktop.py","EDAPDiagnosticFiles.py",
 "EDAPUpdater.py","EDAPProgramSettings.py","directinput.py","AFC-Desktop-0.1.0.ico",
 "Start-AFC-2.0-Alpha.bat","AFC-2.0-Alpha-README.md","AFC2SetupPrepare.py","AFC2-Upgrade.ps1")
def alpha(value):
    m=re.fullmatch(r"v?2\.0\.0-alpha\.(\d+)",value)
    if not m:raise ValueError("Invalid AFC 2.0 alpha version")
    return int(m[1])
def latest():
    from EDAPUpdater import gh
    rows=json.loads(gh("release","list","--repo",REPO,"--limit","50","--json","tagName,isDraft,isPrerelease"))
    tags=[r["tagName"] for r in rows if not r["isDraft"] and re.fullmatch(r"v2\.0\.0-alpha\.\d+",r["tagName"])]
    if not tags:raise RuntimeError("No compatible AFC 2.0 releases")
    return max(tags,key=alpha)
def download(root,tag):
    from EDAPUpdater import gh
    alpha(tag)
    work=Path(tempfile.mkdtemp(prefix="download-",dir=state_dir(root)))
    try:
        gh("release","download",tag,"--repo",REPO,"--pattern","AFC-update.zip*","--dir",str(work))
        verify(work/"AFC-update.zip")
        return work/"AFC-update.zip"
    except BaseException:shutil.rmtree(work,ignore_errors=True);raise
def state_dir(root):
    p=Path(root)/".afc2-updates";p.mkdir(exist_ok=True)
    if p.is_symlink() or p.resolve().parent!=Path(root).resolve():raise ValueError("Unsafe update directory")
    return p
def verify(archive):
    archive=Path(archive)
    expected=archive.with_name(archive.name+".sha256").read_text(encoding="utf-8-sig").split()[0].lower()
    if not re.fullmatch(r"[a-f0-9]{64}",expected) or hashlib.sha256(archive.read_bytes()).hexdigest()!=expected:raise ValueError("SHA256 mismatch")
def target(root,name):
    # Windows temporary paths can use short names or a different case.
    # Canonicalize the trusted base before the containment comparison.
    root=Path(root).resolve()
    if not isinstance(name,str) or not name or "\\" in name or ":" in name or any(q in ("",".","..") for q in name.split("/")):raise ValueError("Unsafe update path")
    p=root.joinpath(*name.split("/"))
    if root not in p.resolve().parents or any(q.is_symlink() for q in (p,*p.parents) if q!=root and root in q.parents):raise ValueError("Unsafe update path")
    return p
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


@contextmanager
def windows_mutex(name):
    if sys.platform != "win32":
        raise RuntimeError("The live supervisor requires Windows.")
    from ctypes import wintypes
    k=ctypes.WinDLL("kernel32",use_last_error=True)
    k.CreateMutexW.argtypes=[ctypes.c_void_p,wintypes.BOOL,wintypes.LPCWSTR]
    k.CreateMutexW.restype=wintypes.HANDLE
    k.CloseHandle.argtypes=[wintypes.HANDLE]
    k.CloseHandle.restype=wintypes.BOOL
    handle=k.CreateMutexW(None,False,name)
    error=ctypes.get_last_error()
    if not handle:raise ctypes.WinError(error)
    try:
        if error==183:raise RuntimeError("AFC mutex already held: "+name)
        yield
    finally:
        k.CloseHandle(handle)

def valid_slot(value):
    return isinstance(value,str) and bool(re.fullmatch(r"[A-Z][A-Z0-9_-]{0,15}",value)) and value not in {"CON","PRN","AUX","NUL",*(f"COM{i}" for i in range(1,10)),*(f"LPT{i}" for i in range(1,10))}
def installed_slots(root):
    # Standalone duplicate of registry envelope; never import installed program files.
    path=Path(root)/"afc2-modules.json"
    if not path.exists():return ("A","B")
    data=json.loads(path.read_text(encoding="utf-8"))
    slots=data.get("slots") if isinstance(data,dict) and data.get("protocol")==1 else None
    if not isinstance(slots,list) or not 1<=len(slots)<=32 or not all(valid_slot(x) for x in slots) or len(set(slots))!=len(slots):raise ValueError("Invalid FC registry")
    return tuple(slots)
def navigation_slot(root,slot):
    base=Path(root)/"flight-computers"/slot;path=base/"docs/AFC-module.json"
    if path.is_file():
        try:
            m=json.loads(path.read_text(encoding="utf-8"))
            return m.get("type")=="afc.navigation"
        except (OSError,ValueError,TypeError,AttributeError):return False
    # A/B are migrated legacy navigation slots. Unknown added types stay untouched.
    return slot in ("A","B") or (base/"EDAPGui.py").is_file()
@contextmanager
def update_guard(root):
    with ExitStack() as stack:
        for name in ("AFC2AlphaSupervisor","AFC2AlphaFlightComputer",*("AFC2AlphaFlightComputer"+slot for slot in installed_slots(root))):
            stack.enter_context(windows_mutex("Local\\"+name))
        if running_flight_processes():raise RuntimeError("Close all AFC flight computers first")
        yield
def atomic_copy(source,dest):
    dest.parent.mkdir(parents=True,exist_ok=True)
    fd,tmp=tempfile.mkstemp(dir=dest.parent);os.close(fd)
    try:shutil.copy2(source,tmp);os.replace(tmp,dest)
    finally:
        if os.path.exists(tmp):os.unlink(tmp)
def atomic_json(path,data):
    fd,tmp=tempfile.mkstemp(dir=path.parent);os.close(fd)
    try:Path(tmp).write_text(json.dumps(data),encoding="utf-8");os.replace(tmp,path)
    finally:
        if os.path.exists(tmp):os.unlink(tmp)
def read_json(path):
    value=json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(value,dict):raise ValueError("Invalid recovery manifest")
    return value
def package_version(archive):
    with zipfile.ZipFile(archive) as z:
        info=z.getinfo("EDAPGui.py")
        if info.file_size>2_000_000:raise ValueError("Invalid GUI source size")
        gui=z.read(info).decode("utf-8")
    match=re.search(r'^EDAP_VERSION = "AFC (\d+\.\d+\.\d+) ',gui,re.M)
    if not match or "AFC_ALPHA_SLOT_PROTOCOL = 1" not in gui:raise ValueError("Not an AFC 2.0 package")
    return match.group(1)
def validate_verified(archive,stage,engine,state):
    # Only use validation code from the verified target archive.
    with tempfile.TemporaryDirectory(prefix="validator-",dir=state) as d:
        helper=Path(d)
        with zipfile.ZipFile(archive) as z:
            for name in ("EDAPUpdater.py","AFC2Config.py","EDAPProgramSettings.py","AFC2Control.py","AFC2Registry.py"):
                entry=z.getinfo(name)
                if entry.file_size>2_000_000:raise ValueError("Oversized validation helper")
                data=z.read(entry);compile(data,name,"exec");(helper/name).write_bytes(data)
        script=helper/"validate-package.py"
        script.write_text('import sys,json\nfrom pathlib import Path\nsys.path.insert(0,str(Path(__file__).parent))\nfrom EDAPUpdater import validate\nprint(json.dumps(validate(Path(sys.argv[1]),Path(sys.argv[2]),sys.argv[3])))\n',encoding="utf-8")
        result=subprocess.run([sys.executable,"-I",str(script),str(archive),str(stage),engine],cwd=str(helper),capture_output=True,text=True,encoding="utf-8",errors="replace",timeout=120,creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
        if result.returncode:raise ValueError("Package validation failed: "+result.stderr[-4000:])
        return json.loads(result.stdout)
# Bootstrapped by previously installed supervisors. Do not import code from
# the running installation to migrate the registry or validate program files.
SERVICES={"SRS":"afc.star-recovery-test","VSS":"afc.vss"}
SETTINGS=("afc2-configuration.json","afc2-autostart.json")
REGISTRY="afc2-modules.json"
OVERLAY="afc2-vss/aktiv.json"


def _registry(root):
    active=installed_slots(root)
    data=read_json(root/REGISTRY) if (root/REGISTRY).exists() else {"protocol":1,"slots":list(active)}
    inactive=data.get("unloaded",[])
    if (not isinstance(inactive,list) or len(inactive)>32 or len(set(inactive))!=len(inactive)
            or not all(valid_slot(k) and k not in active and k not in ("A","B") for k in inactive)):
        raise ValueError("Invalid unloaded registry")
    return data,active+tuple(inactive)


def _service_layout(root,slots):
    found={}
    for slot in slots:
        folder=target(root,"flight-computers/"+slot)
        if folder.resolve()!=folder or not folder.is_dir():
            raise ValueError("Ungültiges Modulverzeichnis "+slot)
        if (folder/".afc-updates/pending.json").exists():
            raise RuntimeError("Recover interrupted module update before migration")
        path=target(folder,"docs/AFC-module.json")
        m=read_json(path) if path.is_file() else {}
        for name,kind in SERVICES.items():
            if m.get("type")!=kind:
                if slot==name:raise ValueError("Reservierter Name belegt · "+slot)
                continue
            if (name in found or slot in ("A","B") or (name=="VSS" and slot!=name)
                    or m.get("entrypoint")!=("StarRecoveryModule.py" if name=="SRS" else "VSSWorker.py")
                    or not (folder/m["entrypoint"]).is_file()):
                raise ValueError("Doppeltes oder unbestätigtes Zusatzmodul · "+name)
            found[name]=slot
    if "SRS" in found and found["SRS"]!="SRS":
        dest=root/"flight-computers/SRS"
        if os.path.lexists(dest):raise ValueError("SRS-Ziel bereits belegt")
    return found


def _renamed(data,filename,source,dest):
    if filename==REGISTRY:
        for key in ("slots","unloaded"):
            if key in data:data[key]=[dest if v==source else v for v in data[key]]
        return data
    sections=([data] if filename==SETTINGS[1] else
              [data.get(k,{}) for k in ("backups","backup_contract","local_pending","quarantined")])
    for section in sections:
        if not isinstance(section,dict):raise ValueError("Ungültige Einstellungen")
        if source in section:
            if dest in section:raise ValueError("Doppelte SRS-Einstellungen")
            section[dest]=section.pop(source)
    return data


def _program_version(value):
    if not isinstance(value,str) or not re.fullmatch(r"\d+\.\d+\.\d+",value):
        raise ValueError("Ungültige Modulversion")
    return tuple(map(int,value.split(".")))


def _navigation(root,stage,paths,slots,new,engine,plan):
    """Cover existing navigation engines and retire outdated per-slot rollback pointers."""
    versions={}
    for slot in slots:
        if not navigation_slot(root,slot):
            continue
        base="flight-computers/"+slot+"/"
        host=target(root,base+"AFCAlphaSupervisor.py")
        if host.is_file():
            marker=re.search(r'^VERSION="(2\.0\.0-alpha\.\d+)"',host.read_text(encoding="utf-8-sig"),re.M)
            if marker and alpha(marker[1])>alpha(new):
                raise ValueError("Neuerer Flight Computer in "+slot)
        module=target(root,base+"docs/AFC-module.json")
        if module.is_file() and _program_version(read_json(module)["version"])>_program_version(engine):
            raise ValueError("Neuerer Navigationsstand in "+slot)
        for name in paths:
            plan[base+name]=stage/name
        pointer=base+".afc-updates/previous.json"
        if target(root,pointer).is_file():
            plan[pointer]=None
        versions[slot]=engine
    return versions


def _services(root,stage,archive,new,plan):
    registry,order=_registry(root)
    existing=_service_layout(root,order)
    record={"slots":list(order),"from":existing.get("SRS","SRS"),"registry":registry,
            "settings":{},"services":existing,"versions":{}}
    # Keep extraction under the stage, but out of the verified navigation list.
    work=stage/".services"
    work.mkdir()
    with zipfile.ZipFile(archive) as z:
        if alpha(new)>=49:
            info=read_json(stage/"docs/AFC2-release.json")
            if (info["tag"]!="v"+new or info["version"]!=new or info["name"]!="AFC"
                    or not re.fullmatch("[a-f0-9]{40}",info["commit"])):
                raise ValueError("AFC release not identified")
        else:
            return record
        for name,kind in SERVICES.items():
            source=work/(name+".zip")
            for suffix in (".zip",".zip.sha256"):
                entry=z.getinfo("services/"+name+suffix)
                if entry.file_size>(120_000_000 if suffix==".zip" else 512):
                    raise ValueError("Oversized module bundle")
                with z.open(entry) as src,(work/(name+suffix)).open("xb") as file:
                    shutil.copyfileobj(src,file)
            verify(source)
            place=work/name
            place.mkdir()
            check=('import sys,json\nfrom pathlib import Path\nsys.path.insert(0,sys.argv[1])\n'
                   'from AFC2Registry import validate_archive\nfrom AFC2Survey import program_payload\n'
                   'dst=Path(sys.argv[3]);m,paths=validate_archive(Path(sys.argv[2]),dst)\n'
                   'program_payload(dst,dst,m);print(json.dumps([m,paths]))\n')
            res=subprocess.run([sys.executable,"-B","-I","-X","utf8","-c",check,str(stage),str(source),str(place)],
                cwd=work,capture_output=True,text=True,encoding="utf-8",errors="replace",timeout=120,
                creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
            if res.returncode:raise ValueError("Modulprüfung "+name+" · "+res.stderr[-2500:])
            module,paths=json.loads(res.stdout)
            stamp=read_json(place/"docs/AFC2-release.json")
            if (module["type"]!=kind or stamp.get("version")!=module["version"] or stamp.get("name")!=name
                    or stamp.get("commit")!=info["commit"] or stamp.get("tag")!=info["tag"]):
                raise ValueError("Modul oder Commit passt nicht zu AFC")
            if name not in existing:continue
            slot=existing[name]
            base="flight-computers/"+slot+"/"
            old=read_json(target(root,base+"docs/AFC-module.json"))
            if _program_version(old["version"])>_program_version(module["version"]):
                raise ValueError("Neueres Einzelmodul installiert · "+name)
            record["versions"][name]=module["version"]
            for rel in paths:plan[base+rel]=target(place,rel)
            # A pre-migration slot rollback must never restore a worker with
            # an obsolete contract. Preserve its pointer in the same backup.
            prev=base+".afc-updates/previous.json"
            if target(root,prev).is_file():plan[prev]=None
    source=record["from"]
    if source!="SRS":
        for key in (*SETTINGS,REGISTRY):
            path=target(root,key)
            if not path.is_file():continue
            old=read_json(path)
            changed=_renamed(read_json(path),key,source,"SRS")
            if changed!=old:
                dest=work/key
                atomic_json(dest,changed)
                plan[key]=dest
                record["settings"][key]=changed
    active=target(root,OVERLAY)
    if active.is_file():
        mark=read_json(active)
        if "VSS" not in existing or mark.get("status")!="installiert" or not re.fullmatch(
                r"[a-f0-9]{64}",mark.get("manifest","")):
            raise RuntimeError("Ungeklärter Stand der bisherigen VSS-Einrichtung")
        plan[OVERLAY]=None
    return record


def _move_srs(root,record,reverse=False):
    key=record.get("from","SRS")
    if key=="SRS":return
    if (not valid_slot(key) or key in ("A","B","VSS") or key not in record["slots"]
            or record.get("services",{}).get("SRS")!=key):
        raise ValueError("Invalid service migration")
    old=target(root,"flight-computers/"+key)
    new=target(root,"flight-computers/SRS")
    src,dst=(new,old) if reverse else (old,new)
    if reverse and not os.path.lexists(src) and dst.is_dir():return
    if (not src.is_dir() or src.resolve()!=src or os.path.lexists(dst)
            or read_json(src/"docs/AFC-module.json").get("type")!=SERVICES["SRS"]):
        raise ValueError("Unklare SRS-Zuordnung")
    src.rename(dst)


def _restore(root,backup,manifest,record):
    allowed=set(record["slots"])
    for name in manifest:
        parts=name.split("/")
        if (type(manifest[name]) is not bool or not (name in ROOT_FILES or name in (*SETTINGS,REGISTRY,OVERLAY,"AFC2-Install-OK")
            or (len(parts)>=3 and parts[0]=="flight-computers" and valid_slot(parts[1]) and parts[1] in allowed
                and parts[2].lower() not in ("configs","logs","waypoints","venv")
                and (not any(x.startswith(".") for x in parts) or parts[2:]==[".afc-updates","previous.json"])))):
            raise ValueError("Unsafe rollback entry")
        target(root,name)
        if manifest[name] and not target(backup/"files",name).is_file():
            raise ValueError("Unvollständige Rücksicherung · "+name)
        if manifest[name] and "hashes" in record and (
                record["hashes"].get(name)!=fingerprint(target(backup/"files",name))):
            raise ValueError("Fehlerhafte Rücksicherung · "+name)
    _move_srs(root,record,True)
    for name,existed in manifest.items():
        dest=target(root,name)
        if name in SETTINGS and dest.exists() and name in record["settings"]:
            current=read_json(dest)
            if current!=record["settings"][name]:
                atomic_json(dest,_renamed(current,name,"SRS",record["from"]))
                continue
        if existed:
            expected=record.get("hashes",{}).get(name)
            if expected and dest.is_file() and fingerprint(dest)==expected:continue
            atomic_copy(target(backup/"files",name),dest)
            if expected and fingerprint(dest)!=expected:raise OSError("Rückweg · "+name)
        else:dest.unlink(missing_ok=True)


def _reinstate(previous,backup,record):
    if previous.is_file() and read_json(previous).get("backup")!=backup.name:
        return
    if "earlier" in record:
        atomic_json(previous,record["earlier"])
    else:
        previous.unlink(missing_ok=True)


def restore(root,backup,manifest):
    tx=Path(backup)/"transaction.json"
    if tx.is_file():return _restore(Path(root).resolve(),Path(backup).resolve(),manifest,read_json(tx))
    root=Path(root).resolve();backup=Path(backup).resolve()
    for name,existed in manifest.items():
        parts=name.split('/')
        if type(existed) is not bool or (name not in ROOT_FILES and name!='AFC2-Install-OK' and (len(parts)<3 or parts[0]!='flight-computers' or parts[1] not in installed_slots(root) or parts[2] in ('configs','logs','waypoints','venv') or any(q.startswith('.') for q in parts))):raise ValueError('Unsafe recovery entry')
        dest=target(root,name)
        if existed:atomic_copy(target(backup/"files",name),dest)
        else:dest.unlink(missing_ok=True)


LAUNCHER="AFC2Portable.py"


def fingerprint(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream,"sha256").hexdigest()


def space_for(root,plan):
    # Stage and download already exist. Reserve the complete backup plus
    # positive growth, the largest atomic copy and temporary metadata.
    total=largest=0
    for name,src in plan.items():
        dest=target(root,name)
        n=dest.stat().st_size if dest.is_file() else 0
        m=src.stat().st_size if src is not None else 0
        total+=max(n,m)
        largest=max(largest,n,m)
    required=total+largest+4*1024*1024
    if shutil.disk_usage(root).free<required:
        raise OSError("Nicht genügend Speicher für Programmaustausch und vollständigen Rückweg")


def _finish_launcher(root,state,backup,ref):
    # Keep the new, recovery-capable entry point until the very last write.
    # A crash after pending is cleared only requires restoring the launcher.
    hold=state/"launcher.json"
    backup_file=target(backup/"files",LAUNCHER)
    if ref.get("old_launcher"):
        if fingerprint(backup_file)!=ref["old_launcher"]:
            raise ValueError("Gesicherter Starter ist unvollständig")
        atomic_json(hold,ref)
    (state/"first-start.json").unlink(missing_ok=True)
    (state/"pending.json").unlink(missing_ok=True)
    (state/"booting.json").unlink(missing_ok=True)
    if ref.get("old_launcher"):
        atomic_copy(backup_file,target(root,LAUNCHER))
    hold.unlink(missing_ok=True)


def _rollback_files(root,backup,manifest,record,ref):
    state=state_dir(root)
    if ref.get("old_launcher"):
        if not manifest.get(LAUNCHER) or fingerprint(target(backup/"files",LAUNCHER))!=ref["old_launcher"]:
            raise ValueError("Gesicherter Starter ist unvollständig")
        manifest={k:v for k,v in manifest.items() if k!=LAUNCHER}
    restore(root,backup,manifest)
    _reinstate(state/"previous.json",backup,record)
    _finish_launcher(root,state,backup,ref)


def startup_receipt(root,version,slots):
    """Called only from the first successful complete Tk refresh, before autostart."""
    state=state_dir(root)
    pending=state/"first-start.json"
    if not pending.is_file():return
    ref=read_json(pending)
    if (version!=ref.get("new") or ref!=read_json(state/"previous.json")
            or (root/"AFC2-Install-OK").read_text("utf-8-sig").strip()!=version
            or (state/"pending.json").exists()):
        raise RuntimeError("Startquittung passt nicht zum Programmstand")
    receipt=dict(backup=ref["backup"],pid=os.getpid(),version=version,at=time.time(),slots=list(slots))
    atomic_json(state/"gui-ready.json",receipt)
    pending.unlink()
    (state/"booting.json").unlink(missing_ok=True)


def _restart(root,version=None):
    state=state_dir(root)
    python=Path(sys.executable).with_name("pythonw.exe")
    cmd=[str(python),"-B",str(root/LAUNCHER),"--launch"]
    def spawn():
        # A failed first boot must return to the supervising update process
        # before showing any modal error. The runner reports the failure.
        env=os.environ.copy()
        if version and (state/"first-start.json").is_file():env["AFC2_UPGRADE_PARENT"]=str(root)
        return subprocess.Popen(cmd,cwd=str(root),stdin=subprocess.DEVNULL,env=env,
            creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
    if not version:
        spawn()
        return
    ref=read_json(state/"first-start.json")
    try:
        process=spawn()
        started=time.monotonic()
        notified=False
        while True:
            if not (state/"first-start.json").exists():
                info=read_json(state/"gui-ready.json")
                if info.get("backup")==ref["backup"] and info["version"]==version:
                    print("AFC GUI bereit",version,"PID",info["pid"],"Module",info["slots"],flush=True)
                    return
            if process.poll() is not None:
                raise RuntimeError("Erststart ohne bestätigte AFC-Oberfläche")
            if not notified and time.monotonic()-started>45:
                print("Erststart noch nicht quittiert. Keine erzwungene Prozessbeendigung.",flush=True)
                notified=True
            time.sleep(.2)
    except Exception:
        if (("process" not in locals() or process.poll() is not None) and (state/"first-start.json").exists() and
                read_json(state/"previous.json")==ref):
            with update_guard(root):
                recover(root,True)
            print("Erststart fehlgeschlagen, vollständige Rückkehr auf",ref["old"],flush=True)
            spawn()
        raise




def apply(root,archive,repair=False,verify_start=False):
    root=Path(root).resolve();archive=Path(archive).resolve();state=state_dir(root);pending=state/"pending.json"
    if running_flight_processes():raise RuntimeError("Close all flight computers and all legacy AFC instances first")
    if any((state/key).exists() for key in ("pending.json","launcher.json","first-start.json")):
        raise RuntimeError("Interrupted update: recover first")
    marker=root/"AFC2-Install-OK"
    slots=installed_slots(root)
    if not marker.is_file() or not all((root/"flight-computers"/k).is_dir() for k in slots):
        raise ValueError("Select the installed AFC 2.0 folder")
    if any((root/"flight-computers"/k/".afc-updates/pending.json").exists() for k in slots):raise RuntimeError("Recover interrupted FC update first")
    old=marker.read_text(encoding="utf-8-sig").strip()
    verify(archive);engine=package_version(archive)
    with tempfile.TemporaryDirectory(prefix="stage-",dir=state) as d:
        stage=Path(d);paths=validate_verified(archive,stage,engine,state)
        code=(stage/"AFCAlphaSupervisor.py").read_text(encoding="utf-8")
        m=re.search(r'^VERSION="(2\.0\.0-alpha\.\d+)"',code,re.M)
        if not m or alpha(m[1])<alpha(old) or (alpha(m[1])==alpha(old) and not repair):raise ValueError("Update must be newer; same-version reinstall requires repair")
        new=m[1]
        if "AFC_ALPHA_UNIFIED_UI = 1" not in (stage/"EDAPGui.py").read_text(encoding="utf-8"):
            raise ValueError("Missing unified frontend protocol")
        if not all((stage/name).is_file() for name in ROOT_FILES):raise ValueError("Incomplete supervisor update")
        # Never copy configs, waypoints, logs or learned state; validate() supplies an allowlist.
        plan={name:stage/name for name in ROOT_FILES}
        # Alpha 42 declares a supervisor-only upgrade for existing Alpha 41+.
        # Older installations still get the normal complete navigation upgrade.
        declaration=stage/"docs/AFC2-supervisor-only.json"
        root_only=False
        if declaration.is_file():
            spec=read_json(declaration)
            if spec!={"supervisor":new,"minimum":"2.0.0-alpha.41","engine":"0.1.71"} or engine!=spec["engine"]:raise ValueError("Invalid supervisor-only declaration")
            root_only=alpha(old)>=alpha(spec["minimum"])
        updated=_navigation(root,stage,paths,() if root_only else slots,new,engine,plan)
        transaction=_services(root,stage,archive,new,plan)
        transaction["versions"].update(updated)
        # Keep the older return point available after an interrupted new update.
        previous=state/"previous.json"
        if previous.is_file():
            transaction["earlier"]=read_json(previous)
        # The marker is committed only when every file has been replaced successfully.
        mark=stage/"new-version.txt";mark.write_text(new,encoding="ascii")
        plan["AFC2-Install-OK"]=mark
        space_for(root,plan)
        backup=Path(tempfile.mkdtemp(prefix="backup-",dir=state));manifest={}
        transaction["hashes"]={}
        wanted={name:fingerprint(src) if src else None for name,src in plan.items()}
        for name in plan:
            dest=target(root,name)
            if dest.exists() and not dest.is_file():raise ValueError("Not a regular file: "+name)
            manifest[name]=dest.is_file()
            if manifest[name]:
                saved=target(backup/"files",name)
                atomic_copy(dest,saved)
                transaction["hashes"][name]=fingerprint(saved)
                if transaction["hashes"][name]!=fingerprint(dest):
                    raise OSError("Sicherung fehlgeschlagen · "+name)
        atomic_json(backup/"manifest.json",manifest)
        atomic_json(backup/"transaction.json",transaction)
        atomic_copy(stage/"AFC2Upgrade.py",backup/"recovery.py")
        if fingerprint(backup/"recovery.py")!=wanted["AFC2Upgrade.py"]:raise OSError("Rückweg unlesbar")
        reference={"backup":backup.name,"old":old,"new":new,"runner":wanted["AFC2Upgrade.py"],
            "old_launcher":transaction["hashes"].get(LAUNCHER),
            "manifest":fingerprint(backup/"manifest.json"),"transaction":fingerprint(backup/"transaction.json")}
        try:
            # Bootstrap first. Even if interrupted, normal desktop startup can
            # recover without importing or launching a partially replaced AFC.
            if reference["old_launcher"]:
                atomic_json(state/"launcher.json",reference)
                atomic_copy(stage/LAUNCHER,target(root,LAUNCHER))
                if fingerprint(target(root,LAUNCHER))!=wanted[LAUNCHER]:raise OSError("AFC-Startdatei")
            atomic_json(pending,reference)
            (state/"launcher.json").unlink(missing_ok=True)
            for name,src in plan.items():
                if name in (*SETTINGS,REGISTRY,"AFC2-Install-OK") or name==LAUNCHER and reference["old_launcher"]:continue
                dest=target(root,name)
                if src is None:dest.unlink()
                else:atomic_copy(src,dest)
                if src is not None and fingerprint(dest)!=wanted[name]:raise OSError("Fehler beim Einspielen · "+name)
            _move_srs(root,transaction)
            for name in (*SETTINGS,REGISTRY,"AFC2-Install-OK"):
                if name in plan:
                    atomic_copy(plan[name],target(root,name))
                    if fingerprint(target(root,name))!=wanted[name]:raise OSError("Fehler beim Einspielen · "+name)
            actual,order=_registry(root)
            installed=_service_layout(root,order)
            if any(k!=v for k,v in installed.items()):raise ValueError("Migration unvollständig")
            atomic_json(state/"previous.json",reference)
            if verify_start:atomic_json(state/"first-start.json",reference)
            pending.unlink()
        except BaseException:
            _rollback_files(root,backup,manifest,transaction,reference)
            raise
    return new
def recover(root,rollback=False):
    root=Path(root).resolve()
    state=state_dir(root)
    pending=state/"pending.json"
    previous=state/"previous.json"
    if rollback and pending.exists():raise RuntimeError("Erst unterbrochenes Update wiederherstellen")
    launcher_only=not rollback and not pending.exists() and (state/"launcher.json").exists()
    pointer=previous if rollback else (state/"launcher.json" if launcher_only else pending)
    d=read_json(pointer)
    name=d.get("backup","")
    if not re.fullmatch(r"backup-[\w-]+",name):raise ValueError("No previous update")
    backup=target(state,name)
    meta=backup/"transaction.json"
    if "runner" in d:
        for key in ("manifest","transaction"):
            if d.get(key)!=fingerprint(target(backup,key+".json")):raise ValueError("Gesicherter Stand beschädigt · "+key)
    if launcher_only:
        _finish_launcher(root,state,backup,d)
        return
    if meta.is_file():
        record=read_json(meta)
        if rollback:
            if (root/"AFC2-Install-OK").read_text("utf-8-sig").strip()!=d["new"]:
                raise RuntimeError("Aktueller Stand passt nicht zum Rückweg")
            current,slots=_registry(root)
            if current!=record["settings"].get(REGISTRY,record["registry"]):
                raise RuntimeError("Modulauswahl seit dem Update geändert")
            for key in slots:
                base=root/"flight-computers"/key
                if (base/".afc-updates/pending.json").is_file():
                    raise RuntimeError("Modulupdate offen")
                if key in record["versions"] and read_json(base/"docs/AFC-module.json")["version"]!=record["versions"][key]:
                    raise RuntimeError("Einzelupdate zuerst zurücknehmen")
            atomic_json(pending,d)
    _rollback_files(root,backup,read_json(backup/"manifest.json"),record if meta.is_file() else {},d)


def _background(root,runner,*args):
    python=Path(sys.executable).with_name("python.exe")
    with (state_dir(root)/"upgrade.log").open("ab") as log:
        return subprocess.Popen([str(python),"-I","-B","-X","utf8",str(runner),"--root",str(root),
                                *map(str,args),"--wait-pid",str(os.getpid()),"--restart"],
              cwd=str(root),creationflags=getattr(subprocess,"CREATE_NEW_PROCESS_GROUP",0)|getattr(subprocess,"CREATE_NO_WINDOW",0),
              stdin=subprocess.DEVNULL,stdout=log,stderr=subprocess.STDOUT)


def launch_rollback(root):
    state=state_dir(root)
    if not (state/"previous.json").is_file():raise RuntimeError("Kein Rückweg gespeichert")
    runner=state/"upgrade-runner.py"
    atomic_copy(Path(__file__),runner)
    return _background(root,runner,"--rollback")


def launch(root,archive):
    verify(archive)
    import zipfile
    state=state_dir(root);runner=state/"upgrade-runner.py"
    # Use the verified target package runner so future root-module additions
    # are installed by their own manifest, not by an obsolete updater.
    with zipfile.ZipFile(archive) as z:
        entry=z.getinfo("AFC2Upgrade.py")
        if entry.file_size>1000000:raise ValueError("Invalid update runner")
        data=z.read(entry)
    compile(data,str(runner),"exec")
    tmp=runner.with_suffix(".tmp");tmp.write_bytes(data);os.replace(tmp,runner)
    return _background(root,runner,"--archive",archive)

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--root",required=True);p.add_argument("--archive");p.add_argument("--wait-pid",type=int)
    p.add_argument("--restart",action="store_true");p.add_argument("--recover",action="store_true");p.add_argument("--repair",action="store_true")
    p.add_argument("--rollback",action="store_true")
    args=p.parse_args();root=Path(args.root).resolve()
    try:
        if args.wait_pid:
            import psutil
            try:psutil.Process(args.wait_pid).wait(45)
            except psutil.NoSuchProcess:pass
        with update_guard(root):
            if args.recover or args.rollback:recover(root,args.rollback);result="Recovered previous installation"
            else:
                if (state_dir(root)/"pending.json").exists():recover(root)
                result=apply(root,Path(args.archive).resolve(),repair=args.repair,verify_start=args.restart)
        if not args.recover and not args.rollback:
            try:
                sys.path.insert(0,str(root))
                from AFC2Portable import repair_desktop_shortcuts,check
                check(root)
                repair_desktop_shortcuts(root,refresh=True)
            except Exception as exc:
                print("Desktop shortcut repair: "+str(exc),file=sys.stderr,flush=True)
        print("AFC 2.0: "+result,flush=True)
        if args.restart:
            _restart(root,None if args.recover or args.rollback else result)
    except Exception as exc:
        with (state_dir(root)/"upgrade.log").open("a",encoding="utf-8") as f:f.write(time.strftime("%Y-%m-%d %H:%M:%S")+" "+repr(exc)+"\n")
        print(str(exc),file=sys.stderr,flush=True)
        if args.restart and sys.platform=="win32":
            import ctypes
            ctypes.windll.user32.MessageBoxW(None,str(exc),"AFC 2.0 update failed",16)
        raise
if __name__=="__main__":main()
