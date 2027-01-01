"""Extract a verified release into a new installation. No personal configs."""
import hashlib
import importlib.util
import pathlib
import re
import shutil
import sys
import tempfile
import zipfile

def extract(work, root, tag):
    work, root = pathlib.Path(work).resolve(), pathlib.Path(root).resolve()
    if not root.is_dir() or any(p.name != 'AFC-install.log' for p in root.iterdir()):
        raise ValueError('Destination must be empty apart from setup log')
    archive = work / 'AFC-update.zip'
    expected = (work / 'AFC-update.zip.sha256').read_text(encoding='utf-8-sig').split()[0].lower()
    if not re.fullmatch(r'[0-9a-f]{64}', expected) or hashlib.sha256(archive.read_bytes()).hexdigest() != expected:
        raise ValueError('SHA256 mismatch')
    with tempfile.TemporaryDirectory() as tmp:
        stage = pathlib.Path(tmp) / 'stage'
        stage.mkdir()
        script = pathlib.Path(tmp) / 'EDAPUpdater.py'
        with zipfile.ZipFile(archive) as z:
            script.write_bytes(z.read('EDAPUpdater.py'))
        spec = importlib.util.spec_from_file_location('afc_installer_updater', script)
        updater = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(updater)
        paths = updater.validate(archive, stage, tag)
        required = {'EDAPGui.py','requirements.txt','Start-AFC.bat','EDAPUpdater.py','Yolo/compass-model/weights/best.pt','Yolo/target-model/weights/best.pt'}
        if not required <= set(paths):
            raise ValueError('Release files missing')
        for name in paths:
            target = updater.safe_target(root, name)
            if target.exists():
                raise ValueError('Refusing to overwrite existing file: '+name)
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(updater.safe_target(stage,name), target)
    print('Verified source and model files extracted.')

if __name__ == '__main__':
    extract(*sys.argv[1:])
