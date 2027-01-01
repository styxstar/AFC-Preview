"""Navigation extension selected at worker creation only for an armed survey.

The FSD route stack stays in its original process, behind a revoked broker
token. Neither copy a checkpoint to VSS nor retarget a destination on return.
"""
from pathlib import Path
from datetime import datetime
from decimal import Decimal, InvalidOperation
import json
import os
import threading
import time
import uuid
from AFC2Control import read, atomic, owns, wait_pulse, service_pixels
from AFC2Survey import route_at, valid_route, matches, fresh, problem, PROTOCOL


def _events_backwards(stream):
    """Read only the current tail without moving the FC journal reader."""
    end=stream.seek(0,2)
    carry=b""
    while end:
        size=min(end,65536)
        end-=size
        stream.seek(end)
        data=stream.read(size)
        if len(data)!=size:raise OSError("Journal changed")
        lines=(data+carry).split(b"\n")
        carry=lines.pop(0)
        for line in reversed(lines):
            if line.strip():
                yield json.loads(line,parse_float=Decimal)
    if carry.strip():yield json.loads(carry,parse_float=Decimal)


def _epoch(entry):
    value=datetime.fromisoformat(entry["timestamp"].replace("Z","+00:00"))
    if value.tzinfo is None:raise ValueError("Keine UTC-Zuordnung")
    return value.timestamp()


def discovery(journal,route):
    """Only proof of completion for this FSDJump may suppress a VSS handover.

    This observation never substitutes for the normal visit, focus and course
    checks. Missing information simply leaves the survey route in place.
    """
    proof=None
    try:
        log=getattr(journal,"current_log",None)
        if not log:return None
        with Path(log).open("rb") as stream:
            last=os.fstat(stream.fileno()).st_size
            for event in _events_backwards(stream):
                kind=event["event"]
                if kind in {"StartJump","Location","Died","Shutdown","LoadGame","Commander","CarrierJump","Fileheader"}:
                    return None
                if kind not in {"FSSDiscoveryScan","FSDJump"}:continue
                address=event.get("SystemAddress")
                if type(address) is not int or address!=route["address"]:return None
                at=_epoch(event)
                if kind=="FSDJump":
                    if (at==route["arrival"] and event.get("StarSystem")==route["system"]
                            and journal.current_log==log and os.fstat(stream.fileno()).st_size==last):
                        return proof
                    return None
                if (event.get("SystemName",route["system"])!=route["system"] or at<route["arrival"]
                        or type(event.get("Progress")) not in (int,Decimal) or event["Progress"]!=1):
                    return None
                count=event.get("BodyCount")
                if type(count) is not int or count<0:count=None
                if proof and proof["total"]!=count:return None
                if not proof:proof=dict(discovery_at=at,discovery_progress=1.0,total=count)
    except (OSError,ValueError,TypeError,KeyError,AttributeError,OverflowError,InvalidOperation):
        return None
    return None


def _resume_target(event, route):
    if (event.get("Name") != route["next"] or type(event.get("SystemAddress")) is not int
            or event["SystemAddress"] != route["next_address"]
            or type(event.get("RemainingJumpsInRoute")) is not int
            or event["RemainingJumpsInRoute"] < 1):
        raise ValueError("Kein bestätigtes nächstes Routenziel")
    return _epoch(event)


