import os, sys, tempfile, unittest, json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parent))
from EDAPAFC import AFC, ring_widget, trusted, stable, rate_at, smooth_curve, activation_geometry, zone_outline
from EDAPEarlyFSD import EarlyFSD, RecoverableChargeError, heat_percent, sun_histogram, bright_percent, overlay_contaminated, RING_COLORS
from EDAP_data import *
from EDAPFlightStats import system_timer_display
import time, math
import ast
import cv2, numpy as np

class AP:
    def __init__(self):
        self.current_ship_type='explorer_nx'; self.speed_demand='SCSpeed50'
        self.current_ship_cfg={'SCSpeed50':{'YawRate':{'0.5':9.,'30.0':18.,'60.0':18.},'PitchRate':{'0.5':14.},'RollRate':{'5.0':45.}}}
        self.ship_configs={'Ship_Configs':{self.current_ship_type:self.current_ship_cfg,'other':{'keep':1}}}
        self.ap_ckb=lambda *args: None
        self.jn=SimpleNamespace(ship_state=lambda:{'target':'X'})
        self.yaw=9.; self.holds=[]
        self.keys=SimpleNamespace(send=self.send)
    def send(self,key,hold):
        self.holds.append(hold)
        self.yaw-= (1 if key=='YawRightButton' else -1)*hold*24
    def get_compass_target_offset(self):
        return sample(self.yaw)

def sample(y, trust=True):
    return {'yaw':y,'pit':0.,'afc_nav_yaw':y,'afc_trusted':trust,'tar_behind':False,'tar_occ':False,'used_tar':True,'used_nav':False,'afc_inside':False}

