# pythonw has no console streams; keep startup errors, print() and tracebacks accessible.
import sys, os
AFC_ALPHA_SLOT_PROTOCOL = 1
AFC_ALPHA_SWITCH_PROTOCOL = 1
AFC_ALPHA_WARM_PROTOCOL = 1
AFC_ALPHA_UNIFIED_UI = 1
AFC_ALPHA_PERSISTENT_STANDBY = 1
AFC_ALPHA_DATA_BUS = 1
AFC_ALPHA_MODULE_PROTOCOL = 1
# Experimental 2.0 package: direct entry would bypass supervisor process arbitration.
if __name__ == "__main__" and os.environ.get("AFC_ALPHA_MANAGED") != "1":
    raise SystemExit("AFC 2.0 Alpha: launch the flight computer through the supervisor.")
# Keep the fatal exception handler alive for the entire process, including native imports.
import faulthandler
try:
    _afc_crash_dir=os.path.join(os.path.dirname(os.path.abspath(__file__)), 'logs')
    os.makedirs(_afc_crash_dir,exist_ok=True)
    _afc_crash_file=open(os.path.join(_afc_crash_dir,'afc_native_crash.log'),'a',encoding='utf-8',buffering=1)
    import time as _afc_crash_time
    _afc_crash_file.write('\n=== AFC native diagnostic '+_afc_crash_time.strftime('%Y-%m-%d %H:%M:%S')+' pid='+str(os.getpid())+' ===\n')
    faulthandler.enable(file=_afc_crash_file,all_threads=True)
except (OSError,RuntimeError,ValueError):
    pass
if sys.stdout is None or sys.stderr is None:
    _afc_console=open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'afc_console.log'),'a',encoding='utf-8',buffering=1)
    sys.stdout=sys.stderr=_afc_console
    def _afc_exception(kind,value,tb):
        import traceback
        traceback.print_exception(kind,value,tb,file=_afc_console)
        try:
            import ctypes
            ctypes.windll.user32.MessageBoxW(None, 'AFC error: '+str(value)+'\nDetails: afc_console.log / logs/autopilot.log', 'EDAPGui AFC', 0x10)
        except Exception: pass
    sys.excepthook=_afc_exception

# import queue
# import sys
# import os
# import threading
# import kthread
# from datetime import datetime
# from time import sleep
# import cv2
# import json
# from pathlib import Path
import subprocess
import queue, threading
from EDAPHealth import GuiMailbox, HealthMonitor
from typing import TypedDict

import keyboard
import webbrowser
# import requests


# from PIL import Image, ImageGrab, ImageTk
import tkinter as tk
from tkinter import filedialog as fd
# from tkinter import messagebox
from tkinter import ttk
import sv_ttk
import pywinstyles
import sys  # Do not delete - prevents a 'super' error from tktoolip.
from tktooltip import ToolTip  # In requirements.txt as 'tkinter-tooltip'.

from EDAPCalibration import Calibration
from EDAPColonizeEditor import ColonizeEditorTab
# from OCR import RegionCalibration
# from Voice import *
# from MousePt import MousePoint

# from Image_Templates import *
# from Screen import *
# from Screen_Regions import *
# from EDKeys import *
# from EDJournal import *
from ED_AP import *
from EDAPWaypointEditor import WaypointEditorTab

from EDlogger import logger
from RPYLineEditor import line_editor
from EDAPLiveVision import LiveVision

"""
File:EDAPGui.py

Description:
User interface for controlling the ED Autopilot

Note:
Ideas taken from:  https://github.com/skai2/EDAutopilot

 HotKeys:
    Home - Start FSD Assist
    INS  - Start SC Assist
    PG UP - Start Robigo Assist
    End - Terminate any ongoing assist (FSD, SC, AFK)

Author: sumzer0@yahoo.com
"""

# ---------------------------------------------------------------------------
# must be updated with a new release so that the update check works properly!
# contains the names of the release.
EDAP_VERSION = "AFC 0.1.81 (V1.9.4 b0)"
AFC_ALPHA_CONFIG_SCHEMA = 1
# depending on how release versions are best marked you could also change it to the release tag, see function check_update.
# ---------------------------------------------------------------------------

FORM_TYPE_CHECKBOX = 0
FORM_TYPE_SPINBOX = 1
FORM_TYPE_ENTRY = 2


def str_to_float(input_str: str) -> float:
    try:
        return float(input_str)
    except ValueError:
        return 0.0  # Assign a default value on error


class SubRegion(TypedDict):
    """ """
    rect: list[float]
    text: str


class Objects(TypedDict):
    """ """
    width: float
    height: float
    text: str


class MyRegion(TypedDict):
    """ """
    rect: list[float]
    text: str
    readonly: bool
    regions: dict[str, SubRegion]
    objects: dict[str, Objects]