def resume_proof(journal, route):
    """Anchor a new offer to *this* visit and target, never a saved grant.

    A Location on game startup usually has no FC arrival address, and often
    no distance either. Read the actual visit. Verify it independently again
    in the VSS journal reader. Fail closed on partial records and rotations.
    """
    import hashlib
    name = journal.current_log
    address = None
    scan = target = visit = found = leg = None
    with Path(name).open("rb") as stream:
        identity = os.fstat(stream.fileno())
        if not identity.st_size:
            raise ValueError("Leeres Journal")
        stream.seek(-1, 2)
        if stream.read(1) != b"\n":
            raise ValueError("Letzter Journaleintrag unvollständig")
        for event in _events_backwards(stream):
            kind = event["event"]
            if visit and visit["kind"] == "FSDJump":
                # Elite often selects the NEXT leg between StartJump and
                # FSDJump. Only accept that target inside this exact jump.
                if kind == "StartJump":
                    leg = _epoch(event)
                    if (event.get("JumpType") != "Hyperspace" or
                            event.get("SystemAddress") != address or
                            event.get("StarSystem") != route["system"] or
                            target is None or not leg <= target <= visit["at"]):
                        raise ValueError("Keine bestätigte Vorwahl während des Sprungs")
                    break
                if kind in ("FSDJump","Location","Commander","Shutdown","Fileheader","Died",
                            "CarrierJump","LoadGame","NavRouteClear","SupercruiseExit"):
                    raise ValueError("Kein passender Sprung zur Vorwahl")
                if kind == "FSDTarget" and target is None:
                    target = _resume_target(event,route)
                continue
            if visit:
                if kind in ("FSDJump","Location","Commander","Shutdown","Fileheader","Died","CarrierJump"):
                    raise ValueError("Sitzungsbeginn unklar")
                if kind != "LoadGame":
                    continue
                pilot = hashlib.sha256(event["Commander"].casefold().encode()).hexdigest()
                if pilot != route["pilot"] or _epoch(event) > visit["at"]:
                    raise ValueError("Anderer Commander oder andere Sitzung")
                break
            if (kind in ("Shutdown","Died","Fileheader","Commander","LoadGame","CarrierJump",
                         "SupercruiseExit","Docked","Touchdown") or
                    kind == "Music" and event.get("MusicTrack") == "MainMenu" or
                    kind == "StartJump" and event.get("JumpType") != "Supercruise"):
                raise ValueError("Kein eindeutiger laufender Besuch")
            if kind == "NavRouteClear" and not target:
                raise ValueError("Route gelöscht")
            if kind == "FSDTarget" and target is None:
                target = _resume_target(event, route)
            if kind not in ("Location","FSDJump","FSSDiscoveryScan","FSSAllBodiesFound","SupercruiseEntry"):
                continue
            current = event.get("SystemAddress")
            if (type(current) is not int or current <= 0 or current == route["next_address"]
                    or address is not None and current != address):
                raise ValueError("Unterschiedliche Systemadressen")
            address = current
            at = _epoch(event)
            if event.get("SystemName",event.get("StarSystem",route["system"])) != route["system"]:
                raise ValueError("Anderes Sternsystem")
            if kind == "FSSDiscoveryScan":
                value, count = event.get("Progress"), event.get("BodyCount")
                if (type(value) not in (int,Decimal) or not 0 <= value <= 1
                        or type(count) is not int or count < 0 or not count and value != 1):
                    raise ValueError("Ungültiger Erkundungsstand")
                if scan and (scan["total"] != count or scan["progress"] < value or scan["at"] < at):
                    raise ValueError("Widersprüchliche Erkundungsstände")
                if scan is None:
                    scan = dict(progress=value, total=count, at=at)
            elif kind == "FSSAllBodiesFound":
                count = event.get("Count")
                if type(count) is not int or count < 0 or found and found[1] != count:
                    raise ValueError("Abschlusszahl unklar")
                found = found or (at, count)
            elif kind in ("Location","FSDJump"):
                if (event["StarSystem"] != route["system"] or event.get("Taxi")
                        or event.get("Multicrew") or event.get("Docked") or event.get("InSRV")):
                    raise ValueError("Kein freier Systembesuch")
                visit = dict(kind=kind, at=at)
                if kind == "FSDJump":
                    if (route["address"],route["arrival"]) != (address,at):
                        raise ValueError("Ankunft gehört zu anderem Sprung")
                    if target is not None:
                        break
        else:
            raise ValueError("Besuch ohne Sitzungsbeleg")
        updated = Path(name).stat()
        if (journal.current_log != name or
                (identity.st_size, identity.st_mtime_ns, identity.st_ino) !=
                (updated.st_size, updated.st_mtime_ns, updated.st_ino)):
            raise ValueError("Besuchsdaten werden aktualisiert")
    if target is None or leg is None and target < visit["at"]:
        raise ValueError("Aktuelles Routenziel fehlt")
    if (scan and scan["at"] < visit["at"] or found and found[0] < visit["at"] or
            found and scan and (found[1] != scan["total"] or
                                found[0] < scan["at"] and scan["progress"] != 1)):
        raise ValueError("Widersprüchlicher Abschluss")
    if not scan and not found:
        raise ValueError("Aktueller Honk fehlt. Im System scannen und Route neu starten.")
    complete = bool(found or scan["progress"] == 1)
    result = dict(route, resume=True, start_event=visit["kind"], address=address,
                  arrival=visit["at"], target_at=target, discovery_at=found[0] if found else scan["at"],
                  total=found[1] if found else scan["total"])
    if leg is not None:
        result["jump_at"]=leg
    if not valid_route(result):
        raise ValueError("Ankunft oder Route unvollständig")
    # Keep the exact verdict separate from the rounded progress in reports.
    return result, complete


