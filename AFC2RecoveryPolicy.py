"""Bounded developer settings for existing recovery paths; no flight input.
One host-wide file, read at worker initialization or terminal Arrival Recovery.
Defaults preserve Alpha 43 behavior. No live changes to an active controller.
"""
import json,logging,math,os
from pathlib import Path
from types import MappingProxyType

FILE="afc2-recovery-policy.json"
# label, original default, minimum, maximum
FIELDS={
    "arrival_wait":("Arrival Recovery wait (s)",120,60,300),
    "arrival_worker_wait":("Arrival: previous controller stop (s)",3,3,30),
    "watchdog_capture_wait":("Watchdog: WGC unavailable (s)",12,12,60),
    "forced_status_wait":("Forced FSD: status unavailable (s)",20,20,120),
    "auto_worker_wait":("Auto Recovery: previous controller stop (s)",8,8,30),
    "srs_guard_retry":("SRS: guard retry (s)",.6,.6,5.),
    "srs_invalid_wait":("SRS: invalid observation (s)",2,2,15),
}
DEFAULTS=MappingProxyType({**{k:v[1] for k,v in FIELDS.items()},"retry_transient_arrival":False})

def root_for_worker():
    session=os.environ.get("AFC_ALPHA_CONTROL_SESSION")
    return Path(session).parent.parent if session else Path.cwd()

def normalize(raw):
    if not isinstance(raw,dict):raise ValueError("Invalid recovery settings")
    if set(raw)-set(DEFAULTS):raise ValueError("Unknown recovery setting")
    out=dict(DEFAULTS)
    for k,(_,default,lo,hi) in FIELDS.items():
        value=raw.get(k,default)
        if type(value) not in (int,float) or not math.isfinite(value) or not lo<=value<=hi:
            raise ValueError(f"{k}: expected {lo}–{hi}")
        if type(default) is int:
            if int(value)!=value:raise ValueError(k+": expected whole seconds")
            value=int(value)
        else:
            if abs(value-round(value,1))>1e-8:raise ValueError(k+": use 0.1s steps")
            value=round(value,1)
        out[k]=value
    retry=raw.get("retry_transient_arrival",False)
    if type(retry) is not bool:raise ValueError("Invalid transient retry option")
    out["retry_transient_arrival"]=retry
    return out

def load(root=None):
    path=Path(root if root is not None else root_for_worker())/FILE
    try:return normalize(json.loads(path.read_text(encoding="utf-8")))
    except FileNotFoundError:return dict(DEFAULTS)
    except (OSError,ValueError,TypeError,OverflowError):
        logging.getLogger(__name__).warning("Invalid recovery policy; using original defaults",exc_info=True)
        return dict(DEFAULTS)

def save(root,raw):
    from EDAPProgramSettings import save_json
    value=normalize(raw)
    save_json(Path(root)/FILE,value)
    return value

class SettingsView:
    def __init__(self,parent,supervisor,action):
        import tkinter as tk
        from tkinter import ttk
        from AFC2NativeUI import ScrollPage
        self.s=supervisor;self.vars={}
        page=ScrollPage(parent);page.pack(fill="both",expand=True)
        body=page.content
        ttk.Label(body,text="Recovery & Abort Handling",font=("Segoe UI",12,"bold")).pack(anchor="w",padx=8,pady=5)
        ttk.Label(body,text="Host-wide for FC-A/B and SRS 0.1.15+. Original defaults. Stop all workers before saving; values apply on the next start. No safety checks can be disabled.",wraplength=570).pack(anchor="w",padx=8,pady=4)
        for k,(label,default,lo,hi) in FIELDS.items():
            row=ttk.Frame(body,padding=5);row.pack(fill="x")
            ttk.Label(row,text=label,wraplength=270).pack(side="left")
            var=tk.StringVar(master=body);self.vars[k]=var
            ttk.Entry(row,textvariable=var,width=7).pack(side="right",padx=4)
            ttk.Label(row,text=f"{lo:g}–{hi:g} | default {default:g}").pack(side="right")
        self.retry=tk.BooleanVar(master=body)
        ttk.Checkbutton(body,text="Arrival Recovery: wait for temporarily missing/unreadable data instead of aborting",variable=self.retry).pack(anchor="w",padx=8,pady=5)
        ttk.Label(body,text="Only during the existing passive arrival wait. Confirmed danger, route/ship changes and manual stops still terminate. No flight commands while evidence is missing.",wraplength=570).pack(anchor="w",padx=8)
        row=ttk.Frame(body,padding=8);row.pack(fill="x")
        ttk.Button(row,text="Reload",command=self.reload).pack(side="left")
        ttk.Button(row,text="Original defaults",command=lambda:self.fill(DEFAULTS)).pack(side="left",padx=4)
        self.savebtn=ttk.Button(row,text="Save settings",command=lambda:action(self.save));self.savebtn.pack(side="right")
        self.status=tk.StringVar(master=body)
        ttk.Label(body,textvariable=self.status,wraplength=570).pack(anchor="w",padx=8)
        self.reload()
    def fill(self,values):
        for k,var in self.vars.items():var.set(str(values[k]))
        self.retry.set(values["retry_transient_arrival"])
    def reload(self):self.fill(load(self.s.root))
    def save(self):
        if self.s.workers or self.s.pending or self.s.updating:raise ValueError("Stop all FCs and SRS before changing recovery settings")
        raw={k:float(v.get().replace(",", ".")) for k,v in self.vars.items()}
        raw["retry_transient_arrival"]=self.retry.get()
        self.fill(save(self.s.root,raw))
        self.status.set("Saved. Applies on next worker start.")
        return "Recovery settings saved"
    def refresh(self):
        blocked=bool(self.s.workers or self.s.pending or self.s.updating)
        self.savebtn.configure(state="disabled" if blocked else "normal")
