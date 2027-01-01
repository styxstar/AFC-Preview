"""Private-network browser projection of the actual Tk widget tree.
Only live, published widget identities and bounded UI operations are accepted.
No HTTP thread calls Tk, no desktop capture, no arbitrary Tcl evaluation.
"""
import contextlib
import json
import logging
import math
import queue
import secrets
import time
import threading
import tkinter as tk
from tkinter import ttk
import _tkinter
from tkinter import ttk, messagebox, filedialog, simpledialog
import webbrowser
import sys
from pathlib import Path

LOG=logging.getLogger(__name__)
BUTTONS={'TButton','Button','TCheckbutton','Checkbutton','TRadiobutton','Radiobutton'}
ENTRIES={'TEntry','Entry','TSpinbox','Spinbox','TCombobox'}
CONTAINERS={'TFrame','Frame','TLabelframe','Labelframe','Toplevel','Tk'}
MODES={'FSD Route Assist','Supercruise Assist','Waypoint Assist','Robigo Assist','AFK Combat Assist','DSS Assist','Single Waypoint Assist'}
STOP_LABELS={'Abort','Stop','Stop all','Stop All','Stop all assists','Stop All Assists','Stop test','Stop test'}
SAFE_BUSY={'Live Vision','FSD Control','Show diagnostics','Hide diagnostics','Show adaptive steering curves','Hide adaptive steering curves','Online HELP','Save Lighthouse diagnostic images'}
MAX_WIDGETS=1800

def opt(w,k,default=''):
    try:return w.cget(k)
    except (tk.TclError,AttributeError):return default

def string(v):
    return str(v)[:16000]

def layout(w):
    try:
        m=w.winfo_manager()
        d=w.grid_info() if m=='grid' else w.pack_info() if m=='pack' else w.place_info() if m=='place' else {}
        return {'manager':m,**{k:string(v) for k,v in d.items() if k!='in'}}
    except tk.TclError:return {}

def font_style(w,value=None):
    try:
        font=value or opt(w,'font')
        if not font and w.winfo_class().startswith('T'):
            font=ttk.Style(w).lookup(opt(w,'style') or w.winfo_class(),'font')
        a=dict(zip(*[iter(w.tk.splitlist(w.tk.call('font','actual',font or 'TkDefaultFont')))]*2));size=int(a['-size'])
        # Native presentation scale is independent of the browser scale.
        if value is None:
            state=getattr(w,"_afc_interface_font_state",None)
            if state and str(font)==state[1]:size=int(state[0]["size"])
            else:
                named=getattr(w._root(),"_afc_interface_named_fonts",{})
                if str(font or "TkDefaultFont") in named:size=int(named[str(font or "TkDefaultFont")]["size"])
        return {'family':str(a['-family']),'size':abs(size),'unit':'px' if size<0 else 'pt','weight':str(a['-weight']),'slant':str(a['-slant'])}
    except (tk.TclError,TypeError,ValueError,KeyError,AttributeError):return {}
def grid_tracks(w):
    try:
        cols,rows=w.grid_size()
        if not cols:return []
        return [dict(weight=int(w.grid_columnconfigure(i,'weight')),minimum=int(w.grid_columnconfigure(i,'minsize')),uniform=str(w.grid_columnconfigure(i,'uniform') or '')) for i in range(cols)]
    except (tk.TclError,TypeError,ValueError,AttributeError):return []
def disabled(w):
    try:return w.instate(['disabled'])
    except AttributeError:return str(opt(w,'state'))=='disabled'

def text_of(w):
    name=opt(w,'textvariable')
    if name:
        try:return string(w.getvar(name))
        except tk.TclError:pass
    return string(opt(w,'text'))

def checked(w):
    try:
        if hasattr(w,'instate'):return w.instate(['selected'])
        return str(w.getvar(opt(w,'variable')))==str(opt(w,'onvalue',opt(w,'value',1)))
    except tk.TclError:return False

def safe_number(v,lo,hi):
    if type(v) not in (int,float) or not math.isfinite(v) or not lo<=v<=hi:raise ValueError('Invalid number')
    return v

def curve_value(rows):
    if not isinstance(rows,list) or not 2<=len(rows)<=100:raise ValueError('2–100 curve points required')
    out={}
    for row in rows:
        if not isinstance(row,list) or len(row)!=2:raise ValueError('Invalid point')
        x,y=row
        x=round(safe_number(x,.01,180),2);y=round(safe_number(y,.01,360),2)
        if str(x) in out:raise ValueError('Duplicate angle')
        out[str(x)]=y
    return dict(sorted(out.items(),key=lambda pair:float(pair[0])))

