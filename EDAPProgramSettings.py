"""AFC program preferences and non-blocking host-scoped diagnostic publishing.

Runtime writers retain their existing local spool and download paths. A background
publisher snapshots only known diagnostic files into the selected host folder.
Neither network I/O nor cloud file locks are on the flight/GUI threads.
"""
import json
import os
from pathlib import Path
import queue
import re
import socket
import stat
import threading
import time
import uuid

ROOT = Path(__file__).resolve().parent
GEOMETRY_LOCK = threading.RLock()
LOG_GROUPS = ("archive", "lighthouse", "lighthouse-guided", "vision-lab", "vision-training")
CONFIG_FILES = ("afc_samples.jsonl", "afc_star_samples.jsonl", "afc_flight_stats.json",
                "afc_performance.json", "afc_calibration_axes.json",
                "afc_calibration_candidate.json", "afc_learning.json", "afc_roll_learning.json", "afc_vision.json",
                "afc_fault_test.json", "afc_health.json", "afc_stats.json")
EXTENSIONS = {".log", ".zip", ".json", ".jsonl", ".csv", ".txt", ".png", ".jpg",
              ".jpeg", ".bmp", ".webp", ".tif", ".tiff", ".npz", ".npy"}
SYSTEM_LOG = re.compile(r"(?:autopilot(?:[ _.-].*)?|afc[_-].*)\.log", re.I)


def load_json(path):
    try:
        value = json.loads(Path(path).read_text(encoding="utf-8"))
        return value if isinstance(value, dict) else {}
    except (OSError, ValueError):
        return {}


