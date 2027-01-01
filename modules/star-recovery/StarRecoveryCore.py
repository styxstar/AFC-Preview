"""Independent, test-only star-drop recovery state machine. No game I/O."""
from dataclasses import dataclass
import math

@dataclass(frozen=True)
class Snapshot:
    identity: tuple = ()
    valid: bool = False
    sc: bool = False
    journal_sc: bool = False
    jump: bool = False
    charge: bool = False
    hyper: bool = False
    cooldown: bool = False
    masslock: bool = False
    heat: bool = False
    star_drop: float | None = None
    status_epoch: float = 0.
    ammo: int | None = None
    loadout: object = None
    invalid_reason: str = ""
    transient_status: bool = False

def steering(off):
    """Existing compass angles; never turn from a missing/ambiguous reading."""
    if not off or off.get("afc_conf",0)<.75:return None
    try:
        p,y,z=map(float,(off["pit"],off["yaw"],off["z"]))
    except (KeyError,ValueError,TypeError):return None
    if not all(map(math.isfinite,(p,y,z))) or z not in (-1.,1.) or max(abs(p),abs(y))>180.01:return None
    if z>0 and max(abs(p),abs(y))<=1.5:return None
    # Rear angles are both large. Use the actual tangent components.
    if z<0:
        try:x,v=map(float,(off["x"],off["y"]))
        except (KeyError,ValueError,TypeError):
            return ("pit",45.) if max(abs(p),abs(y))<2 else None
        if not all(map(math.isfinite,(x,v))) or math.hypot(x,v)>1.08:return None
        if math.hypot(x,v)<.025:return "pit",45.
        depth=-math.sqrt(max(0.,1.-min(1.,x*x+v*v)))
        axis,component=("pit",v) if abs(v)>=abs(x) else ("yaw",x)
        return axis,math.degrees(math.atan2(component,depth))
    return ("pit",p) if abs(p)>=abs(y) else ("yaw",y)

def angular_error(off):
    if not off or off.get("afc_conf",0)<.75:return None
    try:
        x,y,z=map(float,(off["x"],off["y"],off["z"]))
        r=math.hypot(x,y)
        if z not in (-1.,1.) or not math.isfinite(r) or r>1.08:return None
        return math.degrees(math.acos(z*math.sqrt(max(0.,1.-min(1.,r*r)))))
    except (KeyError,ValueError,TypeError):return None

def escape_direction(view):
    """Before charge: use only the broad star-field observation."""
    roll=view.get("roll",0)
    if roll:return "roll",roll
    if view["bright"]:return "pit",24. if view.get("bright_percent",0)>=60 else 12.
    return None

def turn_duration(axis,angle,rate,phase):
    """Bound each pulse; acquire new evidence between pulses, not while a key is held."""
    cap=.65
    if axis=="pit" and phase=="TURN AWAY" and abs(angle)>=24:cap=1.25
    if axis in ("pit","yaw") and phase=="ALIGN ESCAPE VECTOR" and abs(angle)>=30:cap=1.6
    return max(.045,min(cap,abs(angle)/rate*.85))

