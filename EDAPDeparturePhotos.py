"""Passive departure photography. Existing immutable WGC frames only."""
import json
import logging
import os
from pathlib import Path
import threading
import time
import uuid
from datetime import datetime, timezone, timedelta

import cv2
from EDAP_data import (FlagsSupercruise, FlagsInMainShip, FlagsFsdCharging,
                       FlagsFsdJump, FlagsScoopingFuel, Flags2FsdHyperdriveCharging)

LOG = logging.getLogger(__name__)
ROOT = Path(__file__).resolve().parent
LIMIT_BYTES = 0  # unlimited on disk
LIMIT_IMAGES = 0  # unlimited total count
INTERVAL = 2.
LONG_INTERVAL = 10.
MAX_PER_CHARGE = 60


def departure(d, ship):
    if not d or not isinstance(d.get("Flags"), int) or not isinstance(d.get("Flags2"), int):
        return False
    f = d["Flags"]
    return bool(ship.get("target") and ship.get("cur_star_system") and
                f & FlagsSupercruise and f & FlagsInMainShip and
                f & FlagsFsdCharging and d["Flags2"] & Flags2FsdHyperdriveCharging and
                not f & (FlagsFsdJump | FlagsScoopingFuel) and d.get("GuiFocus") == 0)


def cached_frame(source):
    s = source.session
    if source.method != "WGC" or source.recovering or s is None:
        return None
    if not s.valid_window() or not s.cv.acquire(blocking=False):
        return None
    try:
        if s.closed or s.error or s.latest is None:
            return None
        seq, stamp, image = s.latest
        if not 0 <= time.monotonic() - stamp <= .35 or source.session is not s or source.recovering:
            return None
        return source.generation, seq, stamp, image
    finally:
        s.cv.release()


def near_identical(a, b):
    # Conservative: preserve even small local HUD changes; no rescaling.
    return a is not None and a.shape == b.shape and cv2.norm(a, b, cv2.NORM_INF) <= 3


