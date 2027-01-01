"""Experimental independent stop-and-observe Lighthouse at zero throttle."""
import math,time,json,logging
from pathlib import Path
import numpy as np
from EDAPVisionLab import analyze,templates_for,capture_cone,save_result,overlap,draw

LOG=logging.getLogger(__name__)
OPPOSITE={'YawLeftButton':'YawRightButton','YawRightButton':'YawLeftButton','PitchDownButton':'PitchUpButton','PitchUpButton':'PitchDownButton'}
SEARCH_HOLD=.60
PITCH_HOLD=.30
RING_HOLD=60.
MAX_COMMIT_SECONDS=8.
MIN_YOLO=.65

def yolo_rows(matches,shape):
    """Retain all valid candidates, sort strongest first (never last match wins)."""
    h,w=shape[:2];rows=[]
    for m in matches or []:
        if m.class_name not in ('target','target-occluded'):continue
        q=m.bounding_quad;v=[q.left,q.top,q.right,q.bottom,float(m.match_pct)]
        if not all(math.isfinite(x) for x in v):continue
        l,t,r,b,c=v
        if not (0<=l<r<=w and 0<=t<b<=h and 0<=c<=1 and min(r-l,b-t)>=7):continue
        l,t,r,b=map(round,(l,t,r,b))
        if min(r-l,b-t)<7:continue
        rows.append(dict(kind='target' if m.class_name=='target' else 'occluded',box=[l,t,r-l,b-t],center=[(l+r)/2,(t+b)/2],score=c,method='YOLO'))
    return sorted(rows,key=lambda x:x['score'],reverse=True)

def choose_candidate(groups,yolo):
    """Conservative experimental selection. Filter scores are not probabilities."""
    models=[x for x in yolo if x['score']>=MIN_YOLO]
    if models:
        first=models[0]
        if any(x['score']>=first['score']-.12 and (x['kind']!=first['kind'] or overlap(x['box'],first['box'])<.50) for x in models[1:]):
            return None,'Ambiguous YOLO candidates'
        agree=[g for g in groups if g['kind']==first['kind'] and overlap(g['box'],first['box'])>=.5 and g['support']>=2 and g['mean_score']>=.50]
        if agree:
            return dict(first,source='YOLO + filters',corroborated=True),'Corroborated candidate'
        # Strong YOLO alone can guide, but may never authorize full throttle.
        if first['score']>=.82:
            return dict(first,source='YOLO only',corroborated=False),'YOLO-only candidate'
        return None,'Weak uncorroborated YOLO'
    if groups:
        g=groups[0]
        if g['support']>=3 and g['mean_score']>=.65 and not any(x['rank']>=g['rank']-.12 and (x['kind']!=g['kind'] or overlap(x['box'],g['box'])<.5) for x in groups[1:]):
            return dict(g,source='Filters only',corroborated=False,score=g['mean_score']),'Filter-only candidate'
    return None,'No reliable candidate'

def same_target(a,b):
    if not a or not b or a['kind']!=b['kind']:return False
    return overlap(a['box'],b['box'])>=.5 and math.dist(a['center'],b['center'])<=max(5.,min(a['box'][2:])*.30)

def target_error(c,center):
    return math.dist(c['center'],center)

def correction(c,center,fx,scale=1.):
    dx,dy=[x-y for x,y in zip(c['center'],center)]
    if abs(dx)>=abs(dy):name='YawRightButton' if dx>0 else 'YawLeftButton';err=dx
    else:name='PitchDownButton' if dy>0 else 'PitchUpButton';err=dy
    angle=abs(math.degrees(math.atan2(err,max(1.,fx))))
    # Fixed conservative pacing, not a measured ship rate. Reduce after overshoot.
    return name,max(.035,min(.25,angle*.035*scale))

