"""SRS terminal event adapter. No flight commands or internal rescue algorithm."""
import time
from EDAP_data import FlagsInMainShip,FlagsSupercruise,FlagsFsdJump,FlagsDocked,FlagsLanded
class StarDrop(RuntimeError):pass
class StarRecovery:
    def __init__(self,afc):
        self.afc=afc;self.ap=afc.ap;self.active=False;self.state="SRS";self.left=None
    def enabled(self):
        from AFC2SRS import enabled_here
        return self.afc.enabled and self.afc.options.get("star_emergency",False) and enabled_here() and not getattr(getattr(self.afc,"auto_recovery",None),"failsafe",False)
    def detect(self):
        if not self.enabled() or not getattr(self.ap,"fsd_assist_enabled",False):return False
        ship=getattr(getattr(self.ap,"jn",None),"ship",{})
        stamp=ship.get("afc_sc_exit_epoch");start=self.afc.stats.route_started
        if not isinstance(stamp,(int,float)) or not isinstance(start,(int,float)) or stamp<start-1 or not -1<=time.time()-stamp<=30:return False
        if ship.get("status")!="in_space" or ship.get("sc_exit_body_type")!="Star":return False
        d=self.afc.early.status()
        return bool(d and d["Flags"]&FlagsInMainShip and not d["Flags"]&(FlagsSupercruise|FlagsFsdJump|FlagsDocked|FlagsLanded))
    def check(self):
        if self.detect():raise StarDrop("Fresh star SupercruiseExit")
    def refresh_check(self):
        if not self.enabled() or not getattr(self.ap,"fsd_assist_enabled",False):return
        d=self.afc.early.status()
        if d and d["Flags"]&FlagsInMainShip and not d["Flags"]&(FlagsSupercruise|FlagsFsdJump|FlagsDocked|FlagsLanded):self.ap.jn.ship_state()
        self.check()
    def run(self,scr_reg):
        raise StarDrop("Star emergency delegated to SRS")
    def text(self):return "SRS | Enabled" if self.enabled() else "SRS | OFF"
