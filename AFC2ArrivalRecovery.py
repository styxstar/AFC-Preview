"""Independent, serial, read-only wait after a terminal committed FSD timeout.

No new input, capture or journal parser while observing. Resume transfers to
the original route entry on the same engine thread only after exact arrival.
"""
import json,logging,math,os,re,threading,time,uuid
from pathlib import Path
from AFC2Control import owns,read,atomic

LOG=logging.getLogger(__name__)
TIMEOUT=120.
ERROR="AFC transition without confirmed arrival; inspect ship"
WATCHDOG_ERROR="WATCHDOG FAILED: jump transition without confirmed arrival"
LIGHTHOUSE_ERROR="LIGHTHOUSE FAILED: jump transition without confirmed arrival"
TERMINAL_ERRORS={ERROR:"normal",WATCHDOG_ERROR:"watchdog",LIGHTHOUSE_ERROR:"lighthouse"}
IDENTITY=("type","ship_id","afc_commander")
OTHER_MODES=("sc_assist_enabled","waypoint_assist_enabled","robigo_assist_enabled","afk_combat_assist_enabled","dss_assist_enabled","single_waypoint_enabled","ship_tst_roll_enabled","ship_tst_pitch_enabled","ship_tst_yaw_enabled","remote_target_busy")
SETTINGS="afc2-arrival-recovery.json"
STATES=("waiting","ready","success","failed","cancelled")
LIMIT=512

def worker_root():
    session=os.environ.get("AFC_ALPHA_CONTROL_SESSION")
    return Path(session).parent.parent if session else Path.cwd()

def enabled(root):
    try:
        p=Path(root)/SETTINGS
        if not p.exists():return True
        value=json.loads(p.read_text(encoding="utf-8"))
        return isinstance(value,dict) and value.get("enabled") is True
    except (OSError,ValueError,TypeError):return False

def finite(v):
    return type(v) in (int,float) and math.isfinite(v)

def mission_dir(root,mission):
    if not isinstance(mission,str) or not re.fullmatch(r"[a-f0-9]{32}",mission):return None
    return Path(root)/"afc2-arrival-recovery"/mission

def foreground():
    import win32gui
    hwnd=win32gui.FindWindow(None,"Elite - Dangerous (CLIENT)")
    return bool(hwnd and win32gui.GetForegroundWindow()==hwnd and not win32gui.IsIconic(hwnd))

def game_open():
    import win32gui
    return bool(win32gui.FindWindow(None,"Elite - Dangerous (CLIENT)"))

def threads_stopped(ap):
    old=ap.afc.early
    if old.watch_event is not None or old.lighthouse_active or ap.afc.star_recovery.active:return False
    if getattr(ap,"_sc_sco_active_loop_enable",False):return False
    return not any(t is not None and t.is_alive() for t in (old.watch_thread,ap._sc_sco_active_loop_thread,ap.honk_thread))

def current_request(ap):
    request=getattr(ap,"alpha_handover_request",None) or {}
    path=os.environ.get("AFC_ALPHA_CONTROL_SESSION")
    if path:
        request=read(Path(path)/"request.json") or request
    return isinstance(request,dict) and request.get("kind") in ("warm","cold") and finite(request.get("deadline")) and request["deadline"]>time.time()