def report_complete(ap,session,route,proof):
    """Retain the original flight authority. Only the visit statistic changes."""
    from AFC2SurveyStats import record
    now=time.time()
    item=dict(ticket=uuid.uuid4().hex,system=route["system"],address=route["address"],
              accepted=now,closed=now,route_source=os.environ["AFC2_SLOT"],
              arrival=route["arrival"],already_complete=True,skipped=True,
              phase="Bereits vollständig erkundet",complete=True,success=None,
              known_before=proof["total"],known_now=proof["total"],**proof)
    try:
        record(session.parent.parent,item)
        atomic(session/"vss-skip.json",dict(at=now,summary=item))
    except (KeyError,ValueError,OSError) as exc:
        ap.afc.log("VSS · Statistik zur vollständigen Ankunft prüfen · "+str(exc))
    ap.afc.log("VSS · "+route["system"]+" bereits vollständig erkundet · FC behält Steuerung")


def available(ap, session):
    policy = read(session/"vss-policy.json")
    return (fresh(policy) and policy.get("armed") is True
            and (policy.get("ready") is True or policy.get("waiting") is True)
            and (not policy.get("until") or time.time()<policy["until"])
            and not ap.config.get("ElwScannerEnable") and not ap.terminate)


def yield_keys(ap):
    if ap.afc.early.owned or ap.afc.early.force_error:
        raise RuntimeError("FSD noch nicht freigegeben")
    ap.stop_sco_monitoring()
    ap.afc.early.watch_end()
    for task in (getattr(ap,"honk_thread",None),getattr(ap,"_sc_sco_active_loop_thread",None),
                 getattr(ap.afc.early,"watch_thread",None)):
        if task is not None and task.is_alive():
            if task is not threading.current_thread():
                task.join(2.)
            if task.is_alive():
                raise RuntimeError("Flugarbeit noch nicht abgeschlossen")
    ap.keys.release_all_keys()


def course_ok(ap, route):
    # Recheck the journal and cockpit here. The other process independently
    # verifies FSSDiscoveryScan/visit through F7's own journal reader.
    return (valid_route(route) and matches(ap,route)
            and ap.afc.early.positioned and not ap.afc.star_recovery.active
            and not ap.afc.auto_recovery.failsafe
            and not ap.afc.auto_recovery.emergency
            and not any(getattr(ap,k,False) for k in (
                "remote_target_busy","sc_assist_enabled","waypoint_assist_enabled",
                "robigo_assist_enabled","dss_assist_enabled","afk_combat_assist_enabled",
                "alpha_retire")))


def resume_position(ap, screen, route):
    ap.afc.star_recovery.refresh_check()
    ship=ap._afc_recovery_context(require_safe=True)
    state=ap.afc.early.status()
    return bool(course_ok(ap,route) and ap.scr.capture_source.watchdog_available()
                and state and ap.afc.early.scoop_gate(state,ship)
                and not ship.get("is_scooping") and not state["Flags"] & (1<<11)
                and not ap.is_sun_dead_ahead(screen))