def json_value(value):
    """Detach Tcl values on the Tk thread, retaining JSON numeric/boolean types."""
    if value is None or isinstance(value,(str,bool,int)):return value
    if isinstance(value,float):return value if math.isfinite(value) else None
    if isinstance(value,_tkinter.Tcl_Obj):return str(value)
    if isinstance(value,dict):return {str(k):json_value(v) for k,v in value.items()}
    if isinstance(value,(list,tuple)):return [json_value(v) for v in value]
    raise TypeError("Unsupported web snapshot type: "+type(value).__name__)

def without_images(value):
    if isinstance(value,dict):return {k:without_images(v) for k,v in value.items() if k not in ('image','web_previews')}
    if isinstance(value,list):return [without_images(v) for v in value if not isinstance(v,dict) or v.get('type')!='image']
    return value

def encode_live_frames(view,now=None):
    """Browser-only image path from the latest recognition frames, not Tk photo widgets."""
    import base64
    import cv2
    now=time.monotonic() if now is None else now
    frames=dict(getattr(view,'web_frames',getattr(view,'frames',{})))
    afc=getattr(view,'afc',None)
    percent=afc.options.get('preview_percent',50) if afc else 50
    if afc and getattr(afc,'early',None):
        warning=afc.early.warn_frame
        if warning:
            ts,im,box,score=warning
            if now-ts<4:frames['FSD warning']=(ts,im,(('warning',score,box),) if box else ())
    result=[]
    for kind,(ts,image,boxes) in frames.items():
        if image is None or not image.size:continue
        h,w=image.shape[:2];scale=min(percent/100.,640/w,360/h)
        out=cv2.resize(image,(max(1,round(w*scale)),max(1,round(h*scale))),interpolation=cv2.INTER_AREA)
        if out.ndim==2:out=cv2.cvtColor(out,cv2.COLOR_GRAY2BGR)
        elif out.shape[2]==4:out=cv2.cvtColor(out,cv2.COLOR_BGRA2BGR)
        for name,confidence,rect in boxes:
            if rect is None:continue
            l,t,r,b=rect
            color=(67,156,255) if name in ('target-occluded','navpoint-behind') else (107,225,255) if name=='navpoint' else (155,235,71)
            x,y=int(l*scale),int(t*scale)
            cv2.rectangle(out,(x,y),(int(r*scale),int(b*scale)),color,1)
            cv2.putText(out,'%s %.0f%%'%(name,confidence*100),(max(0,x),max(10,y-3)),cv2.FONT_HERSHEY_SIMPLEX,.35,color,1,cv2.LINE_AA)
        ok,jpg=cv2.imencode('.jpg',out,[cv2.IMWRITE_JPEG_QUALITY,82])
        if not ok or jpg.nbytes>262500:continue
        result.append({'kind':kind,'age':round(max(0,now-ts),1),'width':out.shape[1],'height':out.shape[0],'image':base64.b64encode(jpg.tobytes()).decode('ascii')})
    return result

