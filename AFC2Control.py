"""Local supervisor-owned input arbiter. Managed clients have no direct input authority."""
from AFC2Registry import slot_title
import json,os,socket,socketserver,threading,time,uuid,queue,logging
from collections import deque,Counter
from pathlib import Path

# The virtual session paths are topic identifiers, NOT files in bus mode.
# All topics are session-scoped, bounded and single-authority for publication.
FC_TOPICS=frozenset(("ready.json","mission.json","boundary.json","quiesced.json",
    "accept.json","resume-result.json","parked.json","handover-progress.json",
    "ui-view.json","ui-flight.json","ui-result.json","config-state.json","config-schema.json","module-register.json","ui-images.json","srs-request.json","srs-result.json","srs-quiesced.json",
    "vss-skip.json","vss-request.json","vss-quiesced.json","vss-status.json","vss-result.json"))
SUP_TOPICS=frozenset(("request.json","decision.json","park.json","activate.json",
    "candidate.json","abort.json","source-snapshot.json","source-log-tail.json",
    "ui-subscribe.json","ui-command.json","config-policy.json","srs-activate.json","srs-reply.json","srs-status.json","srs-standby.json",
    "vss-activate.json","vss-reply.json","vss-policy.json"))
TOPICS=FC_TOPICS|SUP_TOPICS
FC_DELETE=frozenset(("activate.json","park.json","candidate.json","accept.json","resume-result.json"))
LIMIT=16*1024*1024
_LOCAL={};_LOCAL_LOCK=threading.RLock()
_LOG=logging.getLogger(__name__)
_last_bus_error=0.

def _encode(data):
    return json.dumps(data,ensure_ascii=False,separators=(",",":")).encode("utf-8")
def _pathkey(path):return os.path.normcase(os.path.abspath(path))
def local_bus(path):
    with _LOCAL_LOCK:return _LOCAL.get(_pathkey(Path(path).parent))
def _remote_session(path):
    session=os.environ.get("AFC_ALPHA_CONTROL_SESSION")
    return bool(session and os.environ.get("AFC2_BUS_PORT") and _pathkey(Path(path).parent)==_pathkey(session))

_VSS_IN=("abort.json","ui-command.json","vss-policy.json","vss-activate.json","config-policy.json")
_VSS_OUT=("ready.json","mission.json","ui-flight.json","config-state.json","vss-status.json")

def service_packets(session,packet=None):
    """One read of all status dependencies, or one status publication.

    Only the declared passive telemetry is bundled. Input and handover
    commands always use their original independently checked channels.
    """
    base=Path(session)
    if _remote_session(base/"vss-status.json"):
        if _host_lost.is_set():
            return {k:read(base/k) for k in _VSS_IN} if packet is None else {}
        return _rpc(base/"vss-status.json","survey",packet)
    if packet is None:return {k:read(base/k) for k in _VSS_IN}
    for topic in _VSS_OUT:atomic(base/topic,packet[topic])
    return {}


