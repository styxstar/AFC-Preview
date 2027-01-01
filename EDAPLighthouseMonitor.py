"""Passive Lighthouse monitor and per-ship region editor (Tk main thread)."""
import json
import time
from pathlib import Path
import tkinter as tk
from tkinter import ttk
import cv2
from EDAPProgramSettings import save_json
from EDAPMainViewport import workarea
from EDAPLighthouseSearch import load_regions,save_regions,normalize_rect,CONFIG
from EDAPDeparturePhotos import cached_frame

PREF=Path('configs/afc_lighthouse_monitor.json')


def photo(im,w,h):
    if im is None:return None
    ih,iw=im.shape[:2];s=min(w/iw,h/ih,1.)
    a=cv2.resize(im,(max(1,round(iw*s)),max(1,round(ih*s))),interpolation=cv2.INTER_AREA)
    a=cv2.cvtColor(a,cv2.COLOR_BGR2RGB);ih,iw=a.shape[:2]
    return tk.PhotoImage(data=('P6\n%d %d\n255\n'%(iw,ih)).encode()+a.tobytes(),format='PPM')


class LighthouseMonitor:
    def __init__(self,gui):
        self.gui=gui;self.ap=gui.ed_ap;self.w=None;self.job=None
        try:self.pref=json.loads(PREF.read_text(encoding='utf-8'))
        except (OSError,ValueError):self.pref={}
        if not isinstance(self.pref,dict):self.pref={}
        if self.pref.get('open',True):self.open()

    def open(self):
        if self.w is not None and self.w.winfo_exists():
            self.w.deiconify();return
        w=tk.Toplevel(self.gui.root);self.w=w;w.title('Lighthouse Monitor')
        w.withdraw()
        x,y,r,b,mw,mh=workarea(self.gui.root,(self.pref.get('x',0),self.pref.get('y',0)))
        width=min(mw,max(500,int(self.pref.get('width',880))))
        height=min(mh,max(430,int(self.pref.get('height',640))))
        xx=max(x,min(r-width-16,int(self.pref.get('x',x+20))))
        yy=max(y,min(b-height-48,int(self.pref.get('y',y+30))))
        w.geometry('%dx%d+%d+%d'%(width,height,max(0,xx),max(0,yy)))
        if xx<0 or yy<0:
            try:
                import win32gui,win32con
                w.update_idletasks();hwnd=win32gui.GetAncestor(w.winfo_id(),2)
                win32gui.SetWindowPos(hwnd,0,xx,yy,0,0,win32con.SWP_NOZORDER|win32con.SWP_NOSIZE|win32con.SWP_NOACTIVATE)
            except Exception:pass
        w.minsize(min(500,mw),min(430,mh))
        w.columnconfigure(0,weight=1);w.rowconfigure(2,weight=1);w.rowconfigure(5,weight=1)
        header=ttk.Frame(w);header.grid(row=0,column=0,sticky='ew',padx=8,pady=5)
        ttk.Label(header,text='Lighthouse Monitor',font=('Segoe UI',14,'bold')).pack(side='left')
        self.light=tk.Label(header,text='● Inaktiv',bg='#602b2b',fg='white',width=12,font=('Segoe UI',11,'bold'))
        self.light.pack(side='right')
        stats=ttk.Frame(w);stats.grid(row=1,column=0,sticky='ew',padx=8)
        self.values={}
        for i,name in enumerate(('Schub Soll','FSD','Runde','Schwelle','Versuche','Gedächtnis')):
            stats.columnconfigure(i,weight=1,uniform='lighthouse_stats')
            f=ttk.Frame(stats);f.grid(row=0,column=i,sticky='ew')
            ttk.Label(f,text=name).pack(anchor='center')
            lab=ttk.Label(f,text='—',width=9,anchor='center',font=('Consolas',12))
            lab.pack(anchor='center');self.values[name]=lab
        panes=ttk.Frame(w);panes.grid(row=2,column=0,sticky='nsew',padx=8,pady=4)
        self.canvases=[]
        for i,name in enumerate(('Original + Kandidaten','Aktiver Filter')):
            panes.columnconfigure(i,weight=1,uniform='lighthouse_views')
            panes.rowconfigure(0,weight=1)
            f=ttk.LabelFrame(panes,text=name);f.grid(row=0,column=i,sticky='nsew',padx=2)
            c=tk.Canvas(f,width=220,height=125,background='#292929',highlightthickness=0)
            c.pack(fill='both',expand=True);self.canvases.append(c)
        details=ttk.Frame(w,height=54);details.grid(row=3,column=0,sticky='ew',padx=8)
        details.pack_propagate(False)
        self.filter=ttk.Label(details,text='Filter: —',width=80);self.filter.pack(anchor='w')
        self.phase=ttk.Label(details,text='Warte auf Lighthouse',width=80);self.phase.pack(anchor='w')
        self.table=ttk.Treeview(w,columns=('id','confidence','kind','status'),show='headings',height=4)
        for key,label,width0 in [('id','Kandidat',105),('confidence','Konfidenz',90),('kind','Typ',110),('status','Status',145)]:
            self.table.heading(key,text=label);self.table.column(key,width=width0,stretch=False)
        self.table.grid(row=4,column=0,sticky='ew',padx=8,pady=3)
        box=ttk.Frame(w);box.grid(row=5,column=0,sticky='nsew',padx=8,pady=4)
        box.columnconfigure(0,weight=1);box.rowconfigure(0,weight=1)
        self.log=tk.Text(box,height=4,width=50,wrap='none',state='disabled',font=('Consolas',9))
        self.log.grid(row=0,column=0,sticky='nsew')
        sy=ttk.Scrollbar(box,orient='vertical',command=self.log.yview);sy.grid(row=0,column=1,sticky='ns')
        sx=ttk.Scrollbar(box,orient='horizontal',command=self.log.xview);sx.grid(row=1,column=0,sticky='ew')
        self.log.configure(yscrollcommand=sy.set,xscrollcommand=sx.set)
        self.photos=[];self.last=None;self.last_events=None
        w.protocol('WM_DELETE_WINDOW',self.hide)
        w.deiconify();self.poll()

    def save(self,opened):
        if self.w is not None and self.w.winfo_exists():
            self.pref.update(width=self.w.winfo_width(),height=self.w.winfo_height(),
                             x=self.w.winfo_x(),y=self.w.winfo_y(),open=opened)
        try:save_json(PREF,self.pref)
        except OSError:pass

    def hide(self):
        self.save(False)
        if self.job is not None:self.gui.root.after_cancel(self.job);self.job=None
        if self.w:self.w.destroy();self.w=None

    def close(self):
        if self.w:self.save(True)
        if self.job is not None:self.gui.root.after_cancel(self.job);self.job=None
        if self.w:self.w.destroy();self.w=None

    def poll(self):
        if self.w is None:return
        e=self.ap.afc.early
        search=getattr(e,'optical_lighthouse',None)
        p=search.snapshot() if search else {}
        active=bool(p.get('active') and getattr(e,'lighthouse_active',False) and self.ap.fsd_assist_enabled and not e.force_error and not e.force_seen_jump)
        self.light.configure(text='● Aktiv' if active else '● Inaktiv',bg='#185b3d' if active else '#602b2b')
        vals=(str(p['throttle'])+' %' if p.get('throttle') is not None else '—',p.get('fsd','Unbekannt'),str(p.get('round','—')),
              ('%.0f %%'%(100*p['threshold'])) if 'threshold' in p else '—',
              str(p.get('attempts',0)),str(p.get('refs',0)))
        for lab,value in zip(self.values.values(),vals):
            lab.configure(text=value if active else '—',foreground='' if active else '#777777')
        self.filter.configure(text=('Filter: '+p.get('filter','—')+' | FOV '+('%.2f'%p['fov'] if 'fov' in p else '—')+' | '+('Bereiche kalibriert' if p.get('calibrated') else 'Bereiche provisorisch'))[:80] if active else 'Filter: —')
        age=max(0.,time.monotonic()-p['frame_time']) if 'frame_time' in p else None
        self.phase.configure(text=(p.get('phase','Suche beginnt')[:58]+(' | Bild %.1fs alt'%age if age is not None else '')) if active else 'Warte auf Lighthouse')
        key=(active,p.get('session'),p.get('frame'),p.get('phase'),p.get('filter'),tuple((c.winfo_width(),c.winfo_height()) for c in self.canvases))
        # No layout changes when status strings grow. Canvas dimensions are set by user resize only.
        if key!=self.last:
            self.last=key;self.photos=[]
            for c,field in zip(self.canvases,('original','filtered')):
                c.delete('all');cw,ch=max(1,c.winfo_width()),max(1,c.winfo_height())
                pic=photo(p.get(field),cw,ch) if active else None
                if pic:
                    self.photos.append(pic);c.create_image(cw/2,ch/2,image=pic)
                else:c.create_text(cw/2,ch/2,text='Warte auf Bild' if active else 'Standby',fill='#999999')
            children=self.table.get_children()
            if children:self.table.delete(*children)
            for row in p.get('candidates',[])[:60] if active else []:
                self.table.insert('', 'end',values=(row['id'],'%.1f %%'%(100*row['confidence']),row['kind'],
                                'Bereits versucht' if row['previous'] else 'Kandidat'))
        events=p.get('events',())
        if events!=self.last_events:
            self.last_events=events
            self.log.configure(state='normal');self.log.delete('1.0','end')
            self.log.insert('end','\n'.join(events));self.log.configure(state='disabled');self.log.see('end')
        self.job=self.gui.root.after(500,self.poll)