def position_after_gap(ap, route, waypoint):
    """No steering. The coasting ship can be elsewhere after any interruption."""
    try:
        # The safety of a normal post-passage position is independent of
        # FSD *early charge* eligibility (e.g. a less than full fuel tank).
        source=ap.scr.capture_source
        if not (source.method in ("MSS","WGC") and source.watchdog_available()):
            return False
        if waypoint in ("scan","enter"):
            # Never apply the cockpit sun filter to an FSS image. The
            # scanner, visit and foreground must also pass in VSS + broker.
            return True
        if waypoint not in ("flight","zero","leave","sealed") or not course_ok(ap,route):
            return False
        if route.get("next"):
            ship=ap._afc_recovery_context(require_safe=True)
        else:
            # At the last star the flight verifier expects a *next* target.
            # Retain this configured destination and require the same ship.
            ship=ap.jn.ship_state()
            if ap.current_ship_type!=ship.get("type"):
                return False
        state=ap.afc.early.status()
        return bool(state and not problem(state,0) and ap.afc.early.safe_flags(state)
                    and not ship.get("is_scooping") and not ap.afc.early.refueling
                    and not ap.is_sun_dead_ahead(ap.scrReg))
    except (OSError,ValueError,TypeError,AttributeError,KeyError,ArithmeticError,RuntimeError):
        return False


def wait_for_return(ap, session, route, interrupt):
    ticket=uuid.uuid4().hex
    on_start=route.get("resume") is True
    demand=ap.speed_demand if on_start else "SCSpeed100"
    ap.vss_ticket=ticket
    ap.vss_waiting=True
    finished=False
    accepted=False
    challenge=None
    resumed=False
    last_notice=""
    try:
        ap.overlay.overlay_clear()
        ap.overlay.overlay_afc_ring(None)
        ap.update_ap_status("VSS · Übergabe")
        while ap.fsd_assist_enabled and not ap.terminate:
            reply=read(session/"vss-reply.json")
            state=reply.get("state") if reply.get("ticket")==ticket and fresh(reply,6) else None
            wait_pulse(ap,"VSS",ticket,state)
            pixels=service_pixels(ap,state)
            if state=="cancel":
                break
            star=ap.afc.star_recovery.detect()
            if state=="srs":
                # Original StarDrop handling is the only SRS entry. The broker
                # now grants owns() exclusively for its terminal checkpoint.
                if star and owns():
                    finished=True
                    ap.afc.star_recovery.check()
                break
            if state=="bypass" and not accepted:
                if on_start:
                    ap.update_ap_status("VSS · Resume nicht angenommen · Route prüfen")
                    break
                if owns() and not star and course_ok(ap,route):
                    ap.start_sco_monitoring()
                    ap.update_ap_status("VSS nicht bereit · Flug fortgesetzt")
                    try:atomic(session/"vss-request.json",dict(ticket=ticket,state="bypassed",at=time.time()))
                    except (OSError,ValueError):ap.afc.log("VSS · Bypass-Quittung nicht zugestellt")
                    finished=True
                    return
                break
            if state in ("active","probe","returning","returned","dropping","hold"):
                accepted=True
            # A stalled transport is not an abort of the route stack. The FC
            # continues to advertise only this immutable, quiescent mission.
            message=dict(protocol=PROTOCOL,ticket=ticket,route=route,state="released",renew=1,
                         passage=not on_start,speed="start-position" if on_start else "SCSpeed100",at=time.time())
            notice=""
            if not matches(ap,route,cockpit=False):
                message["state"]="unconfirmed"
                notice="Besuch oder Auftrag prüfen"
            elif star:
                message.update(state="star",drop=ap.jn.ship_state().get("afc_sc_exit_epoch"))
            elif state=="probe":
                # Proof of a live, quiescent caller only. This can neither
                # grant the scanner nor resume our flight.
                challenge=None
                resumed=False
                nonce=reply.get("nonce")
                if (pixels and isinstance(nonce,str) and len(nonce)==32 and
                        position_after_gap(ap,route,reply.get("checkpoint")) and
                        not ap.afc.early.owned and not ap.afc.star_recovery.active
                        and not ap.afc.auto_recovery.failsafe and not ap.afc.auto_recovery.emergency):
                    message["recheck"]=nonce
                notice="Auftrag erhalten · Übergabe wird erneut geprüft"
            elif state=="hold":
                challenge=None
                resumed=False
                notice=reply.get("reason") or "Rücknahme im Supervisor prüfen"
            elif state in ("returning","returned","committed"):
                nonce=reply.get("nonce")
                safe=(isinstance(nonce,str) and len(nonce)==32 and
                      course_ok(ap,route) and ap.speed_demand==demand)
                if safe and pixels and state=="returning":
                    challenge=nonce
                    resumed=False
                    message["accept"]=nonce
                elif safe and pixels and challenge==nonce and state=="returned":
                    message["resume"]=nonce
                    resumed=True
                elif safe and not pixels and resumed and challenge==nonce and state=="committed":
                    message["resume"]=challenge
                    notice="Rückgabe · warte auf frisches Cockpitbild"
                elif safe and pixels and resumed and challenge==nonce and state=="committed" and owns():
                    ap.speed_demand="SCSpeed0"
                    ap.start_sco_monitoring()
                    ap.update_ap_status("VSS · Rückgabe bestätigt")
                    finished=True
                    return
                else:
                    notice="Rückgabe noch nicht bestätigt"
            elif state is None:
                notice="Warte auf Supervisor"
                if resumed and challenge and course_ok(ap,route):
                    message["resume"]=challenge
            try:
                atomic(session/"vss-request.json",message)
            except (OSError,ValueError):
                notice="Bus vorübergehend nicht verfügbar"
            if notice and last_notice!=notice:
                ap.update_ap_status("VSS · "+str(notice))
            last_notice=notice
            time.sleep(.10)
    finally:
        if not finished:
            try:atomic(session/"vss-request.json",dict(ticket=ticket,state="cancel",at=time.time()))
            except Exception:pass
        ap.vss_waiting=False
        service_pixels(ap,"exit")
        ap.vss_ticket=None
    raise interrupt()


