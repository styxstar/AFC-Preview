"""FC-owned declarative configuration schema and supervisor policy. No game dependency."""
import math,time,uuid,re,json,hashlib
from pathlib import Path
from EDAPProgramSettings import load_json,save_json
from AFC2Control import atomic,read
SCHEMA_FILE="docs/AFC-settings-schema.json"
SCHEMA_MARKER="AFC_ALPHA_CONFIG_SCHEMA = 1"
# Frozen pre-schema compatibility contract. Never use as a replacement for a declared schema.
LEGACY_SCHEMA=json.loads("{\"protocol\":1,\"kind\":\"afc-navigation\",\"options\":[{\"id\":\"watchdog_enabled\",\"group\":\"Watchdog\",\"label\":\"Enable Watchdog\",\"description\":\"Enable Watchdog\",\"type\":\"bool\",\"default\":true,\"file\":\"afc_options.json\",\"key\":\"watchdog_enabled\",\"apply\":\"idle\",\"semantic\":\"afc.watchdog_enabled.v1\",\"shared\":true,\"unit\":\"\",\"control\":\"checkbox\"},{\"id\":\"watchdog_seconds\",\"group\":\"Watchdog\",\"label\":\"Watchdog delay (seconds)\",\"description\":\"Watchdog delay (seconds)\",\"type\":\"integer\",\"default\":30,\"file\":\"afc_options.json\",\"key\":\"watchdog_seconds\",\"apply\":\"idle\",\"semantic\":\"afc.watchdog_seconds.v1\",\"shared\":true,\"unit\":\"s\",\"control\":\"slider\",\"min\":30,\"max\":300,\"step\":15},{\"id\":\"recovery_timeout_enabled\",\"group\":\"Recovery & Failsafe\",\"label\":\"Enable recovery timeout\",\"description\":\"Enable recovery timeout\",\"type\":\"bool\",\"default\":false,\"file\":\"afc_options.json\",\"key\":\"recovery_timeout_enabled\",\"apply\":\"idle\",\"semantic\":\"afc.recovery_timeout_enabled.v1\",\"shared\":true,\"unit\":\"\",\"control\":\"checkbox\"},{\"id\":\"recovery_timeout_seconds\",\"group\":\"Recovery & Failsafe\",\"label\":\"Recovery timeout (seconds)\",\"description\":\"Recovery timeout (seconds)\",\"type\":\"integer\",\"default\":120,\"file\":\"afc_options.json\",\"key\":\"recovery_timeout_seconds\",\"apply\":\"idle\",\"semantic\":\"afc.recovery_timeout_seconds.v1\",\"shared\":true,\"unit\":\"s\",\"control\":\"number\",\"min\":1,\"max\":86400,\"step\":1},{\"id\":\"recovery_timeout_auto\",\"group\":\"Recovery & Failsafe\",\"label\":\"Auto Recovery after timeout\",\"description\":\"Auto Recovery after timeout\",\"type\":\"bool\",\"default\":true,\"file\":\"afc_options.json\",\"key\":\"recovery_timeout_auto\",\"apply\":\"idle\",\"semantic\":\"afc.recovery_timeout_auto.v1\",\"shared\":true,\"unit\":\"\",\"control\":\"checkbox\"},{\"id\":\"warning_rescue\",\"group\":\"Recovery & Failsafe\",\"label\":\"Warning / compass realignment\",\"description\":\"Warning / compass realignment\",\"type\":\"bool\",\"default\":true,\"file\":\"afc_options.json\",\"key\":\"warning_rescue\",\"apply\":\"idle\",\"semantic\":\"afc.warning_rescue.v1\",\"shared\":true,\"unit\":\"\",\"control\":\"checkbox\"},{\"id\":\"star_emergency\",\"group\":\"Recovery & Failsafe\",\"label\":\"Automatic star escape\",\"description\":\"Automatic star escape\",\"type\":\"bool\",\"default\":false,\"file\":\"afc_options.json\",\"key\":\"star_emergency\",\"apply\":\"idle\",\"semantic\":\"afc.star_emergency.v1\",\"shared\":true,\"unit\":\"\",\"control\":\"checkbox\"},{\"id\":\"auto_recovery_limit\",\"group\":\"Recovery & Failsafe\",\"label\":\"Auto Recovery attempts (0 = off)\",\"description\":\"Auto Recovery attempts (0 = off)\",\"type\":\"integer\",\"default\":3,\"file\":\"afc_options.json\",\"key\":\"auto_recovery_limit\",\"apply\":\"idle\",\"semantic\":\"afc.auto_recovery_limit.v1\",\"shared\":true,\"unit\":\"\",\"control\":\"slider\",\"min\":0,\"max\":10,\"step\":1},{\"id\":\"smooth\",\"group\":\"FSD & Navigation\",\"label\":\"Smooth steering\",\"description\":\"Smooth steering\",\"type\":\"bool\",\"default\":false,\"file\":\"afc_options.json\",\"key\":\"smooth\",\"apply\":\"idle\",\"semantic\":\"afc.smooth.v1\",\"shared\":true,\"unit\":\"\",\"control\":\"checkbox\"},{\"id\":\"early_fsd\",\"group\":\"FSD & Navigation\",\"label\":\"Early FSD\",\"description\":\"Early FSD\",\"type\":\"bool\",\"default\":true,\"file\":\"afc_options.json\",\"key\":\"early_fsd\",\"apply\":\"idle\",\"semantic\":\"afc.early_fsd.v1\",\"shared\":true,\"unit\":\"\",\"control\":\"checkbox\"},{\"id\":\"activation_angle\",\"group\":\"FSD & Navigation\",\"label\":\"Activation radius (degrees)\",\"description\":\"Activation radius (degrees)\",\"type\":\"number\",\"default\":10,\"file\":\"afc_options.json\",\"key\":\"activation_angle\",\"apply\":\"idle\",\"semantic\":\"afc.activation_angle.v1\",\"shared\":true,\"unit\":\"deg\",\"control\":\"slider\",\"min\":1,\"max\":10,\"step\":0.5},{\"id\":\"fsd_overlay\",\"group\":\"FSD & Navigation\",\"label\":\"Show activation ring\",\"description\":\"Show activation ring\",\"type\":\"bool\",\"default\":true,\"file\":\"afc_options.json\",\"key\":\"fsd_overlay\",\"apply\":\"idle\",\"semantic\":\"afc.fsd_overlay.v1\",\"shared\":true,\"unit\":\"\",\"control\":\"checkbox\"},{\"id\":\"lighthouse_enabled\",\"group\":\"Lighthouse\",\"label\":\"Enable Lighthouse\",\"description\":\"Enable Lighthouse\",\"type\":\"bool\",\"default\":true,\"file\":\"afc_options.json\",\"key\":\"lighthouse_enabled\",\"apply\":\"idle\",\"semantic\":\"afc.lighthouse_enabled.v1\",\"shared\":true,\"unit\":\"\",\"control\":\"checkbox\"},{\"id\":\"lighthouse_images\",\"group\":\"Lighthouse\",\"label\":\"Save Lighthouse diagnostic images\",\"description\":\"Save Lighthouse diagnostic images\",\"type\":\"bool\",\"default\":true,\"file\":\"afc_options.json\",\"key\":\"lighthouse_images\",\"apply\":\"idle\",\"semantic\":\"afc.lighthouse_images.v1\",\"shared\":true,\"unit\":\"\",\"control\":\"checkbox\"},{\"id\":\"warning_radius\",\"group\":\"Lighthouse\",\"label\":\"Warning search radius (%)\",\"description\":\"Warning search radius (%)\",\"type\":\"integer\",\"default\":14,\"file\":\"afc_options.json\",\"key\":\"warning_radius\",\"apply\":\"idle\",\"semantic\":\"afc.warning_radius.v1\",\"shared\":true,\"unit\":\"%\",\"control\":\"slider\",\"min\":6,\"max\":24,\"step\":1},{\"id\":\"star_threshold\",\"group\":\"Vision & Recognition\",\"label\":\"Pixel brightness threshold\",\"description\":\"Pixel brightness threshold\",\"type\":\"integer\",\"default\":125,\"file\":\"afc_options.json\",\"key\":\"star_threshold\",\"apply\":\"idle\",\"semantic\":\"afc.star_threshold.v1\",\"shared\":true,\"unit\":\"\",\"control\":\"slider\",\"min\":0,\"max\":255,\"step\":1},{\"id\":\"star_area\",\"group\":\"Vision & Recognition\",\"label\":\"Bright area warning (%)\",\"description\":\"Bright area warning (%)\",\"type\":\"number\",\"default\":5,\"file\":\"afc_options.json\",\"key\":\"star_area\",\"apply\":\"idle\",\"semantic\":\"afc.star_area.v1\",\"shared\":true,\"unit\":\"%\",\"control\":\"slider\",\"min\":1,\"max\":100,\"step\":0.1},{\"id\":\"star_default_threshold\",\"group\":\"Vision & Recognition\",\"label\":\"Use default star thresholds\",\"description\":\"Use default star thresholds\",\"type\":\"bool\",\"default\":true,\"file\":\"afc_options.json\",\"key\":\"star_default_threshold\",\"apply\":\"idle\",\"semantic\":\"afc.star_default_threshold.v1\",\"shared\":true,\"unit\":\"\",\"control\":\"checkbox\"},{\"id\":\"star_learning\",\"group\":\"Vision & Recognition\",\"label\":\"Learn star brightness\",\"description\":\"Learn star brightness\",\"type\":\"bool\",\"default\":true,\"file\":\"afc_options.json\",\"key\":\"star_learning\",\"apply\":\"idle\",\"semantic\":\"afc.star_learning.v1\",\"shared\":true,\"unit\":\"\",\"control\":\"checkbox\"},{\"id\":\"star_reference\",\"group\":\"Vision & Recognition\",\"label\":\"Star reference capture\",\"description\":\"Star reference capture\",\"type\":\"bool\",\"default\":false,\"file\":\"afc_options.json\",\"key\":\"star_reference\",\"apply\":\"idle\",\"semantic\":\"afc.star_reference.v1\",\"shared\":true,\"unit\":\"\",\"control\":\"checkbox\"},{\"id\":\"adaptive_vision\",\"group\":\"Vision & Recognition\",\"label\":\"Adaptive Vision\",\"description\":\"Adaptive Vision\",\"type\":\"bool\",\"default\":false,\"file\":\"afc_options.json\",\"key\":\"adaptive_vision\",\"apply\":\"idle\",\"semantic\":\"afc.adaptive_vision.v1\",\"shared\":true,\"unit\":\"\",\"control\":\"checkbox\"},{\"id\":\"ahc_collect\",\"group\":\"Vision & Recognition\",\"label\":\"AHC reference collection\",\"description\":\"AHC reference collection\",\"type\":\"bool\",\"default\":true,\"file\":\"afc_options.json\",\"key\":\"ahc_collect\",\"apply\":\"idle\",\"semantic\":\"afc.ahc_collect.v1\",\"shared\":true,\"unit\":\"\",\"control\":\"checkbox\"},{\"id\":\"ahc_limit_mb\",\"group\":\"Vision & Recognition\",\"label\":\"AHC limit (MiB)\",\"description\":\"AHC limit (MiB)\",\"type\":\"integer\",\"default\":128,\"file\":\"afc_options.json\",\"key\":\"ahc_limit_mb\",\"apply\":\"idle\",\"semantic\":\"afc.ahc_limit_mb.v1\",\"shared\":true,\"unit\":\"MiB\",\"control\":\"select\",\"choices\":[32,64,128,256]},{\"id\":\"preview_enabled\",\"group\":\"Vision & Recognition\",\"label\":\"Enable preview\",\"description\":\"Enable preview\",\"type\":\"bool\",\"default\":true,\"file\":\"afc_options.json\",\"key\":\"preview_enabled\",\"apply\":\"idle\",\"semantic\":\"afc.preview_enabled.v1\",\"shared\":true,\"unit\":\"\",\"control\":\"checkbox\"},{\"id\":\"preview_percent\",\"group\":\"Vision & Recognition\",\"label\":\"Preview size (%)\",\"description\":\"Preview size (%)\",\"type\":\"integer\",\"default\":50,\"file\":\"afc_options.json\",\"key\":\"preview_percent\",\"apply\":\"idle\",\"semantic\":\"afc.preview_percent.v1\",\"shared\":true,\"unit\":\"%\",\"control\":\"select\",\"choices\":[25,50,75,100]},{\"id\":\"preview_fps\",\"group\":\"Vision & Recognition\",\"label\":\"Preview FPS\",\"description\":\"Preview FPS\",\"type\":\"number\",\"default\":2.5,\"file\":\"afc_options.json\",\"key\":\"preview_fps\",\"apply\":\"idle\",\"semantic\":\"afc.preview_fps.v1\",\"shared\":true,\"unit\":\"Hz\",\"control\":\"select\",\"choices\":[1,2.5,5]},{\"id\":\"performance_mode\",\"group\":\"Performance\",\"label\":\"Performance mode\",\"description\":\"Performance mode\",\"type\":\"string\",\"default\":\"Adaptive\",\"file\":\"afc_performance.json\",\"key\":\"mode\",\"apply\":\"offline\",\"semantic\":\"afc.performance_mode.v1\",\"shared\":false,\"unit\":\"\",\"control\":\"select\",\"scale\":1,\"choices\":[\"Standard\",\"Manual\",\"Adaptive\"]},{\"id\":\"manual_hz\",\"group\":\"Performance\",\"label\":\"Recognition cap\",\"description\":\"Recognition cap\",\"type\":\"number\",\"default\":5,\"file\":\"afc_performance.json\",\"key\":\"manual_hz\",\"apply\":\"offline\",\"semantic\":\"afc.manual_hz.v1\",\"shared\":false,\"unit\":\"Hz\",\"control\":\"number\",\"scale\":1,\"min\":2,\"max\":10,\"step\":0.5},{\"id\":\"manual_preview\",\"group\":\"Performance\",\"label\":\"Preview cap\",\"description\":\"Preview cap\",\"type\":\"number\",\"default\":2.5,\"file\":\"afc_performance.json\",\"key\":\"manual_preview\",\"apply\":\"offline\",\"semantic\":\"afc.manual_preview.v1\",\"shared\":false,\"unit\":\"Hz\",\"control\":\"number\",\"scale\":1,\"min\":1,\"max\":5,\"step\":0.5},{\"id\":\"manual_skip_ocr\",\"group\":\"Performance\",\"label\":\"Skip unused OCR\",\"description\":\"Skip unused OCR\",\"type\":\"bool\",\"default\":true,\"file\":\"afc_performance.json\",\"key\":\"manual_skip_ocr\",\"apply\":\"offline\",\"semantic\":\"afc.manual_skip_ocr.v1\",\"shared\":false,\"unit\":\"\",\"control\":\"checkbox\",\"scale\":1},{\"id\":\"fallback_enabled\",\"group\":\"Performance\",\"label\":\"Automatic Standard fallback\",\"description\":\"Automatic Standard fallback\",\"type\":\"bool\",\"default\":true,\"file\":\"afc_performance.json\",\"key\":\"fallback_enabled\",\"apply\":\"offline\",\"semantic\":\"afc.fallback_enabled.v1\",\"shared\":false,\"unit\":\"\",\"control\":\"checkbox\",\"scale\":1},{\"id\":\"fallback_failures\",\"group\":\"Performance\",\"label\":\"Failed alignments\",\"description\":\"Failed alignments\",\"type\":\"integer\",\"default\":2,\"file\":\"afc_performance.json\",\"key\":\"fallback_failures\",\"apply\":\"offline\",\"semantic\":\"afc.fallback_failures.v1\",\"shared\":false,\"unit\":\"\",\"control\":\"number\",\"scale\":1,\"min\":1,\"max\":5,\"step\":1},{\"id\":\"fallback_jumps\",\"group\":\"Performance\",\"label\":\"Stable jumps\",\"description\":\"Stable jumps\",\"type\":\"integer\",\"default\":3,\"file\":\"afc_performance.json\",\"key\":\"fallback_jumps\",\"apply\":\"offline\",\"semantic\":\"afc.fallback_jumps.v1\",\"shared\":false,\"unit\":\"\",\"control\":\"number\",\"scale\":1,\"min\":1,\"max\":10,\"step\":1},{\"id\":\"capture_method\",\"group\":\"Capture\",\"label\":\"Capture method\",\"description\":\"Capture method\",\"type\":\"string\",\"default\":\"MSS\",\"file\":\"afc_capture.json\",\"key\":\"method\",\"apply\":\"offline\",\"semantic\":\"afc.capture_method.v1\",\"shared\":false,\"unit\":\"\",\"control\":\"select\",\"scale\":1,\"choices\":[\"MSS\",\"WGC\"]},{\"id\":\"photo_enabled\",\"group\":\"Training photos\",\"label\":\"Enable training photos\",\"description\":\"Enable training photos\",\"type\":\"bool\",\"default\":false,\"file\":\"afc_departure_photos.json\",\"key\":\"enabled\",\"apply\":\"offline\",\"semantic\":\"afc.photo_enabled.v1\",\"shared\":false,\"unit\":\"\",\"control\":\"checkbox\",\"scale\":1},{\"id\":\"photo_limit_images\",\"group\":\"Training photos\",\"label\":\"Maximum photos (0 = unlimited)\",\"description\":\"Maximum photos (0 = unlimited)\",\"type\":\"integer\",\"default\":0,\"file\":\"afc_departure_photos.json\",\"key\":\"limit_images\",\"apply\":\"offline\",\"semantic\":\"afc.photo_limit_images.v1\",\"shared\":false,\"unit\":\"\",\"control\":\"number\",\"scale\":1,\"min\":0,\"max\":1000000000,\"step\":1},{\"id\":\"photo_limit_mib\",\"group\":\"Training photos\",\"label\":\"Storage limit (0 = unlimited)\",\"description\":\"Storage limit (0 = unlimited)\",\"type\":\"integer\",\"default\":0,\"file\":\"afc_departure_photos.json\",\"key\":\"limit_bytes\",\"apply\":\"offline\",\"semantic\":\"afc.photo_limit_mib.v1\",\"shared\":false,\"unit\":\"MiB\",\"control\":\"number\",\"scale\":1048576,\"min\":0,\"max\":1000000000,\"step\":1}]}")
MODES=("Shared","Independent","Hybrid")
HYBRID_DEFAULT=["Watchdog","Recovery & Failsafe","FSD & Navigation","Lighthouse"]
def digest(schema):
    return hashlib.sha256(json.dumps(schema,sort_keys=True,separators=(",",":"),ensure_ascii=True,allow_nan=False).encode()).hexdigest()
