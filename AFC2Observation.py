"""Passive, per-mission telemetry from existing Alpha-27 log evidence.

Only selected log messages are queued on the logging thread. Parsing, local
persistence and projection run in the UI consumer, never in the flight engine.
"""
import json
import logging
import math
import queue
import re
from pathlib import Path
from AFC2Control import atomic

PREFIX="AFC: "
START="LIGHTHOUSE.START session="
END="LIGHTHOUSE.END session="
SUCCESS="LIGHTHOUSE: JUMP COMPLETE: arrival verified by journal"
FAILURE="LIGHTHOUSE FAILED:"
EARLY="FSD: Early jump arrival verified by journal"
EVENT=re.compile(r"^LIGHTHOUSE\.(START|END) session=(\S{1,240}) (\{.*\})$")
IDENT=re.compile(r"^[0-9a-f]{32}$")
MAX_SESSIONS=4096
MAX_FILES=64
MAX_BYTES=4*1024*1024

def selected(message):
    return isinstance(message,str) and message.startswith(PREFIX) and (
        message[len(PREFIX):].startswith((START,END,FAILURE)) or
        message[len(PREFIX):] in (SUCCESS,EARLY))

class EventTap(logging.Handler):
    def __init__(self):
        super().__init__(logging.INFO)
        self.events=queue.Queue(maxsize=1024)
        self.dropped=0
    def filter(self,record):
        return selected(record.msg)
    def emit(self,record):
        try:
            self.events.put_nowait((record.created,record.getMessage()))
        except Exception:
            self.dropped+=1
    def drain(self):
        rows=[]
        while True:
            try:rows.append(self.events.get_nowait())
            except queue.Empty:return rows

def empty():
    return dict(sessions={},early=0,incomplete=False)

def number(value):
    return type(value) in (float,int) and math.isfinite(value)

def finish(row,outcome,at):
    if row["outcome"]=="success":return
    row["outcome"]=outcome
    if outcome=="success":
        row["arrival_at"]=at
        seconds=at-row["started"]
        row["duration"]=seconds if number(seconds) and seconds>=0 else None

class Evidence:
    def __init__(self):
        self.data=empty()
        self.current=None
    def ingest(self,at,message):
        if not number(at) or not selected(message):return
        msg=message[len(PREFIX):]
        if msg==EARLY:
            self.data["early"]+=1
            return
        rows=self.data["sessions"]
        m=EVENT.fullmatch(msg)
        if m:
            kind,ident,payload=m.groups()
            try:
                payload=json.loads(payload)
                if not isinstance(payload,dict):raise ValueError()
            except (TypeError,ValueError):
                self.data["incomplete"]=True
                return
            if kind=="START":
                if ident in rows:return
                if len(rows)>=MAX_SESSIONS:
                    self.data["incomplete"]=True
                    return
                if self.current in rows and rows[self.current]["outcome"] in ("open","pending"):
                    finish(rows[self.current],"interrupted",at)
                rows[ident]=dict(started=at,origin=payload.get("origin"),target=payload.get("target"),
                                 outcome="open",duration=None,arrival_at=None)
                self.current=ident
            elif ident not in rows:
                self.data["incomplete"]=True
            else:
                row=rows[ident]
                reason=payload.get("reason")
                if row["outcome"] in ("open","pending"):
                    if reason=="arrival verified":
                        finish(row,"success",at)
                    elif reason in ("jump transition","jump transition confirmed"):
                        row["outcome"]="pending"
                    else:
                        finish(row,"interrupted",at)
            return
        if msg==SUCCESS or msg.startswith(FAILURE):
            row=rows.get(self.current)
            if row is None:
                self.data["incomplete"]=True
            elif msg==SUCCESS:
                if row["outcome"] in ("open","pending"):
                    finish(row,"success",at)
                elif row["outcome"]!="success":
                    # An explicitly verified arrival remains evidence even if an earlier
                    # generic optical close was recorded. Do not override a declared failure.
                    if row["outcome"]=="interrupted":finish(row,"success",at)
                    else:self.data["incomplete"]=True
            elif row["outcome"] in ("open","pending","interrupted"):
                finish(row,"failed",at)
    def stop(self,at):
        row=self.data["sessions"].get(self.current)
        if row and row["outcome"] in ("open","pending"):
            finish(row,"interrupted",at)

def summarize(parts,local_epoch,active,now):
    rows={}
    early=0
    complete=True
    for epoch,data in parts.items():
        complete=complete and not data.get("incomplete",True)
        early+=data["early"]
        for ident,row in data["sessions"].items():
            item=dict(row)
            if item["outcome"] in ("open","pending") and (epoch!=local_epoch or not active):
                item["outcome"]="interrupted"
            if ident in rows:
                # Duplicate copies are not independent activations.
                complete=False
                if rows[ident]["outcome"]=="success":continue
            rows[ident]=item
    successes=[r for r in rows.values() if r["outcome"]=="success"]
    durations=[r["duration"] for r in successes if number(r.get("duration"))]
    pending=[r for r in rows.values() if r["outcome"] in ("open","pending")]
    return dict(observed=True,complete=complete,lighthouse_starts=len(rows),
                lighthouse_success=len(successes),
                lighthouse_failed=sum(r["outcome"]=="failed" for r in rows.values()),
                lighthouse_interrupted=sum(r["outcome"]=="interrupted" for r in rows.values()),
                active=bool(pending),
                elapsed=max(0.,now-max(r["started"] for r in pending)) if pending else None,
                phase="Awaiting arrival" if any(r["outcome"]=="pending" for r in pending) else "Optical rescue" if pending else "",
                lighthouse_seconds=sum(durations),lighthouse_duration_count=len(durations),
                lighthouse_max_seconds=max(durations) if durations else None,
                early_fsd=early,confirmed=successes)

