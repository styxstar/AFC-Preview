"""Serial, opt-in SRS terminal handover. Supervisor never emits flight input."""
import math,os,time,uuid
from pathlib import Path
from AFC2Control import atomic,read,owns,isolate,best_effort,begin_return,return_step, wait_pulse, service_pixels
from AFC2Registry import manifest,ids
SRS_TYPE="afc.star-recovery-test"
PROTOCOL=1

def integrated(m):
    return m.get("type")==SRS_TYPE and m.get("srs_protocol")==PROTOCOL

def available(root):
    try:slots=ids(root)
    except (OSError,ValueError,TypeError):return False
    for slot in slots:
        try:
            if integrated(manifest(Path(root)/"flight-computers"/slot,allow_legacy=False)):return True
        except (OSError,ValueError,TypeError):pass
    return False

_ready_until=0.

def update_standby(packet,now):
    global _ready_until
    _ready_until=(packet["at"]+4. if fresh(packet,now,4) and packet.get("srs_ready") is True
                  and packet.get("srs_enabled") is True else 0.)

def enabled_here():
    if os.environ.get("AFC2_SUB_MODES")=="1":return time.time()<_ready_until
    return os.environ.get("AFC_SRS_AVAILABLE")=="1"

def identity(ship):
    return [ship.get(k) for k in ("afc_commander","ship_id","type","cur_star_system")]

def finite(x):return type(x) in (float,int) and math.isfinite(x)

def terminal_record(ap,exc):
    """Called only at the existing terminal exception boundary, before cleanup."""
    from EDAPStarRecovery import StarDrop
    from AFC2Mission import snapshot
    if not isinstance(exc,StarDrop) or not ap.fsd_assist_enabled or ap.terminate or not enabled_here():return None
    if not ap.afc.options.get("star_emergency") or not owns():return None
    ship=ap.jn.ship_state()
    drop=ship.get("afc_sc_exit_epoch");now=time.time()
    if not finite(drop) or not -1<=now-drop<=30 or ship.get("sc_exit_body_type")!="Star" or ship.get("status")!="in_space":return None
    who=identity(ship)
    if not all(x is not None and x!="" for x in who) or not ship.get("target") or ship.get("target")==ship.get("cur_star_system"):return None
    record=snapshot(ap,"FSD")
    if record.get("ship",{}).get("target")!=ship.get("target"):return None
    return dict(protocol=PROTOCOL,token=uuid.uuid4().hex,identity=who,drop=drop,record=record)

def request_after_cleanup(ap,request):
    """Original route stack has ended. Wait passively, never send a key."""
    if not request or ap.terminate or not owns() or ap.afc.early.owned:return None
    import threading
    # Give signalled subordinate workers a bounded join; no grant until they stop.
    deadline=time.monotonic()+2.
    for worker in (getattr(ap.afc.early,"watch_thread",None),getattr(ap,"_sc_sco_active_loop_thread",None),getattr(ap,"honk_thread",None)):
        if worker is not None and worker is not threading.current_thread() and worker.is_alive():
            worker.join(max(0.,deadline-time.monotonic()))
            if worker.is_alive():
                ap.afc.log("SRS refused: previous flight worker still alive");return None
    session=Path(os.environ["AFC_ALPHA_CONTROL_SESSION"])
    token=request["token"];ap.srs_token=token;ap.srs_waiting=True;ap.srs_cancel=False
    done=False
    try:
        ap.overlay.overlay_clear();ap.overlay.overlay_afc_ring(None)
        notice=""
        challenge=None
        resumed=False
        while not ap.terminate and not ap.srs_cancel:
            reply=read(session/"srs-reply.json")
            result=reply.get("result") if reply.get("token")==token and fresh(reply,time.time(),6) else None
            wait_pulse(ap,"SRS",token,result)
            pixels=service_pixels(ap,result)
            if result in ("failed","refused"):
                done=True
                ap.afc.log("SRS: "+str(reply.get("reason","Recovery not completed")))
                return None
            packet=dict(request,state="released",renew=1,at=time.time())
            reason=""
            if result=="hold":
                challenge=None
                resumed=False
                reason=reply.get("reason") or "Rücknahme im Supervisor prüfen"
            elif result in ("returning","returned","committed") or result is None and resumed:
                from AFC2Mission import valid
                record=dict(request["record"],created=time.time(),transfer_learning=False)
                ship=ap.jn.ship_state()
                nonce=reply.get("nonce") if result else challenge
                if (not isinstance(nonce,str) or len(nonce)!=32 or identity(ship)!=request["identity"]
                        or record.get("mission_id")!=ap.alpha_mission_id
                        or ship.get("afc_arrival_epoch")!=record["ship"].get("afc_arrival_epoch")
                        or not valid(ap.afc.early.status(),ship,record,"cold")):
                    reason="Ursprünglicher Auftrag und Flugzustand nicht bestätigt"
                elif not pixels:
                    reason="SRS · warte auf frisches Cockpitbild"
                    if result=="committed" and resumed and challenge==nonce:packet["resume"]=nonce
                elif result=="returning":
                    challenge=nonce
                    resumed=False
                    packet["accept"]=nonce
                elif challenge==nonce and result in ("returned",None):
                    packet["resume"]=nonce
                    resumed=True
                elif result=="committed" and challenge==nonce and resumed and owns():
                    done=True
                    ap.afc.log("SRS: verified return to original route")
                    return dict(token=token,kind="cold",record=record)
            try:
                atomic(session/"srs-request.json",packet)
            except (OSError,ValueError):
                reason="Keine Busverbindung · Auftrag bleibt gesichert"
            if reason and reason!=notice:ap.afc.log("SRS · "+reason)
            notice=reason
            time.sleep(.20)
        return None
    finally:
        if not done:
            try:atomic(session/"srs-request.json",dict(request,state="cancelled",at=time.time()))
            except Exception:pass
        ap.srs_waiting=False;ap.srs_token=None
        service_pixels(ap,"exit")