class DataBus:
    """Supervisor-owned memory bus. Separate listener from the input gate.
    Worker tokens are scoped to one registered launch; no cross-slot writes.
    Local supervisor calls avoid sockets. No control message is written to disk.
    """
    def __init__(self,log_path=None):
        self.lock=threading.RLock();self.peers={};self.tokens={};self.seq=0
        self.totals=Counter();self.events=deque(maxlen=400);self.event_id=0
        self.log_path=Path(log_path) if log_path else None
        self.log_queue=queue.Queue(maxsize=1024);self.stopped=threading.Event()
        bus=self
        self.channels=set()
        class Handler(socketserver.StreamRequestHandler):
            def handle(self):
                self.connection.settimeout(1.5)
                bound=None
                with bus.lock:
                    if bus.stopped.is_set():return
                    bus.channels.add(self.connection)
                    bus.totals["connections"]+=1
                try:
                    while not bus.stopped.is_set():
                        try:raw=self.rfile.readline(LIMIT+1)
                        except socket.timeout:
                            if bound:return  # inactive link, no pending operation
                            raise
                        if not raw:return
                        if len(raw)>LIMIT or not raw.endswith(b"\n"):raise ValueError("Invalid bus frame")
                        d=json.loads(raw)
                        if not isinstance(d,dict):raise ValueError("Invalid bus message")
                        if bound is not None and d.get("token")!=bound:
                            raise ValueError("Bus peer changed")
                        # Always resolve the launch token again, even on a
                        # connected stream. Never cache permission or a reply.
                        response=bus.remote(d)
                        self.wfile.write(response+b"\n")
                        if d.get("stream")!=1:return
                        bound=d["token"]
                except (OSError,ValueError,TypeError,KeyError) as exc:
                    if not bus.stopped.is_set():bus.error(str(exc))
                    try:self.wfile.write(b'{"ok":false,"error":"Bus request rejected"}\n')
                    except OSError:pass
                finally:
                    with bus.lock:bus.channels.discard(self.connection)
        class Server(socketserver.ThreadingTCPServer):
            daemon_threads=True
            allow_reuse_address=True
            request_queue_size=32
        self.server=Server(("127.0.0.1",0),Handler)
        self.port=self.server.server_address[1]
        threading.Thread(target=self.server.serve_forever,kwargs={"poll_interval":.1},daemon=True,name="AFC2-DataBus").start()
        self.recorder=None
        if self.log_path:
            self.recorder=threading.Thread(target=self._record,daemon=True,name="AFC2-BusRecorder")
            self.recorder.start()
    def _event(self,source,target,topic,op,size=0,audit=False):
        self.event_id+=1
        e=dict(id=self.event_id,at=time.time(),source=source,target=target,topic=topic,op=op,bytes=size)
        self.events.append(e)
        if audit and self.log_path:
            try:self.log_queue.put_nowait(e)
            except queue.Full:self.totals["log_dropped"]+=1
    def _record(self):
        while not self.stopped.is_set() or not self.log_queue.empty():
            try:e=self.log_queue.get(timeout=.2)
            except queue.Empty:continue
            try:
                with self.log_path.open("a",encoding="utf-8") as file:file.write(json.dumps(e,ensure_ascii=False)+"\n")
            except OSError:
                with self.lock:self.totals["log_errors"]+=1
    def error(self,reason):
        # Never record raw packets, tokens or exception text from untrusted clients.
        with self.lock:
            self.totals["errors"]+=1
            self._event("Bus","Monitor","transport","ERROR",audit=True)
    def authority_event(self,source,target):
        with self.lock:
            self._event(slot_title(source) if source else "NONE",slot_title(target) if target else "NONE","authority","AUTHORITY",audit=True)
    def register(self,session,slot,token):
        key=_pathkey(session)
        with self.lock:
            if key in self.peers or token in self.tokens:raise ValueError("Duplicate bus registration")
            self.peers[key]=dict(slot=slot,token=token,topics={},last=0.,published=0,received=0)
            self.tokens[token]=key
            self._event("Supervisor",slot_title(slot),"session","CONNECT",audit=True)
        with _LOCAL_LOCK:_LOCAL[key]=self
    def unregister(self,session):
        key=_pathkey(session)
        with self.lock:
            p=self.peers.pop(key,None)
            if p:
                self.tokens.pop(p["token"],None)
                self._event("Supervisor",slot_title(p["slot"]),"session","DISCONNECT",audit=True)
        with _LOCAL_LOCK:
            if _LOCAL.get(key) is self:_LOCAL.pop(key,None)
    def _peer(self,key,topic):
        if topic not in TOPICS or key not in self.peers:raise ValueError("Unknown bus session/topic")
        return self.peers[key]
    def _operate(self,key,topic,op,data=None,worker=False,raw=None):
        if op=="put" and raw is None:
            if not isinstance(data,dict):raise ValueError("Expected object")
            raw=_encode(data)
        with self.lock:
            p=self._peer(key,topic);fc=slot_title(p["slot"])
            if worker:p["last"]=time.time()
            if op=="get":
                self.totals["reads"]+=1
                if worker:p["received"]+=1
                return p["topics"].get(topic,(0,b"{}"))
            if op=="put":
                if topic not in (FC_TOPICS if worker else TOPICS):raise ValueError("Publication not authorized")
                if not isinstance(data,dict):raise ValueError("Expected object")
                if len(raw)>LIMIT-1024:raise ValueError("Bus payload too large")
                self.seq+=1;p["topics"][topic]=(self.seq,raw)
                self.totals["published"]+=1;self.totals["bytes"]+=len(raw);p["published"]+=int(worker)
                src,dst=(fc,"Supervisor") if worker else ("Supervisor",fc)
                audit=True
                if topic in ("vss-activate.json","vss-reply.json","vss-policy.json",
                              "srs-request.json","srs-reply.json","srs-status.json","srs-quiesced.json"):
                    # Log transitions rather than a stream of identical time
                    # refreshes. The actual data, revision and age always change.
                    fields={k:v for k,v in data.items() if k not in ("at","display","performance")}
                    signature=_encode(fields)
                    history=p.setdefault("last_audit",{})
                    audit=history.get(topic)!=signature
                    history[topic]=signature
                    if not audit:self.totals["merged_audit"]+=1
                self._event(src,dst,topic,"PUBLISH",len(raw),audit and topic not in ("vss-status.json","vss-request.json","vss-quiesced.json","ready.json","mission.json","ui-flight.json","ui-view.json","ui-subscribe.json","handover-progress.json","config-state.json","ui-images.json"))
                return self.seq,b"{}"
            if op=="delete":
                if worker and topic not in FC_DELETE:raise ValueError("Deletion not authorized")
                self.seq+=1;p["topics"].pop(topic,None);self.totals["deleted"]+=1
                self._event(fc if worker else "Supervisor","Bus",topic,"CLEAR")
                return self.seq,b"{}"
            raise ValueError("Unknown operation")
    def remote(self,d):
        # Serialize heavy telemetry outside the lock used by every FC.
        data=d.get("data")
        encoded=_encode(data) if d.get("op")=="put" and isinstance(data,dict) else None
        packet_bytes=None
        if d.get("op")=="survey" and "data" in d:
            if (not isinstance(data,dict) or set(data)!=set(_VSS_OUT) or
                    not all(isinstance(v,dict) for v in data.values())):
                raise ValueError("Unexpected status packet")
            # No JSON work for a whole VSS report while another slot needs
            # the lock. Check the exact compact UTF-8 size, braces included.
            packet_bytes={key:_encode(data[key]) for key in _VSS_OUT}
            length=1+sum(len(_encode(key))+2+len(raw) for key,raw in packet_bytes.items())
            if length>LIMIT-1024:raise ValueError("Unexpected status packet")
        with self.lock:
            self.totals["requests"]+=1
            token=d.get("token")
            key=self.tokens.get(token) if isinstance(token,str) else None
            if key is None:raise ValueError("Unknown bus client")
            if d.get("op")=="panel":
                if d.get("topic")!="ui-command.json" or "data" in d:
                    raise ValueError("Bad panel request")
                values=[]
                for name in ("ui-command.json","ui-subscribe.json"):
                    _,raw=self._operate(key,name,"get",worker=True)
                    values.append(raw)
                reply=b'{"ok":true,"data":['+b",".join(values)+b"]}"
                if len(reply)>LIMIT-1:raise ValueError("Combined status reply too large")
                return reply
            if d.get("op")=="survey":
                if self.peers[key]["slot"]!="VSS" or d.get("topic")!="vss-status.json":
                    raise ValueError("Invalid service connection")
                if "data" in d:
                    packet=d["data"]
                    # A timed-out request can complete on a later listener
                    # thread. Never roll the service back to an older sample.
                    sequence=packet["ready.json"].get("observation")
                    if sequence is not None:
                        if type(sequence) is not int or sequence<1:raise ValueError("Invalid service revision")
                        peer=self.peers[key]
                        if sequence<=peer.get("survey_revision",0):
                            self.totals["delayed_state"]+=1
                            return b'{"ok":true,"data":{}}'
                        peer["survey_revision"]=sequence
                    for topic in _VSS_OUT:self._operate(key,topic,"put",packet[topic],True,packet_bytes[topic])
                    return b'{"ok":true,"data":{}}'
                values=[]
                for name in _VSS_IN:
                    _,raw=self._operate(key,name,"get",worker=True)
                    values.append(_encode(name)+b":"+raw)
                reply=b'{"ok":true,"data":{'+b",".join(values)+b"}}"
                if len(reply)>LIMIT-1:raise ValueError("Combined status reply too large")
                return reply
            _,raw=self._operate(key,d["topic"],d["op"],data,True,encoded)
            return b'{"ok":true,"data":'+raw+b"}"
    def put(self,path,data):self._operate(_pathkey(Path(path).parent),Path(path).name,"put",data)
    def get(self,path):
        _,raw=self._operate(_pathkey(Path(path).parent),Path(path).name,"get")
        return json.loads(raw)
    def revision(self,path):
        with self.lock:
            p=self._peer(_pathkey(Path(path).parent),Path(path).name)
            return p["topics"].get(Path(path).name,(0,b"{}"))[0]
    def delete(self,path):self._operate(_pathkey(Path(path).parent),Path(path).name,"delete")
    def monitor(self):
        with self.lock:
            return dict(totals=dict(self.totals),events=list(self.events),
                peers=[dict(slot=p["slot"],last=p["last"],published=p["published"],received=p["received"],
                            topics=len(p["topics"])) for p in self.peers.values()],port=self.port)
    def close(self):
        with self.lock:
            self.stopped.set()
            channels=tuple(self.channels)
        for channel in channels:
            try:channel.shutdown(socket.SHUT_RDWR)
            except OSError:pass
        self.server.shutdown();self.server.server_close()
        for key in list(self.peers):self.unregister(key)
        if self.recorder:self.recorder.join(.5)

