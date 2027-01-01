"""Read-only Lighthouse target recognition laboratory. No steering or FSD access."""
import cv2
import numpy as np
import time, json, threading, queue, logging
from pathlib import Path

LOG=logging.getLogger(__name__)
METHODS=('Original gray','Background subtraction','Local contrast','DoG','HUD warm color','Edges')
SCALES=(.65,.85,1.,1.15,1.4)
LIMIT=256*1024*1024
MAX_SESSIONS=200
MAX_PIXELS=4_000_000

def bgr_image(im):
    if im is None or im.ndim not in (2,3) or im.size==0:raise ValueError('Empty image')
    if im.shape[0]*im.shape[1]>MAX_PIXELS:raise ValueError('Image too large (max 4 megapixels)')
    if im.ndim==2:return cv2.cvtColor(im,cv2.COLOR_GRAY2BGR)
    if im.shape[2] not in (3,4):raise ValueError('Expected BGR/BGRA image')
    return np.ascontiguousarray(im[:,:,:3])

def stretch(im):
    a=np.asarray(im,dtype=np.float32)
    lo,hi=np.percentile(a,[2,99.5])
    if hi-lo<1e-5:
        lo,hi=float(a.min()),float(a.max())
    if hi-lo<1e-5:return np.zeros(a.shape,np.uint8)
    return np.clip((a-lo)*255/(hi-lo),0,255).astype(np.uint8)

def filter_variants(im):
    """Fixed deterministic views of one immutable original, not new image data."""
    im=bgr_image(im)
    g=cv2.cvtColor(im,cv2.COLOR_BGR2GRAY)
    x=g.astype(np.float32)
    bg=cv2.GaussianBlur(x,(0,0),12)
    residual=np.maximum(x-bg,0)
    # Robust percentile stretch is not recovery of clipped image information.
    local=cv2.createCLAHE(clipLimit=2.5,tileGridSize=(8,8)).apply(g)
    dog=np.maximum(cv2.GaussianBlur(x,(0,0),.8)-cv2.GaussianBlur(x,(0,0),3.2),0)
    b,green,r=cv2.split(im.astype(np.float32))
    warm=np.maximum(np.minimum(r,1.6*green)-b,0)
    edges=cv2.Canny(g,35,100)
    return dict(zip(METHODS,(g,stretch(residual),local,stretch(dog),stretch(warm),edges)))

def templates_for(ap):
    root=Path(__file__).resolve().parent/'templates'
    out={}
    for name,file in [('target','destination.png'),('occluded','target_occluded.png')]:
        im=cv2.imread(str(root/file),cv2.IMREAD_COLOR)
        if im is None:continue
        sx=float(getattr(ap.scr,'scaleX',1.));sy=float(getattr(ap.scr,'scaleY',1.))
        if not .1<=sx<=4 or not .1<=sy<=4:sx=sy=1.
        out[name]=cv2.resize(im,(max(3,round(im.shape[1]*sx)),max(3,round(im.shape[0]*sy))))
    if not out:raise ValueError('No target templates available')
    return out

def overlap(a,b):
    x,y,w,h=a;x2,y2,w2,h2=b
    i=max(0,min(x+w,x2+w2)-max(x,x2))*max(0,min(y+h,y2+h2)-max(y,y2))
    return i/max(1,min(w*h,w2*h2))