def fresh(packet,now,seconds=5.):
    return finite(packet.get("at")) and 0<=now-packet["at"]<=seconds

class Coordinator:
    """One transaction, one broker owner. Does not use normal A/B failover."""
    def __init__(self,s):
        self.s=s;self.tx=None;self.seen=set();self.standby_source=None
    def slot(self):
        for slot in self.s.slot_ids:
            try:
                if integrated(self.s.module(slot)):return slot
            except (OSError,ValueError,TypeError):pass
        return None
    def ready(self,slot,now):
        w=self.s.workers.get(slot)
        if not w or w["proc"].poll() is not None or w["state"]!="READY":return False
        p=read(w["session"]/"ready.json")
        return bool(self.s.registration(slot) and p.get("srs_ready") is True and fresh(p,now))
    def post(self,slot,topic,data):
        w=self.s.workers.get(slot)
        if w:atomic(w["session"]/topic,data)
    def reply(self,src,token,result,reason="",nonce=None):
        self.post(src,"srs-reply.json",dict(token=token,result=result,reason=reason,at=time.time(),nonce=nonce))
    def status(self,tx,active):
        self.post(tx["source"],"srs-status.json",dict(token=tx["token"],active=active,at=time.time(),
                   capture_safe=tx.get("capture_safe",False)))
    def grant(self,slot):
        s=self.s
        old=s.active
        gate=s._broker().gate
        with gate.lock:
            if slot and hasattr(s,"survey") and (not s.survey.permitted() or s.survey.panic()):
                raise RuntimeError("Bedienrecht entzogen")
            s.active=None
            gate.grant(s.workers[slot]["token"] if slot else None)
            s.active=slot
        if s.bus:best_effort(s,"SRS audit",s.bus.authority_event,old,slot)

    def retire(self,tx):
        s=self.s
        best_effort(s,"SRS · Entzug",self.post,tx["target"],"srs-activate.json",
                    dict(token=tx["token"],cancel=True))
        best_effort(s,"SRS · Status",self.status,tx,False)

    def cancel(self,reason="Operator stop",*,stop=False):
        tx=self.tx
        if not tx:return
        s=self.s
        self.tx=None
        self._finish_wait(tx,"Anfrage beendet")
        if hasattr(s,"survey") and s.survey.trigger in ("F12","Freigabe abgelaufen"):stop=True
        isolate(s,tx,reason,stop=stop)
        if hasattr(s,"survey"):s.survey.parked()
        self.retire(tx)
        best_effort(s,"SRS · Meldung",self.reply,tx["source"],tx["token"],
                    "failed" if stop else "hold",reason)

    def recover(self,tx):
        s=self.s
        s.survey._begin()
        self.tx=s.pending=tx
        s.workers[tx["source"]]["state"]="SRS_WAIT"
        tx["recovery"]=True
        begin_return(tx,time.time())

    def _question(self,tx,now,why):
        """Only after an independently confirmed SRS result, never mid-flight."""
        s=self.s
        gate=s._broker().gate
        if (not tx.get("renew") or tx["phase"] not in ("RETURNING","RETURNED")
                or tx.get("recovery") or s.pending is not tx or s.active is not None
                or gate.owner or gate.held or gate.mouse or gate.releasing):
            self.cancel(why)
            return
        if not tx.get("check"):
            begin_return(tx,now)  # invalidate the previous pair of receipts
            tx["check"]=dict(state="WAITING",reason=why,start=time.monotonic(),
                             next=0.,last_reply=tx.get("last_reply"),last_check=None,
                             generation=gate.generation,queries=0)
            best_effort(s,"SRS · Nachfrage",s.event,"SRS · FC-"+tx["source"]+
                        " · WAITING · "+why+" · Auftrag erhalten · Eingaben frei · neue Rückfrage")
        check=tx["check"]
        if time.monotonic()>=check["next"]:
            check["queries"]+=1
            check["next"]=time.monotonic()+min(.35*check["queries"],1.5)
            check["last_check"]=now
            best_effort(s,"SRS · Rückfrage",self.reply,tx["source"],tx["token"],
                        "returning",nonce=tx["nonce"])
            best_effort(s,"SRS · Anzeige",self.post,tx["source"],"srs-status.json",
                        dict(token=tx["token"],active=False,at=now,
                             capture_safe=tx.get("capture_safe",False),waiting=True))

    def _finish_wait(self,tx,reason):
        check=tx.pop("check",None)
        if check:
            duration=time.monotonic()-check["start"]
            best_effort(self.s,"SRS · Rückgabe",self.s.event,
                        f"SRS · FC-{tx['source']} · {reason} · Wartezeit {duration:.3f} s"
                        f" · {check['queries']} Nachfragen")

    def _return(self,tx,request,now):
        s=self.s
        src,token=tx["source"],tx["token"]
        if tx.get("renew") and "accept" in request and "resume" in request:
            self._question(tx,now,"SRS · widersprüchliche FC-Quittung")
            return
        if tx.get("check"):
            check=tx["check"]
            if s._broker().gate.generation!=check["generation"]:
                self.cancel("SRS · Steuerungszuordnung geändert")
                return
            if (request.get("accept")!=tx["nonce"] or request["at"]<tx["return_at"]
                    or not fresh(request,now,2)):
                self._question(tx,now,check["reason"])
                return
            self._finish_wait(tx,"RECOVERING · aktuelle FC-Quittung")
            tx["return_at"]=now
        elif tx.get("renew") and now-tx["return_at"]>10:
            self._question(tx,now,"Rückgabe an FC erneut bestätigen")
            return
        def notify(state):
            self.reply(src,token,state,nonce=tx["nonce"])
        try:
            if not return_step(s,tx,request,now,self.grant,notify):return
        except OSError as exc:
            self._question(tx,now,"SRS · Rückgabekanal · "+str(exc))
            return
        except Exception as exc:
            self.cancel("SRS · Rücknahme: "+str(exc))
            return
        self.tx=None
        if hasattr(s,"survey"):s.survey.disarm()
        s.workers[src]["receipt"]=("srs",token,tx["nonce"],s._broker().gate.generation)
        best_effort(s,"SRS · Rücknahme",s.event,"SRS · FC-"+src+" hat die ursprüngliche Route bestätigt")

    def poll(self):
        s=self.s
        now=time.time()
        tx=self.tx
        if tx:
            src,dst=tx["source"],tx["target"]
            sw,dw=s.workers.get(src),s.workers.get(dst)
            waiting=tx.get("renew") and tx["phase"] in ("RETURNING","RETURNED")
            if (not sw or sw["proc"].poll() is not None or sw["token"]!=tx["source_key"]
                    or not waiting and not s.registration(src) or s.pending is not tx):
                self.cancel("Anfordernder FC nicht mehr gebunden",stop=True)
                return
            request=read(sw["session"]/"srs-request.json")
            quiet=read(sw["session"]/"srs-quiesced.json")
            now=time.time()
            if request.get("state")=="cancelled" and request.get("token")==tx["token"]:
                self.cancel("FC hat abgebrochen",stop=True)
                return
            if (request.get("token")!=tx["token"] or request.get("state")!="released"
                    or not fresh(request,now,10) or quiet.get("token")!=tx["token"] or not fresh(quiet,now,10)
                    or request.get("identity")!=tx["identity"] or request.get("drop")!=tx["drop"]
                    or request.get("record")!=tx["record"] or request.get("protocol")!=PROTOCOL):
                self._question(tx,now,"SRS-Auftrag oder Ruhebestätigung fehlt")
                return
            if waiting and (not s.registration(src) or not fresh(quiet,now,2)
                    or tx.get("check") and quiet["at"]<tx["return_at"]):
                self._question(tx,now,"Aktuelle FC-Bestätigung ausstehend")
                return
            tx["last_reply"]=request["at"]
            if tx["phase"] in ("RETURNING","RETURNED"):
                self._return(tx,request,now)
                return
            if (not dw or dw["proc"].poll() is not None or dw["token"]!=tx["target_key"]
                    or not s.registration(dst) or s.active!=dst or s._broker().gate.owner!=dw["token"]):
                self.cancel("SRS-Prozess, Bindung oder Autorität verloren")
                return
            result=read(dw["session"]/"srs-result.json")
            now=time.time()
            if result.get("token")==tx["token"]:
                success=(result.get("released") is True and fresh(result,now,10)
                         and result["at"]>=tx["started"] and result.get("result")=="success"
                         and result.get("identity")==tx["identity"]
                         and result.get("sc") is True and result.get("heat") is False)
                if not success:
                    self.cancel(str(result.get("reason") or "SRS-Rückgabe nicht bestätigt"))
                    return
                self.grant(None)
                dw["state"]="BOOTING"
                dw["started"]=now
                self.retire(tx)
                begin_return(tx,now)
                self._return(tx,request,now)
                return
            heartbeat=read(dw["session"]/"ready.json")
            if not fresh(heartbeat,time.time(),30):
                self.cancel("SRS heartbeat lost")
                return
            if now-tx.get("status_at",0)>.5:
                tx["status_at"]=now
                self.status(tx,True)
            return
        if s.pending or s.active is None:return
        dst=self.slot()
        if not dst or dst==s.active:return
        src=s.active;sw=s.workers.get(src)
        target=s.workers.get(dst)
        if target and self.standby_source!=(target["session"],src):
            self.post(dst,"srs-standby.json",dict(source=src,at=now));self.standby_source=(target["session"],src)
        if not sw or sw["state"]!="ACTIVE" or not s.registration(src):return
        request=read(sw["session"]/"srs-request.json")
        token=request.get("token")
        if not isinstance(token,str) or len(token)!=32 or token in self.seen or request.get("state")!="released":return
        quiesced=read(sw["session"]/"srs-quiesced.json")
        now=time.time()
        if quiesced.get("token")!=token or not fresh(quiesced,now,10):return
        self.seen.add(token)
        who=request.get("identity");drop=request.get("drop");record=request.get("record",{})
        if (request.get("protocol")!=PROTOCOL or not fresh(request,now,10) or not finite(drop) or not -1<=now-drop<=45
            or not isinstance(who,list) or len(who)!=4 or not all(x is not None and x!="" for x in who)
            or record.get("mode")!="FSD" or not record.get("ship",{}).get("target")
            or (hasattr(s,"modes") and not s.modes.enabled(src,"SRS"))
            or src==dst or not dst or not self.ready(dst,now) or s._broker().gate.owner!=sw["token"]):
            self.reply(src,token,"refused","SRS not ready or terminal request invalid");return
        dw=s.workers[dst];ready=read(dw["session"]/"ready.json")
        tx=dict(kind="srs",phase="ACTIVE",source=src,target=dst,token=token,identity=who,
                drop=drop,record=record,started=now,source_key=sw["token"],target_key=dw["token"],
                capture_safe=ready.get("srs_capture_safe") is True,renew=request.get("renew")==1)
        if ready.get("source")!=src:
            self.reply(src,token,"refused","SRS standby calibration belongs to a different FC")
            return
        self.tx=s.pending=tx
        try:
            if hasattr(s,"survey"):
                s.survey.pending_rescue=None
                if not s.survey.armed:s.survey._begin()
            self.grant(dst)
            sw["state"]="SRS_WAIT"
            dw["state"]="ACTIVE"
            self.post(dst,"srs-activate.json",dict(request,source=src,at=now))
            self.status(tx,True)
            self.reply(src,token,"active")
            s.event("SRS active: "+src+" -> "+dst)
        except Exception as exc:
            self.cancel("Activation failed: "+str(exc))
