"""Local native supervisor/worker UI IPC; no additional HTTP listener.
A private per-launch bus session binds snapshots and commands to one worker epoch.
Existing Tk controls are still the authoritative source; no arbitrary Tcl input.
"""
import os,time,uuid,logging,functools,threading,base64,socket,re
from pathlib import Path
from AFC2Control import atomic,read,owns
LOG=logging.getLogger(__name__)

def display_hostname(hostname=None):
    """Use the local machine's identity, never an address supplied by a client."""
    try:value=socket.gethostname() if hostname is None else hostname
    except OSError:value=None
    return value.strip() if isinstance(value,str) and value.strip() else "Unknown host"

def identity_heading(version,hostname=None):
    return "AFC "+str(version)+" @ "+display_hostname(hostname)

def commander_label(name):
    return "CMDR: "+(name.strip()[:256] if isinstance(name,str) and name.strip() else "—")

def display_release(root):
    # The supervisor release is the shared label, not an individual FC engine number.
    try:
        version=(Path(root)/"AFC2-Install-OK").read_text(encoding="utf-8-sig").strip()
        if re.fullmatch(r"2\.0\.0-alpha\.\d+",version):return version
    except (OSError,ValueError):pass
    return "2.0"

def displayed_commander(ship):
    """Display-only identity from the already parsed, loaded game state."""
    if not isinstance(ship,dict) or ship.get("afc_game_loaded") is not True:return None
    name=ship.get("afc_commander")
    return name.strip()[:256] if isinstance(name,str) and name.strip() else None

def calibration_confirmation(label):
    if label=='Calibrate Target':return 'Confirm clear cockpit view in space, target in centre, assists stopped. No ship movement.'
    if label=='Reset All to Default':return 'Reset all saved OCR calibration regions to defaults? This cannot be undone.'
    if label in ('Calibrate Pitch','Calibrate Yaw','Calibrate Roll'):return 'Confirm clear space, selected reference and matching throttle. Stay at the controls. For roll aim slightly away from the target.'
    if label in ('Apply Pitch','Apply Yaw','Apply Roll'):return 'Replace only this axis in the selected local ship profile? Previous curve will be backed up.'
    return None

def status_color(state,blink=False):
    if state=='UNRESPONSIVE':return '#a65c19'
    if state=="ACTIVE":return "#267d43"
    if state=="RECOVERING":return "#247ba0"
    if state=="PAUSED":return "#a65c19"
    if state in ("READY","WAITING","PASSIVE"):return "#a68a15"
    if state in ("BOOTING","PARKING"):return "#d0ad24" if blink else "#65561d"
    if state=="STOPPING":return "#8a4328"
    return "#992f32"

def slot_title(slot,title):
    prefix="AFC 2.0 | FC-"+slot+" | "
    title=str(title or "Dialog")
    return title if title.startswith(prefix) else prefix+title

def install_window_labels(slot,root):
    """Prefix all owned Tk toplevel titles and common dialogs, even later changes."""
    import tkinter as tk
    from tkinter import messagebox,commondialog
    original=tk.Wm.wm_title
    def title(w,value=None):
        if value is None:return original(w)
        return original(w,slot_title(slot,value))
    tk.Wm.wm_title=tk.Wm.title=title
    init=tk.Toplevel.__init__
    def make(w,*a,**kw):
        init(w,*a,**kw);title(w,"Window")
    tk.Toplevel.__init__=make
    show=commondialog.Dialog.show
    def dialog(d,**kw):
        kw["title"]=slot_title(slot,kw.get("title") or d.options.get("title") or "Dialog")
        return show(d,**kw)
    commondialog.Dialog.show=dialog
    # OpenCV diagnostic windows use their name as the stable native window key.
    try:
        import cv2
        for name in ("namedWindow","imshow","destroyWindow","getWindowProperty","setWindowProperty","resizeWindow","moveWindow","setMouseCallback"):
            fn=getattr(cv2,name,None)
            if fn:
                def named(window,*a,_fn=fn,**kw):return _fn(slot_title(slot,window),*a,**kw)
                setattr(cv2,name,named)
    except ImportError:pass
    root.title("Flight Computer "+slot)
    # Managed root never becomes a second desktop application.
    root.deiconify=root.wm_deiconify=lambda:None

