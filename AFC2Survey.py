"""AFC 2.0 Alpha 52 · optional VSS handover contract, version 1.

Only the hosting module knows the scientific API. The supervisor and the
navigation FC agree about flight state, permission, and the original visit.
All parameters are local, without a saved permission to fly.
"""
from __future__ import annotations

import hashlib
import json
import math
import os
from pathlib import Path
import re
import time

TYPE = "afc.vss"
SLOT = "VSS"
PROTOCOL = 1
MODULE = "0.2.3"
ENTITY = "0.2.0-b7+f7"
ROOT = Path(__file__).resolve().parent
DEFAULTS = dict(enabled=False, cruise=60.0, settle=5.0, audio=True,
                learning=True, research=False, auto_focus=False,
                resume=False, resume_delay=10., sco=False, sco_duration=15.)
STATUS = Path.home() / "Saved Games" / "Frontier Developments" / "Elite Dangerous" / "Status.json"
REQUIRED = (1 << 4) | (1 << 24)  # Supercruise, InMainShip
UNSAFE = sum(1 << n for n in (0, 1, 11, 17, 19, 20, 22, 23, 25, 26, 30))
UNSAFE2 = sum(1 << n for n in (0, 1, 2, 14, 17, 18, 19, 20, 21))


def finite(x):
    return ((type(x) is int and x.bit_length() < 1024)
            or (type(x) is float and math.isfinite(x)))


def fresh(data, seconds=4., now=None):
    value = data.get("at") if isinstance(data, dict) else None
    return finite(value) and 0 <= (time.time() if now is None else now) - value <= seconds


def integrated(m):
    return bool(m and m.get("type") == TYPE and m.get("vss_contract") == PROTOCOL
                and m.get("handover_contract") == "afc.survey.v1"
                and re.fullmatch(r"0\.2\.\d+",str(m.get("version"))) and m.get("entity") == ENTITY
                and not m.get("handover_modes") and m.get("entrypoint") == "VSSWorker.py")


def installed(supervisor):
    if SLOT not in supervisor.slot_ids:
        return False
    try:
        return integrated(supervisor.module(SLOT))
    except (OSError, KeyError, TypeError, ValueError):
        return False


def data_dir(root):
    # Outside all replaceable FCs. Unloading VSS must not delete its records.
    return Path(root) / "afc2-vss"


def options(raw):
    if not isinstance(raw, dict) or set(raw) - DEFAULTS.keys():
        raise ValueError("Unbekannte VSS-Konfiguration")
    cfg = {**DEFAULTS, **raw}
    for key, default in DEFAULTS.items():
        value = cfg[key]
        if isinstance(default, bool):
            if type(value) is not bool:
                raise ValueError("Ungültige VSS-Option " + key)
        elif not finite(value) or value < 0:
            raise ValueError("Nichtnegative Sekunden für " + key + " erforderlich")
        else:
            cfg[key] = float(value)
    if cfg["sco_duration"] <= 0:
        raise ValueError("Positive SCO-Dauer erforderlich")
    return cfg


RESUME_OPTIONS = frozenset(("resume", "resume_delay", "auto_focus", "sco", "sco_duration"))


def load(root):
    # The published 51 rejects unknown keys in settings.json. Keep its file
    # directly usable after a rollback and honour later changes by either host.
    raw = {}
    for name, keys in (("settings.json", DEFAULTS.keys() - RESUME_OPTIONS),
                       ("handover-settings.json", RESUME_OPTIONS)):
        try:
            values = json.loads((data_dir(root) / name).read_bytes())
        except FileNotFoundError:
            continue
        if not isinstance(values, dict) or set(values) - keys:
            raise ValueError("Unbekannte VSS-Konfiguration · " + name)
        raw.update(values)
    return options(raw)


