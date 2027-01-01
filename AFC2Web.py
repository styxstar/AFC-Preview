"""Supervisor-owned LAN web mirror and independent FC pages.
HTTP threads only handle published snapshots and bounded requests.
"""
from AFC2Registry import slot_title
import json,queue,secrets,threading,time,socket,ipaddress,hashlib,zipfile,tempfile,contextlib,base64
from pathlib import Path
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from urllib.parse import urlsplit,parse_qs
from datetime import datetime
from html import escape
import tkinter as tk
from EDAPWebMirror import Mirror,disabled,opt,json_value,BUTTONS,ENTRIES,safe_number
from EDAPWebDesktop import PAGE,SCRIPT
from EDAPProgramSettings import load_json,save_json
from EDAPDiagnosticFiles import safe_file,preview
from AFC2Diagnostics import files,archive,snapshot,scrub
from AFC2Control import read
from AFC2NativeUI import fresh,state_for,visual_state_for
from AFC2Registry import ids as module_ids,DEFAULT_IDS
from AFC2UiBridge import display_hostname,identity_heading
import re
NETS=tuple(ipaddress.ip_network(x) for x in ("127.0.0.0/8","10.0.0.0/8","172.16.0.0/12","192.168.0.0/16"))
def private(value):
    try:return any(ipaddress.ip_address(value) in n for n in NETS)
    except ValueError:return False
def allowed(peer,host,port,names,forwarded=False):
    if forwarded or not private(peer) or not host or any(c.isspace() for c in host):return False
    parts=host.lower().split(":")
    if len(parts)>2 or len(parts)==2 and (not parts[1].isdigit() or int(parts[1])!=port):return False
    name=parts[0].rstrip(".")
    if name in names or private(name):return True
    # Accept locally resolving DNS aliases, including router suffixes. Reject
    # public names and names pointing to other hosts (DNS rebinding protection).
    try:
        resolved={a[4][0] for a in socket.getaddrinfo(name,None,socket.AF_INET)}
        local={a[4][0] for a in socket.getaddrinfo(socket.gethostname(),None,socket.AF_INET)}|{"127.0.0.1"}
        return bool(resolved) and resolved<=local and all(private(a) for a in resolved)
    except OSError:return False
BLOCK={"Tray","Exit","Restart","Web","Check for updates","Install update","Restore previous version"}
def direct_tree(n,authority):
    d=dict(n)
    if d.get("kind") in BUTTONS|ENTRIES|{"Text","Scale","TScale","Listbox","Treeview"}:
        d["disabled"]=bool(d.get("disabled") or not authority or d.get("text") in BLOCK)
    if d.get("kind")=="Treeview":d["editable"]=[]
    if d.get("children"):d["children"]=[direct_tree(c,authority) for c in d["children"]]
    return d