class APGui:

    def __init__(self, root):
        self.statusbar = None
        self.root = root
        root.title("EDAutopilot " + EDAP_VERSION)
        # root.overrideredirect(True)
        # root.geometry("400x550")
        # root.configure(bg="blue")
        root.protocol("WM_DELETE_WINDOW", self.close_window)
        root.resizable(True, True)

        self.tooltips = {
            'FSD Route Assist': "Will execute your route. \nAt each jump the sequence will perform some fuel scooping.",
            'Supercruise Assist': "Will keep your ship pointed to target, \nyou target can only be a station for the autodocking to work.",
            'Waypoint Assist': "When selected, will prompt for the waypoint file. \nThe waypoint file contains System names that \nwill be entered into Galaxy Map and route plotted.",
            'Robigo Assist': "",
            'DSS Assist': "When selected, will perform DSS scans while you are traveling between stars.",
            'Single Waypoint Assist': "",
            'ELW Scanner': "Will perform FSS scans while FSD Assist is traveling between stars. \nIf the FSS shows a signal in the region of Earth, \nWater or Ammonia type worlds, it will announce that discovery.",
            'AFK Combat Assist': "Used with a AFK Combat ship in a Rez Zone.",
            'RollRate': "Roll rate your ship has in deg/sec. Higher the number the more maneuverable the ship.",
            'PitchRate': "Pitch (up/down) rate your ship has in deg/sec. Higher the number the more maneuverable the ship.",
            'YawRate': "Yaw rate (rudder) your ship has in deg/sec. Higher the number the more maneuverable the ship.",
            'SunPitchUp+Time': "This field are for ship that tend to overheat. \nProviding 1-2 more seconds of Pitch up when avoiding the Sun \nwill overcome this problem.",
            'Sun Bright Threshold': "The low level for brightness detection, \nrange 0-255, want to mask out darker items",
            'Nav Align Tries': "How many attempts the ap should make at alignment.",
            'Jump Tries': "How many attempts the ap should make to jump.",
            'Docking Retries': "How many attempts to make to dock.",
            'Wait For Autodock': "After docking granted, \nwait this amount of time for us to get docked with autodocking",
            'Start FSD': "Button to start FSD route assist.",
            'Start SC': "Button to start Supercruise assist.",
            'Start Robigo': "Button to start Robigo assist.",
            'Stop All': "Button to stop all assists.",
            'Refuel Threshold': "If fuel level get below this level, \nit will attempt refuel.",
            'Scoop Timeout': "Number of second to wait for full tank, \nmight mean we are not scooping well or got a small scooper",
            'Fuel Threshold Abort': "Level at which AP will terminate, \nbecause we are not scooping well.",
            'X Offset': "Offset left the screen to start place overlay text.",
            'Y Offset': "Offset down the screen to start place overlay text.",
            'Font Size': "Font size of the overlay.",
            'Calibrate': "Will iterate through a set of scaling values \ngetting the best match for your system. \nSee HOWTO-Calibrate.md",
            'Cap Mouse XY': "This will provide the StationCoord value of the Station in the SystemMap. \nSelecting this button and then clicking on the Station in the SystemMap \nwill return the x,y value that can be pasted in the waypoints file",
            'Debug Overlay': "Enables debug data to be displayed over the \nElite Dangerous screen while playing the game.",
            'Debug OCR': "Enables OCR debug output to be stored in the 'ocr_output' folder.",
            'Debug Images': "Enables debug images to be stored in the 'debug_output' folder.",
            'Modifier Key Delay': "Delay for key modifiers to ensure modifier is detected before/after the key.",
            'Default Hold Time': "Default hold time for a key press.",
            'Repeat Key Delay': "Delay between key press repeats.",
        }

        self.mailbox=GuiMailbox()
        self.gui_loaded = False
        self.log_buffer = queue.Queue()
        self.callback('log', f'Starting ED Autopilot {EDAP_VERSION}.')

        self.alpha_standby=os.environ.get('AFC2_STANDBY')=='1'
        if os.environ.get("AFC_VSS_ROUTE")=="1" and os.environ.get("AFC_ALPHA_MANAGED")=="1":
            from AFC2SurveyFlight import survey_pilot
            self.ed_ap = survey_pilot(EDAutopilot,EDAP_Interrupt)(cb=self.callback,do_thread=not self.alpha_standby)
        else:
            self.ed_ap = EDAutopilot(cb=self.callback,do_thread=not self.alpha_standby)
        from AFC2CaptureReady import CaptureReady
        self.alpha_capture_ready=CaptureReady() if os.environ.get("AFC_ALPHA_CONTROL_SESSION") else None
        self.alpha_start_waiting=False;self.alpha_capture_reason=None;self.alpha_closing=False
        self.live_vision = LiveVision(self.root, self.ed_ap.afc)
        self.ed_ap.live_vision = self.live_vision
        self.ed_ap.afc.enable_async()
        self.live_vision.eta_callback = self.update_eta_status
        self.live_vision.legacy_close_callback = self.close_legacy_cv
        self.ed_ap.robigo.set_single_loop(self.ed_ap.config['Robigo_Single_Loop'])
        # self.calibrator = RegionCalibration(root, self.ed_ap, cb=self.callback)
        self.calibration = None

        self.ocr_calibration_data = {}

        self.mouse = MousePoint()

        self.checkboxvar = {}
        self.radiobuttonvar = {}
        self.entries = {}
        self.lab_ck = {}
        self.single_waypoint_system = tk.StringVar()
        self.single_waypoint_station = tk.StringVar()
        self.throttle_var = tk.StringVar()
        self.throttle_combo = None
        self.throttle_keys = []
        self._global_shopping_list_tab = None
        self.waypoint_editor_tab = None
        self.colonize_tab = None
        self._nb = None

        self.FSD_A_running = False
        self.SC_A_running = False
        self.WP_A_running = False
        self.RO_A_running = False
        self.DSS_A_running = False
        self.SWP_A_running = False

        self.cv_view = False

        from EDAPMainViewport import MainViewport
        self.main_viewport = MainViewport(root, persist=True)
        from EDAPProgramSettings import LogPublisher, open_settings
        self.log_publisher = LogPublisher(start=os.environ.get('AFC_ALPHA_MANAGED')!='1')
        if os.environ.get('AFC_ALPHA_MANAGED')=='1':self.log_publisher.status='Central publishing is configured in Flight Supervisor'
        from EDAPDeparturePhotos import DeparturePhotos
        self.departure_photos = DeparturePhotos(self.ed_ap)
        ttk.Button(self.main_viewport.navigation,text='Einstellungen',command=lambda:open_settings(self)).pack(side='right',padx=4,before=self.main_viewport.selector)
        self.msgList = self.gui_gen(self.main_viewport.content)
        self.main_viewport.attach_notebook(self._nb)

        self.checkboxvar['Enable Randomness'].set(self.ed_ap.config['EnableRandomness'])
        self.checkboxvar['Activate Elite for each key'].set(self.ed_ap.config['ActivateEliteEachKey'])
        self.checkboxvar['Automatic logout'].set(self.ed_ap.config['AutomaticLogout'])
        self.checkboxvar['Enable Overlay'].set(self.ed_ap.config['OverlayTextEnable'])
        self.checkboxvar['Enable Voice'].set(self.ed_ap.config['VoiceEnable'])
        self.checkboxvar['ELW Scanner'].set(self.ed_ap.config['ElwScannerEnable'])
        self.checkboxvar['Enable Hotkeys'].set(self.ed_ap.config['HotkeysEnable'])
        self.checkboxvar['Debug Overlay'].set(self.ed_ap.config['DebugOverlay'])
        self.checkboxvar['Debug OCR'].set(self.ed_ap.config['DebugOCR'])
        self.checkboxvar['Debug Images'].set(self.ed_ap.config['DebugImages'])
        self.checkboxvar['AFKCombat AttackAtWill'].set(self.ed_ap.config['AFKCombat_AttackAtWill'])

        self.radiobuttonvar['dss_button'].set(self.ed_ap.config['DSSButton'])

        self.entries['ship']['SunPitchUp+Time'].delete(0, tk.END)

        self.entries['autopilot']['Sun Bright Threshold'].delete(0, tk.END)
        self.entries['autopilot']['Nav Align Tries'].delete(0, tk.END)
        self.entries['autopilot']['Jump Tries'].delete(0, tk.END)
        self.entries['autopilot']['Docking Retries'].delete(0, tk.END)
        self.entries['autopilot']['Wait For Autodock'].delete(0, tk.END)

        self.entries['refuel']['Refuel Threshold'].delete(0, tk.END)
        self.entries['refuel']['Scoop Timeout'].delete(0, tk.END)
        self.entries['refuel']['Fuel Threshold Abort'].delete(0, tk.END)

        self.entries['overlay']['X Offset'].delete(0, tk.END)
        self.entries['overlay']['Y Offset'].delete(0, tk.END)
        self.entries['overlay']['Font Size'].delete(0, tk.END)

        self.entries['buttons']['Start FSD'].delete(0, tk.END)
        self.entries['buttons']['Start SC'].delete(0, tk.END)
        self.entries['buttons']['Start Robigo'].delete(0, tk.END)
        self.entries['buttons']['Stop All'].delete(0, tk.END)

        self.entries['keys']['Modifier Key Delay'].delete(0, tk.END)
        self.entries['keys']['Default Hold Time'].delete(0, tk.END)
        self.entries['keys']['Repeat Key Delay'].delete(0, tk.END)

        self.entries['ship']['SunPitchUp+Time'].insert(0, float(self.ed_ap.sunpitchuptime))

        self.entries['autopilot']['Sun Bright Threshold'].insert(0, int(self.ed_ap.config['SunBrightThreshold']))
        self.entries['autopilot']['Nav Align Tries'].insert(0, int(self.ed_ap.config['NavAlignTries']))
        self.entries['autopilot']['Jump Tries'].insert(0, int(self.ed_ap.config['JumpTries']))
        self.entries['autopilot']['Docking Retries'].insert(0, int(self.ed_ap.config['DockingRetries']))
        self.entries['autopilot']['Wait For Autodock'].insert(0, int(self.ed_ap.config['WaitForAutoDockTimer']))
        self.entries['refuel']['Refuel Threshold'].insert(0, int(self.ed_ap.config['RefuelThreshold']))
        self.entries['refuel']['Scoop Timeout'].insert(0, int(self.ed_ap.config['FuelScoopTimeOut']))
        self.entries['refuel']['Fuel Threshold Abort'].insert(0, int(self.ed_ap.config['FuelThreasholdAbortAP']))
        self.entries['overlay']['X Offset'].insert(0, int(self.ed_ap.config['OverlayTextXOffset']))
        self.entries['overlay']['Y Offset'].insert(0, int(self.ed_ap.config['OverlayTextYOffset']))
        self.entries['overlay']['Font Size'].insert(0, int(self.ed_ap.config['OverlayTextFontSize']))

        self.entries['buttons']['Start FSD'].insert(0, str(self.ed_ap.config['HotKey_StartFSD']))
        self.entries['buttons']['Start SC'].insert(0, str(self.ed_ap.config['HotKey_StartSC']))
        self.entries['buttons']['Start Robigo'].insert(0, str(self.ed_ap.config['HotKey_StartRobigo']))
        self.entries['buttons']['Stop All'].insert(0, str(self.ed_ap.config['HotKey_StopAllAssists']))

        self.entries['keys']['Modifier Key Delay'].insert(0, float(self.ed_ap.config['Key_ModDelay']))
        self.entries['keys']['Default Hold Time'].insert(0, float(self.ed_ap.config['Key_DefHoldTime']))
        self.entries['keys']['Repeat Key Delay'].insert(0, float(self.ed_ap.config['Key_RepeatDelay']))

        if self.ed_ap.config['LogDEBUG']:
            self.radiobuttonvar['debug_mode'].set("Debug")
        elif self.ed_ap.config['LogINFO']:
            self.radiobuttonvar['debug_mode'].set("Info")
        else:
            self.radiobuttonvar['debug_mode'].set("Error")

        # Hotkeys
        if not self.alpha_standby:self.setup_hotkeys()

        # check for updates
        self.check_updates()

        sleep(0.25)  # Added because the custom tkinter takes longer to load? Without, you occasionally get errors
        # that the main thread is not in main loop.
        self.ed_ap.gui_loaded = True
        self.gui_loaded = True
        self.ed_ap.afc.health=HealthMonitor(self.ed_ap.afc)
        self.ed_ap.scr.afc_health=self.ed_ap.afc.health
        self.ed_ap.keys.afc_health=self.ed_ap.afc.health
        self.ed_ap.overlay.afc_health=self.ed_ap.afc.health
        self.root.after(50,self.drain_callbacks)
        if os.environ.get("AFC_ALPHA_CONTROL_SESSION"):
            self.root.after(500,self.alpha_switch_poll)
        from EDAPRemote import RemoteServer
        self.remote=RemoteServer(self)
        self.live_vision.remote=self.remote
        from EDAPTray import Tray
        self.tray=Tray(self)
        if not os.environ.get('AFC2_SLOT'):ttk.Button(self.main_viewport.navigation,text='Tray',command=self.tray.hide).pack(side='right',padx=4,before=self.main_viewport.selector)
        ttk.Button(self.main_viewport.navigation,text='Web',command=self.live_vision.remote_settings).pack(side='right',padx=4)
        if self.remote.enabled and not self.alpha_standby:
            try: self.remote.start()
            except Exception as exc: self.log_msg("AFC Remote failed: "+str(exc))
        # Send a log entry which will flush out the buffer.
        from EDAPShortcut import ensure_shortcut
        if os.environ.get('AFC_ALPHA_MANAGED')!='1':ensure_shortcut()
        from EDAPLighthouseMonitor import LighthouseMonitor
        self.lighthouse_monitor=LighthouseMonitor(self)
        if os.environ.get('AFC2_SLOT'):
            from AFC2UiBridge import WorkerUI
            self.native_bridge=WorkerUI(self)
        self.callback('log', 'ED Autopilot loaded successfully.')

    def setup_hotkeys(self):
        """ Enable or disable hotkeys.
        Global trap for these keys, the 'end' key will stop any current AP action the 'home' key will start the
        FSD Assist. May want another to start SC Assist.
        """
        # Remove all the hotkeys. Adding a dummy hotkey will eliminate an error if none had been configured.
        keyboard.add_hotkey(' ', print)
        keyboard.remove_all_hotkeys()

        if self.ed_ap.config['HotkeysEnable']:
            # Add the desired hotkeys
            keyboard.add_hotkey(self.ed_ap.config['HotKey_StopAllAssists'], self.stop_all_assists)
            keyboard.add_hotkey(self.ed_ap.config['HotKey_StartFSD'], self.callback, args=('fsd_start', None))
            keyboard.add_hotkey(self.ed_ap.config['HotKey_StartSC'], self.callback, args=('sc_start', None))
            keyboard.add_hotkey(self.ed_ap.config['HotKey_StartRobigo'], self.callback, args=('robigo_start', None))

            # TODO - Enable these to allow pips to be controlled by EDAP when using the defined keys (tbd).
            # keyboard.add_hotkey('up', self.callback, args=('up', None))
            # keyboard.add_hotkey('down', self.callback, args=('down', None))
            # keyboard.add_hotkey('left', self.callback, args=('left', None))
            # keyboard.add_hotkey('right', self.callback, args=('right', None))

    # callback from the EDAP, to configure GUI items
    def drain_callbacks(self):
        self.ed_ap.afc.health.beat("GUI")
        self.ed_ap.afc.performance.gui_beat()
        try:
            self.mailbox.drain(self.callback)
            if hasattr(self,'afc_learning_tab'):self.afc_learning_tab.refresh()
        except Exception:logger.exception("AFC GUI callback failed")
        finally:self.root.after(50,self.drain_callbacks)

    def callback(self, msg, body=None):
        if msg in ('fsd_stop','stop_all_assists'):
            gate=getattr(self,'alpha_capture_ready',None)
            if gate is not None:gate.cancel()
        if threading.get_ident()!=self.mailbox.owner:
            if msg in ("log","log+vce"):
                logger.info(body)
                self.mailbox.post("queued_log",body)
                if msg=="log+vce":self.ed_ap.vce.say(body)
            else:self.mailbox.post(msg,body)
            return
        if msg=="queued_log":
            self.log_msg(body,write_log=False);return
        if msg == 'log':
            self.log_msg(body)
        elif msg == 'log+vce':
            self.log_msg(body)
            self.ed_ap.vce.say(body)
        elif msg == 'statusline':
            self.update_statusline(body)
        elif msg == 'fsd_stop':
            logger.debug("Detected 'fsd_stop' callback msg")
            self.checkboxvar['FSD Route Assist'].set(0)
            self.check_cb('FSD Route Assist')
        elif msg == 'fsd_start':
            self.checkboxvar['FSD Route Assist'].set(1)
            self.check_cb('FSD Route Assist')
        elif msg == 'sc_stop':
            logger.debug("Detected 'sc_stop' callback msg")
            self.checkboxvar['Supercruise Assist'].set(0)
            self.check_cb('Supercruise Assist')
        elif msg == 'sc_start':
            self.checkboxvar['Supercruise Assist'].set(1)
            self.check_cb('Supercruise Assist')
        elif msg == 'waypoint_stop':
            logger.debug("Detected 'waypoint_stop' callback msg")
            self.checkboxvar['Waypoint Assist'].set(0)
            self.check_cb('Waypoint Assist')
        elif msg == 'waypoint_start':
            self.checkboxvar['Waypoint Assist'].set(1)
            self.check_cb('Waypoint Assist')
        elif msg == 'robigo_stop':
            logger.debug("Detected 'robigo_stop' callback msg")
            self.checkboxvar['Robigo Assist'].set(0)
            self.check_cb('Robigo Assist')
        elif msg == 'robigo_start':
            self.checkboxvar['Robigo Assist'].set(1)
            self.check_cb('Robigo Assist')
        elif msg == 'afk_stop':
            logger.debug("Detected 'afk_stop' callback msg")
            self.checkboxvar['AFK Combat Assist'].set(0)
            self.check_cb('AFK Combat Assist')
        elif msg == 'dss_start':
            logger.debug("Detected 'dss_start' callback msg")
            self.checkboxvar['DSS Assist'].set(1)
            self.check_cb('DSS Assist')
        elif msg == 'dss_stop':
            logger.debug("Detected 'dss_stop' callback msg")
            self.checkboxvar['DSS Assist'].set(0)
            self.check_cb('DSS Assist')
        elif msg == 'single_waypoint_stop':
            logger.debug("Detected 'single_waypoint_stop' callback msg")
            self.checkboxvar['Single Waypoint Assist'].set(0)
            self.check_cb('Single Waypoint Assist')

        elif msg == 'stop_all_assists':
            self.ed_ap.afc.calibration.cancel();self.ed_ap.afc.lighthouse_test.cancel()
            logger.debug("Detected 'stop_all_assists' callback msg")

            self.checkboxvar['FSD Route Assist'].set(0)
            self.check_cb('FSD Route Assist')

            self.checkboxvar['Supercruise Assist'].set(0)
            self.check_cb('Supercruise Assist')

            self.checkboxvar['Waypoint Assist'].set(0)
            self.check_cb('Waypoint Assist')

            self.checkboxvar['Robigo Assist'].set(0)
            self.check_cb('Robigo Assist')

            self.checkboxvar['AFK Combat Assist'].set(0)
            self.check_cb('AFK Combat Assist')

            self.checkboxvar['DSS Assist'].set(0)
            self.check_cb('DSS Assist')

            self.checkboxvar['Single Waypoint Assist'].set(0)
            self.check_cb('Single Waypoint Assist')

        elif msg == 'jumpcount':
            self.update_jumpcount(body)
        elif msg == 'update_ship_cfg':
            self.root.after(0, self.update_ship_cfg)
        elif msg == 'load_waypoints':
            # TODO - Enable this at some point to auto load the previous waypoints on startup. Not called at the moment.
            self.waypoint_editor_tab.editor_load_waypoint_file(body)
        elif msg == 'up':
            # TODO - Enable these to allow pips to be controlled by EDAP when using the defined keys (tbd). Not called at the moment.
            print('up')
            if ((self.ed_ap.status.get_flag(FlagsInMainShip) or self.ed_ap.status.get_flag(FlagsInFighter))
                    and self.ed_ap.status.get_gui_focus() == GuiFocusNoFocus):
                self.ed_ap.keys.send('ResetPowerDistribution')
                self.ed_ap.keys.send('IncreaseEnginesPower', repeat=3)
        elif msg == 'down':
            print('down')
            if ((self.ed_ap.status.get_flag(FlagsInMainShip) or self.ed_ap.status.get_flag(FlagsInFighter))
                    and self.ed_ap.status.get_gui_focus() == GuiFocusNoFocus):
                self.ed_ap.keys.send('ResetPowerDistribution')
        elif msg == 'left':
            print('left')
            if ((self.ed_ap.status.get_flag(FlagsInMainShip) or self.ed_ap.status.get_flag(FlagsInFighter))
                    and self.ed_ap.status.get_gui_focus() == GuiFocusNoFocus):
                self.ed_ap.keys.send('ResetPowerDistribution')
                self.ed_ap.keys.send('IncreaseSystemsPower', repeat=3)
        elif msg == 'right':
            print('right')
            if ((self.ed_ap.status.get_flag(FlagsInMainShip) or self.ed_ap.status.get_flag(FlagsInFighter))
                    and self.ed_ap.status.get_gui_focus() == GuiFocusNoFocus):
                self.ed_ap.keys.send('ResetPowerDistribution')
                self.ed_ap.keys.send('IncreaseWeaponsPower', repeat=3)

    def update_ship_cfg(self):
        """
        Load up the display with what we read from ED_AP for the current ship.
        Triggered when the ship is changed.
        @return:
        """
        self.entries['ship']['SunPitchUp+Time'].delete(0, tk.END)
        self.entries['ship']['SunPitchUp+Time'].insert(0, self.ed_ap.sunpitchuptime)

        if self.ed_ap.current_ship_cfg:
            self.throttle_keys = [key for key, value in self.ed_ap.current_ship_cfg.items() if 'Speed' in key]
            self.throttle_combo['values'] = self.throttle_keys

    def calibrate_callback(self):
        self.ed_ap.calibrate_target()

    def quit(self):
        logger.debug("Entered: quit")
        self.close_window()

    def close_legacy_cv(self):
        self.checkboxvar['Enable CV View'].set(0)
        self.ed_ap.set_cv_view(False)

    def alpha_capture_state(self, require_idle=True):
        """Managed startup context only; no focus, keys or changes to flight state."""
        from pathlib import Path
        from AFC2Control import read,owns
        from AFC2CaptureReady import idle_reason,known_ship_context
        ap=self.ed_ap
        if self.alpha_closing or self.alpha_standby or getattr(self,'alpha_quiesced',False):
            return None,None,{},"Flight computer is stopping or handing over"
        if getattr(ap,'terminate',False) or getattr(ap,'alpha_retire',False) or getattr(ap,'srs_waiting',False) or getattr(ap,'vss_waiting',False) or not owns():
            return None,None,{},"Flight authority is unavailable"
        session=Path(os.environ['AFC_ALPHA_CONTROL_SESSION'])
        request=read(session/'request.json');park=read(session/'park.json')
        if read(session/'abort.json') or (request and time.time()<request.get('deadline',0)) or (park and park.get('token')!=getattr(self,'alpha_park_token',None)):
            return None,None,{},"Flight handover or shutdown is in progress"
        if require_idle:
            reason=idle_reason(ap)
            if reason:return None,None,{},reason
        ship=dict(ap.jn.ship_state())
        source=ap.scr.capture_source
        owner=(os.environ.get('AFC2_TOKEN'),getattr(self,'alpha_park_token',None),source.method,tuple(source.expected))
        context=(owner,tuple(sorted(known_ship_context(ship).items())))
        return owner,context,ship,""

    def alpha_capture_notice(self, reason):
        if reason==self.alpha_capture_reason:return
        self.alpha_capture_reason=reason
        if reason:
            self.log_msg('AFC capture startup: '+reason)
            self.update_statusline(('Start pending: ' if self.alpha_start_waiting else '')+reason)
        else:self.update_statusline('Idle')
        if hasattr(self,'remote'):self.remote.message=('Start pending: ' if self.alpha_start_waiting else '')+reason

    def alpha_capture_cancel_ui(self, reason, attempted=False):
        gate=getattr(self,'alpha_capture_ready',None)
        if gate is not None:gate.cancel()
        if self.alpha_start_waiting or attempted:
            self.alpha_start_waiting=False
            self.checkboxvar['FSD Route Assist'].set(0)
            from EDAPCapture import idle
            if idle(self.ed_ap):
                for name in ('Supercruise Assist','AFK Combat Assist','Waypoint Assist','Robigo Assist','DSS Assist'):
                    self.lab_ck[name].config(state='active')
            self.alpha_capture_notice(reason)

    def alpha_capture_tick(self):
        gate=getattr(self,'alpha_capture_ready',None)
        if gate is None:return
        import win32gui
        from AFC2CaptureReady import window_context,delayed_start_reason
        try:
            owner,context,ship,reason=self.alpha_capture_state()
            if context is None:
                self.alpha_capture_cancel_ui(reason)
                gate.poll(self.ed_ap.scr.capture_source,win32gui,None)
                return
            source=self.ed_ap.scr.capture_source
            hwnd,_=window_context(win32gui,source)
            changed=gate.check_request(owner,ship,hwnd)
            if changed:
                self.alpha_capture_cancel_ui(changed);return
            reason=gate.poll(source,win32gui,context,lambda expected:self.alpha_capture_state()[1]==expected)
            if self.alpha_start_waiting and gate.pending is None:
                self.alpha_capture_cancel_ui('Start cancelled');return
            if gate.pending is not None and not reason:
                # Re-read authority and journal after native completion. The
                # original flight startup runs only after this request survives.
                fresh_owner,fresh_context,fresh_ship,reason=self.alpha_capture_state()
                changed=gate.check_request(fresh_owner,fresh_ship,hwnd)
                if changed or fresh_context!=context:
                    self.alpha_capture_cancel_ui(changed or 'Start cancelled: context changed');return
                reason=reason or delayed_start_reason(self.ed_ap,fresh_ship)
                if not reason:
                    self.alpha_capture_notice('')
                    if gate.start_ready(owner,source,self._start_fsd_ready):
                        self.alpha_start_waiting=False
                    return
            self.alpha_capture_notice(reason)
        except Exception as exc:
            # A failed startup check is never permission to start with stale
            # context. It remains visible and may be retried while still idle.
            gate.poll(self.ed_ap.scr.capture_source,win32gui,None)
            self.alpha_capture_notice('Waiting for capture startup: '+str(exc)[:180])

    def alpha_switch_poll(self):
        """Passive boot, status checkpoint, candidate validation and authority activation."""
        from pathlib import Path
        import time,threading
        from AFC2Control import read,atomic,owns,discard
        from AFC2Mission import snapshot,valid,validation_reason,progress
        from EDAPCapture import counters
        session=Path(os.environ["AFC_ALPHA_CONTROL_SESSION"])
        ap=self.ed_ap
        closing=False
        try:
            if read(session/"abort.json").get("shutdown") is True:
                closing=True;self.close_window();return
            self.alpha_capture_tick()
            park=read(session/"park.json")
            if park and park.get("token")!=getattr(self,"alpha_park_token",None) and not owns():
                # Stop the old engine at its verified boundary. Never restart
                # or grant readiness until all its control thread work ended.
                ap.alpha_retire=True
                if not self.alpha_standby:
                    keyboard.unhook_all();self.remote.stop();self.alpha_quiesced=True
                    self.alpha_standby=True;os.environ["AFC2_STANDBY"]="1"
                    self.live_vision.close();self.live_vision.set_legacy(False)
                    ap.overlay.overlay_clear();ap.overlay.overlay_afc_ring(None)
                if ap.ap_thread is not None and ap.ap_thread.is_alive():return
                from EDAPCapture import idle
                if not idle(ap):return
                # Flush old engine callbacks before a new activation can occur.
                self.mailbox.drain(self.callback)
                self.FSD_A_running=False
                self.checkboxvar["FSD Route Assist"].set(0)
                for name in ("FSD Route Assist","Supercruise Assist","Waypoint Assist","Robigo Assist","AFK Combat Assist","DSS Assist"):
                    if name in self.lab_ck:self.lab_ck[name].configure(state="normal")
                ap.alpha_handover_request=None;ap.alpha_resume=None
                self.alpha_park_token=park["token"]
                for name in ("activate.json","candidate.json","accept.json","resume-result.json"):
                    discard(session/name)
                atomic(session/"parked.json",{"token":self.alpha_park_token,"at":time.time()})
                self.alpha_preload_started=False
                self.alpha_models_ready=False
                self.alpha_models_error=None
            if self.alpha_standby:
                if read(session/'abort.json'):
                    closing=True;self.close_window();return
                if not getattr(self,"alpha_preload_started",False):
                    self.alpha_preload_started=True
                    self.alpha_source_context=read(session/'source-snapshot.json')
                    self.alpha_source_log=read(session/'source-log-tail.json').get("text","")
                    def preload():
                        try:
                            # Load both models before READY, never send a command from standby.
                            ap.mach_learn
                            self.alpha_models_ready=True
                        except Exception as exc:self.alpha_models_error=str(exc)
                    threading.Thread(target=preload,daemon=True,name="AFC2-StandbyBoot").start()
                if getattr(self,"alpha_models_error",None):
                    atomic(session/"ready.json",{"ready":False,"error":self.alpha_models_error});return
                def standby_wait(reason,extend=True,quiet_status=False):
                    from AFC2Standby import standby_detail
                    reason=standby_detail(ap,reason)
                    # Process liveness is NOT permission to take flight authority.
                    if getattr(self,"alpha_standby_reason",None)!=reason:
                        logger.info("AFC2 standby waiting: %s",reason)
                        self.alpha_standby_reason=reason
                        discard(session/"accept.json")
                    atomic(session/"ready.json",dict(ready=False,standby_waiting=extend,quiet_status=quiet_status,performance=counters(getattr(ap,"scr",None)),
                        reason=reason,at=time.time(),pid=os.getpid(),park_token=getattr(self,"alpha_park_token",None)))
                if not getattr(self,"alpha_models_ready",False):
                    standby_wait("Loading standby models",False);return
                if ap.ap_thread is not None and ap.ap_thread.is_alive():
                    standby_wait("Waiting for previous engine to stop",False);return
                if self.alpha_capture_ready is not None and not self.alpha_capture_ready.settled():
                    standby_wait("Waiting for cancelled capture initialization",False);return
                if not hasattr(self,"alpha_standby_capture"):
                    from AFC2Standby import StandbyCapture
                    self.alpha_standby_capture=StandbyCapture()
                import win32gui
                source=ap.scr.capture_source
                candidate=read(session/"candidate.json")
                passive=not owns()
                source.delivery(float("inf") if passive and not candidate else None)
                try:reason=self.alpha_standby_capture.poll(source,win32gui,passive)
                except RuntimeError as exc:
                    atomic(session/"ready.json",dict(ready=False,error=str(exc),at=time.time()));return
                if reason:
                    standby_wait(reason);return
                try:ship=ap.jn.ship_state()
                except (OSError,ValueError):
                    standby_wait("Waiting for readable journal");return
                if not ship.get("type"):
                    standby_wait("Waiting for ship context");return
                from AFC2Standby import StandbyStatus
                if not hasattr(self,"alpha_standby_status"):
                    self.alpha_standby_status=StandbyStatus()
                if not self.alpha_standby_status.current(ap,ship):
                    if self.alpha_standby_status.quiet:
                        standby_wait("Status.json unverändert · Übernahme erst mit frischen Daten",quiet_status=True)
                    else:
                        standby_wait("Waiting for fresh Status.json")
                    return
                if ap.current_ship_type!=ship["type"]:
                    ap.current_ship_type=ship["type"]
                    ap.load_ship_configuration(ship["type"])
                    ap.current_ship_cfg=ap.ship_configs["Ship_Configs"][ship["type"]]
                self.alpha_standby_reason=None
                atomic(session/"ready.json",{"ready":True,"pid":os.getpid(),"at":time.time(),"park_token":getattr(self,"alpha_park_token",None),"performance":counters(ap.scr)})
                self.alpha_source_context=read(session/'source-snapshot.json') or self.alpha_source_context
                if candidate and candidate==read(session/"candidate.json"):
                    # No READY heartbeat alone can accept a checkpoint. Only
                    # the newly awake stream may contribute actual pixels.
                    if not source.fresh_pixels():
                        discard(session/"accept.json")
                        return
                    record=candidate.get("record",{})
                    kind=candidate.get("kind")
                    reason="" if record.get("mode")=="IDLE" else validation_reason(ap.afc.early.status(),ship,record,kind)
                    atomic(session/"accept.json",{"token":candidate["token"],"accepted":not reason,"reason":reason,"at":time.time()})
                    progress(session,candidate["token"],"VALIDATING",reason or "Target accepted verified checkpoint")
                activate=read(session/"activate.json")
                if not activate or not owns():return
                if not source.fresh_pixels():return
                record=activate.get("record",{})
                kind=activate.get("kind")
                if record.get("mode")=="FSD" and not valid(ap.afc.early.status(),ap.jn.ship_state(),record,kind):
                    atomic(session/"resume-result.json",{"token":activate["token"],"result":"refused","reason":"Live context changed"});return
                # Only after exclusive broker grant may engine or hotkeys start.
                self.alpha_standby=False;os.environ["AFC2_STANDBY"]="0"
                self.alpha_quiesced=False;ap.alpha_retire=False
                discard(session/"activate.json")
                discard(session/"park.json")
                if not os.environ.get('AFC2_SLOT'):self.root.deiconify()
                self.setup_hotkeys()
                if self.remote.enabled:
                    try:self.remote.start()
                    except Exception:logger.exception("AFC2 remote startup")
                import kthread
                ap.ap_thread=kthread.KThread(target=ap.engine_loop,name="EDAutopilot")
                if record.get("mode")=="FSD":
                    ap.alpha_resume=activate
                    self.callback("fsd_start")
                else:
                    from AFC2Mission import restore
                    restore(ap,record,kind)
                    atomic(session/"resume-result.json",{"token":activate["token"],"result":"resumed","mode":"IDLE","at":time.time()})
                ap.ap_thread.start()
            else:
                if getattr(ap,"vss_waiting",False):
                    if not getattr(self,"alpha_srs_quiet",False):
                        keyboard.unhook_all();self.remote.stop();self.alpha_srs_quiet=True
                    ticket=getattr(ap,"vss_ticket",None)
                    if ticket and ap.fsd_assist_enabled and ap.ap_thread.is_alive():
                        atomic(session/"vss-quiesced.json",dict(ticket=ticket,at=time.time(),performance=counters(getattr(ap,"scr",None))))
                elif getattr(ap,"srs_waiting",False):
                    if not getattr(self,"alpha_srs_quiet",False):
                        keyboard.unhook_all();self.remote.stop();self.alpha_srs_quiet=True
                    token=getattr(ap,"srs_token",None)
                    if token:atomic(session/"srs-quiesced.json",dict(token=token,at=time.time(),performance=counters(getattr(ap,"scr",None))))
                elif getattr(self,"alpha_srs_quiet",False) and owns():
                    self.setup_hotkeys()
                    if self.remote.enabled:self.remote.start()
                    self.alpha_srs_quiet=False
                if owns() and not getattr(ap,"srs_waiting",False) and not getattr(ap,"vss_waiting",False):
                    engine_alive=bool(ap.ap_thread is not None and ap.ap_thread.is_alive())
                    if time.monotonic()-getattr(self,"alpha_checkpoint_at",0)>1.5 or not engine_alive:
                        atomic(session/"mission.json",snapshot(ap));self.alpha_checkpoint_at=time.monotonic()
                    atomic(session/"ready.json",{"ready":True,"pid":os.getpid(),"at":time.time(),"park_token":getattr(self,"alpha_park_token",None),"engine_alive":engine_alive,"flight_requested":bool(ap.fsd_assist_enabled),"performance":counters(getattr(ap,"scr",None))})
                    request=read(session/"request.json")
                    if request and time.time()<request.get("deadline",0):
                        if ap.fsd_assist_enabled and ap.afc_route_busy:
                            ap.alpha_handover_request=request
                        else:
                            from EDAPCapture import idle
                            if idle(ap) and not ap.afc.early.owned and request.get('mode')=='IDLE':
                                old=read(session/"boundary.json")
                                if old.get("token")!=request["token"]:
                                    record=snapshot(ap,"IDLE",include_learning=True)
                                    atomic(session/"boundary.json",{"token":request["token"],"record":record})
                                    progress(session,request["token"],"BOUNDARY","Idle checkpoint ready")
                            elif request.get("mode")=="IDLE":
                                progress(session,request["token"],"WAIT_BOUNDARY","Source not idle or FSD still owned")
                    boundary=read(session/"boundary.json")
                    if request and boundary.get("token")==request.get("token") and not boundary.get("cancelled"):
                        if not getattr(self,"alpha_quiesced",False):
                            keyboard.unhook_all()
                            self.remote.stop()
                            self.alpha_quiesced=True
                        atomic(session/"quiesced.json",{"token":request["token"]})
                        progress(session,request["token"],"QUIESCED","Source controls released")
                    elif getattr(self,"alpha_quiesced",False):
                        self.setup_hotkeys()
                        if self.remote.enabled:self.remote.start()
                        self.alpha_quiesced=False
                # Alpha 8 keeps the source process resident. The park request
                # above handles the transition after exclusive authority moves.
            if read(session/"abort.json") and self.alpha_standby:
                closing=True;self.close_window();return
        except Exception as exc:
            logger.exception("AFC2 control polling failed")
            try:
                pending=read(session/"request.json") or read(session/"candidate.json")
                if pending.get("token"):progress(session,pending["token"],"ERROR",str(exc)[:240])
            except Exception:pass
        finally:
            if not closing:self.root.after(500,self.alpha_switch_poll)

    def close_window(self):
        logger.debug("Entered: close_window")
        self.alpha_closing=True
        gate=getattr(self,'alpha_capture_ready',None)
        if gate is not None:gate.cancel(close=True)
        self.main_viewport.save_geometry()
        self.ed_ap.afc.calibration.cancel();self.ed_ap.afc.lighthouse_test.cancel()
        self.stop_fsd()
        self.stop_sc()
        if hasattr(self,"tray"): self.tray.close()
        if hasattr(self,"remote"): self.remote.stop()
        self.live_vision.shutdown()
        if hasattr(self,'lighthouse_monitor'):self.lighthouse_monitor.close()
        if hasattr(self,'departure_photos'):self.departure_photos.close()
        if hasattr(self,'native_bridge'):
            try:self.native_bridge.close()
            except Exception:logger.exception('AFC display shutdown')
        self.ed_ap.quit()
        self.ed_ap.afc.health.close()
        self.ed_ap.afc.writer.close()
        if hasattr(self,'log_publisher'):self.log_publisher.close()
        sleep(0.1)
        self.root.destroy()

    # this routine is to stop any current autopilot activity
    def stop_all_assists(self):
        logger.debug("Entered: stop_all_assists")
        self.callback('stop_all_assists')

    def start_fsd(self):
        gate=getattr(self,'alpha_capture_ready',None)
        # A verified supervisor handover keeps its existing validation and
        # startup path. An already-running route is never capture-reinitialized.
        if gate is None or getattr(self.ed_ap,'alpha_resume',None) or self.ed_ap.fsd_assist_enabled:
            if gate is not None:gate.cancel()
            self._start_fsd_ready();return
        epoch=gate.epoch
        try:
            owner,context,ship,reason=self.alpha_capture_state(require_idle=False)
            if context is None:
                self.alpha_capture_cancel_ui(reason,attempted=True);return
            source=self.ed_ap.scr.capture_source
            with gate.lock:
                if gate.closed or gate.epoch!=epoch:return
                # Healthy startup preserves the established behavior, including
                # docking/undocking and route initialization inside the engine.
                if gate.pending is None and gate.settled() and source.watchdog_available():
                    gate.pending=None
                    self.alpha_start_waiting=False
                    self._start_fsd_ready();return
            owner,context,ship,reason=self.alpha_capture_state()
            if context is None:
                self.alpha_capture_cancel_ui(reason,attempted=True);return
            import win32gui
            from AFC2CaptureReady import window_context
            hwnd,_=window_context(win32gui,source)
            with gate.lock:
                if gate.closed or gate.epoch!=epoch:return
                gate.queue_start(owner,ship,hwnd)
                self.alpha_start_waiting=True
            self.alpha_capture_tick()
        except Exception as exc:
            self.alpha_capture_cancel_ui('Start cancelled: '+str(exc)[:180],attempted=True)

    def _start_fsd_ready(self):
        logger.debug("Entered: start_fsd")
        self.ed_ap.set_fsd_assist(True)
        self.FSD_A_running = True
        self.log_msg("FSD Route Assist start")
        self.ed_ap.vce.say("FSD Route Assist On")

    def stop_fsd(self):
        logger.debug("Entered: stop_fsd")
        gate=getattr(self,'alpha_capture_ready',None)
        if gate is not None:gate.cancel()
        self.alpha_start_waiting=False
        self.ed_ap.set_fsd_assist(False)
        self.FSD_A_running = False
        self.log_msg("FSD Route Assist stop")
        self.ed_ap.vce.say("FSD Route Assist Off")
        self.update_statusline("Idle")

    def start_sc(self):
        logger.debug("Entered: start_sc")
        self.ed_ap.set_sc_assist(True)
        self.SC_A_running = True
        self.log_msg("SC Assist start")
        self.ed_ap.vce.say("Supercruise Assist On")

    def stop_sc(self):
        logger.debug("Entered: stop_sc")
        self.ed_ap.set_sc_assist(False)
        self.SC_A_running = False
        self.log_msg("SC Assist stop")
        self.ed_ap.vce.say("Supercruise Assist Off")
        self.update_statusline("Idle")

    def start_waypoint(self):
        logger.debug("Entered: start_waypoint")
        self.ed_ap.set_waypoint_assist(True)
        self.WP_A_running = True
        self.log_msg("Waypoint Assist start")
        self.ed_ap.vce.say("Waypoint Assist On")

    def stop_waypoint(self):
        logger.debug("Entered: stop_waypoint")
        self.ed_ap.set_waypoint_assist(False)
        self.WP_A_running = False
        self.log_msg("Waypoint Assist stop")
        self.ed_ap.vce.say("Waypoint Assist Off")
        self.update_statusline("Idle")

    def start_robigo(self):
        logger.debug("Entered: start_robigo")
        self.ed_ap.set_robigo_assist(True)
        self.RO_A_running = True
        self.log_msg("Robigo Assist start")
        self.ed_ap.vce.say("Robigo Assist On")

    def stop_robigo(self):
        logger.debug("Entered: stop_robigo")
        self.ed_ap.set_robigo_assist(False)
        self.RO_A_running = False
        self.log_msg("Robigo Assist stop")
        self.ed_ap.vce.say("Robigo Assist Off")
        self.update_statusline("Idle")

    def start_dss(self):
        logger.debug("Entered: start_dss")
        self.ed_ap.set_dss_assist(True)
        self.DSS_A_running = True
        self.log_msg("DSS Assist start")
        self.ed_ap.vce.say("DSS Assist On")

    def stop_dss(self):
        logger.debug("Entered: stop_dss")
        self.ed_ap.set_dss_assist(False)
        self.DSS_A_running = False
        self.log_msg("DSS Assist stop")
        self.ed_ap.vce.say("DSS Assist Off")
        self.update_statusline("Idle")

    def start_single_waypoint_assist(self):
        """ The debug command to go to a system or station or both."""
        logger.debug("Entered: start_single_waypoint_assist")
        system = self.single_waypoint_system.get()
        station = self.single_waypoint_station.get()

        if system != "" or station != "":
            self.ed_ap.set_single_waypoint_assist(system, station, True)
            self.SWP_A_running = True
            self.log_msg("Single Waypoint Assist start")
            self.ed_ap.vce.say("Single Waypoint Assist On")

    def stop_single_waypoint_assist(self):
        """ The debug command to go to a system or station or both."""
        logger.debug("Entered: stop_single_waypoint_assist")
        self.ed_ap.set_single_waypoint_assist("", "", False)
        self.SWP_A_running = False
        self.log_msg("Single Waypoint Assist stop")
        self.ed_ap.vce.say("Single Waypoint Assist Off")
        self.update_statusline("Idle")

    def about(self):
        webbrowser.open_new("https://github.com/SumZer0-git/EDAPGui")

    def check_for_updates(self, repo_path):
        try:
            # Fetch the latest changes from the remote repository
            subprocess.run(["git", "fetch"], cwd=repo_path, check=True, capture_output=True)

            # Get the current commit hash of the local repository
            local_hash = subprocess.run(["git", "rev-parse", "HEAD"], cwd=repo_path, capture_output=True, text=True,
                                        check=True).stdout.strip()

            # Get the commit hash of the remote repository
            remote_hash = subprocess.run(["git", "rev-parse", "origin/HEAD"], cwd=repo_path, capture_output=True,
                                         text=True, check=True).stdout.strip()

            # Compare the commit hashes
            if local_hash != remote_hash:
                print("The repository has been updated. Please clone it again to get the latest version.")
                return True
            else:
                print("The repository is up to date.")
                return False

        except subprocess.CalledProcessError as e:
            print(f"Error checking for updates: {e}")
            return False
        except FileNotFoundError:
            print("Git command not found. Please ensure Git is installed and in your system's PATH.")
            return False

    def check_updates(self):
        self.log_msg("AFC fork: upstream update check disabled.")

    def on_throttle_select(self, event):
        # The actual logi cis done on the edit curve buttons.
        pass

    def open_changelog(self):
        webbrowser.open_new("https://github.com/SumZer0-git/EDAPGui/blob/main/ChangeLog.md")

    def open_discord(self):
        webbrowser.open_new("https://discord.gg/HCgkfSc")

    def open_logfile(self):
        from EDlogger import log_manager
        os.startfile(str(log_manager.active))

    def log_msg(self, msg, write_log=True):
        if threading.get_ident()!=self.mailbox.owner:
            if write_log:logger.info(msg)
            self.mailbox.post("queued_log",msg);return
        message = datetime.now().strftime("%H:%M:%S: ") + msg

        try:
            if not self.gui_loaded:
                # Store message in queue
                self.log_buffer.put(message)
                if write_log:logger.info(msg)
            else:
                # Add queued messages to the list
                while not self.log_buffer.empty():
                    self.msgList.insert(tk.END, self.log_buffer.get())

                self.msgList.insert(tk.END, message)
                self.msgList.yview(tk.END)
                if write_log:logger.info(msg)
        except:
            # Store message in queue
            self.log_buffer.put(message)
            if write_log:logger.info(msg)

    def set_statusbar(self, txt):
        self.statusbar.configure(text=txt)

    def update_jumpcount(self, txt):
        self.jumpcount.configure(text=txt.split(' ETA:',1)[0])
    def update_eta_status(self, eta):
        from EDAPFlightStats import duration
        if not hasattr(self,'eta_status'): return
        n=eta['remaining']; state=eta['state']; sec=eta['seconds']
        prefix='≥ ' if state=='Current leg overdue' else ''
        self.eta_status.configure(text=f"ETA: {prefix}{duration(sec,True)} | Remaining: {n if n is not None else '?'} | {state}")

    def update_statusline(self, txt):
        self.status.configure(text="Status: " + txt)
        self.log_msg(f"Status update: {txt}")

    def ship_throttle_0(self):
        self.ed_ap.set_throttle_0()
        self.throttle_var.set(self.ed_ap.speed_demand)

    def ship_throttle_50(self):
        self.ed_ap.set_throttle_50()
        self.throttle_var.set(self.ed_ap.speed_demand)

    def ship_throttle_100(self):
        self.ed_ap.set_throttle_100()
        self.throttle_var.set(self.ed_ap.speed_demand)

    def edit_roll_curve(self):
        # Get current ship roll curve
        if self.ed_ap.current_ship_cfg:
            # Get the selected speed from the combobox
            selected_throttle = self.throttle_var.get()  # i.e. SCSpeed50 etc.
            if selected_throttle in self.ed_ap.current_ship_cfg:
                spd_dmd_dict = self.ed_ap.current_ship_cfg[selected_throttle]
                if 'RollRate' in spd_dmd_dict:
                    curve = spd_dmd_dict['RollRate']
                    # Edit the curve
                    new_curve = line_editor(curve, f"{selected_throttle} - Roll curve")
                    if new_curve is not None:
                        if messagebox.askyesno("RPY curve", "Keep the changes made to curve? If Yes, remember to save."):
                            spd_dmd_dict['RollRate'] = new_curve
            else:
                messagebox.showinfo("EDAP", "Select a Throttle setting in the dropdown above.")

    def edit_pit_curve(self):
        # Get current ship pitch curve
        if self.ed_ap.current_ship_cfg:
            # Get the selected speed from the combobox
            selected_throttle = self.throttle_var.get()  # i.e. SCSpeed50 etc.
            if selected_throttle in self.ed_ap.current_ship_cfg:
                spd_dmd_dict = self.ed_ap.current_ship_cfg[selected_throttle]
                if 'PitchRate' in spd_dmd_dict:
                    curve = spd_dmd_dict['PitchRate']
                    # Edit the curve
                    new_curve = line_editor(curve, f"{selected_throttle} - Pitch curve")
                    if new_curve is not None:
                        if messagebox.askyesno("RPY curve", "Keep the changes made to curve? If Yes, remember to save."):
                            spd_dmd_dict['PitchRate'] = new_curve
            else:
                messagebox.showinfo("EDAP", "Select a Throttle setting in the dropdown above.")

    def edit_yaw_curve(self):
        # Get current ship yaw curve
        if self.ed_ap.current_ship_cfg:
            # Get the selected speed from the combobox
            selected_throttle = self.throttle_var.get()  # i.e. SCSpeed50 etc.
            if selected_throttle in self.ed_ap.current_ship_cfg:
                spd_dmd_dict = self.ed_ap.current_ship_cfg[selected_throttle]
                if 'YawRate' in spd_dmd_dict:
                    curve = spd_dmd_dict['YawRate']
                    # Edit the curve
                    new_curve = line_editor(curve, f"{selected_throttle} - Pitch curve")
                    if new_curve is not None:
                        if messagebox.askyesno("RPY curve", "Keep the changes made to curve? If Yes, remember to save."):
                            spd_dmd_dict['YawRate'] = new_curve
            else:
                messagebox.showinfo("EDAP", "Select a Throttle setting in the dropdown above.")

    def tuning_align_target(self):
        """
        Aligns to the target for tuning.
        @return: N/A
        """
        self.ed_ap.compass_align(self.ed_ap.scrReg)

    def save_settings(self):
        self.entry_update(None)
        self.ed_ap.update_config()
        self.ed_ap.update_ship_configs()
        self.calibration.save_ocr_calibration_data()
        self.log_msg("Saved all settings.")

    def load_settings(self):
        self.ed_ap.load_ship_configs()

    def open_help(self):
        # Determine the active Tab
        tab_text = self._nb.tab(self._nb.select(), "text")

        if tab_text == "Main":
            webbrowser.open_new("https://github.com/SumZer0-git/EDAPGui/blob/main/docs/Main.md")
        elif tab_text == "Settings":
            webbrowser.open_new("https://github.com/SumZer0-git/EDAPGui/blob/main/docs/Settings.md")
        elif tab_text == "Debug/Test":
            webbrowser.open_new("https://github.com/SumZer0-git/EDAPGui/blob/main/docs/DebugTest.md")
        elif tab_text == "Calibration":
            webbrowser.open_new("https://github.com/SumZer0-git/EDAPGui/blob/main/docs/Calibration.md")
        elif tab_text == "Waypoints":
            webbrowser.open_new("https://github.com/SumZer0-git/EDAPGui/blob/main/docs/WaypointEditor.md")
        elif tab_text == "Colonization":
            webbrowser.open_new("https://github.com/SumZer0-git/EDAPGui/blob/main/docs/ColonizationEditor.md")
        elif tab_text == "TCE":
            webbrowser.open_new("https://github.com/SumZer0-git/EDAPGui/blob/main/docs/TCE.md")
        else:
            messagebox.showwarning("Warning", f"No match for tab text '{tab_text}'. Please report to developers.")
            webbrowser.open_new("https://github.com/SumZer0-git/EDAPGui/blob/main/docs/Main.md")


    def entry_update(self, event):
        """
        # new data was added to a field, re-read them all for simple logic
        @param event: A dummy argument required the calling function.
        @return: Nothing
        """
        try:
            self.ed_ap.sunpitchuptime = float(self.entries['ship']['SunPitchUp+Time'].get())

            self.ed_ap.config['SunBrightThreshold'] = int(self.entries['autopilot']['Sun Bright Threshold'].get())
            self.ed_ap.config['NavAlignTries'] = int(self.entries['autopilot']['Nav Align Tries'].get())
            self.ed_ap.config['JumpTries'] = int(self.entries['autopilot']['Jump Tries'].get())
            self.ed_ap.config['DockingRetries'] = int(self.entries['autopilot']['Docking Retries'].get())
            self.ed_ap.config['WaitForAutoDockTimer'] = int(self.entries['autopilot']['Wait For Autodock'].get())
            self.ed_ap.config['RefuelThreshold'] = int(self.entries['refuel']['Refuel Threshold'].get())
            self.ed_ap.config['FuelScoopTimeOut'] = int(self.entries['refuel']['Scoop Timeout'].get())
            self.ed_ap.config['FuelThreasholdAbortAP'] = int(self.entries['refuel']['Fuel Threshold Abort'].get())
            self.ed_ap.config['OverlayTextXOffset'] = int(self.entries['overlay']['X Offset'].get())
            self.ed_ap.config['OverlayTextYOffset'] = int(self.entries['overlay']['Y Offset'].get())
            self.ed_ap.config['OverlayTextFontSize'] = int(self.entries['overlay']['Font Size'].get())
            self.ed_ap.config['HotKey_StartFSD'] = str(self.entries['buttons']['Start FSD'].get())
            self.ed_ap.config['HotKey_StartSC'] = str(self.entries['buttons']['Start SC'].get())
            self.ed_ap.config['HotKey_StartRobigo'] = str(self.entries['buttons']['Start Robigo'].get())
            self.ed_ap.config['HotKey_StopAllAssists'] = str(self.entries['buttons']['Stop All'].get())
            self.ed_ap.config['VoiceEnable'] = self.checkboxvar['Enable Voice'].get()
            self.ed_ap.config['ElwScannerEnable'] = self.checkboxvar['ELW Scanner'].get()
            self.ed_ap.config['DebugOverlay'] = self.checkboxvar['Debug Overlay'].get()
            self.ed_ap.config['AFKCombat_AttackAtWill'] = self.checkboxvar['AFKCombat AttackAtWill'].get()
            self.ed_ap.config['HotkeysEnable'] = self.checkboxvar['Enable Hotkeys'].get()
            self.ed_ap.config['DebugOCR'] = self.checkboxvar['Debug OCR'].get()
            self.ed_ap.config['DebugImages'] = self.checkboxvar['Debug Images'].get()
            self.ed_ap.config['Key_ModDelay'] = float(self.entries['keys']['Modifier Key Delay'].get())
            self.ed_ap.config['Key_DefHoldTime'] = float(self.entries['keys']['Default Hold Time'].get())
            self.ed_ap.config['Key_RepeatDelay'] = float(self.entries['keys']['Repeat Key Delay'].get())
            self.ed_ap.config['AutoTuneRPYRates'] = self.checkboxvar['Enable Auto-tune RPY'].get()

            # Process config[] settings to update classes as necessary
            self.ed_ap.process_config_settings()
        except:
            messagebox.showinfo("Exception", "Invalid float entered")

    def check_cb(self, field):
        if getattr(self,'alpha_standby',False) or getattr(self.ed_ap,'alpha_retire',False):return
        """ Check checkbox
            ckbox.state:(ACTIVE | DISABLED)
            ('FSD Route Assist', 'Supercruise Assist', 'Enable Voice', 'Enable CV View')
        """
        if field in ('FSD Route Assist','Supercruise Assist','Waypoint Assist','Robigo Assist','AFK Combat Assist','DSS Assist','Single Waypoint Assist') and (getattr(self.ed_ap,'remote_target_busy',False) or self.ed_ap.afc.calibration.busy or self.ed_ap.afc.lighthouse_test.busy) and self.checkboxvar[field].get():
            self.checkboxvar[field].set(0)
            self.log_msg('Stop initial calibration first.')
            return
        # print("got event:",  checkboxvar['FSD Route Assist'].get(), " ", str(FSD_A_running))
        if field == 'FSD Route Assist':
            if self.checkboxvar['FSD Route Assist'].get() == 1 and self.FSD_A_running == False:
                self.lab_ck['AFK Combat Assist'].config(state='disabled')
                self.lab_ck['Supercruise Assist'].config(state='disabled')
                self.lab_ck['Waypoint Assist'].config(state='disabled')
                self.lab_ck['Robigo Assist'].config(state='disabled')
                self.lab_ck['DSS Assist'].config(state='disabled')
                self.start_fsd()

            elif self.checkboxvar['FSD Route Assist'].get() == 0 and (self.FSD_A_running == True or self.alpha_start_waiting):
                self.stop_fsd()
                self.lab_ck['Supercruise Assist'].config(state='active')
                self.lab_ck['AFK Combat Assist'].config(state='active')
                self.lab_ck['Waypoint Assist'].config(state='active')
                self.lab_ck['Robigo Assist'].config(state='active')
                self.lab_ck['DSS Assist'].config(state='active')

        if field == 'Supercruise Assist':
            if self.checkboxvar['Supercruise Assist'].get() == 1 and self.SC_A_running == False:
                self.lab_ck['FSD Route Assist'].config(state='disabled')
                self.lab_ck['AFK Combat Assist'].config(state='disabled')
                self.lab_ck['Waypoint Assist'].config(state='disabled')
                self.lab_ck['Robigo Assist'].config(state='disabled')
                self.lab_ck['DSS Assist'].config(state='disabled')
                self.start_sc()

            elif self.checkboxvar['Supercruise Assist'].get() == 0 and self.SC_A_running == True:
                self.stop_sc()
                self.lab_ck['FSD Route Assist'].config(state='active')
                self.lab_ck['AFK Combat Assist'].config(state='active')
                self.lab_ck['Waypoint Assist'].config(state='active')
                self.lab_ck['Robigo Assist'].config(state='active')
                self.lab_ck['DSS Assist'].config(state='active')

        if field == 'Waypoint Assist':
            if self.checkboxvar['Waypoint Assist'].get() == 1 and self.WP_A_running == False:
                self.lab_ck['FSD Route Assist'].config(state='disabled')
                self.lab_ck['Supercruise Assist'].config(state='disabled')
                self.lab_ck['AFK Combat Assist'].config(state='disabled')
                self.lab_ck['Robigo Assist'].config(state='disabled')
                self.lab_ck['DSS Assist'].config(state='disabled')
                self.start_waypoint()

            elif self.checkboxvar['Waypoint Assist'].get() == 0 and self.WP_A_running == True:
                self.stop_waypoint()
                self.lab_ck['FSD Route Assist'].config(state='active')
                self.lab_ck['Supercruise Assist'].config(state='active')
                self.lab_ck['AFK Combat Assist'].config(state='active')
                self.lab_ck['Robigo Assist'].config(state='active')
                self.lab_ck['DSS Assist'].config(state='active')

        if field == 'Robigo Assist':
            if self.checkboxvar['Robigo Assist'].get() == 1 and self.RO_A_running == False:
                self.lab_ck['FSD Route Assist'].config(state='disabled')
                self.lab_ck['Supercruise Assist'].config(state='disabled')
                self.lab_ck['AFK Combat Assist'].config(state='disabled')
                self.lab_ck['Waypoint Assist'].config(state='disabled')
                self.lab_ck['DSS Assist'].config(state='disabled')
                self.start_robigo()

            elif self.checkboxvar['Robigo Assist'].get() == 0 and self.RO_A_running == True:
                self.stop_robigo()
                self.lab_ck['FSD Route Assist'].config(state='active')
                self.lab_ck['Supercruise Assist'].config(state='active')
                self.lab_ck['AFK Combat Assist'].config(state='active')
                self.lab_ck['Waypoint Assist'].config(state='active')
                self.lab_ck['DSS Assist'].config(state='active')

        if field == 'AFK Combat Assist':
            if self.checkboxvar['AFK Combat Assist'].get() == 1:
                self.ed_ap.set_afk_combat_assist(True)
                self.log_msg("AFK Combat Assist start")
                self.lab_ck['FSD Route Assist'].config(state='disabled')
                self.lab_ck['Supercruise Assist'].config(state='disabled')
                self.lab_ck['Waypoint Assist'].config(state='disabled')
                self.lab_ck['Robigo Assist'].config(state='disabled')
                self.lab_ck['DSS Assist'].config(state='disabled')

            elif self.checkboxvar['AFK Combat Assist'].get() == 0:
                self.ed_ap.set_afk_combat_assist(False)
                self.log_msg("AFK Combat Assist stop")
                self.lab_ck['FSD Route Assist'].config(state='active')
                self.lab_ck['Supercruise Assist'].config(state='active')
                self.lab_ck['Waypoint Assist'].config(state='active')
                self.lab_ck['Robigo Assist'].config(state='active')
                self.lab_ck['DSS Assist'].config(state='active')

        if field == 'DSS Assist':
            if self.checkboxvar['DSS Assist'].get() == 1:
                self.lab_ck['FSD Route Assist'].config(state='disabled')
                self.lab_ck['AFK Combat Assist'].config(state='disabled')
                self.lab_ck['Supercruise Assist'].config(state='disabled')
                self.lab_ck['Waypoint Assist'].config(state='disabled')
                self.lab_ck['Robigo Assist'].config(state='disabled')
                self.start_dss()

            elif self.checkboxvar['DSS Assist'].get() == 0:
                self.stop_dss()
                self.lab_ck['FSD Route Assist'].config(state='active')
                self.lab_ck['Supercruise Assist'].config(state='active')
                self.lab_ck['AFK Combat Assist'].config(state='active')
                self.lab_ck['Waypoint Assist'].config(state='active')
                self.lab_ck['Robigo Assist'].config(state='active')

        if self.checkboxvar['Enable Randomness'].get():
            self.ed_ap.set_randomness(True)
        else:
            self.ed_ap.set_randomness(False)

        if self.checkboxvar['Activate Elite for each key'].get():
            self.ed_ap.set_activate_elite_eachkey(True)
            self.ed_ap.keys.activate_window = True
        else:
            self.ed_ap.set_activate_elite_eachkey(False)
            self.ed_ap.keys.activate_window = False

        if self.checkboxvar['Automatic logout'].get():
            self.ed_ap.set_automatic_logout(True)
        else:
            self.ed_ap.set_automatic_logout(False)

        if self.checkboxvar['Enable Overlay'].get():
            self.ed_ap.set_overlay(True)
        else:
            self.ed_ap.set_overlay(False)

        if self.checkboxvar['Enable Voice'].get():
            self.ed_ap.set_voice(True)
        else:
            self.ed_ap.set_voice(False)

        if self.checkboxvar['ELW Scanner'].get():
            self.ed_ap.set_fss_scan(True)
        else:
            self.ed_ap.set_fss_scan(False)

        if self.checkboxvar['Enable CV View'].get() == 1:
            self.cv_view = True
            x = self.root.winfo_x() + self.root.winfo_width() + 4
            y = self.root.winfo_y()
            self.ed_ap.set_cv_view(True, x, y)
        else:
            self.cv_view = False
            self.ed_ap.set_cv_view(False)

        self.ed_ap.config['DSSButton'] = self.radiobuttonvar['dss_button'].get()

        if self.radiobuttonvar['debug_mode'].get() == "Error":
            self.ed_ap.set_log_error(True)
        elif self.radiobuttonvar['debug_mode'].get() == "Debug":
            self.ed_ap.set_log_debug(True)
        elif self.radiobuttonvar['debug_mode'].get() == "Info":
            self.ed_ap.set_log_info(True)

        if field == 'Single Waypoint Assist':
            if self.checkboxvar['Single Waypoint Assist'].get() == 1 and self.SWP_A_running == False:
                self.start_single_waypoint_assist()
            elif self.checkboxvar['Single Waypoint Assist'].get() == 0 and self.SWP_A_running == True:
                self.stop_single_waypoint_assist()

        if field == 'Debug Overlay':
            if self.checkboxvar['Debug Overlay'].get():
                self.ed_ap.debug_overlay = True
            else:
                self.ed_ap.debug_overlay = False

        self.ed_ap.config['AFKCombat_AttackAtWill'] = self.checkboxvar['AFKCombat AttackAtWill'].get()

        if field == 'Enable Hotkeys':
            self.ed_ap.config['HotkeysEnable'] = self.checkboxvar['Enable Hotkeys'].get()
            self.setup_hotkeys()

        if field == 'Debug OCR':
            self.ed_ap.debug_ocr = self.checkboxvar['Debug OCR'].get()

        if field == 'Debug Images':
            self.ed_ap.debug_images = self.checkboxvar['Debug Images'].get()

        if field == 'Enable Auto-tune RPY':
            self.ed_ap.config['AutoTuneRPYRates'] = self.checkboxvar['Enable Auto-tune RPY'].get()

    def makeform(self, win: ttk.LabelFrame, f_type: int, fields, r: int = 0, inc: float = 1, r_from: float = 0,
                 rto: float = 1000):
        entries = {}
        win.columnconfigure(1, weight=1)

        for fld in fields:
            if f_type == FORM_TYPE_CHECKBOX:
                self.checkboxvar[fld] = tk.IntVar()
                lab = ttk.Checkbutton(win, text=fld, variable=self.checkboxvar[fld],
                                      command=(lambda field=fld: self.check_cb(field)))
                self.lab_ck[fld] = lab
                lab.grid(row=r, column=0, columnspan=2, padx=2, pady=2, sticky=tk.W)
            else:
                lab = ttk.Label(win, text=fld + ": ")
                if f_type == FORM_TYPE_SPINBOX:
                    ent = ttk.Spinbox(win, width=10, from_=r_from, to=rto, increment=inc, justify=tk.RIGHT)
                else:
                    ent = ttk.Entry(win, width=10, justify=tk.RIGHT)
                ent.bind('<FocusOut>', self.entry_update)
                ent.insert(0, "0")
                lab.grid(row=r, column=0, padx=2, pady=2, sticky=tk.W)
                ent.grid(row=r, column=1, padx=2, pady=2, sticky=tk.E)
                entries[fld] = ent

            lab = ToolTip(lab, msg=self.tooltips[fld], delay=1.0, bg="#808080", fg="#FFFFFF")
            r += 1
        return entries

    def gui_gen(self, win):

        modes_check_fields = ('FSD Route Assist', 'Supercruise Assist', 'Waypoint Assist', 'Robigo Assist', 'AFK Combat Assist', 'DSS Assist')
        autopilot_entry_fields = ('Sun Bright Threshold', 'Nav Align Tries', 'Jump Tries', 'Docking Retries', 'Wait For Autodock')
        buttons_entry_fields = ('Start FSD', 'Start SC', 'Start Robigo', 'Stop All')
        refuel_entry_fields = ('Refuel Threshold', 'Scoop Timeout', 'Fuel Threshold Abort')
        overlay_entry_fields = ('X Offset', 'Y Offset', 'Font Size')
        keys_entry_fields = ('Modifier Key Delay', 'Default Hold Time', 'Repeat Key Delay')

        # notebook pages
        blk_top_buttons = ttk.Frame(win)
        blk_top_buttons.grid(row=0, column=0, padx=10, pady=5, sticky="EW")
        blk_top_buttons.columnconfigure(0)
        blk_top_buttons.columnconfigure(1, weight=1)

        btn_load = ttk.Button(blk_top_buttons, text='Load All Settings', command=self.load_settings)
        btn_load.grid(row=0, column=0, padx=5, pady=5, sticky="W")
        btn_save = ttk.Button(blk_top_buttons, text='Save All Settings', command=self.save_settings, style="Accent.TButton")
        btn_save.grid(row=0, column=1, padx=2, pady=5, sticky="W")
        ttk.Button(blk_top_buttons, text="Online HELP", command=self.open_help, style="Accent.TButton").grid(row=0, column=2, padx=5, pady=10, sticky=tk.E)

        self._nb = ttk.Notebook(win)
        self._nb.grid(row=1, padx=10, pady=5, sticky="NSEW")

        page0 = ttk.Frame(self._nb)
        page0.grid_columnconfigure(0, weight=1)
        page0.grid_rowconfigure(0, weight=0)
        page0.grid_rowconfigure(1, weight=0)
        page0.grid_rowconfigure(2, weight=1)  # Log row
        self._nb.add(page0, text="Main")  # main page
        if os.environ.get("AFC2_SUB_MODES") == "1":
            self.sub_modes = ttk.Frame(self._nb)
            self._nb.add(self.sub_modes, text="Sub Mode")

        page1 = ttk.Frame(self._nb)
        page1.grid_columnconfigure(0, weight=1)
        self._nb.add(page1, text="Settings")  # options page

        page2 = ttk.Frame(self._nb)
        page2.grid_columnconfigure([0, 1], weight=1)
        self._nb.add(page2, text="Debug/Test")  # debug/test page

        # === Calibration Tab ===
        page_calibration = ttk.Frame(self._nb)
        page_calibration.grid_columnconfigure(0, weight=1)
        self._nb.add(page_calibration, text="Calibration")
        # self.create_calibration_tab(page_calibration)
        self.calibration = Calibration(self.ed_ap, self.callback)
        self.calibration.create_calibration_tab(page_calibration)
        # self.calibration_tab.frame.pack(fill="both", expand=True)

        # === Waypoint Editor Tab ===
        page_waypoint_editor = ttk.Frame(self._nb)
        page_waypoint_editor.grid_columnconfigure(0, weight=1)
        self._nb.add(page_waypoint_editor, text="Waypoints")
        self.waypoint_editor_tab = WaypointEditorTab(page_waypoint_editor, self.ed_ap.waypoint)
        self.waypoint_editor_tab.frame.pack(fill="both", expand=True)

        # === Colonization Editor Tab ===
        tab_colonize_editor = ttk.Frame(self._nb)
        tab_colonize_editor.grid_columnconfigure(0, weight=1)
        self._nb.add(tab_colonize_editor, text="Colonization")
        self.colonize_tab = ColonizeEditorTab(self.ed_ap, self.callback)
        self.colonize_tab.create_waypoints_tab(tab_colonize_editor)
        self.colonize_tab.frame.pack(fill="both", expand=True)

        # === TCE Integration ===
        page_tce_integration = ttk.Frame(self._nb)
        page_tce_integration.grid_columnconfigure(0, weight=1)
        self._nb.add(page_tce_integration, text="TCE")
        tce_integration_tab = self.ed_ap.tce_integration.create_gui_tab(self, page_tce_integration)

        # === MAIN TAB ===
        # main options block
        blk_main = ttk.Frame(page0)
        blk_main.grid(row=0, column=0, padx=10, pady=5, sticky="NSEW")
        blk_main.columnconfigure([0, 1], weight=1, minsize=100, uniform="group1")

        # ap mode checkboxes block
        blk_modes = ttk.LabelFrame(blk_main, text="MODE", padding=(10, 5))
        blk_modes.grid(row=0, column=0, padx=2, pady=2, sticky="NSEW")
        self.makeform(blk_modes, FORM_TYPE_CHECKBOX, modes_check_fields)

        # ship values block
        blk_ship = ttk.LabelFrame(blk_main, text="SHIP", padding=(10, 5))
        blk_ship.grid(row=0, column=1, padx=2, pady=2, sticky="NSEW")

        lbl_sun_pitch_up = ttk.Label(blk_ship, text='SunPitchUp +/- Time:')
        lbl_sun_pitch_up.grid(row=1, column=0, pady=3, sticky=tk.W)
        spn_sun_pitch_up = ttk.Spinbox(blk_ship, width=10, from_=-100, to=100, increment=0.5, justify=tk.RIGHT)
        spn_sun_pitch_up.grid(row=1, column=1, padx=2, pady=2, sticky=tk.E)
        spn_sun_pitch_up.bind('<FocusOut>', self.entry_update)
        self.entries['ship'] = {}
        self.entries['ship']['SunPitchUp+Time'] = spn_sun_pitch_up

        lbl_calibrate_note = ttk.Label(blk_ship, text="Ship RPY Tuning:\n1. Enable Auto-tune.\n"
                                                      "2. Fly until until response is correct.\n"
                                                      "3. Use Align to Target button to fine tune.\n"
                                                      "4a. Use Throttle dropdown to select and...\n"
                                                      "4b. Edit Curve if necessary and save changes.\n"
                                                      "5. Disable Auto-tune.")
        lbl_calibrate_note.grid(row=2, columnspan=2, pady=5, sticky=tk.W)

        self.checkboxvar['Enable Auto-tune RPY'] = tk.BooleanVar()
        self.checkboxvar['Enable Auto-tune RPY'].set(bool(self.ed_ap.config['AutoTuneRPYRates']))
        cb_auto_tune_rpy = ttk.Checkbutton(blk_ship, text='Enable Auto-tune RPY',
                                           variable=self.checkboxvar['Enable Auto-tune RPY'],
                                           command=(lambda field='Enable Auto-tune RPY': self.check_cb(field)))
        cb_auto_tune_rpy.grid(row=3, column=0, padx=2, pady=2, sticky=tk.W)

        btn_speed_0 = ttk.Button(blk_ship, text='0% Throttle', command=self.ship_throttle_0)
        btn_speed_0.grid(row=4, column=0, padx=2, pady=12, columnspan=1, sticky="NSEW")
        btn_speed_50 = ttk.Button(blk_ship, text='50% Throttle', command=self.ship_throttle_50)
        btn_speed_50.grid(row=4, column=1, padx=2, pady=12, columnspan=1, sticky="NSEW")
        btn_speed_100 = ttk.Button(blk_ship, text='100% Throttle', command=self.ship_throttle_100)
        btn_speed_100.grid(row=5, column=0, padx=2, pady=2, columnspan=1, sticky="NSEW")

        btn_align_target = ttk.Button(blk_ship, text='Align to Target', command=self.tuning_align_target)
        btn_align_target.grid(row=6, column=0, padx=2, pady=2, columnspan=2, sticky="NSEW")

        ttk.Label(blk_ship, text="Throttle:").grid(row=7, column=0, padx=5, pady=5, sticky=tk.W)

        self.throttle_var = tk.StringVar()
        self.throttle_combo = ttk.Combobox(blk_ship, textvariable=self.throttle_var, values=self.throttle_keys)
        self.throttle_combo.grid(row=7, column=1, padx=5, pady=5, sticky="EW")
        self.throttle_combo.bind("<<ComboboxSelected>>", self.on_throttle_select)


        # btn_tst_roll = ttk.Button(blk_ship, text='4. Gather Roll Rates', command=self.ship_tst_roll)
        # btn_tst_roll.grid(row=10, column=0, padx=2, pady=2, columnspan=1, sticky="NSEW")
        btn_roll_edit = ttk.Button(blk_ship, text='Edit Roll Curve', command=self.edit_roll_curve)
        btn_roll_edit.grid(row=10, column=0, padx=2, pady=2, columnspan=2, sticky="NSEW")

        # lbl_calibrate_note2 = ttk.Label(blk_ship, text="Tune Pitch & Yaw:\n1. Set speed above.\n"
        #                                                "2. Target remote System.\n"
        #                                                "3. Maneuver target to center of screen (and compass).")
        # lbl_calibrate_note2.grid(row=11, columnspan=2, pady=5, sticky=tk.W)
        # btn_tst_pitch = ttk.Button(blk_ship, text='4. Gather Pitch Rates', command=self.ship_tst_pitch)
        # btn_tst_pitch.grid(row=12, column=0, padx=2, pady=2, columnspan=1, sticky="NSEW")
        btn_pit_edit = ttk.Button(blk_ship, text='Edit Pitch Curve', command=self.edit_pit_curve)
        btn_pit_edit.grid(row=12, column=0, padx=2, pady=2, columnspan=2, sticky="NSEW")
        # btn_tst_yaw = ttk.Button(blk_ship, text='6. Gather Yaw Rates', command=self.ship_tst_yaw)
        # btn_tst_yaw.grid(row=13, column=0, padx=5, pady=2, columnspan=1, sticky="NSEW")
        btn_yaw_edit = ttk.Button(blk_ship, text='Edit Yaw Curve', command=self.edit_yaw_curve)
        btn_yaw_edit.grid(row=13, column=0, padx=2, pady=2, columnspan=2, sticky="NSEW")

        # log window
        log = ttk.LabelFrame(page0, text="LOG", padding=(10, 5))
        log.grid(row=2, column=0, padx=10, pady=5, sticky="NSEW")
        log.grid_columnconfigure(0, weight=1)
        log.grid_rowconfigure(0, weight=1)
        y_scrollbar = ttk.Scrollbar(log)
        y_scrollbar.grid(row=0, column=1, sticky="NSE")
        x_scrollbar = ttk.Scrollbar(log, orient="horizontal")
        x_scrollbar.grid(row=1, column=0, sticky="EW")
        mylist = tk.Listbox(log, width=100, yscrollcommand=y_scrollbar.set, xscrollcommand=x_scrollbar.set)
        mylist._afc_flight_log=True
        mylist.grid(row=0, column=0, sticky="NSEW")
        y_scrollbar.config(command=mylist.yview)
        x_scrollbar.config(command=mylist.xview)

        # === SETTINGS TAB ===
        # settings block
        blk_settings = ttk.Frame(page1)
        blk_settings.grid(row=0, column=0, padx=10, pady=5, sticky="EW")
        blk_settings.columnconfigure([0, 1], weight=1, minsize=100, uniform="group1")

        # autopilot settings block
        blk_ap = ttk.LabelFrame(blk_settings, text="AUTOPILOT", padding=(10, 5))
        blk_ap.grid(row=0, column=0, padx=2, pady=2, sticky="NSEW")
        self.entries['autopilot'] = self.makeform(blk_ap, FORM_TYPE_SPINBOX, autopilot_entry_fields)
        self.checkboxvar['Enable Randomness'] = tk.BooleanVar()
        cb_random = ttk.Checkbutton(blk_ap, text='Enable Randomness', variable=self.checkboxvar['Enable Randomness'], command=(lambda field='Enable Randomness': self.check_cb(field)))
        cb_random.grid(row=5, column=0, columnspan=2, sticky=tk.W)
        self.checkboxvar['Automatic logout'] = tk.BooleanVar()
        cb_logout = ttk.Checkbutton(blk_ap, text='Automatic logout', variable=self.checkboxvar['Automatic logout'], command=(lambda field='Automatic logout': self.check_cb(field)))
        cb_logout.grid(row=6, column=0, columnspan=2, sticky=tk.W)

        # buttons settings block
        blk_buttons = ttk.LabelFrame(blk_settings, text="BUTTONS", padding=(10, 5))
        blk_buttons.grid(row=0, column=1, padx=2, pady=2, sticky="NSEW")
        blk_dss = ttk.Frame(blk_buttons)
        blk_dss.grid(row=0, column=0, columnspan=2, padx=0, pady=0, sticky="NSEW")
        lb_dss = ttk.Label(blk_dss, text="D-Scanner (Honk) Button: ")
        lb_dss.grid(row=0, column=0, sticky=tk.W)
        self.radiobuttonvar['dss_button'] = tk.StringVar()
        rb_dss_primary = ttk.Radiobutton(blk_dss, text="Primary", variable=self.radiobuttonvar['dss_button'], value="Primary", command=(lambda field='dss_button': self.check_cb(field)))
        rb_dss_primary.grid(row=0, column=1, sticky=tk.W)
        rb_dss_secondary = ttk.Radiobutton(blk_dss, text="Secondary", variable=self.radiobuttonvar['dss_button'], value="Secondary", command=(lambda field='dss_button': self.check_cb(field)))
        rb_dss_secondary.grid(row=1, column=1, sticky=tk.W)
        self.checkboxvar['Enable Hotkeys'] = tk.BooleanVar()
        cb_enable = ttk.Checkbutton(blk_buttons, text='Enable Hotkeys (toggle after hotkey change)', variable=self.checkboxvar['Enable Hotkeys'], command=(lambda field='Enable Hotkeys': self.check_cb(field)))
        cb_enable.grid(row=2, column=0, columnspan=2, sticky=tk.W)
        self.entries['buttons'] = self.makeform(blk_buttons, FORM_TYPE_ENTRY, buttons_entry_fields, 3)

        # refuel settings block
        blk_fuel = ttk.LabelFrame(blk_settings, text="FUEL", padding=(10, 5))
        blk_fuel.grid(row=1, column=0, padx=2, pady=2, sticky="NSEW")
        self.entries['refuel'] = self.makeform(blk_fuel, FORM_TYPE_SPINBOX, refuel_entry_fields)

        # overlay settings block
        blk_overlay = ttk.LabelFrame(blk_settings, text="OVERLAY", padding=(10, 5))
        blk_overlay.grid(row=1, column=1, padx=2, pady=2, sticky="NSEW")
        self.checkboxvar['Enable Overlay'] = tk.BooleanVar()
        cb_enable = ttk.Checkbutton(blk_overlay, text='Enable', variable=self.checkboxvar['Enable Overlay'], command=(lambda field='Enable Overlay': self.check_cb(field)))
        cb_enable.grid(row=0, column=0, columnspan=2, sticky=tk.W)
        self.entries['overlay'] = self.makeform(blk_overlay, FORM_TYPE_SPINBOX, overlay_entry_fields, 1, 1.0, 0.0, 3000.0)

        # Keys settings block
        blk_keys = ttk.LabelFrame(blk_settings, text="KEYS", padding=(10, 5))
        blk_keys.grid(row=2, column=0, padx=2, pady=2, sticky="NSEW")
        self.checkboxvar['Activate Elite for each key'] = tk.BooleanVar()
        cb_activate_elite = ttk.Checkbutton(blk_keys, text='Activate Elite for each key', variable=self.checkboxvar['Activate Elite for each key'], command=(lambda field='Activate Elite for each key': self.check_cb(field)))
        cb_activate_elite.grid(row=0, column=0, columnspan=2, sticky=tk.W)
        self.entries['keys'] = self.makeform(blk_keys, FORM_TYPE_SPINBOX, keys_entry_fields, 1, 0.01)

        # voice settings block
        blk_voice = ttk.LabelFrame(blk_settings, text="VOICE", padding=(10, 5))
        blk_voice.grid(row=3, column=0, padx=2, pady=2, sticky="NSEW")
        self.checkboxvar['Enable Voice'] = tk.BooleanVar()
        cb_enable = ttk.Checkbutton(blk_voice, text='Enable', variable=self.checkboxvar['Enable Voice'], command=(lambda field='Enable Voice': self.check_cb(field)))
        cb_enable.grid(row=0, column=0, columnspan=2, sticky=tk.W)

        # ELW Scanner settings block
        blk_voice = ttk.LabelFrame(blk_settings, text="ELW SCANNER", padding=(10, 5))
        blk_voice.grid(row=3, column=1, padx=2, pady=2, sticky="NSEW")
        self.checkboxvar['ELW Scanner'] = tk.BooleanVar()
        cb_enable = ttk.Checkbutton(blk_voice, text='Enable', variable=self.checkboxvar['ELW Scanner'], command=(lambda field='ELW Scanner': self.check_cb(field)))
        cb_enable.grid(row=0, column=0, columnspan=2, sticky=tk.W)

        # AFK Combat settings block
        blk_afk_combat = ttk.LabelFrame(blk_settings, text="AFK Combat", padding=(10, 5))
        blk_afk_combat.grid(row=4, column=0, padx=2, pady=2, sticky="NSEW")
        self.checkboxvar['AFKCombat AttackAtWill'] = tk.BooleanVar()
        cb_enable = ttk.Checkbutton(blk_afk_combat, text='Command SLF to Attack At Will', variable=self.checkboxvar['AFKCombat AttackAtWill'], command=(lambda field='AFKCombat AttackAtWill': self.check_cb(field)))
        cb_enable.grid(row=0, column=0, columnspan=2, sticky=tk.W)

        # ==== DEBUG/TEST TAB ====
        # File Actions
        blk_file_actions = ttk.LabelFrame(page2, text="File Actions", padding=(10, 5))
        blk_file_actions.grid(row=0, column=0, padx=10, pady=5, sticky="NSEW")
        self.checkboxvar['Enable CV View'] = tk.IntVar()
        self.checkboxvar['Enable CV View'].set(int(self.ed_ap.config['Enable_CV_View']))
        cb_enable_cv_view = ttk.Checkbutton(blk_file_actions, text='Enable CV View', variable=self.checkboxvar['Enable CV View'], command=(lambda field='Enable CV View': self.check_cb(field)))
        cb_enable_cv_view.grid(row=2, column=0, padx=2, pady=2, sticky=tk.W)
        btn_restart = ttk.Button(blk_file_actions, text="Restart", command=self.restart_program)
        btn_restart.grid(row=3, column=0, padx=2, pady=2, sticky=tk.W)
        btn_exit = ttk.Button(blk_file_actions, text="Exit", command=self.close_window)
        btn_exit.grid(row=4, column=0, padx=2, pady=2, sticky=tk.W)
        ttk.Button(blk_file_actions, text="Live Vision", command=self.live_vision.open).grid(row=5, column=0, padx=2, pady=2, sticky=tk.W)
        ttk.Button(blk_file_actions, text="FSD Control", command=self.live_vision.open_control).grid(row=6, column=0, padx=2, pady=2, sticky=tk.W)




        ttk.Button(blk_file_actions,text='Lighthouse Monitor',command=lambda:self.lighthouse_monitor.open()).grid(row=7,column=0,padx=2,pady=2,sticky=tk.W)

        # Help Actions
        blk_help_actions = ttk.LabelFrame(page2, text="Help Actions", padding=(10, 5))
        blk_help_actions.grid(row=0, column=1, padx=10, pady=5, sticky="NSEW")
        btn_check_updates = ttk.Button(blk_help_actions, text="Check for Updates", command=self.check_updates)
        btn_check_updates.grid(row=0, column=0, padx=2, pady=2, sticky=tk.W)
        btn_view_changelog = ttk.Button(blk_help_actions, text="View Changelog", command=self.open_changelog)
        btn_view_changelog.grid(row=1, column=0, padx=2, pady=2, sticky=tk.W)
        btn_join_discord = ttk.Button(blk_help_actions, text="Join Discord", command=self.open_discord)
        btn_join_discord.grid(row=2, column=0, padx=2, pady=2, sticky=tk.W)
        btn_about = ttk.Button(blk_help_actions, text="About", command=self.about)
        btn_about.grid(row=3, column=0, padx=2, pady=2, sticky=tk.W)

        # # debug block
        # blk_debug = ttk.Frame(page2)
        # blk_debug.grid(row=1, column=0, padx=10, pady=5, sticky=(tk.E, tk.W))
        # blk_debug.columnconfigure([0, 1], weight=1, minsize=100, uniform="group2")

        # Debug Settings frame
        blk_debug_settings = ttk.LabelFrame(page2, text="Debug Settings", padding=(10, 5))
        blk_debug_settings.grid(row=1, column=0, padx=10, pady=5, sticky="NSEW")
        self.radiobuttonvar['debug_mode'] = tk.StringVar()
        rb_debug_debug = ttk.Radiobutton(blk_debug_settings, text="Debug + Info + Errors", variable=self.radiobuttonvar['debug_mode'], value="Debug", command=(lambda field='debug_mode': self.check_cb(field)))
        rb_debug_debug.grid(row=0, column=1, columnspan=2, sticky=tk.W)
        rb_debug_info = ttk.Radiobutton(blk_debug_settings, text="Info + Errors", variable=self.radiobuttonvar['debug_mode'], value="Info", command=(lambda field='debug_mode': self.check_cb(field)))
        rb_debug_info.grid(row=1, column=1, columnspan=2, sticky=tk.W)
        rb_debug_error = ttk.Radiobutton(blk_debug_settings, text="Errors only (default)", variable=self.radiobuttonvar['debug_mode'], value="Error", command=(lambda field='debug_mode': self.check_cb(field)))
        rb_debug_error.grid(row=2, column=1, columnspan=2, sticky=tk.W)
        btn_open_logfile = ttk.Button(blk_debug_settings, text='Open Log File', command=self.open_logfile)
        btn_open_logfile.grid(row=3, column=0, padx=2, pady=2, columnspan=2, sticky="NSEW")

        # Single Waypoint Assist frame
        blk_single_waypoint_asst = ttk.LabelFrame(page2, text="Single Waypoint Assist", padding=(10, 5))
        blk_single_waypoint_asst.grid(row=1, column=1, padx=10, pady=5, sticky="NSEW")
        blk_single_waypoint_asst.columnconfigure(0, weight=1, minsize=10)
        blk_single_waypoint_asst.columnconfigure(1, weight=3, minsize=10)

        lbl_system = ttk.Label(blk_single_waypoint_asst, text='System:')
        lbl_system.grid(row=0, column=0, padx=2, pady=2, columnspan=1, sticky="NSEW")
        txt_system = ttk.Entry(blk_single_waypoint_asst, textvariable=self.single_waypoint_system)
        txt_system.grid(row=0, column=1, padx=2, pady=2, columnspan=1, sticky="NSEW")
        lbl_station = ttk.Label(blk_single_waypoint_asst, text='Station:')
        lbl_station.grid(row=1, column=0, padx=2, pady=2, columnspan=1, sticky="NSEW")
        txt_station = ttk.Entry(blk_single_waypoint_asst, textvariable=self.single_waypoint_station)
        txt_station.grid(row=1, column=1, padx=2, pady=2, columnspan=1, sticky="NSEW")
        self.checkboxvar['Single Waypoint Assist'] = tk.BooleanVar()
        cb_single_waypoint = ttk.Checkbutton(blk_single_waypoint_asst, text='Single Waypoint Assist', variable=self.checkboxvar['Single Waypoint Assist'], command=(lambda field='Single Waypoint Assist': self.check_cb(field)))
        cb_single_waypoint.grid(row=2, column=0, padx=2, pady=2, columnspan=2, sticky="NSEW")

        blk_debug_buttons = ttk.Frame(page2)
        blk_debug_buttons.grid(row=2, column=0, columnspan=2, padx=10, pady=5, sticky="NSEW")
        blk_debug_buttons.columnconfigure([0, 1], weight=1, minsize=100)

        self.checkboxvar['Debug Overlay'] = tk.BooleanVar()
        cb_debug_overlay = ttk.Checkbutton(blk_debug_buttons, text='Debug Overlay', variable=self.checkboxvar['Debug Overlay'], command=(lambda field='Debug Overlay': self.check_cb(field)))
        cb_debug_overlay.grid(row=6, column=0, padx=2, pady=2, columnspan=2, sticky="NSEW")
        tip = ToolTip(cb_debug_overlay, msg=self.tooltips['Debug Overlay'], delay=1.0, bg="#808080", fg="#FFFFFF")

        self.checkboxvar['Debug OCR'] = tk.BooleanVar()
        cb_debug_ocr = ttk.Checkbutton(blk_debug_buttons, text="Debug OCR - Writes OCR output to 'ocr-output' folder", variable=self.checkboxvar['Debug OCR'], command=(lambda field='Debug OCR': self.check_cb(field)))
        cb_debug_ocr.grid(row=7, column=0, padx=2, pady=2, columnspan=2, sticky="NSEW")
        tip = ToolTip(cb_debug_ocr, msg=self.tooltips['Debug OCR'], delay=1.0, bg="#808080", fg="#FFFFFF")

        self.checkboxvar['Debug Images'] = tk.BooleanVar()
        cb_debug_images = ttk.Checkbutton(blk_debug_buttons, text="Debug Images - Writes debug images to 'debug-output' folder", variable=self.checkboxvar['Debug Images'], command=(lambda field='Debug Images': self.check_cb(field)))
        cb_debug_images.grid(row=8, column=0, padx=2, pady=2, columnspan=2, sticky="NSEW")
        tip = ToolTip(cb_debug_images, msg=self.tooltips['Debug Images'], delay=1.0, bg="#808080", fg="#FFFFFF")

        # === Status Bar ===
        statusbar = ttk.Frame(win)
        statusbar.grid(row=4, column=0, sticky='ew')
        self.status = ttk.Label(win, text="Status: ", relief=tk.SUNKEN, anchor=tk.W, justify=tk.LEFT, width=29)
        self.jumpcount = ttk.Label(statusbar, text="<info> ", relief=tk.SUNKEN, anchor=tk.W, justify=tk.LEFT, width=65)
        self.status.pack(in_=statusbar, side=tk.TOP, fill=tk.X)
        self.jumpcount.pack(in_=statusbar, side=tk.TOP, fill=tk.X)
        self.eta_status=ttk.Label(statusbar,text="ETA: --:--:--",anchor=tk.W,width=65)
        self.eta_status.pack(fill=tk.X)
        from EDAPLearningTab import LearningTab
        self.afc_learning_tab=LearningTab(self,statusbar)

        from EDAPUpdater import add_tab
        add_tab(self, EDAP_VERSION.split()[1])
        return mylist

    def restart_program(self, remote_restart=False):
        if os.environ.get("AFC_ALPHA_MANAGED") == "1":
            if remote_restart:
                self.remote.mirror.restart_pending=False
                self.remote.mirror.last_error='Alpha: close the flight computer and restart through the supervisor'
            else:messagebox.showwarning('Restart','Alpha: close the flight computer and restart through the supervisor.')
            return
        from EDAPCapture import idle
        if not idle(self.ed_ap) or self.web_update_status()['busy']:
            if remote_restart:
                self.remote.mirror.restart_pending=False
                self.remote.mirror.last_error='Restart refused: assist or update running'
            else:messagebox.showwarning('Restart','Stop all assists and wait for updates first.')
            return
        import subprocess
        from pathlib import Path
        runner=Path(__file__).resolve().parent/'EDAPRestart.py'
        try:
            subprocess.Popen([sys.executable,str(runner),str(os.getpid()),'web' if remote_restart else 'desktop'],
                cwd=str(runner.parent),creationflags=getattr(subprocess,'CREATE_NEW_PROCESS_GROUP',0))
        except Exception as exc:
            if remote_restart:
                self.remote.mirror.restart_pending=False
                self.remote.mirror.last_error=str(exc)
            else:messagebox.showerror('Restart',str(exc))
            return
        self.stop_all_assists()
        self.close_window()


