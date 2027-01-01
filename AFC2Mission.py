"""Mission handover protocol for FSD Route Assist; no input injection."""
import copy,math,time
from pathlib import Path
from EDAP_data import (FlagsSupercruise,FlagsInMainShip,FlagsFsdCharging,FlagsFsdJump,
    FlagsScoopingFuel,FlagsOverHeating,FlagsBeingInterdicted,FlagsIsInDanger,FlagsLowFuel,
    Flags2FsdHyperdriveCharging,Flags2FsdScoActive)
from AFC2Control import atomic,read
COUNTERS=("jump_cnt","refuel_cnt","total_dist_jumped","total_jumps")
SESSION_FIELDS=("session","session_jumps","session_intervals","session_count","session_sum","session_net","session_extrema","refuel_seconds","refuel_seen","refuel_attempt")
SHIP_FIELDS=("cur_star_system","target","type","ship_id","afc_arrival_epoch","status","fuel_percent")

def snapshot(ap,mode=None,include_learning=False):
    ship=ap.jn.ship_state()
    stats=ap.afc.stats
    if mode is None:
        if ap.fsd_assist_enabled:mode="FSD"
        elif any(getattr(ap,k,False) for k in ("sc_assist_enabled","waypoint_assist_enabled","robigo_assist_enabled","afk_combat_assist_enabled","dss_assist_enabled","single_waypoint_enabled")):mode="UNSUPPORTED"
        else:mode="IDLE"
    with stats.lock:
        data={k:copy.deepcopy(getattr(stats,k)) for k in SESSION_FIELDS}
        view=stats.snapshot();elapsed=view["session_active_seconds"]
        lifetime={k:copy.deepcopy(getattr(stats,k)) for k in ("data","history","first_legs","alignments","extrema","watch_arrival")}
        lifetime["data"]["active_seconds"]=view["active_seconds"]
        record=dict(protocol=1,created=time.time(),mode=mode or ("FSD" if ap.fsd_assist_enabled else "IDLE"),
                    ship={k:ship.get(k) for k in SHIP_FIELDS},phase=ap.ap_state,
                    route_started=stats.route_started,last=stats.last,elapsed=elapsed,stats=data,lifetime=lifetime,
                    counters={k:getattr(ap,k) for k in COUNTERS})
    record["mission_id"]=getattr(ap,"alpha_mission_id",None)
    record["learning_path"]=str(Path("configs/afc_learning.json").resolve())
    if include_learning:record["learning"]=copy.deepcopy(ap.afc.data)
    record["status"]=ap.afc.early.status()
    record["log_dir"]=str(Path("logs").resolve())
    record["status_path"]=str(Path(ap.status.file_path).resolve())
    binding=ap.keys.keys.get("SetSpeedZero")
    if binding:record["zero_binding"]={"key":binding["key"],"mods":list(binding["mods"])}
    return record

