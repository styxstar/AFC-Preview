"""Supervisor-side VSS handover. Navigation and SRS keep their own policies."""
from __future__ import annotations

import ctypes
import os
from pathlib import Path
import json
import sys
import threading
import time
import uuid

import AFC2Survey as spec
from AFC2SurveyGate import Scope, RescueOnly
from AFC2Control import atomic,read,best_effort,isolate,begin_return,return_step
from AFC2Registry import NAV_TYPE
from AFC2SurveyStats import record

V=spec.SLOT


def stop_pressed():
    return os.name=="nt" and bool(ctypes.windll.user32.GetAsyncKeyState(0x7b)&0x8000)


class Renewal:
    """One outstanding question. The job survives, a revoked grant never does."""
    def __init__(self, coordinator):
        self.c = coordinator
        self.s = coordinator.s
        self.last = None

    def event(self, tx, text):
        best_effort(self.s, "Wiederaufnahme", self.s.event,
                    f"VSS · FC-{tx['source']} · {tx['phase']} · {text}")

    @staticmethod
    def peer(worker, info):
        # A Windows venv launcher remains alive and runs the actual service
        # in a direct child. Pin one endpoint to this launch and session.
        if not worker or type(info.get("renew")) is not int or info["renew"] != 1:
            return False
        proc, pid, epoch = worker["proc"], info.get("pid"), info.get("epoch")
        if (type(pid) is not int or not 0 < pid < 2**32 or
                not isinstance(epoch, str) or len(epoch) != 32 or proc.poll() is not None):
            return False
        key = (worker["token"], proc.pid, pid, epoch)
        pinned = worker.get("vss_endpoint")
        if pinned and pinned[0] != key:
            return False
        if not pinned and "vss_launch" in worker:
            # One damaged initial heartbeat must not pin the wrong session.
            status = read(worker["session"]/"vss-status.json")
            if (not spec.fresh(info,5) or not isinstance(status,dict)
                    or not spec.fresh(status,5) or status.get("epoch") != epoch
                    or any(ch not in "0123456789abcdef" for ch in epoch)):
                return False
        if proc.pid == pid:
            if "vss_launch" in worker:
                worker.setdefault("vss_endpoint", (key, None))
            return True
        if "vss_launch" not in worker:
            return False
        import psutil
        try:
            if pinned:
                return pinned[1].is_running()
            parent = psutil.Process(proc.pid)
            child = next((p for p in parent.children() if p.pid == pid), None)
            if (not child or child.ppid() != proc.pid or child.create_time() < parent.create_time()
                    or child.name().lower() != "pythonw.exe"
                    or tuple(map(Path, child.cmdline()[-2:])) != worker["vss_launch"]
                    or not child.is_running() or proc.poll() is not None):
                return False
            worker["vss_endpoint"] = (key, child)
            return True
        except (psutil.Error, OSError, ValueError, OverflowError):
            return False

    @staticmethod
    def returning(tx):
        return tx["phase"] in ("RETURNING", "RETURNED", "CHECKING")

    def decide(self, tx, reason):
        """Use the original fail-closed protocol for non-negotiating clients."""
        if not tx.get("renew") or tx["phase"] == "DROP" or tx.get("recovery"):
            self.c.cancel(reason)
            return
        if tx.get("check"):
            return
        s, c = self.s, self.c
        gate = s._broker().gate
        with gate.lock:
            if s.pending is not tx or s.active not in (None, V):
                c.cancel("Konkurrierende Übergabe")
                return
            old = s.active
            s.active = None
            if gate.owner or gate.held or gate.mouse:
                try:
                    gate.grant(None)
                except RuntimeError:
                    pass  # independent release continues
            now = time.time()
            state = tx["check"] = dict(start=time.monotonic(), at=now, last_check=None,
                        state="WAITING", reason=str(reason)[:270], generation=gate.generation,
                        last_reply=tx.get("last_reply"), next=0., queries=0)
            if old and s.bus:
                best_effort(s, "VSS audit", s.bus.authority_event, old, None)
        if V in s.workers and not self.returning(tx) and s.workers[V]["state"] != "STOPPING":
            s.workers[V]["state"] = "VSS_PAUSED"
        tx.pop("nonce", None)
        c.health = state["reason"]
        self.question(tx)
        self.event(tx, f"WAITING · {c.health} · Auftrag erhalten · Generation {gate.generation} · "
                   + ("Lösen offen" if gate.releasing else "Eingaben frei"))

    def question(self, tx):
        tx["serial"] += 1
        tx["check"].update(nonce=uuid.uuid4().hex, asked=time.time(), next=0.,
                           checkpoint=self.c.guard.phase if self.c.guard else "flight")

    def stop(self, tx, outcome):
        check = tx.pop("check", None)
        if not check:
            return
        seconds = max(0., time.monotonic() - check["start"])
        tx["wait_s"] = tx.get("wait_s", 0.) + seconds
        tx["waits"] = tx.get("waits", 0) + 1
        self.last = dict(seconds=round(seconds, 3), reason=check["reason"],
                         queries=check["queries"], at=time.time(), outcome=outcome)
        self.event(tx, f"{outcome} · Wartezeit {seconds:.3f} s · {check['queries']} Nachfragen")
        self.c.health = ""

    def probe(self, tx, now, fc_ok, request, quiet):
        """Only fresh answers to this exact question count. Never send input."""
        c, s = self.c, self.s
        wait = tx["check"]
        w = s.workers.get(V)
        token, src = tx["token"], tx["source"]
        returning = self.returning(tx)
        alive = w and w["proc"].poll() is None
        info = c.read(V, "ready") if alive and not returning else {}
        endpoint = bool(alive and self.peer(w,info) and w.get("vss_right") == c.ticket
                        and s.registration(V) and w["state"] != "STOPPING")
        if not returning and endpoint and (tx["peer"] != w["token"] or tx["epoch"] != info["epoch"]):
            if (w["token"] == tx["peer"] or wait["checkpoint"] != "flight" or
                    not spec.fresh(info,5) or info.get("service_busy")):
                return
            tx.update(peer=w["token"], epoch=info["epoch"])
            self.question(tx)
            self.event(tx, "Neuer Prozess vor erster Betätigung · neue Sitzungsbindung")
        if not returning and not alive:
            wait["state"]="OFFLINE"
            return
        if wait["state"] == "OFFLINE":
            wait["state"]="WAITING"
        mono = time.monotonic()
        if mono >= wait["next"]:
            wait["queries"] += 1
            wait["last_check"] = now
            wait["next"] = mono + min(1.5, .35 * wait["queries"])
            if wait["queries"] == 1:
                self.event(tx, "Nachfrage · frische Sitzung, Ruhebeleg, Besuch und Bild angefordert")
            params = dict(ticket=token, state="probe", nonce=wait["nonce"],
                          serial=tx["serial"], checkpoint=wait["checkpoint"])
            best_effort(s,"VSS · Nachfrage FC",c.send,src,"vss-reply",**params)
            # A missing heartbeat is the reason to ask. It is not a
            # prerequisite for sending a question to the *original* peer.
            if not returning and alive and w["token"] == tx["peer"] and w["state"]!="STOPPING":
                if c.finish_previous(w):
                    return
                best_effort(s,"VSS · Fragezustand",c.send,V,"vss-policy",armed=True,
                            ready=False,route=False,until=c.until,options=tx["options"])
                best_effort(s,"VSS · Nachfrage Dienst",c.send,V,"vss-activate",**params,
                            epoch=tx["epoch"], renew=1, permit=c.ticket, asked=wait["asked"],
                            route=tx["route"], options=tx["options"], visit=tx.get("visit"))
        gate = s._broker().gate
        if wait["state"] == "RECOVERING" and not spec.fresh(dict(at=wait["last_reply"]),5):
            wait["state"] = "WAITING"
        if (not fc_ok or not s.registration(src) or request.get("recheck") != wait["nonce"]
                or not spec.fresh(request, 2) or request["at"] < wait["asked"]
                or not spec.fresh(quiet, 2) or quiet["at"] < wait["asked"]
                or request.get("state") != "released"):
            return
        base = (not gate.owner and not gate.releasing and not gate.held and not gate.mouse
                and s.active is None and gate.generation == wait["generation"])
        if not base:
            return
        if returning:
            if not c.guard or not c.guard.valid("zero"):
                return
            self.stop(tx, "Rückweg geprüft · neue FC-Quittung erforderlich")
            begin_return(tx,now)
            c._return(tx,request,now)
            return
        status = c.read(V,"vss-status")
        if (not endpoint or info.get("ready") is not True or info.get("engine_alive") is not True
                or not spec.fresh(info, 5) or not spec.fresh(status, 2) or status.get("ticket") != token
                or status.get("epoch") != tx["epoch"] or status["at"] < wait["asked"]):
            return
        wait["last_reply"] = status["at"]
        if wait["state"] != "RECOVERING":
            wait["state"] = "RECOVERING"
            self.event(tx,"RECOVERING · aktuelle Antwort · prüfe Steuerungszuordnung")
        proof = status.get("evidence")
        if (not isinstance(proof,dict) or not spec.fresh(proof, 2)
                or proof["at"] < wait["asked"] or proof.get("nonce") != wait["nonce"]
                or proof.get("serial") != tx["serial"] or proof.get("released") is not True
                or proof.get("checkpoint") != wait["checkpoint"] or proof.get("route") != tx["route"]
                or not proof.get("visit") or proof.get("visit") != status.get("visit")
                or tx.get("visit",proof["visit"]) != proof["visit"]
                or not (proof.get("honk") or tx["route"].get("honk_attempt") is True)):
            return
        stage = wait["checkpoint"]
        if proof.get("view") != (9 if stage in ("enter","scan") else 0):
            return
        previous = c.guard
        if previous and (previous.bound != proof.get("binding") or previous.taint):
            return
        if stage == "sealed":
            # Never grant a sealed survey again. The old result stays dated.
            end = c.read(V, "vss-result")
            if end and proof.get("final") == {k:v for k,v in end.items() if k != "at"}:
                self.stop(tx, "Abschluss erneut belegt")
                c._complete(tx,end,now,rechecked=True)
                if c.tx is tx and tx["phase"]=="RETURNING":
                    c._return(tx,request,now)
            return
        wire = token+"."+str(tx["serial"])
        try:
            guard = c.scope(wire,tx["route"],proof["binding"],c.until)
            if previous:
                guard.phase = previous.phase
                guard.used = set(previous.used)
            if not guard.valid("scan" if proof["view"] == 9 else "zero"):
                return
        except (ValueError, KeyError, TypeError, OSError):
            return
        # A question is not a permission. Check stop again inside the same
        # broker lock that publishes the replacement grant.
        with gate.lock:
            if (c.stop_reason(tx) or not c.permitted() or c.tx is not tx or s.pending is not tx or
                    gate.owner or gate.releasing or gate.generation != wait["generation"] or
                    w["proc"].poll() is not None or not spec.fresh(proof,2)):
                return
            if (request.get("ticket")!=token or request.get("route")!=tx["route"] or
                    not gate.generation==wait["generation"] or not guard.valid("scan" if proof["view"]==9 else "zero")):
                return
            self.stop(tx, "Bindung geprüft · neue Berechtigung")
            c._activate(tx,w,guard,proof["visit"],wait["nonce"])


