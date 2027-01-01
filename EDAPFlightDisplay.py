"""Read-only FSD indicator shared by desktop and remote; charge completion is an estimate."""
import time
import threading
from EDAP_data import FlagsFsdCharging, Flags2FsdHyperdriveCharging, FlagsFsdJump, FlagsFsdCooldown, FlagsFsdMassLocked, FlagsInMainShip

class FSDIndicator:
    def __init__(self):
        self.lock=threading.Lock();self.started=None;self.last=None
    def read(self, status, ship, running=True, now=None):
        now=time.monotonic() if now is None else now
        with self.lock:
            if not running or not status or ship.get('afc_game_loaded') is False or not status['Flags']&FlagsInMainShip:
                self.started=None;self.last=None;return dict(label='UNKNOWN',color='#858585',estimated=False)
            f=status['Flags'];f2=status['Flags2']
            charging=bool(f&FlagsFsdCharging or f2&Flags2FsdHyperdriveCharging)
            if f&FlagsFsdJump or ship.get('status')=='starting_hyperspace':
                label,color='HYPERSPACE','#55aaff';self.started=None
            elif charging:
                if self.started is None or self.last is None or now-self.last>3:self.started=now
                self.last=now
                # Status.json does not expose charge percentage. Only an estimate from continuous observations.
                label,color=('CHARGED ~','#50dc91') if now-self.started>=15 and f2&Flags2FsdHyperdriveCharging else ('CHARGING','#e9bb39')
            elif f&FlagsFsdCooldown:
                label,color='COOLDOWN','#ec6262';self.started=None
            elif f&FlagsFsdMassLocked:
                label,color='MASS LOCKED','#858585';self.started=None
            else:
                label,color='INACTIVE','#858585';self.started=None
            return dict(label=label,color=color,estimated=label=='CHARGED ~')

def navigation_display(ship,running=True):
    """Last confirmed current system, never the older location or next star."""
    def value(key):
        v=ship.get(key)
        return v.strip() if isinstance(v,str) and v.strip() else "--"
    if not running or ship.get("afc_game_loaded") is False:
        return dict(current="--",next="--",star="--",confirmed=False)
    current=value("cur_star_system");target=value("target")
    return dict(current=current,next=target if target!=current else "--",
                star=value("afc_current_star_class") if current!="--" else "--",
                confirmed=current!="--",in_transit=ship.get("status")=="starting_hyperspace")

def flight_display(afc):
    now=time.monotonic()
    cached=getattr(afc,'flight_display_cache',None)
    if cached and now-cached[0]<.75:return cached[1]
    ap=afc.ap;ship=dict(getattr(ap.jn,'ship',{}));st=afc.stats.snapshot()
    from EDAPFlightStats import system_timer_display
    try:running=ap.scr.elite_window_exists()
    except Exception:running=False
    elapsed,left,timer=afc.early.timer_snapshot()
    if afc.star_recovery.active:left=afc.star_recovery.left
    result=dict(stats=st,navigation=navigation_display(ship,running),roll_shadow=dict(getattr(getattr(ap,'roll_shadow',None),'summary',{})),system_time=system_timer_display(ship,game_running=running),left=left,
                eta=afc.eta.estimate(ap,st,ship),fsd=afc.fsd_indicator.read(afc.early.status() if running else None,ship,running))
    afc.flight_display_cache=(now,result)
    return result
