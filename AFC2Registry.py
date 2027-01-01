"""Versioned FC contracts and persistent instance registry. Trusted local code, not a sandbox."""
import json,re,hashlib,os,tempfile,shutil,zipfile
from pathlib import Path, PureWindowsPath
from contextlib import contextmanager
REGISTRY="afc2-modules.json"
MANIFEST="docs/AFC-module.json"
NAV_TYPE="afc.navigation"
DEFAULT_IDS=("A","B")
MAX_MODULES=32
def slot_title(slot):
    return slot if slot in ("SRS","VSS") else "FC-"+str(slot)

def valid_id(value):
    return isinstance(value,str) and bool(re.fullmatch(r"[A-Z][A-Z0-9_-]{0,15}",value)) and value not in {"CON","PRN","AUX","NUL",*(f"COM{i}" for i in range(1,10)),*(f"LPT{i}" for i in range(1,10))}
def registry(root):
    path=Path(root)/REGISTRY
    if not path.exists():return DEFAULT_IDS,()
    data=json.loads(path.read_text(encoding="utf-8"))
    slots=data.get("slots") if isinstance(data,dict) and data.get("protocol")==1 else None
    if not isinstance(slots,list) or not 1<=len(slots)<=MAX_MODULES or not all(valid_id(x) for x in slots) or len(set(slots))!=len(slots):raise ValueError("Invalid FC module registry")
    inactive=data.get("unloaded",[])
    if not isinstance(inactive,list) or len(inactive)>MAX_MODULES or not all(valid_id(x) and x not in DEFAULT_IDS and x not in slots for x in inactive) or len(set(inactive))!=len(inactive):raise ValueError("Invalid unloaded module registry")
    return tuple(slots),tuple(inactive)
def ids(root):return registry(root)[0]
def unloaded_ids(root):return registry(root)[1]
def save_ids(root,slots,unloaded=None):
    slots=tuple(slots)
    unloaded=tuple(unloaded_ids(root) if unloaded is None else unloaded)
    if len(unloaded)>MAX_MODULES or not all(valid_id(x) and x not in DEFAULT_IDS and x not in slots for x in unloaded) or len(set(unloaded))!=len(unloaded):raise ValueError("Invalid unloaded modules")
    if not 1<=len(slots)<=MAX_MODULES or not all(valid_id(x) for x in slots) or len(set(slots))!=len(slots):raise ValueError("Invalid module IDs")
    root=Path(root);path=root/REGISTRY
    fd,tmp=tempfile.mkstemp(dir=root,prefix=".modules-");os.close(fd)
    data={"protocol":1,"slots":slots}
    if unloaded:data["unloaded"]=unloaded
    try:Path(tmp).write_text(json.dumps(data,indent=2),encoding="utf-8");os.replace(tmp,path)
    finally:
        if os.path.exists(tmp):os.unlink(tmp)
def next_id(root):
    used=set(ids(root))|set(unloaded_ids(root));base=Path(root)/"flight-computers"
    if len(used)>=MAX_MODULES:raise ValueError("Module limit reached")
    for value in [chr(i) for i in range(65,91)]+["FC"+str(i) for i in range(27,1000)]:
        if value not in ("C","SRS","VSS") and value not in used and not (base/value).exists():return value
    raise ValueError("No free module ID")
def legacy():
    return {"protocol":1,"type":NAV_TYPE,"name":"FSD Navigation","entrypoint":"EDAPGui.py","version":"legacy","handover_contract":"afc.checkpoint.v1","handover_modes":["IDLE","FSD"],"commands":[{"id":"fsd.route.toggle","label":"Start / Stop FSD Route Assist"},{"id":"flight.stop","label":"Stop all assists"},{"id":"flight.stats.reset","label":"Reset flight statistics"}]}
def digest(manifest):
    return hashlib.sha256(json.dumps(manifest,sort_keys=True,separators=(",",":"),ensure_ascii=True).encode()).hexdigest()
def validate_manifest(m):
    if not isinstance(m,dict) or m.get("protocol")!=1:raise ValueError("Unsupported module protocol")
    for key in ("type","handover_contract"):
        if not isinstance(m.get(key),str) or not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_.-]{0,79}",m[key]):raise ValueError("Invalid module "+key)
    for key in ("name","version"):
        if not isinstance(m.get(key),str) or not 1<=len(m[key])<=80:raise ValueError("Invalid module "+key)
    if not isinstance(m.get("entrypoint"),str) or not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]{0,79}\.py",m["entrypoint"]):raise ValueError("Invalid entrypoint")
    modes=m.get("handover_modes")
    if not isinstance(modes,list) or len(modes)>32 or not all(isinstance(x,str) and re.fullmatch(r"[A-Z][A-Z0-9_]{0,31}",x) for x in modes) or len(set(modes))!=len(modes):raise ValueError("Invalid handover modes")
    cmds=m.get("commands")
    if not isinstance(cmds,list) or len(cmds)>64:raise ValueError("Invalid commands")
    seen=set()
    for x in cmds:
        if not isinstance(x,dict) or not isinstance(x.get("id"),str) or not re.fullmatch(r"[a-z][a-z0-9_.-]{0,79}",x["id"]) or x["id"] in seen or not isinstance(x.get("label"),str) or not 1<=len(x["label"])<=100:raise ValueError("Invalid command descriptor")
        seen.add(x["id"])
    if "flight.stop" not in seen:raise ValueError("Module must implement flight.stop")
    return m