class Desktop(Mirror):
    def children(self,w):
        out=[]
        for c in super().children(w):
            if getattr(c,"_afc_web_hide",False):continue
            try:
                m=c.winfo_manager()
                if m in ("grid","pack","place") and str(getattr(c,m+"_info")().get("in",w))!=str(w):continue
                out.append(c)
            except tk.TclError:pass
        return out
    def editable_columns(self,w):return []
    def node(self,w):
        d=super().node(w)
        if d.get("kind")=="Button":d.update(background=str(opt(w,"background")),foreground=str(opt(w,"foreground")))
        if getattr(w,"_afc_web_local_only",False):d["disabled"]=True
        return d
    def supervisor_window(self,w):
        return isinstance(w,tk.Toplevel) and w.master is self.root and bool(getattr(w,"_afc_supervisor_web_window",False))
    def snapshot(self):
        self.registry={}
        main=self.node(self.root)
        windows=[]
        for w in self.root.winfo_children():
            if self.supervisor_window(w) and w.winfo_exists():
                n=self.node(w);n["title"]=w.title();windows.append(n)
        return json_value(dict(main=main,windows=windows,title=self.root.title(),supervisor=True,
                                 slots=self.gui.slot_status()))
    def execute(self,p):
        w=self.registry.get(p.get("id"));a=p.get("action");v=p.get("value")
        if w is None or not w.winfo_exists() or getattr(w,"_afc_web_local_only",False) or disabled(w):
            raise ValueError("Control unavailable; refresh")
        if a=="close":
            if not self.supervisor_window(w):raise ValueError("Window cannot be closed remotely")
            cmd=w.protocol("WM_DELETE_WINDOW")
            if cmd:w.tk.call(cmd)
            else:w.destroy()
            return
        parent=w
        while parent is not self.root:
            if self.supervisor_window(parent):break
            if isinstance(parent,tk.Toplevel):raise ValueError("Window unavailable")
            # A notebook page has a manager only when selected, depending on Tk.
            if not parent.winfo_manager():raise ValueError("Page changed; refresh")
            master=parent.master
            if master.winfo_class()=="TNotebook" and str(parent)!=master.select():raise ValueError("Page changed; refresh")
            parent=master
        k=w.winfo_class()
        route=getattr(w,"_afc_fc_route",None)
        if route and ((a=="invoke" and k in BUTTONS) or (a=="set" and k in ENTRIES)):
            if getattr(w,"_afc_web_confirm",False) and p.get("confirm") is not True:raise ValueError("Explicit confirmation required")
            channel,ident=route
            channel.send(a,ident,v,web=True,confirm=p.get("confirm") is True)
            return channel
        if a=="invoke" and k in BUTTONS:
            if getattr(w,"_afc_web_confirm",False) and p.get("confirm") is not True:raise ValueError("Explicit update confirmation required")
            w.invoke();return
        if a=="tab" and k=="TNotebook":
            t=self.registry.get(v)
            if t is None or str(t) not in w.tabs() or w.tab(t,"state")=="disabled":raise ValueError("Unknown tab")
            w.select(t);return
        if a=="set" and k in ENTRIES:
            if not isinstance(v,str) or len(v)>4096 or "\0" in v:raise ValueError("Invalid entry")
            if k=="TCombobox":
                if str(opt(w,"state"))=="readonly" and v not in [str(x) for x in w.tk.splitlist(w["values"])]:raise ValueError("Unknown option")
                w.set(v);w.event_generate("<<ComboboxSelected>>",when="now")
            else:
                if str(opt(w,"state"))=="readonly":raise ValueError("Read-only")
                if k in ("Spinbox","TSpinbox"):safe_number(float(v),min(float(w["from"]),float(w["to"])),max(float(w["from"]),float(w["to"])))
                w.delete(0,"end");w.insert(0,v)
                if k in ("Spinbox","TSpinbox"):
                    cmd=opt(w,"command")
                    if cmd:w.tk.call(cmd)
                else:w.event_generate("<Return>",when="now")
            return
        if a=="set" and k in ("Scale","TScale"):
            w.set(safe_number(v,min(float(w["from"]),float(w["to"])),max(float(w["from"]),float(w["to"]))))
            w.event_generate("<ButtonRelease-1>",when="now");return
        if a=="set" and k=="Text" and isinstance(v,str) and len(v)<=16000:
            w.delete("1.0","end");w.insert("1.0",v);w.event_generate("<FocusOut>",when="now");return
        if a=="select" and k=="Listbox":
            i=int(v)
            if not 0<=i<w.size():raise ValueError("Invalid row")
            w.selection_clear(0,"end");w.selection_set(i);w.event_generate("<<ListboxSelect>>",when="now");return
        if a in ("select","expand") and k=="Treeview" and isinstance(v,str) and w.exists(v):
            if a=="expand":w.item(v,open=not w.item(v,"open"))
            else:w.selection_set(v);w.focus(v);w.event_generate("<<TreeviewSelect>>",when="now")
            return
        raise ValueError("Unsupported action")

