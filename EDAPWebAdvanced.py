"""Authenticated, demand-driven advanced web controls. All Tk work stays on GUI thread."""
import math
import time
import secrets
import queue
from pathlib import Path

# Desktop labels, accepted bounds; no arbitrary config keys, paths or callbacks.
FIELDS={
"ship":{"SunPitchUp+Time":(0,30,float)},
"autopilot":{"Sun Bright Threshold":(0,255,int),"Nav Align Tries":(1,100,int),"Jump Tries":(1,100,int),"Docking Retries":(1,100,int),"Wait For AutoDock":(1,1000,int)},
"refuel":{"Refuel Threshold":(0,100,int),"Scoop Timeout":(1,1000,int),"Fuel Threshold Abort":(0,100,int)},
"overlay":{"X Offset":(-10000,10000,int),"Y Offset":(-10000,10000,int),"Font Size":(6,100,int)},
"keys":{"Modifier Key Delay":(0,2,float),"Default Hold Time":(.01,5,float),"Repeat Key Delay":(0,5,float)}}
# Match actual EDAPGui field label.
FIELDS["autopilot"]["Wait For Autodock"]=FIELDS["autopilot"].pop("Wait For AutoDock")
CHECKS=("Enable Randomness","Activate Elite for each key","Automatic logout","Enable Overlay","Enable Voice","ELW Scanner","Enable Auto-tune RPY","AFKCombat AttackAtWill","Debug Overlay","Debug OCR","Debug Images")
PERF={"mode":("Standard","Manual","Adaptive"),"hz":(2.,10.),"preview":(1.,5.),"skip":None,"fallback":None,"failures":(1,5),"jumps":(1,10)}
TABS=("Settings","Live Vision","Calibration","AFC Learning","Statistics","Waypoints","Colonization","TCE","Debug / Test","Updates")

def auth(expected,received):
    return isinstance(received,str) and received.isascii() and len(received)==len(expected) and secrets.compare_digest(expected,received)

def number(value,lo,hi,kind=float):
    if type(value) not in (int,float) or not math.isfinite(value) or not lo<=value<=hi or (kind is int and int(value)!=value):
        raise ValueError("Invalid numeric value")
    return kind(value)