def scalar(desc,value):
    typ=desc["type"]
    if typ=="bool":
        if type(value) is not bool:raise ValueError("Boolean required: "+desc["id"])
        return value
    if typ=="string":
        if type(value) is not str or len(value)>256:raise ValueError("Invalid text")
        if "choices" in desc and value not in desc["choices"]:raise ValueError("Invalid choice")
        return value
    if isinstance(value,bool):raise ValueError("Number required")
    x=float(value)
    if not math.isfinite(x):raise ValueError("Finite number required")
    if "choices" in desc:
        if x not in desc["choices"]:raise ValueError("Invalid choice")
    else:
        lo,hi,step=desc["min"],desc["max"],desc["step"]
        if not lo<=x<=hi:
            if desc["id"]=="recovery_timeout_seconds":raise ValueError("Recovery timeout outside range")
            x=max(lo,min(hi,x))
        x=max(lo,min(hi,round(lo+round((x-lo)/step)*step,10)))
    return int(x) if typ=="integer" else x
def validate_schema(data):
    if not isinstance(data,dict) or data.get("protocol")!=1 or not isinstance(data.get("kind"),str):raise ValueError("Unsupported FC configuration protocol")
    rows=data.get("options")
    if not isinstance(rows,list) or not 0<=len(rows)<=256:raise ValueError("Invalid FC option count")
    ids=set();storage=set()
    for x in rows:
        if not isinstance(x,dict):raise ValueError("Invalid descriptor")
        for field in ("id","key"):
            if not isinstance(x.get(field),str) or not re.fullmatch(r"[a-z][a-z0-9_]{0,63}",x[field]):raise ValueError("Invalid option identifier")
        if x["id"] in ids:raise ValueError("Duplicate option identifier")
        ids.add(x["id"])
        if not isinstance(x.get("file"),str) or not re.fullmatch(r"afc_[a-z0-9_]{1,60}\.json",x["file"]):raise ValueError("Unsafe configuration path")
        if x["file"] in ("afc_learning.json","afc_samples.json","afc_calibration_axes.json","afc_remote.json","afc_log_destination.json"):raise ValueError("Protected configuration file")
        pair=(x["file"],x["key"])
        if pair in storage:raise ValueError("Duplicate storage key")
        storage.add(pair)
        for field in ("group","label","semantic","unit","description"):
            if not isinstance(x.get(field),str) or len(x[field])>512 or (field in ("group","label","semantic") and not x[field]):raise ValueError("Invalid option metadata")
        if x.get("type") not in ("bool","integer","number","string") or x.get("apply") not in ("idle","offline") or type(x.get("shared")) is not bool:raise ValueError("Invalid option type or policy")
        if x.get("control") not in ("checkbox","select","number","slider","text"):raise ValueError("Invalid control type")
        if x["apply"]=="idle" and (x["file"]!="afc_options.json" or x["key"]!=x["id"] or x.get("scale",1)!=1):raise ValueError("Invalid idle storage")
        if x["shared"] and x["apply"]!="idle":raise ValueError("Only idle options can be shared")
        scale=x.get("scale",1)
        if type(scale) not in (int,float) or not math.isfinite(scale) or not 0<scale<=2**30 or scale!=1 and x["type"] not in ("integer","number"):raise ValueError("Invalid storage scale")
        if "choices" in x:
            if not isinstance(x["choices"],list) or not 1<=len(x["choices"])<=128:raise ValueError("Invalid choices")
            for val in x["choices"]:scalar(x,val)
        elif x["type"] in ("integer","number"):
            vals=[x.get(k) for k in ("min","max","step")]
            if any(type(n) not in (int,float) or not math.isfinite(n) for n in vals) or vals[0]>vals[1] or vals[2]<=0:raise ValueError("Invalid numeric range")
            if x["type"]=="integer" and any(n!=int(n) for n in vals):raise ValueError("Invalid integer range")
        if scalar(x,x.get("default"))!=x["default"]:raise ValueError("Invalid default")
    if len(json.dumps(data,allow_nan=False))>256000:raise ValueError("Schema too large")
    return data