def save_json(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + "." + uuid.uuid4().hex + ".tmp")
    try:
        tmp.write_text(json.dumps(value, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, path)
    finally:
        try:
            tmp.unlink(missing_ok=True)
        except OSError:
            pass


def host_name():
    host = socket.gethostname().strip().split(".")[0]
    host = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", host).rstrip(" .")
    if not host or host.upper() in {"CON", "PRN", "AUX", "NUL", *("COM%d" % i for i in range(1,10)), *("LPT%d" % i for i in range(1,10))}:
        raise ValueError("Invalid Windows hostname")
    return host


def geometry_path(root=ROOT):
    return Path(root) / "configs" / "afc_window.json"


def window_preferences(root=ROOT):
    return load_json(geometry_path(root))


def set_remember(value, root=ROOT):
    with GEOMETRY_LOCK:
        data = window_preferences(root)
        data["remember"] = bool(value)
        save_json(geometry_path(root), data)


def store_geometry(width, height, x, y, root=ROOT):
    with GEOMETRY_LOCK:
        data = window_preferences(root)
        if not data.get("remember", True):
            return
        geometry = dict(width=width, height=height, x=x, y=y)
        if any(data.get(k) != v for k,v in geometry.items()):
            data.update(geometry)
            save_json(geometry_path(root), data)


def startup_dimensions(mw, mh, requested_w, requested_h, saved=None):
    """Fit normal window with room around it on first launch."""
    saved = saved or {}
    w = saved.get("width")
    h = saved.get("height")
    if not isinstance(w, int) or w <= 0 or not isinstance(h, int) or h <= 0:
        w = min(max(420, requested_w), max(320, int(mw * .85)))
        h = min(max(320, requested_h), max(220, int(mh * .85)))
    return max(1, min(mw, max(min(320,mw), w))), max(1, min(mh, max(min(220,mh), h)))


def normalized_base(value, root=ROOT, host=None):
    host = host or host_name()
    raw = str(value or "").strip().strip('"')
    base = Path(os.path.expandvars(raw)).expanduser() if raw else Path(root) / "logs"
    if not base.is_absolute():
        base = Path(root) / base
    base = Path(os.path.abspath(base))
    if base.name.casefold() == host.casefold():
        base = base.parent
    return base


def effective_path(value, root=ROOT, host=None):
    host = host or host_name()
    return normalized_base(value, root, host) / host


def is_within(path, parent):
    try:
        path.relative_to(parent)
        return True
    except ValueError:
        return False


def verify_destination(base, root, host, owner, claim=False, write_test=True):
    base = normalized_base(base, root, host)
    dest = base / host
    resolved = dest.resolve()
    root = Path(root).resolve()
    forbidden = [root / "configs", root / ".afc-updates", root / "debug-output",
                 root / "debug_output", root / "ocr_output"]
    forbidden.extend(root / "logs" / group for group in LOG_GROUPS)
    if resolved == root or resolved == root / "logs" or any(
            is_within(resolved, p.resolve()) or is_within(p.resolve(), resolved)
            for p in forbidden):
        raise ValueError("Destination overlaps AFC runtime files")
    dest.mkdir(parents=True, exist_ok=True)
    marker = dest / ".afc-log-owner.json"
    if marker.exists():
        if load_json(marker).get("id") != owner:
            raise ValueError("Hostname folder belongs to a different AFC installation")
    elif claim:
        if any(p.name.lower() not in ("desktop.ini", ".dropbox") for p in dest.iterdir()):
            raise ValueError("Hostname folder already contains unclaimed data; choose another base")
        try:
            with marker.open("x", encoding="utf-8") as f:
                json.dump({"id": owner, "host": host}, f)
        except FileExistsError:
            if load_json(marker).get("id") != owner:
                raise ValueError("Hostname folder collision")
    elif any(p.name.lower() not in ("desktop.ini", ".dropbox") for p in dest.iterdir()):
        raise ValueError("Hostname folder already contains unclaimed data; choose another base")
    if not write_test:
        return dest
    test = dest / (".afc-write-test-" + uuid.uuid4().hex + ".tmp")
    try:
        with test.open("xb") as f:
            f.write(b"AFC")
    finally:
        test.unlink(missing_ok=True)
    return dest


def regular_file(p):
    try:
        s = p.lstat()
        return stat.S_ISREG(s.st_mode) and not p.is_symlink()
    except OSError:
        return False


def walk_files(directory):
    if not directory.is_dir() or directory.is_symlink():
        return
    for current, dirs, files in os.walk(directory, followlinks=False):
        current = Path(current)
        dirs[:] = [d for d in dirs if not (current / d).is_symlink()
                   and not getattr((current / d).lstat(), "st_file_attributes", 0) & 1024]
        for name in files:
            p = current / name
            if p.suffix.lower() in EXTENSIONS and regular_file(p):
                yield p


def source_files(root):
    """Explicit allowlist: no credentials, updater state, arbitrary config or game files."""
    root = Path(root)
    logs = root / "logs"
    if logs.is_dir():
        for p in logs.iterdir():
            if regular_file(p) and p.suffix.lower() in EXTENSIONS:
                yield p, Path(p.name), True
    if logs.is_dir() and not logs.is_symlink():
        for directory in sorted(logs.glob("star-drop-*")):
            if not re.fullmatch(r"star-drop-[0-9]+-[a-f0-9]{6}",directory.name) or not directory.is_dir() or directory.is_symlink():continue
            if getattr(directory.lstat(),"st_file_attributes",0)&1024:continue
            for p in directory.iterdir():
                if re.fullmatch(r"[0-9]{3,5}(?:-(?:cockpit|compass|target|star))?\.jpg",p.name) and regular_file(p):
                    yield p,Path(directory.name)/p.name,False
    for group in LOG_GROUPS:
        directory = logs / group
        for p in walk_files(directory):
            yield p, Path(group) / p.relative_to(directory), False
    for p in root.iterdir():
        if regular_file(p) and (SYSTEM_LOG.fullmatch(p.name) or p.name == "elw.txt"):
            yield p, Path("system") / p.name, True
    update = root / ".afc-updates" / "update.log"
    if regular_file(update):
        yield update, Path("updates") / update.name, True
    config = root / "configs"
    for name in CONFIG_FILES:
        p = config / name
        if regular_file(p):
            yield p, Path("learning") / name, True
    if config.is_dir():
        for p in config.glob("afc_calibration_previous-*.json"):
            if regular_file(p):
                yield p, Path("calibration") / p.name, False
    for src, dst in (("configs/afc_ahc","ahc"), ("configs/afc_star_reference","star-reference"),
                     ("debug-output","diagnostics/debug-output"), ("debug_output","diagnostics/debug_output"),
                     ("ocr_output","diagnostics/ocr_output")):
        directory = root / src
        for p in walk_files(directory):
            yield p, Path(dst) / p.relative_to(directory), False


def copy_snapshot(source, dest, sig):
    """Publish a complete file or a bounded prefix of an append-only live log."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_name("." + dest.name + "." + uuid.uuid4().hex + ".tmp")
    append = source.suffix.lower() in (".log", ".jsonl", ".txt", ".csv")
    try:
        with source.open("rb") as src, tmp.open("xb") as out:
            before = os.fstat(src.fileno())
            if (before.st_size, before.st_mtime_ns) != sig:
                return False
            remaining = before.st_size
            while remaining:
                chunk = src.read(min(1024 * 1024, remaining))
                if not chunk:
                    return False
                out.write(chunk)
                remaining -= len(chunk)
            after = os.fstat(src.fileno())
            if not append and (after.st_size, after.st_mtime_ns) != sig:
                return False
            if append and after.st_size < before.st_size:
                return False
        os.utime(tmp, ns=(before.st_atime_ns, before.st_mtime_ns))
        os.replace(tmp, dest)
        return True
    finally:
        try:
            tmp.unlink(missing_ok=True)
        except OSError:
            pass


class LogPublisher:
    def __init__(self, root=ROOT, start=True):
        self.root = Path(root).resolve()
        self.path = self.root / "configs" / "afc_log_destination.json"
        self.host = host_name()
        self.prefs = load_json(self.path)
        self.prefs.setdefault("id", uuid.uuid4().hex)
        self.prefs.setdefault("base", "")
        self.prefs.setdefault("since", time.time_ns())
        if not isinstance(self.prefs["since"],int):self.prefs["since"]=time.time_ns()
        if not isinstance(self.prefs["base"],str):self.prefs["base"]=""
        if not isinstance(self.prefs["id"],str) or not re.fullmatch(r"[a-f0-9]{32}",self.prefs["id"]):self.prefs["id"]=uuid.uuid4().hex
        self.active = dict(self.prefs)
        self.error = ""
        self.count = 0
        self.last = None
        self.status = "Waiting for first synchronization"
        self.stop = threading.Event()
        self.sent = {}
        self.thread = None
        try:
            save_json(self.path, self.prefs)
        except OSError as exc:
            self.error = str(exc)
        if start:
            self.thread = threading.Thread(target=self.run, name="AFC-log-publisher", daemon=True)
            self.thread.start()

    @property
    def target(self):
        return effective_path(self.active["base"], self.root, self.host)

    def test(self, base):
        return verify_destination(base, self.root, self.host, self.prefs["id"], claim=False)

    def configure(self, base, include_existing=False):
        dest = effective_path(base,self.root,self.host)
        base = str(dest.parent)
        changed = base.casefold() != str(normalized_base(self.prefs["base"], self.root, self.host)).casefold()
        if changed or include_existing:
            self.test(base)
        value = dict(self.prefs, base=base)
        if changed or include_existing:
            value["since"] = 0 if include_existing else time.time_ns()
        save_json(self.path, value)
        self.prefs = value
        return dest

    def cycle(self):
        dest = verify_destination(self.active["base"], self.root, self.host, self.active["id"], claim=True, write_test=False)
        errors = []
        for source, rel, live in source_files(self.root):
            if self.stop.is_set():
                break
            try:
                s = source.stat()
                if not live and max(s.st_mtime_ns, s.st_ctime_ns) < self.active["since"]:
                    continue
                sig = (s.st_size, s.st_mtime_ns)
                target = dest / rel
                # Never follow a redirected output subtree into another host's storage.
                if not is_within(target.resolve(), dest.resolve()):
                    raise ValueError("Diagnostic destination escapes host folder")
                if self.sent.get(rel) == sig:
                    continue
                if target.is_file():
                    t = target.stat()
                    if (t.st_size, t.st_mtime_ns) == sig:
                        self.sent[rel] = sig
                        continue
                if copy_snapshot(source, target, sig):
                    self.sent[rel] = sig
                    self.count += 1
            except (OSError, ValueError) as exc:
                if len(errors) < 3:
                    errors.append(str(exc))
        if errors:
            self.error = "; ".join(errors)[:400]
            self.status = "Local logs safe; synchronization incomplete, retrying"
        else:
            self.error = ""
            self.last = time.strftime("%H:%M:%S")
            self.status = "Synchronized"

    def run(self):
        while not self.stop.is_set():
            try:
                self.cycle()
            except Exception as exc:
                self.error = str(exc)[:400]
                self.status = "Local logs safe; destination unavailable, retrying"
            self.stop.wait(10)

    def close(self):
        self.stop.set()


def folder_roots():
    """Filesystem roots and explicit sync-provider shortcuts; no fixed drive filter."""
    roots = []
    def add(p):
        if not p:
            return
        p = str(Path(p).expanduser())
        if p.casefold() not in {x.casefold() for x in roots}:
            roots.append(p)
    add(Path.home())
    if os.name == "nt":
        try:
            import ctypes
            mask = ctypes.windll.kernel32.GetLogicalDrives()
            for i in range(26):
                if mask & (1 << i):
                    add(chr(65+i) + ":\\")
        except Exception:
            pass
    else:
        add("/")
    for k, v in os.environ.items():
        if k.lower().startswith("onedrive"):
            add(v)
    for var in ("APPDATA", "LOCALAPPDATA"):
        base = os.environ.get(var)
        if base:
            info = load_json(Path(base)/"Dropbox"/"info.json")
            for data in info.values():
                if isinstance(data, dict):
                    add(data.get("path"))
    return roots


class AsyncDialog:
    """Run directory enumeration and write tests off Tk; poll results on Tk."""
    def __init__(self, window):
        self.window = window
        self.pending = False

    def launch(self, fn, done):
        if self.pending:
            return False
        self.pending = True
        result = queue.Queue(1)
        def work():
            try:
                result.put((True, fn()))
            except Exception as exc:
                result.put((False, str(exc)))
        threading.Thread(target=work, daemon=True, name="AFC-folder-dialog").start()
        def poll():
            try:
                if not self.window.winfo_exists():
                    return
                ok, value = result.get_nowait()
            except queue.Empty:
                self.window.after(150, poll)
                return
            except Exception:
                return
            self.pending = False
            done(ok, value)
        self.window.after(150, poll)
        return True


def directory_browser(parent, initial, choose):
    import tkinter as tk
    from tkinter import ttk
    w = tk.Toplevel(parent)
    w.title("Log folder — AFC host")
    frame = ttk.Frame(w, padding=8)
    frame.pack(fill="both", expand=True)
    current = tk.StringVar(value=initial)
    status = tk.StringVar(value="Select a drive, cloud folder or enter a path.")
    ttk.Label(frame, text="Location on the AFC computer").pack(anchor="w")
    ttk.Entry(frame, textvariable=current, width=48).pack(fill="x")
    bar = ttk.Frame(frame); bar.pack(fill="x")
    listing = tk.Listbox(frame, height=8, width=48, exportselection=False)
    scroll = ttk.Scrollbar(frame, orient="vertical", command=listing.yview)
    listing.configure(yscrollcommand=scroll.set)
    scroll.pack(side="right", fill="y")
    listing.pack(fill="both", expand=True)
    pages = []; page = [0]; mode = ["dirs"]
    runner = AsyncDialog(w)
    def render():
        listing.delete(0, "end")
        for p in pages[page[0]*200:(page[0]+1)*200]:
            listing.insert("end", p)
        status.set("%s — %d directories; page %d/%d" % (current.get(), len(pages), page[0]+1, max(1,(len(pages)+199)//200)))
    def show_paths(paths, location, kind):
        pages[:] = paths; page[0] = 0; mode[0] = kind
        if location:
            current.set(location)
        render()
    def roots():
        if runner.launch(folder_roots, lambda ok,v: show_paths(v,None,"roots") if ok else status.set(v)):
            status.set("Reading drive and cloud locations…")
    def read():
        value = current.get()
        def work():
            p = Path(os.path.expandvars(value.strip().strip('"'))).expanduser()
            if not p.is_absolute():
                raise ValueError("Enter an absolute path on the AFC host")
            p = Path(os.path.abspath(p))
            names = []
            with os.scandir(p) as scan:
                for e in scan:
                    try:
                        if e.is_dir(follow_symlinks=True):
                            names.append(e.name)
                    except OSError:
                        continue
            return str(p), sorted(names,key=str.casefold)
        def done(ok,v):
            if ok:
                show_paths(v[1],v[0],"dirs")
            else:
                status.set(v)
        if runner.launch(work,done):
            status.set("Reading folders…")
    def open_selected():
        s = listing.curselection()
        if not s:
            return
        name = listing.get(s[0])
        current.set(name if mode[0]=="roots" else str(Path(current.get())/name))
        read()
    def up():
        current.set(str(Path(current.get()).parent)); read()
    def step(n):
        page[0] = max(0,min(max(0,(len(pages)-1)//200),page[0]+n));render()
    ttk.Button(bar,text="Drives / cloud",command=roots).pack(side="left")
    ttk.Button(bar,text="Show",command=read).pack(side="left")
    ttk.Button(bar,text="Up",command=up).pack(side="left")
    ttk.Button(bar,text="Open selected",command=open_selected).pack(side="left")
    footer = ttk.Frame(frame);footer.pack(fill="x")
    ttk.Button(footer,text="Previous page",command=lambda:step(-1)).pack(side="left")
    ttk.Button(footer,text="Next page",command=lambda:step(1)).pack(side="left")
    ttk.Button(footer,text="Use this folder",command=lambda:(choose(current.get()),w.destroy())).pack(side="right")
    ttk.Label(frame,textvariable=status,wraplength=390).pack(fill="x")
    listing.bind("<Double-Button-1>",lambda e:open_selected())
    roots()
    return w


def open_settings(gui):
    import tkinter as tk
    from tkinter import ttk, filedialog
    prior = getattr(gui,"program_settings_window",None)
    if prior is not None and prior.winfo_exists():
        prior.deiconify();prior.lift();return
    pub = gui.log_publisher
    w = tk.Toplevel(gui.root)
    gui.program_settings_window = w
    w.title("AFC — Program settings")
    frame=ttk.Frame(w,padding=10);frame.pack(fill="both",expand=True)
    nb=ttk.Notebook(frame);nb.pack(fill="both",expand=True)
    general=ttk.Frame(nb,padding=8);logs=ttk.Frame(nb,padding=8)
    nb.add(general,text="Allgemein");nb.add(logs,text="Logdateien");nb.select(logs)
    remember=tk.BooleanVar(value=window_preferences().get("remember",True))
    ttk.Checkbutton(general,text="Letzte normale Fenstergröße und Position merken",variable=remember).pack(anchor="w")
    ttk.Label(general,text="Start im normalen Fenstermodus. Maximieren bleibt möglich.",wraplength=400).pack(anchor="w")
    path=tk.StringVar(value=str(normalized_base(pub.prefs["base"],pub.root,pub.host)))
    preview=tk.StringVar()
    include=tk.BooleanVar(value=False)
    status=tk.StringVar()
    result=tk.StringVar()
    def update_preview(*args):
        try:preview.set(str(effective_path(path.get(),pub.root,pub.host)))
        except Exception as exc:preview.set(str(exc))
    path.trace_add("write",update_preview);update_preview()
    ttk.Label(logs,text="Basisordner für alle Diagnosekopien").pack(anchor="w")
    ttk.Entry(logs,textvariable=path,width=52).pack(fill="x")
    bar=ttk.Frame(logs);bar.pack(fill="x")
    def native():
        value=filedialog.askdirectory(parent=w,title="Logordner auswählen",initialdir=path.get() or str(pub.root),mustexist=True)
        if value:path.set(value)
    ttk.Button(bar,text="Durchsuchen",command=native).pack(side="left")
    ttk.Button(bar,text="Laufwerke / Cloud",command=lambda:directory_browser(w,path.get(),path.set)).pack(side="left")
    ttk.Button(bar,text="Standard",command=lambda:path.set(str(pub.root/"logs"))).pack(side="left")
    ttk.Label(logs,text="Hostname: "+pub.host).pack(anchor="w")
    ttk.Label(logs,text="Effektiver Zielpfad:",).pack(anchor="w")
    ttk.Label(logs,textvariable=preview,wraplength=430).pack(anchor="w",fill="x")
    ttk.Checkbutton(logs,text="Vorhandene Archive und ältere Diagnosebilder mitkopieren",variable=include).pack(anchor="w")
    ttk.Label(logs,text="Lokale Originale bleiben erhalten; Web-Downloads bleiben unverändert. Cloud-Zielwechsel nach Neustart. Diagnosekopien können private Flugdaten enthalten.",wraplength=430).pack(anchor="w")
    ttk.Separator(logs).pack(fill="x",pady=4)
    photos=gui.departure_photos
    photo_enabled=tk.BooleanVar(value=photos.enabled)
    photo_status=tk.StringVar()
    def toggle_photos():
        try:photos.configure(photo_enabled.get())
        except Exception as exc:
            photo_enabled.set(photos.enabled)
            result.set("Fotofunktion: "+str(exc))
    ttk.Checkbutton(logs,text="Trainingsfotos bei FSD-Ladung (WGC)",variable=photo_enabled,command=toggle_photos).pack(anchor="w")
    ttk.Label(logs,textvariable=photo_status,wraplength=430).pack(fill="x")
    limits=ttk.Frame(logs);limits.pack(fill='x')
    max_photos=tk.StringVar(value=str(photos.limit_images))
    max_mib=tk.StringVar(value=str(photos.limit_bytes//1024**2))
    ttk.Label(limits,text='Max. Fotos (0=unbegrenzt)').grid(row=0,column=0,sticky='w')
    ttk.Entry(limits,textvariable=max_photos,width=9).grid(row=0,column=1)
    ttk.Label(limits,text='Max. MiB (0=unbegrenzt)').grid(row=1,column=0,sticky='w')
    ttk.Entry(limits,textvariable=max_mib,width=9).grid(row=1,column=1)
    def apply_photo_limits():
        try:
            n=int(max_photos.get());m=int(max_mib.get())
            if n<0 or m<0:raise ValueError('Nichtnegative Ganzzahlen erforderlich')
            photos.configure(photo_enabled.get(),n,m*1024**2)
            result.set('Fotolimits gespeichert')
        except Exception as exc:result.set('Fotolimits: '+str(exc))
    ttk.Button(limits,text='Übernehmen',command=apply_photo_limits).grid(row=2,column=1)
    ttk.Label(logs,text='Original-PNG + JSON, logs/vision-training. Keine automatische Löschung.',wraplength=430).pack(anchor='w')
    ttk.Label(logs,textvariable=status,wraplength=430).pack(fill="x")
    ttk.Label(logs,textvariable=result,wraplength=430).pack(fill="x")
    runner=AsyncDialog(w)
    def refresh():
        try:
            if not w.winfo_exists():return
            status.set("Aktiv: "+str(pub.target)+"\n"+pub.status+" | "+str(pub.count)+" kopiert"+("\n"+pub.error if pub.error else ""))
            photo_status.set(photos.status+' | %d Fotos / %.1f MiB | %d neu'%(photos.total,photos.used/1024**2,photos.saved))
            w.after(1000,refresh)
        except tk.TclError:pass
    def test():
        value=path.get()
        if runner.launch(lambda:pub.test(value),lambda ok,v:result.set(("Schreibtest erfolgreich: " if ok else "Schreibtest fehlgeschlagen: ")+str(v))):
            result.set("Schreibtest läuft…")
    def apply():
        value=path.get(); old=include.get(); keep=remember.get()
        def work():
            dest=pub.configure(value,old)
            set_remember(keep)
            return dest
        def done(ok,v):
            result.set(("Gespeichert. Ziel nach Neustart: " if ok else "Nicht gespeichert: ")+str(v))
            if ok:
                include.set(False)
                path.set(str(v.parent))
        if runner.launch(work,done):
            result.set("Prüfe und speichere…")
    buttons=ttk.Frame(logs);buttons.pack(fill="x")
    ttk.Button(buttons,text="Schreibzugriff testen",command=test).pack(side="left")
    def open_folder():
        from EDAPCapture import idle
        if w.state()=="withdrawn" or not idle(gui.ed_ap):
            result.set("Ordnerpfad: "+str(pub.target)+" (Explorer nur lokal im Leerlauf)")
            return
        target=str(pub.target)
        def work():
            if not hasattr(os,"startfile"):raise OSError("Only available on Windows")
            os.startfile(target)
            return target
        runner.launch(work,lambda ok,v:result.set(str(v) if ok else "Ordner nicht verfügbar: "+str(v)))
    ttk.Button(buttons,text="Ordner auf Host öffnen",command=open_folder).pack(side="left")
    bottom=ttk.Frame(frame);bottom.pack(fill="x",pady=(6,0))
    ttk.Button(bottom,text="Übernehmen",command=apply).pack(side="right")
    ttk.Button(bottom,text="Schließen",command=w.destroy).pack(side="right")
    refresh()
