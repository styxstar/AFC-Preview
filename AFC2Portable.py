"""Runtime location check. Application data stays relative to this directory."""
import json,os,socket,sys,struct,traceback,runpy,time
from contextlib import redirect_stdout,redirect_stderr
from pathlib import Path
ROOT=Path(__file__).resolve().parent
def location(root):
    return dict(host=socket.gethostname().casefold(),root=os.path.normcase(str(Path(root).resolve())),
                base=os.path.normcase(str(Path(sys.base_prefix).resolve())))
def runtime_healthy(root=ROOT):
    root=Path(root).resolve()
    if Path(sys.prefix).resolve()!=root/"venv" or sys.version_info[:2]!=(3,11) or struct.calcsize("P")!=8:return False
    if not Path(sys.base_prefix).is_dir():return False
    try:
        import tkinter,psutil,PIL,sv_ttk
    except (ImportError,OSError) as exc:
        print("Runtime dependency check:",exc,file=sys.stderr);return False
    return True
def check(root=ROOT,stamp=False):
    root=Path(root).resolve()
    if not runtime_healthy(root):return False
    marker=root/"afc2-runtime-location.json";current=location(root)
    try:
        if not stamp and json.loads(marker.read_text(encoding="utf-8"))==current:return True
    except (OSError,ValueError):pass
    try:
        tmp=marker.with_suffix(".tmp")
        tmp.write_text(json.dumps(current,ensure_ascii=False),encoding="utf-8")
        os.replace(tmp,marker)
    except OSError as exc:
        print("Runtime works; location stamp could not be refreshed:",exc,file=sys.stderr)
        if stamp:return False
    return True
