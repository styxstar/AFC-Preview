import hashlib
import json
import pathlib
import shutil
import sys
import tempfile
import zipfile
import importlib.util
root = pathlib.Path(sys.argv[1]).resolve()
archive = pathlib.Path(sys.argv[2]).resolve()
expected = pathlib.Path(str(archive) + ".sha256").read_text(encoding="utf-8-sig").split()[0].lower()
if hashlib.sha256(archive.read_bytes()).hexdigest() != expected:
    raise SystemExit("SHA256 mismatch")
with zipfile.ZipFile(archive) as z:
    gui = (root / "EDAPGui.py").read_text(encoding="utf-8-sig")
    if "AFC 0.1.14 (" not in gui:
        raise SystemExit("Expected AFC 0.1.14 installation")
    with tempfile.TemporaryDirectory() as temp:
        script = pathlib.Path(temp) / "EDAPUpdater.py"
        script.write_bytes(z.read("EDAPUpdater.py"))
        spec = importlib.util.spec_from_file_location("afc_bootstrap", script)
        updater = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(updater)
        state = root / updater.STATE
        state.mkdir(exist_ok=True)
        lock = state / "worker.lock"
        with lock.open("x"):
            pass
        if True:
            try:
                if (state / "pending.json").exists():
                    raise RuntimeError("Interrupted update must be recovered first")
                work = pathlib.Path(tempfile.mkdtemp(prefix="stage-", dir=state))
                stage = work / "files"
                stage.mkdir()
                paths = updater.validate(archive, stage, "v0.1.15")
                (work / "manifest.json").write_text(json.dumps(paths), encoding="utf-8")
                updater.atomic_copy(script, state / "runner.py")
                updater.install(root, work)
                shutil.rmtree(work, ignore_errors=True)
            finally:
                lock.unlink()
print("AFC 0.1.15 installed. Previous program files backed up.")
