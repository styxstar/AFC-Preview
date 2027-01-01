"""Fuel progress watchdog. No ship/module-specific assumptions."""
import math
from EDAP_data import FlagsScoopingFuel


def number(value):
    return float(value) if isinstance(value,(int,float)) and not isinstance(value,bool) and math.isfinite(value) and value>=0 else None


def fuel_amount(d,ship):
    live=number((d.get('Fuel') or {}).get('FuelMain')) if d else None
    journal=number(ship.get('fuel_level'))
    return live if live is not None else journal


def fuel_full(d,ship):
    amount=fuel_amount(d,ship)
    capacity=number(ship.get('fuel_capacity'))
    if amount is not None and capacity is not None and capacity>0:
        return amount>=capacity-.01
    return False


class ScoopProgress:
    """Configured timeout measures lack of progress, not total time.
    A brief clear/unknown status cannot end a progressing scoop.
    """
    def __init__(self,now,timeout,d,ship):
        self.timeout=max(5.,float(timeout))
        self.last_progress=now
        self.best=fuel_amount(d,ship)
        self.clear_since=None

    def observe(self,now,d,ship):
        if fuel_full(d,ship):
            return 'full'
        amount=fuel_amount(d,ship)
        # Journal may update less often than live status. Only a genuinely higher
        # amount resets the timer; repeated cached samples never do.
        if amount is not None and (self.best is None or amount>=self.best+.01):
            self.best=amount
            self.last_progress=now
            self.clear_since=None
        if d is None or d['Flags']&FlagsScoopingFuel:
            self.clear_since=None
        elif self.clear_since is None:
            self.clear_since=now
        if self.clear_since is not None and now-self.clear_since>=5 and now-self.last_progress>=5:
            return 'ended'
        if now-self.last_progress>=self.timeout:
            return 'stalled'
        return 'wait'