def match_candidates(views,templates,scales=SCALES,per_method=5):
    """Multiple hypotheses per method; normalized correlation is not probability."""
    found={m:[] for m in METHODS}
    for kind,template in templates.items():
        template=bgr_image(template)
        for scale in scales:
            h,w=template.shape[:2];w,h=max(3,round(w*scale)),max(3,round(h*scale))
            if w<7 or h<7:continue
            t=cv2.resize(template,(w,h),interpolation=cv2.INTER_AREA if scale<1 else cv2.INTER_LINEAR)
            tv=filter_variants(t)
            for method,image in views.items():
                sample=tv[method]
                if image.shape[0]<h or image.shape[1]<w or float(sample.std())<2 or float(image.std())<1:continue
                match=cv2.matchTemplate(image,sample,cv2.TM_CCOEFF_NORMED)
                match=np.nan_to_num(match,nan=-1.,posinf=-1.,neginf=-1.)
                for _ in range(3):
                    _,score,_,(x,y)=cv2.minMaxLoc(match)
                    if score<.35:break
                    found[method].append(dict(method=method,kind=kind,scale=scale,score=round(float(score),4),box=[x,y,w,h],center=[x+w/2,y+h/2]))
                    match[max(0,y-h//2):min(match.shape[0],y+h//2+1),max(0,x-w//2):min(match.shape[1],x+w//2+1)]=-1.
    for method,items in found.items():
        keep=[]
        for c in sorted(items,key=lambda v:v['score'],reverse=True):
            if all(overlap(c['box'],k['box'])<.55 for k in keep):keep.append(c)
            if len(keep)>=per_method:break
        found[method]=keep
    return found

def combine(found):
    """Group spatially consistent hypotheses, count unique methods only."""
    groups=[]
    for c in sorted([c for rows in found.values() for c in rows],key=lambda v:v['score'],reverse=True):
        if c['score']<.45:continue
        g=next((g for g in groups if overlap(c['box'],g['box'])>=.55 and c['kind']==g['kind']),None)
        if g is None:
            g=dict(box=c['box'],kind=c['kind'],center=c['center'],votes={})
            groups.append(g)
        g['votes'].setdefault(c['method'],c['score'])
    for g in groups:
        g['support']=len(g['votes'])
        g['mean_score']=round(sum(g['votes'].values())/g['support'],4)
        g['rank']=round(g['mean_score']+.12*(g['support']-1),4)
    return sorted(groups,key=lambda g:g['rank'],reverse=True)[:12]

def analyze(im,templates):
    start=time.monotonic();raw=bgr_image(im).copy()
    views=filter_variants(raw)
    found=match_candidates(views,templates);groups=combine(found)
    g=groups[0] if groups else None
    status='No candidate'
    if g:
        status='Unconfirmed candidate'
        if g['support']>=2 and g['mean_score']>=.55:status='Multi-filter candidate (not verified)'
        if len(groups)>1 and groups[1]['rank']>=g['rank']-.08:status='Ambiguous candidates'
    return raw,views,dict(status=status,groups=groups,methods=found,elapsed_ms=round((time.monotonic()-start)*1000),shape=list(raw.shape),clipped_pct=round(float(np.mean(np.max(raw,axis=2)>=254)*100),2),note='Correlations and votes are diagnostic, not probabilities or independent evidence. No steering decision.')

def draw(im,rows):
    out=bgr_image(im).copy()
    for i,c in enumerate(rows[:3]):
        x,y,w,h=c['box'];color=(50,220,110) if i==0 else (0,180,255)
        cv2.rectangle(out,(x,y),(x+w,y+h),color,1)
        label=f"{c['kind']} {c.get('score',c.get('mean_score',0)):.2f}"
        cv2.putText(out,label,(x,max(12,y-4)),cv2.FONT_HERSHEY_SIMPLEX,.35,color,1,cv2.LINE_AA)
    return out

def crop_cone(im,roi):
    h,w=im.shape[:2]
    l,t,r,b=[round(v*s) for v,s in zip(roi,(w,h,w,h))]
    if not (0<=l<r<=w and 0<=t<b<=h):raise ValueError('Invalid cone geometry')
    return im[t:b,l:r].copy()

def capture_cone(ap,region,fresh=False):
    # No focus change, no flight capture/recovery, no input.
    from EDAPLighthouse import ROI
    from EDAPRemote import visible_client
    import win32gui
    source=ap.scr.capture_source
    mode=source.method
    if mode=='WGC':
        if fresh:source.mark_motion()
        im=source.frame(flight=fresh)
    else:
        import mss
        hwnd=win32gui.FindWindow(None,'Elite - Dangerous (CLIENT)')
        overlay=getattr(ap,'overlay',None)
        excluded=getattr(overlay,'hWindow',None) if getattr(overlay,'afc_capture_excluded',False) else None
        rect,reason=visible_client(win32gui,hwnd,excluded)
        if not rect:raise RuntimeError(reason)
        x,y,w,h=rect
        with mss.mss() as cap:im=np.asarray(cap.grab(dict(left=x,top=y,width=w,height=h)))
    roi=ROI if region=='Lighthouse cone' else tuple(ap.scrReg.reg_pct['target']['rect'])
    optics = getattr(ap, 'optics', None)
    camera = optics.snapshot(im.shape[1], im.shape[0]) if optics else None
    return crop_cone(im,roi),dict(source=mode,region=region,roi=list(roi),full_size=[im.shape[1],im.shape[0]],optics=camera.metadata() if camera else None)

def write_image(path,im):
    if not cv2.imwrite(str(path),im):raise OSError('Cannot write '+str(path))

def save_result(raw,views,report,meta,root=Path('logs/vision-lab')):
    root=Path(root);root.mkdir(parents=True,exist_ok=True)
    # Never silently delete original observations. Refuse further exports at cap.
    size=sum(p.stat().st_size for p in root.rglob('*') if p.is_file())
    if size>=LIMIT or len([p for p in root.iterdir() if p.is_dir()])>=MAX_SESSIONS:
        raise OSError('Vision lab export limit reached; archive old captures first')
    # Encode first; reject oversized batch before creating a partial export.
    images={'original.png':raw,'candidates.png':draw(raw,report.get('display_groups',report['groups']))}
    for i,(name,im) in enumerate(views.items()):images[f'filter_{i+1:02d}.png']=im
    encoded={}
    for name,im in images.items():
        ok,buf=cv2.imencode('.png',im)
        if not ok:raise OSError('PNG encoding failed')
        encoded[name]=buf.tobytes()
    data=json.dumps(dict(report,metadata=meta,filter_files=dict(zip(views,[f'filter_{i+1:02d}.png' for i in range(len(views))]))),indent=2,allow_nan=False).encode('utf-8')
    if size+sum(map(len,encoded.values()))+len(data)>LIMIT:raise OSError('Vision lab export limit reached')
    folder=root/(time.strftime('%Y%m%d-%H%M%S')+'-%09d'%(time.time_ns()%1_000_000_000))
    folder.mkdir()
    for name,value in encoded.items():(folder/name).write_bytes(value)
    (folder/'analysis.json').write_bytes(data)
    return folder

def open_lab(gui,guided=False):
    import tkinter as tk
    from tkinter import ttk,filedialog
    ap=gui.ed_ap
    test=ap.afc.lighthouse_test
    window_attr='vision_guided_window' if guided else 'vision_lab_window'
    old=getattr(gui,window_attr,None)
    if old is not None and old.winfo_exists():old.deiconify();old.lift();return
    w=tk.Toplevel(gui.root);setattr(gui,window_attr,w)
    w.title('Lighthouse - Guided Search' if guided else 'Lighthouse - Vision Lab');w.geometry('1180x760');w.minsize(650,520)
    # One worker across window closes/reopens; prevent concurrent captures/exports.
    if not hasattr(gui,'vision_lab_lock'):gui.vision_lab_lock=threading.Lock()
    lock=gui.vision_lab_lock;results=queue.Queue();photos={}
    current=None;seen_packet=None
    methods=METHODS+('YOLO',) if guided else METHODS
    toolbar=ttk.Frame(w);toolbar.pack(fill='x',padx=6,pady=5)
    region=tk.StringVar(value='Lighthouse cone')
    if not guided:ttk.Combobox(toolbar,textvariable=region,state='readonly',values=('Lighthouse cone','Calibrated target region'),width=23).pack(side='left',padx=3)
    auto=tk.BooleanVar(value=True)
    if not guided:ttk.Checkbutton(toolbar,text='Save diagnostics',variable=auto).pack(side='right',padx=3)
    else:ttk.Label(toolbar,text='0% throttle | snapshot after each movement | automatic diagnostics').pack(side='left',padx=3)
    status=ttk.Label(w,text='Select target and charge FSD before starting; keep Elite in focus.' if guided else 'Capture or load an original target-region image. No flight control.',wraplength=900);status.pack(fill='x',padx=6)
    notebook=ttk.Notebook(w);notebook.pack(fill='both',expand=True,padx=6,pady=5)
    overview=ttk.Frame(notebook);notebook.add(overview,text='Overview')
    panel={};tiles={}
    # All panels always refer to the SAME captured frame, not successive captures.
    for i,name in enumerate(('Original (unmodified)',)+methods+('Original + candidates',)):
        row,col=divmod(i,3)
        overview.columnconfigure(col,weight=1,uniform='vision_col')
        overview.rowconfigure(row,weight=1,uniform='vision_row')
        tile=ttk.LabelFrame(overview,text=name,padding=3)
        tile.grid(row=row,column=col,sticky='nsew',padx=3,pady=3)
        image=ttk.Label(tile,anchor='center');image.pack(fill='both',expand=True)
        info=ttk.Label(tile,text='Waiting for capture',anchor='center');info.pack(fill='x')
        tiles[name]=(image,info)
    for name in ('Original (unmodified)','Original + candidates')+methods:
        frame=ttk.Frame(notebook);notebook.add(frame,text=name)
        lab=ttk.Label(frame,anchor='center');lab.pack(fill='both',expand=True)
        detail=ttk.Label(frame,text='',wraplength=880);detail.pack(fill='x',padx=6,pady=6)
        panel[name]=(lab,detail)
        tiles[name][0].bind('<Button-1>',lambda e,tab=frame:notebook.select(tab))
    if not guided:ttk.Label(overview,text='Same snapshot in every tile. Click a tile for detail.',anchor='center').grid(row=2,column=2,sticky='nsew',padx=6,pady=6)
    def start(path=None,reuse=False):
        nonlocal current
        if not lock.acquire(False):status.configure(text='Analysis already running');return
        selected=region.get();save=auto.get()
        try:
            templates=templates_for(ap)
            prior=current if reuse else None
        except Exception as exc:
            lock.release();status.configure(text=str(exc));return
        status.configure(text='Analyzing immutable snapshot...')
        def work():
            try:
                if prior is not None:raw,meta=prior
                elif path:
                    raw=cv2.imdecode(np.fromfile(path,dtype=np.uint8),cv2.IMREAD_COLOR)
                    meta=dict(source='file',name=Path(path).name,region='original image as supplied')
                else:raw,meta=capture_cone(ap,selected)
                raw,views,report=analyze(raw,templates)
                folder=None;error=''
                if save:
                    try:folder=save_result(raw,views,report,meta)
                    except OSError as exc:error=str(exc)
                results.put(('ok',raw,views,report,meta,folder,error))
            except Exception as exc:
                LOG.exception('Vision lab analysis');results.put(('error',str(exc)))
            finally:lock.release()
        threading.Thread(target=work,daemon=True,name='AFC Vision Lab').start()
    def load():
        path=filedialog.askopenfilename(parent=w,filetypes=[('Images','*.png *.jpg *.jpeg *.bmp *.webp'),('All files','*.*')])
        if path:start(path)
    if guided:
        ttk.Button(toolbar,text='Start guided search',command=lambda:test.request('guided')).pack(side='right',padx=3)
        ttk.Button(toolbar,text='Stop',command=lambda:test.cancel() if test.mode=='guided' else None).pack(side='right',padx=3)
        def close():
            if test.mode=='guided':test.cancel()
            w.destroy()
        w.protocol('WM_DELETE_WINDOW',close)
    else:
        ttk.Button(toolbar,text='Capture + analyze',command=start).pack(side='left',padx=3)
        ttk.Button(toolbar,text='Load image',command=load).pack(side='left',padx=3)
        ttk.Button(toolbar,text='Analyze again',command=lambda:start(reuse=True) if current is not None else None).pack(side='left',padx=3)
    last=None;render_job=None
    def photo_for(im,max_w,max_h):
        h,wi=im.shape[:2]
        scale=min(1.,max(1,max_w)/wi,max(1,max_h)/h)
        out=cv2.resize(im,(max(1,int(wi*scale)),max(1,int(h*scale))),interpolation=cv2.INTER_AREA)
        rgb=cv2.cvtColor(bgr_image(out),cv2.COLOR_BGR2RGB);h,wi=rgb.shape[:2]
        return tk.PhotoImage(data=(f'P6\n{wi} {h}\n255\n'.encode('ascii')+rgb.tobytes()),format='PPM')
    def describe(rows,short=False):
        if not rows:return 'No candidate'
        r=rows[0]
        if short:return f"{r['kind']} | {r.get('score',r.get('mean_score',0)):.2f}"+(f" | {r['support']} filters" if 'support' in r else '')
        return ' | '.join(f"{r['kind']} ({r['center'][0]:.0f},{r['center'][1]:.0f}) score {r.get('score',r.get('mean_score',0)):.3f}"+(f" / {r['support']} filters" if 'support' in r else '') for r in rows[:3])
    def render():
        nonlocal render_job
        render_job=None
        if last is None or not w.winfo_exists():return
        raw,views,report,marked=last
        rows={'Original (unmodified)':[],'Original + candidates':report.get('display_groups',report['groups']),**report['methods']}
        overview_images={'Original (unmodified)':raw,**views,'Original + candidates':marked['Original + candidates']}
        if notebook.select()==str(overview):
            tile_w=max(110,(notebook.winfo_width()-48)//3)
            tile_h=max(60,(notebook.winfo_height()-144)//3)
            for name,im in overview_images.items():
                label,detail=tiles[name]
                photo=photo_for(im,tile_w,tile_h);photos['tile:'+name]=photo;label.configure(image=photo)
                detail.configure(text='Raw snapshot' if name=='Original (unmodified)' else describe(rows[name],True))
        else:
            for name,(label,detail) in panel.items():
                if notebook.select()!=str(label.master):continue
                photo=photo_for(marked[name],max(240,w.winfo_width()-30),max(140,w.winfo_height()-180))
                photos[name]=photo;label.configure(image=photo)
                detail.configure(text='Unmodified original' if name=='Original (unmodified)' else describe(rows[name]))
    def schedule_render(event=None):
        nonlocal render_job
        if event is not None and event.type==tk.EventType.Configure and event.widget is not w:return
        if render_job is not None:w.after_cancel(render_job)
        render_job=w.after(100,render)
    def poll():
        nonlocal current,last,seen_packet
        if not w.winfo_exists():return
        if guided:
            with test.lock:packet=test.vision_packet;state=test.state
            if packet is not None and packet is not seen_packet:
                seen_packet=packet;results.put(('ok',*packet))
            status.configure(text=state)
        try:
            while True:
                item=results.get_nowait()
                if item[0]=='error':status.configure(text=item[1]);continue
                _,raw,views,report,meta,folder,error=item
                current=(raw,meta)
                marked={'Original (unmodified)':raw,'Original + candidates':draw(raw,report.get('display_groups',report['groups']))}
                marked.update({name:im if name=='YOLO' else draw(im,report['methods'][name]) for name,im in views.items()})
                last=(raw,views,report,marked)
                status.configure(text=f"{report['status']} | {report['elapsed_ms']} ms | bright pixels {report['clipped_pct']}% | "+(str(folder) if folder else error or 'Not saved'))
                schedule_render()
        except queue.Empty:pass
        w.after(150,poll)
    w.bind('<Configure>',schedule_render)
    notebook.bind('<<NotebookTabChanged>>',schedule_render)
    poll()
