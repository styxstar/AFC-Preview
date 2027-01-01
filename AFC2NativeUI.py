"""AFC 2.0 native dark frontend. Worker controls are projected via local IPC,
not reparented HWNDs or a second visible application.
"""
from AFC2Registry import slot_title
import tkinter as tk
from tkinter import ttk,messagebox,filedialog
from pathlib import Path
import time,uuid,os,copy
from AFC2Control import atomic,read,local_bus
from AFC2UiBridge import status_color,calibration_confirmation

def fresh(packet,now=None):
    now=time.time() if now is None else now
    return bool(packet and type(packet.get("at")) in (int,float) and 0<=now-packet["at"]<=4)

class SnapshotReader:
    """Cache only read-only presentation files. Never use for broker decisions."""
    def __init__(self):
        self.path=None;self.stamp=None;self.packet={}
    def get(self,path):
        path=Path(path);bus=local_bus(path)
        if bus:
            stamp=("bus",bus.revision(path))
            if path!=self.path or stamp!=self.stamp:
                self.path=path;self.stamp=stamp;self.packet=bus.get(path)
            return self.packet
        try:
            st=path.stat();stamp=(st.st_mtime_ns,st.st_size,st.st_ino)
        except OSError:
            self.path=path;self.stamp=None;self.packet={};return self.packet
        if path!=self.path or stamp!=self.stamp:
            packet=read(path)
            self.path=path;self.packet=packet
            # A transient sharing violation must be retried, not cached.
            self.stamp=stamp if packet else None
        return self.packet

def configure_changed(widget,**options):
    previous=getattr(widget,"_afc_display_options",{})
    changed={k:v for k,v in options.items() if k not in previous or previous[k]!=v}
    if changed:
        widget.configure(**changed)
        widget._afc_display_options={**previous,**changed}

def set_changed(variable,value):
    if variable.get()!=value:variable.set(value)

def state_for(supervisor,slot):
    w=supervisor.workers.get(slot)
    if not w:return "OFFLINE"
    if w["state"]=="ACTIVE" and supervisor.active!=slot:return "WAITING"
    return w["state"]

def visual_state_for(supervisor,slot):
    state=state_for(supervisor,slot)
    pending=getattr(supervisor,"pending",None) or {}
    if state=="OFFLINE":return state
    if pending.get("kind") in ("vss","srs") and pending.get("check"):
        if slot==pending["source"]:return "PAUSED"
        if slot==pending["target"]:return pending["check"]["state"]
    if state=="HALTED":return "STOPPED"
    if state=="VSS_PAUSED":return "PAUSED"
    if state in ("VSS_LINK_WAIT","VSS_DRAIN","SERVICE_WAIT"):return "WAITING"
    if state in ("SRS_WAIT","VSS_WAIT"):return "HANDOVER"
    if state=="BOOTING" and supervisor.workers.get(slot,{}).get("standby_reason"):return "WAITING"
    if state in ("ACTIVE","READY") and supervisor.workers.get(slot,{}).get("ui_unresponsive"):return "UNRESPONSIVE"
    p=supervisor.pending
    if p and p.get("kind")=="srs" and p.get("source")==slot:return "HANDOVER"
    if p and p.get("kind")=="warm" and p.get("phase")!="TRANSFERRED" and p.get("target")==slot and state=="READY":
        return "HANDOVER"
    return state

def matrix_direction_state(supervisor,source,target=None):
    p=supervisor.pending
    if p and p.get("kind")=="warm" and p.get("source")==source and (target is None or p.get("target")==target):
        return "TRANSFERRED" if p.get("phase")=="TRANSFERRED" else "HANDOVER"
    if target is None:
        slots=getattr(supervisor,"slot_ids",tuple(supervisor.workers));target=next((x for x in slots if x!=source and state_for(supervisor,x)=="READY"),None)
    if not p and supervisor.active==source and state_for(supervisor,source)=="ACTIVE" and state_for(supervisor,target)=="READY":
        return "AVAILABLE"
    return "DISABLED"

def matrix_color(state,blink=False):
    if state=="HANDOVER":return "#d0ad24" if blink else "#65561d"
    if state=="TRANSFERRED":return "#267d43"
    if state=="AVAILABLE":return "#393939"
    return "#303030"

class ScrollPage(ttk.Frame):
    def __init__(self,parent):
        super().__init__(parent)
        self.canvas=tk.Canvas(self,highlightthickness=0,bg="#1c1c1c")
        v=ttk.Scrollbar(self,orient="vertical",command=self.canvas.yview)
        h=ttk.Scrollbar(self,orient="horizontal",command=self.canvas.xview)
        self.canvas.configure(yscrollcommand=v.set,xscrollcommand=h.set)
        self.canvas.grid(row=0,column=0,sticky="nsew");v.grid(row=0,column=1,sticky="ns");h.grid(row=1,column=0,sticky="ew")
        self.rowconfigure(0,weight=1);self.columnconfigure(0,weight=1)
        self.content=ttk.Frame(self.canvas);self.item=self.canvas.create_window((0,0),window=self.content,anchor="nw")
        self._layout_job=None;self._region=None
        def layout():
            self._layout_job=None
            if not self.winfo_exists():return
            w=max(self.canvas.winfo_width(),self.content.winfo_reqwidth())
            if int(float(self.canvas.itemcget(self.item,"width")))!=w:self.canvas.itemconfigure(self.item,width=w)
            region=self.canvas.bbox("all")
            if region!=self._region:
                self._region=region;self.canvas.configure(scrollregion=region)
        def queue_layout(_=None):
            if self._layout_job is None:self._layout_job=self.after_idle(layout)
        def destroy(event):
            if event.widget==self and self._layout_job is not None:
                self.after_cancel(self._layout_job);self._layout_job=None
        self.content.bind("<Configure>",queue_layout);self.canvas.bind("<Configure>",queue_layout)
        self.bind("<Destroy>",destroy,add="+")