class _Link:
    """One synchronous link per calling thread and launch, no shared FIFO."""
    def __init__(self,address):
        self.address=address
        self.used=0.
        self.sock=socket.create_connection(("127.0.0.1",address[0]),timeout=.8)
        self.sock.settimeout(1.5)
        self.reader=self.sock.makefile("rb")

    def close(self):
        try:
            if hasattr(self,"reader"):self.reader.close()
        finally:
            if hasattr(self,"sock"):self.sock.close()

    def __del__(self):
        try:self.close()
        except OSError:pass


_links=threading.local()


def _rpc(path,op,data=None):
    token=os.environ["AFC2_TOKEN"]
    msg=dict(token=token,topic=Path(path).name,op=op)
    stream=os.environ.get("AFC2_DATA_STREAM")=="1"
    if stream:msg["stream"]=1
    if data is not None:msg["data"]=data
    raw=_encode(msg)+b"\n"
    if len(raw)>LIMIT:raise ValueError("Bus frame too large")
    address=(int(os.environ["AFC2_BUS_PORT"]),token)
    link=getattr(_links,"connection",None)
    _links.connection=None
    if link and (not stream or link.address!=address or time.monotonic()-link.used>=.8):
        link.close()
        link=None
    if not link:link=_Link(address)
    try:
        # Exactly one request, including after an ambiguous error. A broken
        # channel is discarded, never replay a write or an acceptance.
        link.sock.sendall(raw)
        response=link.reader.readline(LIMIT+1)
        if len(response)>LIMIT or not response.endswith(b"\n"):raise OSError("Incomplete bus response")
        d=json.loads(response)
        if not isinstance(d,dict) or not d.get("ok"):raise ValueError("Data bus request rejected")
        if stream:
            link.used=time.monotonic()
            _links.connection=link
        return d.get("data",{})
    finally:
        if _links.connection is not link:link.close()


