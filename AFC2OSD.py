"""Independent, optional, click-through in-game presentation. No flight commands.

All values are supplied by the existing UI packet. No screenshot is requested.
The separate layered window is hidden unless WGC exclusion is verified.
"""
from AFC2Registry import slot_title
import json
import math
import os
import time
from pathlib import Path
from AFC2UiBridge import identity_heading,commander_label

DEFAULTS=dict(enabled=False,classic=False,mission=True,rescue=True,last10=True,
              countdown=True,background=True,font_size=12,opacity=85,x=50,y=90)
RANGES=dict(font_size=(9,24),opacity=(20,100),x=(0,8000),y=(0,8000))
ORANGE="#e99842"; GREEN="#55db91"; PURPLE="#b397ec"; CYAN="#52d5df"
RED="#ef9999"; GRAY="#a3aab3"; BLUE="#387ec4"
KEY="#010203"; BG="#111319"

def preferences(root):
    try:
        raw=json.loads((Path(root)/"afc2-osd.json").read_text(encoding="utf-8"))
        return normalize(raw)
    except (OSError,ValueError,TypeError):
        return dict(DEFAULTS)

def normalize(raw):
    if not isinstance(raw,dict):raise ValueError("Invalid OSD preferences")
    out=dict(DEFAULTS)
    for k,default in DEFAULTS.items():
        value=raw.get(k,default)
        if type(default) is bool:
            if type(value) is not bool:raise ValueError(k+" must be boolean")
        else:
            lo,hi=RANGES[k]
            if type(value) is not int or not lo<=value<=hi:raise ValueError(k+" outside permitted range")
        out[k]=value
    return out

def capture_safe(ap,authority,quiet):
    if not authority or quiet:return False
    try:
        source=ap.scr.capture_source
        lh=getattr(ap.afc.early,"optical_lighthouse",None)
        return bool(source.method=="WGC" and source.session is not None
                    and not getattr(source.session,"closed",False)
                    and not getattr(source.session,"error",False)
                    and not getattr(source,"recovering",False)
                    and not getattr(source,"recovery_failed",False)
                    and getattr(ap.overlay,"afc_capture_excluded",False)
                    and not getattr(ap.overlay,"afc_capture_conflict",False)
                    and not getattr(lh,"capture_fallback",False)
                    and "MSS" not in str(getattr(lh,"capture_backend","")).upper())
    except (AttributeError,RuntimeError):return False

def finite(v):return type(v) in (int,float) and math.isfinite(v)
def duration(v,hours=False):
    if not finite(v):return "--:--:--" if hours else "--:--"
    n=max(0,round(v))
    return f"{n//3600:02d}:{n//60%60:02d}:{n%60:02d}" if hours else f"{n//60:02d}:{n%60:02d}"
def count(v):return str(v) if type(v) is int and v>=0 else "--"