class SlotChannel:
    """Single outstanding, epoch-bound, expiring GUI request per process."""
    def __init__(self,s,slot,notify):
        self.s=s;self.slot=slot;self.notify=notify;self.session=None;self.packet={};self.pending=None;self.last_sub=0.;self.selected_at=None;self.view_reader=SnapshotReader()
    def poll(self,selected,images=False):
        w=self.s.workers.get(self.slot);session=w["session"] if w else None
        if session!=self.session:
            self.session=session;self.packet={};self.pending=None;self.last_sub=0.;self.selected_at=None
        if not session:return {}
        now=time.time()
        if selected and now-self.last_sub>=1:
            atomic(session/"ui-subscribe.json",{"at":now,"images":bool(images)});self.last_sub=now
        if self.pending:
            ident,stamp=self.pending;r=read(session/"ui-result.json")
            if r.get("request")==ident:
                self.pending=None
                if not r.get("ok") or r.get("message") not in ("OK",None):self.notify(slot_title(self.slot)+": "+r.get("message","Command refused"))
            elif now-stamp>15:
                self.pending=None;w["ui_unresponsive"]=True;self.notify(slot_title(self.slot)+": command response timed out")
        if selected:
            if self.selected_at is None:self.selected_at=now
            p=self.view_reader.get(session/"ui-view.json")
            if fresh(p,now):
                self.packet=self.s.modes.decorate(self.slot,p) if p.get("sub_modes") else p
                w.pop("ui_unresponsive",None)
            elif not fresh(self.packet,now):
                self.packet={}
                if now-self.selected_at>8 and w["state"] in ("ACTIVE","READY"):w["ui_unresponsive"]=True
        else:self.selected_at=None
        return self.packet
    def send(self,action,ident=None,value=None,**extra):
        w=self.s.workers.get(self.slot)
        if not w or w["session"]!=self.session:raise ValueError("Flight computer not connected")
        if self.pending:raise ValueError("Wait for previous command")
        if action=="invoke" and ident in ("sub-mode-SRS","sub-mode-VSS"):
            if not self.packet.get("sub_modes") or not fresh(self.packet):
                raise ValueError("Sub Mode erneut öffnen")
            mode=ident.split("-")[-1]
            return self.s.modes.set(self.slot,mode,not self.s.modes.enabled(self.slot,mode))
        passive=(hasattr(self.s,"srs_slot") and self.s.srs_slot()==self.slot and state_for(self.s,self.slot)=="READY" and not self.s.pending and action=="invoke" and (ident=="use-heat-sinks" or str(ident).startswith("vision-")))
        if action!="tab" and not passive and (self.s.active!=self.slot or state_for(self.s,self.slot)!="ACTIVE"):
            raise ValueError(slot_title(self.slot)+" has no flight authority")
        # For global actions Main or Timer may not have a subscribed widget tree.
        p=self.packet if fresh(self.packet) else read(self.session/"ui-flight.json")
        if not fresh(p) or not p.get("epoch"):raise ValueError("Waiting for fresh flight computer data")
        request=uuid.uuid4().hex;now=time.time()
        packet=dict(epoch=p["epoch"],at=now,request=request,action=action,id=ident,value=value,**extra)
        atomic(self.session/"ui-command.json",packet);self.pending=(request,now)

CENTRAL_FC_TABS={"Settings","Debug/Test","Calibration"}

def projected_page(node,mode):
    """Filter only the primary navigation notebook; preserve all other module tabs."""
    if node.get("kind")=="TNotebook" and {"Main","Settings","Debug/Test"}<= {t["text"] for t in node.get("tabs",[])}:
        tabs=node["tabs"]
        allowed=[t for t in tabs if (t["text"] not in CENTRAL_FC_TABS if mode=="operations" else t["text"]==mode)]
        if not allowed:return node,None
        if node.get("selected") not in {t["id"] for t in allowed}:
            target=next((t for t in allowed if t["text"]=="Main"),allowed[0])
            return None,(node["id"],target["id"])
        return {**node,"tabs":allowed},None
    children=[]
    for child in node.get("children",[]):
        result,request=projected_page(child,mode)
        if request:return None,request
        children.append(result)
    return {**node,"children":children} if "children" in node else node,None