class DeparturePhotos:
    def __init__(self, ap, root=ROOT, start=True):
        self.ap = ap
        self.root = Path(root)
        self.folder = self.root / "logs" / "vision-training"
        self.path = self.root / "configs" / "afc_departure_photos.json"
        self.stop = threading.Event()
        self.enabled = False
        self.limit_images=LIMIT_IMAGES; self.limit_bytes=LIMIT_BYTES
        self.limit_hit=False; self.last_photo_bytes=0
        self.status = "Aus"
        self.saved = 0
        self.used = 0
        self.total = 0
        self.scan_at = 0.
        self.worker = None
        self.reset_leg()
        try:
            settings=json.loads(self.path.read_text(encoding='utf-8'))
            # Alpha 19: one-time opt-out of bulk departure image collection.
            self.enabled = settings.get('enabled') is True and settings.get('collection_policy_version') == 1
            self.limit_images=max(0,int(settings.get('limit_images',LIMIT_IMAGES)))
            self.limit_bytes=max(0,int(settings.get('limit_bytes',LIMIT_BYTES)))
            # Migrate the original stock limits; preserve other custom values.
            if settings.get('limit_policy_version',1)==1 and (self.limit_images,self.limit_bytes)==(1000,2*1024**3):
                self.limit_images=LIMIT_IMAGES; self.limit_bytes=LIMIT_BYTES
        except (OSError, ValueError, AttributeError, TypeError, OverflowError):
            pass
        if start:
            self.worker = threading.Thread(target=self.run, name="AFC departure photos", daemon=True)
            self.worker.start()

    def configure(self, enabled, limit_images=None, limit_bytes=None):
        from EDAPProgramSettings import save_json
        count=self.limit_images if limit_images is None else max(0,int(limit_images))
        size=self.limit_bytes if limit_bytes is None else max(0,int(limit_bytes))
        save_json(self.path,dict(enabled=bool(enabled),limit_images=count,limit_bytes=size,limit_policy_version=2,collection_policy_version=1))
        self.limit_images=count;self.limit_bytes=size;self.enabled=bool(enabled)
        self.scan_at=0.

    def limit(self,extra=0):
        hit=bool((self.limit_images and self.total>=self.limit_images) or (self.limit_bytes and (self.used>=self.limit_bytes or self.used+extra>self.limit_bytes)))
        if hit!=self.limit_hit:
            from EDlogger import logger
            logger.info('AFC TRAINING PHOTO limit %s | count=%d bytes=%d', 'reached' if hit else 'cleared',self.total,self.used)
            self.limit_hit=hit
        return hit

    def reset_leg(self):
        self.leg = None
        self.started = 0.
        self.last = float("-inf")
        self.last_key = None
        self.previous = None
        self.leg_count = 0

    def scan(self):
        self.folder.mkdir(parents=True, exist_ok=True)
        files = [p for p in self.folder.iterdir() if p.is_file() and p.suffix.lower() in (".png", ".json")]
        self.used = sum(p.stat().st_size for p in files)
        self.total = sum(p.suffix.lower() == ".png" for p in files)
        self.scan_at = time.monotonic()

    def sample(self):
        if not self.enabled:
            self.reset_leg()
            self.status = "Aus"
            return
        if not self.ap.fsd_assist_enabled:
            self.reset_leg()
            self.status = "Warte auf FSD-Assistent"
            return
        source = self.ap.scr.capture_source
        if source.method != "WGC":
            self.reset_leg()
            self.status = "Nur WGC-Aufnahme unterstützt"
            return
        d = self.ap.afc.early.status()
        # Do not call ship_state(): it can read/parse the journal and block navigation.
        ship = self.ap.jn.ship.copy()
        if not departure(d, ship):
            self.reset_leg()
            self.status = "Warte auf FSD-Ladung"
            return
        now = time.monotonic()
        if self.leg is None:
            self.leg = uuid.uuid4().hex
            self.started = now
        if self.leg_count >= MAX_PER_CHARGE:
            self.status = "Limit je FSD-Ladung erreicht"
            return
        delay = INTERVAL if now - self.started < 30 else LONG_INTERVAL
        if now - self.last < delay:
            return
        if now - self.scan_at >= 30 or not self.scan_at:
            self.scan()
        if self.limit(self.last_photo_bytes if self.limit_hit else 0):
            self.status = "Speicherlimit erreicht; Originale behalten"
            return
        import win32gui
        s = source.session
        if s is None or win32gui.GetForegroundWindow() != s.hwnd:
            self.status = "Cockpit nicht im Vordergrund"
            return
        frame = cached_frame(source)
        if frame is None:
            self.status = "Kein frisches WGC-Bild"
            return
        generation, seq, stamp, image = frame
        self.last = now
        if self.last_key == (generation, seq):
            return
        self.last_key = (generation, seq)
        if near_identical(self.previous, image):
            self.status = "Ähnliches Bild übersprungen"
            return
        # Everything expensive happens on this independent daemon thread.
        bgr = cv2.cvtColor(image, cv2.COLOR_BGRA2BGR)
        ok, png = cv2.imencode(".png", bgr, [cv2.IMWRITE_PNG_COMPRESSION, 1])
        if not ok:
            raise OSError("PNG encoding failed")
        captured = datetime.now(timezone.utc) - timedelta(seconds=max(0., time.monotonic() - stamp))
        meta = dict(captured_utc=captured.isoformat(), capture="WGC", frame_seq=seq,
                    capture_generation=generation, series=self.leg,
                    system=ship.get("cur_star_system"), target=ship.get("target"),
                    ship_type=ship.get("type"), width=int(image.shape[1]), height=int(image.shape[0]),
                    horizontal_fov=getattr(self.ap, "hor_fov", None),
                    vertical_fov=getattr(self.ap, "ver_fov", None),
                    flags=d["Flags"], flags2=d["Flags2"], status_timestamp=d.get("timestamp"),
                    trigger="hyperspace_charging", recognition_labels_verified=False)
        # Keep legacy FOV fields for old readers; record live diagnostic geometry separately.
        optics = getattr(self.ap, 'optics', None)
        camera = optics.snapshot(image.shape[1], image.shape[0]) if optics else None
        meta['optics'] = camera.metadata() if camera is not None else None
        meta['optics_observed_utc'] = datetime.now(timezone.utc).isoformat()
        meta['legacy_fov_fields'] = True
        raw = json.dumps(meta, ensure_ascii=False, allow_nan=False).encode("utf-8")
        size = int(png.nbytes) + len(raw)
        self.last_photo_bytes=size
        if self.limit(size):
            self.status = "Speicherlimit erreicht; Originale behalten"
            return
        if self.stop.is_set() or not self.enabled:
            return
        name = "departure-" + captured.strftime("%Y%m%dT%H%M%S") + "-" + uuid.uuid4().hex
        image_path = self.folder / (name + ".png")
        meta_path = self.folder / (name + ".json")
        image_tmp = self.folder / (name + ".png.tmp")
        meta_tmp = self.folder / (name + ".json.tmp")
        try:
            image_tmp.write_bytes(png.tobytes())
            meta_tmp.write_bytes(raw)
            os.replace(meta_tmp, meta_path)
            os.replace(image_tmp, image_path)
        except Exception:
            meta_path.unlink(missing_ok=True)
            raise
        finally:
            image_tmp.unlink(missing_ok=True)
            meta_tmp.unlink(missing_ok=True)
        self.previous = image
        self.used += size
        self.total += 1
        self.saved += 1
        self.leg_count += 1
        self.status = "Aufnahme aktiv"

    def run(self):
        while not self.stop.is_set():
            try:
                self.sample()
            except Exception as exc:
                message = "Foto nicht gespeichert: " + str(exc)[:180]
                if self.status != message:
                    LOG.warning("AFC departure photos: %s", exc)
                self.status = message
                self.stop.wait(2)
            self.stop.wait(.25 if self.enabled else 1.)

    def close(self):
        self.stop.set()