def panel_rows(config,packet,context):
    d=packet["display"]; st=d["stats"]; eta=d["eta"]; details=packet["details"]
    lh=st.get("lighthouse_session",{}); wd=st.get("watchdog_session",{}); ar=st.get("auto_recovery_session",{})
    rows=[]
    def text(line,color=ORANGE):rows.append(("text",str(line),color))
    text(identity_heading(context.get("version","2.0"),context.get("hostname")),GREEN)
    text(commander_label(packet.get("commander")),GRAY)
    if context.get("vss_lines") and not context.get("srs_active"):
        text("VSS  |  FC-"+str(context.get("slot","?"))+" PAUSED",GREEN)
        for line in context["vss_lines"]:
            text(line[:53],CYAN)
        return tuple(rows)
    text(slot_title(context.get("slot","?"))+(" PAUSED" if context.get("srs_active") else " ACTIVE"),GREEN)
    if config["classic"]:
        text("AP MODE: "+str(context.get("mode","--")))
        text("AP STATUS: "+str(context.get("status","--")))
        text("SHIP STATUS: "+str(context.get("ship_status","--")))
        nav=d.get("navigation",{})
        text("SYSTEM: "+str(nav.get("current",context.get("system","--")))+" ["+str(nav.get("star",context.get("star","--")))+"]")
        if context.get("elw") is not None:text("ELW SCANNER: "+str(context["elw"]))
    if config["mission"]:
        total=eta.get("total"); done=eta.get("completed")
        if type(total) is int and total>0 and type(done) is int and 0<=done<=total:
            text(f"JUMPS: {done}/{total}  |  {done/total:.0%}")
            rows.append(("progress",done/total))
        else:
            text("JUMPS: "+count(st.get("session_jumps"))+"  |  LEFT: "+count(eta.get("remaining")))
        text("FLIGHT "+duration(st.get("session_active_seconds"),True)+"  AVG "+duration(st.get("session_average_seconds")))
        prefix="ETA >= " if eta.get("state")=="Current leg overdue" else "ETA "
        text(prefix+duration(eta.get("seconds"),True)+"  |  "+str(d.get("fsd",{}).get("label","--")))
    if config["rescue"]:
        known=lh.get("observed") is True
        partial=known and not lh.get("complete",False)
        early=count(st.get("observed_early_fsd"))
        text("EARLY FSD: "+(">=" if partial else "")+early,GREEN)
        text("WD starts/expired/recovered: "+"/".join(count(wd.get(k)) for k in ("watchdog_starts","watchdog_expired","watchdog_success")),PURPLE)
        if known:
            ok=lh.get("lighthouse_success",0);failed=lh.get("lighthouse_failed",0)
            rate=f"  {ok/(ok+failed):.0%}" if ok+failed and not partial else ""
            text("LH recovered/starts: "+(">=" if partial else "")+str(ok)+"/"+str(lh.get("lighthouse_starts",0))+rate,CYAN)
            text("LH failed/interrupted: "+str(failed)+"/"+str(lh.get("lighthouse_interrupted",0)),CYAN)
        else:text("LH: no measured data",GRAY)
        text("AUTO RECOVERY: "+"/".join(count(ar.get(k)) for k in ("auto_recovery_success","auto_recovery_attempts")),RED)
        arrival=details.get("arrival_recovery")
        if arrival and arrival.get("observed"):
            prefix="" if arrival.get("complete",True) else "≥"
            text("ARRIVAL recovered/starts: "+prefix+count(arrival.get("success"))+"/"+prefix+count(arrival.get("starts")),BLUE)
            text("ARRIVAL failed/interrupted: "+prefix+count(arrival.get("failed"))+"/"+prefix+count(arrival.get("interrupted"))+(" | OFF" if not arrival.get("enabled",True) else ""),BLUE)
    if config["countdown"]:
        arrival=details.get("arrival_recovery") or {}
        if arrival.get("active") is True:
            text("ARRIVAL RECOVERY  "+duration(arrival.get("left")),BLUE)
            text("Waiting for confirmed arrival",GRAY)
        elif lh.get("observed") and lh.get("active") is True:
            text("LIGHTHOUSE ACTIVE  "+duration(lh.get("elapsed")),CYAN)
            text(lh.get("phase",""),CYAN)
        elif details.get("left") is not None:
            text("WATCHDOG  "+duration(details["left"]),PURPLE)
        elif details.get("unlimited"):text("RECOVERY: unlimited",PURPLE)
        else:text(str(details.get("state","Standby"))[:120],GRAY)
        if details.get("recovery_left") is not None:text("RECOVERY  "+duration(details["recovery_left"]),RED)
        a=details.get("auto_recovery",{})
        if a.get("emergency") or a.get("failsafe"):
            text("AUTO RECOVERY: "+str(a.get("state","ACTIVE")),RED)
    if config["last10"]:
        vals=st.get("session_recent_intervals",[])[:10]; recent=st.get("session_recent_records",[])
        if vals:
            bars=[]
            for i,v in enumerate(vals):
                if not finite(v) or v<0:continue
                rec=recent[i] if i<len(recent) else {}
                avg=st.get("session_average_seconds")
                color=GRAY if rec.get("partial") else CYAN if rec.get("lighthouse") is True else PURPLE if rec.get("watchdog") else GREEN if not finite(avg) or v<=avg else "#e56b65" if v>avg*1.2 else ORANGE
                bars.append((v,color,rec.get("refuel_seconds") if rec.get("refuel_attempt") else None))
            if bars:
                rows.append(("bars",tuple(bars),st.get("session_average_seconds")))
                text("LAST 10 JUMPS  |  LH / WD / REFUEL",GRAY)
        else:text("LAST 10 JUMPS: waiting",GRAY)
    if context.get("srs_active") is True:
        text("SRS Module active" if int(time.monotonic()*2)%2==0 else " ","#ff3333")
    return tuple(rows)

def geometry(config,rows,client):
    x,y,width,height=client
    f=config["font_size"]
    w=min(width,max(220,f*29))
    h=12+sum(f+6 if r[0]=="text" else 8 if r[0]=="progress" else max(30,f*3) for r in rows)
    if min(width,height)<=0 or w<180 or h>height:return None
    return (x+min(config["x"],width-w),y+min(config["y"],height-h),w,h)