def save(root, raw):
    from AFC2Control import atomic
    cfg = options(raw)
    folder = data_dir(root)
    folder.mkdir(exist_ok=True)
    # No store on upgrade, no permission, ticket or queued action on disk.
    # Publish the opt-ins last. A failed write must never silently enable one.
    core = {k:v for k,v in cfg.items() if k not in RESUME_OPTIONS}
    advanced = {k:v for k,v in cfg.items() if k in RESUME_OPTIONS}
    base = folder / "settings.json"
    try:
        existing = json.loads(base.read_bytes())
        options(existing)
    except (ValueError, FileNotFoundError):
        existing = None
    if existing != core:
        atomic(base, core)
    atomic(folder / "handover-settings.json", advanced)
    return cfg


def core(root):
    return Path(root).resolve()/"flight-computers"/SLOT


def local_path(root,raw):
    if not isinstance(raw,str) or not raw.strip() or "\0" in raw or raw.startswith(("\\\\","//")):
        raise ValueError("Lokalen Gehirnordner auswählen")
    p=Path(raw)
    if p.drive and not p.is_absolute():
        raise ValueError("Laufwerk ohne Pfad")
    path=Path(os.path.abspath(p if p.is_absolute() else Path(root)/p))
    base=Path(root).resolve()
    from AFC2VSSRuntime import EDITION
    for folder in (base/"flight-computers",base/"venv",base/".afc2-updates",
                   data_dir(base)/"Laufzeit",data_dir(base)/EDITION):
        if path.is_relative_to(folder) or folder.is_relative_to(path):
            raise ValueError("Lernbestand getrennt von Programmdateien ablegen")
    if not path.name or path.resolve()!=path:
        raise ValueError("Umgeleiteter Datenpfad")
    if os.name=="nt":
        import ctypes
        if ctypes.windll.kernel32.GetDriveTypeW(str(path.anchor)) not in (2,3):
            raise ValueError("Lokales SSD- oder HDD-Laufwerk erforderlich")
    return path


def home(root):
    root=Path(root).resolve()
    try:
        cfg=json.loads((data_dir(root)/"Ort.json").read_bytes())
    except FileNotFoundError:
        cfg=dict(protocol=1,folder="afc2-vss/Gehirn")
    if cfg.get("protocol")!=1:
        raise ValueError("Unbekannte Speicherzuordnung")
    path=local_path(root,cfg.get("folder"))
    shared_school(root,path)
    return path


def shared_school(root,folder):
    # A previous laboratory does not know this lock. It must not be used as
    # a writer to an allegedly exclusive store. A standalone AFC needs no lab.
    lab=Path(folder).parent
    if not (lab/"Entity.py").is_file() and not (lab/"vssb").exists():
        return
    stamp=json.loads((core(root)/"docs"/"F7.json").read_bytes())
    for name in ("Entity.py","Basis.py","vssb/occupancy.py"):
        file=lab/name
        expected=stamp.get("school",{}).get(name)
        if (not expected or not file.is_file() or file.resolve()!=file or
                hashlib.sha256(file.read_bytes()).hexdigest()!=expected):
            raise ValueError("Gemeinsamer F7-Zugriff erfordert den passenden Schulspeicherschutz.")


def point(root,folder,*,empty=False):
    from AFC2Control import atomic
    path=local_path(root,str(folder))
    shared_school(root,path)
    if not (empty and path.is_dir() and not any(path.iterdir())):
        check_memory(path)
    try:where=os.path.relpath(path,root)
    except ValueError:where=str(path)
    data_dir(root).mkdir(exist_ok=True)
    atomic(data_dir(root)/"Ort.json",dict(protocol=1,folder=where))
    return path


def interpreter(root):
    # The AFC runtime is separate from the nav worker and the school.
    from AFC2VSSRuntime import EDITION
    base=data_dir(root)
    edition=EDITION if (base/EDITION).exists() else "Laufzeit"
    exe=base/edition/"Scripts"/"python.exe"
    if not exe.is_file() or exe.resolve()!=exe:
        raise RuntimeError("Die lokale VSS-Laufzeit fehlt. VSS einrichten.")
    return exe


