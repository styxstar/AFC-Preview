"""SRS-only broad bright-field position and localized compass glare.
The output is screen-space evidence, not an absolute star attitude estimate.
"""
import cv2
import numpy as np
import math

def star_field(frame,threshold=125):
    gray=cv2.cvtColor(cv2.resize(frame[:,:,:3],(320,180),interpolation=cv2.INTER_AREA),cv2.COLOR_BGR2GRAY)
    mask=(gray>threshold).astype(np.uint8)
    # Reject thin HUD/frame lines and the lower instrument panel.
    mask[:18]=0;mask[126:]=0;mask[:,:13]=0;mask[:,307:]=0
    mask=cv2.morphologyEx(mask,cv2.MORPH_OPEN,np.ones((5,5),np.uint8))
    _,_,stats,cent=cv2.connectedComponentsWithStats(mask)
    ids=[i for i in range(1,len(stats)) if stats[i,4]>=200]
    if not ids:return dict(area=0.,x=0.,y=0.,roll=0.,below=False)
    area=sum(int(stats[i,4]) for i in ids)
    x=float(sum(stats[i,4]*cent[i,0] for i in ids)/area-160)/160
    y=float(sum(stats[i,4]*cent[i,1] for i in ids)/area-90)/90
    fraction=area/(294*108)
    # A small flare is not evidence for rolling the entire ship.
    # Roll left moves a fixed object on the right down in the view.
    # A broad frontal disk remains a pitch-up case.
    roll=0.
    if .04<=fraction<.65 and (abs(x)>.20 or (y<-.32 and fraction<.45)):
        angle=-math.degrees(math.atan2(x*160,y*90))
        if abs(angle)>30:roll=math.copysign(min(15.,abs(angle)),angle)
    return dict(area=round(fraction,4),x=round(x,4),y=round(y,4),
                roll=roll,below=fraction>=.04 and y>.16 and abs(x)<.30)

def glare_fraction(patch,threshold=125):
    if patch is None or not patch.size:return None
    gray=cv2.cvtColor(cv2.resize(patch[:,:,:3],(64,64),interpolation=cv2.INTER_AREA),cv2.COLOR_BGR2GRAY)
    mask=(gray>threshold).astype(np.uint8)
    mask=cv2.morphologyEx(mask,cv2.MORPH_OPEN,np.ones((5,5),np.uint8))
    return float(mask.mean())


def escape_triangle(frame):
    """Language-independent red icon only, above the HUD caption.
    Geometry referenced to 1280x720 captures; scale with viewport height.
    Red glow may pulse: use a widening triangular silhouette, not text.
    """
    if frame is None or frame.ndim!=3 or frame.shape[2]<3:return False
    h,w=frame.shape[:2];scale=h/720.
    l,r=round(w/2-15*scale),round(w/2+19*scale)
    t,b=round(240*scale),round(254*scale)
    if not (0<=l<r<=w and 0<=t<b<=h):return False
    crop=cv2.resize(frame[t:b,l:r,:3],(34,14),interpolation=cv2.INTER_LINEAR).astype(np.int16)
    blue,green,red=crop.transpose(2,0,1)
    mask=(red>55)&(red>1.8*green+12)&(red>1.6*blue+12)
    widths=mask.sum(axis=1)
    tip=widths[4:7];mid=widths[7:10];base=widths[10:14]
    if widths[:4].sum()>5 or not (1<=tip.max()<=10 and 5<=mid.mean()<=23 and 9<=base.mean()<=34 and base.mean()>=mid.mean()+2 and mid.mean()>=tip.mean()+2):return False
    for a,z in [(4,7),(7,10),(10,14)]:
        _,x=np.where(mask[a:z])
        if not len(x) or abs(float(x.mean())-18)>4:return False
    return True

def dim_star_field(frame):
    """Conservative secondary detection of a coherent magenta stellar disk.
    Only used when original pre-charge orientation sees no obstacle.
    """
    small=cv2.resize(frame[:,:,:3],(320,180),interpolation=cv2.INTER_AREA)
    hsv=cv2.cvtColor(small,cv2.COLOR_BGR2HSV)
    gray=cv2.cvtColor(small,cv2.COLOR_BGR2GRAY)
    mask=((hsv[:,:,0]>=140)&(hsv[:,:,1]>=100)&(hsv[:,:,2]>=70)&(gray>50)).astype(np.uint8)
    mask[:18]=0;mask[126:]=0;mask[:,:13]=0;mask[:,307:]=0
    mask=cv2.morphologyEx(mask,cv2.MORPH_OPEN,np.ones((5,5),np.uint8))
    _,labels,stats,cent=cv2.connectedComponentsWithStats(mask)
    if len(stats)<=1:return None
    i=1+int(np.argmax(stats[1:,4]));_,_,w,h,a=map(int,stats[i])
    area=a/(294*108)
    if area<.025 or a/(w*h)<.50:return None
    central=float(np.mean(labels[54:122,96:224]==i))
    if central<.06:return None
    x=float((cent[i,0]-160)/160);y=float((cent[i,1]-90)/90)
    roll=0.
    if .04<=area<.65 and (abs(x)>.20 or (y<-.32 and area<.45)):
        angle=-math.degrees(math.atan2(x*160,y*90))
        if abs(angle)>30:roll=math.copysign(min(15.,abs(angle)),angle)
    return dict(area=round(area,4),x=round(x,4),y=round(y,4),roll=roll,
                below=area>=.04 and y>.16 and abs(x)<.30,central_percent=int(central*100))

def orientation_field(frame,threshold,bright,bright_percent,allow_dim):
    """Preserve all existing orientation decisions; add only clear-case evidence."""
    field=star_field(frame,threshold)
    if allow_dim and not bright and not field["roll"] and not field["below"]:
        dim=dim_star_field(frame)
        if dim is not None:
            return True,dim["central_percent"],dim,"dim_magenta"
    return bright,bright_percent,field,"original"
