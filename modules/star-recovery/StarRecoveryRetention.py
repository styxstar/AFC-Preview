"""SRS-only local rolling evidence and rollback retention."""
import json
import os
import re
import shutil
import stat
import tempfile
from pathlib import Path

DROP=re.compile(r"star-drop-(\d+)-[a-f0-9]{6}")
JPEG=re.compile(r"\d{3,5}(?:-(?:cockpit|compass|target|star))?\.jpg")
BACKUP=re.compile(r"backup-[a-zA-Z0-9_]+")
ARCHIVE=re.compile(r"autopilot_\d{4}-\d{2}-\d{2}_\d{2}-\d{2}-\d{2}_[a-f0-9]{8}\.zip")

def plain(path,directory=False):
    try:
        s=path.lstat()
        return not (stat.S_ISLNK(s.st_mode) or getattr(s,"st_file_attributes",0)&0x400) and (stat.S_ISDIR(s.st_mode) if directory else stat.S_ISREG(s.st_mode))
    except OSError:return False

def safe_tree(path):
    if not plain(path,True):return False
    return all(safe_tree(p) if plain(p,True) else plain(p) for p in path.iterdir())

def atomic_text(path,text):
    if os.path.lexists(path) and not plain(path):raise ValueError("Unsafe retention destination")
    fd,name=tempfile.mkstemp(prefix=".retention-",dir=path.parent)
    try:
        with os.fdopen(fd,"w",encoding="utf-8",newline="\n") as f:
            f.write(text);f.flush();os.fsync(f.fileno())
        os.replace(name,path)
    finally:
        if os.path.exists(name):os.unlink(name)

def summarize(rows,version):
    start=rows[0]["at"];phases={};end=None;outcome="incomplete";body=None;ship=None;sinks=0;learn=0
    for r in rows:
        event=r.get("event");at=r.get("at")
        if event=="incident":body=r.get("body");ship=r.get("ship_type")
        if event=="heat_sink_requested":sinks+=1
        if event=="adaptive_rate_sample":learn+=1
        if event=="phase":
            phase=r.get("phase");phases.setdefault(phase,at)
            if phase in ("FAILED","DISARMED"):end=at;outcome=phase.lower();break
        if event=="recovery_success":end=at;outcome="success";break
        if event in ("startup","shutdown") and r is not rows[0]:break
    return dict(start=start,version=version,body=body,ship_type=ship,outcome=outcome,
                end=end,seconds=round(end-start,3) if isinstance(end,(int,float)) else None,
                heat_sink_requests=sinks,learning_samples=learn,phases=phases)

def trim_trace(logs):
    trace=logs/"star-recovery.jsonl";history=logs/"star-recovery-history.json"
    if not os.path.lexists(trace):return 0,None
    if not plain(trace):raise ValueError("Unsafe rescue trace")
    lines=trace.read_text(encoding="utf-8").splitlines()
    rows=[json.loads(line) for line in lines]
    if any(not isinstance(r,dict) for r in rows):raise ValueError("Invalid rescue trace")
    starts=[];versions=[];version=None;startup=None;startup_indices=[]
    for i,r in enumerate(rows):
        if r.get("event")=="startup":version=r.get("version");startup=i
        if r.get("event")=="phase" and r.get("phase")=="TURN AWAY" and not r.get("reason"):
            if not isinstance(r.get("at"),(int,float)):raise ValueError("Invalid rescue start")
            starts.append(i);versions.append(version);startup_indices.append(startup)
    if len(starts)<=3:return 0,rows[starts[0]]["at"] if starts else None
    cut=len(starts)-3
    if os.path.lexists(history):
        if not plain(history):raise ValueError("Unsafe rescue history")
        saved=json.loads(history.read_text(encoding="utf-8"))
        if not isinstance(saved,list) or any(not isinstance(x,dict) or not isinstance(x.get("start"),(int,float)) for x in saved):
            raise ValueError("Invalid rescue history")
    else:saved=[]
    by_start={x["start"]:x for x in saved}
    for k in range(cut):
        record=summarize(rows[starts[k]:starts[k+1]],versions[k])
        by_start.setdefault(record["start"],record)
    # First persist summaries; a crash before truncation is idempotent.
    atomic_text(history,json.dumps(sorted(by_start.values(),key=lambda x:x["start"]),ensure_ascii=False,separators=(",",":"))+"\n")
    first=starts[cut]
    prefix=[lines[startup_indices[cut]]] if startup_indices[cut] is not None else []
    atomic_text(trace,"\n".join(prefix+lines[first:])+"\n")
    return cut,rows[first]["at"]

