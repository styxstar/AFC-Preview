"""Optional local/VPN AFC status and bounded controls. No internet service, no login.
HTTP never calls Tk or issues keys; the GUI polls a bounded command queue.
"""
import ipaddress, json, logging, queue, secrets, threading, time, socket
from EDAPFlightDisplay import flight_display
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from EDAPAFC import atomic_json
from EDAP_data import FlagsFsdCharging, Flags2FsdHyperdriveCharging, FlagsFsdJump, FlagsInMainShip, FlagsSupercruise, FlagsDocked, FlagsLanded

LOG=logging.getLogger(__name__)
PRIVATE=tuple(ipaddress.ip_network(x) for x in ('127.0.0.0/8','10.0.0.0/8','172.16.0.0/12','192.168.0.0/16'))
def private_address(addr):
    try: return any(ipaddress.ip_address(addr) in net for net in PRIVATE)
    except ValueError: return False

def local_hostnames():
    name=socket.gethostname().lower().rstrip('.')
    short=name.split('.')[0]
    return {'localhost',name,short,short+'.local'}-{''}

def allowed_request(peer,host,port,names,forwarded=False):
    if forwarded or not private_address(peer) or not isinstance(host,str):return False
    # Server only listens on IPv4. Reject malformed authorities rather than resolving DNS.
    parts=host.lower().split(':')
    if len(parts)>2 or not parts[0] or (len(parts)==2 and (not parts[1].isdigit() or int(parts[1])!=port)):return False
    if any(c.isspace() for c in host):return False
    name=parts[0].rstrip('.')
    return name in names or private_address(name)

