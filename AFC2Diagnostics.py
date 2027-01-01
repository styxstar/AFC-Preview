"""AFC shared diagnostic export. No access to control channels, live brains or journals."""
import datetime
import hashlib
import json
import math
import os
import re
import tempfile
import zipfile

from AFC2Registry import ids, slot_title
from EDAPDiagnosticFiles import catalogue, learning_catalogue, safe_file, MAX_ZIP

ROOT_LOGS = ("supervisor.log", "handover.log", "data-bus.log", "AFC2-install.log",
             "AFC2-launch-check.log", "AFC2-startup.log", "AFC2-runtime-repair.log")
# Historical handover logs can contain a literal UUID. Hash these also for previews.
UUID = re.compile(rb"(?<![a-fA-F0-9])[a-fA-F0-9]{32}(?![a-fA-F0-9])")
VISIT_KEYS = ("date entity module route_source accepted closed known_before total known_now new own complete "
              "returned success preparation_s straight_s until_action_s scan_s return_s total_s stop "
              "owner_seconds phase issue scan_active_s uncertain_completion skipped audio_blocks "
              "audio_saved images_observed journal_prepared transport_errors recoveries recovery_seconds "
              "resume resume_delay sco_requested sco_duration sco_drive sco_binding "
              "sco_status_fresh sco_present sco_seconds sco_result").split()


def alias(value):
    return "id-" + hashlib.sha256(value).hexdigest()[:16]


def scrub(data):
    return UUID.sub(lambda m: alias(m.group()).encode(), data)


def files(root, learning=None, missing=None):
    rows = {}
    if missing is None:
        missing = []

    def add(group, meta, p, base):
        key = hashlib.sha256((group + "/" + meta["name"]).encode()).hexdigest()
        rows[key] = (dict(meta, id=key, group=group), p, base)

    def known(group, base, name):
        p = base / name
        try:
            if safe_file(base, p):
                st = p.stat()
                add(group, dict(name=name, size=st.st_size, modified=datetime.datetime.fromtimestamp(
                    st.st_mtime).isoformat(timespec="seconds"), view=True), p, base)
                return
        except (OSError, ValueError, OverflowError):
            pass
        missing.append(group + "/" + name)

    slots = ids(root)
    if learning:
        for slot in slots:
            for meta, p, base in learning_catalogue(root / "flight-computers" / slot, learning == "complete").values():
                add(slot_title(slot) + " / " + meta["group"], meta, p, base)
        return rows
    for name in ROOT_LOGS:
        known("Supervisor", root, name)
    known("Update", root / ".afc2-updates", "upgrade.log")
    for name in ("VSS.log", "VSS-vorher.log"):
        known("afc2-vss/Diagnose", root / "afc2-vss" / "Diagnose", name)
    for slot in slots:
        base_slot = root / "flight-computers" / slot
        title = slot_title(slot)
        if slot != "VSS":
            known(title + " / Autopilot", base_slot / "logs", "afc_native_crash.log")
        for meta, p, base in catalogue(base_slot).values():
            if (meta["group"] in ("Autopilot", "Archiv", "Legacy logs", "Update")
                    or meta["group"].startswith("Star Recovery") or meta["name"] == "afc_roll_learning.json"):
                add(title + " / " + meta["group"], meta, p, base)
        if slot != "VSS" and not any(m["group"].startswith(title + " / ") and m["name"] == "autopilot.log"
                                     for m, _, _ in rows.values()):
            missing.append(title + "/logs/autopilot.log")
    return rows