class ArrivalRecovery:
    def __init__(self,ap,root,origin,target,ship,prior,route_started,source="normal",terminal_error=ERROR):
        self.root=Path(root);self.mission=getattr(ap,"alpha_mission_id",None)
        from AFC2RecoveryPolicy import load
        self.recovery_policy=load(self.root);self.retry_notices=set()
        self.id=uuid.uuid4().hex;self.origin=origin;self.target=target
        # Freeze the failed transaction before the existing terminal cleanup
        # clears Lighthouse activity or releases ownership. Never infer its
        # provenance from latches observed after that cleanup.
        self.source=source;self.terminal_error=terminal_error
        self.early=ap.afc.early;self.fsd_started=getattr(self.early,"started",None)
        self.stats=ap.afc.stats;self.handback_started=False
        self.identity=tuple(ship.get(k) for k in IDENTITY)
        self.route_clear=ship.get("afc_route_clear_epoch")
        pending=ship.get("afc_pending_star")
        self.address=pending[1] if isinstance(pending,(list,tuple)) and len(pending)>=2 and pending[0]==target else None
        self.prior=prior;self.route_started=route_started
        self.stop=threading.Event()
        self.started=None;self.deadline=None;self.ended=None;self.state="prepared";self.reason=""
        self.persisted=True

    def cancel(self):
        if self.state in ("prepared","waiting","ready"):self.stop.set()

    def record(self):
        elapsed=max(0.,(self.ended if self.ended is not None else time.monotonic())-self.started) if self.started is not None else 0.
        return dict(id=self.id,state=self.state,seconds=round(elapsed,2),reason=self.reason,
                    source=self.source,origin=self.origin,target=self.target,terminal_error=self.terminal_error,
                    left=max(0,math.ceil(self.deadline-time.monotonic())) if self.state in ("waiting","ready") and self.deadline is not None else None)

    def save(self):
        try:
            directory=mission_dir(self.root,self.mission)
            if directory is not None:
                directory.mkdir(parents=True,exist_ok=True)
                atomic(directory/(self.id+".json"),self.record())
        except Exception:
            self.persisted=False
            LOG.exception("Arrival Recovery: presentation record could not be saved")

    def log(self,ap,message):
        try:ap.afc.log("ARRIVAL RECOVERY: "+message+" | source="+self.source)
        except Exception:LOG.exception("Arrival Recovery log unavailable")

    def finish(self,ap,result,reason):
        if self.state in ("success","failed","cancelled"):return
        self.state=result;self.reason=str(reason)[:240];self.ended=time.monotonic()
        if self.started is not None:
            self.save();self.log(ap,result.upper()+" | "+self.reason+" | %.1fs"%(self.ended-self.started))

    def stop_reason(self,ap):
        if self.stop.is_set():return "Manual stop"
        if getattr(ap,"terminate",False) or getattr(ap,"alpha_retire",False):return "Flight computer stopping"
        if not getattr(ap,"afc_route_busy",False):return "Route worker no longer reserved"
        if (ap.afc.early is not self.early or ap.afc.stats is not self.stats or
                getattr(ap,"alpha_mission_id",None)!=self.mission or self.stats.route_started!=self.route_started):return "Flight context changed"
        if (self.early.origin,self.early.target,getattr(self.early,"started",None))!=(self.origin,self.target,self.fsd_started):return "FSD transaction changed"
        if self.early.force_error not in (None,self.terminal_error) or (self.source=="normal" and (self.early.forced or self.early.force_error)):return "FSD failure changed"
        if getattr(ap,"fsd_assist_enabled",False) or any(getattr(ap,k,False) for k in OTHER_MODES):return "Another flight mode requested"
        if ap.afc.calibration.busy or ap.afc.lighthouse_test.busy or ap.afc.star_recovery.active:return "Another controller active"
        if current_request(ap):return "Handover requested"
        if not owns():return "Flight computer authority lost"
        if not game_open():return "Game closed"
        if not enabled(self.root):return "Arrival Recovery disabled"
        return ""

    def retry_missing(self,ap,reason):
        if reason not in self.retry_notices:
            self.retry_notices.add(reason);self.log(ap,"WAIT | "+reason)
        return None,""

    def sample(self,ap):
        """Return (verified arrival or None, terminal reason or empty string)."""
        # Import worker-only dependencies lazily; the supervisor also imports
        # this module for its settings and read-only timer presentation.
        from EDAP_data import (FlagsSupercruise,FlagsInMainShip,FlagsFsdCharging,FlagsFsdJump,
            FlagsScoopingFuel,FlagsOverHeating,FlagsBeingInterdicted,FlagsIsInDanger,FlagsLowFuel,
            Flags2FsdHyperdriveCharging,Flags2FsdScoActive)
        danger=FlagsOverHeating|FlagsBeingInterdicted|FlagsIsInDanger|FlagsLowFuel
        ship=dict(ap.jn.ship_state());d=ap.afc.early.status()
        retry=self.recovery_policy["retry_transient_arrival"]
        if retry:
            # Missing fields may delay only passive observation. Confirmed
            # danger or incompatible context always wins over incomplete data.
            if d and d["Flags"]&danger:return None,"Unsafe ship status"
            if ship.get("afc_game_loaded") is False:return None,"Game session no longer loaded"
            if any(ship.get(k) is not None and ship.get(k)!="" and ship.get(k)!=old for k,old in zip(IDENTITY,self.identity)):
                return None,"Ship or Commander changed"
            if ship.get("afc_route_clear_epoch")!=self.route_clear:return None,"Route changed or cleared"
            if ship.get("cur_star_system") and ship["cur_star_system"] not in (self.origin,self.target):return None,"Unexpected system"
        if retry and ship.get("afc_game_loaded") is None:return self.retry_missing(ap,"Game session data missing")
        if ship.get("afc_game_loaded") is not True:return None,"Game session no longer loaded"
        if retry and any(ship.get(k) is None or ship.get(k)=="" for k in IDENTITY):return self.retry_missing(ap,"Ship identity incomplete")
        if tuple(ship.get(k) for k in IDENTITY)!=self.identity:return None,"Ship or Commander changed"
        if ship.get("afc_route_clear_epoch")!=self.route_clear:return None,"Route changed or cleared"
        current=ship.get("cur_star_system")
        if retry and not current:return self.retry_missing(ap,"System data missing")
        if current not in (self.origin,self.target):return None,"Unexpected system"
        if d and d["Flags"]&danger:return None,"Unsafe ship status"
        if current!=self.target:return None,""
        stamp=ship.get("afc_arrival_epoch")
        if not finite(stamp) or stamp<=self.prior or stamp<self.route_started-2 or stamp>time.time()+2:return None,""
        if retry and self.address is not None and ship.get("afc_arrival_address") is None:return self.retry_missing(ap,"Arrival address missing")
        if self.address is not None and ship.get("afc_arrival_address")!=self.address:return None,"Arrival address differs"
        if not d:return None,""
        f,f2=d["Flags"],d["Flags2"]
        if not f&FlagsSupercruise or not f&FlagsInMainShip or d.get("GuiFocus")!=0:return None,""
        if f&(FlagsFsdCharging|FlagsFsdJump|FlagsScoopingFuel) or f2&(Flags2FsdHyperdriveCharging|Flags2FsdScoActive):return None,""
        if ship.get("status")!="in_supercruise":return None,""
        fuel=ship.get("fuel_percent")
        if retry and not finite(fuel):return self.retry_missing(ap,"Fuel level unknown")
        if not finite(fuel) or fuel<ap.config["FuelThreasholdAbortAP"]:return None,"Low or unknown fuel"
        next_target=ship.get("target")
        if next_target:
            if next_target==current or (d.get("Destination") or {}).get("Name")!=next_target:return None,""
        elif type(ship.get("afc_route_remaining")) is int and ship["afc_route_remaining"]>0:return None,""
        if not foreground():return None,""
        return ship,""

    def wait(self,ap):
        # The old route stack has already unwound, released keys, stopped SCO
        # and invalidated the Watchdog/Lighthouse, at its original terminal exit.
        if self.stop_reason(ap):return None
        limit=self.recovery_policy["arrival_wait"]
        self.started=time.monotonic();self.deadline=self.started+limit
        self.state="waiting";self.save()
        self.log(ap,f"START | +{limit:g}s | "+self.origin+" -> "+self.target)
        # No controller or key command is invoked in this method.
        try:
            while time.monotonic()<self.deadline:
                reason=self.stop_reason(ap)
                if reason:self.finish(ap,"cancelled",reason);return None
                if not threads_stopped(ap):
                    if time.monotonic()-self.started>=self.recovery_policy["arrival_worker_wait"]:
                        self.finish(ap,"failed","Previous controller did not stop");return None
                else:
                    try:ship,reason=self.sample(ap)
                    except (OSError,json.JSONDecodeError):
                        if not self.recovery_policy["retry_transient_arrival"]:raise
                        ship,reason=self.retry_missing(ap,"Temporary observation read error")
                    if reason:self.finish(ap,"failed",reason);return None
                    if ship is not None and time.monotonic()<self.deadline:
                        self.state="ready";return ship
                if getattr(ap.afc,"health",None):ap.afc.health.beat("Flight stage")
                self.stop.wait(min(.25,max(0.,self.deadline-time.monotonic())))
            self.finish(ap,"failed",f"{limit:g}s without verified arrival")
            return None
        except Exception as exc:
            self.finish(ap,"failed","Observation unavailable: "+str(exc))
            return None

    def hand_back(self,ap,verified):
        """Return authority to the existing AFC flight thread, not a second pilot."""
        if self.state!="ready" or self.handback_started or time.monotonic()>=self.deadline:raise RuntimeError("Arrival Recovery: expired handback")
        reason=self.stop_reason(ap)
        if reason:raise RuntimeError("Arrival Recovery: "+reason)
        if not threads_stopped(ap):raise RuntimeError("Arrival Recovery: previous controller still active")
        ship,reason=self.sample(ap)
        if ship is None or ship.get("afc_arrival_epoch")!=verified.get("afc_arrival_epoch") or ship.get("target")!=verified.get("target"):
            raise RuntimeError("Arrival Recovery: context changed before handback "+reason)
        if self.stop_reason(ap) or not threads_stopped(ap):raise RuntimeError("Arrival Recovery: handback cancelled")
        self.handback_started=True
        if not self.early.reconcile_arrived_ownership() or self.early.owned:
            raise RuntimeError("Arrival Recovery: unresolved FSD transaction")
        if self.stop_reason(ap) or time.monotonic()>=self.deadline:raise RuntimeError("Arrival Recovery: handback cancelled")
        # Reconciliation reads journal/status again. Reconfirm the same safe
        # arrival before clearing any remaining terminal latch or enabling AFC.
        ship,reason=self.sample(ap)
        if ship is None or ship.get("afc_arrival_epoch")!=verified.get("afc_arrival_epoch") or ship.get("target")!=verified.get("target"):
            raise RuntimeError("Arrival Recovery: context changed during reconciliation "+reason)
        if self.source!="normal":
            with self.early.watch_lock:
                if self.stop_reason(ap) or not threads_stopped(ap) or self.early.owned:
                    raise RuntimeError("Arrival Recovery: transaction changed during handback")
                # stop_after_failure() can already have released ownership.
                # The original reconciler then returns without clearing the
                # forced/error latches. Apply its completed-arrival cleanup
                # only to the exact transaction captured before terminal exit.
                self.early.committed=False;self.early.forced=False;self.early.force_error=None
                self.early.positioned=False;self.early.recovery=False
                self.early.watch_reset("Confirmed prior arrival")
        if self.stop_reason(ap) or not threads_stopped(ap) or time.monotonic()>=self.deadline:raise RuntimeError("Arrival Recovery: handback cancelled")
        # From here the original flight worker regains normal control. Record
        # the completed leg once, then use its normal FSD Route Assist entry.
        ap.fsd_assist_enabled=True
        if self.stop.is_set() or not owns() or not foreground():raise RuntimeError("Arrival Recovery: authority changed")
        ap.afc.stats.set_active(True)
        if self.source!="normal":
            # This marks only the exact newly verified interval. The old
            # Watchdog/Lighthouse failure and success counters stay untouched.
            ap.afc.stats.watchdog_arrival(ship,self.origin,self.target,lighthouse=self.source=="lighthouse")
        if ap.afc.stats.arrival(ship,self.origin,self.target,self.route_started):
            ap.jump_cnt+=1
            ap.total_dist_jumped+=ship["dist_jumped"]
            ap.afc.star_reference.arm_arrival()
            ap.afc.star_reference.capture(ship)
            ap.afc.performance.confirmed_arrival(ship,ap.afc.stats)
        # Same normal post-jump throttle-zero command, only AFTER verified
        # arrival and handback. No FSD key, no steering during observation.
        if self.stop.is_set() or not ap.fsd_assist_enabled:raise RuntimeError("Arrival Recovery: stopped before normal flight")
        ap.set_throttle_0(repeat=3)
        time.sleep(1)
        if self.stop.is_set() or not ap.fsd_assist_enabled or not owns():raise RuntimeError("Arrival Recovery: stopped before normal flight")
        ap.start_sco_monitoring()
        self.finish(ap,"success","Arrival verified; returning to original route assist")