def valid_part(data):
    if not isinstance(data,dict) or type(data.get("early")) is not int or data["early"]<0:return False
    rows=data.get("sessions")
    if not isinstance(rows,dict) or len(rows)>MAX_SESSIONS:return False
    return all(isinstance(r,dict) and number(r.get("started")) and
               r.get("outcome") in ("open","pending","success","failed","interrupted") and
               (r.get("duration") is None or number(r["duration"])) and
               (r.get("arrival_at") is None or number(r["arrival_at"])) for r in rows.values())

def annotate(records,confirmed):
    # Index by exact route leg; never scan every rescue for every history row.
    by_leg={}
    for r in confirmed:
        origin,target=r.get("origin"),r.get("target")
        if isinstance(origin,str) and isinstance(target,str) and number(r.get("arrival_at")):
            by_leg.setdefault((origin,target),[]).append(r["arrival_at"])
    result=[]
    for row in records:
        x=dict(row)
        origin,target=x.get("origin"),x.get("system")
        if isinstance(origin,str) and isinstance(target,str) and number(x.get("time")):
            matches=[t for t in by_leg.get((origin,target),()) if abs(t-x["time"])<=60]
            if len(matches)==1:x["lighthouse"]=True
        result.append(x)
    return result

class MissionObserver:
    def __init__(self,root,epoch,tap=None):
        self.root=Path(root)/"afc2-observation"
        self.epoch=epoch
        if not IDENT.fullmatch(epoch):raise ValueError("Invalid UI epoch")
        self.tap=tap or EventTap()
        self.mission=None
        self.evidence=Evidence()
        self.peers={}
        self.last_saved=None
        self.dropped=self.tap.dropped
        self.inactive_at=None
        self.attached=False
    def attach(self):
        if not self.attached:
            logging.getLogger("ed_log").addHandler(self.tap)
            self.attached=True
    def close(self):
        if self.attached:
            logging.getLogger("ed_log").removeHandler(self.tap)
            self.attached=False
    def project(self,packet,now):
        stats=packet["display"]["stats"]
        mission=packet.get("mission_id")
        route=stats.get("route_started")
        incoming=self.tap.drain()
        if not isinstance(mission,str) or not IDENT.fullmatch(mission) or not number(route):
            return packet
        new_mission=mission!=self.mission
        if new_mission:
            self.mission=mission
            self.evidence=Evidence()
            self.last_saved=None
            self.peers={}
            self.inactive_at=None
            # A dropped message cannot safely be attributed to an earlier mission.
            if self.tap.dropped!=self.dropped:self.evidence.data["incomplete"]=True
        for at,msg in incoming:
            if at>=route-1:self.evidence.ingest(at,msg)
        if self.tap.dropped!=self.dropped:
            self.evidence.data["incomplete"]=True
            self.dropped=self.tap.dropped
        active=bool(stats.get("active"))
        if active:self.inactive_at=None
        elif self.inactive_at is None:self.inactive_at=now
        elif now-self.inactive_at>=2:self.evidence.stop(now)
        directory=self.root/mission
        if directory.is_symlink() or self.root.is_symlink():raise ValueError("Unsafe telemetry path")
        directory.mkdir(parents=True,exist_ok=True)
        local=directory/(self.epoch+".json")
        if local.is_symlink():raise ValueError("Unsafe telemetry file")
        data=self.evidence.data
        signature=json.dumps(data,sort_keys=True,allow_nan=False)
        if signature!=self.last_saved:
            atomic(local,data)
            self.last_saved=signature
        parts={self.epoch:data}
        files=sorted(p for p in directory.glob("*.json") if IDENT.fullmatch(p.stem))
        if len(files)>MAX_FILES:
            data["incomplete"]=True
        # A mission resumed from an older FC may have unobserved earlier jumps.
        if new_mission and stats.get("session_jumps",0)>0 and not any(p!=local for p in files):
            data["incomplete"]=True
        for path in files[:MAX_FILES]:
            if path==local:continue
            try:
                if path.is_symlink():raise ValueError()
                st=path.stat()
                if st.st_size>MAX_BYTES:raise ValueError()
                sig=(st.st_mtime_ns,st.st_size)
                cached=self.peers.get(path)
                if cached is None or cached[0]!=sig:
                    other=json.loads(path.read_text(encoding="utf-8"))
                    if not valid_part(other):raise ValueError()
                    self.peers[path]=(sig,other)
                parts[path.stem]=self.peers[path][1]
            except (OSError,ValueError,TypeError):
                data["incomplete"]=True
        lh=summarize(parts,self.epoch,active,now)
        confirmed=lh.pop("confirmed")
        updated=dict(stats,lighthouse_session=lh,observed_early_fsd=lh["early_fsd"],
                     observation_complete=lh["complete"])
        recent=annotate(stats.get("session_recent_records",[]),confirmed)
        updated["session_recent_records"]=recent
        if recent:
            updated["session_recent_lighthouse"]=[r.get("lighthouse") for r in recent]
        return dict(packet,display=dict(packet["display"],stats=updated),
                    history=annotate(packet.get("history",[]),confirmed),
                    first=annotate(packet.get("first",[]),confirmed))