KEYS={'up':('PitchUpButton',.25),'down':('PitchDownButton',.25),'left':('YawLeftButton',.25),'right':('YawRightButton',.25),'rollleft':('RollLeftButton',.25),'rollright':('RollRightButton',.25),'zero':('SetSpeedZero',.15),'half':('SetSpeed50',.15),'full':('SetSpeed100',.15),'next':('TargetNextRouteSystem',.15),'target':('SelectTarget',.15),'fsd':('HyperSuperCombination',.15),'sco':('UseBoostJuice',.15)}
from EDAPInitialCalibration import PROFILES,AXES
COMMANDS=set(KEYS)|{'start','stop','cal-abort','cal-apply','star-on','star-off'}|{'cal-'+p for p in PROFILES}|{'cal-check-'+p for p in PROFILES}|{'cal-'+a+'-'+p for a in AXES for p in PROFILES}|{'cal-apply-'+a+'-'+p for a in AXES for p in PROFILES}
PAGE='''<!doctype html><html lang="de"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>AFC __VERSION__ Remote</title><style>body{background:#151922;color:#eee;font:16px system-ui;max-width:640px;margin:20px auto;padding:0 14px}h1{font-size:24px;color:#ffb357}section{border:1px solid #414b60;border-radius:10px;padding:12px;margin:12px 0}button{font:inherit;color:inherit;background:#303c50;border:1px solid #64748b;padding:12px;border-radius:6px;margin:3px;min-height:44px}button:disabled{opacity:.4}#stop{background:#743434}#start{background:#295d42}pre{white-space:pre-wrap;font:inherit;line-height:1.5}#screen{width:min(320px,100%);height:auto}small{color:#bbb}.dpad{display:grid;grid-template-columns:repeat(5,minmax(44px,1fr));grid-template-rows:repeat(3,56px);max-width:420px;margin:auto;gap:3px}.dpad button{margin:0;padding:5px;font-size:22px;touch-action:manipulation}.dpad button small{font-size:10px;display:block}.dpad .neutral{align-self:center;text-align:center;color:#999}.extras{display:flex;flex-wrap:wrap;justify-content:center}.flightgrid{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:5px;margin:8px 0}.flightgrid div{border:1px solid #414b60;border-radius:5px;padding:7px 2px;text-align:center}.flightgrid b{display:block;font: bold clamp(14px,3.8vw,22px) monospace;overflow-wrap:anywhere}.flightgrid small{font-size:10px}.wide{grid-column:1/-1}#bars{width:100%;height:115px}.wdgrid{grid-template-columns:repeat(4,minmax(0,1fr))}summary{cursor:pointer;padding:5px 0;color:#ffb357}#flightRoute{overflow-wrap:anywhere}</style><h1>AFC __VERSION__ · Fernsteuerung</h1><p><a href="/desktop" target="_blank" rel="noopener" style="color:#ffb357">Vollständige Oberfläche öffnen ↗</a></p><section><b id="state">Verbinden …</b><pre id="data"></pre><button id="start" onclick="cmd('start')">Autopilot starten</button><button id="stop" onclick="cmd('stop')">Autopilot stoppen</button><p id="result"></p></section><section><details open id="flightStats"><summary>Live-Flugstatistik</summary><div id="flightFresh"></div><div class="flightgrid"><div class="wide"><small>SESSION ACTIVE TIME</small><b id="activeTime">--:--:--</b></div><div><small>TIME IN SYSTEM</small><b id="systemTime">--:--</b></div><div><small>FSD IN</small><b id="fsdTime">--:--</b></div><div><small>FSD STATUS</small><b id="fsdState">UNKNOWN</b></div><div><small>MIN</small><b id="minTime" style="color:#55db91">--:--</b></div><div><small>AVG</small><b id="avgTime">--:--</b></div><div><small>MAX</small><b id="maxTime" style="color:#ef7373">--:--</b></div></div><small>LAST 10 JUMPS · Latest left · Blue: refuel · Purple: WD · *: Start</small><svg id="bars" viewBox="0 0 320 105" role="img" aria-label="Last ten jumps"></svg><div class="flightgrid"><div class="wide"><small>ETA TO DESTINATION</small><b id="etaTime" style="color:#ffab53">--:--:--</b><small id="flightRoute"></small></div></div><small>WATCHDOG STATISTICS – SESSION</small><div class="flightgrid wdgrid"><div><small>Starts</small><b id="wdStarts">0</b></div><div><small>Expired</small><b id="wdExpired" style="color:#ffab53">0</b></div><div><small>Completed</small><b id="wdSuccess" style="color:#55db91">0</b></div><div><small>Failed</small><b id="wdFailed" style="color:#ef7373">0</b></div></div></details></section><section><label><input type="checkbox" id="live"> Spielbild (max. 320 × 180, 1 FPS)</label><br><img id="screen" hidden alt="Spielbild"><p id="imageState" aria-live="polite"></p></section><section><b>Manuelle Steuerung</b><p><small>Nur bei gestopptem Autopiloten. Kurze Tastendrücke; bei Bedarf wird Elite aktiviert. Windows kann den Fokuswechsel verweigern.</small></p><div id="controls"><div id="dpad" class="dpad"><span class="neutral" style="grid-area:2/3">●</span></div><div id="extras" class="extras"></div></div><p id="manualResult" aria-live="polite"></p></section><section><b>Initial calibration / Sternlernen</b><p><small>Clear space, WGC, off-centre route target. Set matching throttle first. Supervise every movement.</small></p><select id="calProfile"><option>Speed0</option><option>Speed50</option><option>Speed100</option><option selected>SCSpeed0</option><option>SCSpeed50</option><option>SCSpeed100</option></select><div id="calAxes"></div><button id="calCheck" onclick="cmd('cal-check-'+document.getElementById('calProfile').value)">Check reference</button><button id="calStop" onclick="cmd('cal-abort')">Abort</button><pre id="calState"></pre><label><input id="starEnable" type="checkbox" onchange="cmd(this.checked?'star-on':'star-off')"> Star observation only</label><pre id="starState"></pre></section><script>const labels={up:'Pitch ↑',down:'Pitch ↓',left:'Yaw ←',right:'Yaw →',rollleft:'Roll ↶',rollright:'Roll ↷',zero:'0 %',half:'50 %',full:'100 %',next:'Nächstes Routenziel',target:'Ziel voraus',fsd:'FSD',sco:'Boost / SCO'};const ui=Object.fromEntries(['controls','result','start','stop','state','data','live','screen'].map(k=>[k,document.getElementById(k)]));let token='__TOKEN__';ui.live.checked=false;let busy=false,online=false,idle=false;const pos={up:[1,3,'↑','Pitch'],down:[3,3,'↓','Pitch'],left:[2,2,'←','Yaw'],right:[2,4,'→','Yaw'],rollleft:[2,1,'↶','Roll'],rollright:[2,5,'↷','Roll']};for(const [k,v] of Object.entries(labels)){const b=document.createElement('button');b.textContent=v;b.title=v;b.setAttribute('aria-label',v);b.onclick=()=>cmd(k);b.disabled=true;if(pos[k]){const [r,c,a,l]=pos[k];b.style.gridArea=r+'/'+c;b.textContent=a;const s=document.createElement('small');s.textContent=l;b.appendChild(s);document.getElementById('dpad').appendChild(b)}else document.getElementById('extras').appendChild(b)}async function cmd(c){if(busy||!online)return;busy=true;try{const r=await fetch('/command',{method:'POST',headers:{'Content-Type':'application/json','X-AFC-Token':token},body:JSON.stringify({command:c})});ui.result.textContent=(await r.json()).message}catch(e){ui.result.textContent='Verbindung unterbrochen'}finally{busy=false}}const calButtons={};for(const [axis,label] of Object.entries({pit:'Pitch',yaw:'Yaw',roll:'Roll'})){const row=document.createElement('div'),b=document.createElement('button'),apply=document.createElement('button'),status=document.createElement('small');b.textContent='Calibrate '+label;b.disabled=true;b.onclick=()=>{if(confirm('Calibrate '+label+'? Clear space, matching throttle and target. Supervise movement.'))cmd('cal-'+axis+'-'+document.getElementById('calProfile').value)};apply.textContent='Apply '+label;apply.disabled=true;apply.onclick=()=>{if(confirm('Apply only '+label+' candidate?'))cmd('cal-apply-'+axis+'-'+document.getElementById('calProfile').value)};row.append(b,apply,status);document.getElementById('calAxes').append(row);calButtons[axis]={b,apply,status}}function renderCalibration(s){const c=s.calibration,p=document.getElementById('calProfile').value,rows=c.profiles?.[p]||{},colors={idle:'#555b65',running:'#9b721c',success:'#237b43',failed:'#a83333'};for(const [axis,{b,apply,status}] of Object.entries(calButtons)){const r=rows[axis]||{};b.disabled=!s.idle;b.style.background=colors[r.status]||colors.idle;apply.disabled=!s.idle||!r.ready||r.applied;status.textContent=(r.status||'idle')+(r.applied?' / applied':'')+' | '+(r.status==='running'&&c.axis===axis?c.count:r.count||0)+' samples'+(r.status==='failed'?' | '+r.message:'')}document.getElementById('calProfile').disabled=c.busy;document.getElementById('calCheck').disabled=!s.idle;document.getElementById('calStop').disabled=!c.busy}function updateButtons(){ui.start.disabled=!online||!idle;ui.stop.disabled=!online;for(const b of ui.controls.querySelectorAll('button'))b.disabled=!online||!idle}function put(id,value){document.getElementById(id).textContent=value}function dur(v,h=false){if(!Number.isFinite(v))return h?'--:--:--':'--:--';const n=Math.max(0,Math.round(v)),pad=x=>String(x).padStart(2,'0');return h?pad(Math.floor(n/3600))+':'+pad(Math.floor(n/60)%60)+':'+pad(n%60):pad(Math.floor(n/60))+':'+pad(n%60)}function renderFlight(s){const st=s.stats,e=s.eta;put('flightFresh','');put('activeTime',dur(st.session_active_seconds,true));put('systemTime',s.system_time);put('fsdTime',dur(s.left));put('fsdState',s.fsd.label);document.getElementById('fsdState').style.color=s.fsd.color;document.getElementById('fsdState').title=s.fsd.estimated?'Estimated charge completion; not a confirmed game flag':'';put('minTime',dur(st.session_min_seconds));put('avgTime',dur(st.session_average_seconds));put('maxTime',dur(st.session_max_seconds));put('etaTime',(e.state==='Current leg overdue'?'≥ ':'')+dur(e.seconds,true));put('flightRoute',e.remaining==null?e.state:'Remaining: '+e.remaining+' | '+e.source+' | '+e.state+(e.source==='NavRoute'?' | '+e.destination:''));const wd=st.watchdog_session;for(const [id,k] of Object.entries({wdStarts:'watchdog_starts',wdExpired:'watchdog_expired',wdSuccess:'watchdog_success',wdFailed:'watchdog_failed'}))put(id,wd[k]??0);const chart=document.getElementById('bars'),ns='http://www.w3.org/2000/svg';chart.replaceChildren();function node(tag,attrs,t){const el=document.createElementNS(ns,tag);for(const [k,v] of Object.entries(attrs))el.setAttribute(k,v);if(t!=null)el.textContent=t;chart.appendChild(el)}const vals=st.session_recent_intervals||[],avg=st.session_average_seconds,scale=80/Math.max(1,avg||0,...vals);vals.slice(0,10).forEach((v,i)=>{const x=i*32+2,h=v*scale,base=88,part=st.session_recent_partial[i];node('rect',{x,y:base-h,width:28,height:h,fill:part?'#888888':!avg||v<=avg?'#55bd85':v<=avg*1.2?'#dba747':'#e56b65'});const r=st.session_recent_refuel[i];if(r!=null)node('rect',{x,y:base-h,width:28,height:Math.min(h,Math.max(1,r*scale)),fill:'#387ec4'});if(st.session_recent_watchdog[i]){node('rect',{x,y:base-Math.min(h,13),width:28,height:Math.min(h,13),fill:'#9560cf'});node('text',{x:x+14,y:base-3,'text-anchor':'middle','font-size':8,fill:'#fff'},'WD')}node('text',{x:x+14,y:101,'text-anchor':'middle','font-size':8,fill:'#ddd'},dur(v)+(part?'*':''))});if(avg)node('line',{x1:0,x2:320,y1:88-avg*scale,y2:88-avg*scale,stroke:'#ddd','stroke-dasharray':'3 3'});}
async function refresh(){try{const r=await fetch('/status',{cache:'no-store'});if(!r.ok)throw Error();const s=await r.json();if(!online){const session=await fetch('/session',{cache:'no-store'});if(!session.ok)throw Error();token=(await session.json()).token}online=true;idle=s.idle;renderCalibration(s);put('calState',s.calibration.state+' | '+s.capture_method+' | '+(s.speed_demand||'—')+' | '+s.calibration.count+' samples\\n'+JSON.stringify(s.calibration.curves));document.getElementById('starEnable').checked=s.star_enabled;put('starState',s.star_reference.state+' | '+s.star_reference.processed+' processed | '+(s.star_reference.ms??'—')+' ms');ui.state.textContent=s.active?'AUTOPILOT AKTIV':s.idle?'AUTOPILOT INAKTIV':'ANDERE FUNKTION / STOPPVORGANG';const st=s.stats;renderFlight(s);ui.data.textContent=`Status: ${s.state}\nCommander: ${s.commander||'—'}\nShip: ${s.ship||'—'}\nSystem: ${s.system||'—'}\nZiel: ${s.target||'—'}\nRoute: ${s.route}\nTreibstoff: ${s.fuel??'—'} %\nIm System: ${s.elapsed??'—'} s | FSD in: ${s.left??'—'} s\n${s.timer}\nSprünge: ${st.session_jumps} | Ø ${st.session_average_seconds??'—'} s\nWatchdog: ${st.watchdog_session.watchdog_starts} / ${st.watchdog_session.watchdog_expired} / ${st.watchdog_session.watchdog_success} erfolgreich\n${s.capture_method||''}\n${s.message||''}`;document.getElementById('manualResult').textContent=s.message||'';}catch(e){online=false;idle=false;ui.state.textContent='OFFLINE';put('flightFresh','Offline – letzte Messwerte');put('fsdState','UNKNOWN');document.getElementById('fsdState').style.color='#858585';ui.screen.hidden=true}updateButtons();setTimeout(refresh,1000)}refresh();let imageUrl=null;const imageState=document.getElementById('imageState');function clearImage(){ui.screen.hidden=true;ui.screen.removeAttribute('src');if(imageUrl){URL.revokeObjectURL(imageUrl);imageUrl=null}}ui.live.onchange=()=>{if(!ui.live.checked){clearImage();imageState.textContent=''}};async function refreshImage(){try{if(ui.live.checked&&online){const r=await fetch('/image',{cache:'no-store'});if(!ui.live.checked){clearImage();return}if(!r.ok){const d=await r.json();clearImage();imageState.textContent=d.message||'Spielbild nicht verfügbar';return}const b=await r.blob();if(!ui.live.checked)return;const url=URL.createObjectURL(b);if(imageUrl)URL.revokeObjectURL(imageUrl);imageUrl=url;ui.screen.src=url;ui.screen.hidden=false;imageState.textContent=''}else{clearImage();imageState.textContent=ui.live.checked?'Warte auf Verbindung …':''}}catch(e){clearImage();imageState.textContent=ui.live.checked?'Bildübertragung unterbrochen':''}finally{setTimeout(refreshImage,1000)}}refreshImage();</script><section><a href="/desktop" target="_blank" rel="noopener" style="display:block;color:#ffb357;padding:12px;font-weight:bold">Vollständige Oberfläche öffnen ↗</a><small>Separater Browser-Tab · Privates Netz</small></section></html>'''

