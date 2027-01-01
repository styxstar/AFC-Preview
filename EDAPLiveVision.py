"""Read-only display of the actual EDAP compass and target model inputs."""
import base64
import logging
import time
import math
import json
from pathlib import Path
from EDAPAFC import atomic_json
from EDAPEarlyFSD import bright_percent
import tkinter as tk
from tkinter import ttk
import cv2
from EDAPAFC import curve_points, rate_at, zone_outline
from EDAPFlightStats import duration, system_timer_display
from EDAPFlightDisplay import flight_display
from statistics import median
from datetime import datetime


class LiveVision:
    def __init__(self, root, afc=None):
        self.root = root
        self.afc = afc
        self.curve_widgets = {}
        self.curve_signature = None
        self.window = None
        self.enabled = False
        self.frames = {}
        self.web_frames = {}
        from EDAPAHC import ReferenceCollector
        self.ahc=ReferenceCollector() if afc else None
        self.decision = None
        self.widgets = {}
        self.drawn = {}
        self.photos = {}
        self.timer = None
        self.control=None; self.stats_window=None; self.stats_job=None; self.legacy=None; self.legacy_frame=None; self.legacy_enabled=False
        self.legacy_signature=None; self.overlay_sig=None; self.legacy_photo=None
        self.service_error=None; self.eta_tick_at=0.; self.eta_callback=None
        self.preview_metrics={}; self.preview_log_time=0.
        self.window_settings=Path('configs/afc_windows.json')
        try: self.geometries=json.loads(self.window_settings.read_text(encoding='utf-8'))
        except (OSError,ValueError): self.geometries={}
        if not isinstance(self.geometries,dict): self.geometries={}
        self.diagnostics=None;self.diagnostics_visible=False;self.diagnostic_refresh={};self.diagnostic_tick_at=0.
        self.service_timer=self.root.after(250,self.service_tick)

    def restore_geometry(self,w,name,default):
        import re
        geometry=self.geometries.get(name,'')
        if not isinstance(geometry,str) or not re.fullmatch(r'\d+x\d+[+-]\d+[+-]\d+',geometry): geometry=default
        try: w.geometry(geometry)
        except tk.TclError: w.geometry(default)

    def save_geometry(self,w,name):
        try:
            self.geometries[name]=w.geometry(); atomic_json(self.window_settings,self.geometries)
        except (OSError,ValueError,tk.TclError): pass

    def scroll_panel(self,parent,min_height=1,compact=False):
        shell=ttk.Frame(parent);shell.pack(fill='both',expand=True)
        canvas=tk.Canvas(shell,highlightthickness=0,bg='#1c1c1c',height=min_height,width=1)
        vert=ttk.Scrollbar(shell,orient='vertical',command=canvas.yview)
        horiz=ttk.Scrollbar(shell,orient='horizontal',command=canvas.xview)
        shell.columnconfigure(0,weight=1);shell.rowconfigure(0,weight=1)
        canvas.grid(row=0,column=0,sticky='nsew');vert.grid(row=0,column=1,sticky='ns')
        if not compact:horiz.grid(row=1,column=0,sticky='ew')
        canvas.configure(yscrollcommand=vert.set,xscrollcommand=horiz.set)
        content=ttk.Frame(canvas);item=canvas.create_window((0,0),window=content,anchor='nw')
        def fit(event=None):
            width=max(1,canvas.winfo_width()) if compact else max(canvas.winfo_width(),content.winfo_reqwidth())
            if compact:
                for widget,fraction,margin in self.main_wrap:
                    length=max(80,int(width*fraction)-margin)
                    if widget.winfo_pixels(str(widget.cget('wraplength')))!=length:widget.configure(wraplength=length)
            height=max(canvas.winfo_height(),content.winfo_reqheight())
            canvas.itemconfigure(item,width=width,height=0 if compact else height);canvas.configure(scrollregion=(0,0,width,height))
        content.bind('<Configure>',fit);canvas.bind('<Configure>',fit)
        if compact:self.main_canvas=canvas;self.main_content=content
        return content

    def show_diagnostics(self,tab=None):
        if not self.afc:return
        self.open()
        if not self.window or not self.window.winfo_exists() or not self.enabled:return
        if not self.diagnostics_visible:
            self.compact_geometry=self.window.geometry();self.compact_width=self.window.winfo_width()
            narrow=self.window.winfo_screenwidth()<980
            if narrow:
                self.diagnostics.configure(height=260)
                self.diagnostics.pack(side='bottom',fill='both',before=self.vision_host,padx=6,pady=4)
            else:
                self.diagnostics.pack(side='right',fill='both',before=self.vision_host,padx=(4,6),pady=4)
                self.window.minsize(min(self.window.winfo_screenwidth()-40,600+self.diagnostic_width+16),480)
            self.diagnostics_visible=True
            self.diagnostics_button.configure(text='Hide diagnostics')
            self.window.update_idletasks()
            width=self.compact_width if narrow else min(self.window.winfo_screenwidth()-40,self.compact_width+self.diagnostic_width+16)
            height=min(self.window.winfo_screenheight()-100,max(self.window.winfo_height(),740)) if narrow else self.window.winfo_height()
            self.window.geometry(f'{width}x{max(480,height)}')
        if tab is not None:self.diagnostic_tabs.select(self.diagnostic_pages[tab])
        self.refresh_diagnostics(force=True)

    def toggle_diagnostics(self):
        if self.diagnostics_visible:
            self.diagnostics.pack_forget();self.diagnostics_visible=False
            self.window.minsize(600,480)
            self.diagnostics_button.configure(text='Show diagnostics')
            if getattr(self,'compact_geometry',None):self.window.geometry(self.compact_geometry)
            self.window.update_idletasks()
        else:self.show_diagnostics()

    def web_visible(self,w):
        m=getattr(getattr(self,'remote',None),'mirror',None)
        return bool(m and m.active() and w and str(w) in m.web_windows)
    def visible(self,w):
        return bool(w and (w.winfo_viewable() or self.web_visible(w)))
    def canvas_size(self,c,default_width=500,default_height=120):
        w,h=c.winfo_width(),c.winfo_height()
        if self.web_visible(c.winfo_toplevel()) and (w<80 or h<20):
            w=max(w,default_width);h=max(h,c.winfo_reqheight(),default_height)
            c._afc_web_canvas_size=(w,h)
        else:
            if hasattr(c,'_afc_web_canvas_size'):del c._afc_web_canvas_size
        return w,h
    def refresh_diagnostics(self,force=False):
        if not self.diagnostics_visible or not self.window or not self.visible(self.window):return
        now=time.monotonic()
        if not force and now-self.diagnostic_tick_at<1:return
        self.diagnostic_tick_at=now
        selected=self.diagnostic_tabs.select()
        for name,page in self.diagnostic_pages.items():
            if str(page)==selected:
                callback=self.diagnostic_refresh.get(name)
                if callback:
                    try:callback()
                    except Exception as exc:
                        msg='Diagnostic '+name+': '+str(exc)
                        if self.service_error!=msg:
                            self.service_error=msg;logging.getLogger(__name__).exception(msg)
                break

    def open_control(self):self.show_diagnostics('FSD')
    def open_performance(self):self.show_diagnostics('Performance')
    def open_statistics(self):self.show_diagnostics('Stats')
    def open_health(self):self.show_diagnostics('Health')

    def build_control(self,w):
        a=self.afc;self.control=w
        box=ttk.Frame(w,padding=10); box.pack(fill='both',expand=True)
        self.control_vars={}
        def check(key,label):
            var=tk.BooleanVar(value=a.options[key]); self.control_vars[key]=var
            ttk.Checkbutton(box,text=label,variable=var,command=lambda:a.set_option(key,var.get())).pack(anchor='w')
        def scale(key,label,lo,hi,step):
            var=tk.DoubleVar(value=a.options[key]); self.control_vars[key]=var
            widget=tk.Scale(box,from_=lo,to=hi,resolution=step,orient='horizontal',variable=var,label=label,
                command=lambda val:a.set_option(key,val),highlightthickness=0)
            widget.pack(fill='x'); return widget
        check('fsd_overlay','Show FSD activation ring in game')
        check('early_fsd','Early FSD (experimental)')
        scale('activation_angle','Activation angle (degrees)',1,10,.5)
        ttk.Separator(box).pack(fill='x',pady=5)
        check('star_default_threshold','Use EDAP default pixel threshold (125 / 25)')
        self.brightness_scale=scale('star_threshold','Pixel brightness threshold (higher = less sensitive)',0,255,1)
        scale('star_area','Bright area warning / recovery limit (%)',1,100,1)
        check('star_learning','Collect brightness samples by current star class')
        ttk.Separator(box).pack(fill='x',pady=5)
        check('watchdog_enabled','Enable Watchdog (FSD charge fallback)')
        scale('watchdog_seconds','Force FSD Charge After (s) aka Watchdog',30,300,15)
        timeout=tk.BooleanVar(value=a.options['recovery_timeout_enabled'])
        timeout_auto=tk.BooleanVar(value=a.options['recovery_timeout_auto'])
        seconds=tk.StringVar(value=str(a.options['recovery_timeout_seconds']))
        self.control_vars['recovery_timeout_enabled']=timeout
        self.control_vars['recovery_timeout_auto']=timeout_auto
        def timeout_widgets():
            state='normal' if timeout.get() else 'disabled'
            timeout_entry.configure(state=state);timeout_apply.configure(state=state);timeout_recover.configure(state=state)
        def toggle_timeout():
            a.set_option('recovery_timeout_enabled',timeout.get());timeout.set(a.options['recovery_timeout_enabled']);timeout_widgets()
        def apply_timeout():
            try:
                val=int(seconds.get())
                if val<1:raise ValueError()
                a.set_option('recovery_timeout_seconds',val)
            except (ValueError,OverflowError):pass
            seconds.set(str(a.options['recovery_timeout_seconds']))
        ttk.Checkbutton(box,text='Enable FSD recovery timeout',variable=timeout,command=toggle_timeout).pack(anchor='w')
        timeout_row=ttk.Frame(box);timeout_row.pack(fill='x')
        ttk.Label(timeout_row,text='Recovery timeout (seconds)').pack(side='left')
        timeout_entry=ttk.Entry(timeout_row,width=8,textvariable=seconds);timeout_entry.pack(side='left',padx=5)
        timeout_apply=ttk.Button(timeout_row,text='Apply',command=apply_timeout);timeout_apply.pack(side='left')
        timeout_entry.bind('<Return>',lambda _:apply_timeout())
        timeout_recover=ttk.Checkbutton(box,text='Run Auto Recovery after timeout',variable=timeout_auto,command=lambda:a.set_option('recovery_timeout_auto',timeout_auto.get()));timeout_recover.pack(anchor='w')
        self.recovery_timer_label=ttk.Label(box,text='Recovery timer: inactive');self.recovery_timer_label.pack(anchor='w')
        timeout_widgets()
        check('warning_rescue','FSD warning / compass pulse: automatic realignment')
        check('lighthouse_enabled','Lighthouse (optical recovery until jump)')
        check('lighthouse_images','Save Lighthouse diagnostic images')
        ttk.Label(box,text='Lighthouse: configured recovery timeout suspended after takeover.',wraplength=390).pack(anchor='w')
        scale('warning_radius','Warning search radius (% of screen)',6,24,1)
        self.star_info=tk.Label(box,height=4,anchor='nw',justify='left',wraplength=380,text='Waiting for current measurements')
        self.star_info.pack(fill='x',pady=4)
        ttk.Separator(box).pack(fill='x',pady=5)
        from os import environ
        if environ.get("AFC2_SUB_MODES")!="1":
            from AFC2SRS import enabled_here
            var=tk.BooleanVar(value=a.options['star_emergency'] and enabled_here());self.control_vars['star_emergency']=var
            ttk.Checkbutton(box,text='Enable SRS',variable=var,state='normal' if enabled_here() else 'disabled',command=lambda:a.set_option('star_emergency',var.get())).pack(anchor='w')
        rr=ttk.Frame(box);rr.pack(fill='x');ttk.Label(rr,text='Auto Recovery attempts (0 = off)').pack(side='left')
        self.recovery_limit_var=tk.IntVar(value=a.options['auto_recovery_limit'])
        ttk.Spinbox(rr,from_=0,to=10,width=4,textvariable=self.recovery_limit_var,state='readonly',command=lambda:a.set_option('auto_recovery_limit',self.recovery_limit_var.get())).pack(side='right')
        self.recovery_label=ttk.Label(box,text='',wraplength=550);self.recovery_label.pack(fill='x')
        check('adaptive_vision','Enable Adaptive Vision (experimental steering only)')
        self.vision_rows={}
        vt=ttk.Frame(box);vt.pack(fill='x')
        for col,title in enumerate(('Parameter','Default','Learned','Active','Measured','Samples')):
            ttk.Label(vt,text=title).grid(row=0,column=col,sticky='ew',padx=5);vt.columnconfigure(col,weight=1)
        for row,(k,title) in enumerate((('compass_only','Compass only'),('dual_compass','Dual compass'),('dual_target','Dual target'),('target_only','Target only (fixed)')),1):
            ttk.Label(vt,text=title).grid(row=row,column=0,sticky='w',padx=5)
            self.vision_rows[k]=[]
            for col in range(1,6):
                label=ttk.Label(vt,text='--');label.grid(row=row,column=col,sticky='w',padx=5);self.vision_rows[k].append(label)
        self.vision_detail=tk.Label(box,justify='left',anchor='nw',height=5,wraplength=650);self.vision_detail.pack(fill='x')
        def reset_vision():
            from tkinter import messagebox
            if messagebox.askyesno('AFC','Reset vision learning only?',parent=w):a.vision.reset()
        ttk.Button(box,text='Reset vision learning',command=reset_vision).pack(anchor='e')
        self.diagnostic_refresh['FSD']=lambda:self.update_control(time.monotonic())

    def update_control(self,now):
        if not self.control: return
        a=self.afc; e=a.early; o=a.ap.overlay
        for key,var in self.control_vars.items():
            if key in ('star_threshold','star_area','activation_angle','watchdog_seconds','warning_radius'): continue
            if var.get()!=a.options[key]: var.set(a.options[key])
        if self.recovery_limit_var.get()!=a.options['auto_recovery_limit']:self.recovery_limit_var.set(a.options['auto_recovery_limit'])
        left=e.recovery_left(now)
        self.recovery_timer_label.configure(text='Recovery timer: '+('Disabled / unlimited' if not a.options['recovery_timeout_enabled'] else 'Inactive' if left is None else duration(left)))
        self.brightness_scale.configure(state='disabled' if a.options['star_default_threshold'] else 'normal')
        sample=e.star_sample
        threshold=e.brightness_threshold()
        percent=bright_percent(sample[1],threshold) if sample and now-sample[0]<=2.5 else None
        value=f'{percent:.2f}%' if percent is not None else '-- (no fresh sample)'
        ov='capture conflict - disabled' if o.afc_capture_conflict else 'capture exclusion unavailable' if not o.afc_capture_excluded else 'ready'
        self.star_info.configure(text=f"Star class: {e.star_class or 'unknown'} | Bright: {value} | Threshold: {threshold}\nOverlay: {ov}\n{e.reason}")

        v=a.vision.snapshot(); live=v['live']; fresh=now-live.get('stamp',-100)<3
        for key,labels in self.vision_rows.items():
            default=v['default'].get(key,.85);learned=v['learned'].get(key,.85);active=v['active'].get(key,.85)
            raw=live.get('nav' if 'compass' in key else 'tar') if fresh else None
            for label,value in zip(labels,(f'{default:.1%}',f'{learned:.1%}',f'{active:.1%}',f'{raw["conf"]:.1%}' if raw else '--',f'{v["progress"].get(key,0)}/5 ({v["counts"].get(key,0)})' if key in v['counts'] else '--')):label.configure(text=value)
        self.recovery_label.configure(text=a.star_recovery.text())
        self.vision_detail.configure(text=f"{'ACTIVE' if v['enabled'] else 'OFF / original'} | {live.get('reason','Waiting for recognition') if fresh else 'No fresh sample'}\nConfirmed samples: {v['confirmed']} | Rejected: {v['rejected']} | Updates: {v['updates']}\nLast change: {v['last'] or '--'} | FSD/Watchdog gates unchanged\nRejected: {v['reject_reason'] or '--'}\nExtra steering: {v['effect']['extra']} | OK: {v['effect']['success']} | Failed: {v['effect']['failed']} | Unknown: {v['effect']['unknown']}")

    def build_performance(self,w):
        from EDAPPerformance import MODES
        p=self.afc.performance
        box=ttk.Frame(w,padding=12);box.pack(fill='both',expand=True)
        mode=tk.StringVar(value=p.mode);cb=ttk.Combobox(box,textvariable=mode,values=MODES,state='readonly');cb.pack(fill='x');cb.bind('<<ComboboxSelected>>',lambda _:p.configure(mode=mode.get()))
        hz=tk.DoubleVar(value=p.manual_hz);pv=tk.DoubleVar(value=p.manual_preview);skip=tk.BooleanVar(value=p.manual_skip_ocr)
        ttk.Label(box,text='Manual: ordinary paired recognition cap (Hz)').pack(anchor='w')
        s1=tk.Scale(box,from_=2,to=10,resolution=.5,orient='horizontal',variable=hz);s1.pack(fill='x')
        ttk.Label(box,text='Manual: preview cap (Hz)').pack(anchor='w')
        s2=tk.Scale(box,from_=1,to=5,resolution=.5,orient='horizontal',variable=pv);s2.pack(fill='x')
        chk=ttk.Checkbutton(box,text='Skip unused radar OCR during FSD Route Assist',variable=skip);chk.pack(anchor='w')
        apply=ttk.Button(box,text='Apply manual limits',command=lambda:p.configure(hz=hz.get(),preview=pv.get(),skip=skip.get()));apply.pack(anchor='e')
        def reset():p.reset();hz.set(p.manual_hz);pv.set(p.manual_preview);skip.set(p.manual_skip_ocr)
        ttk.Button(box,text='Reset performance profile',command=reset).pack(anchor='e')
        fb=tk.BooleanVar(value=p.fallback_enabled);fails=tk.IntVar(value=p.fallback_failures);jumps=tk.IntVar(value=p.fallback_jumps)
        ttk.Checkbutton(box,text='Enable automatic Standard fallback',variable=fb,command=lambda:p.configure(fallback=fb.get())).pack(anchor='w')
        limits=ttk.Frame(box);limits.pack(fill='x')
        ttk.Label(limits,text='Failed alignments:').pack(side='left');ttk.Spinbox(limits,from_=1,to=5,textvariable=fails,width=4,state='readonly').pack(side='left')
        ttk.Label(limits,text='Stable jumps:').pack(side='left',padx=(10,0));ttk.Spinbox(limits,from_=1,to=10,textvariable=jumps,width=4,state='readonly').pack(side='left')
        ttk.Button(limits,text='Apply fallback limits',command=lambda:p.configure(failures=fails.get(),jumps=jumps.get())).pack(side='left',padx=6)
        ttk.Button(box,text='Resume Adaptive / clear fallback',command=lambda:(p.configure(mode='Adaptive'),mode.set('Adaptive'))).pack(anchor='e')
        label=ttk.Label(box,justify='left',wraplength=640);label.pack(fill='both',expand=True)
        def refresh():
            if not w.winfo_exists():return
            d=p.snapshot();m=d['metrics'];state='normal' if d['mode']=='Manual' else 'disabled'
            for widget in (s1,s2,chk,apply):widget.configure(state=state)
            def pct(v):return '--' if v is None else f'{v:.1f}%'
            source=getattr(getattr(self.afc.ap,'scr',None),'capture_source',None);c=source.status() if source else {}
            def metric(k):return f'{m[k]["hz"]:.1f} Hz / '+('--' if m[k]['ms'] is None else f'{m[k]["ms"]:.0f} ms')
            label.configure(text=f"{d['reason']}\nEffective: {d['effective_mode']} | Fallbacks: {d['fallback_count']} | Locked: {d['fallback_locked']} | Stable jumps: {d['recovery_jumps']}\nPair cap: {d['cap'] or 'on demand'} | Preview cap: {d['preview']:.1f} Hz\nCPU total: {pct(d['cpu_system'])} | busiest core: {pct(d['cpu_core'])} | AFC: {pct(d['cpu_process'])}\nGUI gap: {d['gui_lag']*1000:.0f} ms | WGC actual: {c.get('fps') or '--'} Hz | age: {c.get('age_ms') or '--'} ms\nPair: {metric('pair')}\nCompass: {metric('compass')}\nTarget: {metric('target')}\nRadar OCR: {metric('ocr')} | skipped: {d['skipped_ocr']}\nRates: rolling 10 seconds, including idle periods.\nWGC 100 ms fixed. FSD and Watchdog safety checks unchanged.\nNo recognition job queue. Models remain sequential in this version.")
        self.diagnostic_refresh['Performance']=refresh

    def build_health(self,w):
        label=ttk.Label(w,justify="left",padding=12);label.pack(fill="both",expand=True)
        from tkinter import messagebox
        from EDAPFaultTest import simulate_recovery
        test=self.afc.fault_test
        box=ttk.LabelFrame(w,text='Failsafe / Recovery testing',padding=10);box.pack(fill='x',padx=8,pady=8)
        ttk.Label(box,text='Offline simulations: no game commands or real statistics.',wraplength=450).pack(anchor='w')
        kind=tk.StringVar(value='capture');ttk.Combobox(box,textvariable=kind,values=('capture','persistent','timeout','alignment'),state='readonly').pack(anchor='w')
        result=ttk.Label(box,text='',wraplength=480,justify='left');result.pack(fill='x')
        def simulate():
            try:
                state,counts,logs=simulate_recovery(kind.get(),self.afc.options['auto_recovery_limit'])
                result.configure(text='SIMULATION: '+state['state']+' | '+str(counts)+'\\n'+'\\n'.join(logs))
            except Exception as exc:result.configure(text='Simulation failed: '+str(exc))
        ttk.Button(box,text='Run offline simulation',command=simulate).pack(anchor='w',pady=4)
        ttk.Label(box,text='Live: one capture failure, next validated safe boundary; expires after 5 minutes. Real flight recovery and counters.',wraplength=460).pack(anchor='w',pady=4)
        def arm():
            if not self.afc.ap.fsd_assist_enabled or self.afc.options['auto_recovery_limit']<1 or self.afc.auto_recovery.failsafe:return
            if messagebox.askyesno('Live fault test','Inject one simulated capture failure during active flight at the next validated safe boundary? Remain at the controls. The real recovery routine may stop the assist.',parent=self.window):test.arm()
        live=ttk.Button(box,text='Arm one-shot live test',command=arm);live.pack(anchor='w')
        ttk.Button(box,text='Cancel armed test',command=test.cancel).pack(anchor='w')
        test_status=ttk.Label(box,text='Inactive',wraplength=460);test_status.pack(anchor='w')
        def refresh():
            test.pending();test_status.configure(text=test.state)
            live.configure(state='normal' if self.afc.ap.fsd_assist_enabled and self.afc.options['auto_recovery_limit']>0 and not self.afc.auto_recovery.failsafe else 'disabled')
            if not w.winfo_exists():return
            health=self.afc.health
            label.configure(text="\n".join(f"{k:20} {state:20} {age:.1f}s" if age is not None else f"{k:20} {state}" for k,(state,age) in health.report.items())+"\n\nDiagnostics: afc_threads.log" if health else "Monitor not started")
        self.diagnostic_refresh['Health']=refresh

    def build_ahc(self,w):
        ttk.Label(w,text='AHC: passive HUD reference collection (no steering changes)',wraplength=460).pack(anchor='w')
        enabled=tk.BooleanVar(value=self.afc.options.get('ahc_collect',True))
        ttk.Checkbutton(w,text='Collect reference images',variable=enabled,command=lambda:self.afc.set_option('ahc_collect',enabled.get())).pack(anchor='w')
        limit=tk.StringVar(value=str(self.afc.options.get('ahc_limit_mb',128)))
        ttk.Label(w,text='Storage limit (MiB)').pack(anchor='w')
        cb=ttk.Combobox(w,textvariable=limit,values=('32','64','128','256'),state='readonly',width=8);cb.pack(anchor='w')
        cb.bind('<<ComboboxSelected>>',lambda _:self.afc.set_option('ahc_limit_mb',int(limit.get())))
        status=ttk.Label(w,text='',wraplength=460,justify='left');status.pack(anchor='w')
        def refresh():
            s=self.ahc.snapshot()
            status.configure(text=f"{s['count']} images | {s['bytes']/1048576:.1f} MiB | dropped {s['dropped']} | {s['error']}"+'\nTarget coverage (unverified candidates):\n'+'\n'.join('  '.join(str(s['grid'][y*5+x]) for x in range(5)) for y in range(5)))
        self.diagnostic_refresh['AHC']=refresh
        refresh()
        ttk.Label(w,text='Export via diagnostic ZIP / web Logdateien. Original ROIs and JSON metadata; not validated labels.',wraplength=460).pack(anchor='w')

    def build_logs(self,w):
        from EDlogger import log_manager as lm
        from tkinter import filedialog,messagebox
        import os,queue
        box=ttk.Frame(w,padding=12);box.pack(fill='both',expand=True)
        ttk.Label(box,text='Log management',font=('Segoe UI',11,'bold')).pack(anchor='w')
        compress=tk.BooleanVar(value=lm.settings['compress'])
        size=tk.StringVar(value=str(lm.settings['max_mb']))
        days=tk.StringVar(value=str(lm.settings['retention_days']))
        ttk.Checkbutton(box,text='Automatically ZIP completed logs',variable=compress).pack(anchor='w',pady=6)
        for title,var,vals in (('Maximum log size (MB, 0 = unlimited)',size,('0','10','25','50','100')),('Retention days (0 = forever)',days,('0','7','30','90'))):
            row=ttk.Frame(box);row.pack(fill='x',pady=4);ttk.Label(row,text=title).pack(side='left')
            ttk.Combobox(row,textvariable=var,values=vals,state='readonly',width=7).pack(side='right')
        status=ttk.Label(box,text='',wraplength=500);status.pack(fill='x',pady=8)
        done=queue.Queue()
        def apply():
            try:
                if int(days.get()) and not messagebox.askyesno('Log retention','Automatically delete archived ZIP files older than the selected number of days?',parent=self.window):return
                lm.configure(compress.get(),int(size.get()),int(days.get()));status.configure(text='Saved')
            except Exception as exc:messagebox.showerror('Logs',str(exc),parent=self.window)
        ttk.Button(box,text='Apply',command=apply).pack(anchor='w')
        ttk.Button(box,text='Open log folder',command=lambda:os.startfile(str(lm.logs))).pack(anchor='w',pady=6)
        ttk.Button(box,text='Open current autopilot log',command=lambda:os.startfile(str(lm.active))).pack(anchor='w')
        def export():
            name=filedialog.asksaveasfilename(parent=self.window,initialfile='AFC-diagnostics.zip',defaultextension='.zip',filetypes=[('ZIP archive','*.zip')])
            if not name:return
            if not messagebox.askyesno('Export diagnostics','Includes flight history, logs, selected learning data and current route. Review private data before sharing. Export locally?',parent=self.window):return
            export_btn.configure(state='disabled');status.configure(text='Export queued')
            lm.export(name,getattr(self.afc.ap.jn,'current_log',None),done)
        export_btn=ttk.Button(box,text='Export diagnostic package',command=export);export_btn.pack(anchor='w',pady=8)
        health=ttk.Label(box,text='',wraplength=500);health.pack(anchor='w')
        def refresh():
            try:
                status.configure(text=done.get_nowait());export_btn.configure(state='normal')
            except queue.Empty:pass
            health.configure(text=str(lm.active)+'\\n'+('Archiving / exporting...' if lm.busy else 'Idle')+(' | '+lm.error if lm.error else ''))
        self.diagnostic_refresh['Logs']=refresh

    def close_control(self):
        self.control=None

    def set_legacy(self,enable):
        self.legacy_enabled=bool(enable)
        if not enable:
            self.legacy_frame=None; self.legacy_signature=None; self.legacy_photo=None
            if self.legacy: self.legacy.destroy(); self.legacy=None
        elif self.legacy is None:
            w=self.legacy=tk.Toplevel(self.root); w.title('EDAP CV View - latest diagnostic')
            w.geometry('560x410'); w.protocol('WM_DELETE_WINDOW',getattr(self,'legacy_close_callback',lambda:self.set_legacy(False)))
            self.legacy_label=ttk.Label(w,text='Waiting for recognition'); self.legacy_label.pack(fill='x')
            self.legacy_canvas=tk.Canvas(w,bg='#15191f',width=1,height=1,highlightthickness=0); self.legacy_canvas.pack(fill='both',expand=True)

    def publish_legacy(self,kind,image):
        # Worker only replaces latest frame. No HighGUI or Tk from flight thread.
        if self.legacy_enabled: self.legacy_frame=(time.monotonic(),kind,image.copy())

    def draw_legacy(self):
        if not self.legacy or not self.legacy_frame: return
        ts,kind,img=self.legacy_frame; c=self.legacy_canvas; cw,ch=c.winfo_width(),c.winfo_height()
        sig=(ts,cw,ch)
        if sig==self.legacy_signature or cw<10 or ch<10 or not self.legacy.winfo_viewable(): return
        ih,iw=img.shape[:2]; scale=min(cw/iw,ch/ih)
        nw,nh=max(1,int(iw*scale)),max(1,int(ih*scale))
        ok,png=cv2.imencode('.png',cv2.resize(img,(nw,nh),interpolation=cv2.INTER_AREA))
        if ok:
            self.legacy_signature=sig; self.legacy_photo=tk.PhotoImage(data=base64.b64encode(png.tobytes()).decode('ascii'),format='png')
            c.delete('all'); c.create_image(cw/2,ch/2,image=self.legacy_photo); self.legacy_label.configure(text=kind)

    def service_tick(self):
        # A failure in diagnostics/overlay/preview must not stop timer updates.
        def guarded(name,fn):
            try:fn()
            except Exception as exc:
                msg=name+': '+str(exc)
                if self.afc and self.service_error!=msg:
                    self.service_error=msg;self.afc.log('Diagnostic service error: '+msg)
        try:
            now=time.monotonic()
            if self.afc and self.afc.early:
                if now-self.eta_tick_at>=1:
                    self.eta_tick_at=now
                    def timers():
                        display=flight_display(self.afc)
                        if self.eta_callback:guarded('Main ETA',lambda:self.eta_callback(display['eta']))
                        self.update_timers(now,display)
                    guarded('Timers',timers)
                guarded('Stats checkpoint',self.afc.stats.checkpoint)
                guarded('Performance',self.afc.performance.tick)
                import os
                if os.environ.get("AFC2_STANDBY")!="1" and not getattr(self.afc.ap,"alpha_retire",False):
                    guarded('Overlay',lambda:self.afc.ap.overlay.overlay_afc_ring(self.afc.early.overlay_ring(now)))
                guarded('Diagnostics',self.refresh_diagnostics)
            guarded('Legacy preview',self.draw_legacy)
        finally:
            self.service_timer=self.root.after(250,self.service_tick)

    def shutdown(self):
        self.close(); self.set_legacy(False)
        if self.ahc:self.ahc.close()
        if self.service_timer: self.root.after_cancel(self.service_timer); self.service_timer=None
        if self.afc:
            self.afc.stats.set_active(False)
            try: self.afc.ap.overlay.overlay_afc_ring(None)
            except Exception: pass

    def publish(self, kind, image, matches):
        # Existing inference frames only. Web/AHC do not depend on Tk visibility.
        m=getattr(getattr(self,'remote',None),'mirror',None)
        web=bool(m and m.active() and m.images)
        native=self.enabled and not getattr(self,'web_created',False) and (not self.afc or self.afc.options.get('preview_enabled',True))
        collect=bool(self.ahc and self.afc.options.get('ahc_collect',True))
        if not (native or web or collect):return
        try:
            boxes=tuple((v.class_name,float(v.match_pct),tuple(float(n) for n in (v.bounding_quad.left,v.bounding_quad.top,v.bounding_quad.right,v.bounding_quad.bottom))) for v in (matches or []))
            if collect:
                try:
                    ap=self.afc.ap
                    rect=ap.scrReg.reg_pct[kind]['rect']
                    self.ahc.offer(kind,image,boxes,dict(roi=list(rect),screen=list(ap.scr.get_screen_size()),
                        ship=str(getattr(ap,'current_ship_type','unknown')),fov=getattr(ap,'ver_fov',None),
                        horizontal_fov=getattr(ap,'hor_fov',None),speed=str(getattr(ap,'speed_demand','')),
                        phase=str(getattr(ap,'ap_state','')),fsd_owned=bool(self.afc.early.owned)),
                        self.afc.options.get('ahc_limit_mb',128))
                except Exception as exc:
                    self.ahc.error=str(exc)[:160]
            hz=self.afc.performance.preview_hz(enabled=True) if self.afc else 2.5
            if hz<=0:return
            now=time.monotonic()
            for cache,enabled in ((self.web_frames,web),(self.frames,native)):
                previous=cache.get(kind)
                if enabled and (not previous or now-previous[0]>=1/hz):
                    cache[kind]=(now,image.copy(),boxes)
        except Exception as exc:
            # Rate-limited diagnostics, no influence on control.
            now=time.monotonic()
            if now-getattr(self,'publish_error_at',-1e9)>30:
                self.publish_error_at=now
                import logging
                logging.getLogger(__name__).warning('Recognition preview/collection: %s',exc)

    def publish_decision(self, result):
        if self.enabled:
            try:
                self.decision = (time.monotonic(), dict(result) if result else None)
            except Exception:
                pass

    def open(self):
        try:
            if self.window is not None and self.window.winfo_exists():
                if self.enabled:
                    remote=bool(getattr(getattr(getattr(self,'remote',None),'mirror',None),'busy',False))
                    if not remote:
                        self.web_created=False
                    self.window.deiconify();self.window.lift()
                    return
                self.close()
            self._open_window()
        except Exception as exc:
            logging.getLogger(__name__).exception('Live Vision opening failed')
            try:self.close()
            except Exception:
                try:
                    if self.window:self.window.destroy()
                except Exception:pass
                self.window=None;self.enabled=False
            from tkinter import messagebox
            messagebox.showerror('Live Vision',str(exc),parent=self.root)

    def _open_window(self):
        self.frames = {}
        self.preview_metrics={}
        self.decision = None
        self.drawn = {}
        self.photos = {}
        self.window = tk.Toplevel(self.root)
        self.web_created=bool(getattr(getattr(getattr(self,'remote',None),'mirror',None),'busy',False))
        w = self.window
        w.title(self.root.title()+' - Live Vision & Curves')
        self.restore_geometry(w,'vision_compact','680x900')
        w.minsize(600,480)
        w.protocol('WM_DELETE_WINDOW', self.close)
        w.update_idletasks()
        width=max(600,min(w.winfo_screenwidth()-40,max(600,w.winfo_width())))
        height=max(480,min(w.winfo_screenheight()-100,max(480,w.winfo_height())))
        w.geometry(f'{width}x{height}')
        top=ttk.Frame(w);top.pack(fill='x',padx=10,pady=4)
        ttk.Label(top,text='Live Vision / Diagnostics',font=('Segoe UI',11,'bold')).pack(side='left')
        self.diagnostics_button=ttk.Button(top,text='Show diagnostics',command=self.toggle_diagnostics);self.diagnostics_button.pack(side='right')
        self.diagnostics_visible=False;self.diagnostic_refresh={};self.control=None;self.stats_window=None
        self.diagnostic_width=min(640,max(300,w.winfo_screenwidth()-660))
        self.diagnostics=ttk.Frame(w,width=self.diagnostic_width);self.diagnostics.pack_propagate(False)
        self.diagnostic_tabs=ttk.Notebook(self.diagnostics);self.diagnostic_tabs.pack(fill='both',expand=True)
        self.diagnostic_pages={}
        self.vision_host=ttk.Frame(w);self.vision_host.pack(side='left',fill='both',expand=True)
        self.main_wrap=[]
        w=self.scroll_panel(self.vision_host,compact=True)
        def wrap(widget,fraction=1.,margin=30):
            self.main_wrap.append((widget,fraction,margin));return widget
        wrap(ttk.Label(w, text='Actual KI input | Place this window on a monitor outside the game.',
                  wraplength=550)).pack(fill='x', padx=8, pady=(5,2))
        status_row=ttk.Frame(w);status_row.pack(fill='x',padx=10,pady=4)
        # Fixed six-line viewport: changing text/wrapping must never move the flight tiles.
        status_view=ttk.Frame(status_row);status_view.pack(fill='x')
        self.status=tk.Text(status_view,height=6,width=1,wrap='word',font='TkDefaultFont',
                            bg='#1c1c1c',fg='#eeeeee',relief='flat',bd=0,highlightthickness=0,
                            padx=2,pady=2,takefocus=False,exportselection=False)
        status_scroll=ttk.Scrollbar(status_view,orient='vertical',command=self.status.yview)
        self.status.configure(yscrollcommand=status_scroll.set)
        status_scroll.pack(side='right',fill='y')
        self.status.pack(side='left',fill='both',expand=True)
        self.status_text=None
        self.set_status_text('Waiting for Align to Target / FSD Assist ...')
        if self.afc:
            self.auto_recovery_label=wrap(tk.Label(status_row,text='AUTO RECOVERY  0',bg='#282020',fg='#b68c8c',font=('Segoe UI',10,'bold'),anchor='center',wraplength=550));self.auto_recovery_label.pack(fill='x',pady=2)
            timers=ttk.Frame(w); timers.pack(fill='x',padx=10,pady=(0,4))
            for i in range(6): timers.columnconfigure(i,weight=1,uniform='timer')
            # Real frames with independent title and value; no LabelFrame label cuts into borders.
            def tile(row,col,title,span=3):
                frame=tk.Frame(timers,bg='#1c1c1c',highlightbackground='#60646b',highlightthickness=1,bd=0)
                frame.grid(row=row,column=col,columnspan=span,sticky='nsew',padx=3,pady=1)
                tk.Label(frame,text=title,bg='#1c1c1c',fg='#c9cdd2',font=('Segoe UI',10,'bold')).pack(pady=(3,0))
                value=tk.Label(frame,text='--:--',bg='#1c1c1c',fg='#f1f1f1',font=('Consolas',17,'bold'))
                value.pack(fill='x',padx=6,pady=(0,3)); return value
            self.active_timer=tile(0,0,'SESSION ACTIVE TIME',6)
            self.system_timer=tile(1,0,'TIME IN SYSTEM',2); self.fsd_timer=tile(1,2,'FSD IN',2); self.fsd_indicator=tile(1,4,'FSD STATUS',2)
            self.fsd_indicator.configure(font=('Segoe UI',12,'bold'),text='UNKNOWN',fg='#858585')
            self.min_timer=tile(2,0,'MIN TIME (SESSION)',2);self.avg_timer=tile(2,2,'AVG TIME (SESSION)',2);self.max_timer=tile(2,4,'MAX TIME (SESSION)',2)
            self.min_timer.configure(fg='#55db91');self.max_timer.configure(fg='#ef7373')
            self.jump_bars=tk.Canvas(timers,bg='#1c1c1c',width=1,height=82,highlightthickness=1,highlightbackground='#60646b');self.jump_bars.grid(row=3,column=0,columnspan=6,sticky='ew',padx=3,pady=2)
            self.eta_timer=tile(4,0,'ETA TO DESTINATION',6)
            self.eta_timer.configure(text='--:--:--',fg='#ffab53')
            route=ttk.Frame(timers); route.grid(row=5,column=0,columnspan=6,sticky='ew',padx=3,pady=2)
            self.route_label=wrap(ttk.Label(route,text='Route unavailable',anchor='w',wraplength=550));self.route_label.pack(fill='x')
            self.route_progress=ttk.Progressbar(route,mode='determinate',maximum=100);self.route_progress.pack(fill='x',pady=2)
            watchdog=tk.Frame(timers,bg='#1c1c1c',highlightbackground='#60646b',highlightthickness=1,bd=0)
            watchdog.grid(row=6,column=0,columnspan=6,sticky='ew',padx=3,pady=3)
            tk.Label(watchdog,text='WATCHDOG STATISTICS - CURRENT SESSION',bg='#1c1c1c',fg='#c9cdd2',font=('Segoe UI',10,'bold')).grid(row=0,column=0,columnspan=4,pady=(3,0))
            self.watchdog_values={}
            for i,(key,label,color) in enumerate((('watchdog_starts','Starts','#f1f1f1'),('watchdog_expired','Expired','#ffab53'),('watchdog_success','Completed','#55db91'),('watchdog_failed','Failed','#ef7373'))):
                watchdog.columnconfigure(i,weight=1,uniform='wd'); cell=tk.Frame(watchdog,bg='#1c1c1c');cell.grid(row=1,column=i,sticky='ew')
                self.watchdog_values[key]=tk.Label(cell,text='0',font=('Consolas',17,'bold'),bg='#1c1c1c',fg=color);self.watchdog_values[key].pack()
                tk.Label(cell,text=label,bg='#1c1c1c',fg='#c9cdd2').pack(pady=(0,3))
            self.timer_state=wrap(ttk.Label(timers,text='Waiting for straight flight',wraplength=550)); self.timer_state.grid(row=7,column=0,columnspan=6,sticky='w')
            actions=ttk.Frame(timers);actions.grid(row=8,column=0,columnspan=6,sticky='ew')
            self.stats_label=wrap(ttk.Label(actions,text='Flight statistics',wraplength=550));self.stats_label.pack(fill='x',padx=3)
            action_buttons=ttk.Frame(actions);action_buttons.pack(fill='x')
            ttk.Button(action_buttons,text='Reset statistics',command=self.reset_stats).pack(side='right',padx=3)
            ttk.Button(action_buttons,text='Flight statistics',command=self.open_statistics).pack(side='right',padx=3)
            if getattr(self,'remote',None): ttk.Button(action_buttons,text='Remote / Web',command=self.remote_settings).pack(side='right',padx=3)
            self.warning_label=ttk.Label(timers,text='FSD warning: no sample');self.warning_label.grid(row=9,column=0,columnspan=6,sticky='w',padx=3)
            self.warn_render_stamp=None
        if self.afc:
            perf=ttk.Frame(w); perf.pack(fill='x',padx=10,pady=(0,3))
            self.preview_enabled_var=tk.BooleanVar(value=self.afc.options.get('preview_enabled',True))
            def toggle_preview():
                self.afc.set_option('preview_enabled',self.preview_enabled_var.get())
                enabled=self.afc.options.get('preview_enabled',True)
                self.preview_enabled_var.set(enabled)
                # Resolution and FPS are also shared by independent web previews.
                for widget in (cb,cb2):widget.configure(state='readonly')
                if not enabled:
                    self.frames.clear();self.drawn.clear();self.photos.clear();self.preview_metrics.clear();self.warn_render_stamp=None
                    for info,canvas in self.widgets.values():canvas.delete('all');info.configure(text='Preview disabled')
                    self.warning_label.configure(image='',text='FSD preview disabled')
                    self.preview_info.configure(text='Preview disabled; recognition active')
                self.sync_preview_layout()
            native_preview=ttk.Checkbutton(perf,text='Enable preview',variable=self.preview_enabled_var,command=toggle_preview)
            native_preview._afc_web_hidden=True
            native_preview.pack(side='left',padx=(0,6))
            ttk.Label(perf,text='Resolution:').pack(side='left')
            self.preview_var=tk.StringVar(value=str(self.afc.options['preview_percent']))
            cb=ttk.Combobox(perf,textvariable=self.preview_var,values=('25','50','75','100'),width=5,state='readonly'); cb.pack(side='left',padx=4)
            cb.bind('<<ComboboxSelected>>',lambda _:self.afc.set_option('preview_percent',self.preview_var.get()))
            ttk.Label(perf,text='%   FPS:').pack(side='left')
            self.preview_fps_var=tk.StringVar(value=str(self.afc.options['preview_fps']))
            cb2=ttk.Combobox(perf,textvariable=self.preview_fps_var,values=('1','2.5','5'),width=5,state='readonly'); cb2.pack(side='left',padx=4)
            cb2.bind('<<ComboboxSelected>>',lambda _:self.afc.set_option('preview_fps',self.preview_fps_var.get()))
            self.preview_info=wrap(ttk.Label(w,text='Recognition unchanged',wraplength=550)); self.preview_info.pack(fill='x',padx=10,pady=2)
            if not self.preview_enabled_var.get():self.preview_info.configure(text='Native preview disabled; recognition active')
        source=getattr(getattr(self.afc.ap,'scr',None),'capture_source',None) if self.afc else None
        if source:
            from EDAPCapture import LABELS
            bar=ttk.Frame(w);bar.pack(fill='x',padx=10,pady=(0,3))
            ttk.Label(bar,text='Capture Method:').pack(side='left')
            self.capture_var=tk.StringVar(value=LABELS[source.method])
            self.capture_combo=ttk.Combobox(bar,textvariable=self.capture_var,values=tuple(LABELS.values()),width=27,state='readonly');self.capture_combo.pack(side='left',padx=4)
            self.capture_combo.bind('<<ComboboxSelected>>',self.change_capture)
            self.capture_info=wrap(ttk.Label(w,text='',wraplength=550));self.capture_info.pack(fill='x',padx=10,pady=2)
            self.update_capture()
        self.preview_host=ttk.Frame(w);self.preview_host._afc_web_hidden=True;self.preview_host.pack(fill='x',padx=8,pady=2)
        self.preview_anchor=ttk.Frame(w,height=1);self.preview_anchor.pack(fill='x')
        body = self.preview_body=ttk.Frame(self.preview_host,height=210,width=1)
        body.pack(fill='x',padx=0,pady=2);body.grid_propagate(False)
        body.columnconfigure(0, weight=1,uniform="afcimages")
        body.columnconfigure(1, weight=2,uniform="afcimages")
        body.rowconfigure(0, weight=1)
        self.widgets = {}
        for col, kind in enumerate(('compass', 'target')):
            frame = ttk.LabelFrame(body, text=kind.upper())
            frame.grid(row=0, column=col, sticky='nsew', padx=4)
            info = wrap(tk.Label(frame, text='No input yet', height=2, width=1, anchor='nw',justify='left',wraplength=150),1/3 if col==0 else 2/3,36)
            info.pack(fill='x', padx=6, pady=4)
            canvas = tk.Canvas(frame, bg='#15191f', highlightthickness=0, width=1, height=1)
            canvas.pack(fill='both', expand=True)
            self.widgets[kind] = (info, canvas)
        self.preview_legend=wrap(ttk.Label(self.preview_host,text='Green: compass / target | Yellow: navpoint | Orange: behind / occluded. Model inputs update during recognition.',wraplength=550))
        self.preview_legend.pack(fill='x',padx=2,pady=2)
        self.sync_preview_layout()
        if self.afc:
            controls = ttk.Frame(w)
            controls.pack(fill='x', padx=10, pady=(0,3))
            self.smooth_var = tk.BooleanVar(value=self.afc.options['smooth'])
            self.early_var = tk.BooleanVar(value=self.afc.options['early_fsd'])
            ttk.Checkbutton(controls,text='Smooth curves',variable=self.smooth_var,
                            command=lambda:self.afc.set_option('smooth',self.smooth_var.get())).pack(side='left',padx=(0,8))
            self.early_btn=ttk.Checkbutton(controls,text='Early FSD (experimental)',variable=self.early_var,
                            command=lambda:self.afc.set_option('early_fsd',self.early_var.get()))
            self.early_btn.pack(side='left')
            ttk.Button(controls,text='FSD Control',command=self.open_control).pack(side='left',padx=8)
            self.curves_button=ttk.Button(w,text='Show adaptive steering curves',command=self.toggle_curves);self.curves_button.pack(fill='x',padx=10,pady=4)
            self.curve_host=ttk.Frame(w)
            self.curves_visible=False
            profile_row=ttk.Frame(self.curve_host);profile_row.pack(fill='x',padx=10)
            self.profile_var=tk.StringVar(value='Auto')
            ttk.Combobox(profile_row,textvariable=self.profile_var,values=('Auto','SCSpeed0','SCSpeed50','SCSpeed100','Speed0','Speed50','Speed100'),width=13,state='readonly').pack(side='right')
            ttk.Label(profile_row,text='View profile:').pack(side='right',padx=5)
            self.curve_status=wrap(tk.Label(self.curve_host,text='',width=1,anchor='w',justify='left',wraplength=550))
            self.curve_status.pack(fill='x',padx=10,pady=2)
            charts=ttk.Frame(self.curve_host); charts.pack(fill='x',padx=8,pady=4)
            self.curve_widgets={}; self.curve_quality={}; self.curve_signature=None
            for i,(axis,label) in enumerate((('yaw','Yaw'),('pit','Pitch'),('roll','Roll (reference)'))):
                charts.columnconfigure(i,weight=1,uniform='curves')
                frame=ttk.LabelFrame(charts,text=label); frame.grid(row=0,column=i,sticky='nsew',padx=4)
                canvas=tk.Canvas(frame,bg='#15191f',height=95,width=1,highlightthickness=0)
                canvas.pack(fill='x',expand=True)
                self.curve_widgets[axis]=canvas
                self.curve_quality[axis]=tk.Label(frame,text='Waiting for paired samples',width=1,anchor='nw',justify='left',wraplength=150); self.curve_quality[axis].pack(fill='x')
            wrap(ttk.Label(self.curve_host,text='Grey: reference | Orange: learned | Green: fit | Blue: samples | White: last command. Roll is reference only.',wraplength=550)).pack(fill='x',padx=10,pady=3)
            self.set_curves_visible(self.geometries.get('vision_curves_visible') is True,persist=False)
        if self.afc:
            for name,builder in (('FSD',self.build_control),('Performance',self.build_performance),('Stats',self.build_statistics),('Health',self.build_health),('AHC',self.build_ahc),('Logs',self.build_logs)):
                page=ttk.Frame(self.diagnostic_tabs);self.diagnostic_tabs.add(page,text=name);self.diagnostic_pages[name]=page
                try:builder(self.scroll_panel(page))
                except Exception as exc:
                    logging.getLogger(__name__).exception('Live Vision diagnostics page %s failed',name)
                    self.diagnostic_refresh.pop(name,None)
                    for child in page.winfo_children():child.destroy()
                    ttk.Label(page,text='Cannot open '+name+': '+str(exc),wraplength=460).pack(fill='x',padx=8,pady=8)
                    ttk.Button(page,text='Reopen Live Vision',command=lambda:(self.close(),self.open())).pack(anchor='w',padx=8)
            self.diagnostic_tabs.bind('<<NotebookTabChanged>>',lambda _:self.refresh_diagnostics(force=True))
        else:self.diagnostics_button.configure(state='disabled')
        self.enabled = True
        self.tick()

    def sync_preview_layout(self):
        visible=not self.afc or self.afc.options.get('preview_enabled',True)
        if not hasattr(self,'preview_host'):return
        if visible:
            if not self.preview_host.winfo_manager():self.preview_host.pack(fill='x',padx=8,pady=2,before=self.preview_anchor)
        else:self.preview_host.pack_forget()

    def set_curves_visible(self,visible,persist=True):
        self.curves_visible=bool(visible)
        if visible:
            self.curve_host.pack(fill='x',padx=0,pady=2)
            self.curve_signature=None
        else:self.curve_host.pack_forget()
        self.curves_button.configure(text='Hide adaptive steering curves' if visible else 'Show adaptive steering curves')
        self.geometries['vision_curves_visible']=self.curves_visible
        if persist:
            try:atomic_json(self.window_settings,self.geometries)
            except (OSError,ValueError):pass

    def toggle_curves(self):self.set_curves_visible(not self.curves_visible)

    def change_capture(self,event=None):
        from EDAPCapture import LABELS,idle
        ap=self.afc.ap;source=ap.scr.capture_source
        if not idle(ap):
            self.capture_var.set(LABELS[source.method]);return
        method=next(k for k,v in LABELS.items() if v==self.capture_var.get())
        try:
            source.select(method)
            self.afc.log('Capture Method: '+LABELS[source.method])
        except Exception as exc:
            self.afc.log('Capture Method failed: '+str(exc))
            from tkinter import messagebox
            messagebox.showerror('Capture Method',str(exc),parent=self.window)
        self.capture_var.set(LABELS[source.method]);self.update_capture()

    def update_capture(self):
        from EDAPCapture import LABELS,idle
        source=getattr(getattr(self.afc.ap,'scr',None),'capture_source',None)
        if not source or not hasattr(self,'capture_combo'):return
        s=source.status();self.capture_combo.configure(state='readonly' if idle(self.afc.ap) else 'disabled')
        if s.get('recovering'):text='WGC recovering – requesting fresh frame'
        elif s['method']=='WGC':text=f"{'Active' if s['ok'] else 'Unavailable'} | {s['fps']} FPS | Age {s['age_ms']} ms" if s['ok'] else 'WGC unavailable – see log / select MSS'
        else:text='Monitor capture' + (' | Settings error' if s.get('error') else '')
        self.capture_info.configure(text=text)

    def close(self):
        self.enabled = False
        if self.timer is not None:
            self.root.after_cancel(self.timer)
            self.timer = None
        if self.window is not None:
            if self.diagnostics_visible and getattr(self,'compact_geometry',None):
                self.geometries['vision_compact']=self.compact_geometry
                try:atomic_json(self.window_settings,self.geometries)
                except (OSError,ValueError):pass
            else:self.save_geometry(self.window,'vision_compact')
            self.diagnostics_visible=False;self.diagnostic_refresh={};self.control=None;self.stats_window=None
            self.window.destroy()
            self.diagnostics=None
        self.window = None
        self.frames = {}
        self.photos = {}
        self.main_wrap=[]

    def draw_curves(self):
        if not self.afc or not self.curve_widgets: return
        a=self.afc; e=a.early
        self.smooth_var.set(a.options['smooth']); self.early_var.set(a.options['early_fsd'])
        self.early_btn.configure(state='normal')
        if not self.curves_visible:return
        self.curve_status.configure(text=f"{a.ap.current_ship_type} / {a.ap.speed_demand} | "
            f"{a.data['accepted']} valid / {a.data['rejected']} rejected / {a.data['updates']} updates | "
            f"Yaw gain {a.gains['yaw']:.2f} / Pitch gain {a.gains['pit']:.2f} | FSD: {e.reason}")
        speed=self.profile_var.get()
        snapshot=a.snapshot(None if speed=='Auto' else speed)
        # Roll is not adaptively fitted in this build.
        snapshot['roll']['active']=snapshot['roll']['raw']
        sig=repr(snapshot)+str([self.canvas_size(c,500,95) for c in self.curve_widgets.values()])
        if sig==self.curve_signature: return
        self.curve_signature=sig
        for axis,d in snapshot.items():
            c=self.curve_widgets[axis]; c.delete('all')
            w,h=self.canvas_size(c,500,95)
            if w<80: continue
            raw=curve_points(d['raw']); fit=curve_points(d['active']); ref=curve_points(d['reference']); samples=d['samples']; last=d['last']
            q=d['quality']; u=d['update']; summary='Reference saved at first use' if ref else 'Reference not recorded yet'
            if q:
                r=sum(x['reference_error'] for x in q)/len(q); act=sum(x['active_error'] for x in q)/len(q)
                summary=f'Prediction MAE: {r:.2f}° → {act:.2f}° (n={len(q)})\nResidual: {median(x["residual"] for x in q):.2f}° median | Overshoot: {sum(x["overshoot"] for x in q)}/{len(q)}'
            if u: summary+=f'\nLast: {u["angle"]:g}° {u["old"]:.2f} → {u["new"]:.2f} °/s'
            self.curve_quality[axis].configure(text=summary,wraplength=max(80,w-8))
            if not raw:
                c.create_text(w/2,h/2,text='No profile',fill='#c8c8c8'); continue
            xmax=max(60.,max(x for x,y in raw+ref+samples),last['angle'] if last else 0)
            ymax=max(10.,max(y for x,y in raw+fit+ref+samples),last['rate'] if last else 0)*1.12
            x0,y0=35,h-25; x1,y1=w-10,10
            xy=lambda x,y:(x0+x/xmax*(x1-x0),y0-y/ymax*(y0-y1))
            for j in range(4):
                val=ymax*j/3; _,yy=xy(0,val)
                c.create_line(x0,yy,x1,yy,fill='#343b43'); c.create_text(x0-4,yy,text=f'{val:.0f}',anchor='e',fill='#b7bdc6',font=('Segoe UI',8))
            for j in range(5):
                xx,_=xy(xmax*j/4,0); c.create_text(xx,y0+10,text=f'{xmax*j/4:.0f}°',fill='#b7bdc6',font=('Segoe UI',8))
            for points,color in ((ref,'#929ba7'),(raw,'#ffab53'),(fit,'#55db91')):
                if not points: continue
                # Extend by clamping, matching AFC rate_at; no polynomial overshoot.
                line=[xy(0,points[0][1])]+[xy(x,y) for x,y in points]+[xy(xmax,points[-1][1])]
                c.create_line(*[v for pair in line for v in pair],fill=color,width=2,dash=(5,4) if color=='#929ba7' else ())
                for x,y in points:
                    xx,yy=xy(x,y); c.create_oval(xx-2,yy-2,xx+2,yy+2,fill=color,outline='')
            for x,y in samples:
                xx,yy=xy(x,y); c.create_oval(xx-3,yy-3,xx+3,yy+3,outline='#53c5ff',width=2)
            if last:
                xx,yy=xy(last['angle'],last['rate']); c.create_oval(xx-4,yy-4,xx+4,yy+4,outline='white',width=2)
                c.create_text(x1,y1,text=f"last {last['angle']:.1f}° / {last['rate']:.1f}°/s",anchor='ne',fill='white',font=('Segoe UI',8))

    def remote_settings(self):
        from tkinter import messagebox
        import socket
        remote=self.remote; w=tk.Toplevel(self.root);w.title('AFC Remote / Web')
        enabled=tk.BooleanVar(value=remote.http is not None); port=tk.StringVar(value=str(remote.port))
        ttk.Checkbutton(w,text='Enable web control (private LAN / VPN)',variable=enabled).pack(padx=12,pady=8,anchor='w')
        ttk.Label(w,text='Port (1024–65535):').pack(anchor='w',padx=12)
        ttk.Entry(w,textvariable=port).pack(padx=12,fill='x')
        tray=getattr(remote.gui,'tray',None)
        start_hidden=tk.BooleanVar(value=bool(tray and tray.start_hidden))
        ttk.Checkbutton(w,text='Start in tray (desktop can be restored)',variable=start_hidden).pack(padx=12,anchor='w')
        from EDAPRemote import local_hostnames
        try: ips=sorted(set(socket.gethostbyname_ex(socket.gethostname())[2]))
        except OSError: ips=[]
        info=ttk.Label(w,text='Private LAN / VPN only. No port forwarding.\n'+('\n'.join('http://'+ip+':'+str(remote.port) for ip in sorted(set(ips)|local_hostnames())) or 'Use the PC IP address.'),wraplength=440);info.pack(padx=12,pady=8)
        def apply():
            try:
                remote.configure(enabled.get(),port.get())
                if tray:tray.configure(start_hidden.get())
                w.destroy()
            except Exception as exc: messagebox.showerror('AFC Remote',str(exc),parent=w)
        ttk.Button(w,text='Apply',command=apply).pack(pady=10)

    def build_statistics(self,w):
        self.stats_window=w
        self.statistics_summary=ttk.Label(w,text='',justify='left'); self.statistics_summary.pack(fill='x',padx=10,pady=8)
        self.statistics_charts=[]
        for title in ('Jump interval (seconds) | orange: raw, green: last 10 mean','Alignment phase after star avoidance (seconds) | successful returns','Adaptive yaw/pitch pulses per alignment phase'):
            ttk.Label(w,text=title).pack(anchor='w',padx=10)
            c=tk.Canvas(w,bg='#15191f',height=125,highlightthickness=0);c.pack(fill='both',expand=True,padx=10,pady=(2,8));self.statistics_charts.append(c)
        self.history_table=ttk.Treeview(w,columns=('time','duration','refuel','flight','wd','origin','system'),show='headings',height=5)
        for k,title,width in (('time','Arrival',135),('duration','Duration',75),('refuel','Refuel',75),('flight','Net flight',75),('wd','WD',55),('origin','From',200),('system','To',220)):
            self.history_table.heading(k,text=title);self.history_table.column(k,width=width)
        self.history_table.pack(fill='x',padx=10);self.history_table_sig=None
        ttk.Label(w,text='History begins with 0.1.9; refuel data starts with 0.1.11. Up to 1,000 full intervals and 1,000 start legs (*).\nStart legs excluded from jump averages. Net flight excludes dedicated refuel attempt time, not incidental scooping. Alignment excludes tanking/hyperspace.').pack(anchor='w',padx=10,pady=4)
        self.diagnostic_refresh['Stats']=self.update_statistics
    def close_statistics(self):
        self.stats_window=None
    def update_statistics(self):
        self.stats_job=None
        if not self.stats_window:return
        try:
            st=self.afc.stats.snapshot();hist,align=self.afc.stats.histories(); vals=[x['seconds'] for x in hist]; av=[sum(vals[max(0,i-9):i+1])/min(i+1,10) for i in range(len(vals))]
            fmt=duration
            records=sorted(hist+self.afc.stats.first_leg_history(),key=lambda x:x['time']);sig=(len(records),records[-1]['time'] if records else None)
            if sig!=self.history_table_sig:
                self.history_table_sig=sig;self.history_table.delete(*self.history_table.get_children())
                for x in reversed(records):self.history_table.insert('', 'end',values=(datetime.fromtimestamp(x['time']).strftime('%d.%m. %H:%M:%S'),fmt(x['seconds'])+(' *' if x.get('partial') else ''),('Yes '+fmt(x['refuel_seconds']) if x.get('refuel') else 'Try '+fmt(x['refuel_seconds']) if x.get('refuel_attempt') else 'No' if 'refuel_seconds' in x else '--'),fmt(x['seconds']-x['refuel_seconds']) if 'refuel_seconds' in x else '--','Yes' if x.get('watchdog') else 'No' if 'watchdog' in x else '--',x.get('origin','--'),x.get('system','--')))
            self.statistics_summary.configure(text=f"All: {fmt(st['average_seconds'])} | Last 10: {fmt(st['recent10_seconds'])} | Last 50: {fmt(st['recent50_seconds'])} | Median (history): {fmt(st['median_seconds'])}\nJump intervals: {st['interval_count']} total / {len(hist)} stored | Alignment phases: {len(align)} stored\nAVG FLIGHT (measured {st['refuel_measured_count']}): {fmt(st['flight_average_seconds'])} | Lifetime active: {duration(st['active_seconds'],True)} | Lifetime watchdog: {st['watchdog_starts']} / {st['watchdog_expired']} / {st['watchdog_success']} / {st['watchdog_failed']}\nLifetime Auto Recovery: {st['auto_recovery_attempts']} attempts / {st['auto_recovery_success']} recovered / {st['auto_recovery_failed']} failed")
            for c,series in zip(self.statistics_charts,[(vals,av),([x['seconds'] for x in align],),([x['pulses'] for x in align],)]):
                c.delete('all'); w,h=self.canvas_size(c,500,125);n=len(series[0]);
                if w<60 or h<40 or not n:
                    c.create_text(max(40,w/2),max(20,h/2),text='Waiting for new measurements',fill='#aaa'); continue
                ymax=max(1,max(max(v) for v in series))*1.1
                for i in range(4):
                    yy=h-22-(h-32)*i/3;c.create_line(40,yy,w-10,yy,fill='#343b43');c.create_text(35,yy,text=f'{ymax*i/3:.0f}',anchor='e',fill='#aaa')
                for values,color in zip(series,('#ffab53','#55db91')):
                    coords=[(40+(w-52)*i/max(1,n-1),h-22-(h-32)*v/ymax) for i,v in enumerate(values)]
                    if n>1:c.create_line(*[z for xy in coords for z in xy],fill=color,width=2)
                    else:
                        xx,yy=coords[0];c.create_oval(xx-3,yy-3,xx+3,yy+3,fill=color,outline='')
                c.create_text(w-10,h-8,text=f'{n} records',anchor='e',fill='#aaa')
        finally:
            pass

    def draw_jump_bars(self,st):
        c=self.jump_bars;w,h=self.canvas_size(c,500,82);vals=st['session_recent_intervals'];avg=st['session_average_seconds']
        refuel=st['session_recent_refuel'];wd=st['session_recent_watchdog'];partial=st['session_recent_partial'];sig=(w,h,tuple(vals),tuple(refuel),tuple(st['session_recent_refuel_ok']),tuple(wd),tuple(partial),avg)
        if sig==getattr(self,'jump_bar_sig',None):return
        self.jump_bar_sig=sig;c.delete('all')
        c.create_text(5,9,text='LAST 10 JUMPS | Latest left | Blue: REFUEL / TRY | Purple: WD | *: Start leg',anchor='w',fill='#c9cdd2',font=('Segoe UI',9))
        if not vals or w<100:
            c.create_text(w/2,h/2,text="Waiting for first jump",fill="#999");return
        ymax=max(max(vals),avg or 0,1);base=h-15;space=(w-12)/10;scale=max(1,base-20)/ymax
        for i,v in enumerate(vals):
            x=6+i*space; color='#888888' if partial[i] else '#55bd85' if avg is None or v<=avg else '#dba747' if v<=avg*1.2 else '#e56b65'
            c.create_rectangle(x+3,base-v*scale,x+space-3,base,fill=color,outline='')
            r=refuel[i] if i<len(refuel) else None
            if r is not None:
                c.create_rectangle(x+3,base-v*scale,x+space-3,base-v*scale+max(1,r*scale),fill='#387ec4',outline='')
                c.create_text(x+space/2,max(24,base-v*scale+8),text='REFUEL' if st['session_recent_refuel_ok'][i] else 'TRY',fill='#fff',font=('Segoe UI',7,'bold'))
                if r*scale>=24:c.create_text(x+space/2,base-v*scale+19,text='+'+duration(r),fill='#fff',font=('Consolas',8))
            if wd[i]:
                y=max(base-v*scale,base-15)
                c.create_rectangle(x+3,y,x+space-3,base,fill='#9560cf',outline='')
                c.create_text(x+space/2,(y+base)/2,text='WD',fill='#fff',font=('Segoe UI',8,'bold'))
            if i==0:c.create_rectangle(x+3,base-v*scale,x+space-3,base,outline='#eee',width=1)
            c.create_text(x+space/2,h-7,text=duration(v)+('*' if partial[i] else ''),fill='#ddd',font=('Consolas',9))
        if avg:c.create_line(5,base-avg*scale,w-5,base-avg*scale,fill='#eee',dash=(4,3))

    def reset_stats(self):
        from tkinter import messagebox
        if messagebox.askyesno('AFC','Delete ALL lifetime and session flight statistics? Learning data remain unchanged.',parent=self.window): self.afc.stats.reset()

    def update_timers(self,now,display=None):
        if not self.enabled or not self.window or not self.visible(self.window):return
        display=display or flight_display(self.afc)
        elapsed,left,state=self.afc.early.timer_snapshot(now)
        if self.afc.star_recovery.active:
            left=self.afc.star_recovery.left;state='STAR RECOVERY: '+self.afc.star_recovery.state
        def fmt(v): return '--:--' if v is None else f'{v//60:02d}:{v%60:02d}'
        self.system_timer.configure(text=display['system_time'])
        self.fsd_indicator.configure(text=display['fsd']['label'],fg=display['fsd']['color'])
        self.fsd_timer.configure(text=fmt(left),fg='#bc6d00' if left is not None and left<30 else '#188642' if left is not None else '#777777')
        recovery_left=self.afc.early.recovery_left(now)
        recovery_status=(' | Recovery: '+fmt(recovery_left)) if recovery_left is not None else (' | Recovery: unlimited' if self.afc.early.forced and not self.afc.options['recovery_timeout_enabled'] else '')
        self.timer_state.configure(text=f'{state}{recovery_status} | Warning {self.afc.early.warn_score:.2f} ({self.afc.early.warn_ms:.0f} ms) | Recognition {getattr(self.afc,"recognition_ms",0):.0f} ms')
        st=display['stats']; avg=st['session_average_seconds']
        r=self.afc.auto_recovery.snapshot(); n=st['auto_recovery_session']['auto_recovery_attempts']; alarm=r['emergency'] or r['failsafe']
        self.auto_recovery_label.configure(text=f"AUTO RECOVERY  {n}  |  {r['state']}"+(f"  {r['attempt']}/{r['limit']}" if alarm else ''),bg='#a31926' if alarm else '#282020',fg='#ffffff' if alarm else '#ef9999' if n else '#b68c8c')
        self.avg_timer.configure(text=duration(avg))
        self.active_timer.configure(text=duration(st['session_active_seconds'],True),fg='#55db91' if st['active'] else '#999999')
        self.min_timer.configure(text=duration(st['session_min_seconds']));self.max_timer.configure(text=duration(st['session_max_seconds']))
        self.draw_jump_bars(st)
        for key,widget in self.watchdog_values.items():widget.configure(text=str(int(st['watchdog_session'][key])))
        self.stats_label.configure(text=f"Jumps: {st['session_jumps']} | AVG FLIGHT: {duration(st['session_flight_average_seconds'])} | TOTAL ACTIVE: {duration(st['active_seconds'],True)}")
        eta=display['eta']
        seconds=eta['seconds']; self.eta_timer.configure(text=('≥ ' if eta['state']=='Current leg overdue' else '')+duration(seconds,True))
        remaining=eta['remaining']
        if remaining is None:
            self.route_progress['value']=0;self.route_label.configure(text=eta['state'])
        else:
            total=eta['total'];done=eta['completed'];self.route_progress['value']=100*done/max(1,total) if total is not None and done is not None else 0
            arrival=datetime.fromtimestamp(time.time()+seconds).strftime('%H:%M') if seconds is not None and eta['state']=='Estimate' else '--:--'
            self.route_label.configure(text=f"{done}/{total} jumps | " + f"Remaining: {remaining} | {eta['destination']} | Arrival: {arrival} | {eta['state']}" if total is not None else f"Remaining: {remaining} (Journal) | Arrival: {arrival} | {eta['state']}")

    def set_status_text(self,value):
        if value==self.status_text:return
        # Keep the manually selected scroll position, or the top for normal live use.
        top=self.status.yview()[0]
        self.status.configure(state='normal')
        self.status.delete('1.0','end');self.status.insert('1.0',value)
        self.status.configure(state='disabled')
        self.status.yview_moveto(top)
        self.status_text=value

    def tick(self):
        self.timer = None
        if not self.enabled or self.window is None:
            return
        try:
            if not self.visible(self.window): return
            self.draw_curves()
            if self.afc:self.update_capture()
            now = time.monotonic()
            if self.afc:
                warn=self.afc.early.warn_frame
                if not self.afc.options.get('preview_enabled',True) or self.web_created:
                    self.warning_label.configure(image='',text='FSD preview disabled')
                elif warn and now-warn[0]<4 and warn[0]!=self.warn_render_stamp:
                    ts,im,box,score=warn; self.warn_render_stamp=ts
                    view=im.copy()
                    if box: cv2.rectangle(view,box[:2],box[2:],(0,255,0) if score>=.78 else (0,160,255),2)
                    ih,iw=view.shape[:2]; sc=min(100/iw,50/ih)
                    view=cv2.resize(view,(max(1,round(iw*sc)),max(1,round(ih*sc))),interpolation=cv2.INTER_AREA)
                    ok,png=cv2.imencode('.png',view)
                    if ok:
                        self.photos['warning']=tk.PhotoImage(data=base64.b64encode(png.tobytes()).decode('ascii'),format='png')
                        self.warning_label.configure(image=self.photos['warning'],text=f'FSD {score:.0%}',compound='left')
                elif not warn or now-warn[0]>=4: self.warning_label.configure(image='',text='FSD warning: no fresh sample')
            decision = self.decision
            if decision:
                ts, d = decision
                age = now-ts
                if d:
                    selected = 'TARGET' if d.get('used_tar') else 'COMPASS' if d.get('used_nav') else 'UNKNOWN'
                    detail = f"Selected: {selected}  |  R {d.get('roll',0):.2f}  P {d.get('pit',0):.2f}  Y {d.get('yaw',0):.2f} deg"
                    if d.get('tar_occ'): detail += '  |  OCCLUDED'
                    if d.get('tar_behind'): detail += '  |  BEHIND'
                    if 'afc_gain' in d:
                        w = d.get('afc_widget')
                        widget = ('inside' if d.get('afc_inside') else 'outside') if w else 'not detected'
                        detail += f"\nAFC | widget: {widget} | gain {d['afc_gain']:.2f} | valid {d['afc_accepted']} / rejected {d['afc_rejected']} | updates {d['afc_updates']}"
                        if d.get('afc_conflict'): detail += ' | CONFLICT'
                        detail += '\n' + d.get('afc_detail','')
                else:
                    detail = 'No usable combined detection'
                self.set_status_text(f'{detail}  |  {age:.1f} s old' + (' (LAST SAMPLE)' if age > 2 else ''))
            for kind, (info, canvas) in self.widgets.items():
                if self.afc and (not self.afc.options.get('preview_enabled',True) or self.web_created):
                    if self.drawn.get(kind)!='disabled':canvas.delete('all');info.configure(text='Preview disabled');self.drawn[kind]='disabled'
                    continue
                snapshot = self.frames.get(kind)
                if snapshot is None:
                    continue
                ts, image, boxes = snapshot
                age = now-ts
                info.configure(text=f'{len(boxes)} match(es) | {age:.1f} s old' + (' (LAST SAMPLE)' if age > 2 else '') + '\n' + (' | '.join(f'{name}: {conf:.1%}' for name, conf, _ in boxes) or 'NO DETECTION'))
                cw, ch = self.canvas_size(canvas,280,150)
                percent=self.afc.options['preview_percent'] if self.afc else 100
                sig = (ts, cw, ch, percent)
                if cw < 10 or ch < 10 or self.drawn.get(kind) == sig:
                    continue
                self.drawn[kind] = sig
                ih, iw = image.shape[:2]
                scale = min(cw/iw, ch/ih, percent/100.)
                render_start=time.perf_counter()
                nw, nh = max(1, int(iw*scale)), max(1, int(ih*scale))
                view = cv2.resize(image, (nw, nh), interpolation=cv2.INTER_AREA if scale < 1 else cv2.INTER_LINEAR)
                ok, png = cv2.imencode('.png', view)
                if not ok:
                    continue
                photo = tk.PhotoImage(data=base64.b64encode(png.tobytes()).decode('ascii'), format='png')
                self.photos[kind] = photo
                self.preview_metrics[kind]=(nw,nh,(time.perf_counter()-render_start)*1000)
                canvas.delete('all')
                ox, oy = (cw-nw)/2, (ch-nh)/2
                canvas.create_image(ox, oy, image=photo, anchor='nw')
                if kind == 'target' and decision and decision[1] and decision[1].get('afc_widget'):
                    dot = decision[1]['afc_widget']
                    if abs(ts-decision[0]) < 1.0:
                        px,py = ox+dot['x']*nw/iw, oy+dot['y']*nh/ih
                        canvas.create_oval(px-5,py-5,px+5,py+5,outline='#5ad6ff',width=2)
                for name, conf, (l,t,r,b) in boxes:
                    x1,y1,x2,y2 = ox+l*nw/iw, oy+t*nh/ih, ox+r*nw/iw, oy+b*nh/ih
                    color = '#ff9c43' if name in ('target-occluded','navpoint-behind') else '#ffe16b' if name=='navpoint' else '#47eb9b'
                    canvas.create_rectangle(x1,y1,x2,y2,outline=color,width=2)
                    canvas.create_text(x1+2,max(oy,y1-15),text=f'{name} {conf:.0%}',anchor='nw',fill=color,font=('Segoe UI',10,'bold'))
        except Exception as exc:
            try:
                self.set_status_text(f'Viewer error: {exc}')
            except tk.TclError:
                pass
        finally:
            if self.enabled and self.window is not None:
                if self.afc and self.preview_metrics:
                    metrics=' | '.join(f'{k}: {w}x{h}, {ms:.1f}ms' for k,(w,h,ms) in self.preview_metrics.items())
                    self.preview_info.configure(text=metrics)
                    if time.monotonic()-self.preview_log_time>=30:
                        self.preview_log_time=time.monotonic()
                        self.afc.log('Live Vision preview: '+metrics+' (resize/PNG/Tk, not inference)')
                fps=self.afc.performance.preview_hz() if self.afc else 2.5
                self.timer = self.root.after(round(1000/fps) if fps>0 else 500, self.tick)