def panel_read(session):
    """Only a view and subscription. No permission, broker or motor traffic."""
    path=session/"ui-command.json"
    if os.environ.get("AFC2_DATA_STREAM")=="1" and _remote_session(path):
        if _host_lost.is_set():return {},{}
        return _rpc(path,"panel")
    return read(path),read(session/"ui-subscribe.json")


def atomic(path,data):
    path=Path(path);bus=local_bus(path)
    if bus:bus.put(path,data);return
    if _remote_session(path):
        if _host_lost.is_set():return
        if path.name not in ("module-register.json","config-schema.json"):
            _rpc(path,"put",data)
            return
        # Idempotent startup descriptors only. No command, result, input or
        # handover is retransmitted here. Explicit abort still wins.
        while not _host_lost.is_set():
            try:
                _rpc(path,"put",data)
                return
            except OSError:
                _LOG.warning("Startup descriptor interrupted: %s",path.name,exc_info=True)
                if _host_lost.wait(.25) or read(path.parent/"abort.json").get("abort"):
                    raise InterruptedError("Supervisor stopped startup")
        return
    # Only ordinary persisted settings/diagnostics and legacy test fixtures.
    tmp=path.with_name(path.name+"."+uuid.uuid4().hex+".tmp")
    try:
        tmp.write_text(json.dumps(data,ensure_ascii=False),encoding="utf-8")
        for attempt in range(4):
            try:os.replace(tmp,path);break
            except PermissionError:
                if attempt==3:raise
                time.sleep(.025*(attempt+1))
    finally:
        try:tmp.unlink(missing_ok=True)
        except OSError:pass