def open_regions(parent,ap):
    """Idle-only editor: drag a new inclusion/exclusion rectangle over a cached frame."""
    from tkinter import messagebox
    if ap.fsd_assist_enabled or getattr(ap,'afc_route_busy',False):
        messagebox.showinfo('Lighthouse','Bitte zuerst den Autopiloten stoppen.',parent=parent);return
    frame=cached_frame(ap.scr.capture_source)
    if frame is None:
        messagebox.showinfo('Lighthouse','Kein aktuelles WGC-Bild. Elite sichtbar lassen und erneut öffnen.',parent=parent);return
    im=cv2.cvtColor(frame[3],cv2.COLOR_BGRA2BGR);h,w=im.shape[:2]
    camera=ap.optics.snapshot(w,h);ship=ap.current_ship_type
    if camera is None or not ship:
        messagebox.showinfo('Lighthouse','Schiff oder FOV nicht verfügbar.',parent=parent);return
    rects,masks,ok=load_regions(ship,camera);rects=list(rects);masks=list(masks)
    win=tk.Toplevel(parent);win.title('Lighthouse Sichtbereiche – '+str(ship))
    mode=tk.StringVar(value='Sichtbereich')
    bar=ttk.Frame(win);bar.pack(fill='x')
    ttk.Combobox(bar,textvariable=mode,state='readonly',values=('Sichtbereich','Ausschluss'),width=16).pack(side='left')
    info=ttk.Label(win,text='Rechtecke ziehen; letzte Auswahl löschen oder alle löschen. FOV %.2f°'%camera.vfov)
    info.pack(anchor='w')
    pic=photo(im,820,460);cw,ch=pic.width(),pic.height()
    c=tk.Canvas(win,width=cw,height=ch,highlightthickness=0);c.pack();c.create_image(0,0,image=pic,anchor='nw');c.image=pic
    start=[None];draft=[None]
    def draw():
        c.delete('regions')
        for data,color in ((rects,'#5be67c'),(masks,'#ff6161')):
            for l,t,r,b in data:c.create_rectangle(l*cw,t*ch,r*cw,b*ch,outline=color,width=2,tags='regions')
    def press(e):
        start[0]=(max(0,min(cw,e.x)),max(0,min(ch,e.y)))
        draft[0]=c.create_rectangle(e.x,e.y,e.x,e.y,outline='#fff',dash=(4,3))
    def move(e):
        if start[0] and draft[0]:c.coords(draft[0],*start[0],max(0,min(cw,e.x)),max(0,min(ch,e.y)))
    def release(e):
        if start[0] is None:return
        x,y=start[0];xx,yy=max(0,min(cw,e.x)),max(0,min(ch,e.y))
        try:(rects if mode.get()=='Sichtbereich' else masks).append(normalize_rect((min(x,xx)/cw,min(y,yy)/ch,max(x,xx)/cw,max(y,yy)/ch)))
        except ValueError:pass
        c.delete(draft[0]);start[0]=None;draft[0]=None;draw()
    def undo():
        data=rects if mode.get()=='Sichtbereich' else masks
        if data:data.pop()
        draw()
    def clear():rects.clear();masks.clear();draw()
    def save():
        try:save_regions(ship,camera,rects,masks);win.destroy()
        except (OSError,ValueError) as exc:info.configure(text=str(exc))
    ttk.Button(bar,text='Letztes löschen',command=undo).pack(side='left')
    ttk.Button(bar,text='Alle löschen',command=clear).pack(side='left')
    ttk.Button(bar,text='Speichern',command=save).pack(side='right')
    c.bind('<ButtonPress-1>',press);c.bind('<B1-Motion>',move);c.bind('<ButtonRelease-1>',release);draw()