def log_category(line):
    import re
    t=line.lower()
    # Severity takes precedence over routine-specific accents.
    if re.search(r"\b(error|exception|traceback|failed|failure|fatal)\b",t):return "Error"
    if re.search(r"\b(warning|warn|timeout)\b",t):return "Warning"
    if "failsafe" in t or "auto recovery" in t or "auto_recovery" in t:return "Failsafe"
    if "lighthouse" in t:return "Lighthouse"
    if "watchdog" in t:return "Watchdog"
    if re.search(r"\b(refuel|refueling|scoop|scooping|fuel)\b",t):return "Refuel"
    if re.search(r"\b(debug|trace)\b",t):return "Debug"
    if re.search(r"\b(success|successful|completed|confirmed|ready|acquired)\b",t):return "Success"
    return "Info"

LOG_COLORS={"Info":"#dddddd","Debug":"#858585","Success":"#65d995","Warning":"#ffb454","Error":"#ef7373","Refuel":"#72aaff","Watchdog":"#bb91ff","Lighthouse":"#52d5df","Failsafe":"#f18abb"}

class LogPanel:
    """Read-only display; filtering, ordering and colors never alter source files."""
    def __init__(self,parent,height=18,order="Newest first",on_order=None):
        self.frame=ttk.Frame(parent);self.lines=[];self.last=None
        self.order=tk.StringVar(value=order);self.filter=tk.StringVar(value="All");self.search=tk.StringVar();self.auto=tk.BooleanVar(value=True)
        bar=ttk.Frame(self.frame);bar.pack(fill="x")
        ttk.Label(bar,text="Order").pack(side="left")
        choice=ttk.Combobox(bar,textvariable=self.order,values=("Newest first","Oldest first"),width=14,state="readonly");choice.pack(side="left",padx=3)
        choice.bind("<<ComboboxSelected>>",lambda _:(on_order(self.order.get()) if on_order else None,self.draw(True)))
        ttk.Combobox(bar,textvariable=self.filter,values=("All",*LOG_COLORS),width=12,state="readonly").pack(side="left",padx=3)
        ttk.Label(bar,text="Search").pack(side="left")
        ttk.Entry(bar,textvariable=self.search,width=15).pack(side="left",padx=3)
        ttk.Checkbutton(bar,text="Auto Scroll",variable=self.auto,command=lambda:self.draw(True)).pack(side="left")
        self.text=tk.Text(self.frame,height=height,width=65,bg="#161616",fg="#dddddd",state="disabled",wrap="word")
        scroll=ttk.Scrollbar(self.frame,orient="vertical",command=self.text.yview);scroll.pack(side="right",fill="y")
        self.text.configure(yscrollcommand=scroll.set);self.text.pack(fill="both",expand=True)
        self.text._afc_web_log=self.order.get;self.text._afc_web_log_auto=self.auto.get
        for k,color in LOG_COLORS.items():self.text.tag_configure(k,foreground=color)
        for v in (self.filter,self.search):v.trace_add("write",lambda *_:self.draw(True))
    def set_lines(self,lines):
        lines=list(lines)
        if lines!=self.lines:self.lines=lines;self.draw()
    def draw(self,force=False):
        order=self.order.get();category=self.filter.get();query=self.search.get().lower()
        stamp=(tuple(self.lines),order,category,query,self.auto.get())
        if not force and stamp==self.last:return
        before=self.text.yview();first=self.last is None;self.last=stamp
        lines=reversed(self.lines) if order=="Newest first" else self.lines
        self.text.configure(state="normal");self.text.delete("1.0","end")
        for line in lines:
            kind=log_category(line)
            if (category=="All" or category==kind) and query in line.lower():self.text.insert("end",line+"\n",kind)
        self.text.configure(state="disabled")
        if self.auto.get() or first:self.text.see("1.0" if order=="Newest first" else "end")
        else:self.text.yview_moveto(before[0])