def read(path):
    global _last_bus_error
    path=Path(path);bus=local_bus(path)
    if bus:return bus.get(path)
    if _remote_session(path):
        if _host_lost.is_set():return {"abort":True,"shutdown":True} if path.name=="abort.json" else {}
        try:return _rpc(path,"get")
        except (OSError,ValueError,KeyError):
            if time.monotonic()-_last_bus_error>5:
                _last_bus_error=time.monotonic();_LOG.warning("AFC2 data bus read unavailable: %s",path.name,exc_info=True)
            return {}
    try:
        d=json.loads(path.read_text(encoding="utf-8"))
        return d if isinstance(d,dict) else {}
    except (OSError,ValueError):return {}

def discard(path):
    path=Path(path);bus=local_bus(path)
    if bus:bus.delete(path);return
    if _remote_session(path):_rpc(path,"delete");return
    path.unlink(missing_ok=True)

def service_pixels(ap,phase):
    """The FC still receives geometry/liveness, never a service's pixels.

    Silence cannot end a wait. Pre-warm at the first return challenge, before
    the existing nonce exchange. A missing reply does not toggle the stream.
    """
    needs_frame=phase in ("probe","returning","returned","committed")
    try:
        source=getattr(getattr(ap,"scr",None),"capture_source",None)
        deliver=getattr(source,"delivery",None)
        if callable(deliver) and phase is not None:
            deliver(float("inf") if phase in ("active","hold") else None)
        # MSS is synchronous. WGC must have genuinely resumed before the
        # first receipt, the second receipt and the local flight restart.
        if needs_frame and getattr(source,"method",None)=="WGC":
            return bool(source.fresh_pixels())
        if phase=="probe" and getattr(source,"method",None)=="MSS":
            return bool(getattr(ap.scr,"using_screen",False) and ap.scr.get_screen_full() is not None)
        return True
    except Exception:
        _LOG.warning("AFC2 capture role unavailable",exc_info=True)
        return False


def wait_pulse(ap,service,binding,phase):
    """Report progress of this FC's own loop. No broker or readiness side effects."""
    try:
        monitor=getattr(ap.afc,"health",None)
        if monitor is not None:monitor.module_beat(service,binding,phase)
    except Exception:
        # Diagnostic failure never becomes an authority or flight decision.
        return