def apply_theme_to_titlebar(root):
    version = sys.getwindowsversion()

    if version.major == 10 and version.build >= 22000:
        # Set the title bar color to the background color on Windows 11 for better appearance
        pywinstyles.change_header_color(root, "#1c1c1c" if sv_ttk.get_theme() == "dark" else "#fafafa")
    elif version.major == 10:
        pywinstyles.apply_style(root, "dark" if sv_ttk.get_theme() == "dark" else "normal")

        # A hacky way to update the title bar's color on Windows 10 (it doesn't update instantly like on Windows 11)
        root.wm_attributes("-alpha", 0.99)
        root.wm_attributes("-alpha", 1)


def main():
    #   handle = win32gui.FindWindow(0, "Elite - Dangerous (CLIENT)")
    #   if handle != None:
    #       win32gui.SetForegroundWindow(handle)  # put the window in foreground

    if sys.platform=='win32':
        try:
            import ctypes
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID('EDAPGui.AFC.FlightControl')
        except Exception: pass
    root = tk.Tk()
    if "--afc-web-restart" in sys.argv or os.environ.get("AFC2_SLOT") or os.environ.get('AFC2_STANDBY')=='1':root.withdraw()
    if os.environ.get("AFC2_SLOT"):
        from AFC2UiBridge import install_window_labels
        install_window_labels(os.environ["AFC2_SLOT"],root)
    if sys.platform=='win32':
        try: root.iconbitmap(default=str(Path(__file__).resolve().parent/'AFC-Desktop-0.1.0.ico'))
        except tk.TclError: pass
    app = APGui(root)

    sv_ttk.set_theme("dark")

    # Remove focus outline from tabs by setting focuscolor to the background color
    style = ttk.Style()
    bg_color = "#1c1c1c" if sv_ttk.get_theme() == "dark" else "#fafafa"
    style.configure("TNotebook.Tab", focuscolor=bg_color)
    app.main_viewport.fit_to_workarea(initial=True)
    if "--afc-web-restart" in sys.argv:
        # Keep Elite foreground; restore via the tray if available.
        if not app.tray.hide():
            root.deiconify()
            root.iconify()

    # if sys.platform == "win32":
    #     apply_theme_to_titlebar(root)

    root.mainloop()


if __name__ == "__main__":
    main()
