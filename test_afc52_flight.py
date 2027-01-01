"""Keep both flight programs independently locked to the published Alpha 51.

Each parent is read from git. Production and personal settings are never loaded.
The only permitted change in the GUI source is the FC version string.
"""
import hashlib
from pathlib import Path
import subprocess
import unittest

import test_afc51_flight as baseline

HERE=Path(__file__).resolve().parent
BASE="aecb847e42336a3faf9b14a60d288500988ea60d"
LOCKED=(*baseline.LOCKED,"EDJournal","EDAPCapture","EDAPHealth","EDAPProgramSettings",
        "EDAPFlightDisplay","EDAPWebDesktop","EDAPWebMirror","AFCRollShadow","Overlay")


def files(folder):
    return {name:(folder/(name+".py")).read_text("utf-8-sig") for name in LOCKED}


def compare(before,after,slot):
    if not __debug__ or slot not in ("A","B"):
        raise ValueError("Both navigation roles require assertions")
    assert set(before)==set(after)==set(LOCKED)
    for name in LOCKED:
        assert before[name]==after[name],(slot,name)
    a,b=({k:m[k] for k in baseline.LOCKED} for m in (before,after))
    result=baseline.compare(a,b,slot)
    result["protected"]=len(LOCKED)
    result["source"]=hashlib.sha256("".join(after.values()).encode()).hexdigest()
    return result


class Flight:
    def test_scoped_navigation_and_sequences(self):
        ref={key:subprocess.check_output(["git","show",BASE+":"+key+".py"],cwd=HERE).decode(
             "utf-8-sig").replace("\r\n","\n") for key in LOCKED}
        result=compare(ref,files(HERE),self.slot)
        self.assertEqual(result["slot"],self.slot)
        self.assertEqual(result["protected"],24)
        self.assertEqual(result["traces"],8)


class ComputerA(Flight,unittest.TestCase):
    slot="A"


class ComputerB(Flight,unittest.TestCase):
    slot="B"


if __name__=="__main__":unittest.main(verbosity=2)