def best_effort(s,what,fn,*args,**kwargs):
    """Notifications and diagnostics cannot decide authority or block cleanup."""
    try:
        fn(*args,**kwargs)
        return True
    except Exception as exc:
        try:s.log(str(what)+" · "+type(exc).__name__+": "+str(exc)[:180])
        except Exception:_LOG.warning("AFC2: %s (%s)",what,type(exc).__name__)
        return False


def isolate(s,tx,reason,*,stop=False):
    """Rule 18: revoke the current handoff only. Never terminate participants.

    The caller keeps its original stack/checkpoint. Only an explicit operator
    request can reopen a failed transaction, and only for a new return proof.
    """
    src,dst=tx["source"],tx["target"]
    affected=(s.active in (None,src,dst) and
              (s.pending is None or s.pending is tx or
               s.pending.get("token")==tx.get("token")))
    if not affected:
        best_effort(s,"diagnosis",s.event,str(dst)+" · "+str(reason)+" · Auftrag unverändert")
        return
    gate=s._broker().gate
    old=s.active
    with gate.lock:
        if s.active not in (None,src,dst):
            return
        s.active=None
        try:gate.grant(None)
        except RuntimeError:pass  # UP retries belong to the gate
        generation=gate.generation
        pending=gate.releasing is not None
    sw,dw=s.workers.get(src),s.workers.get(dst)
    if sw and sw["state"]!="STOPPING":
        sw["state"]="HALTED" if stop else "SERVICE_WAIT"
        if stop and tx.get("kind") in ("vss","srs"):
            sw["service_stop"]=(tx["kind"],tx["token"])
    if dw and dw["state"]=="ACTIVE":
        dw["state"]="BOOTING"
        dw["started"]=time.time()
        dw["standby_reason"]="Dienstfreigabe entzogen"
    msg=str(reason).replace("\n"," ")[:380]
    tx.update(failure=msg,failed_at=time.time(),generation=generation,release_logged=not pending)
    s.pending=None if stop or not sw else dict(
        kind="hold",phase="WAITING",source=src,target=dst,token=tx["token"],tx=tx)
    if s.bus and old:
        best_effort(s,"audit",s.bus.authority_event,old,None)
    best_effort(s,"diagnosis",s.event,
        f"{dst} · FC-{src} · {tx.get('phase','Anfrage')} · {msg} · Generation {generation} · "
        +("Lösen offen" if pending else "Eingaben frei")
        +(" · Auftrag gestoppt" if stop else " · Rückgabe gesperrt"))


def begin_return(tx,now):
    tx.update(phase="RETURNING",nonce=uuid.uuid4().hex,return_at=now)


def return_step(s,tx,request,now,grant,notify):
    """A fresh two-way exchange, with no owner until both receipts match.

    A read or a write failure can never confer authority. The final message
    is stored in the local bus *before* the lock opens to the remote broker.
    """
    src=tx["source"]
    gate=s._broker().gate
    if (s.pending is not tx or s.active is not None or gate.owner or gate.held or
            gate.mouse or gate.releasing or now-tx["return_at"]>10):
        raise RuntimeError("Rücknahme offen · keine bestätigte Freigabe")
    if "accept" in request and "resume" in request:
        raise RuntimeError("Widersprüchliche Rücknahmequittung")
    if tx["phase"]=="RETURNING" and request.get("accept")==tx["nonce"]:
        tx["phase"]="RETURNED"
    elif tx["phase"]=="RETURNED" and request.get("resume")==tx["nonce"]:
        with gate.lock:
            try:
                grant(src)
                notify("committed")
            except Exception:
                s.active=None
                try:gate.grant(None)
                except RuntimeError:pass
                raise
            s.workers[src]["state"]="ACTIVE"
            s.pending=None
        return True
    notify("returning" if tx["phase"]=="RETURNING" else "returned")
    return False