def page_for(version,slot,slots=DEFAULT_IDS,hostname=None):
    # The server's real computer name, not the browser's host alias or IP.
    host=display_hostname(hostname)
    heading=escape(identity_heading(version,host))
    role=slot_title(slot) if slot else "Supervisor"
    identity='<div class="afc-header-identity"><h1>'+heading+'</h1><div id="afcCommander" class="afc-commander">CMDR: —</div><div id="afcLink" role="status" hidden></div></div>'
    page=PAGE.replace('<h1>AFC __VERSION__ · Desktop</h1>',identity).replace("__VERSION__",escape(version+" @ "+host+" | "+role))
    page=page.replace('</style>','.afc-header-identity{min-width:0;max-width:100%;margin-right:4px}.afc-header-identity h1{margin:0;overflow-wrap:anywhere}.afc-commander{font-size:.86em;color:#bbb;margin-top:3px;overflow-wrap:anywhere}</style>')
    page=page.replace('.fc-status.ready,.fc-status.handover,.fc-status.starting{','.fc-status.ready,.fc-status.handover,.fc-status.starting,.fc-status.booting,.fc-status.waiting,.fc-status.paused,.fc-status.recovering,.fc-status.passive,.fc-status.standby{')
    links='<nav class="fc-quicklinks" aria-label="Flight computers">'+" ".join(
        f'<a class="fc-quicklink" data-fc-slot="{x}" href="/fc/{x}" target="_blank" rel="noopener"><span class="fc-status" aria-hidden="true"></span>{slot_title(x)}</a>'
        for x in slots
    )+'</nav>'
    page=page.replace('Alle Diagnosedateien als ZIP herunterladen</a>','Alle Diagnosedateien als ZIP herunterladen</a> <a href="/diagnostics/star-learning" download>Star Learning Data</a> <a href="/diagnostics/complete-learning" download>Complete Learning Data</a>')
    # Keep FC links on the left beside the AFC title, before controls that use auto margin.
    page=page.replace('<p id="logsInfo">','<p role="status" id="downloadInfo"></p><p id="logsInfo">')
    return page.replace('<a href="/" target="_blank" rel="noopener">Compact flight view</a>',links+'<a href="/" target="_blank" rel="noopener">Compact flight view</a>').replace("Compact flight view","Supervisor").replace('<button id="restart">','<button id="restart" hidden>')
def browser_script():
    script=SCRIPT.replace("const $=id", "const direct=/^\\/fc\\/([A-Z][A-Z0-9_-]{0,15})\\/?$/.exec(location.pathname)?.[1]||'';const $=id")
    script=script.replace("fetch('/desktop/state?images='","fetch((direct?'/fc/'+direct+'/state?images=':'/desktop/state?images=')")
    script=script.replace("fetch('/desktop/action',","fetch(direct?'/fc/'+direct+'/action':'/desktop/action',")
    script=script.replace("const req=dialog?'dialog':String(++serial)","const req=dialog?'dialog':clientId+':'+String(++serial)")
    script=script.replace("let epoch='',","const clientId=Math.random().toString(36).slice(2);let epoch='',")
    script=script.replace(" const quick=el('div',undefined,'row');"," if(!s.supervisor){ const quick=el('div',undefined,'row');").replace("main.append(quick);","main.append(quick); }")
    # Recover from lost/overwritten result when multiple browser clients are open.
    script=script.replace("let activeView=","let pendingAt=0;let activeView=").replace("if(!dialog)pending=true;","if(!dialog){pending=true;pendingAt=Date.now()}").replace("  renderUI(s.ui);","  if(pending&&Date.now()-pendingAt>18000){pending=false;say('Response timed out; check actual state')}renderUI(s.ui);")
    script=script.replace("fetch('/desktop/previews',","fetch(direct?'/fc/'+direct+'/previews':'/desktop/previews',").replace("fetch('/image?t='+Date.now(),","fetch((direct?'/fc/'+direct+'/image':'/image')+'?t='+Date.now(),")
    script=script.replace("const restart=['Restart','Install update','Restore previous version'].includes(label);","const restart=['Restart','Install update','Install Update','Restore previous version'].includes(label)||n.tooltip?.startsWith('Install v2.0.0-alpha.');")
    script=script.replace("function renderFcStatus(slots){","function renderCommander(name){const n=$('afcCommander');if(n)n.textContent='CMDR: '+(typeof name==='string'&&name.trim()?name:'—')}\nfunction renderFcStatus(slots){")
    script=script.replace("function renderCommander(name){", "function renderLink(info){const n=$('afcLink');if(n){n.textContent=(info?.lines||[]).join(' · ');n.hidden=!n.textContent}}\nfunction renderCommander(name){")
    # Preserve the READY state in the public CSS/API. Name it for the operator.
    script=script.replace("dot.title=state;","const label=state==='READY'?'STANDBY':state; dot.title=label;")
    script=script.replace("id+': '+state;", "id+': '+label;").replace("id+', '+state);","id+', '+label);")
    script=script.replace("state=states.get(id)||'OFFLINE'","state=states.get(id)||'UNKNOWN'")
    script=script.replace("  renderFcStatus(s.slots||[]);","  renderFcStatus(s.slots||[]);renderCommander(s.commander);renderLink(s.communication);")
    script=script.replace(" }catch(e){connected=false;$('status').textContent=restartWanted?"," }catch(e){connected=false;renderFcStatus([]);renderCommander(null);renderLink(null);$('status').textContent=restartWanted?")
    # Logs also have to work while the first Tk snapshot is still pending.
    script=script.replace(" if(!s?.main)return;\n latestUI=s;",
                          " if(!s?.main){if(activeView==='logs'||!latestUI){$('logsPanel').hidden=activeView!=='logs';$('ui').hidden=activeView==='logs'}return}\n latestUI=s;")
    return script+DOWNLOADS