def prune_backups(state):
    if not plain(state,True) or any(os.path.lexists(state/n) for n in ("pending.json","pending.tmp","previous.tmp")):return 0
    pointer=state/"previous.json"
    if not plain(pointer):return 0
    name=json.loads(pointer.read_text(encoding="utf-8"))
    def valid_backup(path):
        if not BACKUP.fullmatch(path.name) or not safe_tree(path):return False
        if not plain(path/"manifest.json"):return False
        try:d=json.loads((path/"manifest.json").read_text(encoding="utf-8"))
        except (OSError,ValueError):return False
        if not isinstance(d,dict) or not d or any(type(v)!=bool for v in d.values()):return False
        if any(p.name not in ("manifest.json","files","ownership.json") for p in path.iterdir()):return False
        for n,exists in d.items():
            if not isinstance(n,str) or not n or "\\" in n or ":" in n or any(v in ("",".","..") for v in n.split("/")):return False
            if exists and not plain(path/"files"/n):return False
        return True
    if not isinstance(name,str) or not BACKUP.fullmatch(name) or not valid_backup(state/name):return 0
    count=0
    for p in state.iterdir():
        if p.name==name or not BACKUP.fullmatch(p.name):continue
        if not plain(pointer) or json.loads(pointer.read_text(encoding="utf-8"))!=name or any(os.path.lexists(state/n) for n in ("pending.json","pending.tmp","previous.tmp")):break
        if valid_backup(p):shutil.rmtree(p);count+=1
    return count

def retain_local(root):
    root=Path(root)
    result=dict(traces=0,evidence=0,archives=0,backups=0)
    if not plain(root,True):return result
    logs=root/"logs"
    if plain(logs,True):
        result["traces"],cutoff=trim_trace(logs)
        dirs=sorted((p for p in logs.iterdir() if DROP.fullmatch(p.name) and plain(p,True)),
                    key=lambda p:(int(DROP.fullmatch(p.name)[1]),p.name),reverse=True)
        for p in dirs[3:]:
            if cutoff is not None and int(DROP.fullmatch(p.name)[1])>=int(cutoff):continue
            if all(JPEG.fullmatch(q.name) and plain(q) for q in p.iterdir()):
                shutil.rmtree(p);result["evidence"]+=1
        archive=logs/"archive"
        if cutoff is not None and plain(archive,True):
            old=sorted((p for p in archive.iterdir() if ARCHIVE.fullmatch(p.name) and plain(p)),
                       key=lambda p:p.stat().st_mtime,reverse=True)
            for p in old[3:]:
                # A session archive can contain several attempts.
                if p.stat().st_mtime<cutoff:p.unlink();result["archives"]+=1
    result["backups"]=prune_backups(root/".afc-updates")
    return result

# Selected incident evidence only; not continuous collection or model training.
REF=re.compile(r"srs-ref-(\d+)-([A-Za-z0-9]{1,16})-(cockpit|compass|star|failed)-([a-f0-9]{24})\.jpg")
def collect_reference(root,incident,star_class,failed=False):
    import hashlib,time
    root=Path(root);incident=Path(incident);logs=root/"logs"
    if not plain(logs,True) or incident.parent!=logs or not DROP.fullmatch(incident.name) or not plain(incident,True):return 0
    ref=logs/"srs-reference";ref.mkdir(exist_ok=True)
    if not plain(ref,True):return 0
    cls=star_class if isinstance(star_class,str) and re.fullmatch(r"[A-Za-z0-9]{1,16}",star_class) else "unknown"
    images=sorted((p for p in incident.iterdir() if JPEG.fullmatch(p.name) and plain(p)),key=lambda p:int(p.name.split("-")[0].split(".")[0]))
    groups={"cockpit":[p for p in images if "-cockpit" in p.name],"compass":[p for p in images if "-compass" in p.name],"star":[p for p in images if "-star" in p.name]}
    selected=[]
    if failed and groups["cockpit"]:selected.append(("failed",groups["cockpit"][-1]))
    for kind,group in groups.items():
        if group:
            indices=sorted({0,len(group)//2,len(group)-1}) if kind=="cockpit" else sorted({0,len(group)-1})
            selected.extend((kind,group[i]) for i in indices)
    limit=128*1024**2
    known=[p for p in ref.iterdir() if REF.fullmatch(p.name) and plain(p)]
    existing={REF.fullmatch(p.name)[4] for p in known}
    total=sum(p.stat().st_size for p in ref.iterdir() if plain(p))
    added=0
    for kind,source in selected:
        data=source.read_bytes()
        if not data or len(data)>4*1024**2:continue
        digest=hashlib.sha256(data).hexdigest()[:24]
        if digest in existing:continue
        cap=30 if kind in ("cockpit","star") else 100
        same=sorted((p for p in known if REF.fullmatch(p.name)[3]==kind and (kind in ("compass","failed") or REF.fullmatch(p.name)[2]==cls)),key=lambda p:p.stat().st_mtime)
        while len(same)>=cap:
            old=same.pop(0);total-=old.stat().st_size;old.unlink();known.remove(old)
        while known and total+len(data)>limit:
            old=min(known,key=lambda p:p.stat().st_mtime)
            total-=old.stat().st_size;old.unlink();known.remove(old)
        if total+len(data)>limit:continue
        dest=ref/f"srs-ref-{time.time_ns()}-{cls}-{kind}-{digest}.jpg"
        with dest.open("xb") as out:out.write(data)
        known.append(dest);existing.add(digest);total+=len(data);added+=1
    return added
