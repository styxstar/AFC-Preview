"""Private, relocatable CPython for F7. No PATH search, pip or global install."""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path, PureWindowsPath
import shutil
import subprocess
import tempfile
import zipfile

from AFC2Registry import verify_checksum
from AFC2Survey import check_core, data_dir

EDITION = "F7-win64-312-r1"
ASSET = "AFC-VSS-" + EDITION + ".zip"
PYTHON = "python-3.12.10-embed-amd64.zip"
PYTHON_SHA = "4acbed6dd1c744b0376e3b1cf57ce906f9dc9e95e68824584c8099a63025a3c3"


def extract(archive, directory):
    # All incoming files have already been checked against immutable package
    # hashes. Never create executable search paths outside the private tree.
    with zipfile.ZipFile(archive) as source:
        for entry in source.infolist():
            part = PureWindowsPath(entry.filename)
            if (part.drive or part.root or ".." in part.parts or part.is_reserved()
                    or ":" in entry.filename or "\\" in entry.filename
                    or any(p.endswith((" ", ".")) for p in part.parts)):
                raise ValueError("Unzulässiger Laufzeitpfad")
            if entry.is_dir():
                continue
            dest = directory.joinpath(*part.parts)
            dest.parent.mkdir(parents=True, exist_ok=True)
            with source.open(entry) as src, dest.open("xb") as out:
                shutil.copyfileobj(src, out, length=1024 * 1024)


def check(exe, module):
    gui=exe.with_name("pythonw.exe")
    if not gui.is_file() or gui.resolve()!=gui:
        raise RuntimeError("Fehlender Windows-Interpreter für VSS")
    probe = (
        "import sys;sys.path[:0]=sys.argv[1:];"
        "import sqlite3, multiprocessing, numpy, scipy, av, cv2, PIL, windows_capture, proctap;"
        "from vssb.sensors.hearing import interpreter;"
        "import vssb.brain,vssb.session,vssb.classroom,vssb.identity;"
        "from vssb import __version__;assert __version__=='0.2.0-b7+f7' and interpreter();"
        "import VSSWorker,VSSBrain,VSSLive,VSSStudy;print('F7 OK')"
    )
    result = subprocess.run([str(exe), "-I", "-B", "-X", "utf8", "-c", probe, str(module), str(module.parents[1])],
                            cwd=module, capture_output=True, timeout=120, text=True, encoding="utf-8",
                            errors="replace", creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    if result.returncode or "F7 OK" not in result.stdout:
        raise RuntimeError("VSS-Laufzeitprüfung fehlgeschlagen · " + (result.stderr or result.stdout)[-1400:])


def install(root, module, archive):
    if os.name != "nt":
        raise RuntimeError("VSS benötigt Windows x64")
    root, module = Path(root).resolve(), Path(module).resolve()
    check_core(root, storage=False, module=module)
    base = data_dir(root)
    if base.resolve() != base:
        raise ValueError("Ungültiges VSS-Datenverzeichnis")
    base.mkdir(exist_ok=True)
    dest = base / EDITION
    if dest.exists():
        if dest.resolve() != dest:
            raise ValueError("Umleitung der VSS-Laufzeit")
        return check(dest / "Scripts/python.exe", module)
    verify_checksum(archive)
    expected = json.loads((module / "docs/Laufzeit.json").read_bytes())
    expected[PYTHON] = PYTHON_SHA
    with tempfile.TemporaryDirectory(prefix="runtime-", dir=base) as tmp:
        stage = Path(tmp) / "runtime"
        scripts = stage / "Scripts"
        lib = stage / "Lib/site-packages"
        with zipfile.ZipFile(archive) as source:
            names = source.namelist()
            if len(names) != len(expected) or set(names) != set(expected):
                raise ValueError("Laufzeitlieferung unvollständig oder fremd")
            for name, sha in expected.items():
                if source.getinfo(name).file_size > 100_000_000:
                    raise ValueError("Unerwartete Größe " + name)
                path = Path(tmp) / name
                with source.open(name) as src, path.open("xb") as out:
                    shutil.copyfileobj(src, out, length=1024 * 1024)
                with path.open("rb") as f:
                    if hashlib.file_digest(f, "sha256").hexdigest() != sha:
                        raise ValueError("Laufzeit-Prüfsumme " + name)
                extract(path, scripts if name == PYTHON else lib)
        # Keep the embeddable distribution isolated. Resolve the host relative
        # to the final executable, never an old installation or user profile.
        pth = scripts / "python312._pth"
        prefix = "python312.zip\n.\n../Lib/site-packages\n"
        pth.write_text(prefix, encoding="ascii")
        check(scripts / "python.exe", module)
        stage.rename(dest)
        try:
            check(dest / "Scripts/python.exe", module)
        except BaseException:
            dest.rename(stage)
            raise