class Tests(unittest.TestCase):
    def test_system_timer_docked_and_undocked(self):
        self.assertEqual(system_timer_display({'status':'in_station','afc_system_timer_epoch':100},now=160),'Docked')
        self.assertEqual(system_timer_display({'status':'in_space','afc_system_timer_epoch':100},now=160),'01:00')
        self.assertEqual(system_timer_display({'status':'in_space','afc_system_timer_epoch':None,'afc_arrival_epoch':40},now=160),'02:00')
        self.assertEqual(system_timer_display({'status':'in_space'},now=160),'--:--')
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); self.old=os.getcwd(); os.chdir(self.tmp.name); Path('configs').mkdir(); self.ap=AP(); self.afc=AFC(self.ap); self.afc.begin()
    def tearDown(self): os.chdir(self.old); self.tmp.cleanup()
    def test_curve_persists_after_five(self):
        for i in range(4): self.afc.observe(sample(10),sample(0),.4,self.ap.current_ship_cfg['SCSpeed50']['YawRate'])
        self.assertFalse(Path('configs/ship_configs.json').exists())
        self.afc.observe(sample(10),sample(0),.4,self.ap.current_ship_cfg['SCSpeed50']['YawRate'])
        cfg=json.loads(Path('configs/ship_configs.json').read_text())
        self.assertGreater(cfg['Ship_Configs']['explorer_nx']['SCSpeed50']['YawRate']['10.0'],rate_at({'0.5':9,'30.0':18},10))
        self.assertEqual(cfg['Ship_Configs']['other'],{'keep':1})
        self.assertEqual(cfg['Ship_Configs']['explorer_nx']['SCSpeed50']['PitchRate'],{'0.5':14.})
        self.assertEqual(AFC(self.ap).data['accepted'],5)
    def test_reject_conflicting_motion(self):
        a=sample(10); b=sample(0); b['afc_nav_yaw']=20
        self.afc.observe(a,b,.4,self.ap.current_ship_cfg['SCSpeed50']['YawRate'])
        self.assertEqual(self.afc.data['accepted'],0); self.assertEqual(self.afc.data['rejected'],1)
    def test_oscillation(self):
        with patch('EDAPAFC.sleep',lambda s:None):
            for _ in range(12):
                self.afc.yaw(self.ap.yaw,.8)
                if abs(self.ap.yaw)<.45: break
        self.assertLess(abs(self.ap.yaw),.5); self.assertLess(self.ap.holds[1],self.ap.holds[0]); self.assertLess(self.afc.gain,1.)
    def test_widget(self):
        a=np.zeros((500,900,3),np.uint8); color=(0,180,255)
        cv2.ellipse(a,(450,250),(45,45),0,0,270,color,2); cv2.rectangle(a,(447,247),(453,253),color,-1)
        self.assertTrue(ring_widget(a,(405,205,495,295),(450,250),.9,False)['inside'])
        self.assertFalse(ring_widget(a,(405,205,495,295),(450,250),.9,True))
        self.assertFalse(ring_widget(a,(405,205,495,295),(450,250),.2,False))
        a[:]=0; cv2.rectangle(a,(447,247),(453,253),color,-1)
        self.assertFalse(ring_widget(a,(405,205,495,295),(450,250),.9,False)['inside'])
    def test_widget_stable_stop(self):
        a=sample(.6); a['afc_inside']=True; self.ap.get_compass_target_offset=lambda:a
        with patch('EDAPAFC.sleep',lambda s:None): self.afc.yaw(.6,.1)
        self.assertEqual(self.ap.holds,[])
    def test_trust(self):
        n={'z':1,'afc_conf':.9,'yaw':0,'pit':0}; t={'occ':False,'afc_conf':.9,'yaw':1,'pit':1}
        self.assertTrue(trusted(n,t)); t['yaw']=80; self.assertFalse(trusted(n,t)); t['yaw']=1;n['z']=-1;self.assertFalse(trusted(n,t))
    def test_bad_history(self):
        Path('configs/afc_learning.json').write_text('{bad')
        self.assertFalse(AFC(self.ap).enabled)
    def test_pitch_learning_and_reload(self):
        for i in range(5):
            a=sample(0); b=sample(0); a['pit']=10.; b['pit']=0.; a['afc_nav_pit']=10.; b['afc_nav_pit']=0.
            self.afc.observe(a,b,.4,self.ap.current_ship_cfg['SCSpeed50']['PitchRate'],'pit')
        data=json.loads(Path('configs/ship_configs.json').read_text())
        self.assertGreater(data['Ship_Configs']['explorer_nx']['SCSpeed50']['PitchRate']['10.0'],14.)
        self.assertEqual(AFC(self.ap).data['accepted'],5)
        self.assertEqual(len(Path('configs/afc_samples.jsonl').read_text().splitlines()),5)
    def test_fit_no_overshoot_or_overwrite(self):
        raw={'0.5':9.,'10.0':23.35,'14.0':15.48,'15.0':10.61,'20.0':10.91,'25.0':23.35,'30.0':10.91,'60.0':18.}
        before=raw.copy(); fit=smooth_curve(raw)
        values=[rate_at(fit,x/2) for x in range(121)]
        self.assertEqual(raw,before)
        self.assertTrue(all(a<=b+1e-9 for a,b in zip(values,values[1:])))
        self.assertTrue(all(9<=v<=23.35 for v in values))
        self.ap.current_ship_cfg['SCSpeed50']['YawRate']=raw
        self.assertEqual(self.afc.effective_rate('yaw',10),23.35)
        self.afc.set_option('smooth',True)
        self.assertLess(self.afc.effective_rate('yaw',10),23.35)
        self.assertTrue(AFC(self.ap).options['smooth'])
        self.assertEqual(self.ap.current_ship_cfg['SCSpeed50']['YawRate'],before)
    def test_widget_latches_both_axes(self):
        a=sample(.6); a['afc_inside']=True; a['pit']=1.4
        self.ap.get_compass_target_offset=lambda:a
        with patch('EDAPAFC.sleep',lambda _:None):
            self.afc.yaw(.6,.1); self.afc.pitch(1.4,.1)
        self.assertTrue(self.afc.alignment_ready); self.assertEqual(self.ap.holds,[])
    def test_low_confidence_compass_target_learning(self):
        a=sample(4,False); b=sample(0,False)
        a['afc_target_good']=True; b['afc_target_good']=True
        self.afc.observe(a,b,.3,self.afc.curve('yaw'))
        self.assertEqual(self.afc.data['accepted'],1)
    def test_old_history_preserved(self):
        old={'profiles':{'explorer_nx/SCSpeed50/YawRate':{'2.0':{'samples':[7.305],'baseline':9.45,'previous':None}}},'accepted':4,'rejected':11,'updates':0}
        Path('configs/afc_learning.json').write_text(json.dumps(old))
        a=AFC(self.ap); self.assertEqual(a.data['profiles'],old['profiles']); self.assertEqual(a.data['accepted'],4)
        a.set_option('smooth',True); self.assertEqual(json.loads(a.path.read_text()),old)
    def test_heat_parse(self):
        self.assertEqual(heat_percent(['31 %']),31)
        for v in (None,[],['31'],['31%','50%'],['31%','noise'],['999%']): self.assertIsNone(heat_percent(v))
    def early_fake(self):
        e=EarlyFSD(self.afc); self.afc.early=e; self.afc.options['early_fsd']=True; e.positioned=True
        state={'Flags':FlagsSupercruise|FlagsInMainShip,'Flags2':0,'GuiFocus':0,'Destination':{'Name':'X'}}
        ship={'target':'X','cur_star_system':'A','status':'in_supercruise','is_scooping':False,'fuel_percent':100}
        self.ap.fsd_assist_enabled=True
        self.ap.jn=SimpleNamespace(ship_state=lambda:ship,ship=ship)
        e.status=lambda:state.copy()
        self.ap.is_sun_dead_ahead=lambda _:False; self.ap.scrReg=None
        self.ap.stop_sco_monitoring=lambda:None; self.ap.start_sco_monitoring=lambda:None; self.ap.set_throttle_100=lambda:None
        keys=[]
        def send(key,hold=None):
            keys.append(key)
            if key!='HyperSuperCombination': return
            if state['Flags']&FlagsFsdCharging:
                state['Flags']&=~FlagsFsdCharging; state['Flags2']&=~Flags2FsdHyperdriveCharging
            else:
                state['Flags']|=FlagsFsdCharging; state['Flags2']|=Flags2FsdHyperdriveCharging
        self.ap.keys=SimpleNamespace(send=send)
        off=sample(3); off['afc_zone']={'angle':3.}; off['afc_sun']=(time.monotonic(),(100,)+(0,)*255); self.ap.get_compass_target_offset=lambda:off
        return e,state,ship,keys,off
    def test_early_skip_scoop_or_unknown_status(self):
        e,d,ship,keys,off=self.early_fake(); d['Flags']|=FlagsScoopingFuel
        self.assertFalse(e.try_start(off)); self.assertEqual(keys,[])
        d['Flags']&=~FlagsScoopingFuel; e.reset_scoop(); e.status=lambda:None
        self.assertFalse(e.try_start(off)); self.assertEqual(keys,[])
    def test_early_one_toggle_and_arrival(self):
        e,d,ship,keys,off=self.early_fake()
        self.assertTrue(e.try_start(off)); self.assertTrue(e.owned); self.assertEqual(len(keys),1)
        self.assertFalse(e.check()); self.assertFalse(e.try_start(off)); self.assertEqual(len(keys),1)
        d['Flags']|=FlagsFsdJump
        self.assertTrue(e.check()); e.cancel('stop'); self.assertEqual(len(keys),1)
        d['Flags']&=~(FlagsFsdJump|FlagsFsdCharging); d['Flags2']=0; ship['cur_star_system']='X'
        self.assertTrue(e.finish()); self.assertFalse(e.owned); self.assertEqual(len(keys),1)
    def test_early_overheat_cancels_once(self):
        e,d,ship,keys,off=self.early_fake(); self.assertTrue(e.try_start(off))
        d['Flags']|=FlagsOverHeating
        with self.assertRaises(RuntimeError): e.check()
        self.assertFalse(e.owned); self.assertEqual(len(keys),2)
        e.cancel('again'); self.assertEqual(len(keys),2)
    def test_early_no_position_no_toggle(self):
        e,d,ship,keys,off=self.early_fake(); e.positioned=False
        self.assertFalse(e.try_start(off)); self.assertEqual(keys,[])
    def test_zone_projection(self):
        fx=720/math.tan(math.radians(59.9943/2))
        x=1280+fx*math.tan(math.radians(5))
        g=activation_geometry({'x':1280,'y':720,'arc':True},(x-40,680,x+40,760),(0,0),2560,1440,106.6565,59.9943)
        self.assertAlmostEqual(g['angle'],5.,places=7)
        self.assertAlmostEqual(zone_outline(g,5)[0][0],x,places=7)
        self.assertIsNone(activation_geometry({'x':1280,'y':720,'arc':False},(x-40,680,x+40,760),(0,0),2560,1440,106.6565,59.9943))
    def test_angle_limit_live_and_reload(self):
        e,d,ship,keys,off=self.early_fake(); off['afc_zone']['angle']=5.2
        self.assertFalse(e.try_start(off)); self.assertEqual(keys,[]); self.assertFalse(e.attempted)
        self.afc.set_option('activation_angle',5.5)
        self.assertEqual(AFC(self.ap).options['activation_angle'],5.5)
        self.assertTrue(e.try_start(off)); self.assertEqual(len(keys),1)
        self.afc.set_option('early_fsd',False); self.afc.set_option('activation_angle',1)
        self.assertFalse(e.check()); self.assertEqual(len(keys),1)
    def test_angle_clamp_and_legacy_options(self):
        Path('configs/afc_options.json').write_text(json.dumps({'smooth':True,'early_fsd':True}))
        a=AFC(self.ap); self.assertEqual(a.options['activation_angle'],5.); self.assertTrue(a.options['smooth']); self.assertTrue(a.options['early_fsd'])
        a.set_option('activation_angle',999); self.assertEqual(a.options['activation_angle'],10.)
        a.set_option('activation_angle',float('nan')); self.assertEqual(a.options['activation_angle'],10.)
    def test_scoop_until_full_and_delay(self):
        e,d,ship,keys,off=self.early_fake(); ship['fuel_percent']=92
        e.start_refuel(); self.assertFalse(e.try_start(off))
        e.end_refuel(); self.assertFalse(e.try_start(off)); self.assertFalse(e.attempted)
        ship['fuel_percent']=100; d['Flags']|=FlagsScoopingFuel
        self.assertFalse(e.try_start(off)); d['Flags']&=~FlagsScoopingFuel
        self.assertFalse(e.try_start(off)); e.scoop_clear_since=time.monotonic()-3
        self.assertTrue(e.try_start(off)); self.assertEqual(len(keys),1)
    def test_scoop_resume_resets_delay(self):
        e,d,ship,keys,off=self.early_fake(); e.start_refuel(); e.end_refuel(); e.scoop_clear_since=time.monotonic()-3
        d['Flags']|=FlagsScoopingFuel; self.assertFalse(e.try_start(off)); self.assertIsNone(e.scoop_clear_since)
        d['Flags']&=~FlagsScoopingFuel; self.assertFalse(e.try_start(off)); self.assertEqual(keys,[])
    def test_no_widget_or_conflict_and_retry(self):
        e,d,ship,keys,off=self.early_fake(); g=off.pop('afc_zone')
        self.assertFalse(e.try_start(off)); off['afc_zone']=g; off['afc_conflict']=True
        self.assertFalse(e.try_start(off)); off['afc_conflict']=False
        off['afc_sun']=(time.monotonic(),(90,)+(0,)*254+(10,)); self.assertFalse(e.try_start(off)); self.assertEqual(keys,[])
        self.afc.set_option('star_area',11); self.assertTrue(e.try_start(off)); self.assertEqual(len(keys),1)
    def test_no_blocking_ocr_or_new_capture(self):
        e,d,ship,keys,off=self.early_fake()
        def fail(*args): raise AssertionError('Unexpected OCR / extra inference')
        self.ap.get_compass_target_offset=fail; self.ap.ocr=SimpleNamespace(image_simple_ocr=fail)
        self.assertTrue(e.try_start(off)); self.assertFalse(e.check()); self.assertEqual(len(keys),1)
    def test_overheat_blocks_start(self):
        e,d,ship,keys,off=self.early_fake(); d['Flags']|=FlagsOverHeating
        self.assertFalse(e.try_start(off)); self.assertEqual(keys,[])
    def test_ast_hooks(self):
        folder=Path(__file__).resolve().parent
        for name in ['ED_AP.py','EDShipControl.py','EDAPGui.py','EDAPLiveVision.py','EDAPAFC.py','EDAPEarlyFSD.py','Overlay.py','EDJournal.py']:
            ast.parse((folder/name).read_text(encoding='utf-8'))
        ap=(folder/'ED_AP.py').read_text(encoding='utf-8')
        self.assertIn('if self.afc.early.owned:',ap)
        self.assertIn('early.finish()',ap)
        self.assertIn('self.afc.alignment_ready or early.check()',ap)
    def test_star_histogram_same_crop(self):
        img=np.zeros((100,150,3),np.uint8); img[10:30,10:60]=255
        hist=sun_histogram(img,(100,200,250,300),(110,210,160,250))
        self.assertAlmostEqual(bright_percent(hist,125),50.)
        self.assertEqual(bright_percent(hist,255),0.)
        self.assertIsNone(sun_histogram(img,(100,200,250,300),(0,0,10,10)))
    def test_star_threshold_persistence(self):
        self.afc.set_option('star_threshold',170); self.afc.set_option('star_area',12)
        a=AFC(self.ap); self.assertEqual(a.options['star_threshold'],170); self.assertFalse(a.options['star_default_threshold']); self.assertEqual(a.options['star_area'],12)
        a.set_option('star_threshold',1000); self.assertEqual(a.options['star_threshold'],255)
    def test_star_missing_or_stale(self):
        e,d,ship,keys,off=self.early_fake(); off.pop('afc_sun'); self.assertFalse(e.try_start(off))
        off['afc_sun']=(time.monotonic()-3,(100,)+(0,)*255); self.assertFalse(e.try_start(off)); self.assertEqual(keys,[])
    def test_star_sample_logged_by_current_class(self):
        e,d,ship,keys,off=self.early_fake(); ship['afc_current_star_class']='M'; ship['star_class']='A'
        self.assertTrue(e.try_start(off)); rows=[json.loads(x) for x in Path('configs/afc_star_samples.jsonl').read_text().splitlines()]
        self.assertEqual(rows[0]['star_class'],'M'); self.assertEqual(rows[0]['decision'],'eligible')
    def test_overlay_color_and_projection(self):
        e,d,ship,keys,off=self.early_fake(); off['afc_zone']=activation_geometry({'x':768,'y':432,'arc':True},(760,410,810,450),(512,216),2560,1440,106.6565,59.9943)
        e.publish_zone(off); e.ready=True
        points,color=e.overlay_ring(time.monotonic()); self.assertEqual(color,RING_COLORS['green']); self.assertEqual(len(points),73)
        e.refueling=True; self.assertEqual(e.overlay_ring(time.monotonic())[1],RING_COLORS['gray'])
        self.assertIsNone(e.overlay_ring(time.monotonic()+4))
        img=np.zeros((100,100,3),np.uint8); self.assertFalse(overlay_contaminated(img)); img[0,:10]=tuple(reversed(color)); self.assertTrue(overlay_contaminated(img))
    def test_coarse_hook_precedes_latch(self):
        ap=(Path(__file__).resolve().parent/'ED_AP.py').read_text()
        self.assertIn('if self._afc_coarse_ready(off) or',ap)
        self.assertIn('if not self.afc.early.owned: self.set_throttle_50()',ap)
        import inspect
        self.assertLess(inspect.getsource(AFC.move).index('self.early.try_start(before)'),inspect.getsource(AFC.move).index('self.aligned(before)'))
    def test_no_highgui_in_cv_toggle(self):
        ap=(Path(__file__).resolve().parent/'ED_AP.py').read_text()
        code=ap[ap.index('    def set_cv_view('):ap.index('    def set_randomness(')]
        self.assertNotIn('cv2.',code); self.assertIn('set_legacy(enable)',code)
    def test_circle_equal_radii(self):
        for w,h in ((2560,1440),(3440,1440),(1920,1200)):
            g=activation_geometry({'x':w/2,'y':h/2,'arc':True},(w/2-10,h/2-10,w/2+10,h/2+10),(0,0),w,h,106.6565,59.9943)
            pts=zone_outline(g,10)
            self.assertAlmostEqual(g['fx'],g['fy'])
            self.assertLess(max(math.hypot(x-w/2,y-h/2) for x,y in pts)-min(math.hypot(x-w/2,y-h/2) for x,y in pts),1e-8)
    def arm_fake(self):
        e,d,ship,keys,off=self.early_fake(); e.fine=True
        import threading
        e.watch_event=threading.Event()
        e.watch_observe(off)
        self.assertIsNone(e.watch_since)
        prev=e.watch_candidate; self.assertIsNotNone(prev)
        e.watch_candidate=(prev[0],time.monotonic()-1,prev[2],prev[3])
        e.watch_observe(off); self.assertIsNotNone(e.watch_since)
        return e,d,ship,keys,off
    def test_watchdog_arm_then_force_independent_of_optics(self):
        e,d,ship,keys,off=self.arm_fake()
        e.watch_since=time.monotonic()-181
        e.publish_zone(None)
        d['Flags']|=FlagsOverHeating|FlagsFsdMassLocked
        e.watch_tick(); self.assertEqual(keys.count('HyperSuperCombination'),1)
        self.assertTrue(e.forced and e.owned and e.force_confirmed)
        self.assertTrue(e.check()); self.assertFalse(e.try_start(off)); e.watch_tick()
        self.assertFalse(e.motion('YawRightButton',.1,2,'yaw')); self.assertEqual(keys.count('HyperSuperCombination'),1)
        self.assertEqual(e.timer_snapshot()[1],0)
        e.cancel('stop'); self.assertEqual(keys.count('HyperSuperCombination'),1)
        d['Flags']&=~(FlagsFsdCharging|FlagsFsdJump); ship['cur_star_system']='X'
        self.assertTrue(e.finish()); self.assertFalse(e.owned)
    def test_watchdog_stop_scoop_and_already_charging(self):
        for mode in ('stop','scoop','charging','target','unknown','menu'):
            e,d,ship,keys,off=self.arm_fake(); e.watch_since=time.monotonic()-181
            if mode=='stop': self.ap.fsd_assist_enabled=False
            if mode=='scoop': d['Flags']|=FlagsScoopingFuel
            if mode=='charging': d['Flags']|=FlagsFsdCharging
            if mode=='target': ship['target']='Y'
            if mode=='unknown': e.status=lambda:None
            if mode=='menu': d['GuiFocus']=1
            e.watch_tick(); self.assertEqual(keys,[],mode)
    def test_watchdog_small_motion_does_not_reset(self):
        e,d,ship,keys,off=self.arm_fake(); before=e.watch_since
        self.assertTrue(e.motion('YawRightButton',.05,2,'yaw')); self.assertEqual(e.watch_since,before)
        self.assertTrue(e.motion('PitchUpButton',.2,15,'pit')); self.assertIsNone(e.watch_since)
    def test_watchdog_normal_early_wins(self):
        e,d,ship,keys,off=self.arm_fake(); self.assertTrue(e.try_start(off)); e.watch_since=time.monotonic()-181
        e.watch_tick(); self.assertEqual(keys.count('HyperSuperCombination'),1); self.assertFalse(e.forced)
    def test_watchdog_actual_thread_fires_without_new_image(self):
        e,d,ship,keys,off=self.arm_fake(); e.watch_begin()
        try:
            with e.watch_lock:
                e.watch_context=('A','X'); e.watch_since=time.monotonic()-181
            end=time.monotonic()+2
            while not e.force_confirmed and time.monotonic()<end: time.sleep(.02)
            self.assertTrue(e.force_confirmed); self.assertEqual(keys.count('HyperSuperCombination'),1)
        finally: e.watch_end()
        e.watch_thread.join(1); self.assertFalse(e.watch_thread.is_alive())
    def test_watchdog_options_and_timers(self):
        e,d,ship,keys,off=self.arm_fake(); ship['afc_arrival_epoch']=time.time()-120.5
        self.afc.set_option('watchdog_seconds',90)
        self.assertEqual(AFC(self.ap).options['watchdog_seconds'],90)
        e.watch_since=time.monotonic()-30.1
        elapsed,left,state=e.timer_snapshot(); self.assertEqual(elapsed,120); self.assertEqual(left,60)
        e.watch_end(); self.assertIsNone(e.timer_snapshot()[1])
    def test_watchdog_arming_requires_position_and_scoop_clear(self):
        e,d,ship,keys,off=self.early_fake(); import threading
        e.watch_event=threading.Event(); e.fine=True; e.positioned=False
        e.watch_observe(off); self.assertIsNone(e.watch_candidate)
        e.positioned=True; d['Flags']|=FlagsScoopingFuel
        e.watch_observe(off); self.assertIsNone(e.watch_candidate)
    def test_watchdog_missing_status_fails_without_toggle(self):
        e,d,ship,keys,off=self.arm_fake(); e.status=lambda:None; e.watch_since=time.monotonic()-186
        e.watch_tick(); self.assertEqual(keys,[]); self.assertIsNotNone(e.force_error)
    def test_watchdog_stop_signal_invalidates_worker(self):
        e,d,ship,keys,off=self.arm_fake(); e.watch_since=time.monotonic()-181
        e.watch_stop_signal(); e.watch_tick(); self.assertEqual(keys,[])
    def test_watchdog_pause_resume_retains_time(self):
        e,d,ship,keys,off=self.arm_fake(); e.watch_since=time.monotonic()-42
        e.watch_pause('test charging'); left=e.watch_left()
        e.watch_paused-=10; e.watch_since-=10
        e.watch_resume('test ended')
        self.assertLessEqual(abs(e.watch_left()-left),1)
        self.assertEqual(keys,[])
    def test_target_lost_during_charge_can_complete_without_second_key(self):
        e,d,ship,keys,off=self.arm_fake(); self.assertTrue(e.try_start(off))
        d['Flags']|=FlagsFsdJump
        self.assertTrue(e.fallback_wait('target lost, behind or occluded'))
        self.assertTrue(e.committed); self.assertEqual(keys.count('HyperSuperCombination'),1)
        d['Flags']&=~(FlagsFsdJump|FlagsFsdCharging); d['Flags2']=0; ship['cur_star_system']='X'
        self.assertTrue(e.finish()); e.watch_end()
        self.assertEqual(keys.count('HyperSuperCombination'),1)
    def test_failed_early_charge_resumes_remaining_and_one_final_request(self):
        e,d,ship,keys,off=self.arm_fake(); e.watch_since=time.monotonic()-181
        self.assertTrue(e.try_start(off)); self.assertEqual(e.watch_left(),0)
        d['Flags']&=~FlagsFsdCharging; d['Flags2']=0
        with self.assertRaises(RecoverableChargeError): e.check()
        # fake arming event has no worker, start the real worker without resetting deadline
        e.watch_event=None
        try:
            self.assertTrue(e.fallback_wait('charge ended')); self.assertTrue(e.check())
            self.assertEqual(keys.count('HyperSuperCombination'),2)
            e.watch_tick(); self.assertEqual(keys.count('HyperSuperCombination'),2)
            d['Flags']&=~FlagsFsdCharging; d['Flags2']=0
            with self.assertRaises(RuntimeError): e.finish()
            self.assertIn('FAILED',e.force_error)
            self.ap.set_throttle_0=lambda:keys.append('SetSpeedZero')
            e.stop_after_failure(); self.assertIn('SetSpeedZero',keys)
            e.watch_tick(); self.assertEqual(keys.count('HyperSuperCombination'),2)
        finally: e.watch_end()
    def test_unarmed_optical_loss_arms_fallback(self):
        e,d,ship,keys,off=self.early_fake()
        # Advance monotonic clock only after fallback arming, without waiting 180s.
        arm=e.watch_arm
        def quick(context,reason):
            arm(context,reason); e.watch_since-=181
        e.watch_arm=quick
        try:
            self.assertTrue(e.fallback_wait('three missing observations')); self.assertTrue(e.check())
            self.assertEqual(keys.count('HyperSuperCombination'),1)
        finally: e.watch_end()
    def test_forced_timeout_has_total_60s_limit_even_if_jump_seen(self):
        e,d,ship,keys,off=self.arm_fake(); e.watch_since=time.monotonic()-181; e.watch_tick()
        self.assertTrue(e.force_confirmed); d['Flags']|=FlagsFsdJump; e.started-=61
        with self.assertRaisesRegex(RuntimeError,'60s'): e.finish()
        e.watch_tick(); self.assertEqual(keys.count('HyperSuperCombination'),1)
        self.ap.set_throttle_0=lambda:keys.append('SetSpeedZero')
        e.stop_after_failure(); self.assertNotIn('SetSpeedZero',keys)
    def test_normal_charge_owns_same_toggle(self):
        e,d,ship,keys,off=self.arm_fake(); e.request_normal(); e.watch_tick()
        self.assertTrue(e.owned and e.normal_owned); self.assertFalse(e.forced)
        self.assertEqual(keys.count('HyperSuperCombination'),1)
        self.assertIsNotNone(e.watch_paused)
    def test_watchdog_logging_lifecycle(self):
        e,d,ship,keys,off=self.arm_fake(); logs=[]; self.afc.ap.ap_ckb=lambda *args:logs.append(args[-1])
        e.watch_pause('loading'); e.watch_resume('idle'); e.watch_since-=31; e.watch_tick(); e.watch_end()
        for word in ('PAUSED','RESUMED','RUNNING','CANCELLED','RESET'):
            self.assertTrue(any(word in msg for msg in logs),word)
    def test_preview_settings_persist(self):
        self.assertEqual(self.afc.options['preview_percent'],50)
        self.afc.set_option('preview_percent',25); self.afc.set_option('preview_fps',5)
        a=AFC(self.ap); self.assertEqual(a.options['preview_percent'],25); self.assertEqual(a.options['preview_fps'],5)
    def test_warning_shape_ignores_overlay_text(self):
        from EDAPEarlyFSD import warning_triangle, _WARNING
        im=np.zeros((150,300,3),np.uint8)
        m=_WARNING.astype(bool); roi=im[50:75,110:144]; roi[m]=(0,0,230)
        roi[9:20,:]=(0,175,255)
        score,box=warning_triangle(im); self.assertGreater(score,.95); self.assertEqual(box,(110,50,144,75))
        im[:]=0; im[50:75,110:144]=(0,0,230)
        self.assertLess(warning_triangle(im)[0],.78)
        im[:]=0; im[50:75,110:144]=(0,175,255)
        self.assertEqual(warning_triangle(im)[0],0.)
    def test_warning_shape_moved_scaled(self):
        from EDAPEarlyFSD import warning_triangle, _WARNING
        mask=cv2.resize(_WARNING,(40,30),interpolation=cv2.INTER_NEAREST).astype(bool)
        im=np.zeros((180,400,3),np.uint8); im[95:125,260:300][mask]=(0,0,240)
        score,box=warning_triangle(im); self.assertGreater(score,.78); self.assertLess(abs(box[0]-260),4)
    def test_unstable_recovery_rejected(self):
        from EDAPEarlyFSD import stable_recovery
        a=sample(5); b=sample(90); self.assertFalse(stable_recovery(a,b))
        self.assertTrue(stable_recovery(a,sample(5.5)))
        b=sample(5); b['afc_conflict']=True; self.assertFalse(stable_recovery(a,b))
    def test_charged_recovery_pulses_without_fsd_toggle(self):
        e,d,ship,keys,off=self.arm_fake(); e.watch_since=time.monotonic()-181; e.watch_tick()
        e.scan_warning=lambda:True; off.update({'yaw':20.,'pit':0.}); self.ap.get_compass_target_offset=lambda:off.copy()
        e.recover_last=0; e.recover_step(True); e.recover_last=0; e.recover_step(True)
        self.assertIn('YawRightButton',keys); self.assertEqual(keys.count('HyperSuperCombination'),1)
        self.assertEqual(self.afc.stats.snapshot()['warning_recoveries'],1)
        off['yaw']=12.; e.recover_last=0; e.recover_step(True); e.recover_last=0; e.recover_step(True)
        self.assertTrue(e.rescue_progress)
        d['Flags']|=FlagsFsdJump; before=len(keys); e.recover_last=0; e.recover_step(True); self.assertEqual(len(keys),before)
        self.assertEqual(keys.count('HyperSuperCombination'),1)
    def test_recovery_no_steering_without_warning(self):
        e,d,ship,keys,off=self.arm_fake(); e.watch_since=time.monotonic()-181; e.watch_tick()
        e.scan_warning=lambda:False; off['yaw']=20.
        before=len(keys); e.recover_last=0; e.recover_step(True); e.recover_last=0; e.recover_step(True); self.assertEqual(len(keys),before)
    def test_unarmed_recovery_retains_watchdog_deadline(self):
        e,d,ship,keys,off=self.arm_fake(); e.recovery=True; old=e.watch_since
        off['yaw']=12.; self.ap.get_compass_target_offset=lambda:off.copy()
        e.recover_last=0;e.recover_step(False); e.recover_last=0;e.recover_step(False)
        self.assertIn('YawRightButton',keys); self.assertEqual(e.watch_since,old); self.assertNotIn('HyperSuperCombination',keys)
    def test_stats_confirmed_arrivals_no_replay(self):
        from EDAPAFC import FlightStats
        st=self.afc.stats; st.start_route(); self.assertFalse(st.arrival({'cur_star_system':'B','afc_arrival_epoch':50},'A','B',100))
        self.assertTrue(st.arrival({'cur_star_system':'B','afc_arrival_epoch':110},'A','B',100))
        self.assertFalse(st.arrival({'cur_star_system':'B','afc_arrival_epoch':110},'A','B',100))
        self.assertTrue(st.arrival({'cur_star_system':'C','afc_arrival_epoch':140},'B','C',100))
        self.assertEqual(FlightStats().snapshot()['jumps'],2); self.assertEqual(st.snapshot()['average_seconds'],30.)
        st.reset(); self.assertEqual(FlightStats().snapshot()['jumps'],0)
    def test_remote_private_only(self):
        from EDAPRemote import private_address,COMMANDS
        self.assertTrue(private_address('192.168.178.20'));self.assertTrue(private_address('10.0.0.1'));self.assertTrue(private_address('127.0.0.1'))
        self.assertFalse(private_address('8.8.8.8'));self.assertFalse(private_address('evil.example'));self.assertNotIn('arbitrary_key',COMMANDS)
    def test_remote_loopback_http(self):
        from EDAPRemote import RemoteServer
        import urllib.request, urllib.error, socket
        e,d,ship,keys,off=self.early_fake(); self.ap.fsd_assist_enabled=False; self.ap.afc=self.afc
        root=SimpleNamespace(after=lambda *x:1,after_cancel=lambda *x:None)
        gui=SimpleNamespace(root=root,ed_ap=self.ap,callback=lambda *x:keys.append(x))
        remote=RemoteServer(gui); remote.port=0; remote.start()
        try:
            base='http://127.0.0.1:'+str(remote.http.server_port)
            with urllib.request.urlopen(base+'/') as r: self.assertIn(b'AFC 0.1.14',r.read())
            with urllib.request.urlopen(base+'/status') as r:self.assertFalse(json.load(r)['active'])
            req=urllib.request.Request(base+'/command',data=b'{"command":"start"}',headers={'Content-Type':'application/json','X-AFC-Token':remote.token})
            with urllib.request.urlopen(req) as r:self.assertEqual(r.status,202)
            remote.poll();self.assertIn(('fsd_start',),keys)
            req=urllib.request.Request(base+'/command',data=b'{"command":"stop"}')
            with self.assertRaises(urllib.error.HTTPError) as error:urllib.request.urlopen(req)
            self.assertEqual(error.exception.code,403)
        finally:remote.stop()

    def test_throttle50_does_not_override_owned_fsd(self):
        # Execute the actual production method without importing Win32 UI modules.
        tree=ast.parse((Path(__file__).resolve().parent/'ED_AP.py').read_text())
        node=next(n for n in ast.walk(tree) if isinstance(n,ast.FunctionDef) and n.name=='set_throttle_50')
        ns={'FlagsSupercruise':FlagsSupercruise};exec(compile(ast.Module(body=[node],type_ignores=[]),'<throttle>','exec'),ns)
        e,d,ship,keys,off=self.early_fake(); self.ap.afc=self.afc
        self.ap.status=SimpleNamespace(get_flag=lambda flag:True);self.ap.speed_demand='SCSpeed100'
        e.owned=True;ns['set_throttle_50'](self.ap)
        self.assertEqual(self.ap.speed_demand,'SCSpeed100');self.assertEqual(keys,[])
        self.assertFalse(e.motion('SetSpeed50',1,0,'throttle'));self.assertEqual(keys,[])
        e.owned=False;ns['set_throttle_50'](self.ap)
        self.assertEqual(self.ap.speed_demand,'SCSpeed50');self.assertEqual(keys,['SetSpeed50'])
    def test_warning_restores_full_throttle_once(self):
        e,d,ship,keys,off=self.early_fake();self.assertTrue(e.try_start(off))
        self.ap.speed_demand='SCSpeed50';off['yaw']=0.
        def full():
            self.ap.speed_demand='SCSpeed100';keys.append('SetSpeed100')
        self.ap.set_throttle_100=full;e.scan_warning=lambda:True
        for _ in range(3):e.recover_last=0;e.recover_step(True)
        self.assertEqual(keys.count('SetSpeed100'),1);self.assertEqual(keys.count('HyperSuperCombination'),1)
        self.assertEqual(self.ap.speed_demand,'SCSpeed100')
        d['Flags']|=FlagsFsdJump;e.recover_last=0;e.recover_step(True)
        self.assertEqual(keys.count('SetSpeed100'),1)
    def test_remote_visible_not_focused_and_occlusion(self):
        from EDAPRemote import visible_client
        rects={2:(2560,0,4000,900),3:(0,0,2560,1440)}
        above={1:2,2:0,3:0}
        g=SimpleNamespace(IsWindow=lambda h:True,IsWindowVisible=lambda h:True,IsIconic=lambda h:False,
          GetClientRect=lambda h:(0,0,2560,1440),ClientToScreen=lambda h,p:p,
          GetWindow=lambda h,relation:above[h],GetWindowRect=lambda h:rects[h],GetForegroundWindow=lambda:2)
        self.assertEqual(visible_client(g,1)[0],(0,0,2560,1440))
        rects[2]=(100,100,200,200);self.assertIsNone(visible_client(g,1)[0])
        above[1]=3;self.assertIsNotNone(visible_client(g,1,3)[0])
        g.IsIconic=lambda h:h==1;self.assertIn('minimiert',visible_client(g,1)[1])
        self.assertIsNone(visible_client(g,0)[0])
    def test_remote_capture_rate_limit_and_low_resolution(self):
        from EDAPRemote import RemoteServer
        import io,threading
        r=RemoteServer(SimpleNamespace(ed_ap=self.ap,root=None))
        grabbed=[];g=SimpleNamespace(FindWindow=lambda *x:1,IsWindow=lambda h:True,IsWindowVisible=lambda h:True,IsIconic=lambda h:False,
          GetClientRect=lambda h:(0,0,2560,1440),ClientToScreen=lambda h,p:p,GetWindow=lambda h,relation:0,GetForegroundWindow=lambda:2)
        class Capture:
            monitors=[{'left':0,'top':0,'width':7680,'height':1440}]
            def __enter__(self):return self
            def __exit__(self,*args):pass
            def grab(self,rect):grabbed.append(rect);return np.zeros((1440,2560,4),np.uint8)
        with patch.dict(sys.modules,{'win32gui':g,'mss':SimpleNamespace(mss=Capture)}), patch('EDAPRemote.lower_capture_priority',return_value=None):
            data,error=r.capture();self.assertEqual(error,'');self.assertIsNotNone(data)
            im=cv2.imdecode(np.frombuffer(data,np.uint8),cv2.IMREAD_COLOR);self.assertEqual(im.shape,(180,320,3))
            self.assertEqual(r.capture()[0],data);self.assertEqual(len(grabbed),1)
            r.image_at-=2;r.image_slow_until=0;g.IsIconic=lambda h:True
            self.assertIsNone(r.capture()[0]);self.assertEqual(len(grabbed),1)
            self.assertIn('minimiert',r.image_error)
    def test_remote_image_backoff_and_lock(self):
        from EDAPRemote import RemoteServer
        r=RemoteServer(SimpleNamespace(ed_ap=self.ap,root=None));r.image_slow_until=time.monotonic()+10
        self.assertIn('Rechenzeit',r.capture()[1]);self.assertIsNone(r.last_image)
        with r.image_lock:self.assertIn('beschäftigt',r.capture()[1])

    def test_wgc_buffer_owned_fresh_and_geometry(self):
        from EDAPCapture import WindowCapture
        import threading
        raw=np.zeros((120,160,4),np.uint8);raw[:]=[9,20,220,255]
        g=SimpleNamespace(FindWindow=lambda *a:42,IsWindow=lambda h:True,IsWindowVisible=lambda h:True,IsIconic=lambda h:False,GetClientRect=lambda h:(0,0,160,120),ClientToScreen=lambda h,p:p,GetForegroundWindow=lambda:999)
        class Fake:
            def __init__(self,**kw):self.kw=kw;self.handlers={};self.stopped=False
            def event(self,f):self.handlers[f.__name__]=f;return f
            def emit(self):self.handlers['on_frame_arrived'](SimpleNamespace(frame_buffer=raw),self)
            def start_free_threaded(self):self.emit();return self
            def stop(self):self.stopped=True
        cap=WindowCapture((0,0,160,120),g,Fake)
        try:
            self.assertEqual(cap.capture.kw['window_hwnd'],42);self.assertEqual(cap.capture.kw['minimum_update_interval'],100)
            raw[:]=0;self.assertEqual(cap.frame()[0,0,2],220);self.assertFalse(cap.frame().flags.writeable)
            cap.mark_motion();raw[:]=[1,2,3,255]
            timer=threading.Timer(.13,cap.capture.emit);timer.start()
            self.assertEqual(cap.frame(flight=True)[0,0,2],3);timer.join()
            with cap.cv:cap.latest=(cap.seq,time.monotonic()-1,cap.latest[2])
            with self.assertRaises(RuntimeError):cap.frame()
            cap.capture.emit();g.IsIconic=lambda h:True
            with self.assertRaises(RuntimeError):cap.frame()
        finally:cap.close()
        self.assertTrue(cap.capture.stopped)
    def test_capture_switch_persistence_and_failed_switch(self):
        from EDAPCapture import CaptureSource,idle
        class Fake:
            def __init__(self,expected):self.closed=False
            def status(self):return {'ok':True}
            def close(self):self.closed=True
        source=CaptureSource((0,0,160,120),factory=Fake)
        self.assertEqual(source.method,'MSS');source.select('WGC');old=source.session
        self.assertEqual(json.loads(Path('configs/afc_capture.json').read_text())['method'],'WGC')
        restarted=CaptureSource((0,0,160,120),factory=Fake);self.assertEqual(restarted.method,'WGC');restarted.close()
        source.select('MSS');self.assertTrue(old.closed)
        def fail(*a):raise RuntimeError('init failed')
        source.factory=fail
        with self.assertRaises(RuntimeError):source.select('WGC')
        self.assertEqual(source.method,'MSS');self.assertEqual(json.loads(Path('configs/afc_capture.json').read_text())['method'],'MSS')
        Path('configs/afc_capture.json').write_text('{"method":"WGC"}')
        unavailable=CaptureSource((0,0,160,120),factory=fail);self.assertEqual(unavailable.method,'WGC');self.assertFalse(unavailable.status()['ok'])
        unavailable.select('MSS');self.assertEqual(unavailable.method,'MSS')
        self.assertTrue(idle(self.ap));self.ap.afc_route_busy=True;self.assertFalse(idle(self.ap))
    def test_remote_wgc_uses_shared_buffer(self):
        from EDAPRemote import RemoteServer
        calls=[];img=np.zeros((1440,2560,4),np.uint8);img[:]=[4,30,220,255]
        self.ap.scr=SimpleNamespace(capture_source=SimpleNamespace(method='WGC',frame=lambda flight:calls.append(flight) or img))
        r=RemoteServer(SimpleNamespace(ed_ap=self.ap,root=None))
        with patch.dict(sys.modules,{'win32gui':SimpleNamespace(),'mss':SimpleNamespace()}),patch('EDAPRemote.lower_capture_priority',return_value=None):
            data,error=r.capture();self.assertEqual(error,'');self.assertEqual(calls,[False]);self.assertEqual(cv2.imdecode(np.frombuffer(data,np.uint8),cv2.IMREAD_COLOR).shape,(180,320,3))
            self.assertEqual(r.capture()[0],data);self.assertEqual(calls,[False])
    def test_screen_wgc_preserves_channels_and_roi(self):
        tree=ast.parse((Path(__file__).resolve().parent/'Screen.py').read_text());node=next(n for n in ast.walk(tree) if isinstance(n,ast.FunctionDef) and n.name=='get_screen')
        ns={'cv2':cv2,'array':np.array};exec(compile(ast.Module(body=[node],type_ignores=[]),'Screen.py','exec'),ns)
        img=np.zeros((120,160,4),np.uint8);img[:]=[4,30,220,255];img.flags.writeable=False
        fake=SimpleNamespace(mon={'top':0,'left':0},monitor_number=1,capture_source=SimpleNamespace(method='WGC',frame=lambda flight:img),capture_active=lambda:False,_warn_capture_failure=lambda *a:None)
        bgra=ns['get_screen'](fake,10,20,30,45,False);self.assertEqual(bgra.shape,(25,20,4));self.assertEqual(list(bgra[0,0]),[4,30,220,255]);self.assertTrue(bgra.flags.writeable)
        rgb=ns['get_screen'](fake,10,20,30,45,True);self.assertEqual(list(rgb[0,0]),[220,30,4])
        self.assertIsNone(ns['get_screen'](fake,-1,0,30,45,False))
        fake.capture_active=lambda:True
        with self.assertRaises(RuntimeError):ns['get_screen'](fake,-1,0,30,45,False)
    def test_remote_focus_refusal_does_not_send(self):
        from EDAPRemote import RemoteServer
        e,d,ship,keys,off=self.early_fake();self.ap.afc=self.afc;self.ap.fsd_assist_enabled=False
        d['Flags']=FlagsInMainShip|FlagsSupercruise;d['GuiFocus']=0
        self.ap.keys.keys={'PitchUpButton':{}};sent=[];self.ap.keys.send=lambda *a,**k:sent.append((a,k))
        focus=[2];g=SimpleNamespace(FindWindow=lambda *a:1,IsWindowVisible=lambda h:True,IsIconic=lambda h:False,GetForegroundWindow=lambda:focus[0],SetForegroundWindow=lambda h:None)
        r=RemoteServer(SimpleNamespace(ed_ap=self.ap,root=None))
        with patch.dict(sys.modules,{'win32gui':g}):
            self.assertIn('Fokuswechsel',r.execute('up'));self.assertFalse(sent)
            g.SetForegroundWindow=lambda h:focus.__setitem__(0,h)
            self.assertIn('Ausgeführt',r.execute('up'));self.assertEqual(sent[0][0],('PitchUpButton',));self.assertEqual(sent[-1][1],{'state':0})

    def test_route_eta_live_and_pause(self):
        from EDAPFlightStats import RouteETA
        route={'event':'NavRoute','timestamp':'2026-11-28T12:00:00Z','Route':[{'StarSystem':n} for n in 'ABCD']}
        Path('NavRoute.json').write_text(json.dumps(route))
        self.ap.jn=SimpleNamespace(current_log=str(Path('Journal.test.log').resolve()),ship={'cur_star_system':'B','target':'C'})
        self.ap.fsd_assist_enabled=True; reader=RouteETA(); st={'recent10_seconds':100,'average_seconds':130,'route_last_arrival':1000}
        e=reader.estimate(self.ap,st,now=1020); self.assertEqual(e['remaining'],2);self.assertEqual(e['seconds'],180)
        self.assertEqual(e['completed'],1);self.assertEqual(e['destination'],'D')
        e=reader.estimate(self.ap,st,now=1150);self.assertEqual(e['seconds'],100);self.assertEqual(e['state'],'Current leg overdue')
        self.ap.fsd_assist_enabled=False;self.assertIsNone(reader.estimate(self.ap,st,now=1020)['seconds'])
        self.ap.fsd_assist_enabled=True;self.ap.jn.ship.update(cur_star_system='D',target=None)
        self.assertEqual(reader.estimate(self.ap,st)['seconds'],0)
    def test_route_eta_clear_replot_and_missing(self):
        from EDAPFlightStats import RouteETA
        p=Path('NavRoute.json');self.ap.jn=SimpleNamespace(current_log=str(Path('Journal.test.log').resolve()),ship={'cur_star_system':'A','target':'B'});self.ap.fsd_assist_enabled=True
        st={'average_seconds':100};r=RouteETA();self.assertIsNone(r.estimate(self.ap,st)['remaining'])
        def route(names):p.write_text(json.dumps({'event':'NavRoute','timestamp':'2026-11-28T12:00:00Z','Route':[{'StarSystem':n} for n in names]}))
        route('ABC');self.assertEqual(r.estimate(self.ap,st,force=True)['remaining'],2)
        route('ABCD');self.assertEqual(r.estimate(self.ap,st,force=True)['remaining'],3)
        self.ap.jn.ship['target']='Z';self.assertIsNone(r.estimate(self.ap,st,force=True)['remaining'])
        self.ap.jn.ship.update(target='B',afc_route_clear_epoch=2e9);self.assertIsNone(r.estimate(self.ap,st,force=True)['remaining'])
        p.write_text('{'); self.assertIsNone(r.estimate(self.ap,st,force=True)['remaining'])
    def test_route_hyperspace_target_advanced(self):
        from EDAPFlightStats import route_info
        route={'event':'NavRoute','Route':[{'StarSystem':n} for n in 'ABC']}
        ship={'cur_star_system':'A','target':'C','status':'starting_hyperspace','afc_pending_star':('B',123,'M')}
        self.assertEqual(route_info(route,ship)['remaining'],2)
        ship['status']='in_supercruise';self.assertIsNone(route_info(route,ship))
    def test_stats_migration_history_reset(self):
        from EDAPAFC import FlightStats
        p=Path('configs/afc_flight_stats.json');p.write_text(json.dumps({'jumps':6,'interval_count':5,'interval_seconds':600}))
        st=FlightStats();self.assertEqual(st.snapshot()['average_seconds'],120);self.assertIsNone(st.snapshot()['recent10_seconds'])
        st.start_route();st.arrival({'cur_star_system':'B','afc_arrival_epoch':110},'A','B',100)
        st.arrival({'cur_star_system':'C','afc_arrival_epoch':210},'B','C',100);st.alignment(15,3,'explorer_nx')
        st=FlightStats();self.assertEqual(st.snapshot()['recent10_seconds'],100);self.assertEqual(st.snapshot()['interval_count'],6);self.assertEqual(st.histories()[1][0]['pulses'],3)
        st.start_route();st.arrival({'cur_star_system':'D','afc_arrival_epoch':9999},'C','D',9990);self.assertEqual(st.snapshot()['history_count'],1)
        st.reset();self.assertEqual(FlightStats().histories(),([],[]))
    def test_curve_reference_and_quality(self):
        a=self.afc; a.save_references();key=a.profile('yaw'); ref=dict(a.data['reference_curves'][key]);curve=a.curve('yaw')
        a.last_used['yaw']={'profile':key,'rate':25.,'hold':.4}
        for _ in range(5):a.observe(sample(10),sample(0),.4,curve)
        self.assertEqual(a.data['reference_curves'][key],ref);self.assertEqual(len(a.data['quality'][key]),5);self.assertEqual(a.data['quality'][key][0]['active_error'],0.)
        self.assertIn(key,a.data['last_updates']); self.assertEqual(AFC(self.ap).data['reference_curves'][key],ref)

    def test_vision_motion_calibration_and_switch(self):
        a=self.afc;v=a.vision
        def obs(y,n=.69,t=.93):return {'afc_vision':v.evaluate({'afc_conf':n,'yaw':y,'pit':0,'z':1},{'afc_conf':t,'yaw':y,'pit':0,'occ':False})}
        self.assertFalse(v.enabled());self.assertEqual(v.active()['compass_only'],.75)
        a.set_option('adaptive_vision',True)
        for _ in range(5):v.observe_motion(obs(10),obs(5),'yaw')
        self.assertEqual(v.active()['compass_only'],.74);self.assertEqual(v.snapshot()['confirmed'],5)
        for _ in range(60):v.observe_motion(obs(10),obs(5),'yaw')
        self.assertEqual(v.active()['compass_only'],.69)
        old=obs(10); a.set_option('adaptive_vision',False); self.assertEqual(v.active()['compass_only'],.75)
        a.set_option('adaptive_vision',True); self.assertEqual(v.compass_threshold(old),.75)
        self.assertEqual(AFC(self.ap).vision.active()['compass_only'],.69)
        v.reset();self.assertEqual(v.active()['compass_only'],.75)
    def test_vision_conflict_and_stale_refusal(self):
        a=self.afc;v=a.vision;a.set_option('adaptive_vision',True)
        v.data['thresholds']['compass_only']=.65
        nav={'afc_conf':.7,'yaw':10,'pit':0,'z':1};tar={'afc_conf':.9,'yaw':30,'pit':0,'occ':False}
        x={'afc_vision':v.evaluate(nav,tar),'afc_conflict':True}
        self.assertEqual(v.compass_threshold(x),.75);self.assertFalse(v.steering(x).get('afc_vision_steer'))
        v.observe_motion(x,x,'yaw');self.assertEqual(v.data['rejected'],1)
        x={'afc_vision':v.evaluate(nav,None)};self.assertEqual(v.compass_threshold(x),.65)
        x['afc_vision']['stamp']-=10;self.assertEqual(v.compass_threshold(x),.75)
    def test_vision_does_not_change_fsd_gates(self):
        e,d,ship,keys,off=self.early_fake();self.afc.set_option('adaptive_vision',True)
        off['afc_trusted']=False;off['afc_target_good']=False;off['afc_vision_steer']=True
        self.assertFalse(e.try_start(off));self.assertEqual(keys,[])
    def test_active_time_and_extrema(self):
        from EDAPAFC import FlightStats
        with patch('EDAPAFC.monotonic',return_value=100) as clock:
            st=FlightStats();st.set_active(True);clock.return_value=112;st.checkpoint();self.assertEqual(FlightStats().snapshot()['active_seconds'],12)
            clock.return_value=120;st.set_active(False);self.assertEqual(st.snapshot()['active_seconds'],20)
            clock.return_value=200;self.assertEqual(st.snapshot()['active_seconds'],20);st.set_active(True);clock.return_value=205;st.reset();self.assertEqual(st.snapshot()['active_seconds'],0)
        for system,origin,stamp in [('B','A',100),('C','B',180),('D','C',300)]:st.arrival({'cur_star_system':system,'afc_arrival_epoch':stamp},origin,system,90)
        self.assertEqual(st.snapshot()['recent_intervals'],[80,120]);self.assertEqual(FlightStats().snapshot()['min_seconds'],80);self.assertEqual(st.snapshot()['max_seconds'],120)
    def test_watchdog_session_resets_but_totals_survive(self):
        from EDAPAFC import FlightStats
        st=FlightStats();st.start_route();st.add('watchdog_starts');st.add('watchdog_success')
        self.assertEqual(st.snapshot()['watchdog_session']['watchdog_starts'],1)
        st.start_route();self.assertEqual(st.snapshot()['watchdog_session']['watchdog_starts'],0);self.assertEqual(st.snapshot()['watchdog_starts'],1)
        st.add('watchdog_starts');new=FlightStats();self.assertEqual(new.snapshot()['watchdog_session']['watchdog_starts'],0);self.assertEqual(new.snapshot()['watchdog_starts'],2)
    def test_refuel_is_attributed_to_departure_system(self):
        from EDAPAFC import FlightStats
        st=FlightStats();st.start_route();st.arrival({'cur_star_system':'B','afc_arrival_epoch':100},'A','B',90)
        st.refuel(35,True);st.arrival({'cur_star_system':'C','afc_arrival_epoch':230},'B','C',90)
        st.refuel(10,False);st.arrival({'cur_star_system':'D','afc_arrival_epoch':320},'C','D',90)
        hist,_=FlightStats().histories();self.assertEqual(hist[0]['origin'],'B');self.assertEqual(hist[0]['refuel_seconds'],35);self.assertTrue(hist[0]['refuel']);self.assertFalse(hist[1]['refuel']);self.assertTrue(hist[1]['refuel_attempt'])
        self.assertEqual(st.snapshot()['flight_average_seconds'],87.5);self.assertEqual(st.snapshot()['recent_refuel'],[35,10]);self.assertEqual(st.snapshot()['recent_refuel_ok'],[True,False])
    def test_stable_learning_without_steering(self):
        v=self.afc.vision;self.afc.set_option('adaptive_vision',True)
        with patch('EDAPAdaptiveVision.time.monotonic',return_value=100) as clock:
            for i in range(12):
                clock.return_value=100+i*2.1
                obs={'afc_vision':v.evaluate({'afc_conf':.68,'yaw':5,'pit':1,'z':1},{'afc_conf':.92,'yaw':5,'pit':1,'occ':False})}
                v.observe_stable(obs,('A','B','SCSpeed50'))
        self.assertLess(v.active()['compass_only'],.75);self.assertGreater(v.snapshot()['counts']['compass_only'],0)
    def test_compass_only_motion_trial(self):
        v=self.afc.vision;self.afc.set_option('adaptive_vision',True)
        def obs(y):return {'afc_vision':v.evaluate({'afc_conf':.68,'yaw':y,'pit':0,'z':1},None),'used_nav':True}
        self.assertTrue(v.probation(obs(10),obs(10)))
        for _ in range(5):v.observe_motion(obs(10),obs(6),'yaw',expected=4)
        self.assertEqual(v.active()['compass_only'],.74)
        old=v.snapshot()['counts']['compass_only'];v.observe_motion(obs(10),obs(14),'yaw',expected=4);self.assertEqual(v.snapshot()['counts']['compass_only'],old)
    def test_gui_mailbox_cannot_wait_for_gui_lock(self):
        from EDAPHealth import GuiMailbox
        import threading
        box=GuiMailbox();guard=threading.Lock();seen=[];done=threading.Event()
        def worker():
            with guard:box.post('log','watchdog');done.set()
        t=threading.Thread(target=worker);t.start();self.assertTrue(done.wait(1));t.join(1)
        with guard:box.drain(lambda m,b:seen.append((m,b)))
        self.assertEqual(seen,[('log','watchdog')]);self.assertFalse(box.post('log','main'))
    def test_deferred_persistence_does_not_wait_for_disk(self):
        from EDAPHealth import DeferredJSON
        import threading
        entered=threading.Event();release=threading.Event();seen=[]
        def write(path,data):entered.set();release.wait(2);seen.append(data)
        writer=DeferredJSON(write)
        try:
            data={'a':1};writer.submit('stats.json',data);self.assertTrue(entered.wait(1));data['a']=2;writer.submit('stats.json',data);data['a']=3
            release.set();self.assertTrue(writer.close());self.assertEqual(seen,[{'a':1},{'a':2}])
        finally:release.set();writer.close()
    def test_health_detects_stalled_gui_and_watchdog(self):
        from EDAPHealth import HealthMonitor
        import threading
        e,d,ship,keys,off=self.early_fake();e.watch_event=threading.Event()
        h=HealthMonitor(self.afc,start=False)
        try:
            h.beats['GUI']=100;h.beats['FSD Watchdog']=100;h.beats['Flight stage']=100;h.active[('Recognition',1)]=100
            r=h.sample(130);self.assertEqual(r['GUI'][0],'STALE');self.assertEqual(r['FSD Watchdog'][0],'STALE');self.assertEqual(r['Recognition'][0],'STALE');self.assertEqual(r['OCR / radar'][0],'Idle / unavailable')
        finally:h.close()
    def test_star_recovery_default_off_and_event_gate(self):
        e,d,ship,keys,off=self.early_fake();r=self.afc.star_recovery
        self.ap.jn.ship=ship;self.afc.stats.start_route();ship.update(status='in_space',sc_exit_body_type='Star',afc_sc_exit_epoch=time.time())
        d['Flags']=FlagsInMainShip|FlagsFsdCooldown;d['Flags2']=0
        self.assertFalse(r.detect());self.assertEqual(keys,[]);self.afc.set_option('star_emergency',True);self.assertTrue(r.detect())
        ship['sc_exit_body_type']='Planet';self.assertFalse(r.detect());ship['sc_exit_body_type']='Star';d['Flags']|=FlagsSupercruise;self.assertFalse(r.detect());d['Flags']&=~FlagsSupercruise;ship['afc_sc_exit_epoch']-=360;self.assertFalse(r.detect())
    def test_star_recovery_simulated_low_wake_and_reserve(self):
        e,d,ship,keys,off=self.early_fake();r=self.afc.star_recovery;self.ap.jn.ship=ship
        self.afc.set_option('star_emergency',True);self.afc.stats.start_route();origin='A';target='X'
        ship.update(status='in_space',sc_exit_body_type='Star',afc_sc_exit_epoch=time.time(),afc_current_star_class='K',cur_star_system=origin,target=target,afc_heat_sink_ammo=0)
        d.update(Flags=FlagsInMainShip|FlagsFsdCooldown,Flags2=0,GuiFocus=0,Destination={'Name':target});clock=[0.];base=time.time();turn=[1];sent=[]
        def send(key,hold=None):
            sent.append((key,clock[0]));
            if key=='PitchUpButton':turn[0]=0
            if key=='Supercruise':d['Flags']=FlagsInMainShip|FlagsFsdCharging
        def sleep(sec):
            clock[0]+=sec
            if clock[0]>=40:d['Flags']&=~FlagsFsdCooldown
            if any(k=='Supercruise' for k,_ in sent) and clock[0]>=next(t for k,t in sent if k=='Supercruise')+4:
                d['Flags']=FlagsInMainShip|FlagsSupercruise;ship['status']='in_supercruise'
        self.ap.keys=SimpleNamespace(send=send,release_all_keys=lambda:None,keys={});self.ap.is_sun_dead_ahead=lambda reg:bool(turn[0]);r.focused=lambda:None;r.prompt=lambda:False
        with patch('EDAPStarRecovery.time.time',side_effect=lambda:base+clock[0]),patch('EDAPStarRecovery.time.monotonic',side_effect=lambda:clock[0]),patch('EDAPStarRecovery.time.sleep',side_effect=sleep):
            self.assertTrue(r.run(None))
        self.assertEqual(sent[0][0],'SetSpeedZero');self.assertGreaterEqual(next(t for k,t in sent if k=='Supercruise'),70);self.assertEqual([k for k,_ in sent].count('Supercruise'),1);self.assertNotIn('HyperSuperCombination',[k for k,_ in sent]);self.assertEqual(r.recovered,1)
    def test_escape_prompt_rejects_normal_target(self):
        from EDAPStarRecovery import StarRecovery
        self.assertTrue(StarRecovery.escape_text(['ALIGN WITH ESCAPE VECTOR']));self.assertFalse(StarRecovery.escape_text(['ALIGN WITH TARGET']))
    def test_health_writes_thread_dump_on_stall(self):
        from EDAPHealth import HealthMonitor
        h=HealthMonitor(self.afc)
        try:
            h.beats['GUI']=time.monotonic()-30
            deadline=time.monotonic()+4
            while time.monotonic()<deadline:
                if 'STALL' in Path('afc_threads.log').read_text():break
                time.sleep(.1)
            log=Path('afc_threads.log').read_text();self.assertIn('STALL',log);self.assertIn('Thread',log)
        finally:h.close()
    def test_star_recovery_uses_confirmed_heat_sink_ammo_only(self):
        e,d,ship,keys,off=self.early_fake();r=self.afc.star_recovery;ship.update(afc_heat_sink_ammo=1,afc_heat_sink_loadout_epoch='new')
        self.ap.keys.keys={'DeployHeatSink':{}};r.send=lambda k,hold=None:keys.append(k)
        r.heatsink(d,proactive=True);r.heatsink(d,proactive=True)
        self.assertEqual(keys,['DeployHeatSink']);self.assertEqual(r.ammo_remaining,0)
        ship.update(afc_heat_sink_loadout_epoch='later',afc_heat_sink_ammo=0);r.heatsink(d,proactive=True);self.assertEqual(keys,['DeployHeatSink'])
    def test_session_intervals_and_watchdog_identity(self):
        from EDAPAFC import FlightStats
        st=FlightStats();st.start_route();st.set_active(True)
        def ship(system,stamp):return {'cur_star_system':system,'afc_arrival_epoch':stamp,'type':'explorer_nx'}
        b=ship('B',100);st.watchdog_arrival(b,'A','B');st.arrival(b,'A','B',90)
        self.assertEqual(st.snapshot()['session_recent_intervals'],[10]);self.assertEqual(st.snapshot()['session_recent_watchdog'],[True]);self.assertIsNone(st.snapshot()['session_average_seconds'])
        st.refuel(20,True);c=ship('C',200);st.watchdog_arrival(c,'B','C');st.arrival(c,'B','C',90)
        st.watchdog_arrival(ship('OTHER',210),'C','OTHER');st.arrival(ship('D',280),'C','D',90)
        snap=st.snapshot();self.assertEqual(snap['session_recent_intervals'],[80,100,10]);self.assertEqual(snap['session_recent_watchdog'],[False,True,True]);self.assertEqual(snap['session_recent_refuel'],[None,20,None]);self.assertEqual(snap['session_average_seconds'],90);self.assertEqual(snap['session_flight_average_seconds'],80);self.assertEqual(snap['session_min_seconds'],80);self.assertEqual(snap['session_max_seconds'],100)
        self.assertEqual(st.snapshot()['session_jumps'],3);self.assertFalse(st.arrival(ship('D',280),'C','D',90));self.assertEqual(st.snapshot()['session_jumps'],3)
        st.set_active(False);st.start_route();st.set_active(True);snap=st.snapshot();self.assertEqual(snap['session_recent_intervals'],[]);self.assertEqual(snap['session_jumps'],0);self.assertIsNone(snap['session_average_seconds']);self.assertEqual(snap['average_seconds'],90);self.assertEqual(snap['jumps'],3)
        new=FlightStats();self.assertEqual(new.snapshot()['session_recent_intervals'],[]);self.assertEqual(new.snapshot()['session_active_seconds'],0);self.assertEqual(new.snapshot()['average_seconds'],90);self.assertTrue(new.first_leg_history()[0]['watchdog']);self.assertTrue(new.histories()[0][0]['watchdog']);self.assertFalse(new.histories()[0][1]['watchdog'])
    def test_session_timer_reset_after_stop_and_start(self):
        from EDAPAFC import FlightStats
        with patch('EDAPAFC.monotonic',return_value=100) as clock:
            st=FlightStats();st.start_route();st.set_active(True);clock.return_value=120;st.set_active(False);self.assertEqual(st.snapshot()['session_active_seconds'],20)
            clock.return_value=200;st.start_route();st.set_active(True);self.assertEqual(st.snapshot()['session_active_seconds'],0);self.assertEqual(st.snapshot()['active_seconds'],20)
            clock.return_value=210;self.assertEqual(st.snapshot()['session_active_seconds'],10);self.assertEqual(st.snapshot()['active_seconds'],30)
    def test_session_last_ten_newest_first(self):
        from EDAPAFC import FlightStats
        st=FlightStats();st.start_route();stamp=100
        st.arrival({'cur_star_system':'B','afc_arrival_epoch':stamp},'A','B',90)
        for i in range(1,15):
            stamp+=80+i;st.arrival({'cur_star_system':str(i),'afc_arrival_epoch':stamp},str(i-1),str(i),90)
        self.assertEqual(st.snapshot()['session_recent_intervals'],list(range(94,84,-1)));self.assertEqual(st.snapshot()['session_interval_count'],14);self.assertEqual(st.snapshot()['session_min_seconds'],81)
    def test_vision_high_values_do_not_undo_learning(self):
        v=self.afc.vision;self.afc.set_option('adaptive_vision',True)
        for _ in range(5):v.learn({'compass_only':.69},'verified')
        self.assertEqual(v.active()['compass_only'],.74)
        for _ in range(40):v.learn({'compass_only':.92},'verified high')
        self.assertEqual(v.active()['compass_only'],.74);self.assertEqual(v.snapshot()['progress']['compass_only'],0)
        for _ in range(2):v.learn({'compass_only':.69},'verified low')
        self.assertEqual(AFC(self.ap).vision.snapshot()['progress']['compass_only'],2)
    def test_vision_extra_success_failure_and_unknown(self):
        v=self.afc.vision;self.afc.set_option('adaptive_vision',True);v.data['thresholds']['compass_only']=.70
        def obs(y,n=.71,t=.94):return {'yaw':y,'pit':0,'afc_vision':v.evaluate({'afc_conf':n,'yaw':y,'pit':0,'z':1},{'afc_conf':t,'yaw':y,'pit':0,'occ':False})}
        before=obs(10);trial=v.begin_extra(before,'yaw',10,.2,20,False);v.observe_motion(before,obs(6),'yaw',expected=4,extra=trial)
        self.assertEqual(v.snapshot()['effect']['success'],1)
        trial=v.begin_extra(before,'yaw',10,.2,20,False);v.finish_extra(trial,None,'yaw');self.assertEqual(v.snapshot()['effect']['unknown'],1);self.assertEqual(v.active()['compass_only'],.70)
        for _ in range(2):
            before=obs(10);trial=v.begin_extra(before,'yaw',10,.2,20,False);v.observe_motion(before,obs(15,.9),'yaw',expected=4,extra=trial)
        self.assertEqual(v.snapshot()['effect']['failed'],2);self.assertEqual(v.active()['compass_only'],.71);self.assertEqual(AFC(self.ap).vision.snapshot()['effect']['extra'],4)
    def test_apc_modes_ocr_and_persistence(self):
        p=self.afc.performance;self.ap.fsd_assist_enabled=True
        self.assertTrue(p.skip_route_ocr());self.ap.fsd_assist_enabled=False;self.assertFalse(p.skip_route_ocr());self.ap.fsd_assist_enabled=True
        p.configure(mode='Standard');self.assertIsNone(p.pair_hz());self.assertFalse(p.skip_route_ocr())
        p.configure(mode='Manual',hz=7,preview=1,skip=False);self.assertEqual(p.pair_hz(),7);self.assertEqual(p.preview_hz(),1);self.assertFalse(p.skip_route_ocr())
        p2=AFC(self.ap).performance;self.assertEqual(p2.mode,'Manual');self.assertEqual(p2.pair_hz(),7)
    def test_apc_adaptive_bounded_and_critical(self):
        p=self.afc.performance;p.configure(mode='Adaptive');p.cap=5;p.preview=2.5
        metrics={'pair':{'count':10,'ms':80}}
        p.tune(metrics,90,.1,True,100);self.assertEqual(p.preview,1);self.assertEqual(p.cap,5)
        p.tune(metrics,90,.1,True,105);self.assertEqual(p.cap,4)
        for _ in range(20):p.tune(metrics,95,.5,True,110)
        self.assertEqual(p.cap,2)
        for i in range(3):p.tune(metrics,30,.05,True,150+i*5)
        self.assertEqual(p.cap,3)
        p.last_start=time.monotonic()
        with patch('EDAPPerformance.time.sleep') as sleep:
            p.before_pair(critical=True);sleep.assert_not_called();p.before_pair(critical=False);sleep.assert_called_once();self.assertLessEqual(sleep.call_args.args[0],.5)
    def test_apc_real_rate_counts_and_no_queue(self):
        p=self.afc.performance;now=time.monotonic()
        for i in range(5):p.record('pair',now-.1)
        self.assertEqual(p.snapshot()['metrics']['pair']['hz'],.5);self.assertEqual(p.snapshot()['metrics']['pair']['count'],5)
        self.assertEqual(p.metrics(now+11)['pair']['count'],0)
    def wgc_fake(self):
        from EDAPCapture import WindowCapture, CaptureSource
        raw=np.zeros((120,160,4),np.uint8)
        g=SimpleNamespace(FindWindow=lambda *a:42,IsWindow=lambda h:True,IsWindowVisible=lambda h:True,IsIconic=lambda h:False,GetClientRect=lambda h:(0,0,160,120),ClientToScreen=lambda h,p:p)
        class Fake:
            def __init__(self,**kw):self.handlers={};self.stopped=False
            def event(self,f):self.handlers[f.__name__]=f;return f
            def emit(self):self.handlers['on_frame_arrived'](SimpleNamespace(frame_buffer=raw),self)
            def start_free_threaded(self):self.emit();return self
            def stop(self):self.stopped=True
        source=CaptureSource((0,0,160,120),factory=lambda expected:WindowCapture(expected,g,Fake))
        source.select('WGC');source.recovery_allowed=lambda:True
        return source,raw,g
    def test_wgc_late_frame_retries_without_restart(self):
        import threading
        source,raw,g=self.wgc_fake();old=source.session;releases=[];source.on_recovery=lambda:releases.append(True)
        try:
            with old.cv:old.latest=(old.seq,time.monotonic()-1,old.latest[2])
            raw[:]=[3,4,5,255]
            timer=threading.Timer(.70,old.capture.emit);timer.start()
            self.assertEqual(source.frame(True)[0,0,2],5);timer.join()
            self.assertIs(source.session,old);self.assertEqual(releases,[True]);self.assertEqual(source.generation,2);self.assertTrue(source.watchdog_available())
        finally:source.close()
    def test_wgc_restart_after_missing_frames(self):
        source,raw,g=self.wgc_fake();old=source.session;source.retry_seconds=.12
        try:
            with old.cv:old.latest=(old.seq,time.monotonic()-1,old.latest[2])
            raw[:]=[7,8,9,255]
            self.assertEqual(source.frame(True)[0,0,2],9);self.assertIsNot(source.session,old);self.assertTrue(old.capture.stopped);self.assertTrue(source.watchdog_available())
            self.assertEqual(json.loads(Path('configs/afc_capture.json').read_text())['method'],'WGC')
        finally:source.close()
    def test_wgc_geometry_failure_does_not_reopen(self):
        from EDAPCapture import CaptureGeometryError
        source,raw,g=self.wgc_fake();old=source.session
        try:
            g.IsIconic=lambda h:True
            with self.assertRaises(CaptureGeometryError):source.frame(True)
            self.assertIs(source.session,old);self.assertFalse(source.recovering);self.assertFalse(source.watchdog_available())
        finally:source.close()
    def test_wgc_preview_does_not_restart(self):
        from EDAPCapture import CaptureUnavailable
        source,raw,g=self.wgc_fake();old=source.session
        try:
            with old.cv:old.latest=(old.seq,time.monotonic()-1,old.latest[2])
            with self.assertRaises(CaptureUnavailable):source.frame(False)
            self.assertIs(source.session,old);self.assertEqual(source.generation,1)
        finally:source.close()
    def test_wgc_cancel_during_retries(self):
        from EDAPCapture import CaptureUnavailable
        source,raw,g=self.wgc_fake();old=source.session
        source.on_recovery=lambda:setattr(source,'recovery_allowed',lambda:False)
        try:
            with old.cv:old.latest=(old.seq,time.monotonic()-1,old.latest[2])
            with self.assertRaises(CaptureUnavailable):source.frame(True)
            self.assertIs(source.session,old);self.assertFalse(source.recovering);self.assertTrue(source.recovery_failed);self.assertFalse(source.watchdog_available())
        finally:source.close()
    def test_wgc_native_restart_timeout_discards_late_candidate(self):
        from EDAPCapture import CaptureUnavailable
        import threading
        source,raw,g=self.wgc_fake();old=source.session;source.retry_seconds=.01;source.restart_seconds=.15
        factory=source.factory;gate=threading.Event();created=[]
        def slow(expected):
            gate.wait(2);candidate=factory(expected);created.append(candidate);return candidate
        source.factory=slow
        try:
            with old.cv:old.latest=(old.seq,time.monotonic()-1,old.latest[2])
            with self.assertRaises(CaptureUnavailable):source.frame(True)
            self.assertIs(source.session,old);self.assertTrue(source.recovery_failed)
            gate.set();source.restart_worker.join(2)
            self.assertFalse(source.restart_worker.is_alive());self.assertIs(source.session,old);self.assertTrue(created[0].capture.stopped)
        finally:gate.set();source.close()
    def test_watchdog_blocks_wgc_outage_then_resumes(self):
        e,d,ship,keys,off=self.arm_fake();ready=[False]
        self.ap.scr=SimpleNamespace(capture_source=SimpleNamespace(watchdog_available=lambda:ready[0]))
        e.watch_since=time.monotonic()-181;e.watch_tick();self.assertEqual(keys,[]);self.assertIsNotNone(e.watch_paused)
        ready[0]=True;e.watch_tick();self.assertEqual(keys.count('HyperSuperCombination'),1)
    def test_watchdog_persistent_wgc_outage_fails_without_toggle(self):
        e,d,ship,keys,off=self.arm_fake();self.ap.scr=SimpleNamespace(capture_source=SimpleNamespace(watchdog_available=lambda:False))
        e.watch_since=time.monotonic()-181;e.watch_tick();e.watch_capture_since=time.monotonic()-13;e.watch_tick()
        self.assertIsNotNone(e.force_error);self.assertEqual(keys,[])
    def test_auto_recovery_retries_and_preserves_session(self):
        from EDAPCapture import CaptureUnavailable
        a=self.afc;r=a.auto_recovery;st=a.stats;st.start_route();st.set_active(True);st.add('watchdog_starts')
        started=st.route_started;st.arrival(dict(afc_arrival_epoch=started+2,cur_star_system='B',type='explorer_nx'),'A','B',started)
        st.arrival(dict(afc_arrival_epoch=started+92,cur_star_system='C',type='explorer_nx'),'B','C',started)
        n=[0];prep=[]
        def fly():
            n[0]+=1
            if n[0]==1:raise RuntimeError('screen wrapper') from CaptureUnavailable('old frame')
            self.assertTrue(r.failsafe);self.assertEqual(st.route_started,started);self.assertEqual(st.snapshot()['session_jumps'],2)
            self.assertEqual(st.snapshot()['session_average_seconds'],90);self.assertTrue(r.arrived());return 'done'
        def prepare():
            prep.append(1)
            if len(prep)==1:raise CaptureUnavailable('no frame yet')
        with patch('EDAPAFC.sleep'):
            self.assertEqual(r.run(fly,prepare,lambda:True),'done')
        d=st.snapshot();self.assertEqual(d['session_jumps'],2);self.assertEqual(d['watchdog_session']['watchdog_starts'],1);self.assertEqual(d['auto_recovery_session']['auto_recovery_attempts'],2);self.assertEqual(d['auto_recovery_success'],1);self.assertEqual(r.attempt,0);self.assertFalse(r.failsafe)
    def test_auto_recovery_budget_persists_until_arrival(self):
        from EDAPCapture import CaptureUnavailable,UnsafeRecovery
        a=self.afc;r=a.auto_recovery;calls=[]
        def fly():raise CaptureUnavailable('no image')
        with self.assertRaises(UnsafeRecovery):r.run(fly,lambda:calls.append(1),lambda:True)
        self.assertEqual(len(calls),3);self.assertTrue(r.emergency);self.assertEqual(a.stats.snapshot()['auto_recovery_failed'],1)
    def test_auto_recovery_no_retry_on_geometry_or_arbitrary_fault(self):
        from EDAPCapture import CaptureGeometryError,CaptureUnavailable
        for err in (CaptureGeometryError('changed size'),ValueError('other')):
            with self.assertRaises(type(err)):self.afc.auto_recovery.run(lambda:(_ for _ in ()).throw(err),lambda:self.fail('unexpected restart'),lambda:True)
        self.assertEqual(self.afc.stats.snapshot()['auto_recovery_attempts'],0)
    def test_auto_recovery_unsafe_state_stops_early(self):
        from EDAPCapture import CaptureUnavailable,UnsafeRecovery
        r=self.afc.auto_recovery
        with self.assertRaises(UnsafeRecovery):r.run(lambda:(_ for _ in ()).throw(CaptureUnavailable('capture')),lambda:(_ for _ in ()).throw(UnsafeRecovery('FSD active')),lambda:True)
        self.assertTrue(r.emergency);self.assertEqual(r.attempt,1)
    def test_auto_recovery_manual_stop_preserves_counter(self):
        from EDAPCapture import CaptureUnavailable
        active=[True];r=self.afc.auto_recovery
        def prepare():active[0]=False
        r.run(lambda:(_ for _ in ()).throw(CaptureUnavailable('capture')),prepare,lambda:active[0]);self.assertFalse(r.emergency);self.assertEqual(self.afc.stats.snapshot()['auto_recovery_attempts'],1)
    def test_auto_recovery_temporary_failsafe_settings(self):
        a=self.afc;a.options['adaptive_vision']=True;a.options['smooth']=True;a.vision.data['thresholds']['compass_only']=.67
        a.performance.cap=8.;a.performance.preview=5.;a.auto_recovery.failsafe=True
        self.assertFalse(a.vision.enabled());self.assertEqual(a.vision.active()['compass_only'],.75);self.assertEqual(a.performance.pair_hz(),2.);self.assertEqual(a.performance.preview_hz(),1.)
        self.assertFalse(a.observe({}, {}, 1.,{}));self.assertTrue(a.auto_recovery.arrived());self.assertTrue(a.vision.enabled());self.assertEqual(a.vision.active()['compass_only'],.67);self.assertEqual(a.performance.pair_hz(),8.)
    def test_auto_recovery_capture_stream_restart(self):
        source,raw,g=self.wgc_fake();old=source.session
        try:
            source.recovery_failed=True;raw[:]=[2,4,6,255]
            self.assertEqual(source.restart_for_route()[0,0,2],6);self.assertTrue(old.capture.stopped);self.assertIsNot(source.session,old);self.assertTrue(source.watchdog_available())
        finally:source.close()
    def test_auto_recovery_limit_saved(self):
        self.assertEqual(self.afc.options['auto_recovery_limit'],3);self.afc.set_option('auto_recovery_limit',5);self.assertEqual(AFC(self.ap).options['auto_recovery_limit'],5)
    def test_auto_recovery_hard_watchdog_disarmed(self):
        e,d,ship,keys,off=self.arm_fake();self.afc.auto_recovery.failsafe=True;e.watch_since=time.monotonic()-181;e.watch_tick();self.assertEqual(keys,[])
    def test_auto_recovery_defaults_restored_without_persisting(self):
        tree=ast.parse((Path(__file__).resolve().parent/'ED_AP.py').read_text());ns={'ship_rpy_sc_50':ship_rpy_sc_50,'logger':SimpleNamespace(info=lambda *a:None)}
        for name in ('_afc_apply_recovery_settings','_afc_restore_recovery_settings','update_ship_configs'):
            node=next(n for n in ast.walk(tree) if isinstance(n,ast.FunctionDef) and n.name==name);exec(compile(ast.Module(body=[node],type_ignores=[]),'ED_AP.py','exec'),ns)
        ap=self.ap;ap.afc=self.afc;original=ap.current_ship_cfg;ap.rollrate=66.;ap.pitchrate=18.;ap.yawrate=11.;ap.sunpitchuptime=1.;ap.auto_tune_rpy=True
        ap.scrReg=SimpleNamespace(sun_threshold=155);ap.scrReg.set_sun_threshold=lambda n:setattr(ap.scrReg,'sun_threshold',n)
        ns['_afc_apply_recovery_settings'](ap);self.assertIsNot(ap.current_ship_cfg,original);self.assertEqual(ap.yawrate,ship_rpy_sc_50['explorer_nx']['YawRate']);self.assertFalse(ap.auto_tune_rpy)
        ns['update_ship_configs'](ap);self.assertIs(ap.ship_configs['Ship_Configs']['explorer_nx'],original)
        ap.scrReg.sun_threshold=125;ns['_afc_restore_recovery_settings'](ap);self.assertIs(ap.current_ship_cfg,original);self.assertEqual(ap.yawrate,11.);self.assertTrue(ap.auto_tune_rpy);self.assertEqual(ap.scrReg.sun_threshold,155)
    def test_auto_recovery_count_resets_only_at_new_session(self):
        st=self.afc.stats;st.start_route();st.set_active(True);st.add('auto_recovery_attempts');st.add('auto_recovery_success');st.set_active(False)
        self.assertEqual(st.snapshot()['auto_recovery_session']['auto_recovery_attempts'],1)
        st.start_route();st.set_active(True);self.assertEqual(st.snapshot()['auto_recovery_session']['auto_recovery_attempts'],0);self.assertEqual(st.snapshot()['auto_recovery_attempts'],1)
    def test_auto_recovery_no_success_without_arrival(self):
        from EDAPCapture import CaptureUnavailable,UnsafeRecovery
        n=[0];r=self.afc.auto_recovery
        def fly():
            n[0]+=1
            if n[0]==1:raise CaptureUnavailable('capture')
            return 'partial'
        with self.assertRaises(UnsafeRecovery):r.run(fly,lambda:None,lambda:True)
        self.assertTrue(r.emergency);self.assertEqual(self.afc.stats.snapshot()['auto_recovery_success'],0)
if __name__=='__main__': unittest.main(verbosity=2)
