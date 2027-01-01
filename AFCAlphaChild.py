"""AFC 2.0 alpha: single managed flight process, independent of supervisor."""
import ctypes
import os
from pathlib import Path
import runpy
import sys
from contextlib import contextmanager

@contextmanager
def windows_mutex(name):
    if sys.platform != "win32":
        raise RuntimeError("The live supervisor requires Windows.")
    from ctypes import wintypes
    k=ctypes.WinDLL("kernel32",use_last_error=True)
    k.CreateMutexW.argtypes=[ctypes.c_void_p,wintypes.BOOL,wintypes.LPCWSTR]
    k.CreateMutexW.restype=wintypes.HANDLE
    k.CloseHandle.argtypes=[wintypes.HANDLE]
    k.CloseHandle.restype=wintypes.BOOL
    handle=k.CreateMutexW(None,False,name)
    error=ctypes.get_last_error()
    if not handle:raise ctypes.WinError(error)
    try:
        if error==183:raise RuntimeError("AFC mutex already held: "+name)
        yield
    finally:
        k.CloseHandle(handle)

def wait_srs_profile(slot,session):
    """Cold start before the first navigation profile exists. No recovery or input."""
    from AFC2Control import atomic,read
    from AFC2Registry import manifest,valid_id,NAV_TYPE
    import time
    source=os.environ.get("AFC_SRS_SOURCE","A")
    while not read(session/"abort.json").get("abort"):
        source=read(session/"srs-standby.json").get("source",source)
        if not valid_id(source) or source in ("SRS","VSS","C"):
            raise ValueError("Invalid SRS calibration source")
        origin=slot.parent/source
        profile=origin/"configs"/"ship_configs.json"
        if profile.is_file():
            if origin.resolve()!=origin or manifest(origin)["type"]!=NAV_TYPE:
                raise ValueError("SRS calibration requires a navigation FC")
            # Leave copying, format validation and cockpit readiness to the original SRS.
            os.environ["AFC_SRS_SOURCE"]=source
            return True
        atomic(session/"ready.json",dict(at=time.time(),ready=False,engine_alive=True,
               standby_waiting=True,srs_ready=False,source=source,flight_requested=False,
               reason="SRS · warte auf Schiffskalibrierung von FC-"+source))
        time.sleep(.5)
    return False

def main(slot):
    slot=Path(slot).resolve()
    if slot.name=="VSS":sys.path.insert(0,str(Path(__file__).resolve().parent))
    # pythonw may supply no streams to Python even if the native OS handles
    # were redirected. Keep startup failures and child tracebacks observable.
    log=os.environ.get("AFC2_VSS_LOG")
    if slot.name=="VSS" and log and (sys.stderr is None or sys.stdout is None):
        sink=open(log,"a",encoding="utf-8",buffering=1)
        if sys.stderr is None:sys.stderr=sink
        if sys.stdout is None:sys.stdout=sink
    if slot.name=="VSS" and log:
        import faulthandler
        faulthandler.enable(file=sys.stderr,all_threads=True)
    parent=os.environ.get("AFC2_PARENT_PID")
    if parent and os.name=="nt":
        from AFC2Control import watch_host
        watch_host(int(parent))
    from AFC2Registry import manifest,legacy,digest,NAV_TYPE
    m=manifest(slot);gui=slot/m["entrypoint"]
    if not gui.is_file() or (m["type"]==NAV_TYPE and "AFC_ALPHA_SLOT_PROTOCOL = 1" not in gui.read_text(encoding="utf-8")):
        raise ValueError("Invalid managed flight computer")
    if os.environ.get("AFC2_TOKEN") and os.environ.get("AFC2_PORT"):
        mutex=r"Local\AFC2AlphaFlightComputer"+slot.name
    else:
        mutex=r"Local\AFC2AlphaFlightComputer"
    with windows_mutex(mutex):
        os.environ["AFC_ALPHA_MANAGED"]="1"
        os.chdir(slot)
        sys.path.insert(0,str(slot))
        sys.argv=[str(gui)]
        if m!=legacy():
            from AFC2Control import atomic
            session=Path(os.environ["AFC_ALPHA_CONTROL_SESSION"])
            atomic(session/"module-register.json",dict(slot=slot.name,digest=digest(m),manifest=m))
        if slot.name=="SRS" and os.environ.get("AFC_SRS_MANAGED")=="1":
            if m==legacy() or not wait_srs_profile(slot,session):return
        runpy.run_path(str(gui),run_name="__main__")

if __name__=="__main__":
    main(sys.argv[1])