DOWNLOADS=r"""
// A successful transfer must be a complete attachment, not a JSON error.
let downloading=false;
$('logsPanel').addEventListener('click',async event=>{
 const link=event.target.closest('a[download]');
 if(!link||!link.getAttribute('href')?.startsWith('/diagnostics/'))return;
 event.preventDefault();
 const status=$('downloadInfo');
 if(downloading){status.textContent='Ein Download läuft bereits.';return}
 downloading=true;
 link.setAttribute('aria-busy','true');
 status.textContent='Download wird vorbereitet …';
 try{
  const response=await fetch(link.href,{cache:'no-store'});
  if(!response.ok){
   const msg=await response.json().catch(()=>({}));
   throw Error(msg.message||('HTTP '+response.status));
  }
  const expected={'/diagnostics/zip':'AFC2-Diagnostics.zip','/diagnostics/star-learning':'AFC2-star-learning.zip',
    '/diagnostics/complete-learning':'AFC2-complete-learning.zip'}[link.pathname];
  const mime=(response.headers.get('content-type')||'').split(';')[0];
  const name=/^attachment; filename="([^"\\/]+)"$/i.exec(response.headers.get('content-disposition')||'')?.[1];
  const size=response.headers.get('content-length');
  if(!name||name!==(expected||link.download)||mime!==(expected?'application/zip':'application/octet-stream')||
     !size||!/^\d+$/.test(size))throw Error('Unerwartete Antwort des Supervisors');
  const data=await response.blob();
  if(data.size!==Number(size))throw Error('Übertragung unvollständig');
  if(expected){
   const head=new DataView(await data.slice(0,4).arrayBuffer()),end=new DataView(await data.slice(-22).arrayBuffer());
   if(data.size<22||![0x04034b50,0x06054b50].includes(head.getUint32(0,true))||
      end.getUint32(0,true)!==0x06054b50)throw Error('ZIP unvollständig');
  }
  const url=URL.createObjectURL(data),save=document.createElement('a');
  save.href=url;save.download=name;document.body.appendChild(save);save.click();save.remove();
  setTimeout(()=>URL.revokeObjectURL(url),60000);
  status.textContent=name+' · '+data.size.toLocaleString()+' Byte an den Browser übergeben.';
 }catch(e){status.textContent='Download fehlgeschlagen · '+e.message}
 finally{downloading=false;link.removeAttribute('aria-busy')}
});
"""