def read_schema(root,allow_legacy=True):
    root=Path(root);path=root/SCHEMA_FILE;gui=root/"EDAPGui.py"
    declared=gui.is_file() and SCHEMA_MARKER in gui.read_text(encoding="utf-8")
    if not gui.is_file() and (root/"docs/AFC-module.json").is_file():allow_legacy=False
    # Old engine rollback can leave newer non-program metadata behind.
    # An old engine cannot declare that metadata as its own contract.
    if allow_legacy and gui.is_file() and not declared:return LEGACY_SCHEMA
    if not path.exists():
        if not allow_legacy or declared:raise ValueError("FC declares configuration schema but package is missing it")
        return LEGACY_SCHEMA
    if path.is_symlink() or path.parent.is_symlink() or path.resolve().parent!=root.resolve()/"docs" or path.stat().st_size>256000:raise ValueError("Unsafe FC schema")
    return validate_schema(json.loads(path.read_text(encoding="utf-8")))
def descriptors(schema,live=False):
    return {x["id"]:x for x in schema["options"] if not live or x["apply"]=="idle"}
def signature(x):
    return digest({k:x.get(k) for k in ("semantic","type","unit","min","max","step","choices","apply","file","key","scale")})
def compatible(a,b):
    return bool(a and b and a["shared"] and b["shared"] and signature(a)==signature(b))