class RemoteServer:
    def __init__(self,gui):
        self.gui=gui; self.ap=gui.ed_ap; self.root=gui.root
        self.path=Path('configs/afc_remote.json'); self.enabled=False; self.port=8765
        self.http=None; self.timer=None; self.commands=queue.Queue(maxsize=1); self.token=secrets.token_hex(24)
        from EDAPWebMirror import Mirror
        self.mirror=Mirror(self)
        self.message=''; self.snapshot={}; self.image_lock=threading.Lock(); self.last_image=None; self.image_at=0.; self.image_error='Spielbild nicht verfügbar'; self.image_log_at=0.; self.image_slow_until=0.
        try:
            d=json.loads(self.path.read_text(encoding='utf-8'))
            if type(d.get('port')) is int and 1024<=d['port']<=65535:self.port=d['port']
            self.enabled=d.get('enabled') is True
        except (OSError,ValueError,TypeError):pass
    def configure(self,enabled,port):
        import os
        if os.environ.get("AFC_ALPHA_MANAGED")=="1":raise ValueError("Use Supervisor Web settings")
        port=int(port)
        if not 1024<=port<=65535: raise ValueError('Port 1024–65535 erforderlich')
        self.stop(); self.port=port; self.enabled=bool(enabled)
        if self.enabled:
            try:self.start()
            except Exception:self.enabled=False;raise
        atomic_json(self.path,{'enabled':self.enabled,'port':self.port})
    def start(self):
        if self.http:return
        import os
        if os.environ.get("AFC_ALPHA_MANAGED")=="1":return
        owner=self; names=local_hostnames()
        diagnostic_lock=threading.Lock()
        class Handler(BaseHTTPRequestHandler):
            def log_message(self,*args):pass
            def setup(self):
                super().setup();self.connection.settimeout(3)
            def allowed(self):
                return allowed_request(self.client_address[0],self.headers.get('Host',''),owner.port,names,any(self.headers.get(k) is not None for k in ('X-Forwarded-For','Forwarded','X-Forwarded-Host')))
            def reply(self,status,data,ctype='application/json; charset=utf-8'):
                if isinstance(data,dict):
                    try:data=json.dumps(data,ensure_ascii=False,allow_nan=False).encode('utf-8')
                    except (TypeError,ValueError,RecursionError) as exc:
                        LOG.error("Web response serialization failed for %s: %s",self.path.split('?',1)[0],exc)
                        status=500
                        data=json.dumps({'message':'Web response serialization failed','detail':str(exc)[:180]}).encode('utf-8')
                if isinstance(data,str):data=data.encode('utf-8')
                self.send_response(status);self.send_header('Content-Type',ctype);self.send_header('Content-Length',str(len(data)));self.send_header('Cache-Control','no-store');self.send_header('X-Content-Type-Options','nosniff');self.send_header('X-Frame-Options','DENY');self.end_headers()
                try:self.wfile.write(data)
                except OSError:pass
            def diagnostic(self,path):
                from EDAPDiagnosticFiles import catalogue,lookup,bundle,preview
                from urllib.parse import urlsplit,parse_qs
                root=Path(__file__).resolve().parent
                current=getattr(getattr(owner.ap,'jn',None),'current_log',None)
                journal=Path(current).parent if current else None
                if not diagnostic_lock.acquire(blocking=False):
                    return self.reply(409,{'message':'Diagnose beschäftigt'})
                try:
                    if path=='/diagnostics/list':
                        return self.reply(200,{'files':[r[0] for r in catalogue(root,journal).values()]})
                    if path=='/diagnostics/zip':
                        stream,size=bundle(root,journal)
                        with stream:self.download(stream,size,'AFC-Diagnose.zip')
                        return
                    if path not in ('/diagnostics/view','/diagnostics/download'):
                        return self.reply(404,{'message':'Unbekannt'})
                    key=parse_qs(urlsplit(self.path).query).get('id',[''])[0]
                    meta,p,base=lookup(root,journal,key)
                    if path.endswith('/view'):return self.reply(200,preview(meta,p))
                    with p.open('rb') as stream:
                        self.download(stream,meta['size'],meta['name'])
                except (OSError,ValueError) as exc:
                    return self.reply(400,{'message':str(exc)[:180]})
                finally:diagnostic_lock.release()
            def download(self,stream,size,name):
                self.send_response(200)
                self.send_header('Content-Type','application/octet-stream')
                self.send_header('Content-Disposition','attachment; filename="'+name+'"')
                self.send_header('Content-Length',str(size))
                self.send_header('Cache-Control','no-store')
                self.send_header('X-Content-Type-Options','nosniff')
                self.end_headers()
                try:
                    while size:
                        data=stream.read(min(size,1024*1024))
                        if not data:break
                        self.wfile.write(data);size-=len(data)
                except (OSError,ConnectionError):pass
            def do_GET(self):
                if not self.allowed():return self.reply(403,{'message':'Nur privates Netz'})
                path=self.path.split('?',1)[0]
                if path.startswith('/diagnostics/'):return self.diagnostic(path)
                if path=='/':
                    from EDAPVersion import version
                    return self.reply(200,PAGE.replace('__VERSION__',version()).replace('__TOKEN__',owner.token),'text/html; charset=utf-8')
                if path=='/session':return self.reply(200,{'token':owner.token})
                if path=='/desktop':
                    from EDAPWebDesktop import PAGE as DESKTOP_PAGE
                    from EDAPVersion import version
                    return self.reply(200,DESKTOP_PAGE.replace('__VERSION__',version()),'text/html; charset=utf-8')
                if path=='/desktop.js':
                    from EDAPWebDesktop import SCRIPT
                    return self.reply(200,SCRIPT,'application/javascript; charset=utf-8')
                if path=='/desktop/previews':return self.reply(200,owner.mirror.previews())
                if path=='/desktop/state':

                    from urllib.parse import parse_qs,urlsplit
                    images=parse_qs(urlsplit(self.path).query).get('images',['0'])[0]=='1'
                    return self.reply(200,owner.mirror.state(images))
                if path=='/status':
                    if time.monotonic()-owner.snapshot.get('updated',0)>5:return self.reply(503,{'message':'GUI-Status veraltet'})
                    return self.reply(200,owner.snapshot)
                if path=='/image':
                    im,reason=owner.capture()
                    return self.reply(200,im,'image/jpeg') if im else self.reply(503,{'message':reason})
                return self.reply(404,{'message':'Unbekannt'})
            def do_POST(self):
                if not self.allowed() or self.headers.get('X-AFC-Token')!=owner.token:return self.reply(403,{'message':'Anfrage abgelehnt'})
                # No CORS, no cross-origin commands. Token is anti-CSRF, not a login/password.
                origin=self.headers.get('Origin');host=self.headers.get('Host','')
                if origin and origin!='http://'+host:return self.reply(403,{'message':'Fremder Ursprung'})
                if self.path=='/desktop/action':

                    try:
                        n=int(self.headers.get('Content-Length','0'))
                        if not 0<n<=65536 or owner.http is not self.server:raise ValueError('Invalid request')
                        data=json.loads(self.rfile.read(n))
                        owner.mirror.submit(data)
                    except queue.Full:return self.reply(409,{'message':'Steuerung beschäftigt'})
                    except (ValueError,TypeError,AttributeError) as exc:return self.reply(400,{'message':str(exc)[:180]})
                    return self.reply(202,{'message':'Befehl zur Prüfung angenommen'})
                if self.path!='/command':return self.reply(404,{'message':'Unbekannt'})
                try:
                    n=int(self.headers.get('Content-Length','0'))
                    if not 0<n<=200:raise ValueError()
                    cmd=json.loads(self.rfile.read(n)).get('command')
                    if cmd not in COMMANDS:raise ValueError()
                    if owner.http is not self.server:raise ValueError()
                    owner.commands.put_nowait((time.monotonic(),cmd))
                except queue.Full:return self.reply(409,{'message':'Steuerung beschäftigt'})
                except (ValueError,TypeError,AttributeError):return self.reply(400,{'message':'Ungültiger Befehl'})
                return self.reply(202,{'message':'Befehl zur Prüfung angenommen'})
        self.http=ThreadingHTTPServer(('0.0.0.0',self.port),Handler);self.http.daemon_threads=True
        threading.Thread(target=self.http.serve_forever,kwargs={'poll_interval':.1},daemon=True,name='AFC-Remote').start()
        self.message='Remote aktiv';self.mirror.start();self.poll()
    def stop(self):
        self.mirror.stop()
        if self.timer is not None:
            try:self.root.after_cancel(self.timer)
            except Exception:pass
            self.timer=None
        server=self.http;self.http=None
        if server:
            server.shutdown();server.server_close()
        self.commands=queue.Queue(maxsize=1);self.last_image=None;self.image_at=0.
        if hasattr(self,'flight_snapshot'):del self.flight_snapshot
    def idle(self):
        from EDAPCapture import idle
        return idle(self.ap)
    def execute(self,cmd):
        a=self.ap;e=a.afc.early
        if cmd in ('stop','cal-abort') and getattr(getattr(a.afc,'lighthouse_test',None),'busy',False) is True:
            a.afc.lighthouse_test.cancel();return 'Lighthouse test stop requested'
        if cmd in ('stop','cal-abort') and a.afc.calibration.busy:
            a.afc.calibration.cancel();return 'Calibration stop requested'
        if cmd=='cal-abort':return 'Calibration not running'
        if cmd=='stop':
            self.gui.callback('fsd_stop');return 'Stopp angefordert (kein automatischer FSD-Toggle)'
        if cmd in ('star-on','star-off'):
            a.afc.set_option('star_reference',cmd=='star-on');return 'Star observation option changed'
        if cmd.startswith('cal-'):
            if self.mirror.busy and not getattr(self.mirror,'internal',False):return 'Refused: desktop action running'
            if cmd=='cal-apply':return a.afc.calibration.apply()
            if cmd.startswith('cal-apply-'):
                _,_,axis,profile=cmd.split('-')
                return a.afc.calibration.apply(profile,axis)
            if cmd.startswith('cal-check-'):return a.afc.calibration.request(cmd[10:],check_only=True)
            parts=cmd.split('-')
            if len(parts)==3:return a.afc.calibration.request(parts[2],axis=parts[1])
            return a.afc.calibration.request(cmd[4:])
        if self.mirror.busy and not getattr(self.mirror,'internal',False):return 'Refused: desktop action running'
        if not self.idle():return 'Abgelehnt: zuerst Autopilot vollständig stoppen'
        d=e.status();ship=dict(getattr(a.jn,'ship',{}))
        if not d or not d['Flags']&FlagsInMainShip or d.get('GuiFocus')!=0 or d['Flags']&(FlagsFsdJump|FlagsDocked|FlagsLanded):return 'Abgelehnt: kein bestätigter Cockpit-Flugzustand'
        if cmd=='start':
            # Only clear stale ownership after the game has confirmed idle FSD.
            if e.owned and not (d['Flags']&(FlagsFsdCharging|FlagsFsdJump)) and not (d['Flags2']&Flags2FsdHyperdriveCharging): e.owned=False; e.committed=False
            if e.owned or not ship.get('target') or ship['target']==ship.get('cur_star_system') or (d.get('Destination') or {}).get('Name')!=ship['target'] or d['Flags']&FlagsFsdCharging or d['Flags2']&Flags2FsdHyperdriveCharging:return 'Abgelehnt: Ziel oder FSD-Zustand unklar'
            self.gui.callback('fsd_start');return 'Autopilotstart angefordert'
        import win32gui
        hwnd=win32gui.FindWindow(None,'Elite - Dangerous (CLIENT)')
        if not hwnd or not win32gui.IsWindowVisible(hwnd) or win32gui.IsIconic(hwnd):return 'Abgelehnt: Elite nicht sichtbar oder minimiert'
        if win32gui.GetForegroundWindow()!=hwnd:
            try:win32gui.SetForegroundWindow(hwnd)
            except Exception as exc:LOG.info('AFC remote focus refused: %s',exc)
            if win32gui.GetForegroundWindow()!=hwnd:return 'Abgelehnt: Windows verweigert Fokuswechsel zu Elite'
        if win32gui.GetForegroundWindow()!=hwnd:return 'Abgelehnt: Fokus verloren'
        key,hold=KEYS[cmd]
        if key not in a.keys.keys:return 'Keine Tastenbelegung für '+key
        try:a.keys.send(key,hold=hold)
        finally:
            # Bounded pulse, release even if key sender throws.
            try:a.keys.send(key,state=0)
            except Exception:pass
        if cmd in ('zero','half','full'):a.speed_demand=('SC' if d['Flags']&FlagsSupercruise else '')+'Speed'+{'zero':'0','half':'50','full':'100'}[cmd]
        return 'Ausgeführt: '+cmd
    def poll(self):
        if not self.http:return
        try:
            a=self.ap;e=a.afc.early
            try:
                ts,cmd=self.commands.get_nowait()
                LOG.info('AFC remote requested: %s',cmd)
                self.message=self.execute(cmd) if time.monotonic()-ts<2 else 'Befehl veraltet, verworfen'
                LOG.info('AFC remote: %s',self.message)
            except queue.Empty:pass
            ship=dict(getattr(a.jn,'ship',{}));elapsed,left,timer=e.timer_snapshot()
            if not hasattr(self,'flight_snapshot') or time.monotonic()-self.flight_snapshot_at>=1:
                self.flight_snapshot=flight_display(a.afc);self.flight_snapshot_at=time.monotonic()
            from EDJournal import get_ship_fullname
            typ=ship.get('type') if ship.get('afc_game_loaded') else None
            self.snapshot={'commander':ship.get('afc_commander') if ship.get('afc_game_loaded') else None,'ship':(get_ship_fullname(typ) or typ) if isinstance(typ,str) else None,'calibration':a.afc.calibration.snapshot(),'lighthouse_test':getattr(getattr(a.afc,'lighthouse_test',None),'snapshot',lambda:{})(),'star_reference':a.afc.star_reference.snapshot(),'star_enabled':a.afc.options.get('star_reference',False),'updated':time.monotonic(),'active':bool(a.fsd_assist_enabled),'idle':self.idle(),'state':str(getattr(a,'ap_state','')) if not self.idle() else 'Idle','system':ship.get('cur_star_system'),'target':ship.get('target'),'route':f'{getattr(a,"jump_cnt",0)}/{getattr(a,"total_jumps",0)}','fuel':ship.get('fuel_percent'),'elapsed':elapsed,'left':left,'timer':timer,'stats':self.flight_snapshot['stats'],'system_time':self.flight_snapshot['system_time'],'fsd':self.flight_snapshot['fsd'],'eta':self.flight_snapshot['eta'],'message':self.message,'speed_demand':a.speed_demand,'capture_method':getattr(getattr(getattr(a,'scr',None),'capture_source',None),'method','MSS')}
        except Exception as exc:
            self.message='Remote Fehler: '+str(exc);LOG.warning('%s',self.message)
        finally:
            if self.http:self.timer=self.root.after(250,self.poll)
    def capture(self, calibration=False):
        # On demand, independent MSS instance, one in-flight capture globally.
        # No focus activation, no inference, no continuous capture worker.
        if not self.image_lock.acquire(False):return None,'Bildaufnahme beschäftigt'
        start=time.monotonic(); lowered=None; attempted=False
        try:
            source=getattr(getattr(self.ap,'scr',None),'capture_source',None)
            mode=getattr(source,'method','MSS')
            profile=(mode,bool(calibration))
            if getattr(self,'image_mode',None)!=profile:self.last_image=None;self.image_at=0.;self.image_mode=profile
            if start-self.image_at<1:return self.last_image,self.image_error
            if start<self.image_slow_until:return None,'Bildaufnahme pausiert (Rechenzeit)'
            self.image_at=start;self.last_image=None; attempted=True
            import win32gui, cv2, numpy as np, mss
            lowered=lower_capture_priority()
            if mode=='WGC':
                im=source.frame(flight=False);h,w=im.shape[:2]
            else:
                hwnd=win32gui.FindWindow(None,'Elite - Dangerous (CLIENT)')
                overlay=getattr(self.ap,'overlay',None)
                excluded=getattr(overlay,'hWindow',None) if getattr(overlay,'afc_capture_excluded',False) else None
                rect,reason=visible_client(win32gui,hwnd,excluded)
                if not rect:self.image_error=reason;return None,reason
                x,y,w,h=rect
                with mss.mss() as cap:
                    bounds=cap.monitors[0]
                    if x<bounds['left'] or y<bounds['top'] or x+w>bounds['left']+bounds['width'] or y+h>bounds['top']+bounds['height']:
                        self.image_error='Spielfenster teilweise außerhalb des Bildschirms';return None,self.image_error
                    im=np.asarray(cap.grab({'left':x,'top':y,'width':w,'height':h}))
                if visible_client(win32gui,hwnd,excluded)[0]!=rect:
                    self.image_error='Spielfenster während der Aufnahme verändert oder verdeckt';return None,self.image_error
            max_w,max_h=(960,540) if calibration else (320,180)
            scale=min(max_w/w,max_h/h,1)
            im=cv2.resize(im,(max(1,round(w*scale)),max(1,round(h*scale))),interpolation=cv2.INTER_AREA)
            ok,jpg=cv2.imencode('.jpg',im[:,:,:3],[cv2.IMWRITE_JPEG_QUALITY,75 if calibration else 48])
            if ok:self.last_image=jpg.tobytes();self.image_error=''
            else:self.image_error='JPEG konnte nicht erstellt werden'
            return self.last_image,self.image_error
        except Exception as exc:
            self.image_error='Spielbild nicht verfügbar: '+str(exc)[:180]
            return None,self.image_error
        finally:
            if lowered:lowered()
            if attempted:
                elapsed=(time.monotonic()-start)*1000
                # Back off automatically if capture+JPEG proves expensive. No change to flight settings.
                if elapsed>150:self.image_slow_until=time.monotonic()+2
                if start-self.image_log_at>=30 or (elapsed>150 and start-self.image_log_at>=5):
                    self.image_log_at=start;LOG.info('AFC remote image: %.1fms; %s',elapsed,'JPEG' if self.last_image else self.image_error)
            self.image_lock.release()


