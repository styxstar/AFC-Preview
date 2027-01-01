"""Local metric ledger. Keep an incomplete visit, never turn it into a success."""
from __future__ import annotations
from datetime import datetime, timezone
import csv
import json
import os
from pathlib import Path
import math
from statistics import median
import time

from AFC2Survey import ENTITY,MODULE,data_dir,finite


def record(root,item):
    folder=data_dir(root)/"Besuche"
    folder.mkdir(parents=True,exist_ok=True)
    tag=item["ticket"]
    if len(tag)!=32 or any(ch not in "0123456789abcdef" for ch in tag):
        raise ValueError("Keine eindeutige Einsatzkennung")
    # No flight command, personal journal, source token, profile or raw record.
    row={k:item.get(k) for k in FIELDS}
    row["interruptions"]=item.get("interruptions",[])
    row["version"]=1
    row["date"]=datetime.fromtimestamp(item["accepted"],timezone.utc).isoformat()
    row["module"]=MODULE
    row["entity"]=ENTITY
    text=json.dumps(row,ensure_ascii=False,allow_nan=False,indent=2)
    temp=folder/(tag+".part")
    with temp.open("x",encoding="utf-8") as f:
        f.write(text)
        f.flush()
        os.fsync(f.fileno())
    target=folder/(tag+".json")
    if target.exists():
        raise FileExistsError(str(target))
    os.replace(temp,target)


FIELDS=("ticket","date","entity","module","route_source","system","address","accepted","closed",
        "session","known_before","total","known_now","new","own","complete","returned","success",
        "preparation_s","straight_s","until_action_s","until_first_body_s","scan_s","completion_s",
        "s_per_new","leave_s","settle_s","return_s","total_s","owner_seconds","interruptions","stop",
        "before_cases","after_cases","session_receipts","active_before","active_after","learning",
        "revision","consolidated","end_id","audio","research","release_s","receipt_seconds","drain_s",
        "landed_s","reflection_active_s","reflection_wait_s","persistence_wait_s",
        "archive_wait_s","archive_s","backup_wait_s","backup_s","reflection_revision",
        "reflection_cpu_s","persistence_s","writer_close_s","media_close_s","scan_active_s",
        "background_published","receipt_error","replayed","uncertain_completion",
        "course_changes","dispatches","observed_body_ids","phase","issue","verified_learning",
        "arrival","already_complete","skipped","discovery_at","discovery_progress",
        "audio_blocks","audio_saved","images_observed","journal_prepared","transport_errors","recoveries","recovery_seconds",
        "resume","resume_delay","sco_requested","sco_duration","sco_drive","sco_binding",
        "sco_status_fresh","sco_present","sco_seconds","sco_result")


def supplement(root,ticket,stats):
    """Late evidence for a failed visit. Never alter the original verdict."""
    if len(ticket)!=32 or any(ch not in "0123456789abcdef" for ch in ticket):
        raise ValueError("Keine eindeutige Einsatzkennung")
    visit=data_dir(root)/"Besuche"
    original=json.loads((visit/(ticket+".json")).read_bytes())
    if original.get("ticket")!=ticket or not original.get("stop"):
        raise ValueError("Kein abgebrochener Besuch")
    fields=set(FIELDS)-{"ticket","date","entity","module","route_source","system","address",
                        "accepted","closed","complete","returned","success","phase","stop","skipped",
                        "total_s","owner_seconds","return_s","version","already_complete"}
    target=visit/"Nachtraege"/(ticket+".json")
    target.parent.mkdir(exist_ok=True)
    # A late service receipt can reach both cleanup and the next poll.
    # Publish a fully written file, once. Never promote it to a successful scan.
    import tempfile
    evidence={k:stats[k] for k in fields if k in stats}
    payload=json.dumps(dict(received=time.time(),evidence=evidence),
                       ensure_ascii=False,allow_nan=False,sort_keys=True)
    stage=None
    try:
        if not target.exists():
            with tempfile.NamedTemporaryFile(dir=target.parent,mode="w",encoding="utf-8",
                                             suffix=".part",delete=False) as f:
                stage=Path(f.name)
                f.write(payload)
            try:
                # NT rename without replace and POSIX hard linking are both
                # no-clobber operations on the target directory.
                if os.name=="nt":stage.rename(target)
                else:os.link(stage,target)
                return True
            except FileExistsError:pass
        old=json.loads(target.read_bytes())
        if not isinstance(old,dict) or not finite(old.get("received")) or old.get("evidence")!=json.loads(payload)["evidence"]:
            raise ValueError("Abweichender VSS-Nachtrag · Original bleibt erhalten")
        return False
    finally:
        if stage is not None:stage.unlink(missing_ok=True)