class Web:
    def __init__(self,root,s,channels,version):
        self.root=root;self.supervisor=s;self.gui=self;self.channels=channels;self.version=version
        self.path=s.root/"afc2-web-settings.json";prefs=load_json(self.path)
        self.enabled=prefs.get("enabled") is True
        p=prefs.get("port",8765);self.port=p if type(p)==int and 1024<=p<=65535 else 8765
        self.http=None;self.token=secrets.token_hex(24);self.mirror=Desktop(self)
        self.leases={};self.image_leases={};self.images_cache={};self.active_slot=None;self.views={};self.results={};self.pending={};self.jobs=queue.Queue(4)
        self.lock=threading.RLock();self.diagnostic_lock=threading.Lock();self.status="Web disabled";self.last=0.;self.executing=False
    def slot_status(self):
        return [dict(id=slot,state=visual_state_for(self.supervisor,slot),active=self.supervisor.active==slot)
                for slot in self.supervisor.slot_ids]
    def header_status(self):
        # Read only the published packet of the currently authorized FC.
        # Never retain a previous commander's name across a stale/changed session.
        s=self.supervisor
        slots=self.slot_status()
        slot=s.active
        worker=s.workers.get(slot)
        commander=None
        if worker and state_for(s,slot)=="ACTIVE" and not s.pending and not worker.get("ui_unresponsive"):
            try:
                packet=read(worker["session"]/"ui-flight.json")
                value=packet.get("commander")
                if (s.active==slot and s.workers.get(slot) is worker and not s.pending
                        and state_for(s,slot)=="ACTIVE" and not worker.get("ui_unresponsive")
                        and fresh(packet) and isinstance(value,str) and value.strip()):
                    commander=value.strip()[:256]
            except (OSError,ValueError,TypeError,KeyError,AttributeError):
                pass
        response=dict(slots=slots,commander=commander)
        if (getattr(s,"pending",None) or {}).get("check") and hasattr(s,"survey"):
            response["communication"]=s.survey.communication()
        return response
    def supervisor_state(self):
        # The browser consumes top-level slots, not the nested Tk projection.
        return dict(self.mirror.state(False),**self.header_status())
    def subscribed(self,slot):
        with self.lock:return bool(self.http and (time.monotonic()<self.leases.get(slot,0) or self.wants_images(slot)))
    def wants_images(self,slot):
        with self.lock:return bool(self.http and time.monotonic()<max(self.image_leases.get(slot,0),self.image_leases.get("",0) if slot==self.active_slot else 0))
    def request_images(self,slot):
        with self.lock:
            self.image_leases[slot]=time.monotonic()+4
            selected=slot or self.active_slot
            if selected:self.leases[selected]=time.monotonic()+5
            return self.images_cache.get(selected,{}) if selected==self.active_slot else {}
    def configure(self,enabled,port):
        port=int(port)
        if not 1024<=port<=65535:raise ValueError("Port 1024–65535 required")
        self.stop();self.port=port;self.enabled=bool(enabled)
        try:
            if self.enabled:self.start()
        except Exception:
            self.enabled=False;raise
        finally:save_json(self.path,dict(enabled=self.enabled,port=self.port))
    def start(self):
        if self.http:return
        owner=self;name=socket.gethostname().lower().rstrip(".");names={"localhost",name,name.split(".")[0],name.split(".")[0]+".local"}
        class Handler(BaseHTTPRequestHandler):
            def log_message(self,*a):pass
            def setup(self):
                super().setup();self.connection.settimeout(4)
            def valid(self):
                return allowed(self.client_address[0],self.headers.get("Host",""),owner.port,names,any(self.headers.get(k) is not None for k in ("Forwarded","X-Forwarded-For","X-Forwarded-Host")))
            def reply(self,status,data,ctype="application/json; charset=utf-8"):
                if isinstance(data,dict):
                    try:data=json.dumps(data,ensure_ascii=False,allow_nan=False).encode()
                    except (ValueError,TypeError):status=500;data=b'{"message":"Snapshot serialization failed"}'
                if isinstance(data,str):data=data.encode()
                self.send_response(status);self.send_header("Content-Type",ctype);self.send_header("Content-Length",str(len(data)));self.send_header("Cache-Control","no-store");self.send_header("X-Content-Type-Options","nosniff");self.send_header("X-Frame-Options","DENY");self.end_headers()
                try:self.wfile.write(data)
                except OSError:pass
            def download(self,stream,size,name,report,zipped=False):
                remaining=size
                try:
                    self.send_response(200)
                    self.send_header("Content-Type","application/zip" if zipped else "application/octet-stream")
                    self.send_header("Content-Disposition",'attachment; filename="'+name+'"')
                    self.send_header("Content-Length",str(size))
                    self.send_header("Cache-Control","no-store")
                    self.send_header("X-Content-Type-Options","nosniff")
                    self.end_headers()
                    while remaining:
                        chunk=stream.read(min(remaining,1024*1024))
                        if not chunk:raise OSError("Unvollständige Übertragung")
                        self.wfile.write(chunk)
                        remaining-=len(chunk)
                except OSError as exc:
                    self.close_connection=True
                    return report(f"abgebrochen · {name} · {size-remaining}/{size} Byte · {type(exc).__name__}")
                report(f"HTTP 200 · {name} · {size} Byte")
            def diagnostics(self,path):
                started=time.monotonic()
                request=secrets.token_hex(6)
                def report(message):
                    owner.supervisor.log(f"Diagnose {request} · {path} · {time.monotonic()-started:.3f} s · {message}")
                mode={'/diagnostics/star-learning':'star','/diagnostics/complete-learning':'complete'}.get(path)
                zipped=path=="/diagnostics/zip" or bool(mode)
                # Lists and individual files cannot consume the archive request.
                if zipped and not owner.diagnostic_lock.acquire(False):
                    report("HTTP 409 · paralleler Export")
                    return self.reply(409,{"message":"Ein Archiv wird bereits erstellt. Bitte erneut versuchen."})
                try:
                    root=owner.supervisor.root
                    if zipped:
                        name=("AFC2-"+mode+"-learning.zip") if mode else "AFC2-Diagnostics.zip"
                        with tempfile.TemporaryFile() as out:
                            size=archive(out,root,mode,request,report)
                            return self.download(out,size,name,report,True)
                    rows=files(root)
                    if path=="/diagnostics/list":return self.reply(200,{"files":[r[0] for r in rows.values()]})
                    key=parse_qs(urlsplit(self.path).query).get("id",[""])[0]
                    if key not in rows:raise ValueError("Unbekannte Diagnosedatei")
                    meta,p,base=rows[key]
                    if not safe_file(base,p):raise ValueError("Datei nicht verfügbar")
                    if path=="/diagnostics/view":
                        content=preview(meta,p)
                        content["text"]=scrub(content["text"].encode()).decode()
                        return self.reply(200,content)
                    if path=="/diagnostics/download":
                        with tempfile.SpooledTemporaryFile(max_size=2*1024*1024) as out:
                            snapshot(base,p,meta["size"],out,True)
                            size=out.tell();out.seek(0)
                            return self.download(out,size,meta["name"],report)
                    return self.reply(404,{"message":"Unknown path"})
                except Exception as exc:
                    status=400 if isinstance(exc,ValueError) else 500
                    message=str(exc)[:180] if status==400 else "Export nicht möglich · "+type(exc).__name__
                    report(f"HTTP {status} · {message}")
                    return self.reply(status,{"message":message})
                finally:
                    if zipped:owner.diagnostic_lock.release()
            def do_GET(self):
                if not self.valid():return self.reply(403,{"message":"Private network only"})
                path=urlsplit(self.path).path
                match=re.fullmatch(r"/fc/([A-Z][A-Z0-9_-]{0,15})(?:/(state|previews|image|action))?/?",path)
                slot=match[1] if match else ""
                endpoint=match[2] if match else None
                if match and slot not in owner.channels:return self.reply(404,{"message":"Unknown FC"})
                if path in ("/","/desktop") or match and endpoint is None:
                    return self.reply(200,page_for(owner.version,slot,tuple(owner.channels)),"text/html; charset=utf-8")
                if path=="/desktop.js":return self.reply(200,browser_script(),"application/javascript; charset=utf-8")
                if path=="/session":return self.reply(200,{"token":owner.token})
                if path=="/desktop/state":return self.reply(200,owner.supervisor_state())
                if path in ("/desktop/previews","/image") or endpoint in ("previews","image"):
                    packet=owner.request_images(slot)
                    if not packet or not 0<=time.time()-packet.get("at",0)<=4:packet={}
                    if path.endswith("/previews"):
                        return self.reply(200,dict(frames=packet.get("frames",[]),reason=packet.get("reason","Waiting for active FC images"),lighthouse=packet.get("lighthouse",False)))
                    if packet.get("image"):
                        try:return self.reply(200,base64.b64decode(packet["image"],validate=True),"image/jpeg")
                        except ValueError:pass
                    return self.reply(503,{"message":"Fresh active FC image unavailable"})
                if endpoint=="state":
                    with owner.lock:
                        owner.leases[slot]=time.monotonic()+5
                        view=owner.views.get(slot,{});result=owner.results.get(slot,{})
                    return self.reply(200,dict(epoch=owner.mirror.epoch,ready=bool(view),ui=view,dialog=None,busy=False,result=result,restarting=False,error="",**owner.header_status()))
                if path.startswith("/diagnostics/"):return self.diagnostics(path)
                return self.reply(404,{"message":"Unknown path"})
            def do_POST(self):
                if not self.valid() or not secrets.compare_digest(self.headers.get("X-AFC-Token",""),owner.token):return self.reply(403,{"message":"Request refused"})
                origin=self.headers.get("Origin")
                if origin and origin!="http://"+self.headers.get("Host",""):return self.reply(403,{"message":"Cross-origin request refused"})
                match=re.fullmatch(r"/fc/([A-Z][A-Z0-9_-]{0,15})/action",self.path)
                if self.path!="/desktop/action" and (not match or match[1] not in owner.channels):return self.reply(404,{"message":"Unknown path"})
                try:
                    n=int(self.headers.get("Content-Length","0"))
                    if not 0<n<=65536:raise ValueError("Invalid length")
                    p=json.loads(self.rfile.read(n))
                    if not isinstance(p,dict) or p.get("epoch")!=owner.mirror.epoch:raise ValueError("Refresh after restart")
                    if p.get("action") not in ("invoke","tab","set","select","expand","close"):raise ValueError("Unsupported action")
                    slot=self.path.split("/")[2] if self.path.startswith("/fc/") else ""
                    owner.jobs.put_nowait((time.monotonic(),slot,p))
                except queue.Full:return self.reply(409,{"message":"Controller busy"})
                except (ValueError,TypeError):return self.reply(400,{"message":"Invalid request"})
                return self.reply(202,{"message":"Queued for validation"})
        self.token=secrets.token_hex(24)
        self.mirror.epoch=secrets.token_hex(8)
        self.http=ThreadingHTTPServer(("0.0.0.0",self.port),Handler);self.http.daemon_threads=True
        threading.Thread(target=self.http.serve_forever,kwargs={"poll_interval":.1},daemon=True,name="AFC2-Web").start()
        self.status="Web: http://"+name+":"+str(self.port)
    def stop(self):
        server=self.http;self.http=None
        if server:server.shutdown();server.server_close()
        self.mirror.stop();self.jobs=queue.Queue(4)
        with self.lock:self.leases.clear();self.image_leases.clear();self.images_cache.clear();self.views.clear();self.results.clear();self.pending.clear()
        self.status="Web disabled"
    def result(self,slot,p,ok,message):
        r=dict(request=p.get("request"),ok=ok,message=str(message)[:400])
        if slot:
            with self.lock:self.results[slot]=r
        else:self.mirror.last_result=r
    def tick(self):
        if not self.http:return
        now=time.monotonic()
        with self.lock:
            if self.active_slot!=self.supervisor.active:
                self.images_cache.clear();self.active_slot=self.supervisor.active
        for slot,(p,session,ident,stamp,reply_slot) in list(self.pending.items()):
            w=self.supervisor.workers.get(slot);r=read(session/"ui-result.json") if w and w["session"]==session else {}
            if r.get("request")==ident:
                self.result(reply_slot,p,r.get("ok",False),r.get("message","OK"));del self.pending[slot]
            elif not w or w["session"]!=session or now-stamp>15:
                self.result(reply_slot,p,False,"FC changed or response timed out");del self.pending[slot]
        if now-self.last>=.8:
            self.last=now
            if self.mirror.active():
                try:
                    snap=self.mirror.snapshot();self.mirror.cached=self.mirror.cached_plain=snap;self.mirror.last_error=""
                except Exception as exc:self.mirror.last_error=str(exc)[:180]
            for slot,channel in self.channels.items():
                if not self.subscribed(slot):continue
                w=self.supervisor.workers.get(slot);p=channel.packet
                auth=bool(w and self.supervisor.active==slot and state_for(self.supervisor,slot)=="ACTIVE" and p.get("authority") and not self.supervisor.pending)
                title=slot_title(slot)+" | "+visual_state_for(self.supervisor,slot)
                if slot=="VSS" and hasattr(self.supervisor,"survey"):
                    from AFC2SurveyPanel import web_tree
                    n=web_tree(self.supervisor.survey.view())
                    with self.lock:
                        self.views[slot]=dict(main=n,windows=[],title=title,supervisor=True)
                    continue
                n=direct_tree(p["root"],auth) if w and fresh(p) and p.get("root") else dict(kind="Tk",id="offline",children=[dict(kind="TLabel",id="offline-label",text="FC not responding; use Supervisor force shutdown if needed" if w and w.get("ui_unresponsive") else "Offline / waiting for fresh FC data",layout={"manager":"pack"})])
                windows=[direct_tree(x,auth) for x in p.get("windows",[])] if w and fresh(p) else []
                with self.lock:
                    self.views[slot]=dict(main=n,windows=windows,title=title,supervisor=True)
                    if w and auth and self.wants_images(slot):
                        images=read(w["session"]/"ui-images.json")
                        if images.get("epoch")==p.get("epoch"):self.images_cache[slot]=images
        try:stamp,slot,p=self.jobs.get_nowait()
        except queue.Empty:return
        try:
            if now-stamp>2:raise ValueError("Request expired")
            self.executing=True
            if not slot:
                channel=self.mirror.execute(p)
                if channel is not None:
                    target=channel.slot;worker=self.supervisor.workers[target]
                    self.pending[target]=(p,worker["session"],channel.pending[0],now,"")
                else:self.result(slot,p,True,"OK")
                return
            channel=self.channels[slot];w=self.supervisor.workers.get(slot);packet=channel.packet
            if not w or not fresh(packet) or not packet.get("root"):raise ValueError("FC offline or data stale")
            if self.supervisor.pending:raise ValueError("Wait for handover")
            if slot in self.pending:raise ValueError("FC command pending")
            a=p["action"];ident=p.get("id")
            def find(n):
                if n.get("id")==ident:return n
                for c in n.get("children",[]):
                    found=find(c)
                    if found:return found
            authority=self.supervisor.active==slot and packet.get("authority")
            node=next((found for tree in [packet["root"],*packet.get("windows",[])] if (found:=find(direct_tree(tree,authority))) is not None),None)
            if a=="close" and not authority:raise ValueError("Standby has no flight authority")
            if not node or node.get("disabled"):raise ValueError("FC control unavailable")
            channel.send(a,ident,p.get("value"),web=True,confirm=p.get("confirm") is True)
            self.pending[slot]=(p,w["session"],channel.pending[0],now,slot)
        except Exception as exc:self.result(slot,p,False,str(exc))
        finally:self.executing=False