def check_memory(folder):
    db=folder/"Erlebnisse.sqlite3"
    if not db.is_file() or db.resolve()!=db or not db.stat().st_size:
        raise ValueError("F7-Gehirn auswählen oder importieren. Kein Start mit leerem Gedächtnis.")
    active=folder/"Basis"/"aktiv.txt"
    name=active.read_text("ascii").strip()
    if not re.fullmatch("[0-9a-f]{64}", name):
        raise ValueError("Identität der persönlichen Basis fehlt")
    seed=active.with_name(name+".json")
    if (active.resolve()!=active or seed.resolve()!=seed or
            hashlib.sha256(seed.read_bytes()).hexdigest()!=name):
        raise ValueError("Die persönliche Basis fehlt oder ist beschädigt")
    return name


def program_payload(root,folder,manifest):
    # The VSS namespace never widens the accepted payload for unrelated FCs.
    if manifest["type"]!=TYPE:
        if (folder/"vssb").exists():
            raise ValueError("VSS-Kern in einem fremden Modul")
        return
    if not integrated(manifest):
        raise ValueError("Incompatible VSS module contract")
    check_core(root,storage=False,module=folder)


def check_core(root, *, storage=True, module=None):
    base=Path(module) if module is not None else core(root)
    files = ("VSSWorker.py","VSSBrain.py","VSSLive.py","VSSStudy.py","VSSPhases.py","VSSRuntime.py",
             "VSS-REGELBUCH.md","docs/F7.json","docs/Laufzeit.json")
    descriptor = base / "docs" / "AFC-module.json"
    if descriptor.is_file():
        version = json.loads(descriptor.read_bytes()).get("version")
        if re.fullmatch(r"0\.2\.\d+",str(version)) and int(version.split(".")[2]) >= 3:
            files += ("VSSLease.py","VSSPreparation.py")
    for rel in files:
        item=base/rel
        if not item.is_file() or item.resolve()!=item or not item.stat().st_size:
            raise ValueError("Unvollständige VSS-Lieferung · "+rel)
    raw=(base/"docs"/"F7.json").read_bytes()
    if (hashlib.sha256(raw).hexdigest()!="f344035a865eedb9d4135823b87169bee99e33602b8dd319ae3fe71665d63121"
            or hashlib.sha256((base/"docs"/"Laufzeit.json").read_bytes()).hexdigest()!="99e3152691dac813a45178b9e855b49e0c4f5ceffd4a9e0283d68594693a19bf"):
        raise ValueError("Andere F7- oder Laufzeitgrundlage. Passendes Gesamtpaket erforderlich.")
    contract=json.loads(raw)
    if (contract.get("version")!=ENTITY or contract.get("protocol")!=PROTOCOL or
            contract.get("schema")!=1 or not contract.get("sources")):
        raise ValueError("VSS und F7 passen nicht zusammen")
    required={p.relative_to(base).as_posix() for p in (base/"vssb").rglob("*.py")}
    required.add("requirements.txt")
    if required!=set(contract["sources"]):
        raise ValueError("Unvollständiger oder anderer F7-Programmstand")
    for rel in sorted(required):
        path=base/rel
        if path.resolve(strict=True)!=path or hashlib.sha256(path.read_bytes()).hexdigest()!=contract["sources"][rel]:
            raise ValueError("Abweichende F7-Datei "+rel)
    if storage:check_memory(home(root))
    return base


def current(file, birth=0):
    """Status may be unchanged for minutes. Check the process epoch, not age."""
    try:
        path = Path(file)
        with path.open("rb") as stream:
            if os.fstat(stream.fileno()).st_mtime < birth:
                return None
            value = json.load(stream)
        if (isinstance(value, dict) and value.get("event") == "Status"
                and all(type(value.get(k)) is int for k in ("GuiFocus", "Flags"))
                and type(value.get("Flags2", 0)) is int):
            return value
    except (ValueError, OSError):
        pass
    return None


def problem(status, view=None):
    if not status:
        return "Status.json momentan nicht lesbar"
    flags = status.get("Flags")
    second = status.get("Flags2", 0)
    if (type(flags) is not int or type(second) is not int or
            type(status.get("GuiFocus")) is not int):
        return "Unvollständiger Spielstatus"
    if flags & REQUIRED != REQUIRED:
        return "Supercruise oder Hauptschiff verlassen"
    if flags & UNSAFE or second & UNSAFE2:
        return "Unsicherer Flugzustand"
    if view is not None and status["GuiFocus"] != view:
        return "Andere Ansicht"
    return ""