class Coordinator:
    def __init__(self,s,*,scope=Scope,panic=stop_pressed):
        self.s,self.scope,self.panic=s,scope,panic
        # Session generation binds the companion to this supervisor. Only a
        # validated offer, a fresh transaction and the broker can grant input.
        self.ticket=uuid.uuid4().hex
        self.armed=False
        self.until=None
        self.tx=None
        self.late=None
        self.seen=set()
        self.previous={}
        self.health=""
        self.guard=None
        self.watch=None
        self.trigger=""
        self.renewal=Renewal(self)
        self.fault=""
        self.touched=0.
        self.pending_rescue=None
        self.next_policy=0.
        self.job=None
        self.settings_error=""
        try:self.settings=spec.load(s.root)
        except (ValueError,OSError) as exc:
            self.settings=spec.options({})
            self.settings_error=self.health="VSS-Einstellungen prüfen und speichern · "+str(exc)

    def verify(self):
        if self.settings_error:raise ValueError(self.settings_error)
        if not spec.installed(self.s):
            raise RuntimeError("Das VSS-Modul fehlt oder ist nicht kompatibel.")
        # Full source verification runs in the isolated worker before F7
        # imports and READY. Avoid duplicating 74 hashes on the GUI thread.
        spec.check_memory(spec.home(self.s.root))
        spec.interpreter(self.s.root)

    def configure(self,settings):
        # The flight already in progress has its own immutable settings.
        self.settings=spec.save(self.s.root,settings)
        if self.settings_error:
            self.settings_error=self.health=""
        self.next_policy=0.

    def storage_guard(self):
        if V in self.s.workers or self.tx or self.job or V in self.s.updating:
            raise RuntimeError("VSS vor dem Wechsel des Gehirns beenden")
        self.s.require_no_unmanaged()

    def cancel_transfer(self):
        if self.job and self.job.stdin and not self.job.stdin.closed:
            self.job.stdin.close()
        return "Transfer endet an der nächsten sicheren Stelle"

    def reap_transfer(self):
        job=self.job
        if not job:return
        code=job.poll()
        if code is None:return
        self.cancel_transfer()
        self.job=None
        self.s.updating.discard(V)
        self.s.event("VSS · privater Datentransfer · "+(
            "abgeschlossen" if code==0 else "abgebrochen" if code==3 else
            "Fehler "+str(code)+" · afc2-vss/Transfer"))
        return code

    def _begin(self):
        if self.panic():
            raise RuntimeError("F12 aktiv")
        if self.until and time.time()>=self.until:
            raise RuntimeError("Freigabe abgelaufen")
        if self.watch:self.watch.set()
        self.trigger=""
        self.health=""
        self.fault=""
        self.armed=True
        self.touched=time.monotonic()
        self.watch=threading.Event()
        threading.Thread(target=self._watch,args=(self.watch,),daemon=True,name="AFC2-VSS-F12").start()

    def involved(self,slot):
        if not self.armed:return False
        if self.s.srs.tx:
            return slot in (self.s.srs.tx["source"],self.s.srs.tx["target"])
        return (bool(self.tx and slot in (V,self.tx["source"]))
                or bool(self.pending_rescue and slot in (self.pending_rescue[0],"SRS")))

    def disarm(self):
        if self.watch:
            self.watch.set()
        self.watch=None
        self.armed=False

    def _watch(self,watch):
        while not watch.wait(.025):
            gate=self.s.broker and self.s.broker.gate
            try:
                why=self.stop_reason()
                if not gate:continue
                with gate.lock:
                    if watch.is_set() or self.watch is not watch:return
                    if not self.armed:
                        # Keep a transient F12 press latched even during a
                        # technical hold and a blocked Tk event loop.
                        if why:self.trigger=why
                        continue
                    # A completed return has already cleared the transaction
                    # under this same lock. Never revoke the next generation.
                    if (not self.s.pending and not self.pending_rescue and
                            self.s.active and self.s.active!=V and
                            gate.scope is None and (self.tx or self.s.srs.tx)):
                        return
                    active=self.s.srs.tx or self.tx
                    if active and gate.owner and self.s.active==active["target"]:
                        peer=self.s.workers.get(active["target"])
                        if not peer or peer["proc"].poll() is not None:
                            why=why or str(active["target"])+" · Prozess beendet"
                    if not why and self.guard and gate.scope is self.guard:
                        self.guard.tick(gate)
                        why=self.guard.taint
                        if (not why and self.guard.interrupted and self.guard.phase!="sealed"
                                and self.tx and self.tx.get("renew")):
                            self.fault=self.guard.interrupted
                            gate.grant(None)
                    if (active and time.monotonic()-self.touched>5. and
                            not (active.get("kind")=="srs" and active.get("renew")
                                 and self.renewal.returning(active) and not gate.owner)):
                        why=why or "Supervisor antwortet nicht"
                    if why:
                        if why=="Supervisor antwortet nicht" and self.tx and self.tx.get("renew"):
                            self.fault=why
                        elif why=="VSS · Prozess beendet" and self.tx and self.tx.get("renew"):
                            self.fault=why
                        else:
                            self.trigger=why
                        if gate.owner or gate.held or gate.mouse:gate.grant(None)
            except Exception as exc:
                if not gate:continue
                with gate.lock:
                    if watch.is_set() or self.watch is not watch:return
                    self.trigger=self.trigger or "Unabhängige VSS-Freigabe gestört · "+str(exc)
                    if self.armed and gate.owner:
                        try:gate.grant(None)
                        except RuntimeError:pass

    def stop_reason(self,tx=None):
        if self.trigger=="F12" or self.panic():return "F12"
        if self.trigger=="Freigabe abgelaufen" or self.until and time.time()>=self.until:
            return "Freigabe abgelaufen"
        if tx and tx["kind"]=="vss":
            state=self.read(V,"vss-status")
            if state.get("ticket")==tx["token"] and state.get("manual"):
                return "Manuelle Übernahme"
            end=self.read(V,"vss-result")
            if end.get("ticket")==tx["token"] and end.get("manual") is True:
                return "Manuelle Übernahme"
        return ""

    def parked(self):
        # A hold can only be lifted by an explicit new proof. A failed
        # transport does not stop observation of the manual stop key.
        self.armed=False
        if not self.s.pending or self.s.pending.get("kind")!="hold":
            self.disarm()

    def permitted(self):
        return bool(self.armed and not self.trigger and (not self.until or time.time()<self.until))

    def can_rebind(self,slot):
        # A cold VSS process cannot inherit an actuator, a live F7 session
        # or a half-executed host command. Only allow a standby launch.
        return bool(slot==V and self.tx and self.tx is self.s.pending
                    and self.tx.get("check",{}).get("checkpoint")=="flight"
                    and self.permitted() and not self.stop_reason(self.tx)
                    and self.s.active is None and V not in self.s.workers)

    def compatible(self,slot):
        path=self.s.path(slot)
        try:
            return ("AFC2_SUB_MODES" in (path/"EDAPGui.py").read_text("utf-8")
                    and (path/"AFC2SurveyFlight.py").is_file()
                    and "issued=time.perf_counter_ns()" in (path/"AFC2Control.py").read_text("utf-8"))
        except (OSError,ValueError):
            return False

    def launch(self,slot,standby,token,env):
        s=self.s
        for key in ("AFC_VSS_ROUTE","AFC_VSS_HOST","AFC2_SUB_MODES"):
            env.pop(key,None)
        if slot==V:
            if not standby:
                raise RuntimeError("VSS startet ausschließlich in Bereitschaft")
            self.verify()
            self.health=""
            env.update(AFC_VSS_HOST=json.dumps(dict(pid=os.getpid(),options=self.settings,
                       permit=self.ticket,until=self.until)),PYTHONDONTWRITEBYTECODE="1",
                       OPENBLAS_NUM_THREADS="1",MKL_NUM_THREADS="1",OMP_NUM_THREADS="1")
            with s._broker().gate.lock:
                s.broker.gate.scoped.add(token)
            return str(spec.interpreter(s.root))
        if s.module(slot)["type"]==NAV_TYPE and self.compatible(slot):
            env["AFC2_SUB_MODES"]="1"
            env["AFC_VSS_ROUTE"]="1"
            with s._broker().gate.lock:
                s.broker.gate.timed.add(token)
        return sys.executable

    def read(self,slot,topic):
        w=self.s.workers.get(slot)
        msg=read(w["session"]/(topic+".json")) if w else {}
        return msg if isinstance(msg,dict) else {}

    def send(self,slot,topic,**values):
        w=self.s.workers.get(slot)
        if w:
            atomic(w["session"]/(topic+".json"),dict(at=time.time(),**values))

    def communication(self):
        """Read-only supervisor evidence. Never grants authority from a UI."""
        tx = self.tx or getattr(getattr(self.s,"srs",None),"tx",None)
        wait = tx and tx.get("check")
        if not wait:
            return {}
        gate = self.s.broker.gate
        # Snapshot mutable fields once. Web readers may outlive this wait.
        check = wait.copy()
        free = not (gate.held or gate.mouse or gate.releasing)
        seconds = max(0, int(time.monotonic() - check["start"]))
        def clock(at):
            if not spec.finite(at):return "offen"
            try:return time.strftime("%H:%M:%S",time.localtime(at))
            except (OSError,ValueError,OverflowError):return "offen"
        name = "FC-"+tx["source"]
        state = check["state"]
        reason = check["reason"]
        owner = self.s.active or "niemand"
        explanation = (" · Dienst erneut starten" if state=="OFFLINE" else "")
        module=tx["target"]
        lines = [f"{module} · {state} seit {seconds} s · {reason}"+explanation,
                 f"{name} · PAUSED · Auftrag erhalten · Steuerung: {owner}",
                 "Eingaben "+("frei" if free else "werden gelöst")+
                 " · Antwort "+clock(check["last_reply"])+" · Prüfung "+clock(check["last_check"])]
        return dict(state=state, affected=module, caller=name, wait_s=seconds,
                    last_reply=check["last_reply"], last_check=check["last_check"],
                    retained=True, owner=owner, released=free, reason=reason, lines=lines)

    def view(self):
        value=self.read(V,"vss-status")
        if not spec.fresh(value,5):
            value={}
        if not value.get("ticket") and self.previous and not self.tx:
            value={**self.previous,**value,"previous":True}
        return dict(value,armed=self.permitted(),communication=self.communication(),
                    previous_wait=self.renewal.last,
                    owner=self.s.active,problem=self.health or value.get("problem",""),
                    phase=(self.tx or {}).get("phase") if self.tx and not value.get("phase")
                    else value.get("phase") or "offline")

    def ready(self):
        w=self.s.workers.get(V)
        if not w or w["state"] not in ("READY","ACTIVE") or w["proc"].poll() is not None or not self.s.registration(V):
            return False
        info=self.read(V,"ready")
        ready = (w.get("vss_right")==self.ticket and spec.fresh(info,5) and
                info.get("ready") is True and info.get("engine_alive") is True and
                (self.tx is not None or not info.get("service_busy") and self.drained(w,info)))

        if ready and self.renewal.peer(w,info):
            known=w.get("survey_peer")
            if known and known[:2]!=(w["token"],info["epoch"]):
                return False
            w["survey_peer"]=(w["token"],info["epoch"],info["at"])
        elif "vss_launch" in w or w.get("survey_peer"):
            return False
        return ready

    @staticmethod
    def drained(worker,info):
        previous=worker.get("finishing")
        return not previous or (info.get("retired")==previous and info.get("service_busy") is False)

    def finish_previous(self,worker):
        """One activation mailbox. Retire the sealed job before addressing a new one."""
        old=worker.get("finishing")
        if not old:return False
        info=self.read(V,"ready")
        peer=worker.get("survey_peer")
        if (self.renewal.peer(worker,info) and peer and peer[:2]==(worker["token"],info["epoch"])
                and spec.fresh(info,5) and self.drained(worker,info)
                and info.get("ready") is True and self.s.registration(V)):
            worker.pop("finishing",None)
            return False
        best_effort(self.s,"VSS · Abschlussquittung",self.send,V,"vss-activate",
                    ticket=old,state="retire")
        return True

    def awaiting_peer(self):
        # A known process can be queried even before READY returns. This
        # only permits the FC to make an offer, never an input or a grant.
        w=self.s.workers.get(V)
        if not w or w["proc"].poll() is not None or not w.get("survey_peer"):
            return False
        info=self.read(V,"ready")
        unavailable = (not self.drained(w,info) or not spec.fresh(info,5) or info.get("ready") is not True
                       or info.get("engine_alive") is not True or not self.renewal.peer(w,info)
                       or w["survey_peer"][1] != info.get("epoch") or not self.s.registration(V))
        return (w["survey_peer"][0]==w["token"] and w.get("vss_right")==self.ticket
                and w["state"] in ("READY","VSS_LINK_WAIT","VSS_DRAIN")
                and not info.get("error") and unavailable)

    def _grant(self,slot,scope=None):
        s=self.s
        gate=s._broker().gate
        old=s.active
        with gate.lock:
            if slot and (not self.permitted() or self.panic()):
                raise RuntimeError("Keine Bedienfreigabe")
            s.active=None
            try:
                if scope is None:gate.grant(s.workers[slot]["token"] if slot else None)
                else:gate.grant(s.workers[slot]["token"],scope)
            finally:
                if old and s.bus:best_effort(s,"VSS audit",s.bus.authority_event,old,None)
            if slot:
                s.active=slot
                if s.bus:best_effort(s,"VSS audit",s.bus.authority_event,None,slot)

    def _archive(self,why="",returned=False,tx=None):
        tx=tx or self.tx
        if not tx or tx.get("recorded") or not spec.valid_route(tx.get("route")):
            return
        now=time.time()
        item=dict(tx.get("sample",{}))
        item.update(ticket=tx["token"],route_source=tx["source"],system=tx["route"]["system"],
                    address=tx["route"]["address"],accepted=tx["started"],closed=now,
                    returned=returned,stop=why,owner_seconds=round(time.monotonic()-tx["mono"],4))
        item.update(recovery_seconds=round(tx.get("wait_s",0.),3),recoveries=tx.get("waits",0))
        item["return_s"]=round(now-tx["return_at"],4) if tx.get("return_at") else None
        item["total_s"]=round(now-tx["started"],4)
        item["success"]=bool(returned and item.get("complete") is True)
        if why:
            item["phase"]="abgebrochen"
        elif returned:
            item["phase"]="Rückgabe bestätigt"
        self.previous=item
        try:
            record(self.s.root,item)
            tx["recorded"]=True
        except (OSError,ValueError) as exc:
            self.s.log("VSS Statistik konnte nicht gesichert werden: "+str(exc))
            self.health="Statistik ungesichert · "+str(exc)

    def _end_service(self,tx,why,manual):
        s=self.s
        src,token=tx["source"],tx["token"]
        isolate(s,tx,why,stop=manual)
        if tx.get("renew") and V in s.workers and s.workers[V]["state"] not in ("STOPPING","READY"):
            s.workers[V].update(state="VSS_DRAIN",standby_reason="Auftrag abschließen · Ausgabe gesperrt")
        best_effort(s,"VSS · FC informieren",self.send,src,"vss-reply",
                    ticket=token,state="cancel" if manual else "hold",reason=why)
        best_effort(s,"VSS · Auftrag entziehen",self.send,V,"vss-activate",
                    ticket=token,state="cancel",reason=why)

    def cancel(self,why,*,manual=False):
        """End this grant, never the processes. A technical fault parks the FC."""
        s=self.s
        tx=self.tx
        if tx:self.renewal.stop(tx,"Auftrag gestoppt" if manual else "Sichere Rücknahme erforderlich")
        self.health=str(why)
        if self.trigger in ("F12","Freigabe abgelaufen"):manual=True
        if tx:
            if self.guard:tx["guard"]=self.guard
            self._end_service(tx,self.health,manual)
            best_effort(s,"VSS · Statistik",self._archive,self.health)
            self.late=tx
        elif self.pending_rescue:
            src,_,previous=self.pending_rescue
            self._end_service(previous,self.health,manual)
        elif s.srs.tx:
            s.srs.cancel(why,stop=manual)
        self.parked()
        self.pending_rescue=None
        self.tx=self.guard=None
        self.next_policy=0.
        return self.health

    def _late_result(self):
        tx=self.late
        if not tx:return
        end=self.read(V,"vss-result")
        if (end.get("ticket")!=tx["token"] or end.get("route")!=tx.get("route")
                or end.get("visit")!=tx.get("visit") or not isinstance(end.get("stats"),dict)):
            return
        from AFC2SurveyStats import supplement
        self.late=None
        def append_once():
            if supplement(self.s.root,tx["token"],end["stats"]):
                self.s.event("VSS · verspäteter Abschlussbeleg · keine Steuerwirkung")
        best_effort(self.s,"VSS · Nachtrag",append_once)

    def recover(self,tx):
        # The operator has explicitly asked to resume the same route. A
        # service crash or an unverified outcome is never a successful scan.
        s=self.s
        src=tx["source"]
        guard=tx.get("guard")
        if not spec.valid_route(tx.get("route")):
            raise RuntimeError("Kein gültiger Flugauftrag")
        if not guard and tx.get("phase")!="PREPARE" and not tx.get("before_grant"):
            raise RuntimeError("Kein gesicherter Übergabepunkt")
        if self.until and time.time()>=self.until:
            raise RuntimeError("Freigabe abgelaufen")
        self._begin()
        tx["before_grant"]=not guard
        self.tx=s.pending=tx
        self.guard=guard
        tx.update(recovery=True,phase="CHECKING")
        s.workers[src]["state"]="VSS_WAIT"

    def _return(self,tx,req,now):
        s=self.s
        src,token=tx["source"],tx["token"]
        guard=self.guard
        if tx.get("recovery"):
            # A revoked grant is never reactivated. Recheck the original
            # recipient and profile using a new read-only validator.
            if guard and (guard.taint or not guard.valid("zero")):
                verifier=self.scope(token,tx["route"],guard.bound,self.until)
                if not verifier.valid("zero"):
                    self.health="Cockpit, Fokus, Profil und ursprüngliches Ziel prüfen"
                    return
            if tx["phase"]=="CHECKING":
                self.health=""
                begin_return(tx,now)
        elif not guard or not guard.valid("zero"):
            self.renewal.decide(tx,"Cockpit vor Rücknahme nicht bestätigt")
            return

        if tx.get("renew") and "accept" in req and "resume" in req:
            self.renewal.decide(tx,"Widersprüchliche FC-Quittung · Rückgabe erneut bestätigen")
            return
        if tx.get("renew") and now-tx.get("return_at",now)>10:
            self.renewal.decide(tx,"Neue Rückfrage an den FC erforderlich")
            return

        def notify(state):
            self.send(src,"vss-reply",ticket=token,state=state,nonce=tx["nonce"])
        try:
            if not return_step(s,tx,req,now,self._grant,notify):
                return
        except OSError as exc:
            self.renewal.decide(tx,"Rückgabekanal · "+str(exc))
            return
        except Exception as exc:
            self.cancel("Rücknahme · "+str(exc))
            return
        # Irreversible boundary: publication and grant have succeeded.
        # Neither archiving nor a later service failure can undo it.
        self.disarm()
        self.guard=None
        self.next_policy=0.
        self.tx=None
        s.workers[src]["receipt"]=("vss",token,tx["nonce"],s._broker().gate.generation)
        if not tx.get("recovery"):
            best_effort(s,"VSS · Statistik",self._archive,returned=True,tx=tx)
        if V in s.workers and tx.get("renew") and s.workers[V]["token"]==tx.get("peer"):
            s.workers[V]["finishing"]=token
        best_effort(s,"VSS · Abschluss",self.send,V,"vss-activate",ticket=token,state="retire")
        best_effort(s,"VSS · Rückgabe",s.event,"VSS · Rückgabe an FC-"+src+
                    (" nach Störung · kein Scanerfolg gebucht" if tx.get("recovery") else " bestätigt"))

    def _offer(self,source,req,now):
        s=self.s
        token=req.get("ticket")
        if (not isinstance(token,str) or len(token)!=32 or token in self.seen
                or req.get("state")!="released" or not spec.fresh(req)):
            return
        quiet=self.read(source,"vss-quiesced")
        if quiet.get("ticket")!=token or not spec.fresh(quiet,2):
            return
        route=req.get("route")
        w=s.workers[source]
        mission=self.read(source,"mission")
        tx=dict(kind="vss",source=source,target=V,token=token,route=route,
                options=dict(self.settings),source_key=w["token"],
                started=now,mono=time.monotonic(),phase="PREPARE")
        # A caller freshly releasing its controls may reach us before the
        # corresponding registration or mission publication. No grant until
        # the caller proves both, even if a service is already listening.
        pending_caller = (mission.get("mode")!="FSD" or not spec.valid_route(route)
                          or mission.get("mission_id")!=route["mission"] or not s.registration(source))
        if (not spec.valid_route(route)
                or w["state"]!="ACTIVE" or s._broker().gate.owner!=w["token"]
                or req.get("protocol")!=spec.PROTOCOL
                or not spec.offer_matches(req,route,self.settings["resume"])
                or (pending_caller and req.get("renew")!=1) or s.module(source)["type"]!=NAV_TYPE):
            self.tx=tx
            self.seen.add(token)
            self.cancel("Übergabe nicht bestätigt",manual=True)
            return
        ready=self.ready()
        if ready and self.finish_previous(s.workers[V]):ready=False
        waiting=not ready and req.get("renew")==1 and self.awaiting_peer()
        # At a conscious route start the VSS can still be launching. Hold
        # the caller without issuing anything to an unregistered process.
        initial=bool((route.get("resume") or req.get("renew")==1 and pending_caller)
                     and not ready and not waiting)
        waiting=waiting or initial
        if (w.get("survey_bypass")==token or not s.modes.enabled(source,V)
                or not (ready or waiting) or self.job):
            # No grant changed hands. The still owning FC must recheck its
            # course before continuing. Never use this path after acceptance.
            w["survey_bypass"]=token
            self.send(source,"vss-reply",ticket=token,state="bypass")
            return
        worker=s.workers.get(V)
        info=self.read(V,"ready") if worker else {}
        if initial:
            tx.update(renew=True,peer=None,epoch=None,serial=0,last_reply=None)
        elif waiting:
            key,epoch,stamp=worker["survey_peer"]
            tx.update(renew=True,peer=key,epoch=epoch,serial=0,last_reply=stamp)
        elif req.get("renew")==1 and self.renewal.peer(worker,info):
            tx.update(renew=True,peer=worker["token"],epoch=info["epoch"],serial=0,
                      last_reply=info.get("at"))
        elif worker.get("survey_peer") and req.get("renew")==1:
            # READY changed between the two reads. Never silently fall
            # back to an older, non-renewable handover.
            key,epoch,stamp=worker["survey_peer"]
            tx.update(renew=True,peer=key,epoch=epoch,serial=0,last_reply=stamp)
            waiting=True
        self.seen.add(token)
        self.tx=s.pending=tx
        if self.panic():
            self.cancel("F12",manual=True)
            return
        self._begin()
        self._grant(None)
        w["state"]="VSS_WAIT"
        if waiting or pending_caller:
            self.renewal.decide(tx,"FC-Auftragsbestätigung ausstehend" if pending_caller
                               else "VSS-Antwort bei Übergabe ausstehend")
            return
        self.send(V,"vss-policy",armed=True,ready=True,route=False,until=self.until)
        self.send(V,"vss-activate",state="prepare",ticket=token,route=route,permit=self.ticket,
                  options=self.tx["options"],renew=int(bool(tx.get("renew"))),epoch=tx.get("epoch"))
        self.send(source,"vss-reply",state="active",ticket=token)
        s.event("VSS · FC-"+source+" hat freigegeben · "+route["system"])

    def _activate(self,tx,worker,guard,visit,nonce=None):
        self.guard=guard
        self._grant(V,guard)
        tx.update(phase="SCIENCE",visit=visit,granted_at=time.time())
        worker["state"]="ACTIVE"
        self.send(V,"vss-activate",ticket=tx["token"],state="active",permit=self.ticket,
                  route=tx["route"],visit=visit,epoch=tx.get("epoch"),nonce=nonce,
                  serial=tx.get("serial",0))
        self.send(tx["source"],"vss-reply",ticket=tx["token"],state="active")
        self.s.event("VSS · exklusiv · "+tx["route"]["system"]+
                     " · Generation "+str(self.s._broker().gate.generation))

    def _complete(self,tx,end,now,*,rechecked=False):
        gate,guard=self.s._broker().gate,self.guard
        if end.get("manual") is True:
            self.cancel(str(end.get("reason") or "Manuelle Übernahme"),manual=True)
            return
        if (end.get("result")=="sc_exit" and end.get("released") is True and spec.fresh(end,3)):
            self.send(tx["source"],"vss-reply",ticket=tx["token"],state="dropping")
            return
        if (end.get("ticket")!=tx["token"] or end.get("released") is not True
                or end.get("complete") is not True or end.get("result")!="done"
                or end.get("visit")!=tx["visit"] or end.get("route")!=tx["route"]
                or end.get("stored") is not True or guard.phase!="sealed" or gate.held or gate.mouse):
            if (not rechecked and tx.get("renew") and guard.phase=="sealed"
                    and self.read(V,"vss-status").get("phase")=="freigegeben"):
                self.renewal.decide(tx,"Abschlussquittung unvollständig · Original erneut anfordern")
                return
            self.cancel(str(end.get("reason") or "Rückkehr nicht bestätigt"))
            return
        if not (rechecked or spec.fresh(end,5)) or not guard.valid("zero"):
            self.renewal.decide(tx,"Rückkehr erneut bestätigen")
            return
        tx["sample"]=end.get("stats") or tx.get("sample",{})
        self._grant(None)
        begin_return(tx,now)
        self.s.workers[V]["state"]="READY"
        self.s.event("VSS · alle Eingaben gelöst · FC-"+tx["source"]+" prüft Flugzustand")

    def _drop(self,req):
        tx,s=self.tx,self.s
        src=tx["source"]
        drop=req.get("drop")
        if (not spec.finite(drop) or drop<tx["started"]-1 or not -1<=time.time()-drop<=30
                or not s.srs_slot() or not s.modes.enabled(src,"SRS") or not tx["route"]["next"]):
            self.cancel("Supercruise verloren, kein bestätigter SRS-Anlass")
            return
        if tx["phase"]!="DROP":
            tx["phase"]="DROP"
            self._grant(None)
            if self.guard:tx["guard"]=self.guard
            self.guard=None
            self.send(V,"vss-activate",ticket=tx["token"],state="cancel",reason="SRS")
        end=self.read(V,"vss-result")
        if (end.get("ticket")!=tx["token"] or end.get("released") is not True
                or end.get("route")!=tx["route"] or end.get("visit")!=tx.get("visit")
                or not spec.fresh(end,5)):
            self.send(src,"vss-reply",ticket=tx["token"],state="dropping")
            return
        self._archive("SRS · SupercruiseExit am Stern")
        self._grant(src,RescueOnly())
        s.workers[src]["state"]="ACTIVE"
        s.workers[V]["state"]="READY"
        self.pending_rescue=(src,time.time(),tx)
        self.send(src,"vss-reply",ticket=tx["token"],state="srs")
        s.pending=self.tx=None
        s.event("VSS · nur SRS-Anforderung freigegeben, kein Flug")

    def poll(self):
        s=self.s
        self.touched=time.monotonic()
        if self.armed and (not self.permitted() or self.panic()):
            if self.panic():self.trigger="F12"
            why=self.trigger or "Ende der Bedienfreigabe"
            self.cancel(why,manual=why in ("F12","Freigabe abgelaufen","Ende der Bedienfreigabe"))
            return
        now=time.time()
        if self.late:
            best_effort(s,"VSS · Nachtrag",self._late_result)
        if now>=self.next_policy:
            self.next_policy=now+.45
            ready=self.ready()
            worker=s.workers.get(V)
            if worker and worker.get("finishing") and not self.tx:
                if self.finish_previous(worker):ready=False
            waiting=bool(not ready and not self.tx and self.awaiting_peer())
            try:srs_ready=s.modes.ready("SRS")
            except (OSError,ValueError,TypeError):
                srs_ready=False
            for slot,w in list(s.workers.items()):
                if slot!=V and w.get("vss_right")==self.ticket:
                    packet=None
                    if self.tx and self.tx["source"]==slot and self.tx.get("check"):
                        msg=self.communication()
                        packet=dict(ticket=self.tx["token"],lines=[
                            f"VSS · {msg['state']} · {msg['wait_s']} s", "FC pausiert · Prüfung läuft"],
                            capture_safe=True)
                    elif self.tx and self.tx["source"]==slot and self.tx["phase"] in ("SCIENCE","RETURNING"):
                        from AFC2SurveyPanel import brief
                        state=self.view()
                        if state.get("ticket")==self.tx["token"]:
                            packet=dict(ticket=self.tx["token"],lines=brief(state),capture_safe=True)
                    selected=s.modes.enabled(slot,V)
                    rescue=s.modes.enabled(slot,"SRS")
                    policy=(selected,ready,rescue,srs_ready,waiting)
                    if any(policy) or self.tx or policy!=w.get("last_modes"):
                        if best_effort(s,"Sub Mode · FC-"+slot,self.send,slot,"vss-policy",
                                       armed=selected,ready=ready,waiting=waiting,until=self.until,
                                       resume=bool(selected and self.settings.get("resume")),
                                       display=packet,srs_ready=srs_ready,srs_enabled=rescue):
                            w["last_modes"]=policy
            best_effort(s,"VSS · Einstellungen",self.send,V,"vss-policy",armed=bool(self.tx),ready=ready,until=self.until,options=self.settings,
                      route=(s.active is not None and not s.pending and s.active!=V
                             and self.read(s.active,"mission").get("mode")=="FSD"))
        if self.pending_rescue:
            src,started,_=self.pending_rescue
            if s.srs.tx:
                self.pending_rescue=None
            elif now-started>15 or s.active!=src:
                self.cancel("SRS hat Übernahme nicht bestätigt")
            return
        tx=self.tx
        if not tx:
            if s.pending or s.srs.tx or not s.active:
                return
            w=s.workers.get(s.active)
            if not w or w.get("vss_right")!=self.ticket:
                return
            info=self.read(s.active,"vss-skip")
            row=info.get("summary")
            if (isinstance(row,dict) and row.get("skipped") is True
                    and row.get("route_source")==s.active and row.get("discovery_progress")==1.0
                    and spec.fresh(info,5) and row.get("ticket") not in self.seen):
                self.seen.add(row["ticket"])
                self.previous=row
                s.event("VSS · bereits vollständig erkundet · "+str(row.get("system")))
            self._offer(s.active,self.read(s.active,"vss-request"),now)
            return
        src,token,phase=tx["source"],tx["token"],tx["phase"]
        gate=s._broker().gate
        sw,dw=s.workers.get(src),s.workers.get(V)
        if (not sw or sw["proc"].poll() is not None or sw["token"]!=tx["source_key"]
                or s.pending is not tx or s.srs.tx or not tx.get("renew") and not s.registration(src)):
            self.cancel("Aufrufender FC oder Auftragsbindung verloren",manual=True)
            return
        req=self.read(src,"vss-request")
        quiet=self.read(src,"vss-quiesced")
        mission=self.read(src,"mission")
        # A concurrent publisher can timestamp its packet *after* poll began.
        now=time.time()
        def age(msg):
            at=msg.get("at")
            return "%.3f s"%(now-at) if spec.finite(at) else "fehlt"
        if self.stop_reason(tx):
            self.cancel("Übernahme, F12 oder Freigabeende",manual=True)
            return
        if req.get("ticket")==token and req.get("state")=="cancel":
            self.cancel("FC hat Auftrag gestoppt",manual=True)
            return
        why=[]
        if not s.registration(src):why.append("FC-Registrierung")
        if req.get("ticket")!=token:why.append("anderer Auftrag")
        if not spec.fresh(req,5,now):why.append("FC-Anforderung")
        if not spec.fresh(quiet,4,now) or quiet.get("ticket")!=token:why.append("Ruhequittung")
        if (req.get("state") not in ("released","star") or req.get("route")!=tx["route"]
                or not spec.offer_matches(req,tx["route"],tx["options"].get("resume"))
                or req.get("protocol")!=spec.PROTOCOL or mission.get("mode")!="FSD"
                or mission.get("mission_id")!=tx["route"]["mission"]):why.append("Mission/Route")
        returning=phase in ("RETURNING","RETURNED","CHECKING")
        if self.fault:
            issue,self.fault=self.fault,""
            self.renewal.decide(tx,issue)
            if self.tx is not tx:return
        if tx.get("check"):
            if not why and req.get("state")=="star" and not returning:
                self.renewal.stop(tx,"Sternaustritt bestätigt")
                self._drop(req)
                return
            self.renewal.probe(tx,now,not why,req,quiet)
            return
        if not returning:
            status=self.read(V,"vss-status")
            if tx.get("renew"):
                current_ready=self.read(V,"ready")
                if not dw or dw["token"]!=tx["peer"] or not self.renewal.peer(dw,current_ready):
                    why.append("VSS-Prozessbindung")
                elif (current_ready.get("epoch")!=tx["epoch"] or status.get("epoch")!=tx["epoch"]):
                    why.append("VSS-Sitzung")
                elif status.get("ticket")==token and spec.fresh(status,5):
                    tx["last_reply"]=status["at"]
                    if status.get("serial")==tx["serial"] and status.get("suspended"):
                        why.append(str(status["suspended"])[:140])
                    if phase=="SCIENCE" and (status.get("serial")!=tx["serial"] or
                            status.get("phase")=="vorbereitet") and now-tx["granted_at"]>5:
                        why.append("Aktivierung nicht bestätigt")
                if phase=="SCIENCE" and self.guard and not self.guard.recipient(self.guard.bound):
                    why.append("Empfänger oder Fokus unterbrochen")
            if status.get("ticket")==token and isinstance(status.get("stats"),dict):
                tx["sample"]=status["stats"]
            if not self.ready():
                info=self.read(V,"ready")
                missing=[]
                if not dw or dw["proc"].poll() is not None:missing.append("Prozess")
                elif not s.registration(V):missing.append("Registrierung")
                if not dw or dw.get("vss_right")!=self.ticket:missing.append("Sitzung")
                if dw and dw["state"] not in ("READY","ACTIVE"):missing.append("Rolle")
                if not spec.fresh(info,5):missing.append("Zeit")
                if info.get("ready") is not True:missing.append("Meldung")
                if info.get("engine_alive") is not True:missing.append("Dienst")
                why.append("VSS-Bereitschaft ("+", ".join(missing or ["flüchtig"])+")")
            if phase=="SCIENCE" and (not spec.fresh(status,5) or status.get("ticket")!=token):
                why.append("VSS-Zustand")
        if why:
            detail=f" · FC {age(req)}, Ruhe {age(quiet)}"
            if not returning:
                detail+=f", READY {age(self.read(V,'ready'))}, VSS {age(status)}"
            self.renewal.decide(tx,", ".join(why)+detail)
            return
        if returning:
            if req["state"]!="released":
                self.cancel("Flugzustand während Rücknahme geändert")
            else:self._return(tx,req,now)
            return
        if req.get("state")=="star":
            self._drop(req)
            return
        if phase=="DROP":
            self.cancel("Sternenausstieg nicht mehr bestätigt")
            return
        if phase=="PREPARE":
            if gate.owner or s.active or gate.held or gate.mouse:
                self.cancel("Vorbesitzer nicht freigegeben")
                return
            if status.get("ticket")==token and spec.fresh(status):
                if status.get("phase")=="vorbereitet":
                    if (status.get("route")!=tx["route"] or (not status.get("honk")
                            and tx["route"].get("honk_attempt") is not True)
                            or not status.get("visit")):
                        self.renewal.decide(tx,"Kein Honk oder falscher Besuch")
                        return
                    try:
                        guard=self.scope(token,tx["route"],status["binding"],self.until)
                    except (ValueError, KeyError, TypeError, OSError):
                        self.renewal.decide(tx,"VSS-Fenster oder Belegung noch unbestätigt")
                        return
                    if not guard.valid("zero"):
                        self.renewal.decide(tx,"Empfänger, Fokus oder Flugzustand unklar")
                        return
                    self._activate(tx,dw,guard,status["visit"])
                elif status.get("problem"):
                    self.cancel(str(status["problem"]))
                    return
            if phase==tx["phase"] and now-tx["started"]>8:
                self.renewal.decide(tx,"Vorbereitung nicht quittiert · "+str(status.get("phase") or "keine Phase")+" · Probe "+age(status))
                return
        elif phase=="SCIENCE":
            guard=self.guard
            if (not guard or guard.taint or s.active!=V or gate.owner!=dw["token"]
                    or gate.scope is not guard or not spec.fresh(status,5) or status.get("ticket")!=token):
                self.renewal.decide(tx,"VSS-Bindung unterbrochen")
                return
            end=self.read(V,"vss-result")
            if (tx.get("renew") and guard.phase=="sealed" and status.get("phase")=="freigegeben"
                    and status.get("receipt_sent") is True and end.get("ticket")!=token):
                self.renewal.decide(tx,"Abschlussquittung fehlt · Original erneut anfordern")
                return
            if end.get("ticket")==token:
                self._complete(tx,end,now)
                if self.tx is not tx or tx.get("check"):return
        if tx["phase"]=="RETURNING":
            self._return(tx,req,now)
        else:
            self.send(src,"vss-reply",ticket=token,state="active")