def prepare_start(root,attempt=True):
    """Use only the runtime and a verified transaction copy before importing AFC."""
    import re,hashlib,subprocess
    root=Path(root).resolve()
    state=root/".afc2-updates"
    if not state.exists():return
    if state.resolve()!=state or state.is_symlink():raise RuntimeError("Nicht lokaler Updateordner")
    for marker in ("pending.json","launcher.json","first-start.json"):
        path=state/marker
        if not path.is_file():continue
        ref=json.loads(path.read_bytes())
        name=ref.get("backup","")
        if not re.fullmatch(r"backup-[\w-]+",name):raise ValueError("Unbekannte Rücksicherung")
        runner=state/name/"recovery.py"
        if runner.resolve()!=runner or not runner.is_file():raise RuntimeError("Gesicherter Updateweg fehlt")
        with runner.open("rb") as f:
            if hashlib.file_digest(f,"sha256").hexdigest()!=ref.get("runner"):
                raise RuntimeError("Rücksicherungsprogramm nicht verifiziert")
        option="--recover"
        if marker=="first-start.json":
            import psutil
            token=state/"booting.json"
            last=json.loads(token.read_bytes()) if token.exists() else {}
            if last.get("backup")!=name:
                if attempt:
                    new=dict(backup=name,pid=os.getpid(),born=psutil.Process().create_time())
                    staging=token.with_suffix("."+str(os.getpid())+".tmp")
                    staging.write_text(json.dumps(new),"utf-8")
                    os.replace(staging,token)
                return
            try:
                if psutil.Process(last["pid"]).create_time()==last["born"]:
                    raise RuntimeError("Die erste AFC-Oberfläche wird bereits gestartet")
            except psutil.NoSuchProcess:pass
            option="--rollback"
        with (state/"upgrade.log").open("ab") as log:
            subprocess.run([sys.executable,"-I","-B","-X","utf8",str(runner),"--root",str(root),option],
                cwd=root,stdin=subprocess.DEVNULL,stdout=log,stderr=subprocess.STDOUT,check=True,
                creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
        print("Unterbrochener Wechsel. Bisherigen AFC-Stand wiederhergestellt.",ref["old"],flush=True)
        return


def program_errors(root=ROOT):
    root=Path(root).resolve()
    from AFC2Upgrade import ROOT_FILES
    missing=[name for name in ROOT_FILES if not (root/name).is_file()]
    from AFC2Upgrade import installed_slots,navigation_slot
    for slot in installed_slots(root):
        if not navigation_slot(root,slot):continue
        for name in ("EDAPGui.py","EDAPUpdater.py","AFC2UiBridge.py","requirements.txt"):
            if not (root/"flight-computers"/slot/name).is_file():missing.append("FC-"+slot+"/"+name)
        gui=root/"flight-computers"/slot/"EDAPGui.py"
        if gui.is_file() and "AFC_ALPHA_CONFIG_SCHEMA = 1" in gui.read_text(encoding="utf-8") and not (gui.parent/"docs/AFC-settings-schema.json").is_file():
            missing.append("FC-"+slot+"/docs/AFC-settings-schema.json")
        if gui.is_file() and "AFC_ALPHA_MODULE_PROTOCOL = 1" in gui.read_text(encoding="utf-8") and not (gui.parent/"docs/AFC-module.json").is_file():missing.append("FC-"+slot+"/docs/AFC-module.json")
    return missing
def launch_supervisor(root=ROOT):
    root=Path(root).resolve();os.chdir(root);sys.path.insert(0,str(root))
    monitored=os.environ.pop("AFC2_UPGRADE_PARENT",None)==str(root) and (root/".afc2-updates/first-start.json").is_file()
    try:
        with (root/"AFC2-startup.log").open("a",encoding="utf-8",buffering=1) as log,redirect_stdout(log),redirect_stderr(log):
            log.write("\n"+time.strftime("%Y-%m-%d %H:%M:%S")+" AFC startup\n")
            try:
                if not check(root):raise RuntimeError("Python runtime unavailable. Run Start-AFC-2.0-Alpha.bat for repair.")
                prepare_start(root)
                missing=program_errors(root)
                if missing:raise RuntimeError("Missing program files: "+", ".join(missing))
                runpy.run_path(str(root/"AFCAlphaSupervisor.py"),run_name="__main__")
            except Exception:
                traceback.print_exc(file=log);raise
    except Exception as exc:
        message=str(exc)+"\n\nDetails: "+str(root/"AFC2-startup.log")
        if monitored and (root/".afc2-updates/first-start.json").is_file():return 1
        if sys.platform=="win32":
            import ctypes
            ctypes.windll.user32.MessageBoxW(None,message,"AFC 2.0 startup failed",16)
        else:print(message,file=sys.stderr)
        return 1
    return 0
def repair_desktop_shortcuts(root=ROOT,shell=None,refresh=False):
    """Repair only existing shortcuts belonging to this AFC 2.0 installation.
    Do not create a shortcut if the user opted out, or touch legacy/other installs.
    A shortcut failure must not invalidate an otherwise successful program update.
    """
    import logging
    if shell is None and sys.platform!="win32":return 0
    root=Path(root).resolve()
    launcher=root/"Start-AFC-2.0-Alpha.bat"
    icon=root/"AFC-Desktop-0.1.0.ico"
    script=root/"AFCAlphaSupervisor.py"
    if not launcher.is_file() or not icon.is_file():return 0
    def same(a,b):
        if not a:return False
        return os.path.normcase(str(Path(a).resolve()))==os.path.normcase(str(Path(b).resolve()))
    gui=root/"venv"/"Scripts"/"pythonw.exe"
    portable=root/"AFC2Portable.py"
    graphical=gui.is_file() and gui.resolve()==gui and portable.is_file()
    destination=gui if graphical else launcher
    arguments='"'+str(portable)+'" --launch' if graphical else ""
    repaired=0
    try:
        if shell is None:
            from win32com.client import Dispatch
            shell=Dispatch("WScript.Shell")
        desktop=Path(shell.SpecialFolders("Desktop"))
        paths=list(desktop.glob("*.lnk"))
        if sys.platform=="win32":
            try:
                menu=Path(shell.SpecialFolders("Programs"))/"AFC 2.0"/"AFC 2.0.lnk"
                if menu.is_file() and menu not in paths:paths.append(menu)
            except Exception:
                logging.getLogger(__name__).exception("Could not check the AFC Start menu entry")
        for path in paths:
            try:
                link=shell.CreateShortcut(str(path))
                target=link.TargetPath
                args=str(link.Arguments or "").strip().strip('"')
                direct=same(target,launcher) or same(target,script)
                python=any(same(target,root/"venv"/"Scripts"/exe) for exe in ("python.exe","pythonw.exe"))
                script_arg=same(args,script) or (args.casefold()==script.name.casefold() and same(link.WorkingDirectory,root))
                current=link.Arguments=='"'+str(portable)+'" --launch'
                if not (direct or (python and (script_arg or current))):continue
                desired_icon=str(icon)+",0"
                changed=not same(target,destination) or (link.Arguments or "")!=arguments or not same(link.WorkingDirectory,root) or link.IconLocation!=desired_icon
                if changed:
                    link.TargetPath=str(destination);link.Arguments=arguments
                    link.WorkingDirectory=str(root);link.IconLocation=desired_icon
                    link.Save();repaired+=1
                if (changed or refresh) and sys.platform=="win32":
                    import ctypes
                    ctypes.windll.shell32.SHChangeNotify(0x00002000,0x0005,ctypes.c_wchar_p(str(path)),None)
            except Exception:
                logging.getLogger(__name__).exception("AFC 2.0 shortcut repair failed: %s",path)
    except Exception:
        logging.getLogger(__name__).exception("AFC 2.0 desktop shortcut scan failed")
    return repaired

if __name__=="__main__":
    if "--launch" in sys.argv[1:]:sys.exit(launch_supervisor())
    if not check(stamp="--stamp" in sys.argv[1:]):sys.exit(2)
    if "--program" in sys.argv[1:]:
        try:
            prepare_start(ROOT,False)
            missing=program_errors()
            if missing:raise RuntimeError("Missing program files: "+", ".join(missing))
            if (ROOT/".afc2-updates/pending.json").exists():raise RuntimeError("Interrupted program update")
            import AFCAlphaSupervisor
        except Exception as exc:
            print("Program check:",exc,file=sys.stderr);sys.exit(3)
    sys.exit(0)