def sanitize(values,descs,full=False):
    out={k:x["default"] for k,x in descs.items()} if full else {}
    if isinstance(values,dict):
        for k,v in values.items():
            if k not in descs:continue
            try:out[k]=scalar(descs[k],v)
            except (ValueError,TypeError,OverflowError):pass
    return out
# Compatibility API for legacy worker/tests; runtime policy uses its own installed descriptors.
_LEGACY=descriptors(LEGACY_SCHEMA,True)
DEFAULTS={k:x["default"] for k,x in _LEGACY.items()}
GROUPS={}
for k,x in _LEGACY.items():GROUPS.setdefault(x["group"],[]).append(k)
def normalized(key,value):
    if key not in _LEGACY:raise ValueError("Unknown option: "+key)
    return scalar(_LEGACY[key],value)
def clean(values,full=False):return sanitize(values,_LEGACY,full)
def keys_for(mode,groups):
    return {k for k,x in _LEGACY.items() if mode=="Shared" or mode=="Hybrid" and x["group"] in groups}
def config_file(root,name):
    base=Path(root)/"configs";p=base/name
    if base.is_symlink() or p.is_symlink() or base.resolve().parent!=Path(root).resolve() or p.resolve().parent!=base.resolve():raise ValueError("Unsafe config storage")
    return p
