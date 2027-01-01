"""Official GitHub packages. A download never grants input or installs itself."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import re
import shutil
import tempfile
import zipfile

from AFC2Upgrade import REPO, alpha, latest, state_dir, verify
from AFC2Registry import validate_archive
from EDAPUpdater import gh, version

TYPES={"SRS":"afc.star-recovery-test","VSS":"afc.vss","FC":"afc.navigation"}
INFO="docs/AFC2-release.json"
INDEX="AFC-packages.json"


def download_file(root, tag, filename, sha=None):
    if not (re.fullmatch(r"v2\.0\.0-alpha\.\d+|(?:vss|srs|fc)-\d+\.\d+\.\d+",tag)
            and re.fullmatch(r"AFC-[a-zA-Z0-9._-]{1,91}\.(?:json|zip)",filename)):
        raise ValueError("Unzulässige Paketbezeichnung")
    folder=Path(tempfile.mkdtemp(prefix="download-",dir=state_dir(root)))
    try:
        gh("release","download",tag,"--repo",REPO,"--pattern",filename,
           "--pattern",filename+".sha256","--dir",str(folder))
        path=folder/filename
        verify(path)
        if sha is not None and checksum(path)!=sha:
            raise ValueError("Paket weicht vom geprüften Freigabeverzeichnis ab")
        return path
    except BaseException:
        shutil.rmtree(folder,ignore_errors=True)
        raise


def checksum(path):
    with path.open("rb") as fp:
        return hashlib.file_digest(fp,"sha256").hexdigest()


def read_index(root,tag):
    path=download_file(root,tag,INDEX)
    try:
        if path.stat().st_size>100_000:
            raise ValueError("Paketverzeichnis zu groß")
        data=json.loads(path.read_bytes())
        if (data.get("protocol")!=1 or data.get("tag")!=tag
                or not re.fullmatch(r"[a-f0-9]{40}",data.get("commit",""))):
            raise ValueError("Ungültiges Freigabeverzeichnis")
        return data
    finally:
        shutil.rmtree(path.parent,ignore_errors=True)


def entry(data, name):
    item=data["packages"][name]
    number=item["version"]
    if name in TYPES:
        version(number)
        expected="AFC-"+name+"-"+number+".zip"
    elif name=="AFC":
        if "v"+number!=data["tag"]:
            raise ValueError("AFC-Version und Tag stimmen nicht überein")
        expected="AFC-update.zip"
    elif name=="runtime":
        from AFC2VSSRuntime import ASSET
        expected=ASSET
    else:
        raise ValueError("Unbekanntes Modul")
    if item["file"]!=expected or not re.fullmatch("[0-9a-f]{64}",item["sha256"]):
        raise ValueError("Ungültige Paketreferenz")
    return dict(item,tag=data["tag"],commit=data["commit"],name=name)


def check_update(root, installed):
    tag=latest()
    if alpha(tag)<=alpha(installed):
        return None
    update=entry(read_index(root,tag),"AFC")
    if alpha(update["minimum"])>alpha(installed) or (
            "maximum" in update and alpha(installed)>alpha(update["maximum"])):
        raise ValueError("Die installierte AFC-Version passt nicht zum angebotenen Update · "+tag)
    if not isinstance(update.get("changes"),str) or not update["changes"].strip():
        raise ValueError("Änderungshinweise fehlen · "+tag)
    return update


def check_module(root, name, installed):
    if name not in TYPES:
        raise ValueError("Unbekannte Modulfamilie")
    # Prefer the highest compatible package, including separately published
    # module releases. Drafts and unpublished tree contents never qualify.
    rows=json.loads(gh("release","list","--repo",REPO,"--limit","100","--json","tagName,isDraft"))
    tags=[r["tagName"] for r in rows if r.get("isDraft") is False]
    alphas=[t for t in tags if re.fullmatch(r"v2\.0\.0-alpha\.\d+",t)
            and 49<=alpha(t)<=alpha(installed)]
    extra=[t for t in tags if re.fullmatch(name.lower()+r"-\d+\.\d+\.\d+",t)
           and not (name=="SRS" and version(t.split("-",1)[1])<(0,1,18))]
    offers=[]
    for tag in ([max(alphas,key=alpha)] if alphas else [])+sorted(extra,key=lambda t:version(t.split("-",1)[1]),reverse=True):
        data=read_index(root,tag)
        if name not in data["packages"]:
            continue
        item=entry(data,name)
        if tag in extra and tag!=name.lower()+"-"+item["version"]:
            raise ValueError("Versionskonflikt im Modulrelease")
        if alpha(item["minimum"])<=alpha(installed) and (
            "maximum" not in item or alpha(installed)<=alpha(item["maximum"])):
            if name=="VSS":
                item["runtime"]=entry(data,"runtime")
            offers.append(item)
            if tag in extra:
                break
    if not offers:
        raise ValueError("Kein kompatibles freigegebenes Modul gefunden")
    return max(offers,key=lambda item:version(item["version"]))


def check_origin(folder,offer):
    info=json.loads((folder/INFO).read_bytes())
    for k in ("tag","commit","version","name"):
        if info.get(k)!=offer[k]:
            raise ValueError("Quellstand oder Versionskennung passt nicht zum Angebot")
    return info


def fetch(root,offer):
    path=download_file(root,offer["tag"],offer["file"],offer["sha256"])
    try:
        with zipfile.ZipFile(path) as src:
            if src.getinfo(INFO).file_size>100_000:
                raise ValueError("Releaseangaben zu groß")
            info=json.loads(src.read(INFO))
            if any(info.get(k)!=offer[k] for k in ("tag","commit","version","name")):
                raise ValueError("Falsche Releasezuordnung")
        if offer["name"]=="VSS":
            from AFC2VSSRuntime import install, EDITION
            from AFC2Survey import data_dir
            if not (data_dir(root)/EDITION/"Scripts/python.exe").is_file():
                runtime=offer["runtime"]
                bundle=download_file(root,runtime["tag"],runtime["file"],runtime["sha256"])
                try:
                    with tempfile.TemporaryDirectory(dir=state_dir(root)) as d:
                        stage=Path(d)
                        m,_=validate_archive(path,stage)
                        if m["type"]!=TYPES["VSS"] or m["version"]!=offer["version"]:
                            raise ValueError("Ungültiges VSS-Modul")
                        install(root,stage,bundle)
                finally:
                    shutil.rmtree(bundle.parent,ignore_errors=True)
        return path
    except BaseException:
        shutil.rmtree(path.parent,ignore_errors=True)
        raise
