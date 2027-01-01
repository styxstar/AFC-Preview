"""AFC release updater. Uses authenticated GitHub CLI; no stored AFC credentials."""
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import subprocess
import sys
import tempfile
import time
import zipfile

REPO = "styxstar/EDAPGui-AFC-2"
ROOT = Path(__file__).resolve().parent
STATE = ".afc-updates"
DIRS = {"EDMesg", "locales", "screen", "simple_localization", "sv_ttk", "templates", "test", "docs", "Yolo"}
ROOT_SUFFIX = {".py", ".bat", ".ps1", ".vbs", ".md", ".txt", ".ico"}
MODELS = {"Yolo/compass-model/weights/best.pt", "Yolo/compass-model/weights/best.onnx",
          "Yolo/target-model/weights/best.pt", "Yolo/target-model/weights/best.onnx"}

def version(value):
    match = re.fullmatch(r"v?(\d+)\.(\d+)\.(\d+)", value)
    if not match:
        raise ValueError("Invalid stable release version")
    return tuple(map(int, match.groups()))

def gh(*args):
    exe = shutil.which("gh")
    if not exe:
        candidate = Path(os.environ.get("ProgramFiles", "C:/Program Files")) / "GitHub CLI/gh.exe"
        if candidate.is_file():
            exe = str(candidate)
    if not exe:
        raise RuntimeError("Install GitHub CLI and run gh auth login first.")
    result = subprocess.run([exe, *args], capture_output=True, text=True,
                            encoding="utf-8", errors="replace", timeout=120,
                            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    if result.returncode:
        raise RuntimeError(result.stderr.strip() or "GitHub request failed")
    return result.stdout

def latest():
    if os.environ.get("AFC_ALPHA_MANAGED") == "1":
        raise RuntimeError("Alpha: use the supervisor for slot package updates.")
    result = json.loads(gh("release", "view", "--repo", REPO,
                          "--json", "tagName,isDraft,isPrerelease,body,assets"))
    version(result["tagName"])
    if result["isDraft"] or result["isPrerelease"]:
        raise ValueError("Not a stable release")
    names = {item["name"] for item in result["assets"]}
    if not {"AFC-update.zip", "AFC-update.zip.sha256"} <= names:
        raise ValueError("Release has no verified update package")
    return result

def allowed(name):
    p = PurePosixPath(name)
    if not name or "\\" in name or ":" in name or p.is_absolute() or any(x in ("", ".", "..") for x in name.split("/")):
        return False
    if any(x.startswith(".") or x == "__pycache__" or x.endswith((" ", ".")) or x.split(".")[0].upper() in {"CON","PRN","AUX","NUL","COM1","COM2","COM3","COM4","COM5","COM6","COM7","COM8","COM9","LPT1","LPT2","LPT3","LPT4","LPT5","LPT6","LPT7","LPT8","LPT9"} for x in p.parts):
        return False
    if len(p.parts) == 1:
        return name == "LICENSE" or (p.suffix.lower() in ROOT_SUFFIX and
            not name.lower().startswith(("backup", "afc_console", "autopilot")))
    if p.parts[0] == "vssb":
        # The managed VSS package carries code only, never a personal store.
        return (p.parts[1:-1] in ((), ("sensors",), ("sensors","phase"))
                and bool(re.fullmatch(r"[a-zA-Z_][a-zA-Z0-9_]*\.py",p.name)))
    if p.parts[0] == "Yolo":
        return name in MODELS
    return p.parts[0] in DIRS and p.suffix.lower() in {".py", ".md", ".txt", ".png", ".jpg", ".jpeg", ".ico", ".json", ".tcl", ".gif", ".yaml", ".xml", ".bmp", ".csv"}

def safe_target(root, name):
    if not allowed(name):
        raise ValueError("Forbidden update path: " + name)
    target = root.joinpath(*PurePosixPath(name).parts)
    if root.resolve() not in target.resolve().parents:
        raise ValueError("Path outside installation")
    for part in [target, *target.parents]:
        if part == root:
            break
        if part.is_symlink():
            raise ValueError("Symbolic link in update path")
    return target

def validate(zip_path, stage, expected):
    seen = set()
    with zipfile.ZipFile(zip_path) as z:
        if len(z.infolist()) > 2000 or sum(i.file_size for i in z.infolist()) > 500_000_000:
            raise ValueError("Update package too large")
        for info in z.infolist():
            if info.is_dir():
                continue
            name = info.filename
            if (name in {"services/SRS.zip","services/VSS.zip","services/SRS.zip.sha256","services/VSS.zip.sha256"}
                    and name.casefold() not in seen and "docs/AFC2-release.json" in z.namelist()):
                # Separate packages validated by the full updater, never placed into FC-A/B.
                seen.add(name.casefold())
                continue
            if name.casefold() in seen or not allowed(name):
                raise ValueError("Unsafe or duplicate package path: " + name)
            seen.add(name.casefold())
            dest = safe_target(stage, name)
            dest.parent.mkdir(parents=True, exist_ok=True)
            with z.open(info) as source, dest.open("wb") as out:
                shutil.copyfileobj(source, out)
    gui = stage / "EDAPGui.py"
    if not gui.is_file() or ("AFC " + expected.lstrip("v") + " (") not in gui.read_text(encoding="utf-8"):
        raise ValueError("Release version does not match application")
    if (stage/"vssb").exists():
        raise ValueError("VSS-Kern nur im VSS-Modulpaket installieren")
    if "AFC_ALPHA_CONFIG_SCHEMA = 1" in gui.read_text(encoding="utf-8") or (stage/"docs/AFC-settings-schema.json").exists():
        from AFC2Config import read_schema
        read_schema(stage,allow_legacy=False)
    if "AFC_ALPHA_MODULE_PROTOCOL = 1" in gui.read_text(encoding="utf-8"):
        from AFC2Registry import manifest,NAV_TYPE
        module=manifest(stage,allow_legacy=False)
        if module["type"]!=NAV_TYPE or module["version"]!=expected.lstrip("v") or module["entrypoint"]!="EDAPGui.py":raise ValueError("Invalid navigation module manifest")
    for p in stage.rglob("*.py"):
        compile(p.read_bytes(), str(p), "exec")
    return sorted(p.relative_to(stage).as_posix() for p in stage.rglob("*") if p.is_file())

def prepare(root, release):
    state = root / STATE
    state.mkdir(exist_ok=True)
    work = Path(tempfile.mkdtemp(prefix="stage-", dir=state))
    try:
        tag = release["tagName"]
        version(tag)
        gh("release", "download", tag, "--repo", REPO, "--pattern", "AFC-update.zip*",
           "--dir", str(work))
        archive = work / "AFC-update.zip"
        expected = (work / "AFC-update.zip.sha256").read_text(encoding="utf-8-sig").split()[0].lower()
        if not re.fullmatch("[0-9a-f]{64}", expected) or hashlib.sha256(archive.read_bytes()).hexdigest() != expected:
            raise ValueError("SHA256 mismatch")
        stage = work / "files"
        stage.mkdir()
        paths = validate(archive, stage, tag)
        (work / "manifest.json").write_text(json.dumps(paths), encoding="utf-8")
        return work
    except BaseException:
        shutil.rmtree(work, ignore_errors=True)
        raise

def atomic_copy(source, target):
    target.parent.mkdir(parents=True, exist_ok=True)
    fd, temp = tempfile.mkstemp(dir=target.parent)
    os.close(fd)
    try:
        shutil.copy2(source, temp)
        os.replace(temp, target)
    finally:
        if os.path.exists(temp):
            os.unlink(temp)

def restore(root, backup):
    manifest = json.loads((backup / "manifest.json").read_text(encoding="utf-8"))
    for name, existed in manifest.items():
        target = safe_target(root, name)
        if existed:
            atomic_copy(safe_target(backup / "files", name), target)
        elif target.is_file():
            target.unlink()
    ownership = backup / "ownership.json"
    if ownership.is_file():
        atomic_copy(ownership, root / "AFC-owned-files.json")

def install(root, work):
    state = root / STATE
    paths = json.loads((work / "manifest.json").read_text(encoding="utf-8"))
    backup = Path(tempfile.mkdtemp(prefix="backup-", dir=state))
    manifest = {}
    for name in paths:
        target = safe_target(root, name)
        manifest[name] = target.is_file()
        if target.exists() and not target.is_file():
            raise ValueError("Not a regular file: " + name)
        if manifest[name]:
            atomic_copy(target, safe_target(backup / "files", name))
    if (root / "AFC-owned-files.json").is_file():
        atomic_copy(root / "AFC-owned-files.json", backup / "ownership.json")
    (backup / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    # Persist recovery pointer before any application files are modified.
    pending = state / "pending.json"
    pending_temp = state / "pending.tmp"
    pending_temp.write_text(json.dumps(backup.name), encoding="utf-8")
    os.replace(pending_temp, pending)
    try:
        for name in paths:
            atomic_copy(safe_target(work / "files", name), safe_target(root, name))
        if (root / "AFC-owned-files.json").is_file():
            # The updater runner lives in .afc-updates, not the program directory.
            sys.path.insert(0,str(root))
            try:
                from EDAPInstallManifest import refresh
                refresh(root,paths,manifest)
            finally:sys.path.pop(0)
        pointer = state / "previous.json"
        temp = state / "previous.tmp"
        temp.write_text(json.dumps(backup.name), encoding="utf-8")
        os.replace(temp, pointer)
        pending.unlink()
    except BaseException:
        restore(root, backup)
        pending.unlink()
        raise

def rollback(root):
    state = root / STATE
    pointer = state / "pending.json"
    if not pointer.is_file():
        pointer = state / "previous.json"
    name = json.loads(pointer.read_text(encoding="utf-8"))
    if not re.fullmatch(r"backup-[a-zA-Z0-9_]+", name):
        raise ValueError("Invalid backup pointer")
    restore(root, state / name)
    pointer.unlink()
    # Do not offer an unrelated older backup after interrupted installation.
    if pointer.name == "pending.json":
        (state / "previous.json").unlink(missing_ok=True)

def wait_for_exit(pid):
    if not pid:
        return
    import ctypes
    kernel = ctypes.windll.kernel32
    kernel.OpenProcess.restype = ctypes.c_void_p
    kernel.WaitForSingleObject.argtypes = [ctypes.c_void_p, ctypes.c_ulong]
    kernel.CloseHandle.argtypes = [ctypes.c_void_p]
    handle = kernel.OpenProcess(0x00100000, False, pid)
    if not handle:
        if kernel.GetLastError() == 87:
            return
        raise RuntimeError("Cannot verify EDAPGui process exit")
    try:
        if kernel.WaitForSingleObject(handle, 30000) != 0:
            raise RuntimeError("EDAPGui did not exit; no files changed")
    finally:
        kernel.CloseHandle(handle)

def launch_worker(root, action, work=None):
    if os.environ.get("AFC_ALPHA_MANAGED") == "1":
        raise RuntimeError("Alpha: install or switch the inactive slot through the supervisor.")
    state = root / STATE
    state.mkdir(exist_ok=True)
    if (state / "worker.lock").exists():
        raise RuntimeError("Another update is running; inspect update.log if interrupted.")
    runner = state / "runner.py"
    atomic_copy(Path(__file__), runner)
    subprocess.Popen([sys.executable, str(runner), "--worker", str(root),
                      action, str(os.getpid()), str(work or "")], cwd=str(root),
                     creationflags=getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0))

def worker(root, action, pid, work):
    state = root / STATE
    lock = state / "worker.lock"
    fd = None
    try:
        fd = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        wait_for_exit(pid)
        web = action.endswith("-web")
        action = action.removesuffix("-web")
        if action == "install":
            if (state / "pending.json").exists():
                raise RuntimeError("Recover interrupted update first")
            install(root, work)
        elif action == "rollback":
            rollback(root)
        else:
            raise ValueError("Unknown operation")
        if pid:
            os.close(fd);fd=None;lock.unlink()
            args=[sys.executable,str(root / "EDAPGui.py")]
            if web:args.append("--afc-web-restart")
            subprocess.Popen(args,cwd=str(root),creationflags=getattr(subprocess,"CREATE_NEW_PROCESS_GROUP",0))
    except Exception as exc:
        with (state / "update.log").open("a", encoding="utf-8") as f:
            f.write(time.strftime("%Y-%m-%d %H:%M:%S") + " " + repr(exc) + "\n")
        if sys.platform == "win32":
            import ctypes
            ctypes.windll.user32.MessageBoxW(None, str(exc), "AFC Update failed", 16)
        raise
    finally:
        if fd is not None:
            os.close(fd)
            lock.unlink()

def add_tab(app, current):
    import tkinter as tk
    from tkinter import ttk, messagebox
    import threading
    import queue
    page = ttk.Frame(app._nb, padding=12)
    app._nb.add(page, text="Updates")
    ttk.Label(page, text="Installed: " + current).pack(anchor="w")
    available = tk.StringVar(value="Available: --")
    ttk.Label(page,textvariable=available).pack(anchor="w")
    previous = "--"
    try:
        pointer=ROOT / STATE / "previous.json"
        name=json.loads(pointer.read_text(encoding="utf-8"))
        if re.fullmatch(r"backup-[a-zA-Z0-9_]+",name):
            old=(ROOT / STATE / name / "files" / "EDAPGui.py").read_text(encoding="utf-8")
            match=re.search(r'EDAP_VERSION = "AFC (\d+\.\d+\.\d+)',old)
            if match:previous=match.group(1)
    except (OSError,ValueError):pass
    ttk.Label(page,text="Previous: "+previous).pack(anchor="w")
    status = tk.StringVar(value="Check for a stable AFC release.")
    ttk.Label(page, textvariable=status, wraplength=420).pack(anchor="w", pady=8)
    notes = tk.Text(page, height=7, width=48, wrap="word")
    notes.pack(fill="both", expand=True)
    notes.configure(state="disabled")
    progress=ttk.Progressbar(page,mode="indeterminate")
    progress.pack(fill="x",pady=4)
    result = {}
    messages = queue.Queue()
    busy = False
    web_confirm = False
    def active():
        if os.environ.get("AFC_ALPHA_MANAGED") == "1":return True
        from EDAPCapture import idle
        if not idle(app.ed_ap):return True
        return bool(getattr(getattr(getattr(app.ed_ap,'afc',None),'calibration',None),'busy',False)) or any(getattr(app, k, False) for k in ("FSD_A_running","SC_A_running","WP_A_running","RO_A_running","DSS_A_running","SWP_A_running")) or any(
            getattr(app.ed_ap, k, False) for k in ("fsd_assist_enabled","sc_assist_enabled","waypoint_assist_enabled","robigo_assist_enabled","dss_assist_enabled","afk_combat_assist_enabled"))
    def enable():
        check.configure(state="normal")
        apply.configure(state="normal" if result.get("release") else "disabled")
        back.configure(state="normal" if (ROOT / STATE / "previous.json").exists() or (ROOT / STATE / "pending.json").exists() else "disabled")
    def poll():
        nonlocal busy, web_confirm
        try:
            kind, value = messages.get_nowait()
        except queue.Empty:
            app.root.after(150, poll)
            return
        busy = False
        progress.stop()
        if kind == "error":
            if "release not found" in str(value).lower():
                result.clear();available.set("Available: --");status.set("No release found. Check repository access if unexpected.")
            else:status.set(str(value))
        elif kind == "release":
            result.clear()
            available.set("Available: "+value["tagName"])
            if version(value["tagName"]) > version(current):
                result["release"] = value
                status.set("Available: " + value["tagName"])
            else:
                status.set("No newer stable release.")
            notes.configure(state="normal")
            notes.delete("1.0", "end")
            notes.insert("1.0", value.get("body") or "")
            notes.configure(state="disabled")
        elif kind == "ready":
            if active():
                status.set("Stop all assists before installing.")
            else:
                try:
                    launch_worker(ROOT, "install-web" if web_confirm else "install", value)
                    app.close_window()
                    return
                except Exception as exc:
                    status.set(str(exc))
        web_confirm=False
        enable()
        app.root.after(150, poll)
    def run(fn, kind):
        nonlocal busy
        if busy:
            return
        busy = True
        for button in (check, apply, back):
            button.configure(state="disabled")
        progress.start(12)
        status.set("Downloading and verifying..." if kind=="ready" else "Checking releases...")
        def task():
            try:
                messages.put((kind, fn()))
            except Exception as exc:
                messages.put(("error", str(exc)))
        threading.Thread(target=task, daemon=True).start()
    def apply_update():
        if active():
            messagebox.showwarning("AFC Update", "Stop all assists first.")
            return
        if not result.get("release"):return
        run(lambda: prepare(ROOT, result["release"]), "ready")
    def go_back():
        if active():
            messagebox.showwarning("AFC Update", "Stop all assists first.")
        elif messagebox.askyesno("AFC Rollback", "Restore previous program files? Local settings stay unchanged."):
            try:
                launch_worker(ROOT, "rollback")
                app.close_window()
            except Exception as exc:
                status.set(str(exc))
    def web_status():
        return dict(installed=current,available=available.get(),previous=previous,status=status.get(),busy=busy,
                    can_install=bool(result.get("release")) and not busy and not active(),
                    can_rollback=not busy and not active() and ((ROOT / STATE / "previous.json").exists() or (ROOT / STATE / "pending.json").exists()),
                    notes=notes.get("1.0","end-1c")[:12000])
    def web_action(operation,confirmed):
        nonlocal web_confirm
        if busy or active():return "Stop all assists or wait for update operation to finish"
        if operation=="check":
            web_confirm=False
            run(latest,"release")
        elif operation=="install" and confirmed and result.get("release"):
            web_confirm=True
            run(lambda:prepare(ROOT,result["release"]),"ready")
        elif operation=="rollback" and confirmed and web_status()["can_rollback"]:
            launch_worker(ROOT,"rollback-web")
            app.root.after_idle(app.close_window)
        else:return "Refused: missing update or explicit confirmation"
        return "Update operation requested"
    app.web_update_status=web_status
    app.web_update_action=web_action
    check = ttk.Button(page, text="Check for updates", command=lambda: run(latest, "release"))
    ttk.Label(page,text=("Alpha: use the external supervisor for slot updates." if os.environ.get("AFC_ALPHA_MANAGED")=="1" else "Install update closes and restarts AFC automatically; Elite stays open."),wraplength=420).pack(anchor="w")
    apply = ttk.Button(page, text="Install update", command=apply_update)
    back = ttk.Button(page, text="Restore previous version", command=go_back)
    for button in (check, apply, back):
        button.pack(fill="x", pady=4)
    enable()
    app.root.after(150, poll)

if __name__ == "__main__":
    if len(sys.argv) == 6 and sys.argv[1] == "--worker":
        worker(Path(sys.argv[2]).resolve(), sys.argv[3], int(sys.argv[4]), Path(sys.argv[5]))
    elif len(sys.argv) == 4 and sys.argv[1] == "--bootstrap":
        root = Path(sys.argv[2]).resolve()
        tag = sys.argv[3]
        if not (root / "EDAPGui.py").is_file() or not (root / "AFC-Install-OK").exists():
            raise RuntimeError("Not an installed AFC directory")
        work = prepare(root, {"tagName": tag})
        atomic_copy(Path(__file__), root / STATE / "runner.py")
        worker(root, "install", 0, work)