def manifest(root,allow_legacy=True):
    root=Path(root);path=root/MANIFEST;gui=root/"EDAPGui.py"
    if allow_legacy and gui.is_file() and "AFC_ALPHA_MODULE_PROTOCOL = 1" not in gui.read_text(encoding="utf-8"):return legacy()
    if not path.is_file():
        if allow_legacy and not gui.is_file():return legacy()
        raise ValueError("Module manifest missing")
    if path.is_symlink() or path.parent.is_symlink() or path.stat().st_size>65536:raise ValueError("Unsafe module manifest")
    m=validate_manifest(json.loads(path.read_text(encoding="utf-8")))
    entry=root/m["entrypoint"]
    if not entry.is_file() or entry.is_symlink() or entry.resolve().parent!=root.resolve():raise ValueError("Module entrypoint missing or unsafe")
    return m
def compatible(a,b,mode):
    return bool(a and b and a["handover_contract"]==b["handover_contract"] and mode in a["handover_modes"] and mode in b["handover_modes"])
def verify_checksum(archive):
    archive=Path(archive)
    try:parts=archive.with_name(archive.name+".sha256").read_text(encoding="utf-8-sig").split()
    except FileNotFoundError:raise ValueError("Missing SHA256 checksum or invalid single-file module package") from None
    if not parts or not re.fullmatch(r"[a-fA-F0-9]{64}",parts[0]):raise ValueError("Invalid module checksum")
    with archive.open("rb") as stream:
        actual=hashlib.file_digest(stream,"sha256").hexdigest()
    if actual!=parts[0].lower():raise ValueError("Module checksum mismatch")

@contextmanager
def module_archive(archive):
    """Single-file envelope with exactly one inner ZIP and its checksum.
    The digest detects corruption, not authenticity. Install trusted code only.
    Existing detached SHA256 packages still work unchanged."""
    archive=Path(archive).resolve()
    with zipfile.ZipFile(archive) as z:
        entries=z.infolist()
        names=[x.filename for x in entries]
        inner=next((x for x in names if re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,100}\.zip",x)),None)
        if inner and len(entries)==2 and set(names)=={inner,inner+".sha256"} and not PureWindowsPath(inner).is_reserved():
            if z.getinfo(inner).file_size>500_000_000 or z.getinfo(inner+".sha256").file_size>4096:raise ValueError("Module envelope too large")
            if archive.with_name(archive.name+".sha256").is_file():verify_checksum(archive)
            with tempfile.TemporaryDirectory(prefix="afc-module-envelope-") as directory:
                dest=Path(directory)/inner
                for name in names:
                    with z.open(name) as src,(dest.parent/name).open("wb") as out:shutil.copyfileobj(src,out)
                yield dest
            return
    yield archive

def validate_archive(archive,stage):
    with module_archive(archive) as inner:return validate_inner(inner,stage)

def validate_inner(archive,stage):
    from EDAPUpdater import allowed,safe_target
    from AFC2Config import read_schema
    archive=Path(archive).resolve();stage=Path(stage).resolve()
    verify_checksum(archive)
    with zipfile.ZipFile(archive) as z:
        if len(z.infolist())>2000 or sum(x.file_size for x in z.infolist())>500_000_000:raise ValueError("Module archive too large")
        seen=set()
        for x in z.infolist():
            if x.is_dir():continue
            name=x.filename
            if name.casefold() in seen or not allowed(name):raise ValueError("Unsafe module archive path: "+name)
            seen.add(name.casefold())
            dest=safe_target(stage,name);dest.parent.mkdir(parents=True,exist_ok=True)
            with z.open(x) as src,dest.open("wb") as out:shutil.copyfileobj(src,out)
    m=manifest(stage,allow_legacy=False)
    read_schema(stage,allow_legacy=False)
    if m["type"]==NAV_TYPE:
        if m["entrypoint"]!="EDAPGui.py":raise ValueError("Invalid navigation entrypoint")
        code=(stage/"EDAPGui.py").read_text(encoding="utf-8")
        ver=re.search(r'^EDAP_VERSION = "AFC (\d+\.\d+\.\d+) ',code,re.M)
        if not ver or ver[1]!=m["version"]:raise ValueError("Navigation version mismatch")
        for marker in ("AFC_ALPHA_SLOT_PROTOCOL = 1","AFC_ALPHA_WARM_PROTOCOL = 1","AFC_ALPHA_UNIFIED_UI = 1","AFC_ALPHA_PERSISTENT_STANDBY = 1","AFC_ALPHA_DATA_BUS = 1","AFC_ALPHA_MODULE_PROTOCOL = 1"):
            if marker not in code:raise ValueError("Invalid navigation protocol")
        for name in ("EDAPUpdater.py","requirements.txt","Yolo/compass-model/weights/best.pt","Yolo/target-model/weights/best.pt"):
            if not (stage/name).is_file():raise ValueError("Incomplete navigation module: "+name)
    elif (stage/"EDAPGui.py").exists():raise ValueError("Custom module must use its own entrypoint")
    for path in stage.rglob("*.py"):compile(path.read_bytes(),str(path),"exec")
    return m,sorted(x.relative_to(stage).as_posix() for x in stage.rglob("*") if x.is_file())