class OSDSettingsView:
    def __init__(self,parent,root,action):
        import tkinter as tk
        from tkinter import ttk
        from EDAPProgramSettings import save_json
        self.root=Path(root);self.vars={}
        frame=ttk.LabelFrame(parent,text="On-Screen Display (OSD)",padding=8);frame.pack(fill="x",pady=4)
        ttk.Label(frame,text="Optional compact game overlay. Separate from the original EDAP text and FSD ring; no additional image capture. Hidden unless WGC capture exclusion is verified.",wraplength=620).pack(anchor="w",pady=4)
        labels=dict(enabled="Enable extended OSD",classic="Classic EDAP status (optional)",mission="Mission statistics and route progress",rescue="Rescue statistics",last10="Last 10 jumps",countdown="Active rescue countdown / state",background="Show dark background")
        for key,label in labels.items():
            var=tk.BooleanVar(master=frame);self.vars[key]=var
            ttk.Checkbutton(frame,text=label,variable=var).pack(anchor="w",pady=2)
        for key,label in (("x","X offset (game client px)"),("y","Y offset (game client px)"),("font_size","Font size (px)"),("opacity","Opacity (%)")):
            row=ttk.Frame(frame);row.pack(fill="x",pady=2)
            ttk.Label(row,text=label).pack(side="left")
            var=tk.StringVar(master=frame);self.vars[key]=var
            ttk.Entry(row,textvariable=var,width=9).pack(side="right")
        self.status=tk.StringVar(master=frame)
        ttk.Label(frame,textvariable=self.status,wraplength=620).pack(anchor="w",pady=4)
        def reload():
            for k,v in preferences(self.root).items():self.vars[k].set(v)
            self.status.set("Saved local OSD preferences loaded.")
        def save():
            data=normalize({k:v.get() if type(DEFAULTS[k]) is bool else int(v.get()) for k,v in self.vars.items()})
            save_json(self.root/"afc2-osd.json",data)
            self.status.set("Saved. Active compatible FC reads this display-only setting.")
            return "OSD settings saved"
        buttons=ttk.Frame(frame);buttons.pack(fill="x",pady=4)
        ttk.Button(buttons,text="Reload",command=lambda:action(reload)).pack(side="left")
        ttk.Button(buttons,text="Save OSD settings",command=lambda:action(save)).pack(side="right")
        reload()