def file_values(root,descs):
    files={};out={}
    for k,x in descs.items():
        name=x["file"]
        if name not in files:files[name]=load_json(config_file(root,name))
        row=files[name];val=row.get(x["key"],x["default"]*x.get("scale",1) if x["type"] in ("integer","number") else x["default"])
        if name=="afc_departure_photos.json":
            if x["key"]=="enabled" and row.get("collection_policy_version")!=1:val=False
            if x["key"] in ("limit_images","limit_bytes") and row.get("limit_policy_version",1)==1 and (row.get("limit_images"),row.get("limit_bytes"))==(1000,2*1024**3):val=0
        try:
            if x.get("scale",1)!=1:val=val/x["scale"]
            out[k]=scalar(x,val)
        except (ValueError,TypeError,OverflowError):out[k]=x["default"]
    return out
def write_values(root,descs,values):
    files={}
    for k,val in values.items():
        x=descs[k];val=scalar(x,val);name=x["file"]
        if name not in files:
            p=config_file(root,name);row=load_json(p)
            if name=="afc_departure_photos.json":
                if row.get("collection_policy_version")!=1:row["enabled"]=False
                if row.get("limit_policy_version",1)==1 and (row.get("limit_images"),row.get("limit_bytes"))==(1000,2*1024**3):row.update(limit_images=0,limit_bytes=0)
                row.update(collection_policy_version=1,limit_policy_version=2)
            files[name]=(p,row)
        files[name][1][x["key"]]=val*x["scale"] if x.get("scale",1)!=1 else val
    for p,row in files.values():save_json(p,row)