def validation_reason(status,ship,record,kind="warm",now=None):
    if not isinstance(status,dict) or not status:return "Waiting for fresh Status.json"
    if not isinstance(ship,dict) or not isinstance(record,dict):return "Missing journal/checkpoint"
    if record.get("protocol")!=1 or record.get("mode")!="FSD":return "Unsupported checkpoint protocol/mode"
    old=record.get("ship",{})
    f=status.get("Flags",0);f2=status.get("Flags2",0)
    if type(f)!=int or type(f2)!=int:return "Invalid status flags"
    if not f&FlagsSupercruise or not f&FlagsInMainShip:return "Waiting for ship in supercruise"
    if status.get("GuiFocus")!=0:return "Waiting for cockpit view"
    if f&(FlagsFsdCharging|FlagsFsdJump):return "FSD charging or hyperspace"
    if f&FlagsScoopingFuel:return "Fuel scoop active"
    if f&(FlagsOverHeating|FlagsBeingInterdicted|FlagsIsInDanger|FlagsLowFuel):return "Unsafe ship status (heat, danger or low fuel)"
    if f2&(Flags2FsdHyperdriveCharging|Flags2FsdScoActive):return "FSD/SCO active"
    origin,target=ship.get("cur_star_system"),ship.get("target")
    stamp=ship.get("afc_arrival_epoch")
    if ship.get("status")!="in_supercruise" or not origin or not ship.get("type"):return "Waiting for journal ship context"
    if not target or target==origin:return "Waiting for next route target in journal"
    if (status.get("Destination") or {}).get("Name")!=target:return "Status destination and journal target differ"
    if ship.get("type")!=old.get("type") or ship.get("ship_id")!=old.get("ship_id"):return "Ship identity differs"
    if not isinstance(stamp,(int,float)) or not math.isfinite(stamp):return "Waiting for FSDJump arrival event"
    now=time.time() if now is None else now
    age=now-record.get("created",0)
    if age<0 or age>(90 if kind=="warm" else 600):return "Checkpoint expired"
    if kind=="warm":
        if not all(ship.get(k)==old.get(k) for k in ("cur_star_system","target","afc_arrival_epoch")):return "Target FC journal not yet synchronized"
    elif origin==old.get("cur_star_system"):
        if target!=old.get("target"):return "Cold route target differs"
    elif not (origin==old.get("target") and isinstance(old.get("afc_arrival_epoch"),(int,float)) and stamp>old["afc_arrival_epoch"]):
        return "Cold route arrival differs"
    return ""

def valid(status,ship,record,kind="warm",now=None):
    return not validation_reason(status,ship,record,kind,now)

def progress(session,token,stage,reason):
    """Diagnostic only. Never grants authority or substitutes for validation."""
    path=Path(session)/"handover-progress.json"
    old=read(path);now=time.time()
    if old.get("token")==token and old.get("stage")==stage and old.get("reason")==reason and now-old.get("at",0)<2:return
    atomic(path,dict(token=token,stage=stage,reason=reason,at=now))

def restore(ap,record,kind):
    ap.alpha_mission_id=record.get("mission_id")
    learning=record.get("learning") or read(record.get("learning_path",""))
    if record.get("transfer_learning",True) and isinstance(learning,dict) and isinstance(learning.get("profiles"),dict):
        ap.afc.data.update(copy.deepcopy(learning))
        ap.afc.persist()
    stats=ap.afc.stats
    with stats.lock:
        stats.route_started=record["route_started"] or time.time()
        stats.last=record["last"]
        stats.session_since=time.monotonic()-record["elapsed"]
        stats.session_elapsed=record["elapsed"]
        for k,v in record.get("lifetime",{}).items():
            if k in ("data","history","first_legs","alignments","extrema","watch_arrival"):setattr(stats,k,copy.deepcopy(v))
        if stats.watch_arrival is not None:stats.watch_arrival=tuple(stats.watch_arrival)
        if stats.active_since is not None:stats.active_since=time.monotonic()
        for k in SESSION_FIELDS:setattr(stats,k,copy.deepcopy(record["stats"][k]))
        # Old checkpoints lack new counters. Keep their unknown history rather
        # than inventing successes. No running Lighthouse survives a handover.
        if hasattr(stats,"lighthouse_since"):
            stats.lighthouse_since=None
            for k,v in stats.defaults.items():
                if k.startswith("lighthouse_"):
                    stats.data.setdefault(k,v);stats.session.setdefault(k,v)
            pending=max(0,stats.session["lighthouse_starts"]-sum(stats.session[k] for k in ("lighthouse_success","lighthouse_failed","lighthouse_interrupted")))
            stats.session["lighthouse_interrupted"]+=pending
            stats.data["lighthouse_interrupted"]+=pending
        stats.save()
    for k in COUNTERS:setattr(ap,k,record["counters"][k])
    if kind=="cold" and record.get("mode")=="FSD":
        # A jump may have completed while neither worker was navigating.
        ship=ap.jn.ship_state()
        old=record["ship"]
        if ship.get("cur_star_system")==old.get("target") and ship.get("cur_star_system")!=old.get("cur_star_system"):
            if stats.arrival(ship,old.get("cur_star_system"),old.get("target"),stats.route_started):
                ap.jump_cnt+=1
                ap.total_dist_jumped+=ship.get("dist_jumped",0) or 0