class NativePanel:
    """One hidden-until-verified native window, owned by the UI thread."""
    def __init__(self):
        self.hwnd=None;self.visible=False;self.error=None;self.signature=None
        self.rows=();self.config=dict(DEFAULTS);self.rect=None
    def _create(self):
        import ctypes
        from ctypes import wintypes
        import win32gui as g, win32api as a, win32con as c
        self.g,self.a,self.c=g,a,c
        cls=g.WNDCLASS()
        cls.hInstance=a.GetModuleHandle(None)
        cls.lpszClassName="AFC2PassiveOSD_"+str(os.getpid())
        cls.lpfnWndProc=self._wndproc
        cls.hCursor=g.LoadCursor(None,c.IDC_ARROW)
        cls.hbrBackground=0
        atom=g.RegisterClass(cls)
        ex=c.WS_EX_LAYERED|c.WS_EX_TRANSPARENT|c.WS_EX_NOACTIVATE|c.WS_EX_TOPMOST|c.WS_EX_TOOLWINDOW
        self.hwnd=g.CreateWindowEx(ex,atom,"AFC 2.0 OSD",c.WS_POPUP|c.WS_DISABLED,0,0,1,1,0,0,cls.hInstance,None)
        user=ctypes.windll.user32
        user.SetWindowDisplayAffinity.argtypes=[wintypes.HWND,wintypes.DWORD]
        user.GetWindowDisplayAffinity.argtypes=[wintypes.HWND,ctypes.POINTER(wintypes.DWORD)]
        actual=wintypes.DWORD()
        if not user.SetWindowDisplayAffinity(self.hwnd,0x11) or not user.GetWindowDisplayAffinity(self.hwnd,ctypes.byref(actual)) or actual.value!=0x11:
            raise RuntimeError("OSD capture exclusion unavailable")
        self.affinity=user.GetWindowDisplayAffinity;self.affinity_value=actual
        self.affinity_ref=ctypes.byref
    def hide(self):
        if self.hwnd and self.visible:
            try:self.g.ShowWindow(self.hwnd,self.c.SW_HIDE)
            except Exception:pass
        self.visible=False;self.signature=None
    def guard(self,allowed):
        if not self.visible:return
        try:
            target=self.g.FindWindow(None,'Elite - Dangerous (CLIENT)')
            if (not allowed or not target or self.g.GetForegroundWindow()!=target or self.g.IsIconic(target)
                    or not self.affinity(self.hwnd,self.affinity_ref(self.affinity_value)) or self.affinity_value.value!=0x11):self.hide()
        except Exception:self.hide()
    def close(self):
        self.hide()
        if self.hwnd:
            try:self.g.DestroyWindow(self.hwnd)
            except Exception:pass
            self.hwnd=None
    def update(self,config,packet,context,allowed):
        if not allowed or not config["enabled"] or self.error:
            self.hide();return
        try:
            if self.hwnd is None:self._create()
            g,a,c=self.g,self.a,self.c
            target=g.FindWindow(None,"Elite - Dangerous (CLIENT)")
            if not target or g.GetForegroundWindow()!=target or g.IsIconic(target):
                self.hide();return
            if not self.affinity(self.hwnd,self.affinity_ref(self.affinity_value)) or self.affinity_value.value!=0x11:
                self.hide();return
            _,_,w,h=g.GetClientRect(target)
            x,y=g.ClientToScreen(target,(0,0))
            rows=panel_rows(config,packet,context)
            rect=geometry(config,rows,(x,y,w,h))
            if rect is None:self.hide();return
            sig=(tuple(sorted(config.items())),rows,rect)
            if sig==self.signature and self.visible:return
            self.rows,self.config,self.rect=rows,dict(config),rect
            g.SetLayeredWindowAttributes(self.hwnd,a.RGB(1,2,3),round(config["opacity"]*255/100),c.LWA_COLORKEY|c.LWA_ALPHA)
            g.SetWindowPos(self.hwnd,c.HWND_TOPMOST,*rect,c.SWP_NOACTIVATE|c.SWP_SHOWWINDOW)
            self.visible=True;self.signature=sig
            g.InvalidateRect(self.hwnd,None,False)
        except Exception as exc:
            self.error=str(exc)[:180]
            self.close()
    def _rgb(self,value):
        return self.a.RGB(*(int(value[i:i+2],16) for i in (1,3,5)))
    def _fill(self,dc,rect,color):
        brush=self.g.CreateSolidBrush(self._rgb(color))
        try:self.g.FillRect(dc,rect,brush)
        finally:self.g.DeleteObject(brush)
    def _paint(self,hwnd):
        g,c=self.g,self.c
        dc,ps=g.BeginPaint(hwnd)
        font=None;previous=None
        try:
            _,_,w,h=g.GetClientRect(hwnd)
            self._fill(dc,(0,0,w,h),BG if self.config["background"] else KEY)
            f=self.config["font_size"]
            lf=g.LOGFONT();lf.lfFaceName="Consolas";lf.lfHeight=-f;lf.lfQuality=c.NONANTIALIASED_QUALITY
            font=g.CreateFontIndirect(lf);previous=g.SelectObject(dc,font)
            g.SetBkMode(dc,c.TRANSPARENT);y=6
            for row in self.rows:
                if row[0]=="text":
                    g.SetTextColor(dc,self._rgb(row[2]))
                    g.DrawText(dc,row[1],-1,(6,y,w-6,y+f+6),c.DT_LEFT|c.DT_SINGLELINE|c.DT_END_ELLIPSIS|c.DT_NOPREFIX)
                    y+=f+6
                elif row[0]=="progress":
                    self._fill(dc,(6,y+2,w-6,y+6),"#45403b")
                    right=6+round((w-12)*row[1])
                    if right>6:self._fill(dc,(6,y+2,right,y+6),ORANGE)
                    y+=8
                else:
                    bars,avg=row[1:]
                    chart=max(30,f*3);base=y+chart-3
                    scale=max(1.,max(v for v,_,_ in bars),avg if finite(avg) else 0)
                    step=(w-12)/len(bars)
                    for i,(v,color,refuel) in enumerate(bars):
                        left=round(6+i*step)+1;right=round(6+(i+1)*step)-1
                        top=base-max(1,round((chart-6)*v/scale))
                        if right>left:
                            self._fill(dc,(left,top,right,base),color)
                            if finite(refuel) and refuel>0:
                                end=min(base,top+max(1,round((chart-6)*refuel/scale)))
                                self._fill(dc,(left,top,right,end),BLUE)
                    if finite(avg) and avg>=0:
                        line=base-round((chart-6)*avg/scale)
                        self._fill(dc,(6,line,w-6,line+1),"#dddddd")
                    y+=chart
        finally:
            if previous is not None:g.SelectObject(dc,previous)
            if font is not None:g.DeleteObject(font)
            g.EndPaint(hwnd,ps)
    def _wndproc(self,hwnd,message,wparam,lparam):
        g,c=self.g,self.c
        if message==c.WM_PAINT:
            try:self._paint(hwnd)
            except Exception:
                self.error="OSD paint failed";self.hide()
            return 0
        if message==c.WM_ERASEBKGND:return 1
        if message==c.WM_NCHITTEST:return c.HTTRANSPARENT
        if message==c.WM_MOUSEACTIVATE:return c.MA_NOACTIVATE
        return g.DefWindowProc(hwnd,message,wparam,lparam)
