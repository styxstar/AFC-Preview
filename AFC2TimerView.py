"""Native mission timer view reusing the 0.1.48 timer tiles, graphs and history.
The supervisor supplies only confirmed flight snapshots; no game/input imports.
"""
import tkinter as tk
from tkinter import ttk,messagebox
from datetime import datetime
import time
from types import SimpleNamespace
from EDAPFlightStats import duration

class TimerView:
    def __init__(self,w,reset):
        self.reset_callback=reset;self.packet=None;self.diagnostic_refresh={}
        self.tabs=ttk.Notebook(w);self.tabs.pack(fill='both',expand=True)
        timer=ttk.Frame(self.tabs);history=ttk.Frame(self.tabs)
        self.tabs.add(timer,text='Mission Timer');self.tabs.add(history,text='Flight statistics')
        self.fresh=ttk.Label(timer,text='Waiting for active flight computer');self.fresh.pack(fill='x',padx=10)
        self.auto_recovery_label=tk.Label(timer,text='AUTO RECOVERY  0',bg='#282020',fg='#b68c8c',font=('Segoe UI',10,'bold'),anchor='center');self.auto_recovery_label.pack(fill='x',padx=10,pady=2)
        self.arrival_recovery_label=tk.Label(timer,text='ARRIVAL RECOVERY | —',bg='#202a36',fg='#87bfff',font=('Segoe UI',10,'bold'),anchor='center',wraplength=600);self.arrival_recovery_label.pack(fill='x',padx=10,pady=2)
        from AFC2NativeUI import ScrollPage
        scroll=ScrollPage(timer);scroll.pack(fill="both",expand=True)
        w=scroll.content
        def wrap(widget,*args):return widget
        timers=ttk.Frame(w); timers.pack(fill='x',padx=10,pady=(0,4))
        for i in range(6): timers.columnconfigure(i,weight=1,uniform='timer')
        # Real frames with independent title and value; no LabelFrame label cuts into borders.
        def tile(row,col,title,span=3):
            frame=tk.Frame(timers,bg='#1c1c1c',highlightbackground='#60646b',highlightthickness=1,bd=0)
            frame.grid(row=row,column=col,columnspan=span,sticky='nsew',padx=3,pady=1)
            tk.Label(frame,text=title,bg='#1c1c1c',fg='#c9cdd2',font=('Segoe UI',11,'bold'),anchor='center').pack(fill='x',pady=(5,0))
            value=tk.Label(frame,text='--:--',bg='#1c1c1c',fg='#f1f1f1',font=('Consolas',22,'bold'),anchor='center')
            value.pack(fill='x',padx=6,pady=(0,5)); return value
        nav=tk.Frame(timers,bg='#1c1c1c',highlightbackground='#60646b',highlightthickness=1,bd=0)
        nav.grid(row=0,column=0,columnspan=6,sticky='ew',padx=3,pady=2)
        nav.columnconfigure(0,weight=4);nav.columnconfigure(1,weight=1)
        self.current_caption=tk.Label(nav,text="CURRENT SYSTEM",bg='#1c1c1c',fg='#c9cdd2',font=('Segoe UI',10,'bold'))
        self.current_caption.grid(row=0,column=0,columnspan=2,sticky='ew')
        self.current_system=tk.Label(nav,text="--",bg='#1c1c1c',fg='#55db91',font=('Segoe UI',18,'bold'),wraplength=550)
        self.current_system.grid(row=1,column=0,columnspan=2,sticky='ew',padx=3,pady=(0,4))
        ttk.Separator(nav).grid(row=2,column=0,columnspan=2,sticky='ew')
        for col,title in enumerate(("NEXT SYSTEM","STAR CLASS")):
            tk.Label(nav,text=title,bg='#1c1c1c',fg='#c9cdd2',font=('Segoe UI',9,'bold')).grid(row=3,column=col,sticky='ew')
        self.next_system=tk.Label(nav,text="--",bg='#1c1c1c',fg='#eeeeee',font=('Segoe UI',11,'bold'),wraplength=420)
        self.next_system.grid(row=4,column=0,sticky='ew',padx=3,pady=(0,4))
        self.star_class=tk.Label(nav,text="--",bg='#1c1c1c',fg='#fff4d0',font=('Segoe UI',11,'bold'))
        self.star_class.grid(row=4,column=1,sticky='ew',padx=3,pady=(0,4))
        self.active_timer=tile(1,0,'SESSION ACTIVE TIME',6)
        self.system_timer=tile(2,0,'TIME IN SYSTEM',2); self.fsd_timer=tile(2,2,'FSD IN',2); self.fsd_indicator=tile(2,4,'FSD STATUS',2)
        self.fsd_indicator.configure(font=('Segoe UI',15,'bold'),text='UNKNOWN',fg='#858585')
        self.min_timer=tile(3,0,'MIN TIME (SESSION)',2);self.avg_timer=tile(3,2,'AVG TIME (SESSION)',2);self.max_timer=tile(3,4,'MAX TIME (SESSION)',2)
        self.min_timer.configure(fg='#55db91');self.max_timer.configure(fg='#ef7373')
        self.jump_bars=tk.Canvas(timers,bg='#1c1c1c',width=1,height=160,highlightthickness=1,highlightbackground='#60646b');self.jump_bars.grid(row=4,column=0,columnspan=6,sticky='ew',padx=3,pady=2)
        self.jump_detail=tk.Label(timers,bg='#1c1c1c',fg='#c9cdd2',anchor='w',text='Hover a jump bar for details',font=('Segoe UI',9),wraplength=550)
        self.jump_detail.grid(row=12,column=0,columnspan=6,sticky='ew',padx=3)
        def hover(event):
            ids=self.jump_bars.find_withtag('current')
            self.jump_detail.configure(text=getattr(self.jump_bars,'_afc_item_details',{}).get(ids[0] if ids else None,'Hover a jump bar for details'))
        self.jump_bars.bind('<Motion>',hover)
        self.jump_bars.bind('<Leave>',lambda _:self.jump_detail.configure(text='Hover a jump bar for details'))
        self.eta_timer=tile(5,0,'ETA TO DESTINATION',6)
        self.eta_timer.configure(text='--:--:--',fg='#ffab53')
        route=ttk.Frame(timers); route.grid(row=6,column=0,columnspan=6,sticky='ew',padx=3,pady=2)
        self.route_label=wrap(ttk.Label(route,text='Route unavailable',anchor='w',wraplength=550));self.route_label.pack(fill='x')
        ttk.Style(route).configure('Mission.Horizontal.TProgressbar',thickness=15)
        self.route_progress=ttk.Progressbar(route,mode='determinate',maximum=100,style='Mission.Horizontal.TProgressbar');self.route_progress.pack(fill='x',pady=2)
        watchdog=tk.Frame(timers,bg='#1c1c1c',highlightbackground='#60646b',highlightthickness=1,bd=0)
        watchdog.grid(row=7,column=0,columnspan=6,sticky='ew',padx=3,pady=3)
        tk.Label(watchdog,text='WATCHDOG STATISTICS - CURRENT SESSION',bg='#1c1c1c',fg='#c9cdd2',font=('Segoe UI',10,'bold')).grid(row=0,column=0,columnspan=4,pady=(3,0))
        self.watchdog_values={}
        for i,(key,label,color) in enumerate((('watchdog_starts','Starts','#f1f1f1'),('watchdog_expired','Expired','#ffab53'),('watchdog_success','Completed','#55db91'),('watchdog_failed','Failed','#ef7373'))):
            watchdog.columnconfigure(i,weight=1,uniform='wd'); cell=tk.Frame(watchdog,bg='#1c1c1c');cell.grid(row=1,column=i,sticky='ew')
            self.watchdog_values[key]=tk.Label(cell,text='0',font=('Consolas',22,'bold'),bg='#1c1c1c',fg=color,anchor='center');self.watchdog_values[key].pack(fill='x')
            tk.Label(cell,text=label,bg='#1c1c1c',fg='#c9cdd2',anchor='center').pack(fill='x',pady=(0,5))
        lighthouse=tk.Frame(timers,bg='#1c1c1c',highlightbackground='#60646b',highlightthickness=1,bd=0)
        lighthouse.grid(row=8,column=0,columnspan=6,sticky='ew',padx=3,pady=3)
        tk.Label(lighthouse,text='LIGHTHOUSE STATISTICS - CURRENT SESSION',bg='#1c1c1c',fg='#52d5df',font=('Segoe UI',11,'bold'),anchor='center').grid(row=0,column=0,columnspan=4,sticky='ew',pady=(4,0))
        self.lighthouse_values={}
        for i,(key,label,color) in enumerate((('lighthouse_starts','Activations','#52d5df'),('lighthouse_success','Recovered','#55db91'),('lighthouse_failed','Failed','#ef7373'),('active','In progress','#ffab53'))):
            lighthouse.columnconfigure(i,weight=1,uniform='lh')
            cell=tk.Frame(lighthouse,bg='#1c1c1c');cell.grid(row=1,column=i,sticky='ew')
            self.lighthouse_values[key]=tk.Label(cell,text='—',font=('Consolas',22,'bold'),bg='#1c1c1c',fg=color,anchor='center');self.lighthouse_values[key].pack(fill='x')
            tk.Label(cell,text=label,bg='#1c1c1c',fg='#c9cdd2',anchor='center').pack(fill='x',pady=(0,5))
        self.lighthouse_summary=tk.Label(lighthouse,text='Waiting for measured Lighthouse data',bg='#1c1c1c',fg='#c9cdd2',anchor='center',wraplength=550)
        self.lighthouse_summary.grid(row=2,column=0,columnspan=4,sticky='ew',pady=4)
        self.timer_state=wrap(ttk.Label(timers,text='Waiting for straight flight',wraplength=550)); self.timer_state.grid(row=9,column=0,columnspan=6,sticky='w')
        actions=ttk.Frame(timers);actions.grid(row=10,column=0,columnspan=6,sticky='ew')
        self.stats_label=wrap(ttk.Label(actions,text='Flight statistics',wraplength=550));self.stats_label.pack(fill='x',padx=3)
        action_buttons=ttk.Frame(actions);action_buttons.pack(fill='x')
        ttk.Button(action_buttons,text='Reset statistics',command=self.reset_stats).pack(side='right',padx=3)
        ttk.Button(action_buttons,text='Flight statistics',command=self.open_statistics).pack(side='right',padx=3)
        self.warning_label=ttk.Label(timers,text='FSD warning: no sample');self.warning_label.grid(row=11,column=0,columnspan=6,sticky='w',padx=3)
        self.warn_render_stamp=None

        self.build_statistics(history)
        self.tabs.bind('<<NotebookTabChanged>>',lambda _:self.redraw())
        self.resize_job=None
        self.tabs.bind('<Destroy>',self.cancel_resize,add='+')
        for canvas in [self.jump_bars,*self.statistics_charts]:
            canvas._afc_web_responsive=True
            canvas.bind('<Configure>',self.queue_resize,add="+")
    def cancel_resize(self,event):
        if event.widget is self.tabs and self.resize_job is not None:
            self.tabs.after_cancel(self.resize_job);self.resize_job=None
    def queue_resize(self,event=None):
        if self.resize_job is None:self.resize_job=self.tabs.after_idle(self.resize_redraw)
    def resize_redraw(self):
        self.resize_job=None
        if self.tabs.winfo_exists():self.redraw()
    def canvas_size(self,c,default_width=500,default_height=125):
        w,h=c.winfo_width(),c.winfo_height()
        size=(w if w>1 else default_width,h if h>1 else default_height)
        c._afc_web_canvas_size=size
        return size
    def reset_stats(self):
        if messagebox.askyesno('AFC 2.0','Delete ALL lifetime and session flight statistics? Learning data remain unchanged.',parent=self.tabs):self.reset_callback()
    def open_statistics(self):self.tabs.select(1)
    def update(self,packet,label):
        self.fresh.configure(text=label)
        self.nav_live=label.endswith(' | Live')
        if packet:self.packet=packet
        self.redraw()
    def redraw(self):
        if not self.packet:return
        p=self.packet
        self.afc=SimpleNamespace(stats=SimpleNamespace(snapshot=lambda:p['display']['stats'],histories=lambda:(p.get('history',[]),p.get('alignment',[])),first_leg_history=lambda:p.get('first',[])))
        self.update_timers(p)
        if self.tabs.index(self.tabs.select())==1:self.update_statistics()
    def build_statistics(self,w):
        self.stats_window=w
        self.statistics_summary=ttk.Label(w,text='',justify='left'); self.statistics_summary.pack(fill='x',padx=10,pady=8)
        self.statistics_charts=[]
        for title in ('Jump interval (seconds) | orange: raw, green: last 10 mean','Alignment phase after star avoidance (seconds) | successful returns','Adaptive yaw/pitch pulses per alignment phase'):
            ttk.Label(w,text=title).pack(anchor='w',padx=10)
            c=tk.Canvas(w,bg='#15191f',width=1,height=125,highlightthickness=0);c.pack(fill='both',expand=True,padx=10,pady=(2,8));self.statistics_charts.append(c)
        self.history_table=ttk.Treeview(w,columns=('time','duration','refuel','flight','wd','lh','fs','origin','system'),show='headings',height=5)
        for k,title,width in (('time','Arrival',135),('duration','Duration',75),('refuel','Refuel',75),('flight','Net flight',75),('wd','WD',55),('lh','LH',45),('fs','FS',45),('origin','From',200),('system','To',220)):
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
            records=sorted(hist+self.afc.stats.first_leg_history(),key=lambda x:x['time']);sig=(len(records),records[-1]['time'] if records else None,tuple((x.get('lighthouse'),x.get('failsafe')) for x in records))
            if sig!=self.history_table_sig:
                self.history_table_sig=sig;self.history_table.delete(*self.history_table.get_children())
                for x in reversed(records):self.history_table.insert('', 'end',values=(datetime.fromtimestamp(x['time']).strftime('%d.%m. %H:%M:%S'),fmt(x['seconds'])+(' *' if x.get('partial') else ''),('Yes '+fmt(x['refuel_seconds']) if x.get('refuel') else 'Try '+fmt(x['refuel_seconds']) if x.get('refuel_attempt') else 'No' if 'refuel_seconds' in x else '--'),fmt(x['seconds']-x['refuel_seconds']) if 'refuel_seconds' in x else '--','Yes' if x.get('watchdog') else 'No' if 'watchdog' in x else '--','Yes' if x.get('lighthouse') is True else 'No' if x.get('lighthouse') is False else '--','Yes' if x.get('failsafe') is True else 'No' if x.get('failsafe') is False else '--',x.get('origin','--'),x.get('system','--')))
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
        c=self.jump_bars;w,h=self.canvas_size(c,500,160);vals=st['session_recent_intervals'];avg=st['session_average_seconds']
        refuel=st['session_recent_refuel'];wd=st['session_recent_watchdog'];partial=st['session_recent_partial'];lh=st.get('session_recent_lighthouse',[False]*len(vals));fs=st.get('session_recent_failsafe',[False]*len(vals));records=st.get('session_recent_records',[]);sig=(w,h,tuple(vals),tuple(refuel),tuple(st['session_recent_refuel_ok']),tuple(wd),tuple(partial),tuple(lh),tuple(fs),str(records),avg)
        if sig==getattr(self,'jump_bar_sig',None):return
        self.jump_bar_sig=sig;c.delete('all');c._afc_item_details={}
        legend='LAST 10 JUMPS | Blue: REFUEL | Purple: WD | Cyan: LH confirmed | *: Start leg' if st.get('flight_baseline')=='alpha.27' else 'LAST 10 JUMPS | Blue: REFUEL | Purple: WD | Cyan: LH | Pink: FS | *: Start leg'
        c.create_text(5,9,text=legend,anchor='w',fill='#c9cdd2',font=('Segoe UI',9))
        if not vals or w<100:
            c.create_text(w/2,h/2,text="Waiting for first jump",fill="#999");return
        ymax=max(max(vals),avg or 0,1);base=h-20;space=(w-12)/max(1,len(vals));scale=max(1,base-20)/ymax
        for i,v in enumerate(vals):
            before=set(c.find_all())
            x=6+i*space; color='#888888' if partial[i] else '#55bd85' if avg is None or v<=avg else '#dba747' if v<=avg*1.2 else '#e56b65'
            c.create_rectangle(x+3,base-v*scale,x+space-3,base,fill=color,outline='')
            r=refuel[i] if i<len(refuel) else None
            if r is not None:
                c.create_rectangle(x+3,base-v*scale,x+space-3,base-v*scale+max(1,r*scale),fill='#387ec4',outline='')
                c.create_text(x+space/2,max(24,base-v*scale+8),text='REFUEL' if st['session_recent_refuel_ok'][i] else 'TRY',fill='#fff',font=('Segoe UI',7,'bold'))
                if r*scale>=24:c.create_text(x+space/2,base-v*scale+19,text='+'+duration(r),fill='#fff',font=('Consolas',8))
            if lh[i] or fs[i] or wd[i]:
                y=max(base-v*scale,base-15)
                mark,col=('FS','#b44b90') if fs[i] else ('LH','#148c98') if lh[i] else ('WD','#9560cf')
                c.create_rectangle(x+3,y,x+space-3,base,fill=col,outline='')
                c.create_text(x+space/2,(y+base)/2,text=mark,fill='#fff',font=('Segoe UI',8,'bold'))
            if i==0:c.create_rectangle(x+3,base-v*scale,x+space-3,base,outline='#eee',width=1)
            c.create_text(x+space/2,h-9,text=duration(v)+('*' if partial[i] else ''),fill='#ddd',font=('Consolas',11))
            rec=records[i] if i<len(records) else {}
            routines=', '.join(name for active,name in ((wd[i],'Watchdog'),(lh[i],'Lighthouse'),(fs[i],'Failsafe')) if active) or 'Normal / Early FSD'
            if st.get('flight_baseline')=='alpha.27' and not lh[i]:routines+=' | LH/FS not separately confirmed'
            detail=f"{rec.get('origin','—')} → {rec.get('system','—')} | {duration(v)} | {routines}"
            for item in set(c.find_all())-before:c._afc_item_details[item]=detail
        if avg:c.create_line(5,base-avg*scale,w-5,base-avg*scale,fill='#eee',dash=(4,3))


    def update_timers(self,packet):
        display=packet['display']; details=packet['details'];left=details['left'];state=details['state']
        def fmt(v): return '--:--' if v is None else f'{v//60:02d}:{v%60:02d}'
        nav=display.get("navigation",{})
        live=getattr(self,"nav_live",True)
        self.current_caption.configure(text="CURRENT SYSTEM" if live and not nav.get("in_transit") else "LAST CONFIRMED SYSTEM")
        self.current_system.configure(text=nav.get("current","--"),fg='#55db91' if live and nav.get("confirmed") else '#999999')
        self.next_system.configure(text=nav.get("next","--") if live else "--")
        self.star_class.configure(text=nav.get("star","--"))
        self.system_timer.configure(text=display['system_time'])
        self.fsd_indicator.configure(text=display['fsd']['label'],fg=display['fsd']['color'])
        self.fsd_timer.configure(text=fmt(left),fg='#bc6d00' if left is not None and left<30 else '#188642' if left is not None else '#777777')
        recovery_left=details['recovery_left']
        recovery_status=(' | Recovery: '+fmt(recovery_left)) if recovery_left is not None else (' | Recovery: unlimited' if details['unlimited'] else '')
        self.warning_label.configure(text="FSD warning: %.2f (%.0f ms)"%(details["warn_score"],details["warn_ms"]))
        self.timer_state.configure(text=f'{state}{recovery_status} | Warning {details["warn_score"]:.2f} ({details["warn_ms"]:.0f} ms) | Recognition {details["recognition_ms"]:.0f} ms')
        st=display['stats']; avg=st['session_average_seconds']
        r=details["auto_recovery"]; n=st['auto_recovery_session']['auto_recovery_attempts']; alarm=r['emergency'] or r['failsafe']
        self.auto_recovery_label.configure(text=f"AUTO RECOVERY  {n}  |  {r['state']}"+(f"  {r['attempt']}/{r['limit']}" if alarm else ''),bg='#a31926' if alarm else '#282020',fg='#ffffff' if alarm else '#ef9999' if n else '#b68c8c')
        from AFC2ArrivalRecovery import summary as arrival_summary
        arrival=details.get("arrival_recovery")
        self.arrival_recovery_label.configure(text=arrival_summary(arrival),bg='#22528a' if arrival and arrival.get("active") is True else '#202a36',fg='#ffffff' if arrival and arrival.get("active") is True else '#87bfff')
        self.avg_timer.configure(text=duration(avg))
        self.active_timer.configure(text=duration(st['session_active_seconds'],True),fg='#55db91' if st['active'] else '#999999')
        self.min_timer.configure(text=duration(st['session_min_seconds']));self.max_timer.configure(text=duration(st['session_max_seconds']))
        self.draw_jump_bars(st)
        for key,widget in self.watchdog_values.items():widget.configure(text=str(int(st['watchdog_session'][key])))
        legacy=st.get('flight_baseline')=='alpha.27'
        lh=st.get('lighthouse_session',{})
        if legacy and not lh.get('observed'):lh={}
        partial=bool(lh.get('observed') and not lh.get('complete',False))
        for key,widget in self.lighthouse_values.items():
            v=lh.get(key)
            widget.configure(text='—' if v is None else ('≥' if partial and key!='active' else '')+str(int(v)))
        if lh:
            ok=lh.get('lighthouse_success',0);failed=lh.get('lighthouse_failed',0);interrupted=lh.get('lighthouse_interrupted',0)
            rate=f'{100*ok/(ok+failed):.0f}%' if ok+failed and not partial else '—'
            measured=lh.get('lighthouse_duration_count',ok)
            average=duration(lh.get('lighthouse_seconds',0)/measured) if measured else '—'
            maximum=duration(lh.get('lighthouse_max_seconds')) if measured else '—'
            source=' | Incomplete event evidence' if partial else ' | Confirmed log events' if lh.get('observed') else ''
            self.lighthouse_summary.configure(text=f'Success rate: {rate} | AVG recovery: {average} | MAX recovery: {maximum} | Interrupted: {interrupted}'+source)
        else:self.lighthouse_summary.configure(text='Waiting for observed Lighthouse events' if legacy else 'No Lighthouse measurements from this FC version')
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