def load_rows(root,cancel=None):
    folder=data_dir(root)/"Besuche"
    rows=[]
    for path in folder.glob("*.json"):
        if cancel and cancel():return []
        row=json.loads(path.read_bytes())
        if row.get("version")!=1 or row.get("ticket")!=path.stem:
            raise ValueError("Ungültiger Besuch · "+path.name)
        late=folder/"Nachtraege"/path.name
        if row.get("stop") and late.is_file():
            try:row["late"]=json.loads(late.read_bytes())
            except (OSError,ValueError):row["late"]={"error":"Nachtrag unvollständig"}
        rows.append(row)
    return sorted(rows,key=lambda a:a["accepted"])


def series(rows):
    # Disjoint, chronological blocks make delays and cancellations visible.
    result=[]
    rows=[r for r in rows if not r.get("skipped")]
    for size in (10,20,50):
        for i in range(0,len(rows),size):
            block=rows[i:i+size]
            done=[r for r in block if r.get("success") is True]
            scans=[r["scan_s"] for r in done if finite(r.get("scan_s"))]
            speed=[r["s_per_new"] for r in done if finite(r.get("s_per_new"))]
            total=[r["total_s"] for r in done if finite(r.get("total_s"))]
            result.append(dict(block=size,first=i+1,count=len(block),complete=len(done),
                       cancelled=len(block)-len(done),median_per_new=median(speed) if speed else None,
                       n_speed=len(speed),n_scan=len(scans),mean_scan_s=sum(scans)/len(scans) if scans else None,
                       median_total=median(total) if total else None,
                       total_bodies=[r.get("total") for r in block]))
    return result


def maintenance(root):
    store=data_dir(root)
    result=[]
    path=store/"Wartung.jsonl"
    if path.exists():
        for line in path.read_text("utf-8").splitlines():
            if line.strip():result.append(json.loads(line))
    for path in (store/"Transfer").glob("*.json"):
        item=json.loads(path.read_bytes())
        result.append({k:item.get(k) for k in ("at","action","elapsed","flight_wait_s","count","bytes")})
    return sorted(result,key=lambda r:r["at"])


def export(root,destination):
    path=Path(destination)
    rows=load_rows(root)
    if path.suffix.lower()==".csv":
        with path.open("x",newline="",encoding="utf-8-sig") as file:
            table=csv.writer(file,delimiter=";")
            table.writerow(FIELDS)
            def cell(key,v):
                if type(v) in (dict,list):return json.dumps(v,ensure_ascii=False)
                if v is not None and (key=="address" or isinstance(v,str) and v.lstrip().startswith(("=","+","-","@"))):
                    return "'"+str(v)
                return v
            table.writerows([cell(k,r.get(k)) for k in FIELDS] for r in rows)
    else:
        with path.open("x",encoding="utf-8") as file:
            json.dump(dict(protocol=1,visits=rows,already_complete=sum(bool(r.get("skipped")) for r in rows),cohorts=series(rows),maintenance=maintenance(root)),file,ensure_ascii=False,indent=2,allow_nan=False)
    return len(rows)