def native(op,args):
    import directinput
    import win32gui,win32con
    from pynput.mouse import Controller,Button
    hwnd=win32gui.FindWindow(None,"Elite - Dangerous (CLIENT)")
    foreground=bool(hwnd and win32gui.GetForegroundWindow()==hwnd)
    if op=="up":return int(directinput._raw_release(args[0]))
    if op=="mouse_up":Controller().release(Button.left);return 1
    if op=="focus":
        if not hwnd:return 0
        if not foreground:
            win32gui.ShowWindow(hwnd,win32con.SW_NORMAL)
            win32gui.SetForegroundWindow(hwnd)
        return int(win32gui.GetForegroundWindow()==hwnd)
    if not foreground:return 0
    if op=="down":return int(directinput._raw_press(args[0]))
    if op=="mouse_down":
        c=Controller();c.position=(args[0],args[1]);c.press(Button.left);return 1
    if op=="text":
        import pyautogui
        pyautogui.write(args[0],interval=0);return 1
    return 0

class InputGate:
    def __init__(self,emit=native):
        self.emit=emit;self.lock=threading.RLock();self.owner=None
        self.held=set();self.mouse=False;self.generation=0
        self.scope=None;self.since=0;self.scoped=set();self.timed=set();self.retired=deque(maxlen=32);self.releasing=None
    def _release(self):
        failed=[]
        for key in tuple(self.held):
            try:ok=self.emit("up",[key])
            except Exception:ok=0
            if ok:self.held.discard(key)
            else:failed.append(key)
        if self.mouse:
            try:ok=self.emit("mouse_up",[])
            except Exception:ok=0
            if ok:self.mouse=False
            else:failed.append("mouse")
        return not failed
    def _finish_release(self):
        old,ticket,_=self.releasing
        if not self._release():
            return False
        if ticket:
            self.retired.append((old,ticket))
        self.releasing=None
        return True

    @staticmethod
    def _retry_release(ref,receipt):
        # Only the failed UPs. Neither a UI tick, a live service, nor a
        # subsequent request for authority is needed to finish revocation.
        delay=.025
        while True:
            time.sleep(delay)
            gate=ref()
            if gate is None:
                return
            with gate.lock:
                if gate.releasing is not receipt or gate._finish_release():
                    return
            del gate
            delay=min(.25,delay*2)

    def grant(self,token,scope=None):
        with self.lock:
            if self.releasing is not None:
                if not self._finish_release():
                    raise RuntimeError("Previous input release still pending")
                if not token:return self.generation
            receipt=(self.owner,getattr(self.scope,"ticket",None),self.generation)
            self.releasing=receipt
            self.owner=self.scope=None
            self.generation+=1
            if not self._finish_release():
                import weakref
                threading.Thread(target=InputGate._retry_release,args=(weakref.ref(self),receipt),
                                 daemon=True,name="AFC2-Release").start()
                raise RuntimeError("Could not release previous inputs; authority withheld")
            if token and token in self.scoped and scope is None:
                raise RuntimeError("Managed VSS token requires a fresh scope")
            self.since=time.perf_counter_ns()
            self.owner=token;self.scope=scope
            return self.generation
    def execute(self,token,op,args,issued=None):
        with self.lock:
            # A revoked writer needs a receipt for its own keys only. Never
            # send a late UP to the next owner, even on the same scan code.
            if op=="vss" and len(args)==3 and args[1] in ("up","seal","stop") and (token,args[0]) in self.retired:
                return 1
            if not self.owner or token!=self.owner:return 0
            if issued is None and token in self.timed:return 0
            if issued is not None and (type(issued) is not int or not self.since<=issued<=time.perf_counter_ns()):return 0
            if self.scope is not None:
                try:return self.scope.execute(self,op,args,issued)
                except Exception:
                    try:self.grant(None)
                    except RuntimeError:pass
                    return 0
            if op in ("up","down"):
                if len(args)!=1 or type(args[0]) is not int or not 1<=args[0]<=255:return 0
            elif op=="mouse_down":
                if len(args)!=2 or not all(type(a) is int and -32768<=a<=32768 for a in args):return 0
            elif op=="text":
                if len(args)!=1 or not isinstance(args[0],str) or len(args[0])!=1 or not args[0].isprintable():return 0
            elif op in ("focus","mouse_up","owns"):
                if args:return 0
                if op=="owns":return 1
            else:return 0
            # Never release an unrelated key held by the human pilot.
            if op=="up" and args[0] not in self.held:return 1
            if op=="mouse_up" and not self.mouse:return 1
            # Track even an uncertain down result, so revocation retries key-up.
            if op=="down":self.held.add(args[0])
            if op=="mouse_down":self.mouse=True
            try:result=self.emit(op,args)
            except Exception:result=0
            if not result and op in ("up","mouse_up"):
                try:self.grant(None)
                except RuntimeError:pass
                return 0
            if result and op=="up":self.held.discard(args[0])
            if result and op=="mouse_up":self.mouse=False
            return int(bool(result))