def lower_capture_priority():
    # Win32 thread-local priority, not process-wide. No extra package.
    try:
        import ctypes
        k=ctypes.windll.kernel32
        thread=k.GetCurrentThread;thread.restype=ctypes.c_void_p
        handle=thread(); old=k.GetThreadPriority(ctypes.c_void_p(handle))
        if old!=0x7fffffff and k.SetThreadPriority(ctypes.c_void_p(handle),min(old,-1)):
            return lambda:k.SetThreadPriority(ctypes.c_void_p(handle),old)
    except Exception:pass
    return None


def visible_client(g,hwnd,excluded=None):
    """Desktop capture only when the full client is visible, regardless of focus.
    Conservative Z-order check: never knowingly return another window's contents.
    No PrintWindow or new GPU capture API. A covered/minimized window is unavailable.
    """
    if not hwnd or not g.IsWindow(hwnd) or not g.IsWindowVisible(hwnd):return None,'Elite-Spielfenster nicht verfügbar'
    if g.IsIconic(hwnd):return None,'Elite ist minimiert'
    l,t,r,b=g.GetClientRect(hwnd);x,y=g.ClientToScreen(hwnd,(0,0));w,h=r-l,b-t
    if min(w,h)<100 or w*h>16000000:return None,'Ungültige Spielfenstergröße'
    # GW_HWNDPREV=3 walks toward top of Z-order. Skip only our known capture-excluded overlay.
    other=g.GetWindow(hwnd,3)
    for _ in range(256):
        if not other:return (x,y,w,h),''
        if other!=excluded and g.IsWindowVisible(other) and not g.IsIconic(other):
            bounds=dwm_visible_bounds(g,other)
            if bounds is None:
                other=g.GetWindow(other,3);continue
            a,b,c,d=bounds
            if max(x,a)<min(x+w,c) and max(y,b)<min(y+h,d):
                try:detail=f'{g.GetClassName(other)} hwnd={other}'
                except Exception:detail=f'hwnd={other}'
                LOG.debug('AFC MSS occlusion: %s bounds=%s',detail,bounds)
                return None,'Elite ist verdeckt – '+detail
        other=g.GetWindow(other,3)
    return None,'Sichtbarkeit des Spielfensters nicht eindeutig'


def dwm_visible_bounds(g,hwnd):
    # DWM cloaked windows are not visible even when WS_VISIBLE is set.
    try:
        import ctypes
        from ctypes import wintypes
        dwm=ctypes.windll.dwmapi.DwmGetWindowAttribute
        cloaked=wintypes.DWORD()
        if dwm(wintypes.HWND(hwnd),14,ctypes.byref(cloaked),ctypes.sizeof(cloaked))==0 and cloaked.value:return None
        r=wintypes.RECT()
        if dwm(wintypes.HWND(hwnd),9,ctypes.byref(r),ctypes.sizeof(r))==0:return r.left,r.top,r.right,r.bottom
    except Exception:pass
    return g.GetWindowRect(hwnd)
