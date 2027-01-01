"""Conservative ownership manifest for fresh installations; keep local data."""
import hashlib
import json
import os
from pathlib import Path
import stat
import sys
import time
import zipfile

NAME='AFC-owned-files.json'

def owned_path(root,name):
    from EDAPUpdater import allowed
    if not isinstance(name,str) or '\\' in name or ':' in name or any(x in ('','.','..') for x in name.split('/')):
        raise ValueError('Invalid ownership path')
    if not (allowed(name) or name.startswith('venv/') or name=='AFC-Install-OK'):
        raise ValueError('Not a program file')
    path=root.joinpath(*name.split('/'))
    if root.resolve() not in path.resolve().parents:raise ValueError('Outside installation')
    for p in (path,*path.parents):
        if p==root:break
        if p.exists() or p.is_symlink():
            s=p.lstat()
            if p.is_symlink() or getattr(s,'st_file_attributes',0)&getattr(stat,'FILE_ATTRIBUTE_REPARSE_POINT',1024):raise ValueError('Reparse point')
    return path

def digest(p):
    with p.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()

def write_manifest(root,entries):
    tmp=root/(NAME+'.tmp')
    tmp.write_text(json.dumps(entries),encoding='utf-8')
    os.replace(tmp,root/NAME)

def create(root,archive):
    from EDAPUpdater import allowed
    root=Path(root).resolve()
    with zipfile.ZipFile(archive) as z:names=[n for n in z.namelist() if allowed(n)]
    names += [p.relative_to(root).as_posix() for p in (root/'venv').rglob('*') if p.is_file()]
    entries={}
    started=time.monotonic();last=started
    print(f'Ownership manifest: {len(names)} files to verify',flush=True)
    for i,n in enumerate(names,1):
        p=owned_path(root,n)
        if p.is_file():entries[n]=digest(p)
        now=time.monotonic()
        if now-last>=2 or i==len(names):
            print(f'Ownership manifest: {i}/{len(names)} ({100*i/max(1,len(names)):.0f}%) | {now-started:.1f} s',flush=True)
            last=now
    write_manifest(root,entries)
    print(f'Ownership manifest complete: {len(entries)} files | {time.monotonic()-started:.1f} s',flush=True)

def refresh(root,names,previous):
    root=Path(root).resolve()
    if not (root/NAME).is_file():return
    entries=json.loads((root/NAME).read_text(encoding='utf-8'))
    for n in names:
        # Never claim ownership of previously existing, unlisted files.
        if n not in entries and previous.get(n):continue
        p=owned_path(root,n)
        if p.is_file():entries[n]=digest(p)
    write_manifest(root,entries)

def uninstall(root):
    root=Path(root).resolve()
    entries=json.loads((root/NAME).read_text(encoding='utf-8'))
    kept={}
    directories=set()
    for n,h in entries.items():
        try:
            p=owned_path(root,n)
            if not p.exists():continue
            if not p.is_file() or digest(p)!=h:kept[n]=h;continue
            p.unlink()
            directories.update(x for x in p.parents if x!=root and root in x.parents)
        except (OSError,ValueError):kept[n]=h
    for p in sorted(directories,key=lambda p:len(p.parts),reverse=True):
        try:p.rmdir()
        except OSError:pass
    if kept:write_manifest(root,kept)
    else:
        (root/NAME).unlink(missing_ok=True)
        # Installation marker is created exclusively by setup; never delete other files.
        (root/'AFC-Install-OK').unlink(missing_ok=True)
    return len(kept)

if __name__=='__main__':
    root=Path(__file__).resolve().parent
    if sys.argv[1]=='create':create(root,Path(sys.argv[2]))
    elif sys.argv[1]=='uninstall':
        if not (root/NAME).is_file():raise SystemExit('No ownership manifest. Nothing removed.')
        print('Close AFC, including tray, before uninstalling.')
        print('Installation:',root)
        print('Configs, logs, waypoints and foreign/modified files remain.')
        if input('Remove verified program files? [y/N] ').strip().lower()=='y':
            print('Modified or locked files kept:',uninstall(root))