def prepare(ap,error):
    """Capture only the three exact existing terminal transition failures."""
    if type(error) is not RuntimeError or str(error) not in TERMINAL_ERRORS:return None
    terminal_error=str(error);source=TERMINAL_ERRORS[terminal_error]
    old=ap.afc.early
    if not ap.fsd_assist_enabled or ap.terminate or ap.alpha_retire or not old.owned or ap.afc.auto_recovery.failsafe or ap.afc.auto_recovery.emergency:return None
    if source=="normal":
        if not old.committed or old.forced or old.force_error:return None
    else:
        # finish() also remembers transitions in its local seen_jump variable;
        # committed/force_seen_jump need not be latched on a forced jump. This
        # exact terminal error is emitted only after its bounded transition wait.
        if (not old.forced or not getattr(old,"force_confirmed",False) or old.force_error!=terminal_error or
                bool(getattr(old,"lighthouse_active",False))!=(source=="lighthouse")):return None
    # Already-parsed snapshot, no new journal read before original cleanup.
    ship=dict(ap.jn.ship)
    origin,target=old.origin,old.target
    if not origin or not target or origin==target or ship.get("cur_star_system") not in (origin,target):return None
    # ShipID is an integer; zero is a valid Elite journal identifier.
    if ship.get("afc_game_loaded") is not True:return None
    if not all(ship.get(k) for k in ("type","afc_commander")):return None
    if type(ship.get("ship_id")) is not int or ship["ship_id"]<0:return None
    stats=ap.afc.stats;route=stats.route_started
    if not finite(route):return None
    prior=stats.last if finite(stats.last) else route-2
    if ship.get("cur_star_system")==origin and finite(ship.get("afc_arrival_epoch")):prior=max(prior,ship["afc_arrival_epoch"])
    return ArrivalRecovery(ap,worker_root(),origin,target,ship,prior,route,source,terminal_error)