class Broker:
    def __init__(self,gate=None):
        self.gate=gate or InputGate()
        owner=self
        class Handler(socketserver.StreamRequestHandler):
            def handle(self):
                self.connection.settimeout(1)
                try:
                    d=json.loads(self.rfile.readline(4096))
                    r=owner.gate.execute(d.get("token"),d.get("op"),d.get("args",[]),d.get("issued",None))
                    self.wfile.write((str(r)+"\n").encode())
                except (OSError,ValueError,TypeError):pass
        class Server(socketserver.ThreadingTCPServer):
            daemon_threads=True
            allow_reuse_address=True
        self.server=Server(("127.0.0.1",0),Handler)
        self.port=self.server.server_address[1]
        threading.Thread(target=self.server.serve_forever,daemon=True,name="AFC2-InputBroker").start()
    def close(self):
        self.gate.grant(None);self.server.shutdown();self.server.server_close()

_host_lost=threading.Event()

def watch_host(pid):
    """Latch shutdown on loss of this exact Windows supervisor, not on IPC lag."""
    import ctypes
    from ctypes import wintypes as W
    k=ctypes.WinDLL("kernel32",use_last_error=True)
    k.OpenProcess.argtypes=[W.DWORD,W.BOOL,W.DWORD]
    k.OpenProcess.restype=W.HANDLE
    k.WaitForSingleObject.argtypes=[W.HANDLE,W.DWORD]
    k.WaitForSingleObject.restype=W.DWORD
    k.CloseHandle.argtypes=[W.HANDLE]
    handle=k.OpenProcess(0x00100000,False,pid)
    if not handle:raise ctypes.WinError(ctypes.get_last_error())
    def observe():
        try:
            k.WaitForSingleObject(handle,0xffffffff)
            _host_lost.set()
        finally:k.CloseHandle(handle)
    threading.Thread(target=observe,name="AFC2-Owner",daemon=True).start()
    return _host_lost

def managed():
    return os.environ.get("AFC_ALPHA_MANAGED")=="1"

def command(op,*args):
    if not managed() or _host_lost.is_set():return 0
    try:
        msg=json.dumps(dict(token=os.environ["AFC2_TOKEN"],op=op,args=args,issued=time.perf_counter_ns())).encode()+b"\n"
        with socket.create_connection(("127.0.0.1",int(os.environ["AFC2_PORT"])),timeout=.8) as s:
            s.sendall(msg)
            return int(s.recv(32).strip()==b"1")
    except (OSError,ValueError,KeyError):return 0

def owns():
    return not managed() or bool(command("owns"))

def typewrite(text,interval=0):
    if not managed():
        import pyautogui
        return pyautogui.typewrite(text,interval=interval)
    for char in text:
        if not command("text",char):raise RuntimeError("Input authority/focus unavailable")
        if interval:time.sleep(interval)