class Recovery:
    ACTIVE={"TURN AWAY","WAIT FSD","WAIT CHARGE","WAIT ESCAPE VECTOR","ALIGN ESCAPE VECTOR","CONFIRM SC","CLEAR STAR"}
    def __init__(self,io,now,use_heat_sinks=True,invalid_wait=2):
        self.io=io;self.phase="OBSERVING";self.armed_at=now;self.invalid_wait=invalid_wait
        self.last_sc=None;self.seen=set();self.identity=();self.incident=0
        self.success=0;self.failed=0;self.interrupted=0
        self.use_heat_sinks=bool(use_heat_sinks);self.hot=False;self.sinks=0
        self.use_speed50=False;self.commanded_speed=None;self.full_alignment=False
        self.reason="";self.invalid_since=None;self.requested=None;self.drop=None
        self.started=None;self.turn_total=0.;self.clear_started=False
        self.last_move=None;self.recheck=None
        self.pitch_steps=0;self.roll_steps=0;self.charge_search_steps=0;self.pitched_away=False
        self.lower_steps=0;self.charge_at=None;self.marker_hits=0;self.charge_elapsed_logged=False;self.pitch_commanded=0.
    @property
    def active(self):return self.phase in self.ACTIVE
    def state(self,p,reason=""):
        self.phase=p;self.reason=reason;self.io.log("phase",phase=p,reason=reason)
    def arm(self,now):
        if self.active:raise RuntimeError("Recovery already active")
        self.last_sc=None;self.armed_at=now;self.state("OBSERVING")
    def revoke_escape_gate(self,reason):
        if self.marker_hits or self.phase=="ALIGN ESCAPE VECTOR":
            self.io.log("escape_gate_revoked",reason=reason)
        self.marker_hits=0;self.last_move=None;self.recheck=None
        if self.phase=="ALIGN ESCAPE VECTOR":self.state("WAIT ESCAPE VECTOR",reason)
    def stop(self):
        self.revoke_escape_gate("Manual stop")
        if self.active:self.interrupted+=1
        self.state("DISARMED","Manual stop");self.io.release();self.last_sc=None
    def fail(self,reason):
        self.revoke_escape_gate(str(reason))
        if self.active:self.failed+=1
        self.state("FAILED",str(reason));self.io.release();self.last_sc=None
    def cooling(self,s):
        # One request per observed overheating episode. Elite owns inventory;
        # neither reported nor cached ammunition may inhibit the request.
        if not s.heat:self.hot=False;return
        if self.hot:return
        self.hot=True
        if not self.use_heat_sinks:
            self.io.log("heat_sink_skipped",reason="disabled");return
        if not self.io.has_sink():
            self.io.log("heat_sink_skipped",reason="keyboard binding unavailable");return
        self.io.send("DeployHeatSink",.08)
        self.sinks+=1
        self.io.log("heat_sink_requested",requests=self.sinks)

    def ensure_speed(self,speed):
        if self.commanded_speed==speed:return True
        key={"Speed0":"SetSpeedZero","Speed50":"SetSpeed50","Speed100":"SetSpeed100"}[speed]
        result=self.io.send(key,.08)
        if isinstance(result,tuple) and not result[1]:return False
        self.commanded_speed=speed
        self.io.log("recovery_throttle",speed=speed,phase=self.phase)
        return True
    def alignment_speed(self,off):
        if not self.use_speed50:return "Speed100"
        if off and off.get("afc_conf",0)>=.75 and off.get("z")==1:
            if off.get("source")=="blue+compass" or max(abs(off["pit"]),abs(off["yaw"]))<=18:
                self.full_alignment=True
        return "Speed100" if self.full_alignment else "Speed50"
    def escape_turn(self,view,speed,charging=False):
        move=escape_direction(view)
        if not charging and move is None and view.get("below") and self.lower_steps<4:
            # Broader stellar field still below the nose; no compass required.
            move=("pit",8.);self.lower_steps+=1
        if charging:
            # A missing point alone cannot authorize an arbitrary turn.
            if (not view["glare"] or view["ready"] or view.get("roll") or
                not self.pitched_away or self.charge_search_steps>=4):return False
            move=("pit",8.)
        if not move:return False
        axis,angle=move
        if not charging and speed=="Speed0" and self.use_speed50:speed="Speed50"
        if axis=="pit":
            # Never keep circling on glare without a previous star-away turn
            # or current evidence that the star is in the lower field.
            if not view["bright"] and not (self.pitched_away or view.get("below")):return False
            if self.pitch_steps>=20 or self.pitch_commanded>=240:
                self.fail("Star/compass pitch search budget exhausted");return True
            angle=min(angle,240-self.pitch_commanded)
            self.pitch_commanded+=angle
            self.pitch_steps+=1
            if view["bright"] or view.get("below"):self.pitched_away=True
        else:
            if self.roll_steps>=14:
                self.fail("Star orientation roll search budget exhausted");return True
            self.roll_steps+=1
            self.pitched_away=False
        if not self.ensure_speed(speed):return True
        if charging:self.charge_search_steps+=1
        self.io.log("escape_orientation_move",axis=axis,angle=angle,speed=speed,view=view)
        self.turn_total+=self.io.turn(axis,angle,speed)
        return True
    def start_incident(self,s,now):
        drop=s.star_drop;key=(s.identity,drop)
        self.seen.add(key);self.identity=s.identity;self.drop=drop;self.incident+=1
        self.started=now;self.requested=None;self.turn_total=0.;self.clear_started=False
        self.hot=False;self.invalid_since=None;self.last_move=None;self.recheck=None
        self.pitch_steps=0;self.roll_steps=0;self.charge_search_steps=0;self.pitched_away=False
        self.lower_steps=0;self.charge_at=None;self.marker_hits=0;self.charge_elapsed_logged=False;self.pitch_commanded=0.
        self.commanded_speed=None;self.full_alignment=False
        self.state("TURN AWAY")
        self.ensure_speed("Speed0")
        self.cooling(s)
        self.io.begin_incident(s)
    def begin_handoff(self,s,now,request):
        drop=request.get("drop")
        if (self.phase!="STANDBY" or not s.valid or s.sc or s.journal_sc or s.jump or s.hyper or s.charge or
            not isinstance(drop,(int,float)) or not -1<=now-drop<=45 or s.star_drop!=drop or
            s.status_epoch<drop-2 or list(s.identity)!=request.get("identity") or (s.identity,drop) in self.seen):
            return False
        self.start_incident(s,now);return True
    def step(self,s,now):
        if self.phase=="FAILED":
            # A failed incident stays finished. Only new, confirmed SC evidence
            # can rearm observation; the consumed drop remains in self.seen.
            if s.valid and s.sc and s.journal_sc and not (s.jump or s.hyper or s.charge):
                self.state("OBSERVING","Fresh Supercruise confirmed after failed incident")
                self.last_sc=(s.identity,now)
            return
        if self.phase=="OBSERVING":
            if s.jump or s.hyper or s.charge:
                self.last_sc=None
                return
            if s.valid and s.sc and s.journal_sc:
                self.last_sc=(s.identity,now)
                return
            drop=s.star_drop
            key=(s.identity,drop)
            if (s.valid and not s.sc and not s.journal_sc and not s.jump and not s.hyper
                and self.last_sc and self.last_sc[0]==s.identity and now-self.last_sc[1]<=30
                and isinstance(drop,(float,int)) and self.armed_at<=drop<=now+1
                and now-drop<=20 and s.status_epoch>=drop-2 and key not in self.seen):
                self.start_incident(s,now)
            return
        if not self.active:return
        if s.identity and s.identity!=self.identity:
            self.fail("Ship, commander or system changed");return
        if s.hyper:
            self.fail("Unexpected hyperspace charge");return
        if not s.valid:
            self.io.release();self.revoke_escape_gate("Status/focus unavailable")
            if self.invalid_since is None:self.invalid_since=now
            if now-self.invalid_since>self.invalid_wait:self.fail("Cockpit/status/focus unavailable")
            return
        self.invalid_since=None
        if now-self.started>240:
            self.fail("Rescue time budget exceeded");return
        if not s.sc and s.status_epoch<self.drop-2:
            self.fail("Pre-drop status cannot authorize input");return
        if s.jump:
            self.io.release();self.revoke_escape_gate("Jump transition")
            return
        if s.sc:
            self.revoke_escape_gate("SC transition")
            if self.phase=="CLEAR STAR":return
            if self.requested is None:
                self.fail("Unexpected manual SC entry");return
            self.state("CONFIRM SC")
            if s.journal_sc:
                self.state("CLEAR STAR")
                self.io.clear_star()
                if not self.active:return
                self.success+=1;self.io.release()
                self.io.log("recovery_success",incidents=self.incident,sinks=self.sinks)
                self.last_sc=None;self.state("OBSERVING","SC and star passage confirmed")
            return
        if s.journal_sc:
            self.io.release();self.revoke_escape_gate("Journal SC transition");return
        self.cooling(s)
        if self.phase=="CONFIRM SC":
            self.fail("SC entry lost before confirmation");return
        if self.phase=="TURN AWAY":
            if s.charge:
                self.fail("Unexpected charge before own low-wake request");return
            view=self.io.escape_view()
            if self.escape_turn(view,"Speed0"):return
            if view["bright"]:
                self.fail("Star/compass orientation uncertain; no blind rotation");return
            self.io.log("escape_view_clear",view=view)
            if self.ensure_speed("Speed100"):self.state("WAIT FSD")
            return
        if self.phase=="WAIT FSD":
            if s.charge:
                self.fail("Unexpected charge before own low-wake request");return
            if s.cooldown or s.masslock:return
            view=self.io.escape_view()
            if escape_direction(view) or (view.get("below") and self.lower_steps<4):
                if self.ensure_speed("Speed0"):self.state("TURN AWAY","Recheck before FSD")
                return
            self.requested=now
            try:self.io.send("Supercruise",.12)
            except BaseException:
                self.requested=None;raise
            self.state("WAIT CHARGE");return
        if self.requested is not None and now-self.requested>90:
            self.fail("Low-wake escape not confirmed; no second FSD toggle");return
        if self.phase=="WAIT CHARGE":
            if s.charge:
                self.charge_at=now
                self.io.log("fsd_charge_confirmed",seconds_since_request=round(now-self.requested,3))
                self.state("WAIT ESCAPE VECTOR")
            else:
                if now-self.requested>8:self.fail("Low-wake charge not confirmed")
                return
        if self.phase in ("WAIT ESCAPE VECTOR","ALIGN ESCAPE VECTOR"):
            if not s.charge:
                self.io.release();self.revoke_escape_gate("Charge no longer visible")
                if now-self.requested>8:self.fail("Charge lost; no second FSD toggle")
                return
            elapsed=max(0.,now-self.charge_at)
            if elapsed>=5 and not self.charge_elapsed_logged:
                self.charge_elapsed_logged=True
                self.io.log("fsd_nominal_charge_elapsed",seconds=round(elapsed,3),marker_hits=self.marker_hits)
            # Two fresh detections authorize this own uninterrupted charge.
            # The pulsing triangle is not a continuous navigation prerequisite.
            if self.marker_hits<2:
                if not self.io.escape_marker():
                    self.marker_hits=0
                    return
                self.marker_hits+=1
                if self.marker_hits<2:return
                self.io.log("escape_triangle_confirmed",seconds_since_charge=round(elapsed,3),seconds_since_request=round(now-self.requested,3))
                self.state("ALIGN ESCAPE VECTOR")
            off=self.io.navigation()
            if self.phase!="ALIGN ESCAPE VECTOR":return
            move=steering(off)
            err=angular_error(off)
            if not off or off.get("afc_conf",0)<.75:
                view=self.io.escape_view(reuse=True)
                if self.escape_turn(view,self.commanded_speed or "Speed100",charging=True):
                    self.last_move=None;self.recheck=None
                return
            speed=self.alignment_speed(off)
            if speed=="Speed100" and not self.ensure_speed(speed):return
            if err is not None and self.last_move:
                axis,angle,before,at=self.last_move
                self.last_move=None
                if now-at<=6:
                    self.io.log("steering_effect",axis=axis,angle=angle,before=before,after=err,delta=err-before)
                    if err>before+5:
                        self.recheck=(off["z"],err,now)
                        self.io.log("steering_recheck",reason="error increased")
                        return
            if self.recheck and err is not None:
                z,previous,at=self.recheck
                self.recheck=None
                if now-at<=3 and (off["z"]!=z or abs(err-previous)>12):
                    self.recheck=(off["z"],err,now)
                    return
            if move:
                self.io.log("steering_choice",axis=move[0],angle=move[1],offset=off)
                if not self.ensure_speed(speed):return
                self.io.turn(*move,speed)
                if err is not None and self.phase=="ALIGN ESCAPE VECTOR":self.last_move=(*move,err,now)
            return