def snapshot(root,mission,attempt=None):
    """Presentation only. Local per-mission records survive FC handover.
    Abandoned active records count as interrupted, never as live/successful."""
    directory=mission_dir(root,mission)
    if directory is None:return None
    records={};complete=True
    try:
        if directory.is_dir():
            for i,path in enumerate(directory.glob("*.json")):
                if i>=LIMIT:complete=False;break
                try:
                    if not re.fullmatch(r"[a-f0-9]{32}",path.stem) or path.stat().st_size>8192:complete=False;continue
                    p=json.loads(path.read_text(encoding="utf-8"))
                    if p.get("id")!=path.stem or p.get("state") not in STATES:complete=False;continue
                    records[p["id"]]=p
                except (OSError,ValueError,TypeError,AttributeError):complete=False
    except OSError:complete=False
    local=attempt if attempt is not None and attempt.mission==mission and attempt.started is not None else None
    if local is not None:records[local.id]=local.record();complete=complete and local.persisted
    active=bool(local is not None and local.state in ("waiting","ready"))
    live=local.record() if active else {}
    ok=[p for p in records.values() if p["state"]=="success"]
    failed=sum(p["state"]=="failed" for p in records.values())
    interrupted=sum(p["state"]=="cancelled" or p["state"] in ("waiting","ready") and not (active and p["id"]==local.id) for p in records.values())
    return dict(observed=True,complete=complete,enabled=enabled(root),starts=len(records),success=len(ok),failed=failed,
                interrupted=interrupted,active=active,left=live.get("left"),state=live.get("state") if active else "idle",
                reason=local.reason if local is not None else "")

