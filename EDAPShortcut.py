"""Idempotent per-user Windows desktop shortcut; never blocks flight/installation."""
import logging
import sys
from pathlib import Path

def ensure_shortcut(root=None):
    if sys.platform!="win32":return False
    try:
        from win32com.client import Dispatch
        root=Path(root or Path(__file__).resolve().parent).resolve()
        launcher=root/"Start-AFC.bat"
        icon=root/"AFC-Desktop-0.1.0.ico"
        if not launcher.is_file() or not icon.is_file():
            raise FileNotFoundError("Launcher or icon missing")
        shell=Dispatch("WScript.Shell")
        desktop=Path(shell.SpecialFolders("Desktop"))
        link=shell.CreateShortcut(str(desktop/"Elite Dangerous Autopilot.lnk"))
        link.TargetPath=str(launcher)
        link.WorkingDirectory=str(root)
        link.IconLocation=str(icon)+",0"
        link.Description="Elite Dangerous Autopilot"
        link.Save()
        return True
    except Exception:
        logging.getLogger(__name__).exception("AFC shortcut could not be created")
        return False

if __name__=="__main__":
    print("AFC desktop shortcut: "+("ready" if ensure_shortcut(sys.argv[1] if len(sys.argv)>1 else None) else "not created; see log"))