class Config:
    def __init__(self,root,slots=None):
        self.root=Path(root);self.path=self.root/"afc2-configuration.json";self.slots=tuple(slots or ("A","B"))
        old=load_json(self.path);self.schemas={};self.schema_errors={};self.stamps={};self.registrations={}
        for slot in self.slots:self.reload_schema(slot)
        existing=any(self.slot_path(s).is_file() for s in self.slots)
        self.mode=old.get("mode") if old.get("mode") in MODES else ("Independent" if existing else "Shared")
        self.groups=[x for x in old.get("groups",HYBRID_DEFAULT) if isinstance(x,str)]
        self.shared=dict(old.get("shared",{}));self.shared_contract=dict(old.get("shared_contract",{}))
        self.backups={s:dict(v) for s,v in old.get("backups",{}).items() if isinstance(s,str) and isinstance(v,dict)}
        self.backup_contract={s:dict(v) for s,v in old.get("backup_contract",{}).items() if isinstance(s,str) and isinstance(v,dict)}
        # Existing Alpha20 data has the frozen legacy semantics.
        for k,x in _LEGACY.items():
            if k in self.shared:self.shared_contract.setdefault(k,signature(x))
            for s in self.backups:
                if k in self.backups[s]:self.backup_contract.setdefault(s,{}).setdefault(k,signature(x))
        self.learning=bool(old.get("learning",True));self.revision=old.get("revision") or uuid.uuid4().hex
        self.local_pending={};self.quarantined=dict(old.get("quarantined",{}))
        for slot,entry in old.get("local_pending",{}).items():
            if isinstance(slot,str) and isinstance(entry,dict) and isinstance(entry.get("id"),str):
                self.local_pending[slot]=entry
        self.last=0.;self.sent={};self.seen={};self.status="Configuration: "+self.mode
        self.reconcile()
        if not old and not existing:self.save()
    def root_for(self,s):
        if s not in self.slots:raise ValueError("Unknown FC")
        return self.root/"flight-computers"/s
    def slot_path(self,s):return self.root_for(s)/"configs/afc_options.json"
    def reload_schema(self,s):
        root=self.root_for(s);p=root/SCHEMA_FILE
        try:gui_stamp=(root/"EDAPGui.py").stat().st_mtime_ns
        except OSError:gui_stamp=None
        try:
            stat=p.stat();stamp=(stat.st_mtime_ns,stat.st_size,stat.st_ino,gui_stamp)
        except OSError:stamp=("missing",gui_stamp)
        if self.stamps.get(s)==stamp:return False
        self.stamps[s]=stamp
        try:self.schemas[s]=read_schema(root);self.schema_errors.pop(s,None)
        except (OSError,ValueError,TypeError,KeyError,OverflowError) as exc:self.schemas[s]=None;self.schema_errors[s]=str(exc)
        self.registrations.pop(s,None)
        return True
    def desc(self,s,live=False):
        schema=self.schemas.get(s)
        return descriptors(schema,live) if schema else {}
    def schema_id(self,s):
        schema=self.schemas.get(s)
        return digest(schema) if schema else None
    def slot(self,s):return file_values(self.root_for(s),self.desc(s,True))
    @property
    def sharing_slots(self):
        # Service schemas do not participate in navigation settings.
        return tuple(s for s in self.slots if (self.schemas.get(s) or {}).get("kind")
                     not in ("afc.star-recovery-test","afc.vss"))
    def common(self):
        slots=self.sharing_slots
        if len(slots)<2:return {}
        schemas=tuple(self.schemas.get(s) for s in slots)
        old,result=getattr(self,"_intersection",((),None))
        if len(old)==len(schemas) and all(a is b for a,b in zip(old,schemas)):
            return result
        entries=[self.desc(slot,True) for slot in slots]
        common={k:x for k,x in entries[0].items() if all(compatible(x,d.get(k)) for d in entries[1:])}
        self._intersection=(schemas,common)
        return common
    def add_slot(self,slot):
        if slot in self.slots:raise ValueError("Duplicate FC")
        oldkeys=self.keys;oldslots=self.slots
        self.slots=(*self.slots,slot);self.reload_schema(slot)
        for s in oldslots:
            ds=self.desc(s,True)
            restore={k:self.backups[s][k] for k in oldkeys-self.keys if k in ds and k in self.backups.get(s,{}) and self.backup_contract.get(s,{}).get(k)==signature(ds[k])}
            if restore:self.write_slot(s,restore)
        self.reconcile();self.bump()
        self.prepare(slot)
    def remove_slot(self,slot):
        if slot not in self.slots or slot in ("A","B"):raise ValueError("Cannot remove base flight computer")
        oldkeys=self.keys
        self.slots=tuple(x for x in self.slots if x!=slot)
        for mapping in (self.schemas,self.schema_errors,self.stamps,self.registrations,self.sent,self.seen):mapping.pop(slot,None)
        for k in self.keys-oldkeys:
            for x in self.sharing_slots:self.backup(x,k,self.slot(x)[k])
            self.shared[k]=self.slot(self.slots[0])[k]
            self.shared_contract[k]=signature(self.common()[k])
        self.reconcile();self.bump()
    def group_names(self):
        return list(dict.fromkeys(x["group"] for x in self.common().values()))
    @property
    def keys(self):
        if self.mode=="Independent":return set()
        return {k for k,x in self.common().items() if self.mode=="Shared" or x["group"] in self.groups}
    def save(self):
        save_json(self.path,dict(mode=self.mode,groups=self.groups,shared=self.shared,shared_contract=self.shared_contract,backups=self.backups,backup_contract=self.backup_contract,learning=self.learning,revision=self.revision,local_pending=self.local_pending,quarantined=self.quarantined))
    def bump(self):self.revision=uuid.uuid4().hex;self.save()
    def pending_values(self,s):
        entry=self.local_pending.get(s,{})
        ds=self.desc(s,True)
        signatures=entry.get("contracts",{})
        return {k:v for k,v in sanitize(entry.get("values"),ds).items() if signatures.get(k,signature(_LEGACY[k]) if k in _LEGACY else "")==signature(ds[k]) and k not in self.keys}
    def reconcile(self):
        self._intersection=((),None)
        common=self.common()
        if self.keys:
            a=self.slot(self.slots[0])
            for k in self.keys:
                sig=signature(common[k])
                if self.shared_contract.get(k)!=sig:
                    self.shared[k]=a[k];self.shared_contract[k]=sig
                self.shared[k]=sanitize({k:self.shared.get(k)}, {k:common[k]},True)[k]
        for s,entry in list(self.local_pending.items()):
            if s not in self.slots:continue
            vals=self.pending_values(s)
            rejected={k:v for k,v in entry.get("values",{}).items() if k not in vals}
            if rejected:self.quarantined[s]={**self.quarantined.get(s,{}),**rejected}
            if vals:self.local_pending[s]={**entry,"values":vals,"contracts":{k:signature(self.desc(s,True)[k]) for k in vals}}
            else:self.local_pending.pop(s,None)
    def effective(self,s):
        d=self.slot(s);d.update(self.pending_values(s));d.update({k:self.shared[k] for k in self.keys if k in d and k in self.shared});return d
    def all_values(self,s):
        d=file_values(self.root_for(s),self.desc(s));d.update(self.effective(s));return d
    def write_slot(self,s,values):write_values(self.root_for(s),self.desc(s,True),values)
    def backup(self,s,k,value):
        self.backups.setdefault(s,{})[k]=value;self.backup_contract.setdefault(s,{})[k]=signature(self.desc(s,True)[k])
    def prepare(self,s):
        if self.reload_schema(s):self.reconcile();self.bump()
        if self.schema_errors.get(s):raise ValueError(self.schema_errors[s])
        entry=self.local_pending.get(s)
        if s not in self.sharing_slots:return
        if self.keys or entry:
            current=self.slot(s)
            for k in self.keys:
                if self.backup_contract.get(s,{}).get(k)!=signature(self.desc(s,True)[k]):self.backup(s,k,current[k]);self.save()
            self.write_slot(s,self.effective(s))
            if entry:self.local_pending.pop(s,None);self.bump()
    def policy(self,s=None):
        entry=self.local_pending.get(s,{})
        keys=self.keys if s is None or s in self.sharing_slots else set()
        return dict(revision=self.revision,mode=self.mode,keys=sorted(keys),values={k:self.shared[k] for k in keys},schema_digest=self.schema_id(s) if s else None,
                    local_id=entry.get("id"),local_values=self.pending_values(s) if s else {})
    def edit_slot(self,s,changes,running=False):
        ds=self.desc(s)
        values={k:scalar(ds[k],v) for k,v in changes.items()}
        if "star_threshold" in values and "star_default_threshold" in ds and "star_default_threshold" not in values:values["star_default_threshold"]=False
        offline={k:v for k,v in values.items() if ds[k]["apply"]=="offline"}
        if running and offline:raise ValueError("Stop this FC for restart-only settings")
        shared={k:v for k,v in values.items() if k in self.keys}
        local={k:v for k,v in values.items() if k not in self.keys and k not in offline}
        if offline:write_values(self.root_for(s),ds,offline)
        if local:
            if running:
                vals={**self.pending_values(s),**local}
                self.local_pending[s]={"id":uuid.uuid4().hex,"values":vals,"contracts":{k:signature(ds[k]) for k in vals}}
            else:self.write_slot(s,{**self.pending_values(s),**local});self.local_pending.pop(s,None)
        self.shared.update(shared)
        for k in shared:self.shared_contract[k]=signature(ds[k])
        if values:self.bump()
        self.status="FC-"+s+" settings saved"+(" | pending idle application" if running and local else "")
        return self.status
    def configure(self,mode,groups,source,learning):
        if mode not in MODES or source not in self.sharing_slots:raise ValueError("Invalid configuration mode/source")
        for s in self.slots:self.prepare(s)
        oldkeys=self.keys;source_values=self.effective(source);current={s:self.slot(s) for s in self.slots}
        self.mode=mode;self.groups=[g for g in self.group_names() if g in groups];self.learning=bool(learning)
        newkeys=self.keys
        for s in self.sharing_slots:
            for k in newkeys-oldkeys:self.backup(s,k,current[s][k])
            restore={k:self.backups[s][k] for k in oldkeys-newkeys if k in self.backups.get(s,{}) and self.backup_contract.get(s,{}).get(k)==signature(self.desc(s,True)[k])}
            if restore:self.write_slot(s,restore)
        for k in newkeys:self.shared[k]=source_values[k];self.shared_contract[k]=signature(self.common()[k])
        self.bump()
        for s in self.slots:
            if self.keys:self.prepare(s)
        self.status="Configuration applied: "+mode+" | source FC-"+source
    def edit(self,scope,key,value):
        if scope=="Shared":
            if key not in self.keys:raise ValueError("Option is not shared in this mode")
            self.edit_slot(self.slots[0],{key:value})
        else:
            if key in self.keys:raise ValueError("Edit shared option in Shared scope")
            self.edit_slot(scope,{key:value})
    def copy(self,source,target):
        if source==target:raise ValueError("Choose different flight computers")
        a,b=self.desc(source),self.desc(target);vals=self.all_values(source)
        write_values(self.root_for(target),b,{k:v for k,v in vals.items() if k not in self.keys and k in b and signature(a[k])==signature(b[k])})
        self.status="Copied compatible local options FC-"+source+" → FC-"+target
    def defaults(self,scope):
        if scope=="Shared":self.edit_slot(self.slots[0],{k:x["default"] for k,x in self.common().items() if k in self.keys})
        else:self.edit_slot(scope,{k:x["default"] for k,x in self.desc(scope).items() if k not in self.keys})
        self.status="Defaults restored: "+scope
    def profile(self,name,scope,load=False):
        if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9 _-]{0,47}",name):raise ValueError("Invalid profile name")
        if scope not in ("Shared",*self.slots):raise ValueError("Unknown scope")
        p=self.root/"configuration-profiles"/(name+".json")
        ds=self.common() if scope=="Shared" else self.desc(scope)
        keys=self.keys if scope=="Shared" else set(ds)-self.keys
        if not load:
            vals=self.shared if scope=="Shared" else self.all_values(scope)
            save_json(p,dict(options={k:vals[k] for k in keys},contracts={k:signature(ds[k]) for k in keys}))
            return "Saved profile "+name
        if not p.is_file():raise ValueError("Profile not found")
        data=load_json(p);contracts=data.get("contracts",{})
        vals={k:v for k,v in sanitize(data.get("options"),ds).items() if k in keys and contracts.get(k,signature(_LEGACY[k]) if k in _LEGACY else "")==signature(ds[k])}
        if not vals:raise ValueError("No compatible profile options")
        self.edit_slot(self.slots[0] if scope=="Shared" else scope,vals)
        return "Loaded compatible profile "+name
    def register(self,s,session,packet):
        schema=self.schemas.get(s)
        if not schema or not isinstance(packet,dict) or packet.get("slot")!=s or packet.get("digest")!=self.schema_id(s):return False
        try:valid=digest(validate_schema(packet.get("schema")))==self.schema_id(s)
        except (ValueError,TypeError,KeyError,OverflowError):return False
        if valid:self.registrations[s]=(session,packet["digest"])
        return valid
    def tick(self,s):
        now=time.monotonic()
        if now-self.last<.8:return
        self.last=now
        if s.pending:return
        changed=False
        for slot in self.slots:
            if slot not in s.workers and slot not in getattr(s,"updating",()):changed=self.reload_schema(slot) or changed
        if changed:self.reconcile();self.bump()
        active=s.workers.get(s.active)
        if active and s.active in self.sharing_slots and self.keys:
            state=read(active["session"]/"config-state.json");proposal=state.get("proposal",{})
            ident=proposal.get("id")
            if ident and ident!=self.seen.get(s.active):
                self.seen[s.active]=ident
                if proposal.get("revision")==self.revision:
                    changes={k:v for k,v in sanitize(proposal.get("values"),self.common()).items() if k in self.keys}
                    if changes:self.shared.update(changes);self.bump()
        states=[]
        for slot in self.slots:
            w=s.workers.get(slot)
            if not w:
                self.registrations.pop(slot,None)
                if slot in getattr(s,"updating",()):states.append(slot+": updating");continue
                if slot in self.schema_errors:states.append(slot+": invalid schema");continue
                if (self.keys or slot in self.local_pending) and self.sent.get(slot)!=("offline",self.revision) and self.slot_path(slot).parent.is_dir():
                    self.prepare(slot);self.sent[slot]=("offline",self.revision)
                states.append(slot+": offline schema");continue
            session=w["session"]
            declared=self.schemas.get(slot) is not LEGACY_SCHEMA and self.schemas.get(slot) is not None
            if declared and self.registrations.get(slot)!=(session,self.schema_id(slot)):
                packet=read(session/"config-schema.json")
                if not self.register(slot,session,packet):states.append(slot+": awaiting schema registration");continue
            if self.sent.get(slot)!=(session,self.revision):
                atomic(session/"config-policy.json",self.policy(slot));self.sent[slot]=(session,self.revision)
            state=read(session/"config-state.json");current=self.local_pending.get(slot)
            if current and state.get("local_applied")==current["id"] and 0<=time.time()-state.get("at",0)<=5:
                self.local_pending.pop(slot,None);self.bump()
            good=state.get("applied")==self.revision and 0<=time.time()-state.get("at",0)<=5 and slot not in self.local_pending
            states.append(slot+": "+("registered / " if declared else "legacy / ")+("synced" if good else "waiting for idle"))
        self.status=self.mode+" | "+" | ".join(states)
