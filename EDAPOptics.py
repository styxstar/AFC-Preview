"""Read-only camera geometry and perspective lens; never sends flight input."""
from dataclasses import dataclass
from functools import lru_cache
import logging
import math
from pathlib import Path
import threading
import time
import xml.etree.ElementTree as ET

import cv2
import numpy as np

LOG = logging.getLogger(__name__)
MODEL = 'pinhole-v1'


@dataclass(frozen=True)
class Camera:
    width: int
    height: int
    vfov: float

    def __post_init__(self):
        if self.width < 2 or self.height < 2 or not math.isfinite(self.vfov) or not 1 < self.vfov < 179:
            raise ValueError('Invalid camera geometry')

    @property
    def f(self):
        return self.height / (2 * math.tan(math.radians(self.vfov / 2)))

    @property
    def hfov(self):
        return math.degrees(2 * math.atan(self.width / (2 * self.f)))

    @property
    def reference_aspect(self):
        # Only the 16:9 projection has been checked against the supplied video.
        return abs(self.width / self.height - 16 / 9) < .005

    def ray(self, x, y):
        return np.array([(x-self.width/2)/self.f, (y-self.height/2)/self.f, 1.], dtype=np.float64)

    def project(self, ray):
        x,y,z = ray
        if not np.all(np.isfinite(ray)) or z <= 0:
            return None
        return self.width/2+self.f*x/z, self.height/2+self.f*y/z

    def angles(self, x, y):
        a,b,c = self.ray(x,y)
        return math.degrees(math.atan2(a,c)), math.degrees(math.atan2(-b,math.hypot(a,c)))

    def metadata(self):
        return dict(model=MODEL, width=self.width, height=self.height,
                    vertical_fov=self.vfov, horizontal_fov=self.hfov,
                    focal_px=self.f, reference_aspect=self.reference_aspect,
                    fov_source='Settings.xml', flight_control=False)


class OpticsMonitor:
    """Poll on demand, coalesce reads, reject unreadable/partial XML; no stale fallback."""
    def __init__(self, path, interval=.5, clock=time.monotonic):
        self.path=Path(path); self.interval=max(.1,float(interval)); self.clock=clock
        self.lock=threading.Lock(); self.next_poll=float('-inf')
        self.token=None; self.value=None; self.last_valid=None

    def snapshot(self, width, height):
        with self.lock:
            now=self.clock()
            if now>=self.next_poll:
                self.next_poll=now+self.interval
                try:
                    stat=self.path.stat(); token=(stat.st_mtime_ns,stat.st_size)
                    # NTFS may coalesce rapid equal-size writes. Read this small XML
                    # on each poll, not only after an mtime/size change.
                    val=float(ET.parse(self.path).getroot().findtext('FOV'))
                    stat2=self.path.stat()
                    if token!=(stat2.st_mtime_ns,stat2.st_size):
                        raise ValueError('Graphics settings changed during read')
                    Camera(int(width),int(height),val)
                    self.value=val; self.token=token
                    if val!=self.last_valid:
                        LOG.info('AFC OPTICS: vertical FOV %s -> %.6f (diagnostic geometry)',self.last_valid,val)
                        self.last_valid=val
                except (OSError,ValueError,TypeError,ET.ParseError,OverflowError):
                    if self.value is not None:LOG.warning('AFC OPTICS: FOV unavailable; perspective lens suspended')
                    self.value=None; self.token=None
            if self.value is None:return None
            try:return Camera(int(width),int(height),self.value)
            except (ValueError,TypeError,OverflowError):return None


def pixel_rect(camera, rect):
    """Convert a normalized full-frame ROI to pixel bounds, preserving its origin."""
    l,t,r,b=map(float,rect)
    if not (0<=l<r<=1 and 0<=t<b<=1):raise ValueError('Invalid normalized region')
    return tuple(round(v*s) for v,s in zip((l,t,r,b),(camera.width,camera.height)*2))


@dataclass(frozen=True)
class LensMap:
    camera: Camera
    rect: tuple
    rotation: np.ndarray
    map_x: np.ndarray
    map_y: np.ndarray
    valid: np.ndarray

    def source_xy(self,x,y):
        """Map a detected point in the corrected view back to full-frame pixels."""
        l,t,r,b=self.rect; w,h=r-l,b-t
        if not (0<=x<w and 0<=y<h):return None
        ray=self.rotation @ np.array([(x-w/2)/self.camera.f,(y-h/2)/self.camera.f,1.])
        p=self.camera.project(ray)
        if p is None or not (l<=p[0]<=r-1 and t<=p[1]<=b-1):return None
        return tuple(float(v) for v in p)

    def apply(self,image):
        if image.shape[:2]!=(self.camera.height,self.camera.width):raise ValueError('Frame geometry changed')
        out=cv2.remap(image,self.map_x,self.map_y,cv2.INTER_LINEAR,borderMode=cv2.BORDER_CONSTANT)
        out[~self.valid]=0
        return out


@lru_cache(maxsize=4)
def lens_map(camera,rect):
    """Rectilinear virtual camera pointed at ROI center; no stretching of HUD coordinates.

    Cache is bounded and keyed by actual frame size, FOV and ROI. Only valid rays
    within the configured source rectangle may contribute to a corrected image.
    """
    l,t,r,b=rect; w,h=r-l,b-t
    if not (0<=l<r<=camera.width and 0<=t<b<=camera.height and w>=8 and h>=8 and w*h<=4_000_000):
        raise ValueError('Invalid or oversized lens region')
    forward=camera.ray((l+r)/2,(t+b)/2);forward/=np.linalg.norm(forward)
    right=np.array([forward[2],0.,-forward[0]]);right/=np.linalg.norm(right)
    down=np.cross(forward,right)
    rotation=np.column_stack((right,down,forward))
    yy,xx=np.indices((h,w),dtype=np.float32)
    u=(xx-w/2)/camera.f;v=(yy-h/2)/camera.f
    rx,ry,rz=(rotation[i,0]*u+rotation[i,1]*v+rotation[i,2] for i in range(3))
    with np.errstate(divide='ignore',invalid='ignore'):
        mx=(camera.width/2+camera.f*rx/rz).astype(np.float32)
        my=(camera.height/2+camera.f*ry/rz).astype(np.float32)
    valid=(rz>0)&np.isfinite(mx)&np.isfinite(my)&(mx>=l)&(mx<=r-1)&(my>=t)&(my<=b-1)
    mx[~valid]=-1;my[~valid]=-1
    for a in (rotation,mx,my,valid):a.setflags(write=False)
    return LensMap(camera,rect,rotation,mx,my,valid)
