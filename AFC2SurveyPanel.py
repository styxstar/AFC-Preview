"""VSS on the existing supervisor page. Transfers never start an FC."""
from datetime import datetime
from pathlib import Path
import os
import subprocess
import threading
import queue
import time

import AFC2Survey as spec
import AFC2SurveyStats as stats
from AFC2NativeUI import ScrollPage, set_changed, configure_changed


def text(value):
    return "–" if value is None else str(value)


def clock(seconds):
    if not spec.finite(seconds):return "–"
    minutes,seconds=divmod(int(seconds),60)
    return f"{minutes}:{seconds:02d}"


def brief(info):
    if info.get("communication"):
        return info["communication"]["lines"]
    item=info.get("stats") or info
    if item.get("skipped"):
        return ["Letzter Besuch · "+text(item.get("system"))+" · bereits vollständig erkundet",
                "Honk 100 % · keine Übergabe, keine Scanzeit"]
    label="Letzter Besuch" if info.get("previous") else "VSS"
    countdown=info.get("countdown")
    phase=info.get("phase","offline")
    if countdown is not None:phase+=" · noch "+text(countdown)+" s"
    title=info.get("system") or item.get("system")
    first=label+" · "+phase+(" · "+title if title else "")
    end=(" · System bestätigt" if item.get("complete") else "")
    lines=[first,"Körper "+text(item.get("known_now"))+" / "+text(item.get("total"))+
           " · neu "+text(item.get("new"))+end,
           "Scan "+clock(item.get("scan_s"))+" · Übernahme "+clock(item.get("total_s")),
           "F7 · "+("Lernen aktiv" if info.get("learning") else "Lernen aus" if info.get("learning") is False
                     else "Lernstatus offen")+" · "+text(info.get("reflection"))]
    if phase.startswith("Geradeausflug") and item.get("sco_result"):
        lines.append("Ohne SCO · "+text(item["sco_result"])[:96])
    for value in (info.get("intent"),info.get("problem") or info.get("issue")):
        if value:lines.append(" ".join(str(value).split())[:118])
    return lines


def web_tree(info):
    return dict(kind="Tk",id="vss-status",children=[
        dict(kind="TLabel",id="vss-"+str(i),text=line,layout={"manager":"pack","anchor":"w"})
        for i,line in enumerate(brief(info)+["VSS "+spec.MODULE+" · Entity "+spec.ENTITY,
                                            "Betriebswahl unter Sub Mode · Datenübertragung nur am Rechner"])])