def survey_pilot(base,interrupt):
    class Expedition(base):
        vss_waiting=False
        vss_ticket=None
        vss_visit=None
        vss_leg=None

        @property
        def vss_session(self):
            return Path(os.environ["AFC_ALPHA_CONTROL_SESSION"])

        _resume_requested=False

        def set_fsd_assist(self, enable=True):
            # The GUI has one explicit route start. Engine retries, a serial
            # rescue and FC handovers must never synthesize another start.
            if not enable:
                self._resume_requested=False
            elif not self.fsd_assist_enabled and not getattr(self,"alpha_resume",None):
                self._resume_requested=True
            try:
                return super().set_fsd_assist(enable)
            finally:
                if not self.fsd_assist_enabled:
                    self._resume_requested=False

        def _resume_current(self, screen):
            session=self.vss_session
            policy=read(session/"vss-policy.json")
            if policy.get("resume") is not True or policy.get("armed") is not True:
                return
            early=self.afc.early
            original=(early.positioned, early.startup_positioned, early.startup_pending)
            try:
                if (not fresh(policy) or policy.get("until") and time.time() >= policy["until"]
                        or self.config.get("ElwScannerEnable") or not owns()):
                    raise ValueError("Keine bestätigte VSS-Betriebsbereitschaft")
                route,complete=resume_proof(self.jn, route_at(self))
                if not matches(self,route):
                    raise ValueError("Aktueller Besuch, Supercruise oder Ziel unklar")
                key=(route["pilot"],route["ship_id"],route["address"],route["arrival"])
                if complete:
                    report_complete(self,session,route,dict(discovery_at=route["discovery_at"],
                                    discovery_progress=1.0, total=route["total"],resume=True))
                    self.vss_visit=key
                    return
                # Use the FC's existing independent start-position checks. A
                # delay, a previous passage or zero throttle proves nothing.
                if not early.positioned and not self._afc_verify_start_position(screen):
                    raise ValueError("Freie Ausgangsposition am Stern nicht bestätigt")
                if not resume_position(self,screen,route):
                    raise ValueError("Position, Betrieb oder Aufnahme unsicher")
                # A change in the journal during position verification wins.
                second,complete=resume_proof(self.jn, route_at(self))
                if second != route or complete:
                    raise ValueError("Erkundungsstand während der Vorbereitung geändert")
                yield_keys(self)
                if not owns() or not course_ok(self,route):
                    raise ValueError("Übergabe nicht mehr gültig")
                self.afc.log("VSS · Handover on Resume · aktueller Besuch, neuer Auftrag")
                self.vss_visit=key
                wait_for_return(self,session,route,interrupt)
            except interrupt:
                raise
            except Exception as exc:
                from EDAPStarRecovery import StarDrop
                if isinstance(exc,StarDrop):
                    raise
                reason="VSS · Resume ausgesetzt · "+str(exc)
                self.afc.log(reason)
                self.update_ap_status(reason)
                raise interrupt() from exc
            finally:
                # The normal first route leg performs its own regular checks.
                early.positioned,early.startup_positioned,early.startup_pending=original

        def fsd_assist(self,scr_reg):
            checkpoint=getattr(self,"alpha_resume",None) or {}
            self._resume_leg=bool(self._resume_requested and not checkpoint)
            self._resume_requested=False
            if checkpoint.get("kind")=="warm":
                previous=checkpoint["record"]["ship"]
                self.vss_leg=(None,previous.get("cur_star_system"),previous.get("afc_arrival_epoch"))
            try:
                return super().fsd_assist(scr_reg)
            finally:
                self.vss_leg=None

        def _afc_route_leg(self,scr_reg,route_started):
            if getattr(self,"_resume_leg",False):
                self._resume_leg=False
                self._resume_current(scr_reg)
            ship=self.jn.ship_state()
            self.vss_leg=(ship.get("cur_star_system"),ship.get("target"),ship.get("afc_arrival_epoch"))
            try:
                return super()._afc_route_leg(scr_reg,route_started)
            finally:
                self.vss_leg=None

        def honk(self):
            # Keep the original honk unchanged. Completion of its command is
            # distinct from receiving a numeric Progress in the Journal.
            from EDAP_data import FlagsAnalysisMode
            start=self.status.get_flag(FlagsAnalysisMode)
            result=super().honk()
            self.honk_attempt=bool(start and self.status.get_flag(FlagsAnalysisMode))
            return result

        def _afc_post_arrival(self,scr_reg):
            # Honk, refuel, sun avoidance, passage and their recovery checks
            # are exclusively those in Alpha 48. A failure propagates intact.
            self.honk_attempt=False
            result=super()._afc_post_arrival(scr_reg)
            if not self.fsd_assist_enabled or not self.vss_leg or not available(self,self.vss_session):
                return result
            from EDAPStarRecovery import StarDrop
            yielding=False
            try:
                origin,expected,old=self.vss_leg
                self.afc.star_recovery.refresh_check()
                route=route_at(self)
                key=(route["pilot"],route["ship_id"],route["address"],route["arrival"])
                if (not expected or origin==expected or route["system"]!=expected
                        or (origin is None and old!=route["arrival"])
                        or (origin is not None and old is not None and route["arrival"]<=old)
                        or key==self.vss_visit or not course_ok(self,route)
                        or self.speed_demand!="SCSpeed100" or not owns()
                        or not available(self,self.vss_session)):
                    self.afc.log("VSS · kein geeigneter Übergabepunkt")
                    return result
                thread=getattr(self,"honk_thread",None)
                if thread is not None and thread.is_alive():
                    thread.join(2.)
                if thread is None or not thread.is_alive():
                    proof=discovery(self.jn,route)
                    if proof and owns() and course_ok(self,route):
                        self.vss_visit=key
                        report_complete(self,self.vss_session,route,proof)
                        return result
                if not available(self,self.vss_session):return result
                yielding=True
                yield_keys(self)
                if self.honk_attempt:route["honk_attempt"]=True
                # Advisory evidence only. No fallback to a previous ship's
                # equipment or to an old outfitting snapshot.
                current=self.jn.ship_state()
                if (current.get("afc_loadout_source")=="current"
                        and current.get("ship_id")==route["ship_id"] and current.get("type")==route["ship"]
                        and type(current.get("has_sco_fsd")) is bool):
                    route["sco_drive"]=current["has_sco_fsd"]
                if not course_ok(self,route):
                    raise ValueError("Flugzustand bei Freigabe geändert")
                self.vss_visit=key
                wait_for_return(self,self.vss_session,route,interrupt)
                return result
            except (StarDrop,interrupt):
                raise
            except Exception as exc:
                if not yielding:
                    self.afc.log("VSS · Vorbereitung ausgelassen · "+str(exc))
                    return result
                self.afc.log("VSS · Keine automatische Fortsetzung · "+str(exc))
                # Only the still-owning FC may coast to zero on a refused
                # preparation, and never after the operator has intervened.
                if (not self.vss_waiting and self.fsd_assist_enabled and not self.terminate
                        and not self.afc.early.owned and owns() and not problem(self.afc.early.status(),0)):
                    try:self.set_throttle_0()
                    except Exception:pass
                raise interrupt() from exc

    return Expedition