def visits(root, missing):
    folder = root / "afc2-vss" / "Besuche"
    result = []
    def subset(row):
        return {key: scrub(val.encode()).decode()[:380] if isinstance(val, str) else val
                for key in VISIT_KEYS if (val := row.get(key)) is not None
                and (type(val) in (str, bool, int) or type(val) is float and math.isfinite(val))}
    try:
        candidates = sorted(p for p in folder.glob("*.json") if re.fullmatch("[a-f0-9]{32}", p.stem))
    except OSError:
        candidates = []
    if not candidates:
        missing.append("VSS/Besuche")
    for p in candidates:
        ref = alias(p.stem.encode())
        try:
            if not safe_file(folder, p) or p.stat().st_size > 1024 * 1024:
                raise ValueError()
            data = json.loads(p.read_bytes())
            if not isinstance(data, dict) or data.get("ticket") != p.stem:
                raise ValueError()
            one = dict(subset(data), ref=ref)
            result.append(one)
            late = folder / "Nachtraege" / p.name
            if late.exists():
                if not safe_file(late.parent, late) or late.stat().st_size > 1024 * 1024:
                    raise ValueError()
                one["late"] = subset(json.loads(late.read_bytes())["evidence"])
        except (OSError, KeyError, TypeError, ValueError, AttributeError, RecursionError):
            missing.append("VSS/Besuche/" + ref + " oder Nachtrag unlesbar")
    return sorted(result, key=lambda row: str(row.get("date", "")))


def snapshot(base, p, expected, target, private):
    """Capture a bounded prefix. Do not mix a rotated file with its replacement."""
    if not safe_file(base, p):
        raise ValueError("unavailable")
    with p.open("rb") as stream:
        before = os.fstat(stream.fileno())
        remaining = expected
        if before.st_size < remaining:
            raise ValueError("truncated")
        text = private and p.suffix.lower() in (".log", ".json", ".jsonl")
        while remaining:
            line = stream.readline(min(remaining, 1024*1024)) if text else stream.read(min(remaining, 1024*1024))
            if not line:
                raise ValueError("truncated")
            remaining -= len(line)
            if text and remaining and len(line) == 1024*1024 and not line.endswith(b"\n"):
                raise ValueError("oversized log record")
            target.write(scrub(line) if text else line)
        after = p.stat()
        if not os.path.samestat(before, after) or after.st_size < expected:
            raise ValueError("rotated")
        return after.st_size != expected or before.st_mtime_ns != after.st_mtime_ns


def archive(out, root, learning, request, report):
    missing = []
    rows = files(root, learning, missing)
    if sum(meta["size"] for meta, _, _ in rows.values()) > MAX_ZIP:
        raise ValueError("Archiv über 512 MiB. Bitte Einzeldateien auswählen.")
    info = dict(request=request, time=datetime.datetime.now().astimezone().isoformat(),
                files=[], missing=missing, excluded=["Gehirn", "Rohjournal", "VSS-Audio und Pulsbilder", "Steuerkanäle"])
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED, compresslevel=1) as z:
        for meta, p, base in rows.values():
            group = meta["group"]
            name = (group if group == "afc2-vss/Diagnose" else group.replace("/", "-")) + "/" + p.name
            with tempfile.SpooledTemporaryFile(max_size=2*1024*1024) as stage:
                try:
                    changed = snapshot(base, p, meta["size"], stage, not learning)
                except (OSError, ValueError) as exc:
                    cause = type(exc).__name__ if isinstance(exc, OSError) else str(exc)
                    if learning or getattr(exc, "errno", None) == 28:
                        raise ValueError("Export unvollständig · " + name + " · " + cause) from exc
                    missing.append(name + " · " + cause)
                    report("ausgelassen · " + name + " · " + cause)
                    continue
                size = stage.tell()
                stage.seek(0)
                with z.open(name, "w") as dst:
                    while chunk := stage.read(1024*1024):
                        dst.write(chunk)
                if changed:
                    report("geändert · " + name)
                info["files"].append(dict(name=name, bytes=size, source_bytes=meta["size"],
                                          modified=meta["modified"], changed=changed))
        if not learning:
            info.update(slots=list(ids(root)), visits=visits(root, missing))
            z.writestr("Diagnose.json", json.dumps(info, ensure_ascii=False, allow_nan=False, indent=2))
    size = out.tell()
    # Read the central directory before sending the first HTTP byte.
    with zipfile.ZipFile(out) as check:
        if len(check.infolist()) != len(info["files"]) + int(not learning):
            raise ValueError("Archiv unvollständig")
    out.seek(0)
    if missing:
        report("fehlend/optional · " + ", ".join(missing)[:500])
    return size