def span(start,end):
    if start is not None and end is not None and end>=start:
        return round(end-start,4)


class Metrics:
    def __init__(self,now,before,route,cfg):
        self.start=now
        self.opened=self.ended=self.leaving=self.closed=self.stopped=self.first=self.found=None
        self.flight_end=self.release=self.sealed=None
        self.pending=None
        self.known=None
        self.bodies=set()
        self.ref_before=before.get("reflection_seconds",0)
        self.cpu_before=before.get("reflection_cpu_s",0)
        self.wait_before=before.get("reflection_wait_s",0)
        self.published_before=before.get("reflections",0)
        self.row=dict(accepted=time.time(),entity=ENTITY,module=MODULE,system=route["system"],
                      address=route["address"],known_before=None,total=None,known_now=None,new=None,
                      before_cases=before.get("memory"),active_before=before.get("through"),
                      revision=before.get("revision"),learning=cfg["learning"],research=cfg["research"],
                      audio="angefordert" if cfg["audio"] else "aus",dispatches=0,
                      complete=False,interruptions=[],verified_learning=None,
                      reflection_wait_s=None,archive_s=0.,archive_wait_s=0.,backup_s=0.,backup_wait_s=0.)

    def bodies_seen(self,at,current,total=None):
        keys=set(current)
        if self.known is None:
            self.known=keys
            self.row["known_before"]=len(keys)
        self.bodies.update(keys)
        new=self.bodies-self.known
        if new and self.found is None:self.found=at
        self.row.update(new=len(new),known_now=len(self.bodies),observed_body_ids=sorted(new))
        if total is not None:self.row["total"]=total

    def interrupt(self,at,reason):
        if self.pending and self.pending["reason"]==reason:
            return
        if self.pending:
            self.pending["seconds"]=span(self.pending.pop("_t"),at)
            self.pending=None
        if reason:
            self.pending=dict(_t=at,after_s=span(self.start,at),reason=reason)
            self.row["interruptions"].append(self.pending)

    def packet(self,now,after):
        count=self.row["new"]
        scan=span(self.opened,self.ended if self.ended is not None else (self.stopped or now))
        view=dict(self.row)
        view.update(straight_s=span(self.start,self.flight_end),preparation_s=span(self.start,self.opened),
                    until_action_s=span(self.opened,self.first),until_first_body_s=span(self.opened,self.found),
                    scan_s=scan,completion_s=span(self.start,self.ended),total_s=span(self.start,now),
                    s_per_new=round(scan/count,4) if count and scan is not None else None,
                    release_s=span(self.stopped,self.release),drain_s=span(self.stopped,self.sealed),
                    leave_s=span(self.leaving,self.closed),settle_s=span(self.ended,self.leaving),
                    after_cases=after.get("memory"),active_after=after.get("through"),
                    consolidated=after.get("consolidated"),reflection_revision=after.get("revision"),
                    reflection_active_s=round(max(0.,after.get("reflection_seconds",0.)-self.ref_before),4),
                    reflection_cpu_s=round(max(0.,after.get("reflection_cpu_s",0.)-self.cpu_before),4),
                    background_published=after.get("reflections",0)-self.published_before,
                    reflection_wait_s=(span(self.wait_before,after.get("reflection_wait_s"))
                                       if "reflection_wait_s" in after else 0.))
        view["interruptions"]=[]
        missed=0.
        for item in self.row["interruptions"]:
            row={k:v for k,v in item.items() if not k.startswith("_")}
            if "_t" in item:row["seconds"]=span(item["_t"],now)
            if scan is not None and row.get("seconds") is not None:
                low=self.start+(row["after_s"] or 0)
                missed+=max(0.,min(self.opened+scan,low+row["seconds"])-max(self.opened,low))
            view["interruptions"].append(row)
        view["scan_active_s"]=round(max(0.,scan-missed),4) if scan is not None else None
        return view
