"""Native and web-mirrored configuration panel."""
from AFC2Registry import slot_title
import tkinter as tk
from tkinter import ttk
from AFC2Config import MODES,scalar
class ConfigView:
    def __init__(self,parent,s,action):
        self.s=s;self.c=s.config
        frame=ttk.LabelFrame(parent,text="Configuration Management",padding=6);frame.pack(fill="x",pady=4)
        self.mode=tk.StringVar(value=self.c.mode);self.source=tk.StringVar(value=self.c.slots[0])
        row=ttk.Frame(frame);row.pack(fill="x")
        ttk.Label(row,text="Mode").pack(side="left")
        ttk.Combobox(row,textvariable=self.mode,values=MODES,state="readonly",width=15).pack(side="left",padx=4)
        ttk.Label(row,text="Source FC").pack(side="left")
        self.source_combo=ttk.Combobox(row,textvariable=self.source,values=self.c.slots,state="readonly",width=12);self.source_combo.pack(side="left",padx=4)
        self.groups={};self.group_frame=ttk.Frame(frame);self.group_frame.pack(fill="x",pady=3)
        self.refresh_groups()
        self.learning=tk.BooleanVar(value=self.c.learning)
        ttk.Checkbutton(frame,text="Transfer compatible learning data on handover",variable=self.learning).pack(anchor="w")
        def offline():
            if s.workers or s.pending or s.updating:raise ValueError("Stop all FCs and finish updates for mode changes / local configuration operations")
        def mode_apply():
            offline()
            self.c.configure(self.mode.get(),[g for g,v in self.groups.items() if v.get()],self.source.get(),self.learning.get())
            return self.c.status
        self.modebutton=ttk.Button(frame,text="Apply configuration mode (all FCs stopped)",command=lambda:action(mode_apply));self.modebutton.pack(anchor="w",pady=3)
        ttk.Label(frame,text="Shared changes apply automatically at idle; calibration remains FC-specific.",wraplength=680).pack(anchor="w")
        self.scope=tk.StringVar(value="Shared" if self.c.keys else self.c.slots[0])
        ttk.Label(frame,text="Edit individual flight options directly in the Flight Computer section of Configuration.",wraplength=680).pack(anchor="w",pady=3)
        row=ttk.Frame(frame);row.pack(fill="x",pady=3)
        ttk.Label(row,text="Profile / defaults scope").pack(side="left")
        self.scope_combo=ttk.Combobox(row,textvariable=self.scope,values=("Shared",*self.c.slots),state="readonly",width=12);self.scope_combo.pack(side="left",padx=4)
        def load_value(_=None):
            self.compare_now()
        bar=ttk.Frame(frame);bar.pack(fill="x")
        def copy(a,b):offline();self.c.copy(a,b);load_value();return self.c.status
        self.offline_buttons=[]
        self.copy_target=tk.StringVar(value=self.c.slots[-1])
        self.copy_combo=ttk.Combobox(bar,textvariable=self.copy_target,values=self.c.slots,state="readonly",width=12);self.copy_combo.pack(side="left",padx=2)
        btn=ttk.Button(bar,text="Copy source → target",command=lambda:action(lambda:copy(self.source.get(),self.copy_target.get())));btn.pack(side="left",padx=2);self.offline_buttons.append(btn)
        def reset():
            offline();self.c.defaults(self.scope.get());load_value();return self.c.status
        btn=ttk.Button(bar,text="Restore defaults (scope)",command=lambda:action(reset));btn.pack(side="left",padx=2);self.offline_buttons.append(btn)
        self.profile=tk.StringVar(value="Default")
        row=ttk.Frame(frame);row.pack(fill="x",pady=3)
        ttk.Label(row,text="Profile").pack(side="left");ttk.Entry(row,textvariable=self.profile,width=18).pack(side="left",padx=4)
        def profile(load):
            offline();result=self.c.profile(self.profile.get(),self.scope.get(),load);load_value();return result
        for label,load in (("Save profile",False),("Load profile",True)):
            btn=ttk.Button(row,text=label,command=lambda load=load:action(lambda:profile(load)));btn.pack(side="left",padx=3);self.offline_buttons.append(btn)
        self.status=tk.StringVar(value=self.c.status);ttk.Label(frame,textvariable=self.status,wraplength=680).pack(anchor="w")
        self.compare=tk.StringVar()
        ttk.Label(frame,textvariable=self.compare,wraplength=680).pack(anchor="w")
        ttk.Button(frame,text="Compare settings",command=self.compare_now).pack(anchor="w")
        self.refresh();self.compare_now()
    def compare_now(self):
        src,dst=self.source.get(),self.copy_target.get()
        a,b=self.c.all_values(src),self.c.all_values(dst)
        diff=[f"{k}: {a.get(k,'—')} / {b.get(k,'—')}" for k in sorted(set(a)|set(b)) if a.get(k)!=b.get(k)]
        self.compare.set("FC-"+src+" / FC-"+dst+": "+("; ".join(diff) if diff else "All supported options identical"))
    def refresh_groups(self):
        names=self.c.group_names()
        if list(self.groups)==names:return
        selected={g:v.get() for g,v in self.groups.items()}
        for child in self.group_frame.winfo_children():child.destroy()
        self.groups={g:tk.BooleanVar(value=selected.get(g,g in self.c.groups)) for g in names}
        for i,(g,var) in enumerate(self.groups.items()):
            ttk.Checkbutton(self.group_frame,text=g,variable=var).grid(row=i//2,column=i%2,sticky="w")
    def refresh(self):
        from AFC2NativeUI import configure_changed,set_changed
        self.refresh_groups()
        configure_changed(self.source_combo,values=self.c.slots);configure_changed(self.copy_combo,values=self.c.slots);configure_changed(self.scope_combo,values=("Shared",*self.c.slots))
        if self.source.get() not in self.c.slots:self.source.set(self.c.slots[0])
        if self.copy_target.get() not in self.c.slots:self.copy_target.set(self.c.slots[0])
        if self.scope.get() not in ("Shared",*self.c.slots):self.scope.set(self.c.slots[0])
        state="disabled" if self.s.workers or self.s.pending or self.s.updating else "normal"
        for btn in (self.modebutton,*self.offline_buttons):configure_changed(btn,state=state)
        set_changed(self.status,self.c.status)


# Supervisor-owned controls: no game window, detector, child process or input authority needed.
LABELS={
    "smooth":"Smooth steering","early_fsd":"Early FSD","activation_angle":"Activation radius (degrees)",
    "fsd_overlay":"Show activation ring","watchdog_enabled":"Enable Watchdog","watchdog_seconds":"Watchdog delay (seconds)",
    "recovery_timeout_enabled":"Enable recovery timeout","recovery_timeout_seconds":"Recovery timeout (seconds)",
    "recovery_timeout_auto":"Auto Recovery after timeout","warning_rescue":"Warning / compass realignment",
    "star_emergency":"Automatic star escape","auto_recovery_limit":"Auto Recovery attempts (0 = off)",
    "lighthouse_enabled":"Enable Lighthouse","lighthouse_images":"Save Lighthouse diagnostic images","warning_radius":"Warning search radius (%)",
    "star_threshold":"Pixel brightness threshold","star_area":"Bright area warning (%)","star_default_threshold":"Use default star thresholds",
    "star_learning":"Learn star brightness","star_reference":"Star reference capture","adaptive_vision":"Adaptive Vision",
    "ahc_collect":"AHC reference collection","ahc_limit_mb":"AHC limit (MiB)","preview_enabled":"Enable preview",
    "preview_percent":"Preview size (%)","preview_fps":"Preview FPS"}
EXTRAS={
    "Performance":("afc_performance.json",{"mode":"Adaptive","manual_hz":5.,"manual_preview":2.5,"manual_skip_ocr":True,"fallback_enabled":True,"fallback_failures":2,"fallback_jumps":3}),
    "Capture":("afc_capture.json",{"method":"WGC"}),
    "Training photos":("afc_departure_photos.json",{"enabled":False,"limit_images":0,"limit_mib":0})}
CHOICES={"mode":("Standard","Manual","Adaptive"),"method":("MSS","WGC"),"preview_percent":(25,50,75,100),"preview_fps":(1,2.5,5),"ahc_limit_mb":(32,64,128,256)}
def extra_values(root,group):
    from EDAPProgramSettings import load_json
    name,defaults=EXTRAS[group];stored=load_json(root/"configs"/name)
    out={**defaults,**{k:stored[k] for k in defaults if k in stored}}
    if group=="Training photos":
        out["enabled"]=stored.get("enabled") is True and stored.get("collection_policy_version")==1
        count=stored.get("limit_images",0);size=stored.get("limit_bytes",0)
        if stored.get("limit_policy_version",1)==1 and (count,size)==(1000,2*1024**3):count=size=0
        out.update(limit_images=count,limit_mib=size//1024**2)
    return out
def save_extra(root,group,changes):
    from EDAPProgramSettings import load_json,save_json
    import math
    name,defaults=EXTRAS[group];path=root/"configs"/name;out=load_json(path);cleaned={}
    ranges={"manual_hz":(2,10),"manual_preview":(1,5),"fallback_failures":(1,5),"fallback_jumps":(1,10),"limit_images":(0,10**9),"limit_mib":(0,10**9)}
    for k,value in changes.items():
        default=defaults[k]
        if k in CHOICES:
            if value not in CHOICES[k]:raise ValueError("Invalid "+k)
        elif type(default) is bool:
            if type(value) is not bool:raise ValueError("Boolean required")
        else:
            x=float(value);lo,hi=ranges[k]
            if not math.isfinite(x) or not lo<=x<=hi or type(default) is int and x!=int(x):raise ValueError("Invalid "+k)
            value=int(x) if type(default) is int else x
        cleaned[k]=value
    if group=="Training photos":
        values=extra_values(root,group);values.update(cleaned)
        out.update(enabled=values["enabled"],limit_images=values["limit_images"],limit_bytes=values["limit_mib"]*1024**2,limit_policy_version=2,collection_policy_version=1)
    else:out.update(cleaned)
    save_json(path,out)

DEVELOPER_IDS=frozenset(("lighthouse_enabled","lighthouse_images","ahc_collect","ahc_limit_mb","star_learning","star_reference","star_shadow","star_collection_scope","star_storage_mib","photo_enabled","photo_limit_images","photo_limit_mib","auto_recovery_limit","recovery_timeout_enabled","recovery_timeout_auto"))
class SlotSettingsView:
    def __init__(self,parent,s,slot,action,developer=False,central=False):
        from AFC2NativeUI import ScrollPage
        self.s=s;self.slot=slot;self.action=action;self.developer=developer;self.central=central
        self.group=tk.StringVar(value="Lighthouse" if developer else "Watchdog");self.status=tk.StringVar()
        bar=ttk.Frame(parent,padding=6);bar.pack(fill="x")
        ttk.Label(bar,text=(s.slot_label(slot) if hasattr(s,"slot_label") else slot_title(slot))+" settings").pack(side="left")
        self.choice=ttk.Combobox(bar,textvariable=self.group,state="readonly",width=24)
        if not central:self.choice.pack(side="left",padx=6)
        ttk.Button(bar,text="Reload",command=self.load).pack(side="right")
        self.choice.bind("<<ComboboxSelected>>",lambda _:self.load())
        self.page=ScrollPage(parent);self.page.pack(fill="both",expand=True)
        foot=ttk.Frame(parent,padding=6);foot.pack(fill="x")
        self.savebtn=ttk.Button(foot,text="Save settings",command=lambda:action(self.save));self.savebtn.pack(side="right")
        ttk.Label(foot,textvariable=self.status,wraplength=520).pack(side="left",fill="x",expand=True)
        self.vars={};self.baseline={};self.rendered=None;self.load()
    def visible(self):
        return {k:x for k,x in self.s.config.desc(self.slot).items() if (k in DEVELOPER_IDS)==self.developer and (k not in ("vss_enabled","star_emergency") or "vss_enabled" not in self.s.config.desc(self.slot))}
    def options(self):
        return {k:x for k,x in self.visible().items() if x["group"]==self.group.get()}
    def stamp(self):
        return (self.s.config.schema_id(self.slot),tuple(sorted(self.s.config.keys)),bool(self.s.srs_slot()) if hasattr(self.s,"srs_slot") else False)
    def load(self):
        c=self.s.config;ds=self.visible()
        groups=list(dict.fromkeys(x["group"] for x in ds.values()))
        self.choice.configure(values=groups)
        if self.group.get() not in groups:self.group.set(groups[0] if groups else "")
        for child in self.page.content.winfo_children():child.destroy()
        self.vars={};self.baseline={};self.rendered=self.stamp()
        if self.developer and self.group.get()=='Star Learning':
            try:
                from EDAPDiagnosticFiles import learning_catalogue
                entries=[m for m,p,b in learning_catalogue(self.s.config.root_for(self.slot)).values()]
                pics=sum(m['name'].endswith('.jpg') for m in entries);events=sum(m['name'].startswith('event-') and m['name'].endswith('.jsonl') for m in entries)
                total=sum(m['size'] for m in entries);last=max((m['modified'] for m in entries if m['name'].endswith(('.jsonl','.jpg'))),default='—')
                ttk.Label(self.page.content,text=f'Stored: {pics} images | {events} event files | {total/1024**2:.1f} MiB | Last write: {last}',wraplength=620).pack(anchor='w',pady=4)
            except Exception:pass
        if not ds:
            ttk.Label(self.page.content,text="Schema unavailable: "+c.schema_errors.get(self.slot,"no options")).pack(anchor="w");return
        values=c.all_values(self.slot)
        frame=ttk.LabelFrame(self.page.content,text=self.group.get(),padding=8);frame.pack(fill="x",padx=5,pady=5)
        for k,x in self.options().items():
            value=values[k];self.baseline[k]=value
            text=x["label"]+(" (Shared)" if k in c.keys else "")
            row=ttk.Frame(frame);row.pack(fill="x",pady=3)
            if x["type"]=="bool":
                unavailable=k=="star_emergency" and not (hasattr(self.s,"srs_slot") and self.s.srs_slot())
                var=tk.BooleanVar(value=False if unavailable else value);ttk.Checkbutton(row,text=text,variable=var,state="disabled" if unavailable else "normal").pack(anchor="w")
            else:
                ttk.Label(row,text=text).pack(side="left")
                var=tk.StringVar(value=str(value))
                if "choices" in x:ttk.Combobox(row,textvariable=var,values=x["choices"],state="readonly",width=14).pack(side="right")
                else:ttk.Entry(row,textvariable=var,width=12).pack(side="right")
                if "min" in x:ttk.Label(frame,text=f'{x["min"]} – {x["max"]} {x["unit"]} | step {x["step"]} | default {x["default"]}').pack(anchor="e")
            if self.developer:ttk.Label(frame,text=x['description']+' | Default: '+str(x['default']),wraplength=620,justify='left').pack(anchor='w',pady=(0,5))
            self.vars[k]=var
    def save(self):
        slot=self.slot;s=self.s
        if s.pending or slot in s.updating:raise ValueError("Wait for handover or update")
        if self.rendered!=self.stamp():self.load();raise ValueError("FC schema changed; reload settings")
        changes={}
        for k,var in self.vars.items():
            value=scalar(self.options()[k],var.get())
            if k=="star_emergency" and value and not s.srs_slot():raise ValueError("Install the compatible SRS module first")
            if value!=self.baseline[k]:changes[k]=value
        result=s.config.edit_slot(slot,changes,running=slot in s.workers)
        self.load();return result
    def refresh(self):
        from AFC2NativeUI import configure_changed,set_changed
        slot=self.slot;s=self.s;c=s.config;running=slot in s.workers
        if slot not in s.updating and self.rendered!=self.stamp():self.load()
        offline=any(x["apply"]=="offline" for x in self.options().values())
        blocked=bool(s.pending or slot in s.updating or (running and offline) or not self.vars)
        configure_changed(self.savebtn,state="disabled" if blocked else "normal")
        message=("Stop only this FC for these settings" if running and offline else "Saved changes wait for safe idle" if running else "Offline configuration — Elite not required")
        if slot in c.schema_errors:message=c.schema_errors[slot]
        elif slot in c.registrations:message+=" | bus schema registered"
        elif running:message+=" | awaiting schema registration"
        if slot in c.local_pending:message+=" | local changes pending"
        if c.quarantined.get(slot):message+=" | incompatible pending values preserved for review"
        if any(k in c.keys for k in self.vars):message+=" | Shared options affect all FCs"
        set_changed(self.status,message)

class DeveloperOptionsWindow:
    """One non-modal settings window, created only when explicitly opened."""
    def __init__(self,root,s,action):
        self.root=root;self.s=s;self.action=action
        self.window=None;self.tabs=None;self.views={}
    def open(self,remote=False):
        if self.window is not None and self.window.winfo_exists():
            if not remote:
                self.window.deiconify();self.window.lift()
            return "Developer Options opened"
        w=tk.Toplevel(self.root)
        w.withdraw()
        w.title("AFC 2.0 | Developer Options")
        w.geometry("680x420");w.minsize(540,320)
        # Expose only this expressly authorized supervisor window to the web
        # mirror. Browser opening never raises a native window over Elite.
        w._afc_supervisor_web_window=True
        w.protocol("WM_DELETE_WINDOW",self.close)
        body=ttk.Frame(w,padding=8);body.pack(fill="both",expand=True)
        ttk.Label(body,text="Developer Options",font=("Segoe UI",13,"bold")).pack(anchor="w")
        ttk.Label(body,text="Advanced settings per flight computer. Shared settings affect all compatible FCs.",wraplength=620).pack(anchor="w",pady=(2,6))
        if hasattr(self.s,"root"):
            legacy=tk.BooleanVar(value=legacy_resolution_enabled(self.s))
            ttk.Checkbutton(body,text="Enable legacy resolution calibration transfer",variable=legacy,command=lambda:self.action(lambda:set_legacy_resolution(self.s,legacy.get()))).pack(anchor="w",pady=4)
        self.tabs=ttk.Notebook(body);self.tabs.pack(fill="both",expand=True)
        from AFC2RecoveryPolicy import SettingsView as RecoveryPolicyView
        recovery_page=ttk.Frame(self.tabs);self.tabs.add(recovery_page,text="Recovery & Abort Handling")
        self.recovery_policy_view=RecoveryPolicyView(recovery_page,self.s,self.action)
        ttk.Button(body,text="Close",command=self.close).pack(anchor="e",pady=(6,0))
        self.window=w;self.views={}
        self.refresh()
        if not remote:
            w.deiconify();w.lift()
        return "Developer Options opened"
    def refresh(self):
        if self.window is None or not self.window.winfo_exists():return
        for slot in list(self.views):
            if slot not in self.s.slot_ids:self.views.pop(slot).page.master.destroy()
        for slot in self.s.slot_ids:
            if slot not in self.views:
                page=ttk.Frame(self.tabs);self.tabs.add(page,text=slot_title(slot))
                self.views[slot]=SlotSettingsView(page,self.s,slot,self.action,developer=True)
        for view in self.views.values():view.refresh()
        if hasattr(self,"recovery_policy_view"):self.recovery_policy_view.refresh()
    def close(self):
        w=self.window;self.window=None;self.tabs=None;self.views={}
        if w is not None and w.winfo_exists():w.destroy()


class SlotUpdatesView:
    def __init__(self,parent,s,slot,action,root):
        import queue
        self.s=s;self.slot=slot;self.action=action;self.root=root
        self.results=queue.Queue();self.busy=False;self.available=None
        frame=ttk.LabelFrame(parent,text=(s.slot_label(slot) if hasattr(s,"slot_label") else slot_title(slot))+" independent updates",padding=8);frame.pack(fill="x",padx=8,pady=8)
        self.installed=tk.StringVar();self.status=tk.StringVar(value="Check for updates")
        ttk.Label(frame,textvariable=self.installed).pack(anchor="w")
        ttk.Label(frame,textvariable=self.status,wraplength=620).pack(anchor="w",pady=5)
        ttk.Label(frame,text="Für das Update nur dieses Modul beenden. Die anderen Module bleiben in Betrieb.",wraplength=620).pack(anchor="w")
        row=ttk.Frame(frame);row.pack(fill="x",pady=5)
        self.checkbtn=ttk.Button(row,text="Updates suchen",command=lambda:action(self.check));self.checkbtn.pack(side="left",padx=2)
        self.installbtn=ttk.Button(row,text="Update installieren",command=lambda:action(self.install));self.installbtn.pack(side="left",padx=2)
        self.localbtn=ttk.Button(row,text="Local ZIP",command=lambda:action(self.local));self.localbtn.pack(side="left",padx=2);self.localbtn._afc_web_local_only=True
        self.rollbackbtn=ttk.Button(frame,text="Vorige Modulversion wiederherstellen",command=lambda:action(self.rollback));self.rollbackbtn.pack(anchor="w",pady=4)
        self.refresh()
    def run(self,kind,fn,reserve=False):
        import threading
        if self.busy or getattr(self.s,"whole_update",False):raise ValueError("AFC update operation already running")
        if reserve:self.s.reserve_slot(self.slot)
        self.busy=True;self.status.set("Working…")
        def task():
            try:self.results.put((kind,fn(),None,reserve))
            except Exception as exc:self.results.put((kind,None,str(exc),reserve))
        try:threading.Thread(target=task,daemon=True,name=slot_title(self.slot)+"-update").start()
        except BaseException:
            self.busy=False
            if reserve:self.s.updating.discard(self.slot)
            raise
        return slot_title(self.slot)+" "+kind+" requested"
    def check(self):
        from AFC2Packages import check_module
        from AFCAlphaSupervisor import VERSION
        self.available=None
        return self.run("check",lambda:check_module(self.s.root,self.slot if self.slot in ("SRS","VSS") else "FC",VERSION))
    def install(self):
        from AFC2Packages import fetch
        tag=self.available
        if not tag:raise ValueError("Check for a newer release first")
        return self.run("install",lambda:self.s.slot_update(self.slot,fetch(self.s.root,tag),tag),True)
    def local(self):
        from tkinter import filedialog
        path=filedialog.askopenfilename(parent=self.root,title="Verified "+slot_title(self.slot)+" ZIP",filetypes=[("ZIP","*.zip")])
        if path:return self.run("install",lambda:self.s.slot_update(self.slot,path),True)
        return "Cancelled"
    def rollback(self):
        return self.run("restore",lambda:self.s.slot_rollback(self.slot),True)
    def refresh(self):
        import queue
        from EDAPUpdater import version
        from AFC2NativeUI import configure_changed,set_changed
        s=self.s;slot=self.slot
        try:kind,value,error,reserved=self.results.get_nowait()
        except queue.Empty:pass
        else:
            self.busy=False
            if reserved:s.updating.discard(slot);s._versions.pop(slot,None);s._slot_releases.pop(slot,None)
            if error:self.status.set(error)
            elif kind=="check":
                old=s.version(slot)
                self.available=value if old and version(value["version"])>version(old) else None
                self.status.set("Verfügbar · "+value["version"]+" · "+value["changes"] if self.available else "Aktuell")
            else:self.available=None;self.status.set("Completed: "+str(value))
        label=slot_title(slot)+" · "+str(s.version(slot) or "--")
        if s.slot_release(slot):label+=" · "+str(s.slot_release(slot))
        set_changed(self.installed,label)
        state=s.path(slot)/".afc-updates";interrupted=(state/"pending.json").exists()
        reserved=self.busy or getattr(s,"whole_update",False)
        offline=slot not in s.workers and slot not in s.updating and not s.pending and not reserved
        from AFC2Registry import NAV_TYPE
        try:is_nav=s.module(slot)["type"]==NAV_TYPE
        except Exception:is_nav=False
        configure_changed(self.checkbtn,state="disabled" if reserved or (not is_nav and slot not in ("SRS","VSS")) else "normal")
        configure_changed(self.installbtn,state="normal" if offline and self.available and not interrupted else "disabled")
        configure_changed(self.localbtn,state="normal" if offline and not interrupted else "disabled")
        configure_changed(self.rollbackbtn,state="normal" if offline and (interrupted or (state/"previous.json").exists()) else "disabled")


# Calibration is deliberately independent of shared settings and handover.
# Only named visual calibration files / keys and matching ship-profile curves
# are copied. Legacy timestamps are file timestamps, not invented measurements.
def ordered_log(sources,newest=True):
    entries=[]
    import re
    for source in sources:
        current=[]
        for line in source.splitlines():
            if re.match(r"^\d{4}-\d\d-\d\d \d\d:\d\d:\d\d",line):
                if current:entries.append("\n".join(current))
                current=[line]
            elif current:current.append(line)
        if current:entries.append("\n".join(current))
    return "\n".join(sorted(dict.fromkeys(entries),key=lambda x:x[:19],reverse=newest))

def legacy_resolution_enabled(s):
    from EDAPProgramSettings import load_json
    return bool(hasattr(s,"root") and load_json(s.root/"afc2-display-settings.json").get("legacy_resolution_transfer") is True)

def set_legacy_resolution(s,value):
    from EDAPProgramSettings import load_json,save_json
    path=s.root/"afc2-display-settings.json"
    data=load_json(path);data["legacy_resolution_transfer"]=bool(value);save_json(path,data)

NAV_CALIBRATION={
    "regions":("Screen regions & OCR (including compass)","ocr_calibration.json","regions"),
    "resolution":("Resolution / template scales","resolution.json","resolution"),
    "target":("Target marker scale","AP.json","scale"),
    "steering":("Steering curves (matching ship profiles)","ship_configs.json","steering")
}
def calibration_contract(module):
    from AFC2Registry import NAV_TYPE
    import re
    if module.get("type")==NAV_TYPE:return "afc.navigation.calibration.v1",NAV_CALIBRATION
    # Future independent modules can advertise dedicated calibration JSON
    # files. Never permit a manifest to name unrelated config or outside paths.
    spec=module.get("calibration")
    if not isinstance(spec,dict):return "",{}
    contract=spec.get("contract");groups=spec.get("groups")
    if not isinstance(contract,str) or not re.fullmatch(r"[a-zA-Z0-9_.-]{1,80}",contract) or not isinstance(groups,list) or len(groups)>32:raise ValueError("Invalid calibration contract")
    out={}
    for x in groups:
        if not isinstance(x,dict):raise ValueError("Invalid calibration group")
        key=x.get("id");label=x.get("label");name=x.get("file")
        if not isinstance(key,str) or not re.fullmatch(r"[a-zA-Z0-9_.-]{1,64}",key) or key in out or not isinstance(label,str) or not 1<=len(label)<=100 or not isinstance(name,str) or not re.fullmatch(r"calibration_[a-zA-Z0-9_-]+\.json",name):raise ValueError("Invalid calibration group")
        out[key]=(label,name,"json")
    if len({x[1] for x in out.values()})!=len(out):raise ValueError("Duplicate calibration file")
    return contract,out

def calibration_path(root,name):
    from pathlib import Path
    root=Path(root).resolve();p=root/"configs"/name
    if p.parent.is_symlink() or p.is_symlink() or p.resolve().parent!=root/"configs":raise ValueError("Unsafe calibration path")
    return p

def calibration_json(path):
    import json
    if path.stat().st_size>8*1024*1024:raise ValueError("Calibration file too large")
    v=json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(v,dict):raise ValueError("Invalid calibration data")
    return v

def calibration_data(raw,kind):
    import math,re
    def number(x):return type(x) in (int,float) and math.isfinite(x)
    if kind=="json":return raw
    if kind=="regions":
        if not raw:raise ValueError("Empty region calibration")
        for key,row in raw.items():
            if not isinstance(row,dict):raise ValueError("Invalid region: "+key)
            rect=row.get("rect")
            if rect is not None and (not isinstance(rect,list) or len(rect)!=4 or not all(number(v) and 0<=v<=1 for v in rect) or rect[0]>rect[2] or rect[1]>rect[3]):raise ValueError("Invalid region bounds: "+key)
        if "Screen_Regions.full_panel" not in raw:raise ValueError("Missing cockpit region")
        return raw
    if kind=="resolution":
        if not raw:raise ValueError("Empty resolution calibration")
        for key,v in raw.items():
            if not re.fullmatch(r"\d+x\d+|Calibrated",key) or not isinstance(v,list) or len(v)!=2 or not all(number(x) and (0<x<=10 or key=="Calibrated" and x==-1) for x in v):raise ValueError("Invalid resolution scale: "+key)
        return raw
    if kind=="scale":
        import math
        x=raw.get("ScreenScale")
        if type(x) not in (int,float) or not math.isfinite(x) or not 0<x<=10:raise ValueError("Invalid target scale")
        return {"ScreenScale":x}
    if kind=="steering":
        out={}
        for ship,profiles in raw.get("Ship_Configs",{}).items():
            if not isinstance(profiles,dict):continue
            for profile,cfg in profiles.items():
                if profile not in ("Speed0","Speed50","Speed100","SCSpeed0","SCSpeed50","SCSpeed100") or not isinstance(cfg,dict):continue
                curves={k:cfg[k] for k in ("PitchRate","YawRate","RollRate") if k in cfg}
                if curves:out.setdefault(ship,{})[profile]=curves
        if not out:raise ValueError("No saved steering curves")
        validate_curves(out)
        return out
    raise ValueError("Unknown calibration type")

def validate_curves(data):
    import math
    if not isinstance(data,dict) or not data:raise ValueError("Empty steering calibration")
    for ship,profiles in data.items():
        if not isinstance(profiles,dict):raise ValueError("Invalid ship profile")
        for profile,curves in profiles.items():
            if profile not in ("Speed0","Speed50","Speed100","SCSpeed0","SCSpeed50","SCSpeed100") or not isinstance(curves,dict) or not curves or not set(curves)<= {"PitchRate","YawRate","RollRate"}:raise ValueError("Invalid steering profile")
            for curve in curves.values():
                if not isinstance(curve,dict) or not curve:raise ValueError("Invalid steering curve")
                for angle,rate in curve.items():
                    if not math.isfinite(float(angle)) or float(angle)<0 or type(rate) not in (int,float) or not math.isfinite(rate) or rate<=0:raise ValueError("Invalid steering curve point")

def calibration_hash(data):
    import hashlib,json
    return hashlib.sha256(json.dumps(data,sort_keys=True,separators=(",",":"),allow_nan=False).encode()).hexdigest()

def calibration_record(root,key,desc):
    from EDAPProgramSettings import load_json
    p=calibration_path(root,desc[1])
    if not p.is_file():return None
    data=calibration_data(calibration_json(p),desc[2]);digest=calibration_hash(data)
    meta=load_json(calibration_path(root,"afc2-calibration-meta.json")).get(key,{})
    # File mtime is a fallback, not proof of when a specific key was calibrated.
    if not isinstance(meta,dict) or meta.get("hash")!=digest:meta={"calibrated_at":p.stat().st_mtime,"source":"Local file timestamp","transferred_at":None,"estimated":True}
    return {"data":data,"hash":digest,"calibrated_at":meta.get("calibrated_at"),"source":meta.get("source","Unknown"),"transferred_at":meta.get("transferred_at"),"estimated":bool(meta.get("estimated",True))}

def calibration_package(s,slot,keys):
    if slot in s.workers or slot in s.updating or s.pending:raise ValueError("Stop source FC and finish handover/update first")
    if hasattr(s,"require_no_unmanaged"):s.require_no_unmanaged()
    module=s.module(slot);contract,groups=calibration_contract(module)
    if not keys or not set(keys)<=set(groups):raise ValueError("Choose supported calibration groups")
    if module.get("type")=="afc.navigation" and "resolution" in keys and not legacy_resolution_enabled(s):raise ValueError("Enable legacy resolution transfer in Developer Options first")
    records={}
    for key in keys:
        record=calibration_record(s.path(slot),key,groups[key])
        if record is None:raise ValueError("No saved calibration: "+groups[key][0])
        records[key]={"file":groups[key][1],"kind":groups[key][2],**record}
    return {"format":1,"type":module["type"],"contract":contract,"source_slot":slot,"groups":records}

def apply_calibration(s,target,package,keys=None):
    import time,uuid,copy,math
    from EDAPProgramSettings import save_json,load_json
    if target in s.workers or target in s.updating or s.pending:raise ValueError("Stop destination FC and finish handover/update first")
    if hasattr(s,"require_no_unmanaged"):s.require_no_unmanaged()
    if not isinstance(package,dict) or package.get("format")!=1:raise ValueError("Unsupported calibration package")
    module=s.module(target);contract,groups=calibration_contract(module)
    if not contract or package.get("type")!=module["type"] or package.get("contract")!=contract:raise ValueError("Incompatible module calibration contract")
    entries=package.get("groups")
    if not isinstance(entries,dict):raise ValueError("Invalid calibration package")
    keys=list(entries) if keys is None else list(keys)
    if not keys or len(keys)!=len(set(keys)) or not set(keys)<=set(groups)&set(entries):raise ValueError("Choose compatible calibration groups")
    if module.get("type")=="afc.navigation" and "resolution" in keys and not legacy_resolution_enabled(s):raise ValueError("Enable legacy resolution transfer in Developer Options first")
    root=s.path(target);changes=[];metadata_path=calibration_path(root,"afc2-calibration-meta.json");meta=load_json(metadata_path)
    for key in keys:
        label,name,kind=groups[key];entry=entries[key]
        if not isinstance(entry,dict):raise ValueError("Invalid calibration group: "+label)
        data=entry.get("data")
        if entry.get("file")!=name or entry.get("kind")!=kind or not isinstance(data,dict) or entry.get("hash")!=calibration_hash(data):raise ValueError("Invalid calibration group: "+label)
        p=calibration_path(root,name);old=calibration_json(p) if p.is_file() else {}
        new=copy.deepcopy(old)
        if kind in ("json","regions","resolution"):new=calibration_data(data,kind)
        elif kind=="scale":
            if not p.is_file():raise ValueError("Initialize destination FC once before transferring its target scale")
            new.update(calibration_data(data,kind))
        elif kind=="steering":
            validate_curves(data)
            count=0
            for ship,profiles in data.items():
                for profile,curves in profiles.items():
                    cfg=new.get("Ship_Configs",{}).get(ship,{}).get(profile)
                    if isinstance(cfg,dict) and profile in ("Speed0","Speed50","Speed100","SCSpeed0","SCSpeed50","SCSpeed100"):
                        for k,v in curves.items():
                            if k in ("PitchRate","YawRate","RollRate"):
                                cfg[k]=v;count+=1
            if not count:raise ValueError("No matching ship/profile curves in destination; calibrate that ship first")
        result=calibration_data(new,kind)
        when=entry.get("calibrated_at")
        if type(when) not in (int,float) or not math.isfinite(when) or when<0 or when>time.time()+86400:when=None
        mixed=kind=="steering" and calibration_hash(result)!=calibration_hash(data)
        meta[key]={"hash":calibration_hash(result),"calibrated_at":None if mixed else when,"transferred_at":time.time(),"source":"FC-"+str(package.get("source_slot","?"))[:40]+(" (matching profiles only)" if mixed else ""),"estimated":bool(entry.get("estimated",True)) or mixed}
        changes.append((p,new))
    # Backup the exact old bytes before any write, even for partial key transfers.
    backup=root/"calibration-backups"/(time.strftime("%Y%m%d-%H%M%S")+"-"+uuid.uuid4().hex[:8])
    if backup.parent.is_symlink():raise ValueError("Unsafe calibration backup path")
    backup.mkdir(parents=True,exist_ok=False)
    changes.append((metadata_path,meta))
    old_bytes={}
    for p,_ in changes:
        old_bytes[p]=p.read_bytes() if p.exists() else None
        if old_bytes[p] is not None:(backup/p.name).write_bytes(old_bytes[p])
    save_json(backup/"manifest.json",{"files":{p.name:old_bytes[p] is not None for p,_ in changes},"source":package.get("source_slot"),"groups":keys})
    try:
        for p,new in changes:save_json(p,new)
    except BaseException:
        import os
        for p,old in old_bytes.items():
            if old is None:p.unlink(missing_ok=True)
            else:
                tmp=p.with_name(p.name+"."+uuid.uuid4().hex+".restore")
                tmp.write_bytes(old);os.replace(tmp,p)
        raise
    s.log("Calibration transfer to FC-"+target+" | "+", ".join(keys)+" | backup "+backup.name)
    return "Transferred "+str(len(keys))+" calibration groups to FC-"+target+"; backup "+backup.name

class CalibrationView:
    def __init__(self,parent,s,slot,action,root,live=None):
        self.s=s;self.slot=slot;self.action=action;self.root=root;self.signature=None;self.vars={}
        if live:ttk.Button(parent,text="Open live FC calibration controls",command=live).pack(anchor="w",pady=4)
        ttk.Label(parent,text=slot_title(slot)+" · Calibration Management",font=("Segoe UI",12,"bold")).pack(anchor="w",pady=6)
        ttk.Label(parent,text="Independent calibration. Stop both FCs for transfer. Check HUD, resolution and ship compatibility before flight.",wraplength=450).pack(anchor="w")
        self.table=ttk.Frame(parent);self.table.pack(fill="x",pady=4)
        self.destination=tk.StringVar();row=ttk.Frame(parent);row.pack(fill="x",pady=4)
        ttk.Label(row,text="Destination FC").pack(side="left")
        self.combo=ttk.Combobox(row,textvariable=self.destination,state="readonly",width=9);self.combo.pack(side="left",padx=4)
        self.combo.bind("<<ComboboxSelected>>",lambda _:self.refresh())
        self.transfer=ttk.Button(parent,text="Copy selected groups from FC-"+slot,command=lambda:action(self.copy));self.transfer.pack(anchor="w",pady=4)
        self.transfer._afc_web_confirm=True
        row=ttk.Frame(parent);row.pack(fill="x",pady=4)
        self.export=ttk.Button(row,text="Export selected…",command=lambda:action(self.export_file));self.export.pack(side="left");self.export._afc_web_local_only=True
        self.importbtn=ttk.Button(row,text="Import package…",command=lambda:action(self.import_file));self.importbtn.pack(side="left",padx=4);self.importbtn._afc_web_local_only=True
        ttk.Button(parent,text="Refresh dates",command=lambda:self.refresh(True)).pack(anchor="w")
        self.refresh()
    def selected(self):
        return [k for k,v in self.vars.items() if v.get() and (k!="resolution" or self.legacy_allowed())]
    def legacy_allowed(self):
        return self.s.module(self.slot).get("type")!="afc.navigation" or legacy_resolution_enabled(self.s)
    def refresh(self,force=False):
        from datetime import datetime
        from AFC2NativeUI import configure_changed
        s=self.s;slot=self.slot
        try:contract,groups=calibration_contract(s.module(slot))
        except Exception:contract,groups="",{}
        sources=[]
        for x in s.slot_ids:
            if x==slot:continue
            try:
                c,g=calibration_contract(s.module(x))
                if contract and c==contract and s.module(x)["type"]==s.module(slot)["type"] and any(groups[k][1:]==g[k][1:] for k in groups.keys()&g.keys()):sources.append(x)
            except Exception:pass
        configure_changed(self.combo,values=sources)
        if self.destination.get() not in sources:self.destination.set(sources[0] if sources else "")
        src=self.destination.get()
        def info(x,k,d):
            if not x:return None
            try:
                r=calibration_record(s.path(x),k,d)
                return {a:b for a,b in r.items() if a!="data"} if r else None
            except Exception:return None
        # Avoid hashing calibration files on every supervisor tick.
        import time
        if not force and getattr(self,"_refreshed",0)+2>time.monotonic() and getattr(self,"_last_source",None)==src:
            records=getattr(self,"_records",{})
        else:
            self._refreshed=time.monotonic();self._last_source=src
            try:sg=calibration_contract(s.module(src))[1] if src else {}
            except Exception:sg={}
            records={k:(info(slot,k,d),info(src,k,d) if k in sg and sg[k][1:]==d[1:] else None) for k,d in groups.items()}
            self._records=records
        def date(r):
            if not r:return "No saved data"
            stamp=r.get("calibrated_at");value=datetime.fromtimestamp(stamp).strftime("%d.%m.%Y %H:%M:%S") if stamp else "Unknown / mixed"
            value+=(" (file date)" if r.get("estimated") else "")
            if r.get("transferred_at"):value+=" | "+str(r.get("source"))+" → "+datetime.fromtimestamp(r["transferred_at"]).strftime("%d.%m.%Y %H:%M:%S")
            return value
        legacy=self.legacy_allowed() if groups else False
        signature=(src,tuple(groups.items()),str(records),legacy)
        if signature!=self.signature:
            previous={k:v.get() for k,v in self.vars.items()}
            self.signature=signature;self.vars={}
            for child in self.table.winfo_children():child.destroy()
            if not groups:ttk.Label(self.table,text="Module has no calibration transfer contract.").pack(anchor="w")
            for k,d in groups.items():
                own,other=records.get(k,(None,None));allowed=k!="resolution" or legacy
                var=tk.BooleanVar(value=previous.get(k,False) if allowed else False);self.vars[k]=var
                frame=ttk.LabelFrame(self.table,text=d[0],padding=4);frame.pack(fill="x",pady=2)
                ttk.Checkbutton(frame,text="Select",variable=var,state="normal" if allowed else "disabled").pack(anchor="w")
                if k=="resolution" and s.module(slot).get("type")=="afc.navigation":
                    hint=ttk.Label(frame,text="ⓘ No longer used for active navigation template scaling; retained for compatibility.",wraplength=440);hint.pack(anchor="w");hint._afc_web_tooltip="Enable in Developer Options to transfer legacy data"
                ttk.Label(frame,text="Source FC-"+slot+": "+date(own),wraplength=440).pack(anchor="w")
                if src:ttk.Label(frame,text="Destination FC-"+src+": "+date(other),wraplength=440).pack(anchor="w")
        offline=slot not in s.workers and slot not in s.updating and not s.pending
        configure_changed(self.transfer,text="Copy FC-"+slot+" → FC-"+(src or "—"),state="normal" if offline and src and src not in s.workers and src not in s.updating else "disabled")
        configure_changed(self.export,state="normal" if offline and groups else "disabled")
        configure_changed(self.importbtn,state="normal" if offline and groups else "disabled")
    def copy(self):
        from tkinter import messagebox
        target=self.destination.get();keys=self.selected()
        if target==self.slot or not target:raise ValueError("Choose a different destination FC")
        package=calibration_package(self.s,self.slot,keys)
        # Web confirmation is enforced by Desktop.execute; do not open a
        # blocking native dialog when the action originated remotely.
        if not getattr(self.root,"_afc_calibration_remote",False):
            if not messagebox.askyesno("Calibration transfer","Overwrite selected compatible calibration in FC-"+target+" from FC-"+self.slot+"? Existing data will be backed up. Verify HUD and ship compatibility.",parent=self.root):return "Cancelled"
        result=apply_calibration(self.s,target,package);self.refresh(True);return result
    def export_file(self):
        from tkinter import filedialog
        from EDAPProgramSettings import save_json
        p=calibration_package(self.s,self.slot,self.selected())
        dest=filedialog.asksaveasfilename(parent=self.root,defaultextension=".json",filetypes=[("Calibration package","*.json")],initialfile=slot_title(self.slot)+"-calibration.json")
        if not dest:return "Cancelled"
        save_json(dest,p);return "Exported "+dest
    def import_file(self):
        from tkinter import filedialog,messagebox
        from pathlib import Path
        dest=filedialog.askopenfilename(parent=self.root,filetypes=[("Calibration package","*.json")])
        if not dest:return "Cancelled"
        package=calibration_json(Path(dest))
        if not messagebox.askyesno("Calibration import","Import selected calibration groups from this package? Existing data will be backed up. Verify HUD and ship compatibility.",parent=self.root):return "Cancelled"
        result=apply_calibration(self.s,self.slot,package,self.selected());self.refresh(True);return result


# Transfer only schema-declared settings with identical semantics/storage.
# Shared values, pending edits, calibration and learning are never overwritten.
def settings_transfer_guard(s,slot):
    if slot in s.workers or slot in s.updating or s.pending:raise ValueError("Stop both FCs and finish handover/update first")
    if hasattr(s,"require_no_unmanaged"):s.require_no_unmanaged()
    if s.config.pending_values(slot) or s.config.quarantined.get(slot):raise ValueError("Resolve pending configuration changes first")
    if not s.config.desc(slot):raise ValueError("FC settings schema unavailable")

def settings_package(s,slot,groups):
    from AFC2Config import signature,file_values,config_file
    settings_transfer_guard(s,slot)
    c=s.config;ds=c.desc(slot)
    chosen={k:x for k,x in ds.items() if x["group"] in groups and k not in c.keys}
    if not chosen:raise ValueError("Select independent settings groups")
    values=file_values(s.path(slot),chosen)
    dates={k:config_file(s.path(slot),x["file"]).stat().st_mtime if config_file(s.path(slot),x["file"]).exists() else None for k,x in chosen.items()}
    return {"format":1,"kind":"afc-settings","type":s.module(slot)["type"],"source_slot":slot,
            "options":{k:{"value":v,"signature":signature(chosen[k]),"group":chosen[k]["group"],"file_date":dates[k]} for k,v in values.items()}}

def apply_settings_package(s,target,package,groups=None):
    from AFC2Config import signature,scalar,write_values,config_file
    from EDAPProgramSettings import save_json
    import time,uuid,os
    settings_transfer_guard(s,target)
    if not isinstance(package,dict) or package.get("format")!=1 or package.get("kind")!="afc-settings" or package.get("type")!=s.module(target)["type"]:raise ValueError("Incompatible settings package")
    c=s.config;ds=c.desc(target);entries=package.get("options")
    if not isinstance(entries,dict):raise ValueError("Invalid settings package")
    changes={}
    for k,row in entries.items():
        if not isinstance(row,dict):raise ValueError("Invalid option record")
        if groups is not None and row.get("group") not in groups:continue
        if k not in ds or k in c.keys or row.get("signature")!=signature(ds[k]) or row.get("group")!=ds[k]["group"]:continue
        changes[k]=scalar(ds[k],row.get("value"))
    if not changes:raise ValueError("No compatible independent settings selected")
    root=s.path(target)
    files={config_file(root,ds[k]["file"]) for k in changes}
    backup=root/"settings-backups"/(time.strftime("%Y%m%d-%H%M%S")+"-"+uuid.uuid4().hex[:8])
    if backup.parent.is_symlink():raise ValueError("Unsafe settings backup path")
    backup.mkdir(parents=True,exist_ok=False)
    old={p:p.read_bytes() if p.exists() else None for p in files}
    for path,data in old.items():
        if data is not None:(backup/path.name).write_bytes(data)
    save_json(backup/"manifest.json",{"source":package.get("source_slot"),"target":target,"transferred_at":time.time(),"options":{k:entries[k] for k in changes},"files":{p.name:v is not None for p,v in old.items()}})
    try:write_values(root,ds,changes)
    except BaseException:
        for path,data in old.items():
            if data is None:path.unlink(missing_ok=True)
            else:
                tmp=path.with_name(path.name+"."+uuid.uuid4().hex+".restore")
                tmp.write_bytes(data);os.replace(tmp,path)
        raise
    s.log("Settings transfer to FC-"+target+" | "+str(len(changes))+" options | backup "+backup.name)
    return "Transferred "+str(len(changes))+" independent options to FC-"+target+"; backup "+backup.name

class SettingsTransferView:
    def __init__(self,parent,s,slot,action,root):
        self.s=s;self.slot=slot;self.action=action;self.root=root;self.vars={};self.signature=None
        ttk.Label(parent,text=slot_title(slot)+" · Settings Transfer",font=("Segoe UI",12,"bold")).pack(anchor="w",pady=6)
        ttk.Label(parent,text="Current FC is the source. Only compatible independent schema settings are copied. Shared settings, learning and calibration are excluded. Both FCs must be stopped.",wraplength=500).pack(anchor="w")
        self.target=tk.StringVar()
        row=ttk.Frame(parent);row.pack(fill="x",pady=4)
        ttk.Label(row,text="Destination FC").pack(side="left")
        self.combo=ttk.Combobox(row,textvariable=self.target,state="readonly",width=10);self.combo.pack(side="left",padx=4)
        self.combo.bind("<<ComboboxSelected>>",lambda _:self.refresh(True))
        self.table=ttk.Frame(parent);self.table.pack(fill="x")
        row=ttk.Frame(parent);row.pack(fill="x")
        ttk.Button(row,text="Select all",command=lambda:[v.set(True) for v in self.vars.values()]).pack(side="left")
        ttk.Button(row,text="Clear",command=lambda:[v.set(False) for v in self.vars.values()]).pack(side="left",padx=4)
        self.transfer=ttk.Button(parent,text="Copy settings",command=lambda:action(self.copy));self.transfer.pack(anchor="w",pady=4);self.transfer._afc_web_confirm=True
        row=ttk.Frame(parent);row.pack(fill="x")
        self.export=ttk.Button(row,text="Export selected…",command=lambda:action(self.export_file));self.export.pack(side="left");self.export._afc_web_local_only=True
        self.importbtn=ttk.Button(row,text="Import selected…",command=lambda:action(self.import_file));self.importbtn.pack(side="left",padx=4);self.importbtn._afc_web_local_only=True
        self.refresh(True)
    def selected(self):return [g for g,v in self.vars.items() if v.get()]
    def refresh(self,force=False):
        from AFC2NativeUI import configure_changed
        from AFC2Config import signature,config_file
        from datetime import datetime
        s=self.s;c=s.config;slot=self.slot
        ds=c.desc(slot);targets=[]
        for x in s.slot_ids:
            if x==slot:continue
            try:
                if s.module(x)["type"]==s.module(slot)["type"] and any(k not in c.keys and k in c.desc(x) and signature(v)==signature(c.desc(x)[k]) for k,v in ds.items()):targets.append(x)
            except Exception:pass
        configure_changed(self.combo,values=targets)
        if self.target.get() not in targets:self.target.set(targets[0] if targets else "")
        target=self.target.get();other=c.desc(target) if target else {}
        rows={}
        for k,d in ds.items():
            if k not in c.keys:rows.setdefault(d["group"],[]).append(k)
        def date(x,keys):
            stamps=[]
            for k in keys:
                if k not in c.desc(x):continue
                try:stamps.append(config_file(s.path(x),c.desc(x)[k]["file"]).stat().st_mtime)
                except OSError:pass
            return datetime.fromtimestamp(max(stamps)).strftime("%d.%m.%Y %H:%M:%S") if stamps else "Defaults / no file"
        info=[(g,len(ks),sum(k in other and signature(ds[k])==signature(other[k]) for k in ks),date(slot,ks),date(target,ks) if target else "—") for g,ks in rows.items()]
        stamp=(target,tuple(info))
        if force or stamp!=self.signature:
            previous={k:v.get() for k,v in self.vars.items()};self.signature=stamp;self.vars={}
            for w in self.table.winfo_children():w.destroy()
            for g,count,matched,a,b in info:
                var=tk.BooleanVar(value=previous.get(g,False));self.vars[g]=var
                ttk.Checkbutton(self.table,text=g+" ("+str(matched)+"/"+str(count)+" compatible)",variable=var).pack(anchor="w")
                ttk.Label(self.table,text=slot_title(slot)+" file date: "+a+" | "+("FC-"+target if target else "Destination")+": "+b,wraplength=500).pack(anchor="w",pady=(0,4))
        offline=slot not in s.workers and slot not in s.updating and not s.pending
        configure_changed(self.transfer,text="Copy FC-"+slot+" → FC-"+(target or "—"),state="normal" if offline and target and target not in s.workers and target not in s.updating else "disabled")
        for b in (self.export,self.importbtn):configure_changed(b,state="normal" if offline and rows else "disabled")
    def copy(self):
        from tkinter import messagebox
        target=self.target.get()
        if not target or target==self.slot:raise ValueError("Choose a different destination")
        package=settings_package(self.s,self.slot,self.selected())
        if not getattr(self.root,"_afc_calibration_remote",False) and not messagebox.askyesno("Settings transfer","Copy independent settings from FC-"+self.slot+" to FC-"+target+"? Destination files will be backed up.",parent=self.root):return "Cancelled"
        result=apply_settings_package(self.s,target,package);self.refresh(True);return result
    def export_file(self):
        from tkinter import filedialog
        from EDAPProgramSettings import save_json
        package=settings_package(self.s,self.slot,self.selected())
        path=filedialog.asksaveasfilename(parent=self.root,defaultextension=".json",initialfile=slot_title(self.slot)+"-settings.json")
        if not path:return "Cancelled"
        save_json(path,package);return "Exported "+path
    def import_file(self):
        from tkinter import filedialog,messagebox
        from pathlib import Path
        path=filedialog.askopenfilename(parent=self.root,filetypes=[("Settings package","*.json")])
        if not path:return "Cancelled"
        if not self.selected():raise ValueError("Choose settings groups to import")
        if not messagebox.askyesno("Settings import","Import compatible independent settings into FC-"+self.slot+"? Existing files will be backed up.",parent=self.root):return "Cancelled"
        result=apply_settings_package(self.s,self.slot,calibration_json(Path(path)),self.selected());self.refresh(True);return result
