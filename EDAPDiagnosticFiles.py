"""Read-only diagnostic downloads, confined to known AFC/Journal files."""
import hashlib
import os
import re
import stat
import tempfile
import zipfile
from pathlib import Path
from datetime import datetime

CONFIG = re.compile(r'(?:afc_(?:options|learning|roll_learning|vision|capture|remote|logs|calibration_candidate|calibration_axes|calibration_previous-\d+|star_samples|samples|flight_stats|stats|performance|star_reference|fault_test|health)|ship_configs|config|screen|regions|templates|waypoints)\.(?:json|jsonl|csv)',re.I)
LOG = re.compile(r'autopilot(?:[ _.-][a-z0-9_. -]+)?\.(?:log|zip)|afc-[a-z0-9_-]+\.log',re.I)
JOURNAL = re.compile(r'Journal\.[0-9T.-]+\.log',re.I)
MAX_ZIP = 512*1024*1024

def safe_file(base,p):
    try:
        base=base.absolute()
        if p.resolve().parent != base.resolve():return False
        for part in (p,base,*base.parents):
            s=part.lstat()
            if part.is_symlink() or getattr(s,'st_file_attributes',0)&getattr(stat,'FILE_ATTRIBUTE_REPARSE_POINT',1024):return False
        return p.is_file()
    except OSError:return False

def catalogue(root,journal=None):
    root=Path(root).absolute()
    groups=[('Update',root/'.afc-updates',re.compile(r'update\.log',re.I)),('Legacy logs',root,re.compile(r'autopilot(?:[ _.-][a-z0-9_. -]+)?\.log|afc[_-](?:threads|console|restart)\.log',re.I)),('Autopilot',root/'logs',LOG),('Archiv',root/'logs'/'archive',LOG),
            ('Konfiguration/Lernen',root/'configs',CONFIG),('Sternreferenz',root/'configs'/'afc_star_reference',re.compile(r'measurements\.json',re.I))]
    groups.append(('AHC references',root/'configs'/'afc_ahc',re.compile(r'ahc-[a-f0-9]{32}[.](?:png|json)',re.I)))
    groups.append(("Star Recovery",root/"logs",re.compile(r"star-recovery\.jsonl",re.I)))
    logs=root/"logs"
    if logs.is_dir():
        for p in sorted(logs.glob("star-drop-*")):
            if re.fullmatch(r"star-drop-[0-9]+-[a-f0-9]{6}",p.name):
                groups.append(("Star Recovery / "+p.name,p,re.compile(r"[0-9]{3,5}(?:-(?:cockpit|compass|target|star))?\.jpg")))
    if journal:groups.append(('Elite Journal',Path(journal).absolute(),JOURNAL))
    rows={}
    for group,base,pattern in groups:
        try: entries=sorted(base.iterdir(),key=lambda p:p.name)
        except OSError:continue
        for p in entries:
            if not pattern.fullmatch(p.name) or not safe_file(base,p):continue
            try:s=p.stat()
            except OSError:continue
            key=hashlib.sha256((group+'/'+p.name).encode()).hexdigest()
            rows[key]=(dict(id=key,group=group,name=p.name,size=s.st_size,modified=datetime.fromtimestamp(s.st_mtime).isoformat(timespec='seconds'),view=p.suffix.lower() not in ('.png','.jpg','.jpeg')),p,base)
    return rows

def learning_catalogue(root,complete=False):
    root=Path(root).absolute()
    groups=[('Star samples',root/'configs',re.compile(r'afc_star_samples\.jsonl|afc_options\.json|afc_capture\.json|afc-alpha3[34]-study\.json',re.I)),
            ('Star references',root/'configs'/'afc_star_reference',re.compile(r'measurements\.json|class-profiles\.json|phase-samples\.jsonl|reference-[0-9]+\.jpg|event-[a-f0-9]{32}(?:-[a-f0-9]{12})?\.(?:jsonl|jpg)',re.I))]
    if complete:groups.extend([('Learning',root/'configs',re.compile(r'afc_(?:learning|roll_learning|samples|vision|calibration_axes|flight_stats|stats)\.(?:json|jsonl)',re.I)),('AHC',root/'configs'/'afc_ahc',re.compile(r'ahc-[a-f0-9]{32}\.(?:png|json)',re.I))])
    result={}
    for group,base,pattern in groups:
        try:entries=list(base.iterdir())
        except OSError:continue
        for p in entries:
            if not pattern.fullmatch(p.name) or not safe_file(base,p):continue
            try:st=p.stat()
            except OSError:continue
            key=hashlib.sha256((group+'/'+p.name).encode()).hexdigest()
            result[key]=(dict(id=key,group=group,name=p.name,size=st.st_size,modified=datetime.fromtimestamp(st.st_mtime).isoformat(timespec='seconds'),view=False),p,base)
    return result

def lookup(root,journal,key):
    row=catalogue(root,journal).get(key)
    if not row or not safe_file(row[2],row[1]):raise FileNotFoundError('Diagnostic file unavailable')
    return row

def bundle(root,journal):
    rows=catalogue(root,journal)
    if sum(row[0]['size'] for row in rows.values())>MAX_ZIP:
        raise ValueError('Diagnosepaket >512 MiB; bitte einzelne Dateien herunterladen.')
    out=tempfile.TemporaryFile()
    try:
        total=0
        with zipfile.ZipFile(out,'w',zipfile.ZIP_DEFLATED,compresslevel=1) as z:
            for meta,p,base in rows.values():
                if not safe_file(base,p):continue
                with p.open('rb') as source,z.open(meta['group'].replace('/','-')+'/'+p.name,'w') as dest:
                    remaining=meta['size']
                    while remaining:
                        data=source.read(min(1024*1024,remaining))
                        if not data:break
                        remaining-=len(data);total+=len(data)
                        if total>MAX_ZIP:raise ValueError('Diagnostic archive too large')
                        dest.write(data)
        out.seek(0,2);size=out.tell();out.seek(0)
        return out,size
    except BaseException:
        out.close();raise

def preview(meta,path):
    limit=256*1024
    if path.suffix.lower()=='.zip':
        with zipfile.ZipFile(path) as z:
            members=[m for m in z.infolist() if not m.is_dir() and re.fullmatch(r'autopilot[ _.-][a-z0-9_. -]+\.log',m.filename,re.I)]
            if len(members)!=1 or members[0].file_size>128*1024*1024:
                raise ValueError('Archivvorschau nicht verfügbar; bitte herunterladen')
            m=members[0]
            with z.open(m) as stream:
                stream.seek(max(0,m.file_size-limit))
                data=stream.read(limit)
                return dict(text=data.decode('utf-8','replace'),truncated=m.file_size>limit)
    with path.open('rb') as stream:
        stream.seek(max(0,meta['size']-limit))
        return dict(text=stream.read(limit).decode('utf-8','replace'),truncated=meta['size']>limit)
