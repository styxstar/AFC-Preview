"""Separate launcher: never run a second autopilot before the old process exits."""
import sys
import time
from pathlib import Path
import subprocess
from EDAPUpdater import wait_for_exit

def restart(root,pid,web):
    wait_for_exit(pid)
    args=[sys.executable,str(root/'EDAPGui.py')]
    if web:args.append('--afc-web-restart')
    return subprocess.Popen(args,cwd=str(root),creationflags=getattr(subprocess,'CREATE_NEW_PROCESS_GROUP',0))

if __name__=='__main__':
    root=Path(__file__).resolve().parent
    try:
        if len(sys.argv)!=3 or sys.argv[2] not in ('web','desktop'):raise ValueError('Invalid restart request')
        restart(root,int(sys.argv[1]),sys.argv[2]=='web')
    except Exception as exc:
        with (root/'afc-restart.log').open('a',encoding='utf-8') as f:f.write(time.strftime('%Y-%m-%d %H:%M:%S')+' '+repr(exc)+'\n')
        raise