class Advanced:
    def __init__(self,remote):
        self.remote=remote
        self.gui=remote.gui
        self.ap=remote.ap
        self.requests=queue.Queue(maxsize=4)
        self.data={}
    def submit(self,op,payload):
        reply=queue.Queue(maxsize=1)
        self.requests.put_nowait((time.monotonic(),op,payload,reply))
        try:return reply.get(timeout=2.5)
        except queue.Empty:return (503,{"message":"GUI busy; request expired"})
    def poll(self):
        # One bounded operation per remote polling tick.
        try:stamp,op,payload,reply=self.requests.get_nowait()
        except queue.Empty:return
        try:
            if time.monotonic()-stamp>1.5:raise ValueError("Request expired")
            result=self.snapshot(payload) if op=="get" else self.execute(payload)
            reply.put_nowait((200,result))
        except Exception as exc:
            reply.put_nowait((400,{"message":str(exc)[:180]}))
    def snapshot(self,tab):
        if tab not in TABS:raise ValueError("Unknown tab")
        a=self.ap.afc;g=self.gui
        out={"tab":tab,"idle":self.remote.idle()}
        if tab=="Settings":
            out["fields"]=[dict(group=group,label=label,value=w.get(),min=lo,max=hi,integer=kind is int)
                for group,fields in FIELDS.items() for label,(lo,hi,kind) in fields.items()
                if (w:=g.entries.get(group,{}).get(label)) is not None]
            out["checks"]={k:bool(g.checkboxvar[k].get()) for k in CHECKS if k in g.checkboxvar}
        elif tab=="Live Vision":
            out.update(options=dict(a.options),performance=a.performance.snapshot(),performance_config={
                "mode":a.performance.mode,"hz":a.performance.manual_hz,"preview":a.performance.manual_preview,
                "skip":a.performance.manual_skip_ocr,"fallback":a.performance.fallback_enabled,
                "failures":a.performance.fallback_failures,"jumps":a.performance.fallback_jumps},
                recovery=a.auto_recovery.snapshot(),detail=a.detail)
        elif tab in ("Calibration","AFC Learning"):
            # Raw/reference/active curve points; bound payload rather than image rendering.
            curves=a.snapshot()
            out["curves"]={k:{n:v[n] for n in ("raw","active","reference")} for k,v in curves.items()}
            out.update(calibration=a.calibration.snapshot(),star_reference=a.star_reference.snapshot(),
                       ship=self.ap.current_ship_type,profile=self.ap.speed_demand)
        elif tab=="Statistics":
            out["stats"]=a.stats.snapshot()
        elif tab=="Debug / Test":
            out["health"]=dict(getattr(a.health,"report",{}))
            out["logs"]=[str(s)[:1000] for s in g.msgList.get(max(0,g.msgList.size()-60),"end")]
        elif tab=="Updates":
            out["update"]=g.web_update_status()
        else:
            out["notice"]="Complex editors are still available on the desktop; browser parity not yet implemented."
            ship=dict(self.ap.jn.ship)
            out["route"]={k:ship.get(k) for k in ("cur_star_system","target","jumps_remains")}
        return out
    def execute(self,p):
        if not isinstance(p,dict):raise ValueError("Invalid request")
        action=p.get("action");a=self.ap.afc;g=self.gui
        if action=="desktop":
            g.root.deiconify();g.root.lift()
            return {"message":"Desktop shown"}
        if action=="tray":
            if not g.tray.hide():raise ValueError("Tray unavailable")
            return {"message":"Desktop hidden"}
        # All configuration changes and updater operations require a stopped AP.
        if not self.remote.idle():raise ValueError("Stop all assists and calibration first")
        if action=="field":
            group,label=p.get("group"),p.get("label")
            lo,hi,kind=FIELDS[group][label]
            value=number(p.get("value"),lo,hi,kind)
            widget=g.entries[group][label]
            # All numeric entries must parse before calling original GUI handler.
            for name,items in FIELDS.items():
                for key,(_,_,typ) in items.items():
                    if key in g.entries.get(name,{}) and (name,key)!=(group,label):
                        v=typ(g.entries[name][key].get())
                        if not math.isfinite(v):raise ValueError("Invalid desktop entry: "+key)
            widget.delete(0,"end");widget.insert(0,str(value))
            g.entry_update(None);self.ap.update_config()
        elif action=="check":
            key=p.get("key");value=p.get("value")
            if key not in CHECKS or type(value) is not bool:raise ValueError("Invalid checkbox")
            g.checkboxvar[key].set(int(value));g.check_cb(key);self.ap.update_config()
        elif action=="option":
            key=p.get("key");value=p.get("value")
            if key not in a.options:raise ValueError("Unknown AFC option")
            old=a.options[key]
            if type(old) is bool and type(value) is not bool:raise ValueError("Expected boolean")
            if type(old) is not bool and (type(value) not in (int,float) or not math.isfinite(value)):raise ValueError("Expected number")
            a.set_option(key,value)
        elif action=="performance":
            key=p.get("key");value=p.get("value")
            if key not in PERF:raise ValueError("Unknown performance option")
            if key=="mode":
                if value not in PERF[key]:raise ValueError("Unknown mode")
            elif PERF[key] is None:
                if type(value) is not bool:raise ValueError("Expected boolean")
            else:
                value=number(value,*PERF[key],int if key in ("failures","jumps") else float)
            a.performance.configure(**{key:value})
        elif action=="update":
            return {"message":g.web_update_action(p.get("operation"),p.get("confirm") is True)}
        else:raise ValueError("Unknown action")
        return {"message":"Saved"}