def same_course(status, route):
    if not isinstance(status, dict):
        return False
    destination = status.get("Destination") or {}
    if not isinstance(destination, dict):
        return False
    target = route["next"]
    if target:
        return destination.get("Name") == target and (
            route.get("next_address") is None or destination.get("System") == route["next_address"])
    # The final stop has no further FSD target. Never adopt a new selection.
    return (destination.get("Name"), destination.get("System")) == (
        route.get("selection"), route.get("next_address"))


def _visit(ap):
    snapshot = getattr(type(ap.jn), "visit_snapshot", None)
    if snapshot is not None:
        return ap.jn.visit_snapshot()
    return dict(ap.jn.ship_state())


def route_at(ap):
    return _route(ap, _visit(ap), ap.afc.early.status())


def _route(ap, ship, state):
    target = ship.get("target") or None
    destination = (state or {}).get("Destination") or {}
    return dict(mission=ap.alpha_mission_id, system=ship.get("cur_star_system"),
                address=ship.get("afc_arrival_address"), arrival=ship.get("afc_arrival_epoch"),
                next=target, selection=destination.get("Name"), next_address=destination.get("System"),
                pilot=hashlib.sha256(str(ship.get("afc_commander") or "").casefold().encode()).hexdigest(),
                ship=ship.get("type"), ship_id=ship.get("ship_id"))


def resume_identity(route):
    return (route.get("resume") is True and route.get("start_event") in ("Location","FSDJump")
            and bool(route.get("next")) and type(route.get("next_address")) is int
            and route["next_address"] > 0 and route["next_address"] != route["address"]
            and finite(route.get("target_at"))
            and (route["target_at"] >= route["arrival"] if "jump_at" not in route else
                 route["start_event"] == "FSDJump" and finite(route["jump_at"])
                 and 0 < route["jump_at"] <= route["target_at"] <= route["arrival"])
            and finite(route.get("discovery_at")) and route["discovery_at"] >= route["arrival"]
            and type(route.get("total")) is int and route["total"] >= 0
            and "honk_attempt" not in route)


def offer_matches(req, route, allow_resume):
    if not valid_route(route):
        return False
    if route.get("resume") is True:
        return bool(allow_resume and req.get("passage") is False
                    and req.get("speed") == "start-position" and req.get("renew") == 1)
    return req.get("passage") is True and req.get("speed") == "SCSpeed100"


def valid_route(route):
    return (isinstance(route, dict) and bool(route.get("mission")) and bool(route.get("system"))
            and type(route.get("address")) is int and route["address"] > 0
            and finite(route.get("arrival")) and route["arrival"] > 0
            and route.get("pilot") not in (None, "", hashlib.sha256(b"").hexdigest())
            and bool(route.get("ship")) and route.get("ship_id") is not None
            and ("resume" not in route or resume_identity(route))
            and "next" in route and route.get("next") != route["system"]
            and (not route["next"] or route["next"] == route.get("selection")))


def matches(ap, route, *, cockpit=True):
    if not ap.fsd_assist_enabled or ap.terminate or ap.alpha_mission_id != route["mission"]:
        return False
    ship = _visit(ap)
    state = ap.afc.early.status() if cockpit else None
    check = _route(ap, ship, state)
    if route.get("resume") and route.get("start_event") == "Location":
        # LoadGame resets the FC's *jump* address. A Location does not set
        # it. The VSS's independent journal monitor binds the actual address
        # and epoch. Never reuse that exception for a jump or changed ship.
        if (ship.get("afc_game_loaded") is not True or check["address"] is not None
                or check["arrival"] not in (None,route["arrival"])
                or ship.get("afc_system_timer_epoch") not in (None,route["arrival"])):
            return False
        check.update(address=route["address"],arrival=route["arrival"])
    if any(check[k] != route[k] for k in ("mission","system","address","arrival","next","pilot","ship","ship_id")):
        return False
    if not cockpit:
        return True
    return (not problem(state, 0) and same_course(state, route)
            and ship.get("status") == "in_supercruise" and not ap.afc.early.owned)
