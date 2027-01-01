"""First-install preparation. No flight commands or launch."""
import argparse
from pathlib import Path
from AFCAlphaSupervisor import Supervisor

def prepare(root,source=None):
    root=Path(root).resolve()
    if source:
        source=Path(source).resolve()
        if source==root or root in source.parents or source in root.parents:
            raise ValueError("Select an independent old AFC installation")
        if not (source/"EDAPGui.py").is_file() or not (source/"configs").is_dir():
            raise ValueError("Selected AFC configuration source is not valid")
    s=Supervisor(root)
    if s.scan():raise RuntimeError("Close any running AFC flight computer first; Elite can stay open")
    if any(s.path(slot).exists() for slot in ("A","B")):
        raise RuntimeError("Setup refuses existing flight computer directories")
    for slot in ("A","B"):
        version=s.stage(slot,root/"payload"/"AFC-update.zip",source)
        for directory in ("configs","waypoints"):
            (s.path(slot)/directory).mkdir(exist_ok=True)
        print("Prepared FC-"+slot+" engine "+version,flush=True)
    if source:
        s.config.mode="Independent"
        s.config.configure("Shared",s.config.groups,"A",True)
    return s

if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("root")
    p.add_argument("source",nargs="?",default=None)
    a=p.parse_args()
    prepare(a.root,a.source)