class Panel:
    def __init__(self,parent,supervisor,action,web,notify):
        import tkinter as tk
        from tkinter import ttk
        self.s,self.c,self.web,self.notify=supervisor,supervisor.survey,web,notify
        self.root=parent.winfo_toplevel()
        self.labels=[tk.StringVar(parent) for _ in range(5)]
        self.widgets=[]
        self.entries={}
        self.last=0.
        self.log=None
        self.report=""
        self.seen=object()
        self.pending_history=False
        self.history_out=queue.SimpleQueue()
        self.cancel_history=threading.Event()
        parent.bind("<Destroy>",lambda e:self.cancel_history.set() if e.widget==parent else None,add="+")
        scroll=ScrollPage(parent)
        scroll.pack(fill="both",expand=True)
        page=scroll.content
        def row(group=page):
            holder=ttk.Frame(group)
            holder.pack(fill="x",pady=2)
            return holder
        def button(frame,title,fn,*,busy=True):
            def invoke():
                if self.web.executing:raise ValueError("Nur lokal")
                return fn()
            b=ttk.Button(frame,text=title,command=lambda:action(invoke))
            b.pack(side="left",padx=(0,5))
            b._afc_web_local_only=True
            if busy:self.widgets.append(b)
            return b
        def label(parent,index):
            ttk.Label(parent,textvariable=self.labels[index],wraplength=725,justify="left").pack(anchor="w",fill="x",pady=2)
        top=row()
        ttk.Label(top,text="VSS "+spec.MODULE+"    /    Entity "+spec.ENTITY,font=("Segoe UI",13,"bold")).pack(side="left")
        self.stop=ttk.Button(top,text="F12  ·  Auftrag stoppen",command=lambda:action(self.cancel))
        self.stop.pack(side="right")
        label(page,0)
        label(page,1)
        local=ttk.Frame(page)
        local.pack(fill="x",pady=(5,0))
        local._afc_web_hide=True
        prefs=ttk.LabelFrame(local,text="Erkundungsflug",padding=7)
        prefs.pack(fill="x")
        opts=row(prefs)
        for key,title in (("learning","Dauerhaft lernen"),("audio","Gehör")):
            var=tk.BooleanVar(parent,value=self.c.settings[key])
            self.entries[key]=var
            item=ttk.Checkbutton(opts,text=title,variable=var)
            item.pack(side="left",padx=(0,10))
        line=row(prefs)
        for key,title in (("cruise","Geradeausflug (s)"),("settle","Nach Scan vor Schließen (s)")):
            ttk.Label(line,text=title).pack(side="left")
            var=tk.StringVar(parent,value=str(self.c.settings[key]))
            self.entries[key]=var
            field=ttk.Entry(line,textvariable=var,width=7)
            field.pack(side="left",padx=(4,9))
        button(line,"Speichern",self.save,busy=False)
        auto=tk.BooleanVar(parent,value=self.c.settings["auto_focus"])
        self.entries["auto_focus"]=auto
        ttk.Checkbutton(row(prefs),text="Elite-Fokus automatisch wiederherstellen",variable=auto).pack(side="left")
        for key,title,seconds,caption in (
                ("resume","Handover on Resume","resume_delay","Vorbereitung (s)"),
                ("sco","SCO für VSS-Vorbereitung verwenden","sco_duration","SCO-Dauer (s)")):
            option=row(prefs)
            flag=tk.BooleanVar(parent,value=self.c.settings[key])
            delay=tk.StringVar(parent,value=str(self.c.settings[seconds]))
            self.entries.update({key:flag,seconds:delay})
            ttk.Checkbutton(option,text=title,variable=flag,width=39).pack(side="left")
            ttk.Label(option,text=caption).pack(side="left",padx=(4,6))
            ttk.Entry(option,textvariable=delay,width=7).pack(side="left")
        ttk.Label(prefs,text="SCO prüft hier die Eignung. Flugweg und Wärmereserve sind unbestätigt. Kein Boost.",
                  wraplength=670,justify="left").pack(anchor="w",pady=(4,0))
        label(prefs,2)
        store=ttk.LabelFrame(local,text="Gemeinsamer Lernbestand",padding=7)
        store.pack(fill="x",pady=5)
        label(store,3)
        data=row(store)
        button(data,"Ordner wählen",self.choose)
        button(data,"Import",lambda:self.transfer("import"))
        button(data,"Export",lambda:self.transfer("export"))
        button(data,"Statistik exportieren",self.metrics,busy=False)
        button(data,"Diagnose",self.diagnostics,busy=False)
        label(store,4)
        self.location()
        self.refresh(first=True)

    def history(self):
        # Populate only on the first visible visit, then after a new receipt.
        # File IO and sorting stay off Tk. Only the Tk thread touches widgets.
        if self.pending_history:
            try:receipt,self.report=self.history_out.get_nowait()
            except queue.Empty:return
            self.pending_history=False
            self.seen=receipt
            set_changed(self.labels[4],self.report)
        ticket=self.c.previous.get("ticket")
        if ticket==self.seen:return
        folder,out,cancel=self.s.root,self.history_out,self.cancel_history
        def read_summary():
            try:
                rows=stats.load_rows(folder,cancel.is_set)
                if cancel.is_set():return
                complete=sum(x["success"] is True for x in rows)
                skipped=sum(r.get("skipped") is True for r in rows)
                report=f"{len(rows)} Besuche · {skipped} bereits vollständig · {complete} mit Abschluss und Rückgabe"
                if rows:
                    last=rows[-1]
                    report+=" · zuletzt "+text(last["system"])+(" · bereits vollständig" if last.get("skipped") else " · "+clock(last["scan_s"])+" Scanzeit")
            except (OSError,ValueError,KeyError,AttributeError,TypeError):
                report="Besuchsstatistik prüfen"
            out.put((ticket,report))
        self.pending_history=True
        threading.Thread(target=read_summary,daemon=True,name="VSS · Besuchsstatistik").start()

    def location(self):
        try:value=spec.home(self.s.root)
        except (OSError,ValueError) as exc:value=str(exc)
        set_changed(self.labels[3],str(value))

    def settings(self):
        result={**self.c.settings,**{k:v.get() for k,v in self.entries.items()}}
        for name in ("cruise","settle","resume_delay","sco_duration"):result[name]=float(result[name].replace(",","."))
        return spec.options(result)

    def save(self):
        self.c.configure(self.settings())
        return "VSS gespeichert · gilt ab der nächsten Übergabe"

    def cancel(self):
        if self.c.job:return self.c.cancel_transfer()
        if self.c.armed or self.c.tx:return self.c.cancel("Bedienerstopp",manual=True)
        if "VSS" in self.s.workers:return self.s.shutdown_standby("VSS")
        return "Kein VSS-Auftrag"

    def choose(self):
        from tkinter import filedialog
        self.c.storage_guard()
        folder=filedialog.askdirectory(parent=self.root,title="F7-Datenordner oder leeren Zielordner wählen",mustexist=True)
        if not folder:return "Unverändert"
        self.c.storage_guard()
        target=spec.point(self.s.root,folder,empty=True)
        self.location()
        return "Lokaler Lernbestand gewählt · "+target.name

    def diagnostics(self):
        from tkinter import filedialog
        import json
        path=filedialog.asksaveasfilename(parent=self.root,title="Kompakte VSS-Diagnose",
                 defaultextension=".json",filetypes=[("Diagnose","*.json")],
                 initialfile=datetime.now().strftime("VSS-Diagnose-%Y%m%d-%H%M%S.json"))
        if not path:return "Unverändert"
        data=self.c.view()
        snapshot={k:data.get(k) for k in ("communication","previous_wait","phase","memory","reflection","detail","problem","armed","owner")}
        visits=stats.load_rows(self.s.root)
        log=spec.data_dir(self.s.root)/"Diagnose"/"VSS.log"
        tail=""
        if log.is_file():
            with log.open("rb") as file:
                file.seek(max(0,log.stat().st_size-32768))
                tail=file.read().decode("utf-8","replace")
        report=dict(at=time.time(),module=spec.MODULE,entity=spec.ENTITY,
                    state=snapshot,settings=self.c.settings,visits=len(visits),
                    skipped=sum(bool(row.get("skipped")) for row in visits),
                    last=[{k:v for k,v in row.items() if k in stats.FIELDS and k not in
                           ("system","address","observed_body_ids","ticket")} for row in visits[-10:]],
                    recent_log=tail)
        with Path(path).open("x",encoding="utf-8") as file:
            json.dump(report,file,indent=2,ensure_ascii=False,allow_nan=False)
        return "Lokale Diagnose exportiert · Protokoll vor Weitergabe auf private Angaben prüfen"

    def metrics(self):
        from tkinter import filedialog
        path=filedialog.asksaveasfilename(parent=self.root,title="Leistungsstatistik",defaultextension=".json",
              filetypes=[("Besuche und Zeitvergleich","*.json"),("Besuchstabelle","*.csv")],
              initialfile=datetime.now().strftime("VSS-%Y%m%d-%H%M%S.json"))
        if path:
            count=stats.export(self.s.root,path)
            return str(count)+" Besuche exportiert"
        return "Unverändert"

    def transfer(self,kind):
        from tkinter import filedialog
        self.c.storage_guard()
        where=spec.home(self.s.root)
        common=dict(parent=self.root,filetypes=[("Vollständiges VSS-Gehirn","*.zip")])
        if kind=="export":
            path=filedialog.asksaveasfilename(title="Neues privates Vollarchiv außerhalb des Gehirns",defaultextension=".zip",
                  initialfile=datetime.now().strftime("VSS-F7-Transfer-%Y%m%d-%H%M%S.zip"),**common)
        else:
            path=filedialog.askopenfilename(title="Eigenes vollständiges F7-Transferarchiv öffnen",**common)
        if not path:return "Unverändert"
        self.c.storage_guard()
        folder=spec.data_dir(self.s.root)/"Transfer"
        folder.mkdir(parents=True,exist_ok=True)
        if where!=spec.home(self.s.root):raise ValueError("Anderer Datenordner")
        spec.check_core(self.s.root,storage=kind=="export")
        self.log=folder/datetime.now().strftime("VSS-%Y%m%d-%H%M%S-%f.log")
        with self.log.open("xb") as file:
            self.c.job=subprocess.Popen([str(spec.interpreter(self.s.root)),"-B","-I","-u","-X","utf8",
                    str(spec.core(self.s.root)/"VSSBrain.py"),kind,str(path)],cwd=self.s.root,
                    env=dict(os.environ,AFC2_PARENT_PID=str(os.getpid()),AFC2_TRANSFER_PIPE="1"),
                    stdin=subprocess.PIPE,stdout=file,stderr=subprocess.STDOUT,
                    creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
        self.s.updating.add("VSS")
        return "Privates Archiv · "+kind+" läuft"

    def refresh(self,first=False):
        if time.monotonic()-self.last<.25:return
        self.last=time.monotonic()
        job=self.c.job
        if job:
            result=self.c.reap_transfer()
            try:
                with self.log.open("rb") as file:
                    file.seek(max(0,self.log.stat().st_size-4096))
                    lines=file.read().decode("utf-8",errors="replace").strip().splitlines()
            except OSError:lines=[]
            progress=lines[-1] if lines else "Daten lesen und prüfen …"
            if result is not None:
                progress=("Fertig · " if result==0 else "" if result==3 else "Fehler · ")+progress
                self.notify(progress)
                self.location()
            set_changed(self.labels[4],progress)
        data=self.c.view()
        lines=brief(data)
        set_changed(self.labels[0],"   |   ".join(lines[:3]))
        set_changed(self.labels[1],"\n".join(lines[3:]))
        banner=("Einsatz aktiv · F12 beendet den Auftrag" if self.c.permitted()
                else "Automatische Erkundung in FC-A oder FC-B unter Sub Mode wählen")
        if data.get("communication"):banner="Technische Pause · F12 beendet den Auftrag"
        if data.get("memory") is not None:banner+=" · "+str(data["memory"])+" Erfahrungen"
        set_changed(self.labels[2],banner)
        if not first and not job:
            self.history()
        blocked=bool("VSS" in self.s.workers or self.c.job or "VSS" in self.s.updating)
        for widget in self.widgets:configure_changed(widget,state="disabled" if blocked else "normal")
        configure_changed(self.stop,text="Transfer abbrechen" if self.c.job else "F12  ·  Auftrag stoppen",
                          state="normal" if self.c.job or self.c.armed or "VSS" in self.s.workers else "disabled")