class NativeProjection:
    """Render the existing controls with ttk. Stable identities preserve entry focus.
    Unsupported controls are labelled rather than replaced with fake functions."""
    SKIP={"Scrollbar","TScrollbar"}
    BLOCK={"Tray","Exit","Restart","Check for updates","Install update","Restore previous version"}
    CONTAINERS={"Tk","Toplevel","TFrame","Frame","TLabelframe","Labelframe"}
    BUTTONS={"TButton","Button","TCheckbutton","Checkbutton","TRadiobutton","Radiobutton"}
    ENTRIES={"TEntry","Entry","TSpinbox","Spinbox","TCombobox"}
    def __init__(self,parent,channel,notify,mode=None):
        self.mode=mode;self.log_panels={}
        self.preview_parent=parent;self.preview_panel=None;self.preview_widgets={};self.preview_reader=SnapshotReader();self.preview_poll=0.
        self.page=ScrollPage(parent);self.page.pack(fill="both",expand=True)
        self.channel=channel;self.notify=notify;self.widgets={};self.structure=None;self.enabled=False;self.photos={};self.last_packet=None
    def show_previews(self,packet):
        # Passive native presentation; does not create/focus a separate window.
        now=time.time()
        if now-self.preview_poll<.8:return
        self.preview_poll=now
        session=self.channel.session
        data=self.preview_reader.get(session/"ui-images.json") if session and packet else {}
        frames=data.get("frames",[]) if fresh(data,now) and data.get("epoch")==packet.get("epoch") else []
        frames=[x for x in frames[:4] if isinstance(x,dict) and isinstance(x.get("kind"),str) and isinstance(x.get("image"),str) and len(x["image"])<=600000]
        if not frames:
            if self.preview_panel:self.preview_panel.destroy();self.preview_panel=None;self.preview_widgets={}
            return
        from PIL import Image,ImageTk
        import base64,io
        if self.preview_panel is None:
            self.preview_panel=ttk.LabelFrame(self.preview_parent,text="FC recognition / latest frame")
            self.preview_panel._afc_web_hide=True
            self.preview_panel.pack(side="right",fill="y",before=self.page)
            self.preview_scroll=ScrollPage(self.preview_panel);self.preview_scroll.canvas.configure(width=325);self.preview_scroll.pack(fill="both",expand=True)
        desired={x["kind"] for x in frames}
        for kind in set(self.preview_widgets)-desired:self.preview_widgets.pop(kind)[0].destroy()
        for frame in frames:
            kind=frame["kind"];stamp=frame.get("at",data["at"]);age=max(0.,now-stamp)
            if kind not in self.preview_widgets:
                box=ttk.Frame(self.preview_scroll.content);box.pack(fill="x",padx=4,pady=4)
                label=ttk.Label(box);label.pack(anchor="w");image=ttk.Label(box);image.pack(anchor="w")
                self.preview_widgets[kind]=[box,label,image,None,None]
            row=self.preview_widgets[kind];row[1].configure(text=kind+" | "+str(round(age,1))+" s old")
            if row[3]==stamp:continue
            try:
                raw=base64.b64decode(frame["image"],validate=True)
                with Image.open(io.BytesIO(raw)) as im:
                    if im.width>1280 or im.height>720:continue
                    im.thumbnail((320,180));photo=ImageTk.PhotoImage(im.copy(),master=row[2])
                row[2].configure(image=photo);row[3]=stamp;row[4]=photo
            except (OSError,ValueError,TypeError,tk.TclError):continue
    def send(self,*a,**kw):
        try:self.channel.send(*a,**kw)
        except Exception as exc:self.notify(str(exc))
    def signature(self,n):
        return (n.get("id"),n.get("kind"),tuple((t["id"],t["text"]) for t in n.get("tabs",[])),n.get("selected"),tuple(self.signature(c) for c in n.get("children",[])))
    def show(self,packet):
        if packet is self.last_packet:return
        n=packet.get("root") if packet else None
        if n and self.mode:
            n,request=projected_page(n,self.mode)
            if request and not getattr(self.channel,"pending",None):
                self.send("tab",request[0],request[1])
            if request:n={"id":"waiting","kind":"Tk","children":[{"id":"waiting-label","kind":"TLabel","text":"Opening FC page…","layout":{"manager":"pack"}}]}
        self.enabled=bool(packet.get("authority") or packet.get("settings_only")) if packet else False
        sig=self.signature(n) if n else None
        if not n:
            if self.structure is not None or not self.page.content.winfo_children():
                for w in self.page.content.winfo_children():w.destroy()
                self.widgets={};self.photos={};self.log_panels={};self.structure=None
                ttk.Label(self.page.content,text="Flight computer offline / starting…").pack(anchor="w",padx=12,pady=12)
            self.last_packet=packet
            return
        if sig!=self.structure:
            for w in self.page.content.winfo_children():w.destroy()
            self.widgets={};self.photos={};self.log_panels={}
            try:
                self.build(self.page.content,n,root=True)
                self.structure=sig
            except Exception:
                for w in self.page.content.winfo_children():w.destroy()
                self.widgets={};self.photos={};self.structure=None
                raise
        self.update(n);self.last_packet=packet
    def place(self,parent,w,n):
        m=n.get("layout",{});manager=m.get("manager")
        def num(k,default=0):
            try:return max(0,int(float(m.get(k,default))))
            except (TypeError,ValueError):return default
        if manager=="grid":
            r,c=num("row"),num("column")
            # A source widget may have large spacer columns; keep its actual ordering.
            w.grid(row=r,column=c,rowspan=max(1,num("rowspan",1)),columnspan=max(1,num("columnspan",1)),
                   sticky=m.get("sticky","") or "ew",padx=min(16,num("padx",3)),pady=min(12,num("pady",2)))
            if "e" in m.get("sticky",""):parent.columnconfigure(c,weight=1)
        else:
            side=m.get("side","top");side=side if side in ("top","bottom","left","right") else "top"
            fill=m.get("fill","none");fill=fill if fill in ("none","x","y","both") else "none"
            if n["kind"] in self.CONTAINERS|{"Canvas","TNotebook"} and side in ("top","bottom"):fill="both"
            w.pack(side=side,fill=fill,expand=m.get("expand") in ("1","True","true"),anchor=m.get("anchor","nw") or "nw",padx=min(16,num("padx",2)),pady=min(12,num("pady",2)))
    def build_children(self,parent,children,notebook=False):
        """Use a single geometry manager per actual local parent.
        A source snapshot may contain children managed in another Tk master,
        canvas windows or placed overlays. Preserve the grid inside its own
        host; pack/place siblings never enter that grid's master.
        """
        if notebook:
            for c in children:self.build(parent,c,root=True)
            return
        managers={c.get("layout",{}).get("manager")=="grid" for c in children}
        if len(managers)<=1:
            for c in children:self.build(parent,c)
            return
        # Mixed source layout: isolate each contiguous geometry group.
        # All group containers themselves are packed into the parent.
        host=None;previous=None
        for c in children:
            grid=c.get("layout",{}).get("manager")=="grid"
            if host is None or grid!=previous:
                host=ttk.Frame(parent);host.pack(fill="both",expand=True)
                previous=grid
            self.build(host,c)
    def build(self,parent,n,root=False):
        k=n.get("kind","");ident=n.get("id")
        if k in self.SKIP or k in self.BUTTONS and n.get("text") in self.BLOCK:return
        var=None
        if k in self.CONTAINERS or k=="Canvas" and n.get("children") or root and k!="TNotebook":
            w=ttk.LabelFrame(parent,text=n.get("text","")) if k in ("TLabelframe","Labelframe") else ttk.Frame(parent)
        elif k=="TNotebook":
            w=ttk.Frame(parent);bar=ttk.Frame(w);bar.pack(fill="x")
            for t in n.get("tabs",[]):
                b=ttk.Button(bar,text=t["text"],command=lambda tid=t["id"]:self.send("tab",ident,tid))
                b.pack(side="left",padx=2,pady=2);b.configure(state="disabled" if t["id"]==n.get("selected") or t["state"]=="disabled" else "normal")
            childhost=ttk.Frame(w);childhost.pack(fill="both",expand=True)
        elif k in self.BUTTONS:
            if k in ("TButton","Button"):
                label=n.get("text","");question=calibration_confirmation(label)
                def invoke_worker():
                    if question and not messagebox.askyesno(label,question,parent=parent.winfo_toplevel()):return
                    self.send("invoke",ident,confirm=bool(question))
                w=ttk.Button(parent,text=label,command=invoke_worker)
                w._afc_web_confirm=bool(question)
            else:
                var=tk.BooleanVar(value=n.get("checked",False))
                # Independent mirrored boolean, authoritative state restored from worker.
                w=ttk.Checkbutton(parent,text=n.get("text",""),variable=var,command=lambda:self.send("invoke",ident))
        elif k in self.ENTRIES:
            var=tk.StringVar(value=n.get("value",""))
            if k=="TCombobox":
                w=ttk.Combobox(parent,textvariable=var,values=n.get("values",[]),width=48 if any(".subregion." in str(v) or str(v).startswith("Screen_Regions.") for v in n.get("values",[])) else 16)
                w.bind("<<ComboboxSelected>>",lambda _:self.send("set",ident,var.get()))
            elif k in ("Spinbox","TSpinbox"):
                w=ttk.Spinbox(parent,textvariable=var,from_=n.get("min",0),to=n.get("max",100),increment=n.get("step",1),width=10,command=lambda:self.send("set",ident,var.get()))
            else:w=ttk.Entry(parent,textvariable=var,width=16)
            def commit(_=None):
                record=self.widgets.get(ident)
                if record and record[2]!=var.get():self.send("set",ident,var.get())
            w.bind("<Return>",commit);w.bind("<FocusOut>",commit)
        elif k in ("TLabel","Label"):
            w=ttk.Label(parent,text=n.get("text",""),justify="left",wraplength=680)
            if n.get("foreground"): 
                try:w.configure(foreground=n["foreground"])
                except tk.TclError:pass
        elif k in ("TSeparator","Separator"):w=ttk.Separator(parent)
        elif k=="TProgressbar":w=ttk.Progressbar(parent,maximum=n.get("max",100))
        elif k in ("TScale","Scale"):
            var=tk.DoubleVar(value=n.get("value",0))
            w=ttk.Scale(parent,from_=n.get("min",0),to=n.get("max",100),variable=var)
            w.bind("<ButtonRelease-1>",lambda _:self.send("set",ident,var.get()))
            w.bind("<KeyRelease>",lambda _:self.send("set",ident,var.get()))
        elif k=="Text":
            w=tk.Text(parent,height=max(2,min(12,n.get("rows",5))),width=45,wrap="word",background="#1c1c1c",foreground="#eeeeee",insertbackground="#eeeeee")
            w.bind("<FocusOut>",lambda _:self.send("set",ident,w.get("1.0","end-1c")) if self.enabled and not n.get("disabled") and self.widgets[ident][2]!=w.get("1.0","end-1c") else None)
        elif k=="Listbox" and n.get("flight_log"):
            panel=LogPanel(parent,height=15);w=panel.frame;self.log_panels[ident]=panel
        elif k=="Listbox":
            w=tk.Listbox(parent,height=7,width=45,bg="#1c1c1c",fg="#eeeeee",exportselection=False)
            def select(_):
                if self.enabled and w.curselection():self.send("select",ident,w.curselection()[0]+self.widgets[ident][3].get("offset",0))
            w.bind("<<ListboxSelect>>",select)
        elif k=="Treeview":
            cols=n.get("columns",[]);w=ttk.Treeview(parent,columns=cols,show=n.get("show") or ["headings"],height=7)
            for c,label in zip(cols,n.get("headers",[])):w.heading(c,text=label);w.column(c,width=110,minwidth=50)
            def select(_):
                if self.enabled and w.selection() and list(w.selection())!=self.widgets[ident][3].get("selected",[]):self.send("select",ident,w.selection()[0])
            def cell(e):
                row=w.identify_row(e.y);col=w.identify_column(e.x)
                if row and col.startswith("#") and int(col[1:])-1 in n.get("editable",[]):self.send("cell",ident,row,column=int(col[1:])-1)
            w.bind("<<TreeviewSelect>>",select);w.bind("<Double-1>",cell)
        elif k=="Canvas":
            w=tk.Canvas(parent,bg=n.get("background") or "#1c1c1c",height=max(70,min(280,n.get("height",125))),width=max(100,min(650,n.get("width",500))),highlightthickness=0)
        else:w=ttk.Label(parent,text="[Unsupported control: "+k+"]",foreground="#b99b63")
        if k in self.BUTTONS|self.ENTRIES:w._afc_fc_route=(self.channel,ident)
        self.widgets[ident]=[w,var,None,n]
        if root:w.pack(fill="both",expand=True)
        else:self.place(parent,w,n)
        self.build_children(childhost if k=="TNotebook" else w,n.get("children",[]),notebook=k=="TNotebook")
    def update(self,n):
        ident=n.get("id");record=self.widgets.get(ident);k=n.get("kind","")
        if record:
            w,var,previous,_=record;record[3]=n
            available=(self.enabled or ident in ("sub-mode-SRS","sub-mode-VSS")) and not n.get("disabled")
            try:
                if k in self.BUTTONS:
                    configure_changed(w,text=n.get("text",""),state="normal" if available else "disabled")
                    if var is not None:set_changed(var,n.get("checked",False))
                elif k in self.ENTRIES:
                    v=n.get("value","")
                    if w.focus_get()!=w or previous is None:set_changed(var,str(v))
                    if k=="TCombobox":
                        choices=n.get("values",[])
                        width=48 if any(".subregion." in str(v) or str(v).startswith("Screen_Regions.") for v in choices) else 16
                        configure_changed(w,values=choices,width=width,state=("readonly" if n.get("readonly") else "normal") if available else "disabled")
                    else:configure_changed(w,state=("readonly" if n.get("readonly") else "normal") if available else "disabled")
                    record[2]=v
                elif k in ("TLabel","Label"):configure_changed(w,text=n.get("text",""))
                elif k in ("TLabelframe","Labelframe"):configure_changed(w,text=n.get("text",""))
                elif k in ("TScale","Scale"):
                    if w.focus_get()!=w:set_changed(var,n.get("value",0))
                    configure_changed(w,state="normal" if available else "disabled")
                elif k=="TProgressbar":configure_changed(w,maximum=n.get("max",100),value=n.get("value",0))
                elif k=="Text":
                    v=n.get("value","")
                    if previous!=v and (not available or w.focus_get()!=w):
                        w.configure(state="normal");w.delete("1.0","end");w.insert("1.0",v)
                    w.configure(state="normal" if available else "disabled");record[2]=v
                elif k=="Listbox" and ident in self.log_panels:
                    self.log_panels[ident].set_lines(n.get("values",[]))
                elif k=="Listbox":
                    v=n.get("values",[])
                    if previous!=v:
                        w.delete(0,"end")
                        for item in v:w.insert("end",item)
                        record[2]=v
                        if not n.get("selected"):w.see("end")
                    desired=[i-n.get("offset",0) for i in n.get("selected",[])]
                    if list(w.curselection())!=desired:
                        w.selection_clear(0,"end")
                        for i in desired:
                            if 0<=i<w.size():w.selection_set(i)
                elif k=="Treeview":
                    rows=n.get("rows",[])
                    if previous!=rows:
                        w.delete(*w.get_children())
                        # Mirror records provide depth, reconstruct parent stack.
                        parents=[""]
                        for r in rows:
                            depth=min(r.get("depth",0),len(parents)-1);parents=parents[:depth+1]
                            w.insert(parents[-1],"end",iid=r["id"],text=r.get("text",""),values=r.get("values",[]),open=r.get("open",False));parents.append(r["id"])
                        record[2]=rows
                    sel=[i for i in n.get("selected",[]) if w.exists(i)]
                    if list(w.selection())!=sel:w.selection_set(sel)
                elif k=="Canvas" and not n.get("children"):
                    items=n.get("items",[])
                    if previous!=items:
                        w.delete("all")
                        for item in items:
                            kind=item["type"]
                            if kind not in ("line","rectangle","oval","text","polygon"):continue
                            keys=("fill","width","dash") if kind=="line" else ("text","fill","anchor") if kind=="text" else ("fill","outline","width","dash")
                            options={a:item[a] for a in keys if item.get(a)!="" and a in item}
                            try:getattr(w,"create_"+kind)(*item["coords"],**options)
                            except tk.TclError:pass
                        record[2]=items
            except (tk.TclError,TypeError,ValueError):pass
        for c in n.get("children",[]):self.update(c)

