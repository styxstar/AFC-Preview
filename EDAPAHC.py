"""Bounded passive HUD sample collection. No flight commands or training."""
import json,queue,threading,time,uuid,logging
from pathlib import Path
import cv2

class ReferenceCollector:
    def __init__(self,root='configs/afc_ahc'):
        self.root=Path(root);self.q=queue.Queue(4);self.stop=threading.Event()
        self.last={};self.buckets={};self.grid=[0]*25;self.count=0;self.bytes=0;self.dropped=0;self.error=''
        self.ready=False;self.worker=threading.Thread(target=self.run,daemon=True,name='AFC-AHC-writer');self.worker.start()
    def snapshot(self):
        return dict(count=self.count,bytes=self.bytes,grid=list(self.grid),dropped=self.dropped,error=self.error)
    @staticmethod
    def cell(kind,image,boxes,meta):
        h,w=image.shape[:2];l,t,r,b=meta['roi']
        name='target' if kind=='target' else 'compass'
        candidates=[v for v in boxes if v[0]==name and v[1]>=.7]
        if not candidates:return -1
        _,_,(x0,y0,x1,y1)=max(candidates,key=lambda v:v[1])
        if not 0<=x0<x1<=w or not 0<=y0<y1<=h:return -1
        x=l+(r-l)*(x0+x1)/(2*w);y=t+(b-t)*(y0+y1)/(2*h)
        return min(4,max(0,int(y*5)))*5+min(4,max(0,int(x*5)))
    def offer(self,kind,image,boxes,meta,limit_mb=128):
        if not self.ready or self.stop.is_set() or image is None or not image.size:return
        now=time.monotonic()
        if now-self.last.get(kind,-1e9)<2:return
        self.last[kind]=now
        cell=self.cell(kind,image,boxes,meta)
        key=(kind,cell,meta.get('ship'),str(meta.get('screen')),meta.get('fov'))
        if self.buckets.get(key,0)>=40 or self.bytes>=limit_mb*1048576:return
        if self.q.full():self.dropped+=1;return
        try:self.q.put_nowait((kind,image.copy(),boxes,dict(meta),cell,key,limit_mb))
        except queue.Full:self.dropped+=1
    def run(self):
        try:
            self.root.mkdir(parents=True,exist_ok=True)
            for path in self.root.glob('ahc-*'):
                if path.is_file():self.bytes+=path.stat().st_size
                if path.suffix=='.json':
                    try:
                        m=json.loads(path.read_text(encoding='utf-8'));cell=m['cell'];key=(m['kind'],cell,m.get('ship'),str(m.get('screen')),m.get('fov'))
                        self.buckets[key]=self.buckets.get(key,0)+1;self.count+=1
                        if m['kind']=='target' and 0<=cell<25:self.grid[cell]+=1
                    except (ValueError,OSError,KeyError,TypeError):pass
            self.ready=True
            while not self.stop.is_set() or not self.q.empty():
                try:kind,image,boxes,meta,cell,key,limit=self.q.get(timeout=.25)
                except queue.Empty:continue
                try:
                    if self.buckets.get(key,0)>=40:continue
                    ok,png=cv2.imencode('.png',image,[cv2.IMWRITE_PNG_COMPRESSION,1])
                    if not ok:continue
                    gray=cv2.cvtColor(image,cv2.COLOR_BGR2GRAY) if image.ndim==3 and image.shape[2]==3 else image
                    meta.update(kind=kind,cell=cell,boxes=boxes,time=time.time(),shape=list(image.shape),brightness=float(gray.mean()),label='unverified')
                    raw=json.dumps(meta,allow_nan=False).encode('utf-8')
                    if self.bytes+len(raw)+png.nbytes>limit*1048576:continue
                    stem='ahc-'+uuid.uuid4().hex;pic=self.root/(stem+'.png');data=self.root/(stem+'.json')
                    try:
                        pic.write_bytes(png.tobytes());data.write_bytes(raw)
                    except OSError:
                        pic.unlink(missing_ok=True);data.unlink(missing_ok=True);raise
                    self.bytes+=len(raw)+png.nbytes;self.buckets[key]=self.buckets.get(key,0)+1
                    if kind=='target' and cell>=0:self.grid[cell]+=1
                    self.count+=1
                    self.error=''
                except Exception as exc:
                    self.error=str(exc)[:160];self.dropped+=1
        except Exception as exc:self.error=str(exc)[:160];logging.getLogger(__name__).warning('AHC collector: %s',exc)
    def close(self):
        self.stop.set();self.worker.join(2)
