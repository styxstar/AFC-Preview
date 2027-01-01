"""Local log management. Rotation is quick; compression is performed off the flight thread."""
import datetime
import json
import logging
from logging.handlers import RotatingFileHandler
import os
from pathlib import Path
import queue
import threading
import uuid
import zipfile

DEFAULTS={'compress':True,'max_mb':25,'retention_days':0}
def read_settings(root):
    try:d=json.loads((root/'configs/afc_logs.json').read_text(encoding='utf-8'))
    except (OSError,ValueError):d={}
    if not isinstance(d,dict):d={}
    return dict(compress=d.get('compress',True) is True,max_mb=d.get('max_mb') if d.get('max_mb') in (0,10,25,50,100) else 25,retention_days=d.get('retention_days') if d.get('retention_days') in (0,7,30,90) else 0)

def stamp():
    return datetime.datetime.now().strftime('%Y-%m-%d_%H-%M-%S')+'_'+uuid.uuid4().hex[:8]

def compress_log(source):
    target=source.with_suffix('.zip')
    if target.exists():raise FileExistsError(target)
    tmp=target.with_name(target.name+'.tmp')
    try:
        with zipfile.ZipFile(tmp,'w',zipfile.ZIP_DEFLATED,compresslevel=3) as z:z.write(source,source.name)
        with zipfile.ZipFile(tmp) as z:
            if z.testzip() is not None or z.getinfo(source.name).file_size!=source.stat().st_size:raise IOError('ZIP verification failed')
        os.replace(tmp,target)
        source.unlink()
        return target
    finally:
        if tmp.exists():tmp.unlink()

class LogManager:
    def __init__(self,root=None):
        self.root=Path(root or Path.cwd()).resolve();self.logs=self.root/'logs';self.archive=self.logs/'archive'
        self.archive.mkdir(parents=True,exist_ok=True)
        self.settings=read_settings(self.root);self.jobs=queue.Queue();self.error='';self.busy=False
        self.active=self.logs/'autopilot.log'
        # Old sessions are moved without overwriting any existing archive.
        old=[self.active,self.root/'autopilot.log']+list(self.root.glob('autopilot *.log'))+list(self.logs.glob('autopilot_*.log'))
        for p in old:
            if p.is_file():
                try:self.move(p)
                except OSError as exc:
                    self.error=str(exc)
                    if p==self.active:self.active=self.logs/('autopilot_'+stamp()+'.log')
        self.worker=threading.Thread(target=self.run,daemon=True,name='AFC-log-archive');self.worker.start()
        self.jobs.put('scan')
    def move(self,p):
        original=datetime.datetime.fromtimestamp(p.stat().st_mtime).strftime('%Y-%m-%d_%H-%M-%S')
        dest=self.archive/('autopilot_'+original+'_'+uuid.uuid4().hex[:8]+'.log')
        p.replace(dest)
        self.jobs.put('scan')
        return dest
    def run(self):
        while True:
            task=self.jobs.get();self.busy=True
            try:
                if task=='scan':
                    if self.settings['compress']:
                        for p in list(self.archive.glob('autopilot_*.log')):
                            try:compress_log(p)
                            except OSError as exc:self.error=str(exc)
                    # Retention is explicitly opt-in; never delete uncompressed logs.
                    days=self.settings['retention_days']
                    if days:
                        import time
                        for p in self.archive.glob('autopilot_*.zip'):
                            if time.time()-p.stat().st_mtime>days*86400:p.unlink()
                else:task()
            except Exception as exc:self.error=str(exc)
            finally:self.busy=False;self.jobs.task_done()
    def configure(self,compress,max_mb,retention_days):
        if max_mb not in (0,10,25,50,100) or retention_days not in (0,7,30,90):raise ValueError('Invalid log settings')
        data=dict(compress=bool(compress),max_mb=max_mb,retention_days=retention_days)
        p=self.root/'configs/afc_logs.json';p.parent.mkdir(exist_ok=True)
        tmp=p.with_suffix('.tmp');tmp.write_text(json.dumps(data),encoding='utf-8');os.replace(tmp,p)
        self.settings=data
        self.handler.acquire()
        try:self.handler.maxBytes=max_mb*1024*1024
        finally:self.handler.release()
        self.jobs.put('scan')
    def export(self,destination,journal_path,done):
        # Explicit local export only; never include credentials, bindings, or arbitrary configs.
        def task():
            target=Path(destination)
            tmp=target.with_name(target.name+'.tmp')
            try:
                if target.exists():raise FileExistsError('Choose a new filename')
                files=[self.active,self.root/'afc_threads.log',self.root/'afc_console.log']
                files+= [self.root/'configs'/n for n in ('afc_learning.json','afc_vision.json','afc_performance.json','afc_flight_stats.json','afc_options.json','afc_samples.jsonl','afc_star_samples.jsonl')]
                if journal_path:files.append(Path(journal_path).parent/'NavRoute.json')
                recent=sorted(self.archive.glob('autopilot_*'),key=lambda p:p.stat().st_mtime,reverse=True)
                files+= [p for p in recent if p.suffix in ('.zip','.log')][:5]
                with zipfile.ZipFile(tmp,'w',zipfile.ZIP_DEFLATED,compresslevel=3) as z:
                    for p in files:
                        if not p.is_file():continue
                        if p==self.active:
                            # A bounded snapshot of the current log, no long compression under handler lock.
                            self.handler.acquire()
                            try:
                                if self.handler.stream:self.handler.stream.flush()
                                with p.open('rb') as f:data=f.read()
                            finally:self.handler.release()
                            z.writestr('logs/'+p.name,data)
                        else:
                            try:z.write(p,str(p.relative_to(self.root)).replace(os.sep,'/'))
                            except ValueError:z.write(p,'route/'+p.name)
                    z.writestr('NOTICE.txt','Local diagnostics. May contain commander names, local paths and flight history. Review before sharing.')
                with zipfile.ZipFile(tmp) as z:
                    if z.testzip() is not None:raise IOError('Export verification failed')
                os.replace(tmp,target);done.put('Export completed: '+str(target))
            except Exception as exc:done.put('Export failed: '+str(exc))
            finally:
                if tmp.exists():tmp.unlink()
        self.jobs.put(task)

class ArchiveHandler(RotatingFileHandler):
    def __init__(self,manager):
        self.manager=manager
        super().__init__(manager.active,maxBytes=manager.settings['max_mb']*1024*1024,backupCount=1,encoding='utf-8')
    def doRollover(self):
        if self.stream:self.stream.close();self.stream=None
        try:self.manager.move(Path(self.baseFilename))
        except OSError as exc:self.manager.error=str(exc)
        if not self.delay:self.stream=self._open()