class GuidedPolicy:
    def __init__(self):
        self.prev=None;self.pending=None;self.last_move=None;self.undo=False
        self.yaw_held=0.;self.ring=0;self.scale=1.;self.stagnant=0
        self.confirm=0;self.aligned_streak=0
    def search(self):
        self.prev=None;self.confirm=0;self.aligned_streak=0;self.pending=None;self.last_move=None
        if self.yaw_held>=RING_HOLD-1e-6:
            self.yaw_held=0.;self.ring+=1
            return 'PitchDownButton',PITCH_HOLD,'Search: next latitude'
        # Reverse sweep every 36 completed rings, still no global timeout.
        name='YawRightButton' if (self.ring//36)%2 else 'YawLeftButton'
        hold=min(SEARCH_HOLD,RING_HOLD-self.yaw_held);self.yaw_held+=hold
        return name,hold,'Search: sweep'
    def step(self,c,center,fx,aligned):
        if self.last_move:
            name,hold,old=self.last_move;self.last_move=None
            bad=c is None or c['kind']!=old['kind'] or target_error(c,center)>target_error(old,center)+3
            if bad and not self.undo:
                self.undo=True;self.prev=None;self.confirm=0;self.aligned_streak=0;self.scale=max(.25,self.scale*.5)
                return OPPOSITE[name],min(.25,hold),'Recovery: reverse last correction'
            if c is not None and abs(target_error(c,center)-target_error(old,center))<=1.5:self.stagnant+=1
            else:self.stagnant=0
            if self.stagnant>=4:
                self.stagnant=0;self.undo=False;return self.search()
        if c is None:
            self.undo=False;return self.search()
        self.undo=False
        if self.prev is None or not same_target(self.prev,c):
            self.prev=c;self.confirm=1;self.aligned_streak=int(aligned)
            return None,0.,'Confirm candidate in next fresh frame'
        self.prev=c;self.confirm+=1
        self.aligned_streak=self.aligned_streak+1 if aligned else 0
        if aligned:
            if self.aligned_streak>=2:return None,0.,'Aligned: eligible for jump'
            return None,0.,'Confirm alignment'
        # If near center but not independently verified, never send full throttle.
        if target_error(c,center)<=3:
            self.stagnant+=1
            if self.stagnant>=4:self.stagnant=0;return self.search()
            return None,0.,'Centered but not verified'
        name,hold=correction(c,center,fx,self.scale)
        self.last_move=(name,hold,c);self.prev=None;self.confirm=0;self.aligned_streak=0
        return name,hold,'Track: '+c['source']

def run_guided(test):
    from EDAPLighthouse import continuous_hold
    from EDAP_data import FlagsInMainShip,FlagsSupercruise,FlagsFsdCharging,FlagsFsdJump,Flags2FsdHyperdriveCharging
    from EDAPAFC import ring_widget,activation_geometry
    from directinput import PressKey,ReleaseKey
    from Screen import set_focus_elite_window
    from MachineLearning import ModelType
    import win32gui
    ap=test.afc.ap;reason='';full=False;commit_at=None;count=0;last_action='initial';last_hold=0.
    policy=GuidedPolicy()
    def status():
        try:return json.loads(Path(ap.status.file_path).read_text(encoding='utf-8'))
        except (OSError,ValueError,TypeError):return {}
    def ship():return dict(getattr(ap.jn,'ship',{}) or {})
    def charged(d):return bool(d.get('Flags',0)&FlagsFsdCharging or d.get('Flags2',0)&Flags2FsdHyperdriveCharging)
    def cockpit(d):return bool(d.get('Flags',0)&FlagsInMainShip and d.get('Flags',0)&FlagsSupercruise and d.get('GuiFocus')==0)
    try:
        d=status();j=ship();origin=j.get('cur_star_system');target=j.get('target')
        if not (origin and target and origin!=target and cockpit(d) and charged(d) and not d.get('Flags',0)&FlagsFsdJump):
            test.state='Start refused: select next star and charge FSD in supercruise';return
        dest=(d.get('Destination') or {}).get('Name')
        if dest and dest!=target:test.state='Start refused: destination does not match route';return
        names=(*OPPOSITE,'SetSpeedZero','SetSpeed100')
        keys={name:ap.keys.keys[name] for name in names}
        templates=templates_for(ap)
        hwnd=win32gui.FindWindow(None,'Elite - Dangerous (CLIENT)')
        if not hwnd:test.state='Elite window unavailable';return
        if win32gui.GetForegroundWindow()!=hwnd:
            set_focus_elite_window();test.stop.wait(.3)
        def stopped():
            nonlocal reason
            if reason:return reason
            if test.stop.is_set() or getattr(ap,'terminate',False):reason='Manual stop / shutdown'
            elif win32gui.GetForegroundWindow()!=hwnd:reason='Elite focus lost'
            else:
                d=status();j=ship()
                if d.get('Flags',0)&FlagsFsdJump or j.get('status')=='starting_hyperspace' or (j.get('cur_star_system') and j['cur_star_system']!=origin):reason='Hyperspace jump detected'
                elif j.get('target') and j['target']!=target:reason='Route target changed'
                elif d and (not cockpit(d) or not charged(d)):reason='Cockpit or FSD charge no longer available'
            return reason
        def pulse(name,seconds):
            if stopped():return 0.
            if not status():raise RuntimeError('Status.json temporarily unavailable before input')
            actual=continuous_hold(keys[name],seconds,PressKey,ReleaseKey,stopped,test.stop.wait)
            LOG.info('LIGHTHOUSE GUIDED input %s %.3f/%.3f',name,actual,seconds)
            if actual<seconds-.02 and not stopped():raise RuntimeError('Incomplete input: '+name)
            return actual
        if pulse('SetSpeedZero',.20)<.18:test.state=reason or 'Zero throttle input unavailable';return
        ap.speed_demand='SCSpeed0'
        test.stop.wait(.8)
        session=time.strftime('%Y%m%d-%H%M%S')+'-%09d'%(time.time_ns()%1_000_000_000)
        root=Path('logs/lighthouse-guided')
        test.folder=root
        LOG.info('LIGHTHOUSE GUIDED START target=%s session=%s',target,session)
        while not stopped():
            try:
                # After the previous pulse has released, request a fresh frame.
                # All filters and YOLO run on exactly the same immutable crop.
                if not status():raise RuntimeError('Status.json temporarily unavailable')
                test.state='Capturing / analyzing stationary snapshot'
                im,meta=capture_cone(ap,'Lighthouse cone',fresh=True)
                raw,views,report=analyze(im,templates)
                ml_error=''
                try:yolo=yolo_rows(ap.mach_learn.model_predict(ModelType.Target,raw,''),raw.shape)
                except Exception as exc:yolo=[];ml_error=str(exc);LOG.warning('GUIDED YOLO: %s',exc)
                c,decision=choose_candidate(report['groups'],yolo)
                fw,fh=meta['full_size'];l,t,r,b=meta['roi']
                center=(fw/2-round(l*fw),fh/2-round(t*fh))
                fx=fh/(2*math.tan(math.radians(float(ap.ver_fov)/2)))
                aligned=False;widget=None;geometry=None
                if c and c['kind']=='target' and c['corroborated']:
                    x,y,w,h=c['box'];box=(x,y,x+w,y+h)
                    widget=ring_widget(raw,box,center,c['score'],False)
                    geometry=activation_geometry(widget,box,(round(l*fw),round(t*fh)),fw,fh,float(ap.hor_fov),float(ap.ver_fov))
                    aligned=bool(geometry and widget.get('inside') and geometry['angle']<=1.0)
                count+=1
                report.update(selected=c,selection=decision,yolo_error=ml_error,widget=widget,geometry=geometry,aligned=aligned,sequence=count)
                report['methods']['YOLO']=yolo
                views['YOLO']=draw(raw,yolo)
                report['display_groups']=([c] if c else [])+[g for g in report['groups'] if not c or overlap(g['box'],c['box'])<.5]
                if stopped():break
                if full:
                    if not aligned or time.monotonic()-commit_at>=MAX_COMMIT_SECONDS:
                        pulse('SetSpeedZero',.20);ap.speed_demand='SCSpeed0';full=False
                        policy=GuidedPolicy();name,hold,action=None,0.,'Jump not started / alignment lost: back to zero'
                    else:name,hold,action=None,0.,'Waiting for actual jump'
                else:
                    name,hold,action=policy.step(c,center,fx,aligned)
                    if action=='Aligned: eligible for jump':name,hold='SetSpeed100',.20
                meta.update(session=session,sequence=count,previous_command=last_action,previous_hold=last_hold,next_command=name,next_hold=hold,decision=action,origin=origin,target=target,throttle_requested=100 if full else 0)
                report['status']=action+' | '+decision
                folder=None;error=''
                try:folder=save_result(raw,views,report,meta,root=root)
                except OSError as exc:error=str(exc)
                with test.lock:
                    test.vision_packet=(raw,views,report,meta,folder,error)
                    test.stats=dict(mode='guided',sequence=count,ring=policy.ring+1,phase=action,folder=str(root),analysis_ms=report['elapsed_ms'],selection=decision,save_error=error)
                    test.state=report['status']
                LOG.info('LIGHTHOUSE GUIDED frame=%d %s %s selected=%s saved=%s',count,action,decision,c,folder or error)
                if stopped():break
                if name:
                    # Re-evaluate the stop state immediately before input.
                    last_hold=pulse(name,hold);last_action=name
                    if name=='SetSpeed100' and last_hold>=.18:
                        full=True;commit_at=time.monotonic();ap.speed_demand='SCSpeed100'
                    test.stop.wait(.35)
                else:test.stop.wait(.25)
            except Exception as exc:
                LOG.warning('LIGHTHOUSE GUIDED retry: %s',exc)
                if full and not stopped():
                    pulse('SetSpeedZero',.20);ap.speed_demand='SCSpeed0';full=False
                test.state='Waiting for usable snapshot: '+str(exc);test.stop.wait(.5)
        test.state=reason or 'Stopped'
    except Exception as exc:
        test.state='Guided test error: '+str(exc);LOG.exception('LIGHTHOUSE GUIDED')
    finally:
        # Never toggle FSD, and never inject keys into a lost-focus window.
        # Explicit stop leaves throttle as last requested; no hidden route restart.
        with test.lock:test.busy=False
        LOG.info('LIGHTHOUSE GUIDED END %s',test.snapshot())