class InterfaceScale:
    """Supervisor-only visual scale. No game capture or calibration changes."""
    def __init__(self,root,path):
        from tkinter import font
        from EDAPProgramSettings import load_json
        self.root=root;self.path=Path(path);self.factor=1.;self.last=0.
        self.named={n:font.nametofont(n,root=root).actual() for n in font.names(root)}
        root._afc_interface_named_fonts=self.named
        self.value=tk.IntVar(value=self.normalize(load_json(self.path).get("native_interface_scale",100)))
        self.frame=ttk.Frame(root)
        # Native-only; the browser has its own persistent global slider.
        self.frame._afc_web_hide=True
        ttk.Label(self.frame,text="Interface scale").pack(side="left")
        self.label=ttk.Label(self.frame,text=str(self.value.get())+"%");self.label.pack(side="right")
        self.slider=ttk.Scale(self.frame,from_=80,to=200,variable=self.value,command=self.change,length=130);self.slider.pack(side="left",padx=4)
        self.job=None;self.apply()
        self.root.bind("<Map>",self.mapped,add="+")
    @staticmethod
    def normalize(value):
        try:return max(80,min(200,round(float(value))))
        except (ValueError,TypeError,OverflowError):return 100
    def change(self,value):
        n=self.normalize(value);self.value.set(n);self.label.configure(text=str(n)+"%")
        if self.job is not None:self.root.after_cancel(self.job)
        self.job=self.root.after(70,self.apply)
    def apply(self):
        from tkinter import font
        from EDAPProgramSettings import load_json,save_json
        self.job=None;n=self.value.get();self.factor=n/100
        for name,base in self.named.items():
            try:font.nametofont(name,root=self.root).configure(size=self.scaled(base["size"]))
            except tk.TclError:pass
        style=ttk.Style(self.root)
        for name in ("TButton","TNotebook.Tab"):
            style.configure(name,padding=(max(3,round(10*self.factor)),max(3,round(7*self.factor))))
        style.configure("Treeview",rowheight=round(24*self.factor))
        self.refresh(True)
        data=load_json(self.path);data["native_interface_scale"]=n;save_json(self.path,data)
    def scaled(self,size):
        return (-1 if size<0 else 1)*max(1,round(abs(size)*self.factor))
    def _font(self,w):
        try:
            raw=str(w.cget("font"))
            if not raw or raw in self.named:return
            state=getattr(w,"_afc_interface_font_state",None)
            if state is not None and raw==state[1]:
                if state[2]==self.factor:return
                base=state[0]
            else:
                if self.factor==1:return
                a=dict(zip(*[iter(w.tk.splitlist(w.tk.call("font","actual",raw)))]*2))
                base={k[1:]:v for k,v in a.items()};base["size"]=int(base["size"])
            font=(base["family"],self.scaled(base["size"]),base["weight"],base["slant"])
            w.configure(font=font)
            w._afc_interface_font_state=(base,str(w.cget("font")),self.factor)
        except (tk.TclError,ValueError,KeyError,AttributeError):pass
    def mapped(self,event):
        if self.factor!=1:self._font(event.widget)
    def refresh(self,force=False):
        if not force:return
        def walk(w):
            self._font(w)
            for child in w.winfo_children():walk(child)
        walk(self.root)