def summary(record):
    if not record or not record.get("observed"):return "ARRIVAL RECOVERY | —"
    def n(key):
        value=record.get(key)
        return ("≥" if not record.get("complete",True) else "")+str(value) if type(value) is int else "—"
    text="ARRIVAL RECOVERY | "+n("success")+"/"+n("starts")+" recovered | "+n("failed")+" failed | "+n("interrupted")+" interrupted"
    if record.get("active") is True and type(record.get("left")) is int:
        left=max(0,record["left"]);text+=" | %02d:%02d"%(left//60,left%60)
    elif not record.get("enabled",True):text+=" | Disabled"
    elif record.get("active") is None:text+=" | Last confirmed"
    return text

class SettingsView:
    def __init__(self,parent,root,action):
        import tkinter as tk
        from tkinter import ttk
        from EDAPProgramSettings import save_json
        frame=ttk.LabelFrame(parent,text="Arrival Recovery",padding=8);frame.pack(fill="x",pady=4)
        value=tk.BooleanVar(master=frame,value=enabled(root))
        ttk.Checkbutton(frame,text="Enable Arrival Recovery",variable=value).pack(anchor="w")
        ttk.Label(frame,text="Only after the original normal, Watchdog or Lighthouse jump-transition arrival timeout. Default +120 seconds; configurable in Developer Options. No flight commands while waiting. Disable to retain the original terminal stop.",wraplength=550).pack(anchor="w",pady=4)
        def save():
            save_json(Path(root)/SETTINGS,{"enabled":value.get()})
            return "Arrival Recovery settings saved"
        ttk.Button(frame,text="Save Arrival Recovery settings",command=lambda:action(save)).pack(anchor="w",pady=4)