class Mirror:
    def __init__(self,remote):
        self.remote=remote;self.gui=remote.gui;self.root=remote.root
        self.epoch=secrets.token_hex(8);self.registry={};self.jobs=queue.Queue(4)
        self.timer=None;self.busy=False;self.lease=0.;self.cached={};self.cached_plain={}
        self.dialog=None;self.dialog_reply=None;self.dialog_lock=threading.Lock()
        self.last_result={};self.web_windows=set();self.images=False;self.image_lease=0.;self.restart_pending=False
        self.last_build=0.;self.serial=0;self.last_error='';self.internal=False
    def start(self):
        if self.timer is None:self.timer=self.root.after(200,self.tick)
    def stop(self):
        if self.timer is not None:
            try:self.root.after_cancel(self.timer)
            except tk.TclError:pass
        self.timer=None;self.lease=0.;self.images=False;self.image_lease=0.;self.cached={};self.cached_plain={};self.registry={}
        self.jobs=queue.Queue(4)
        with self.dialog_lock:self.dialog_reply={'cancel':True}
    def active(self):
        return time.monotonic()<self.lease
    def state(self,images=False):
        self.lease=time.monotonic()+5.
        # An image-off poll from another tab must not suppress a subscribed tab.
        now=time.monotonic()
        if images:
            if not self.images:self.last_build=0.
            self.images=True;self.image_lease=now+4.
        elif now>=self.image_lease:
            if self.images:self.last_build=0.
            self.images=False
        # Published immutable snapshot. HTTP threads never touch Tk.
        with self.dialog_lock:d=self.dialog
        return {'epoch':self.epoch,'ready':bool(self.cached),'ui':self.cached if images else self.cached_plain,
                'dialog':d,'busy':self.busy,'result':self.last_result,
                'restarting':self.restart_pending,'error':self.last_error}
    def previews(self):
        # HTTP worker: never access Tk; independent of widget snapshot and visibility.
        self.state(True)
        view=getattr(self.gui,'live_vision',None)
        if view is None:return {'frames':[],'reason':'Recognition viewer unavailable'}
        try:
            frames=encode_live_frames(view)
            return {'frames':frames,'reason':'Waiting for recognition frames' if not frames else '',
                    'lighthouse':bool(getattr(getattr(view.afc,'early',None),'lighthouse_active',False))}
        except Exception as exc:
            LOG.warning('Web preview encoding: %s',exc)
            return {'frames':[],'reason':'Preview encode error: '+str(exc)[:160]}

    def submit(self,p):
        if not isinstance(p,dict) or p.get('epoch')!=self.epoch:raise ValueError('Reload after application restart')
        if p.get('action')=='dialog':
            with self.dialog_lock:
                if not self.dialog or p.get('id')!=self.dialog['id'] or self.dialog_reply is not None:raise ValueError('Dialog expired')
                self.dialog_reply=dict(p)
            return
        if self.busy or self.restart_pending:raise ValueError('Wait for the current action or dialog')
        self.jobs.put_nowait((time.monotonic(),dict(p)))
    def widget_id(self,w):
        # Identity includes generation, not just a reusable Tcl path.
        if not hasattr(w,'_afc_web_id'):w._afc_web_id=self.epoch+':'+secrets.token_hex(8)
        ident=w._afc_web_id
        self.registry[ident]=w
        return ident
    def children(self,w):
        # Geometry-manager order matters. Canvas windows are ordinary frames.
        all_children=w.winfo_children()
        try:
            pack=list(w.pack_slaves())
            grid=sorted(w.grid_slaves(),key=lambda x:(int(x.grid_info().get('row',0)),int(x.grid_info().get('column',0))))
        except tk.TclError:pack=[];grid=[]
        result=[]
        for c in pack+grid+all_children:
            if c in result or isinstance(c,tk.Toplevel) or getattr(c,'_afc_web_hidden',False):continue
            if c.winfo_manager() not in ('pack','grid','place','canvas'):continue
            result.append(c)
        return result
    def canvas(self,w):
        out=[]
        for i in w.find_all()[:500]:
            kind=w.type(i)
            if kind not in ('line','rectangle','oval','text','polygon','image'):continue
            item={'type':kind,'coords':w.coords(i)}
            detail=getattr(w,'_afc_item_details',{}).get(i)
            if detail:item['detail']=str(detail)[:512]
            for k in ('fill','outline','width','text','anchor','dash'):
                try:item[k]=string(w.itemcget(i,k))
                except tk.TclError:pass
            if kind=='text':item['font']=font_style(w,w.itemcget(i,'font'))
            if kind=='image':
                if not self.images:continue
                try:
                    name=w.itemcget(i,'image')
                    # Tk photo data is already encoded; cap transmission.
                    data=w.tk.call(name,'data','-format','png')
                    if isinstance(data,bytes):
                        import base64
                        data=base64.b64encode(data).decode('ascii')
                    if len(data)>350000:continue
                    item.update(image=string(data) if len(data)<=16000 else data,width=int(w.tk.call('image','width',name)),height=int(w.tk.call('image','height',name)))
                except (tk.TclError,TypeError,ValueError):continue
            out.append(item)
        return out
    def node(self,w):
        if len(self.registry)>=MAX_WIDGETS:return {'kind':'notice','text':'Widget limit reached'}
        kind=w.winfo_class()
        d={'id':self.widget_id(w),'kind':kind,'text':text_of(w),'layout':layout(w),
           'disabled':disabled(w),'width':max(w.winfo_width(),w.winfo_reqwidth()),'height':max(w.winfo_height(),w.winfo_reqheight())}
        if kind in ('Label','TLabel','Button','TButton'):
            d['font']=font_style(w);d['anchor']=string(opt(w,'anchor'));d['justify']=string(opt(w,'justify'))
            if kind=='Button':
                d['relief']=string(opt(w,'relief'));d['highlight']=string(opt(w,'highlightbackground'))
        if kind in CONTAINERS or kind=='Canvas':
            tracks=grid_tracks(w)
            if tracks:d['grid_columns']=tracks
            bg=opt(w,'background')
            if bg:d['background']=string(bg)
            border=opt(w,'highlightthickness',0)
            if str(border).isdigit() and int(border):d['border']=int(border);d['border_color']=string(opt(w,'highlightbackground'))
        if getattr(w,'_afc_web_responsive',False):d['responsive']=True
        if getattr(w,'_afc_web_tooltip',None):d['tooltip']=str(w._afc_web_tooltip)
        if getattr(w,'_afc_web_confirm',False):d['confirm']=True
        if getattr(w,'_afc_web_static_icon',False):
            try:
                import base64
                name=w.tk.splitlist(opt(w,'image'))[0];data=w.tk.call(name,'data','-format','png')
                if isinstance(data,bytes):data=base64.b64encode(data).decode('ascii')
                if len(data)<=35000:d['static_icon']=data
            except (tk.TclError,TypeError,IndexError):pass
        if kind in BUTTONS:
            if kind not in ('TButton','Button'):d['checked']=checked(w)
            if kind=='Button' and d['text'] in ('Calibrate Pitch','Calibrate Yaw','Calibrate Roll'):
                d['background']=string(opt(w,'background'));d['foreground']=string(opt(w,'foreground'))
        elif kind in ENTRIES:
            d['value']=string(w.get());d['readonly']=str(opt(w,'state'))=='readonly' or (hasattr(w,'instate') and w.instate(['readonly']))
            if kind=='TCombobox':d['values']=[string(v) for v in w.tk.splitlist(w.cget('values'))]
            if kind in ('TSpinbox','Spinbox'):
                d.update(min=string(opt(w,'from')),max=string(opt(w,'to')),step=string(opt(w,'increment')))
        elif kind in ('Scale','TScale','TProgressbar'):
            d.update(value=float(w.get()) if hasattr(w,'get') else float(opt(w,'value',0)),
                     min=float(opt(w,'from',0)),max=float(opt(w,'to',opt(w,'maximum',100))),step=float(opt(w,'resolution',0.01) or .01))
        elif kind=='Text':
            d.update(value=string(w.get('1.0','end-1c')),rows=int(opt(w,'height',5)))
            if getattr(w,'_afc_web_log',False):
                from AFC2NativeUI import log_category,LOG_COLORS
                d['log_order']=w._afc_web_log();d['value']=w.get('1.0','end-1c')[:30000]
                d['log_auto']=getattr(w,'_afc_web_log_auto',lambda:True)()
                d['log_lines']=[{'text':line,'color':LOG_COLORS[log_category(line)]} for line in d['value'].splitlines()]
        elif kind=='Listbox':
            start=max(0,w.size()-300)
            d.update(values=[string(v) for v in w.get(start,'end')],selected=list(w.curselection()),offset=start)
            if getattr(w,'_afc_flight_log',False) or text_of(w.master)=="LOG":d['flight_log']=True
        elif kind=='Treeview':
            cols=[str(v) for v in w['columns']];rows=[]
            def visit(parent,depth=0):
                for row in w.get_children(parent):
                    if len(rows)>=1000:return
                    v=w.item(row)
                    rows.append({'id':row,'values':[string(x) for x in v['values']],'text':string(v['text']),'depth':depth,'open':bool(v['open']),'has_children':bool(w.get_children(row))})
                    if v['open']:visit(row,depth+1)
            visit('')
            d.update(columns=cols,editable=self.editable_columns(w),headers=[string(w.heading(c,'text')) for c in cols],rows=rows,selected=list(w.selection()),show=[str(v) for v in w.tk.splitlist(w['show'])])
        elif kind=='TNotebook':
            d['tabs']=[{'id':self.widget_id(w.nametowidget(t)),'text':string(w.tab(t,'text')),'state':string(w.tab(t,'state'))} for t in w.tabs()]
            selected=w.select();d['selected']=selected and self.widget_id(w.nametowidget(selected))
            if selected:d['children']=[self.node(w.nametowidget(selected))]
        elif kind=='Canvas':
            if hasattr(w,'_afc_web_canvas_size'):d['width'],d['height']=w._afc_web_canvas_size
            children=self.children(w)
            if children:d['children']=[self.node(c) for c in children]
            else:d['items']=self.canvas(w)
            d['background']=string(opt(w,'background','#1c1c1c'))
        elif kind in CONTAINERS:
            d['children']=[self.node(c) for c in self.children(w)]
        elif kind in ('TLabel','Label'):
            d['foreground']=string(opt(w,'foreground'));d['background']=string(opt(w,'background'))
            name=opt(w,'image')
            if self.images and name:
                try:
                    import base64
                    name=w.tk.splitlist(name)[0];data=w.tk.call(name,'data','-format','png')
                    if isinstance(data,bytes):data=base64.b64encode(data).decode('ascii')
                    if len(data)<=350000:d['image']=data
                except (tk.TclError,TypeError,IndexError):pass
        elif kind not in ('TSeparator','Separator','TScrollbar','Scrollbar'):
            d['unsupported']=True
        return d
    def windows(self):
        def recurse(w):
            for c in w.winfo_children():
                if isinstance(c,tk.Toplevel):
                    if str(c) in self.web_windows or c.state() not in ('withdrawn','iconic'):yield c
                yield from recurse(c)
        return list(recurse(self.root))
    def snapshot(self):
        self.registry={}
        root=self.node(self.root)
        windows=[]
        for w in self.windows():
            if not w.winfo_exists():continue
            n=self.node(w);n['title']=w.title()
            view=getattr(self.gui,'live_vision',None)
            if view and getattr(view,'window',None) is w:
                n['web_preview']=True
                n['web_previews']=[]  # separately served by /desktop/previews
            windows.append(n)
        cap=self.remote.ap.scr.capture_source
        return json_value({'main':root,'windows':windows,'idle':self.remote.idle(),
                'title':self.root.title(),'capture':cap.status(),'profile':self.remote.ap.speed_demand,
                'calibration':self.remote.ap.afc.calibration.snapshot()})
    def tick(self):
        self.timer=None
        if not self.remote.http:return
        self.timer=self.root.after(200,self.tick)
        if self.images and time.monotonic()>=self.image_lease:self.images=False;self.last_build=0.
        if self.active() and time.monotonic()-self.last_build>=1.:
            previous_registry=self.registry
            try:
                fresh=self.snapshot()
                plain=without_images(fresh)
                json.dumps(fresh,allow_nan=False)
                self.cached=fresh;self.cached_plain=plain;self.last_error=''
            except Exception as exc:
                self.registry=previous_registry
                error=str(exc)[:200]
                if error!=self.last_error:LOG.exception('Web mirror snapshot')
                self.last_error=error
            self.last_build=time.monotonic()
        if self.busy:return
        try:stamp,p=self.jobs.get_nowait()
        except queue.Empty:return
        self.busy=True
        try:
            if time.monotonic()-stamp>2.:raise ValueError('Request expired')
            with self.bridge():msg=self.execute(p)
            self.last_result={'request':p.get('request'),'message':str(msg or 'OK'),'ok':True}
        except Exception as exc:
            self.last_result={'request':p.get('request'),'message':str(exc)[:500],'ok':False}
            LOG.info('Web mirror action: %s',exc)
        finally:
            self.busy=False;self.last_build=0.
    def ask(self,kind,title,message,**extra):
        # Nested Tk event loop services the existing GUI/stop button while waiting.
        # Never open an OS modal window or pull focus away from Elite.
        ident=secrets.token_hex(12)
        with self.dialog_lock:
            self.dialog_reply=None
            self.dialog={'id':ident,'kind':kind,'title':string(title),'message':string(message),**extra}
        var=tk.BooleanVar(self.root,False);deadline=time.monotonic()+120.
        def check():
            with self.dialog_lock:done=self.dialog_reply is not None
            if done or not self.remote.http or time.monotonic()>deadline or not self.active():var.set(True)
            else:self.root.after(100,check)
        self.root.after(100,check)
        self.root.wait_variable(var)
        with self.dialog_lock:
            result=self.dialog_reply or {'cancel':True}
            self.dialog=None;self.dialog_reply=None
        return result
    @contextlib.contextmanager
    def bridge(self):
        original=[];owner=threading.get_ident()
        def patch(obj,name,fn):
            old=getattr(obj,name,None)
            if old is None:return
            def wrap(*a,**kw):
                if threading.get_ident()!=owner:return old(*a,**kw)
                return fn(old,*a,**kw)
            original.append((obj,name,old));setattr(obj,name,wrap)
        def msg(kind):
            def call(old,title=None,message=None,**kw):
                options={'askyesno':['yes','no'],'askokcancel':['ok','cancel'],'askretrycancel':['retry','cancel'],'askyesnocancel':['yes','no','cancel'],'askquestion':['yes','no']}.get(kind,['ok'])
                r=self.ask('message',title or 'AFC',message or '',options=options)
                v=r.get('value')
                if kind=='askquestion':return 'yes' if v=='yes' else 'no'
                if kind=='askyesnocancel' and v not in ('yes','no'):return None
                if kind.startswith('ask'):return v in ('yes','ok','retry')
                return 'ok'
            return call
        def choose(kind):
            def call(old,**kw):
                r=self.ask('file',kw.get('title',kind), 'Path on the computer running AFC (not this browser).',
                           initial=str(Path(kw.get('initialdir') or Path.cwd())/(kw.get('initialfile') or '')),operation=kind)
                if r.get('cancel'):return () if kind=='askopenfilenames' else ''
                value=r.get('value')
                if not isinstance(value,str) or not value or len(value)>2048 or '\0' in value:return ''
                p=Path(value).expanduser()
                if kind=='askdirectory' and not p.is_dir():raise ValueError('Directory does not exist on AFC host')
                if kind in ('askopenfilename','askopenfilenames') and not p.is_file():raise ValueError('File does not exist on AFC host')
                if kind=='asksaveasfilename':
                    if not p.suffix and kw.get('defaultextension'):p=p.with_suffix(kw['defaultextension'])
                    if p.exists() and self.ask('message','Overwrite file?',str(p),options=['yes','no']).get('value')!='yes':return ''
                return (str(p),) if kind=='askopenfilenames' else str(p)
            return call
        def new_window(old,w,*a,**kw):
            old(w,*a,**kw);w.withdraw();self.web_windows.add(str(w))
        def no_focus(old,w,*a,**kw):
            if isinstance(w,tk.Toplevel):self.web_windows.add(str(w))
            return None
        def curve(old,values,title):
            if values is None:return None
            r=self.ask('curve',title,'Edit angle / rate; Apply returns to the original save confirmation.',rows=[[float(k),float(v)] for k,v in sorted(values.items(),key=lambda v:float(v[0]))])
            return None if r.get('cancel') else curve_value(r.get('value'))
        def link(old,url,*a,**kw):
            self.ask('link','Open link',str(url));return True
        try:
            for k in ('showinfo','showwarning','showerror','askyesno','askokcancel','askretrycancel','askyesnocancel','askquestion'):patch(messagebox,k,msg(k))
            for k in ('askopenfilename','askopenfilenames','asksaveasfilename','askdirectory'):patch(filedialog,k,choose(k))
            for k in ('open','open_new','open_new_tab'):patch(webbrowser,k,link)
            module=sys.modules.get(type(self.gui).__module__)
            if module:patch(module,'line_editor',curve)
            patch(tk.Toplevel,'__init__',new_window)
            for k in ('lift','tkraise','deiconify','focus_force','grab_set'):patch(tk.Toplevel,k,no_focus)
            yield
        finally:
            for obj,name,old in reversed(original):setattr(obj,name,old)
    def editable_columns(self,w):
        e=getattr(self.gui,'waypoint_editor_tab',None)
        if e:
            if w is getattr(e,'waypoints_tree',None):return [0,1,2,3,4]
            if w in [getattr(e,k,None) for k in ('buy_commodities_list','sell_commodities_list','gbl_buy_commodities_list')]:return [0,1,2]
        e=getattr(self.gui,'colonize_tab',None)
        if e and w is getattr(e,'waypoints_tree',None):return [0]
        return []
    def cell(self,w,row,col):
        if col not in self.editable_columns(w):raise ValueError('Read-only cell')
        # Same model variables and refresh functions as the native editors.
        index=w.index(row);old=w.item(row,'values')[col]
        e=getattr(self.gui,'waypoint_editor_tab',None)
        if e and w is e.waypoints_tree:
            wp=e.waypoints.waypoints[index]
            if col in (2,3):
                var=wp.skip if col==2 else wp.completed
                var.set(not var.get())
            else:
                r=self.ask('file','Edit waypoint','Enter the new cell value.',initial=str(old),operation='text')
                if r.get('cancel'):return
                val=r.get('value')
                if not isinstance(val,str) or len(val)>1024:raise ValueError('Invalid value')
                {0:wp.system_name,1:wp.station_name,4:wp.comment}[col].set(val)
            e.update_waypoints_list();return
        if e and w in [getattr(e,k,None) for k in ('buy_commodities_list','sell_commodities_list','gbl_buy_commodities_list')]:
            wp=e.get_gbl_shoppinglist_waypoint() if w is e.gbl_buy_commodities_list else e.get_selected_waypoint()
            if wp is None:raise ValueError('Select a waypoint first')
            values=wp.sell_commodities if w is e.sell_commodities_list else wp.buy_commodities
            item=values[index]
            r=self.ask('file','Edit commodity','Enter the new cell value.',initial=str(old) if col!=2 else '0',operation='text')
            if r.get('cancel'):return
            val=r.get('value')
            if not isinstance(val,str) or len(val)>1024:raise ValueError('Invalid value')
            if col==0:item.name.set(val)
            else:item.quantity.set(int(val)+(item.quantity.get() if col==2 else 0))
            e.update_commodity_list(values,w);return
        e=getattr(self.gui,'colonize_tab',None)
        if e and w is e.waypoints_tree:
            wp=e.tk_const_sites.sites[index];wp.include.set(not wp.include.get())
            e.const_sites[str(wp.market_id.get())]['Include']=wp.include.get();e.update_ui();return
        raise ValueError('Unknown table')
    def remote_command(self,command):
        self.internal=True
        try:return self.remote.execute(command)
        finally:self.internal=False
    def execute(self,p):
        action=p.get('action')
        if action=='restart':
            if p.get('confirm') is not True:raise ValueError('Explicit restart confirmation required')
            if self.gui.web_update_status()['busy']:raise ValueError('Update in progress')
            if not self.remote.idle():
                self.gui.stop_all_assists()
                raise ValueError('Stop requested. Wait until all assists have stopped, then restart.')
            self.restart_pending=True
            self.root.after(500,self.gui.restart_program,True)
            return 'Application restarting'
        if action=='capture':
            if not self.remote.idle():raise ValueError('Stop all assists first')
            method=p.get('value')
            if method not in ('MSS','WGC'):raise ValueError('Unknown capture method')
            self.remote.ap.scr.capture_source.select(method)
            v=self.gui.live_vision
            if hasattr(v,'capture_var'):
                from EDAPCapture import LABELS
                v.capture_var.set(LABELS[method]);v.update_capture()
            return 'Capture: '+method
        ident=p.get('id')
        w=self.registry.get(ident)
        if w is None or not w.winfo_exists():raise ValueError('Control changed; refresh')
        kind=w.winfo_class();label=text_of(w)
        if disabled(w):raise ValueError('Control disabled')
        idle=self.remote.idle()
        if action=='tab' and kind=='TNotebook':
            tab=self.registry.get(p.get('value'))
            if tab is None or str(tab) not in w.tabs() or w.tab(tab,'state')=='disabled':raise ValueError('Unknown tab')
            w.select(tab);return
        if action=='close' and isinstance(w,tk.Toplevel):
            # Use the registered native close callback, never a caller-supplied Tcl command.
            cmd=w.protocol('WM_DELETE_WINDOW')
            if cmd:w.tk.call(cmd)
            else:w.destroy()
            self.web_windows.discard(str(w));return
        if action=='invoke' and kind in BUTTONS:
            if label in ('Check for updates','Install update','Restore previous version'):
                operation={'Check for updates':'check','Install update':'install','Restore previous version':'rollback'}[label]
                if not idle:raise ValueError('Stop all assists first')
                if operation!='check' and p.get('confirm') is not True:raise ValueError('Confirm update or rollback in the browser')
                return self.gui.web_update_action(operation,p.get('confirm') is True)
            if label=='Restart':return self.execute({'action':'restart','confirm':p.get('confirm')})
            if label=='Exit':
                if self.ask('message','Exit AFC?','The browser will disconnect. Start AFC locally to reconnect.',options=['yes','no']).get('value')!='yes':return
                if not idle or self.gui.web_update_status()['busy']:raise ValueError('Stop assists / update first')
                self.root.after(500,self.gui.close_window);return
            if label=='Open Log File':
                from EDlogger import log_manager
                with Path(log_manager.active).open('rb') as f:
                    f.seek(0,2);f.seek(max(0,f.tell()-12000));log=f.read().decode('utf-8','replace')
                self.ask('message','Active log (last 12 kB)',log,options=['ok']);return
            if label=='Apply' and isinstance(w.winfo_toplevel(),tk.Toplevel) and 'Remote / Web' in w.winfo_toplevel().title():
                if self.ask('message','Web settings','Changing the port or disabling Web can disconnect this browser. Continue?',options=['yes','no']).get('value')!='yes':return
            if label in MODES and not checked(w) and label=='FSD Route Assist':
                return self.remote_command('start')
            if label in MODES and checked(w):w.invoke();return
            if not idle and label not in STOP_LABELS|SAFE_BUSY:raise ValueError('Stop assists before modifying settings')
            if label in ('0% Throttle','50% Throttle','100% Throttle'):
                result=self.remote_command({'0% Throttle':'zero','50% Throttle':'half','100% Throttle':'full'}[label])
                if hasattr(self.gui,'throttle_var'):self.gui.throttle_var.set(self.remote.ap.speed_demand or '')
                return result
            if label=='Align to Target':
                import win32gui
                hwnd=win32gui.FindWindow(None,'Elite - Dangerous (CLIENT)')
                if not hwnd or win32gui.GetForegroundWindow()!=hwnd:raise ValueError('Elite must be foreground')
                # The legacy test is blocking and lacks a browser abort path.
                raise ValueError('Legacy blocking alignment test remains desktop-only; use the supervised calibration or manual controls')
            w.invoke();return
        if not idle:raise ValueError('Stop assists before modifying settings')
        if action=='set' and kind in ENTRIES:
            v=p.get('value')
            if not isinstance(v,str) or len(v)>4096 or '\0' in v:raise ValueError('Invalid entry')
            if kind=='TCombobox':
                if str(opt(w,'state'))=='readonly' and v not in [str(x) for x in w.tk.splitlist(w['values'])]:raise ValueError('Unknown option')
                w.set(v);w.event_generate('<<ComboboxSelected>>',when='now')
            else:
                if str(opt(w,'state'))=='readonly':raise ValueError('Read-only entry')
                if kind in ('TSpinbox','Spinbox'):
                    n=float(v)
                    if not math.isfinite(n) or not min(float(w['from']),float(w['to']))<=n<=max(float(w['from']),float(w['to'])):raise ValueError('Invalid spinbox value')
                w.delete(0,'end');w.insert(0,v)
                if kind in ('TSpinbox','Spinbox'):
                    cmd=opt(w,'command')
                    if cmd:w.tk.call(cmd)
                w.event_generate('<FocusOut>',when='now')
                if w.winfo_exists():w.event_generate('<Return>',when='now')
            return
        if action=='set' and kind in ('Scale','TScale'):
            w.set(safe_number(p.get('value'),min(float(w['from']),float(w['to'])),max(float(w['from']),float(w['to']))));return
        if action=='set' and kind=='Text':
            v=p.get('value')
            if not isinstance(v,str) or len(v)>16000:raise ValueError('Invalid text')
            w.delete('1.0','end');w.insert('1.0',v);return
        if action=='select' and kind=='Listbox':
            i=int(p.get('value'))
            if not 0<=i<w.size():raise ValueError('Invalid list item')
            w.selection_clear(0,'end');w.selection_set(i);w.event_generate('<<ListboxSelect>>',when='now');return
        if action in ('select','cell','expand') and kind=='Treeview':
            row=p.get('value')
            if not isinstance(row,str) or not w.exists(row):raise ValueError('Row changed')
            if action=='expand':w.item(row,open=not w.item(row,'open'));return
            w.selection_set(row);w.focus(row);w.event_generate('<<TreeviewSelect>>',when='now')
            if action=='cell':
                col=p.get('column')
                if type(col) is not int or not 0<=col<len(w['columns']):raise ValueError('Invalid column')
                self.cell(w,row,col)
            return
        raise ValueError('Unsupported control action')