class MissionCache:
    def __init__(self,root):
        self.path=Path(root)/"mission-display.json";self.last=read(self.path);self.saved_at=0.
        self.reader=SnapshotReader();self.resume_reader=SnapshotReader();self.stale=None;self.stale_source=None
    def update(self,s,now=None):
        now=time.time() if now is None else now
        slot=s.active;w=s.workers.get(slot)
        p=self.reader.get(w["session"]/"ui-flight.json") if w else {}
        # A standby snapshot or a not-yet-resumed target must never replace a mission.
        pending=s.pending
        if pending and pending.get("phase")=="TRANSFERRED":
            p={}
        if w and p:
            resumed=self.resume_reader.get(w["session"]/"resume-result.json")
            if resumed.get("result")=="resumed" and p.get("at",0)<resumed.get("at",0):p={}
            if self.last.get("mission_id") and p.get("mission_id")==self.last.get("mission_id") and p.get("display",{}).get("stats",{}).get("session_jumps",0)<self.last.get("display",{}).get("stats",{}).get("session_jumps",0):p={}
        if fresh(p,now) and state_for(s,slot)=="ACTIVE" and all(k in p for k in ("display","details")):
            if not self.last.get("mission_id") or p.get("mission_id"):
                if p.get("at",0)>self.last.get("at",0):
                    self.last=dict(p,slot=slot)
                    if now-self.saved_at>=1:
                        atomic(self.path,self.last);self.saved_at=now
                return self.last,slot_title(slot)+" | Live"
        if self.last:
            # Keep the original measured statistics. Never show invented live flags.
            if self.stale_source is not self.last:
                self.stale_source=self.last
                old=dict(self.last,display=dict(self.last["display"]),details=dict(self.last["details"]))
                old["display"]["stats"]=dict(old["display"]["stats"],active=False)
                old["display"]["fsd"]=dict(label="UNKNOWN",color="#858585")
                old["details"]["left"]=None
                if "lighthouse_session" in old["display"]["stats"]:
                    old["display"]["stats"]["lighthouse_session"]={**old["display"]["stats"]["lighthouse_session"],"active":None}
                if old["details"].get("arrival_recovery"):
                    old["details"]["arrival_recovery"]={**old["details"]["arrival_recovery"],"active":None,"left":None}
                self.stale=old
            return self.stale,"Last confirmed "+slot_title(self.last.get("slot","?"))+" | "+("Handover in progress" if pending else "No fresh data")
        return {},"Waiting for flight data"