def accept_command(packet,epoch,seen,now,authority,quiesced):
    if not isinstance(packet,dict) or packet.get("epoch")!=epoch:return False
    ident=packet.get("request")
    stamp=packet.get("at")
    if not isinstance(ident,str) or not ident or ident==seen or type(stamp) not in (int,float):return False
    if not 0<=now-stamp<=4:return False
    return packet.get("action")=="tab" or (authority and not quiesced)

class WorkerUI:
    def __init__(self,gui):
        from EDAPWebMirror import Mirror
        self.gui=gui;self.root=gui.root;self.session=Path(os.environ["AFC_ALPHA_CONTROL_SESSION"])
        self.slot=os.environ["AFC2_SLOT"];self.epoch=uuid.uuid4().hex;self.seen=None
        self.last=0.;self.flight_at=0.;self.busy=False;self.last_history=0.;self.hist={}
        class LocalMirror(Mirror):
            def children(self,parent):
                # Tk widget creation parent and actual geometry master can
                # differ (pack/grid -in). Project each widget exactly where
                # it is managed, not again under its creation parent.
                out=[]
                for child in super().children(parent):
                    try:
                        manager=child.winfo_manager()
                        if manager in ("grid","pack","place"):
                            info=getattr(child,manager+"_info")()
                            if str(info.get("in",parent))!=str(parent):continue
                        if child not in out:out.append(child)
                    except Exception:
                        LOG.debug("Skipping stale layout child",exc_info=True)
                return out
            def ask(self,kind,title,message,**extra):
                from tkinter import messagebox,simpledialog
                if kind=="message":
                    if "yes" in extra.get("options",[]):return {"value":"yes" if messagebox.askyesno(title,message,parent=self.root) else "no"}
                    messagebox.showinfo(title,message,parent=self.root);return {"value":"ok"}
                value=simpledialog.askstring(title,message,initialvalue=extra.get("initial",""),parent=self.root)
                return {"cancel":True} if value is None else {"value":value}
        self.mirror=LocalMirror(gui.remote)
        self.config_revision=None;self.config_policy={};self.config_proposal={};self.config_at=0.;self.local_applied=None
        from AFC2Config import read_schema,digest,descriptors
        self.config_schema=read_schema(Path(__file__).resolve().parent)
        self.config_digest=digest(self.config_schema)
        self.config_descriptors=descriptors(self.config_schema,True)
        self.schema_registered=False
        self.image_busy=False;self.image_at=0.
        self.gui.ed_ap.afc.alpha_config_hook=self.propose_config
        # Optional presentation and event observation; never part of flight control.
        self.observation=None;self.osd=None;self.observation_error=None;self.osd_error=None
        self.display_hostname=display_hostname()
        self.display_release=display_release(self.session.parent.parent)
        try:
            from AFC2Observation import MissionObserver
            self.observation=MissionObserver(self.session.parent.parent,self.epoch)
            self.observation.attach()
        except Exception as exc:
            self.observation=None;LOG.warning("Passive observation unavailable: %s",exc)
        try:
            from AFC2OSD import NativePanel
            self.osd=NativePanel()
        except Exception as exc:LOG.warning("OSD unavailable: %s",exc)
        self.root.after(150,self.tick)
    def propose_config(self,changes):
        policy=self.config_policy
        shared={k:v for k,v in changes.items() if k in policy.get("keys",[])}
        if not shared:return False
        # GUI proposal is not applied on the flight thread. The supervisor
        # decides the next policy revision; local options remain untouched.
        if owns() and not self.gui.alpha_standby:
            previous=self.config_proposal.get("values",{}) if self.config_proposal.get("revision")==policy.get("revision") else {}
            self.config_proposal=dict(id=uuid.uuid4().hex,revision=policy.get("revision"),values={**previous,**shared})
        return True
    def sync_config(self,now,authority,quiet):
        if now-self.config_at<.8:return
        self.config_at=now
        if not self.schema_registered:
            atomic(self.session/"config-schema.json",dict(slot=self.slot,digest=self.config_digest,schema=self.config_schema))
            self.schema_registered=True
        policy=read(self.session/"config-policy.json")
        if not policy or policy.get("schema_digest") not in (None,self.config_digest):return
        self.config_policy=policy
        afc=self.gui.ed_ap.afc
        from EDAPCapture import idle
        revision=policy.get("revision")
        local_id=policy.get("local_id")
        from AFC2Config import sanitize
        values=sanitize(policy.get("values",{}),self.config_descriptors)
        values={k:v for k,v in values.items() if k in policy.get("keys",[])}
        local={k:v for k,v in sanitize(policy.get("local_values",{}),self.config_descriptors).items() if k not in policy.get("keys",[])}
        if local_id and local_id!=self.local_applied:values.update(local)
        from AFC2SRS import enabled_here
        if os.environ.get("AFC2_SUB_MODES")=="1":
            # Keep the user's choice independent of the process readiness.
            # This live availability only gates a new rescue, never an accepted one.
            from AFC2SRS import update_standby
            update_standby(read(self.session/"vss-policy.json"), now)
            if not quiet:
                modes={k:values[k] for k in ("vss_enabled","star_emergency")
                       if k in values and k in afc.options and afc.options[k]!=values[k]}
                if modes:
                    with afc.vision.lock:afc.options={**afc.options,**modes}
                    self.mode_dirty=True
        elif not enabled_here() and "star_emergency" in afc.options:values["star_emergency"]=False
        # Never acknowledge a setting not implemented by this engine.
        if any(k not in afc.options for k in values):return
        same=all(afc.options.get(k)==v for k,v in values.items())
        if (revision!=self.config_revision or local_id and local_id!=self.local_applied) and not quiet and (same or idle(self.gui.ed_ap)):
            # One atomic options replacement prevents transient mixed policies.
            from EDAPAFC import atomic_json
            new=dict(afc.options);new.update({k:v for k,v in values.items() if k in afc.options})
            if new!=afc.options or getattr(self,"mode_dirty",False):
                atomic_json(afc.settings_path,new)
                self.mode_dirty=False
                with afc.vision.lock:
                    if new.get("adaptive_vision")!=afc.options.get("adaptive_vision"):afc.vision.generation+=1
                    afc.options=new
            self.config_revision=revision
            if local_id:self.local_applied=local_id
            if self.config_proposal.get("revision")!=revision:self.config_proposal={}
            view=getattr(self.gui,"live_vision",None)
            if view:
                for key,var in getattr(view,"control_vars",{}).items():
                    if key in new:
                        try:
                            if var.get()!=new[key]:var.set(new[key])
                        except Exception:pass
                for attr,key in (("smooth_var","smooth"),("early_var","early_fsd"),("recovery_limit_var","auto_recovery_limit"),("preview_enabled_var","preview_enabled"),("preview_var","preview_percent"),("preview_fps_var","preview_fps")):
                    var=getattr(view,attr,None)
                    if var is not None:
                        try:var.set(new[key])
                        except Exception:pass
            self.last=0.
        atomic(self.session/"config-state.json",dict(at=now,applied=self.config_revision,local_applied=self.local_applied,proposal=self.config_proposal if authority else {}))
    def publish_images(self,now,authority,quiet):
        if not authority or quiet or self.image_busy or now-self.image_at<1:return
        calibration=getattr(self.gui,'calibration',None)
        calibration_preview=bool(calibration and calibration.web_calibration_selected() and self.gui.remote.idle())
        self.image_busy=True;self.image_at=now
        def collect():
            try:
                from EDAPWebMirror import encode_live_frames
                view=getattr(self.gui,"live_vision",None)
                frames=encode_live_frames(view)[:6] if view else []
                image,reason=self.gui.remote.capture(calibration=calibration_preview) if calibration_preview or not any(f["age"]<=3 for f in frames) else (None,"Recognition available")
                if owns() and not self.gui.alpha_standby:
                    atomic(self.session/"ui-images.json",dict(at=time.time(),epoch=self.epoch,frames=frames,
                        image=base64.b64encode(image).decode("ascii") if image else "",reason=reason,
                        lighthouse=bool(getattr(self.gui.ed_ap.afc.early,"lighthouse_active",False))))
            except Exception:
                LOG.debug("Managed web image",exc_info=True)
            finally:self.image_busy=False
        threading.Thread(target=collect,daemon=True,name="AFC2-WebImages").start()
    def publish_flight(self,now):
        from EDAPFlightDisplay import flight_display
        a=self.gui.ed_ap.afc
        d=flight_display(a);elapsed,left,state=a.early.timer_snapshot()
        if a.star_recovery.active:left=a.star_recovery.left;state="STAR RECOVERY: "+a.star_recovery.state
        recovery=a.early.recovery_left(time.monotonic())
        if now-self.last_history>=3:
            history,alignment=a.stats.histories()
            self.hist=dict(history=history,alignment=alignment,first=a.stats.first_leg_history());self.last_history=now
        packet=dict(at=now,epoch=self.epoch,mission_id=self.gui.ed_ap.alpha_mission_id,
            commander=displayed_commander(getattr(self.gui.ed_ap.jn,"ship",{})),
            display=d,details=dict(left=left,state=state,recovery_left=recovery,
                unlimited=bool(a.early.forced and not a.options["recovery_timeout_enabled"]),
                warn_score=a.early.warn_score,warn_ms=a.early.warn_ms,recognition_ms=getattr(a,"recognition_ms",0),
                auto_recovery=a.auto_recovery.snapshot()),**self.hist)
        try:
            if self.observation is not None:packet=self.observation.project(packet,now)
            self.observation_error=None
        except Exception as exc:
            reason=str(exc)[:180]
            if self.observation_error!=reason:LOG.warning("Passive observation unavailable: %s",reason)
            self.observation_error=reason
        try:
            from AFC2ArrivalRecovery import snapshot as arrival_snapshot
            packet["details"]["arrival_recovery"]=arrival_snapshot(self.session.parent.parent,packet.get("mission_id"),getattr(self.gui.ed_ap,"_afc_arrival_recovery",None))
        except Exception:
            packet["details"]["arrival_recovery"]=None
        atomic(self.session/"ui-flight.json",packet)
        # Display-only consumer of the same already published packet.
        if self.osd is None:return
        try:
            from AFC2OSD import preferences,capture_safe
            ap=self.gui.ed_ap
            cfg=preferences(self.session.parent.parent)
            allowed=capture_safe(ap,owns() and not self.gui.alpha_standby and not getattr(ap,"alpha_retire",False),getattr(self.gui,"alpha_quiesced",False))
            ship=dict(getattr(ap.jn,"ship",{}))
            mode=next((label for key,label in (("fsd_assist_enabled","FSD Route Assist"),("robigo_assist_enabled","Robigo Assist"),("sc_assist_enabled","SC Assist"),("waypoint_assist_enabled","Waypoint Assist"),("afk_combat_assist_enabled","AFK Combat Assist"),("dss_assist_enabled","DSS Assist")) if getattr(ap,key,False)),"Offline")
            context=dict(slot=self.slot,version=self.display_release,hostname=self.display_hostname,mode=mode,status=ap.ap_state,
                         ship_status=ship.get("status"),system=packet["display"].get("navigation",{}).get("current","--"),
                         star=packet["display"].get("navigation",{}).get("star","--"),elw=getattr(ap,"fss_detected",None) if ap.config.get("ElwScannerEnable") else None)
            self.srs_osd_packet=packet;self.srs_osd_context=context
            self.osd.update(cfg,packet,context,allowed)
            if self.osd.error and self.osd.error!=self.osd_error:
                self.osd_error=self.osd.error;LOG.warning("OSD hidden: %s",self.osd.error)
        except Exception as exc:
            self.osd.hide()
            reason=str(exc)[:180]
            if self.osd_error!=reason:LOG.warning("OSD hidden: %s",reason)
            self.osd_error=reason
    def vss_osd(self,now):
        ap=self.gui.ed_ap
        if self.osd is None or not getattr(ap,"vss_waiting",False):return False
        state=read(self.session/"vss-policy.json")
        display=state.get("display") or {}
        if (not display.get("capture_safe") or not display.get("ticket") or
                display["ticket"]!=getattr(ap,"vss_ticket",None) or not 0<=now-state.get("at",0)<=2):return False
        packet=getattr(self,"srs_osd_packet",None);context=getattr(self,"srs_osd_context",None)
        if not packet or not context:return False
        from AFC2OSD import preferences,capture_safe
        allowed=capture_safe(ap,True,False)
        self.osd.update(preferences(self.session.parent.parent),packet,dict(context,vss_lines=display["lines"]),allowed)
        return allowed
    def srs_osd(self,now):
        if self.osd is None or not getattr(self.gui.ed_ap,"srs_waiting",False):return False
        state=read(self.session/"srs-status.json")
        waiting=state.get("waiting") is True and state.get("token")==getattr(self.gui.ed_ap,"srs_token",None)
        if not ((state.get("active") is True or waiting) and state.get("capture_safe") is True
                and 0<=now-state.get("at",0)<=2):return False
        packet=getattr(self,"srs_osd_packet",None);context=getattr(self,"srs_osd_context",None)
        if not packet or not context:return False
        from AFC2OSD import preferences,capture_safe
        allowed=capture_safe(self.gui.ed_ap,True,False)
        status=dict(context,vss_lines=["SRS · WAITING", "FC prüft Rückgabe"]) if waiting else dict(context,srs_active=True)
        self.osd.update(preferences(self.session.parent.parent),packet,status,allowed)
        return allowed
    def close(self):
        try:
            if self.observation is not None:self.observation.close()
        finally:
            if self.osd is not None:self.osd.close()
    def tick(self):
        try:
            if os.environ.get("AFC2_DATA_STREAM")=="1":
                from AFC2Control import panel_read
                p,subscription=panel_read(self.session)
            else:
                p=read(self.session/"ui-command.json")
                subscription=None
            now=time.time()
            authority=not self.gui.alpha_standby and not getattr(self.gui.ed_ap,"alpha_retire",False) and owns()
            quiet=getattr(self.gui,"alpha_quiesced",False) or getattr(self.gui.ed_ap,"srs_waiting",False)
            quiet=quiet or getattr(self.gui.ed_ap,"vss_waiting",False)
            srs_display=self.srs_osd(now) or self.vss_osd(now)
            if not srs_display and self.osd is not None and self.osd.visible:
                try:
                    from AFC2OSD import capture_safe
                    self.osd.guard(capture_safe(self.gui.ed_ap,authority,quiet))
                except Exception:self.osd.hide()
            self.sync_config(now,authority,quiet)
            if authority and not getattr(self.gui.ed_ap,"vss_waiting",False) and now-self.flight_at>=1:
                self.publish_flight(now);self.flight_at=now
            if subscription is None:subscription=read(self.session/"ui-subscribe.json")
            subscribed=0<=now-subscription.get("at",0)<=4
            if subscribed and subscription.get("images"):self.publish_images(now,authority,quiet)
            if subscribed and now-self.last>=.8 and not self.busy:
                self.mirror.registry={}
                self.mirror.images=bool(subscription.get("images"))
                node=self.mirror.node(self.root)
                windows=[]
                for window in self.mirror.windows():
                    if len(windows)>=12:break
                    n=self.mirror.node(window);n["title"]=window.title();windows.append(n)
                from EDAPWebMirror import json_value
                atomic(self.session/"ui-view.json",json_value(dict(at=now,epoch=self.epoch,root=node,windows=windows,authority=authority and not quiet,
                               sub_modes=hasattr(self.gui,"sub_modes") and self.gui._nb.select()==str(self.gui.sub_modes))))
                self.last=now
            if p and p.get("request")!=self.seen and not self.busy:
                self.seen=p.get("request");self.busy=True
                started=time.monotonic();label=self.command_label(p)
                logging.getLogger('ed_log').info('FC-%s UI BEGIN %s request=%s',self.slot,label,self.seen)
                try:
                    if not accept_command(p,self.epoch,None,now,authority,quiet):raise ValueError("Expired command or no flight authority")
                    message=self.execute(p)
                    result=dict(ok=True,message=str(message or "OK"))
                except Exception as exc:result=dict(ok=False,message=str(exc)[:300])
                finally:
                    self.busy=False;self.last=0.
                logging.getLogger('ed_log').info('FC-%s UI END %s %.1fms ok=%s',self.slot,label,(time.monotonic()-started)*1000,result['ok'])
                atomic(self.session/"ui-result.json",dict(request=self.seen,**result))
        except Exception:
            LOG.exception("FC-%s native UI bridge",self.slot)
        finally:self.root.after(200,self.tick)
    def command_label(self,p):
        from EDAPWebMirror import text_of
        w=self.mirror.registry.get(p.get('id'))
        try:label=text_of(w) or str(w) if w is not None else ''
        except Exception:label=''
        if w is not None and p.get('action')=='set' and w.winfo_class()=='TCombobox':label+=' -> '+str(p.get('value',''))[:160]
        return str(p.get('action'))+' '+label[:320]

    def execute(self,p):
        from EDAPWebMirror import BUTTONS,ENTRIES,disabled,text_of,opt
        action=p.get("action")
        if action=="module-command":
            commands={"fsd.route.toggle":("assist","FSD Route Assist"),"flight.stop":("assist","stop"),"flight.stats.reset":("reset-stats",None)}
            if p.get("value") not in commands:raise ValueError("Unknown module command")
            action,value=commands[p["value"]];return self.execute(dict(p,action=action,value=value))
        if action=="stop-worker":
            if not self.gui.remote.idle():
                self.gui.stop_all_assists();raise ValueError("Assist stop requested; wait until idle before shutting down.")
            self.root.after(100,self.gui.close_window);return
        if action=="reset-stats":
            if not self.gui.remote.idle():raise ValueError("Stop assists before resetting statistics")
            self.gui.ed_ap.afc.stats.reset();self.gui.ed_ap.alpha_mission_id=uuid.uuid4().hex;return
        if action=="open-stats":
            self.gui.live_vision.open_statistics();return
        if action=="assist":
            name=p.get("value")
            if name=="stop":self.gui.stop_all_assists();return
            if name!="FSD Route Assist":raise ValueError("Unknown assist")
            var=self.gui.checkboxvar[name]
            if not var.get():
                # Use the same verified FSD start path as existing remote UI.
                result=self.gui.remote.execute("start")
                if result!="Autopilotstart angefordert":raise ValueError(result)
                return result
            self.gui.stop_fsd();var.set(0);return
        w=self.mirror.registry.get(p.get("id"))
        if w is None or not w.winfo_exists():raise ValueError("Control changed; refresh")
        kind=w.winfo_class()
        if disabled(w):raise ValueError("Control disabled")
        if action=="close" and isinstance(w,__import__("tkinter").Toplevel):
            cmd=w.protocol("WM_DELETE_WINDOW")
            if cmd:w.tk.call(cmd)
            else:w.destroy()
            return
        if action=="invoke" and kind in BUTTONS:
            label=text_of(w)
            if calibration_confirmation(label):
                if p.get("confirm") is not True:raise ValueError("Explicit calibration confirmation required")
                if not self.gui.remote.idle():raise ValueError("Stop assists before calibration")
                if label=="Calibrate Target":return self.gui.calibration.start_managed_target()
                if label=="Reset All to Default":
                    self.gui.calibration.reset_all_calibrations(confirmed=True,notify=False)
                    return "Calibration reset. Restart FC to apply."
                from EDAPInitialCalibration import AXIS_LABELS
                axis=next(k for k,v in AXIS_LABELS.items() if label.endswith(v))
                tab=self.gui.afc_learning_tab
                if label.startswith("Calibrate "):tab.start_calibration(axis,confirmed=True)
                else:tab.apply_calibration(axis,confirmed=True)
                return "Calibration command processed; see AFC Learning status"
            if label=="Save All Calibrations":
                if not self.gui.remote.idle():raise ValueError("Stop assists before saving calibration")
                self.gui.calibration.save_ocr_calibration_data(notify=False)
                return "Calibration saved. Restart the flight computer to apply the new regions."
            if text_of(w) in ("Tray","Exit","Restart","Check for updates","Install update","Restore previous version"):
                raise ValueError("Use AFC 2.0 supervisor for lifecycle and updates")
            w.invoke();return
        # The existing mirror already validates tab, entries, scales, lists and tables.
        return self.mirror.execute(p)
