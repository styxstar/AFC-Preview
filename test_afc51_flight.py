"""Separate source and behavioural checks for A and B. No game I/O.

The two installed directories are distinct. As in 50, they receive the same
released navigation program. Tests always create a new state per computer and
revision and never invoke the real output, journal, status or keyboard layer.
"""
import ast
import hashlib
from pathlib import Path
import subprocess
from types import SimpleNamespace as NS
import unittest
from unittest.mock import Mock


HERE=Path(__file__).resolve().parent
BASE="84fcbfc72a1ed809b18126702c2c2809d445584a"
LOCKED=("ED_AP","EDAPAFC","EDKeys","EDAPEarlyFSD","EDAPLighthouse","EDAPLighthouseSearch",
        "EDAPStarRecovery","EDAPFlightStats","EDShipControl","EDAPOptics",
        "AFC2ArrivalRecovery","AFC2RecoveryPolicy","AFC2Mission","AFC2SurveyGate","directinput")


def files(folder):
    return {name:(folder/(name+".py")).read_text("utf-8-sig") for name in LOCKED}


def extract(src,cls,name,**kw):
    container=next(c for c in ast.parse(src).body if isinstance(c,ast.ClassDef) and c.name==cls)
    fn=next(f for f in container.body if isinstance(f,ast.FunctionDef) and f.name==name)
    exec(compile(ast.Module(body=[fn],type_ignores=[]),name,"exec"),kw)
    return kw[name]


def exercise(source,slot):
    traces={}
    for mode in ("normal","owned","no-charge","charging-timeout","abort","watchdog"):
        calls=[]
        def record(name,result=None):
            def event(*args,**kwargs):
                calls.append((name,args,kwargs))
                if mode=="abort" and name=="finish":raise InterruptedError("external stop")
                if name=="request_normal":early.owned=True
                return result
            return event
        early=NS(owned=mode in ("owned","abort"),positioned=mode=="watchdog",
                 finish=record("finish"),request_normal=record("request_normal"),
                 watch_end=record("watch_end"),cancel=record("cancel"))
        results=iter([False,False] if mode=="no-charge" else [True,mode!="charging-timeout"])
        def on(*args):
            calls.append(("on",args,{}))
            return next(results)
        flight=NS(config={"JumpTries":2},keys=NS(send=record("key")),
                vce=NS(say=record("voice")),afc=NS(early=early,options=dict(watchdog_enabled=True),
                enabled=True,star_recovery=NS(refresh_check=record("star_check")),
                star_reference=NS(start_in_jump=record("star_start"),arm_arrival=record("arm")),
                auto_recovery=NS(failsafe=False)),fsd_assist_enabled=True,
                jump_cnt=4 if slot=="A" else 53,
                stop_sco_monitoring=record("sco_stop"),start_sco_monitoring=record("sco_start"),
                status=NS(wait_for_flag_on=on,wait_for_flag_off=record("off",True),
                          get_flag=record("flag",True)),_is_in_supercruise_or_space=record("space",True),
                set_throttle_0=record("zero"),mnvr_to_target=record("align"))
        jump=extract(source["ED_AP"],"EDAutopilot","jump",logger=Mock(),sleep=record("wait"),
                     FlagsFsdCharging="charging",FlagsFsdJump="jump")
        try:result=jump(flight,None)
        except Exception as exc:result=(type(exc).__name__,str(exc))
        traces[mode]=(calls,result,flight.jump_cnt)
    light=extract(source["EDAPLighthouseSearch"],"LighthouseSearch","sweep_step",
                  THRESHOLDS=(.75,.40,.25,.10,.05,.01))
    calls=[]
    state=NS(afc=NS(effective_rate=lambda axis,degree:15. if slot=="A" else 24.),
             sweep=355.,round=35,level=5,pulse=record("pulse",True),emit=record("emit"))
    for _ in range(3):light(state)
    traces["light"]=calls
    calls=[]
    early=NS(afc=NS(options=dict(watchdog_enabled=True)),watch_event=None,forced=False,
        owned=False,force_error=None,preparing=False,watch_since=1.,watch_capture_since=None,
        watch_pause=record("pause"),fail_watch=record("failure"),watch_reset=record("reset"),
        ap=NS(fsd_assist_enabled=True,scr=NS(capture_source=NS(watchdog_available=lambda:False))))
    now=NS(value=1.)
    tick=extract(source["EDAPEarlyFSD"],"EarlyFSD","watch_tick",time=NS(monotonic=lambda:now.value))
    for now.value in (1.,13.,13.1):tick(early)
    early.ap.fsd_assist_enabled=False
    tick(early)
    traces["watch"]=calls
    return traces


def compare(before,after,slot):
    if not __debug__:raise RuntimeError("Enable assertions")
    assert set(before)==set(after)==set(LOCKED)
    for name in LOCKED:assert before[name]==after[name],(slot,name)
    a=exercise(before,slot)
    b=exercise(after,slot)
    assert a==b,slot
    for name in ("normal","owned","watchdog"):
        assert b[name][1] is True and b[name][2]==(5 if slot=="A" else 54)
        assert ("zero",(),{"repeat":3}) in b[name][0]
    assert ("on",("jump",30),{}) in b["normal"][0]
    assert ("off",("jump",360),{}) in b["normal"][0]
    assert b["no-charge"][1]==("Exception","FSD Jump failure")
    assert sum(x[0]=="key" for x in b["no-charge"][0])==2
    assert b["charging-timeout"][1][0]=="RuntimeError"
    assert b["abort"][1][0]=="InterruptedError" and b["abort"][0][-1][0]=="cancel"
    assert [x[1][0] for x in b["light"] if x[0]=="pulse"]==["YawRightButton","PitchDownButton","YawLeftButton"]
    assert [x[0] for x in b["watch"]]==["pause","pause","pause","failure","reset"]
    return dict(slot=slot,protected=len(LOCKED),traces=len(b),
        source=hashlib.sha256("".join(after.values()).encode()).hexdigest(),
        calls=hashlib.sha256(repr(b).encode()).hexdigest())


class Pilot:
    def test_scoped_navigation_and_sequences(self):
        ref={key:subprocess.check_output(["git","show",BASE+":"+key+".py"],cwd=HERE).decode(
             "utf-8-sig").replace("\r\n","\n") for key in LOCKED}
        self.assertEqual(compare(ref,files(HERE),self.slot)["slot"],self.slot)


class ComputerA(Pilot,unittest.TestCase):
    slot="A"


class ComputerB(Pilot,unittest.TestCase):
    slot="B"


if __name__=="__main__":unittest.main(verbosity=2)