class BusView(ttk.Frame):
    """Live metadata, not payloads or authentication secrets."""
    def __init__(self,parent):
        super().__init__(parent,padding=8);self.pack(fill="both",expand=True)
        ttk.Label(self,text="AFC DATA BUS",font=("Segoe UI",15,"bold")).pack(anchor="w")
        self.status=tk.StringVar(value="Waiting for first flight computer")
        ttk.Label(self,textvariable=self.status,wraplength=730).pack(anchor="w",pady=4)
        self.summary=tk.StringVar()
        ttk.Label(self,textvariable=self.summary,wraplength=730).pack(anchor="w",pady=4)
        self.peers=ttk.Treeview(self,columns=("slot","state","age","tx","rx","topics"),show="headings",height=4)
        for k,title,width in (("slot","Computer",90),("state","State",115),("age","Last seen",95),("tx","Published",100),("rx","Reads",90),("topics","Topics",75)):
            self.peers.heading(k,text=title);self.peers.column(k,width=width,stretch=True)
        self.peers.pack(fill="x",pady=5)
        bar=ttk.Frame(self);bar.pack(fill="x")
        ttk.Label(bar,text="Live bus messages (metadata)").pack(side="left")
        self.filter=tk.StringVar(value="All")
        ttk.Combobox(bar,textvariable=self.filter,values=("All","Control","Telemetry","Errors"),state="readonly",width=12).pack(side="right")
        self.paused=tk.BooleanVar(value=False);ttk.Checkbutton(bar,text="Pause display",variable=self.paused).pack(side="right",padx=8)
        holder=ttk.Frame(self);holder.pack(fill="both",expand=True,pady=4)
        self.tree=ttk.Treeview(holder,columns=("time","from","to","topic","op","bytes"),show="headings")
        for k,title,width in (("time","Time",85),("from","From",95),("to","To",95),("topic","Topic",175),("op","Operation",90),("bytes","Bytes",65)):
            self.tree.heading(k,text=title);self.tree.column(k,width=width,stretch=True)
        scroll=ttk.Scrollbar(holder,orient="vertical",command=self.tree.yview);self.tree.configure(yscrollcommand=scroll.set)
        self.tree.pack(side="left",fill="both",expand=True);scroll.pack(side="right",fill="y")
        self.tree.tag_configure("ERROR",foreground="#ff7777")
        self.tree.tag_configure("CONTROL",foreground="#e3c553")
        self.last=0.;self.last_filter=None;self.last_event=0;self.last_total=0;self.last_at=0.
    def update(self,s,now=None):
        now=time.time() if now is None else now
        if now-self.last<.5:return
        self.last=now
        bus=getattr(s,"bus",None)
        snap=bus.monitor() if bus else dict(totals={},events=[],peers=[],port=None)
        totals=snap["totals"];count=totals.get("published",0)
        rate=max(0,count-self.last_total)/max(.001,now-self.last_at) if self.last_at else 0
        self.last_total=count;self.last_at=now
        set_changed(self.status,("LOCAL BUS 127.0.0.1:"+str(snap["port"]) if bus else "BUS OFFLINE — start a flight computer")+" | Authority: "+str(s.active or "NONE"))
        set_changed(self.summary,"Published: %d | Reads: %d | %.1f messages/s | %.2f MiB | Errors: %d | Recorder errors: %d"%(count,totals.get("reads",0),rate,totals.get("bytes",0)/1048576,totals.get("errors",0),totals.get("log_errors",0)+totals.get("log_dropped",0)))
        seen=set()
        for p in snap["peers"]:
            slot=p["slot"];seen.add(slot)
            age=max(0,now-p["last"]) if p["last"] else None
            values=(slot_title(slot),state_for(s,slot),("%.1fs"%age if age is not None else "Connecting"),p["published"],p["received"],p["topics"])
            if self.peers.exists(slot):self.peers.item(slot,values=values)
            else:self.peers.insert("","end",iid=slot,values=values)
        for slot in self.peers.get_children():
            if slot not in seen:self.peers.delete(slot)
        if self.paused.get():return
        filt=self.filter.get()
        if filt!=self.last_filter:
            self.tree.delete(*self.tree.get_children());self.last_event=0;self.last_filter=filt
        telemetry=("ready.json","mission.json","ui-view.json","ui-flight.json","ui-subscribe.json")
        for e in snap["events"]:
            if e["id"]<=self.last_event:continue
            self.last_event=e["id"]
            group="Errors" if e["op"]=="ERROR" else "Telemetry" if e["topic"] in telemetry else "Control"
            if filt not in ("All",group):continue
            values=(time.strftime("%H:%M:%S",time.localtime(e["at"])),e["source"],e["target"],e["topic"].removesuffix(".json"),e["op"],e["bytes"])
            self.tree.insert("","end",values=values,tags=("ERROR" if group=="Errors" else "CONTROL" if group=="Control" else "",))
        children=self.tree.get_children()
        for item in children[:-250]:self.tree.delete(item)
        if children:self.tree.yview_moveto(1.)
