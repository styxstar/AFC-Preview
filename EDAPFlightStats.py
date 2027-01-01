"""Read-only route matching and ETA; never steers or reads the live journal handle."""
import json, math, time
from pathlib import Path
from datetime import datetime
import threading


def duration(seconds, hours=False):
    if seconds is None or not math.isfinite(seconds): return '--:--:--' if hours else '--:--'
    n=max(0,round(seconds))
    return f'{n//3600:02d}:{n//60%60:02d}:{n%60:02d}' if hours else f'{n//60:02d}:{n%60:02d}'


def system_timer_display(ship, now=None, game_running=True):
    """Display TIME IN SYSTEM independently from flight/watchdog arrival timing."""
    if not game_running:return 'Offline'
    if not isinstance(ship, dict):
        return '--:--'
    if ship.get('afc_game_loaded') is False:return '--:--'
    if ship.get('status') == 'in_station':
        return 'Docked'
    stamp = ship.get('afc_system_timer_epoch')
    if not isinstance(stamp, (int, float)) or not math.isfinite(stamp):
        stamp = ship.get('afc_arrival_epoch')
    if not isinstance(stamp, (int, float)) or not math.isfinite(stamp):
        return '--:--'
    now = time.time() if now is None else now
    return duration(max(0.0, now - stamp))


def route_info(data, ship):
    if not isinstance(data,dict) or data.get('event')!='NavRoute': return None
    entries=data.get('Route')
    if not isinstance(entries,list) or not entries: return None
    names=[x.get('StarSystem') if isinstance(x,dict) else None for x in entries]
    current=ship.get('cur_star_system'); target=ship.get('target')
    if not current or names.count(current)!=1 or any(not isinstance(n,str) or not n for n in names): return None
    i=names.index(current); remaining=len(names)-i-1
    if remaining==0:
        if target: return None
        return dict(remaining=0,total=len(names)-1,completed=i,destination=names[-1])
    # FSDTarget can advance before FSDJump. Do not guess when it does not match.
    if target!=names[i+1]:
        pending=ship.get('afc_pending_star')
        if not (ship.get('status')=='starting_hyperspace' and isinstance(pending,(list,tuple)) and pending and pending[0]==names[i+1] and target==(names[i+2] if i+2<len(names) else None)): return None
    return dict(remaining=remaining,total=len(names)-1,completed=i,destination=names[-1])


def journal_route_info(ship):
    n=ship.get('afc_route_remaining')
    target=ship.get('target');current=ship.get('cur_star_system')
    if ship.get('afc_game_loaded') is False or not current or not target or target==current or type(n) is not int or n<1:return None
    pending=ship.get('afc_pending_star')
    if ship.get('status')=='starting_hyperspace' and pending and pending[0]!=target:n+=1
    return dict(remaining=n,total=None,completed=None,destination='Unknown destination',source='Journal')

class RouteETA:
    def __init__(self):
        self.path=None; self.signature=None; self.data=None; self.checked=0.; self.last_info=None
        self.lock=threading.RLock();self.last_source=None
    def read(self, journal, ship, force=False):
        with self.lock:
            path=getattr(journal,'current_log',None)
            if not path: return None
            path=Path(path).parent/'NavRoute.json'; now=time.monotonic()
            if force or path!=self.path or now-self.checked>=1:
                self.checked=now
                try:
                    st=path.stat(); sig=(st.st_mtime_ns,st.st_size)
                    if path!=self.path or sig!=self.signature or self.data is None:
                        self.data=json.loads(path.read_text(encoding='utf-8-sig')); self.signature=sig
                except (OSError,ValueError,TypeError): self.data=None; self.signature=None
                self.path=path
            # Explicit route clear in journal also invalidates an older NavRoute file.
            try:
                clear=ship.get('afc_route_clear_epoch')
                if clear and self.data:
                    ts=datetime.fromisoformat(self.data['timestamp'].replace('Z','+00:00')).timestamp()
                    if ts<=clear: return None
            except (KeyError,ValueError,TypeError,AttributeError): return None
            return route_info(self.data,ship)
    def estimate(self, ap, stats, ship=None, force=False, now=None):
        ship=dict(getattr(ap.jn,'ship',{})) if ship is None else dict(ship)
        info=self.read(ap.jn,ship,force)
        journal_info=journal_route_info(ship)
        if info is None or (journal_info and info['remaining']!=journal_info['remaining']):info=journal_info
        if info is None: return dict(remaining=None,seconds=None,state='Route unavailable',average=None,source='Unavailable')
        info.setdefault('source','NavRoute')
        with self.lock:
            if self.last_source!=info['source']:
                import logging
                logging.getLogger('ed_log').info('ETA route source: %s',info['source']);self.last_source=info['source']
        avg=stats.get('session_recent10_seconds') if stats.get('session_interval_count',0)>=3 else None
        avg=avg or stats.get('recent10_seconds') or stats.get('average_seconds')
        result=dict(info,seconds=None,average=avg,state='Waiting for measured intervals')
        if not info['remaining']: return dict(result,seconds=0,state='Destination system reached')
        if not getattr(ap,'fsd_assist_enabled',False): return dict(result,state='Paused / inactive')
        if not avg or not math.isfinite(avg) or avg<=0: return result
        now=time.time() if now is None else now
        anchor=stats.get('route_last_arrival') or stats.get('route_started')
        elapsed=max(0.,now-anchor) if anchor else 0.
        # Never subtract an overrun from later jumps. If current leg is overdue,
        # keep the remaining later legs + mark the current leg as overdue.
        return dict(result,seconds=(info['remaining']-1)*avg+max(0.,avg-elapsed),state='Current leg overdue' if elapsed>=avg else 'Estimate',elapsed=elapsed)
