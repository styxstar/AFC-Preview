"""Desktop learning controls. Passive star observations and supervised calibration."""
import time
import tkinter as tk
from tkinter import ttk,messagebox
from EDAPInitialCalibration import PROFILES,AXIS_LABELS,AXES
from EDJournal import get_ship_fullname

class LearningTab:
    def __init__(self,gui,statusbar):
        self.gui=gui
        self.ap=gui.ed_ap
        self.afc=self.ap.afc
        self.last=0.
        self.identity=ttk.Label(statusbar,text="Commander: — | Ship: —",width=65,anchor="w")
        self.identity.pack(fill=tk.X)
        page=ttk.Frame(gui._nb,padding=8)
        gui._nb.add(page,text="AFC Learning")
        ttk.Label(page,text="Initial steering calibration (supervised)",wraplength=440).pack(anchor="w")
        ttk.Label(page,text="Use clear space, WGC, visible off-centre route target. Set throttle using AP controls first; choose matching profile. Stop immediately if unsafe.",wraplength=440).pack(anchor="w")
        self.profile=tk.StringVar(value="SCSpeed0")
        self.profile_box=ttk.Combobox(page,state="readonly",values=PROFILES,textvariable=self.profile,width=14)
        self.profile_box.pack(anchor="w",pady=4)
        throttle=ttk.Frame(page)
        throttle.pack(anchor="w")
        for n in (0,50,100):
            ttk.Button(throttle,text=f"{n}% Throttle",command=getattr(gui,f"ship_throttle_{n}")).pack(side="left")
        row=ttk.Frame(page)
        row.pack(anchor="w")
        self.check=ttk.Button(row,text="Check reference",command=lambda:self.afc.calibration.request(self.profile.get(),check_only=True))
        self.check.pack(side="left")
        self.stop=ttk.Button(row,text="Abort",command=self.afc.calibration.cancel)
        self.stop.pack(side="left")
        self.axis_buttons={}
        self.axis_apply={}
        self.axis_status={}
        self.colors={'idle':'#555b65','running':'#9b721c','success':'#237b43','failed':'#a83333'}
        for axis,label in AXIS_LABELS.items():
            line=ttk.Frame(page)
            line.pack(fill="x",pady=2)
            btn=tk.Button(line,text="Calibrate "+label,width=16,bg=self.colors['idle'],fg="white",
                          activebackground=self.colors['idle'],activeforeground="white",disabledforeground="#eeeeee",
                          command=lambda a=axis:self.start_calibration(a))
            btn.pack(side="left")
            self.axis_buttons[axis]=btn
            status_host=ttk.Frame(line,width=240,height=66)
            status_host.pack(side="left",fill="x",expand=True,padx=5);status_host.pack_propagate(False)
            self.axis_status[axis]=ttk.Label(status_host,text="Not calibrated",wraplength=230,anchor="nw",justify="left")
            self.axis_status[axis].pack(fill="both",expand=True)
            self.axis_apply[axis]=ttk.Button(line,text="Apply "+label,command=lambda a=axis:self.apply_calibration(a))
            self.axis_apply[axis].pack(side="right")
        progress_host=ttk.Frame(page,width=440,height=64);progress_host.pack(fill="x",pady=4);progress_host.pack_propagate(False)
        self.progress=ttk.Label(progress_host,text="",wraplength=440,anchor="nw",justify="left")
        self.progress.pack(fill="both",expand=True)
        self.curves=tk.Text(page,height=7,width=52,wrap="word")
        self.curves.pack(fill="x")
        self.curves.configure(state="disabled")
        ttk.Separator(page).pack(fill="x",pady=8)
        self.star=tk.BooleanVar(value=self.afc.options.get("star_reference",False))
        ttk.Checkbutton(page,text="Capture and learn star references (observation only)",variable=self.star,
                        command=lambda:self.afc.set_option("star_reference",self.star.get())).pack(anchor="w")
        ttk.Label(page,text="WGC only; local screenshots; analysis during next confirmed hyperspace. No learned FSD thresholds.",wraplength=440).pack(anchor="w")
        star_host=ttk.Frame(page,width=440,height=45);star_host.pack(fill="x");star_host.pack_propagate(False)
        self.star_state=ttk.Label(star_host,text="",wraplength=440,anchor="nw",justify="left")
        self.star_state.pack(fill="both",expand=True)
        self.old_curves=None
    def start_calibration(self,axis,confirmed=False):
        if confirmed or messagebox.askyesno("Supervised calibration","Calibrate "+AXIS_LABELS[axis]+"? Confirm clear space, selected reference and matching throttle. Stay at the controls. For roll, aim a little away from the target."):
            self.progress.configure(text=self.afc.calibration.request(self.profile.get(),axis=axis))
    def apply_calibration(self,axis,confirmed=False):
        if confirmed or messagebox.askyesno("Apply calibration","Replace only "+AXIS_LABELS[axis]+" in the selected local ship profile? Previous curve will be backed up."):
            try:self.progress.configure(text=self.afc.calibration.apply(self.profile.get(),axis))
            except Exception as exc:self.progress.configure(text="Save failed: "+str(exc))
    def refresh(self):
        now=time.monotonic()
        if now-self.last<.5:return
        self.last=now
        ship=dict(self.ap.jn.ship)
        loaded=ship.get("afc_game_loaded")
        typ=ship.get("type") if loaded else None
        name=get_ship_fullname(typ) or typ if isinstance(typ,str) else "—"
        self.identity.configure(text="Commander: %s | Ship: %s"%(ship.get("afc_commander") if loaded and ship.get("afc_commander") else "—",name))
        c=self.afc.calibration.snapshot(self.profile.get())
        self.progress.configure(text="%s | %d samples\n%s"%(c["state"],c["count"],c.get("reference","")))
        self.profile_box.configure(state="disabled" if c["busy"] else "readonly")
        self.check.configure(state="disabled" if c["busy"] else "normal")
        self.stop.configure(state="normal" if c["busy"] else "disabled")
        curves={}
        for axis,label in AXIS_LABELS.items():
            result=c["axes"][axis]
            state=result["status"]
            color=self.colors.get(state,self.colors['idle'])
            self.axis_buttons[axis].configure(bg=color,activebackground=color,state="disabled" if c["busy"] else "normal")
            status={'idle':'Not calibrated','running':'Running','success':'Calibrated','failed':'Stopped'}.get(state,state)
            if result["applied"]:status+=" / applied"
            count=c["count"] if state=="running" and c["axis"]==axis else result["count"]
            self.axis_status[axis].configure(text="%s | %d samples"%(status,count)+(("\n"+result["message"]) if state=="failed" else ""))
            self.axis_apply[axis].configure(state="normal" if not c["busy"] and result["ready"] and not result["applied"] else "disabled")
            if result["curve"]:curves[AXES[axis][2]]=result["curve"]
            if state=="running" and c["axis"]==axis:curves.update(c["curves"])
        if self.old_curves!=curves:
            self.old_curves=curves
            self.curves.configure(state="normal")
            self.curves.delete("1.0","end")
            for k,v in curves.items():
                self.curves.insert("end",k+": "+", ".join("%s°: %s°/s"%(a,r) for a,r in v.items())+"\n")
            self.curves.configure(state="disabled")
        self.star.set(self.afc.options.get("star_reference",False))
        s=self.afc.star_reference.snapshot()
        self.star_state.configure(text="%s | Processed: %d | Dropped: %d | Last ms: %s"%(s["state"],s["processed"],s["dropped"],s["ms"]))
