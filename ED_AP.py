from __future__ import annotations

import math
import traceback
from math import atan, degrees, tan, radians, sqrt
import random
from string import Formatter
from tkinter import messagebox
from typing import TypedDict

import cv2

from EDAPColonizeEditor import read_json_file, write_json_file
from EDFSS import EDFSS
from EDPlayerSettings import EDPlayerSettings
from MachineLearning import MachLearn, ModelType
from simple_localization import LocalizationManager

from EDAP_EDMesg_Server import EDMesgServer
from EDGalaxyMap import EDGalaxyMap
from EDGraphicsSettings import EDGraphicsSettings
from EDShipControl import EDShipControl, CompassOffset, TargetOffset, CompassTargetOffset
from EDAPAFC import AFC, ring_widget, trusted, activation_geometry
from EDAPStarRecovery import StarDrop
from EDAPRefuel import ScoopProgress, fuel_full
from EDAPCapture import CaptureUnavailable,UnsafeRecovery
from EDAPEarlyFSD import EarlyFSD, RecoverableChargeError, overlay_contaminated, compass_point_geometry
from time import monotonic
from EDStationServicesInShip import EDStationServicesInShip
from EDSystemMap import EDSystemMap
from EDlogger import logging
import Image_Templates
import Screen
import Screen_Regions
from EDWayPoint import *
from EDJournal import *
from EDKeys import *
from EDafk_combat import AFK_Combat
from EDInternalStatusPanel import EDInternalStatusPanel
from NavRouteParser import NavRouteParser
from OCR import OCR
from EDNavigationPanel import EDNavigationPanel
from Overlay import *
from StatusParser import StatusParser
from Voice import *
from Robigo import *
from TCE_Integration import TceIntegration

"""
File:EDAP.py    EDAutopilot

Description:

Note:
Ideas taken from: https://github.com/skai2/EDAutopilot

Author: sumzer0@yahoo.com
"""


# Exception class used to unroll the call tree to to stop execution
class EDAP_Interrupt(Exception):
    pass


class ScTargetAlignReturn(Enum):
    Lost = 1
    Found = 2
    Disengage = 3


class FSDAssistReturn(Enum):
    Failed = 0  # Failed to reach system
    Partial = 1  # Reached final system, but there is a local destination
    Complete = 2  # Reached final system and there is no local destination
    Handover = 3


class EDAutopilot:

    def __init__(self, cb, do_thread=True):
        self.live_vision = None  # Optional read-only diagnostic viewer
        self.afc = AFC(self)
        self.afc.early = EarlyFSD(self.afc)
        self.config = {}
        self.ship_configs = {
            "Ship_Configs": {},  # Dictionary of ship types with additional settings
        }
        self._sc_sco_active_loop_thread = None
        self._sc_sco_active_loop_enable = False
        self.sc_sco_is_active = 0
        self._sc_sco_active_on_ls = 0
        self._single_waypoint_station = None
        self._single_waypoint_system = None
        self._prev_star_system = None
        self.honk_thread = None
        self.speed_demand = None  # 'Speed0', 'Speed50', 'Speed100', 'SCSpeed0', 'SCSpeed50' or 'SCSpeed100'
        self._tce_integration = None
        self._ocr = None
        self._fss_screen = None
        self._mach_learn = None
        self._sc_disengage_active = False  # Is SC Disengage active
        self.afc_route_busy = False
        self.afc_route_thread = None
        self.alpha_handover_request=None;self.alpha_resume=None;self.alpha_retire=False;self.alpha_mission_id=None
        self.ship_tst_roll_enabled = False
        self.ship_tst_pitch_enabled = False
        self.ship_tst_yaw_enabled = False

        # Load AP.json config
        self.load_config()

        # Load selected language
        self.locale = LocalizationManager('locales', self.config['Language'])

        # config the voice interface
        self.vce = Voice()
        self.vce.v_enabled = self.config['VoiceEnable']
        self.vce.set_voice_id(self.config['VoiceID'])
        if os.environ.get('AFC2_STANDBY')!='1':self.vce.say("Welcome to Autopilot")

        # set log level based on config input, defaulting to warning
        logger.setLevel(logging.WARNING)
        if self.config['LogINFO']:
            logger.setLevel(logging.INFO)
        if self.config['LogDEBUG']:
            logger.setLevel(logging.DEBUG)

        # initialize all to false
        self.fsd_assist_enabled = False
        self.sc_assist_enabled = False
        self.afk_combat_assist_enabled = False
        self.waypoint_assist_enabled = False
        self.robigo_assist_enabled = False
        self.dss_assist_enabled = False
        self.single_waypoint_enabled = False

        # Create instance of each of the needed Classes
        self.scr = Screen.Screen(cb)
        self.scr.scaleX = self.config['ScreenScale']
        self.scr.scaleY = self.config['ScreenScale']

        self.gfx_settings = EDGraphicsSettings()
        from EDAPOptics import OpticsMonitor
        self.optics = OpticsMonitor(self.gfx_settings.settings_filepath)
        self.optics.snapshot(self.scr.screen_width, self.scr.screen_height)
        # Aspect ratio greater than 1920/1080 (1.7777) seems to be the magic cutoff. At > 1920/1080 (1.7777), the FOV
        # appears to be the top of the screen. Looks like FDev made the FOV for 1920x1080 resolution height.
        if self.scr.aspect_ratio >= 1.7777:
            self.ver_fov = round(float(self.gfx_settings.fov), 4)
            logger.debug(f'Vertical FOV: {self.ver_fov} deg (-{self.ver_fov / 2} to {self.ver_fov / 2} deg).')
            self.hor_fov = round(self.ver_fov * self.scr.aspect_ratio, 4)
            logger.debug(f'Horizontal FOV: {self.hor_fov} deg (-{self.hor_fov / 2} to {self.hor_fov / 2} deg).')
        else:
            self.ver_fov = round(float(self.gfx_settings.fov) * (1.7777 / self.scr.aspect_ratio), 4)
            logger.debug(f'Vertical FOV: {self.ver_fov} deg (-{self.ver_fov / 2} to {self.ver_fov / 2}).')
            self.hor_fov = round(self.ver_fov * self.scr.aspect_ratio, 4)
            logger.debug(f'Horizontal FOV: {self.hor_fov} deg (-{self.hor_fov / 2} to {self.hor_fov / 2}).')

        self.player_settings = EDPlayerSettings(cb)

        self.templ = Image_Templates.Image_Templates(self.scr.scaleX, self.scr.scaleY)
        self.scrReg = Screen_Regions.Screen_Regions(self.scr, self.templ)
        self.jn = EDJournal(cb)
        self.keys = EDKeys(cb)
        from EDAPCapture import idle as capture_idle
        self.scr.capture_active = lambda: not capture_idle(self)
        self.keys.capture_source = self.scr.capture_source
        self.keys.calibration_active=lambda:self.afc.calibration.busy
        self.keys.manual_active=lambda:self.afc.lighthouse_test.busy
        self.scr.capture_source.recovery_allowed = lambda: getattr(self,'fsd_assist_enabled',False) and threading.current_thread() is getattr(self,'afc_route_thread',None)
        self.scr.capture_source.on_recovery = self.keys.release_all_keys
        logger.info('AFC capture configured: %s; status=%s',self.scr.capture_source.method,self.scr.capture_source.status())
        self.afk_combat = AFK_Combat(self, self.keys, self.jn, self.vce)
        self.waypoint = EDWayPoint(self, cb, self.jn.ship_state()['odyssey'])
        self.robigo = Robigo(self)
        self.status = StatusParser()
        self.nav_route = NavRouteParser()
        self.ship_control = EDShipControl(self, self.scr, self.keys, cb)
        self.internal_panel = EDInternalStatusPanel(self, self.scr, self.keys, cb)
        self.galaxy_map = EDGalaxyMap(self, self.scr, self.keys, cb, self.jn.ship_state()['odyssey'])
        self.system_map = EDSystemMap(self, self.scr, self.keys, cb, self.jn.ship_state()['odyssey'])
        self.stn_svcs_in_ship = EDStationServicesInShip(self, self.scr, self.keys, cb)
        self.nav_panel = EDNavigationPanel(self, self.scr, self.keys, cb)

        self.mesg_server = EDMesgServer(self, cb)
        self.mesg_server.actions_port = self.config['EDMesgActionsPort']
        self.mesg_server.events_port = self.config['EDMesgEventsPort']
        if self.config['EnableEDMesg'] and os.environ.get('AFC_ALPHA_MANAGED')!='1':
            self.mesg_server.start_server()

        # Set defaults for data read from ships config
        self.yawrate = 8.0
        self.rollrate = 80.0
        self.pitchrate = 33.0
        self.sunpitchuptime = 0.0

        self.ap_ckb = cb

        self.load_ship_configs()

        self.jump_cnt = 0
        self._eta = 0
        self._str_eta = ''
        self.total_dist_jumped = 0
        self.total_jumps = 0
        self.refuel_cnt = 0
        self.current_ship_type = None
        self.afc_module_signature = None
        self.current_ship_cfg = None
        self.gui_loaded = False
        self._nav_cor_x = 0.0  # Nav Point correction to pitch
        self._nav_cor_y = 0.0  # Nav Point correction to yaw
        self.target_align_outer_lim = 1.0  # In deg. Anything outside of this range will cause alignment.
        self.target_align_inner_lim = 0.5  # In deg. Will stop alignment when in this range.
        self.debug_show_compass_overlay = False
        self.debug_show_target_overlay = False

        # Overlay vars
        self.ap_state = "Idle"
        self.fss_detected = "nothing found"

        # Initialize the Overlay class
        self.overlay = Overlay("", elite=1)
        self.overlay.overlay_setfont(self.config['OverlayTextFont'], self.config['OverlayTextFontSize'])
        self.overlay.overlay_set_pos(self.config['OverlayTextXOffset'], self.config['OverlayTextYOffset'])
        # must be called after we initialized the objects above
        self.update_overlay()

        self.debug_overlay = False
        self.debug_ocr = False
        self.debug_images = False
        self.auto_tune_rpy = False
        self.debug_image_folder = './debug-output/images'
        if not os.path.exists(self.debug_image_folder):
            os.makedirs(self.debug_image_folder)

        # debug window
        self.cv_view = False
        self.cv_view_x = 10
        self.cv_view_y = 10

        # Load waypoints
        # TODO - Enable this at some point to auto load the previous waypoints on startup
        # self.ap_ckb('load_waypoints', self.config['WaypointFilepath'])

        # start the engine thread
        self.terminate = False  # terminate used by the thread to exit its loop
        self.ap_thread=None
        if do_thread:
            self.ap_thread = kthread.KThread(target=self.engine_loop, name="EDAutopilot")
            self.ap_thread.start()

        # Start thread to delete old log files.
        del_log_files_thread = threading.Thread(target=delete_old_log_files, daemon=True)
        del_log_files_thread.start()

        # Process config[] settings to update classes as necessary
        self.process_config_settings()

    @property
    def tce_integration(self) -> TceIntegration:
        """ Load TCE Integration class when needed. """
        if not self._tce_integration:
            self._tce_integration = TceIntegration(self, self.ap_ckb)
        return self._tce_integration

    @property
    def mach_learn(self) -> MachLearn:
        """ Load Machine Learning class when needed. """
        if not self._mach_learn:
            self._mach_learn = MachLearn(self, self.ap_ckb)
        return self._mach_learn

    @property
    def ocr(self) -> OCR:
        """ Load OCR class when needed. """
        if not self._ocr:
            self._ocr = OCR(self, self.scr)
        return self._ocr

    @property
    def fss_screen(self) -> EDFSS:
        """ Load FSS class when needed. """
        if not self._fss_screen:
            self._fss_screen = EDFSS(self, self.ap_ckb)
        return self._fss_screen

    def update_config(self):
        # Get values from classes
        if self.keys:
            self.config['ActivateEliteEachKey'] = self.keys.activate_window
            self.config['Key_ModDelay'] = self.keys.key_mod_delay
            self.config['Key_DefHoldTime'] = self.keys.key_def_hold_time
            self.config['Key_RepeatDelay'] = self.keys.key_repeat_delay

        if self.waypoint:
            self.config['WaypointFilepath'] = self.waypoint.filename

        # Delete old settings
        self.config.pop('target_align_inertia_pitch_factor', None)
        self.config.pop('target_align_inertia_yaw_factor', None)

        write_json_file(self.config, filepath='./configs/AP.json')

    def load_config(self):
        """ Load AP.Json Config File. """
        # NOTE!!! When adding a new config value below, add the same after read_config() to set
        # a default value or an error will occur reading the new value!
        self.config = {
            "DSSButton": "Primary",  # if anything other than "Primary", it will use the Secondary Fire button for DSS
            "JumpTries": 3,  #
            "NavAlignTries": 3,  #
            "RefuelThreshold": 65,  # if fuel level get below this level, it will attempt refuel
            "FuelThreasholdAbortAP": 10,  # level at which AP will terminate, because we are not scooping well
            "WaitForAutoDockTimer": 240,  # After docking granted, wait this amount of time for us to get docked with autodocking
            "SunBrightThreshold": 125,  # The low level for brightness detection, range 0-255, want to mask out darker items
            "FuelScoopTimeOut": 35,  # seconds without scoop progress (also initial acquisition timeout)
            "DockingRetries": 30,  # number of time to attempt docking
            "HotKey_StartFSD": "home",  # if going to use other keys, need to look at the python keyboard package
            "HotKey_StartSC": "ins",  # to determine other keynames, make sure these keys are not used in ED bindings
            "HotKey_StartRobigo": "pgup",  #
            "HotKey_StopAllAssists": "end",
            "Robigo_Single_Loop": False,  # True means only 1 loop will executed and then terminate the Robigo, will not perform mission processing
            "EnableRandomness": False,  # add some additional random sleep times to avoid AP detection (0-3sec at specific locations)
            "ActivateEliteEachKey": False,  # Activate Elite window before each key or group of keys
            "OverlayTextEnable": False,  # Experimental at this stage
            "OverlayTextYOffset": 400,  # offset down the screen to start place overlay text
            "OverlayTextXOffset": 50,  # offset left the screen to start place overlay text
            "OverlayTextFont": "Eurostyle",
            "OverlayTextFontSize": 14,
            "OverlayGraphicEnable": False,  # not implemented yet
            "DiscordWebhook": False,  # discord not implemented yet
            "DiscordWebhookURL": "",
            "DiscordUserID": "",
            "VoiceEnable": False,
            "VoiceID": 1,  # my Windows only have 3 defined (0-2)
            "ElwScannerEnable": False,
            "LogDEBUG": True,  # enable for debug messages
            "LogINFO": True,
            "Enable_CV_View": 0,  # Should CV View be enabled by default
            "ShipConfigFile": None,  # Ship config to load on start - deprecated
            "TargetScale": 1.0,  # Scaling of the target when a system is selected
            "ScreenScale": 1.0,  # Scaling of the target when a system is selected
            "TCEDestinationFilepath": "C:\\TCE\\DUMP\\Destination.json",  # Destination file for TCE
            "TCEInstallationPath": "C:\\TCE",
            "AutomaticLogout": False,  # Logout when we are done with the mission
            "FCDepartureTime": 5.0,  # Extra time to fly away from a Fleet Carrier
            "FCDepartureAngle": 90.0,  # Angle to pitch up when leaving a Fleet Carrier
            "OCDepartureAngle": 90.0,  # Angle to pitch up when leaving an Orbital Construction Site
            "Language": 'en',  # Language (matching ./locales/xx.json file)
            "OCRLanguage": 'en',  # Language for OCR detection (see OCR language doc in \docs)
            "OCRMobile": False,  # Use the mobile (light) version which is smaller and faster, but less accurate.
            "EnableEDMesg": False,
            "EDMesgActionsPort": 15570,
            "EDMesgEventsPort": 15571,
            "DebugOverlay": False,
            "AFKCombat_AttackAtWill": False,
            "HotkeysEnable": False,  # Enable hotkeys
            "WaypointFilepath": "",  # The previous waypoint file path
            "DebugOCR": False,  # For debug, write all OCR data to output folder
            "DebugImages": False,  # For debug, write debug images to output folder
            "Key_ModDelay": 0.01,  # Delay for key modifiers to ensure modifier is detected before/after the key
            "Key_DefHoldTime": 0.2,  # Default hold time for a key press
            "Key_RepeatDelay": 0.1,  # Delay between key press repeats
            "DisengageUseMatch": False,  # For 'Disengage' use old image match instead of OCR
            "target_align_outer_lim": 1.0,  # For test
            "target_align_inner_lim": 0.5,  # For test
            "Debug_ShowCompassOverlay": False,  # For test
            "Debug_ShowTargetOverlay": False,  # For test
            "GalMap_SystemSelectDelay": 0.5,  # Delay selecting the system when in galaxy map
            "PlanetDepartureSCOTime": 5.0,  # SCO boost time when leaving planet in secs
            "FleetCarrierMonitorCAPIDataPath": "",  # EDMC Fleet Carrier Monitor plugin data export path
            "AutoTuneRPYRates": False,  # Enable auto-tune for RPY rates.
        }
        # NOTE!!! When adding a new config value above, add the same after read_config() to set
        # a default value or an error will occur reading the new value!

        cnf = read_json_file(filepath='./configs/AP.json')
        # if we read it then point to it, otherwise use the default table above
        if cnf is not None:
            # NOTE!!! Add default values for new entries below!
            if 'SunBrightThreshold' not in cnf:
                cnf['SunBrightThreshold'] = 125
            if 'ScreenScale' not in cnf:
                cnf['ScreenScale'] = 1.0
            if 'TCEDestinationFilepath' not in cnf:
                cnf['TCEDestinationFilepath'] = "C:\\TCE\\DUMP\\Destination.json"
            if 'TCEInstallationPath' not in cnf:
                cnf['TCEInstallationPath'] = "C:\\TCE"
            if 'AutomaticLogout' not in cnf:
                cnf['AutomaticLogout'] = False
            if 'FCDepartureTime' not in cnf:
                cnf['FCDepartureTime'] = 5.0
            if 'Language' not in cnf:
                cnf['Language'] = 'en'
            if 'OCRLanguage' not in cnf:
                cnf['OCRLanguage'] = 'en'
            if 'OCRMobile' not in cnf:
                cnf['OCRMobile'] = False
            if 'EnableEDMesg' not in cnf:
                cnf['EnableEDMesg'] = False
            if 'EDMesgActionsPort' not in cnf:
                cnf['EDMesgActionsPort'] = 15570
            if 'EDMesgEventsPort' not in cnf:
                cnf['EDMesgEventsPort'] = 15571
            if 'DebugOverlay' not in cnf:
                cnf['DebugOverlay'] = False
            if 'AFKCombat_AttackAtWill' not in cnf:
                cnf['AFKCombat_AttackAtWill'] = False
            if 'HotkeysEnable' not in cnf:
                cnf['HotkeysEnable'] = False
            if 'WaypointFilepath' not in cnf:
                cnf['WaypointFilepath'] = ""
            if 'DebugOCR' not in cnf:
                cnf['DebugOCR'] = False
            if 'DebugImages' not in cnf:
                cnf['DebugImages'] = False
            if 'Key_ModDelay' not in cnf:
                cnf['Key_ModDelay'] = 0.01
            if 'Key_DefHoldTime' not in cnf:
                cnf['Key_DefHoldTime'] = 0.2
            if 'Key_RepeatDelay' not in cnf:
                cnf['Key_RepeatDelay'] = 0.1
            if 'DisengageUseMatch' not in cnf:
                cnf['DisengageUseMatch'] = False
            if 'target_align_outer_lim' not in cnf:
                cnf['target_align_outer_lim'] = 1.0  # For test
            if 'target_align_inner_lim' not in cnf:
                cnf['target_align_inner_lim'] = 0.5  # For test
            if 'Debug_ShowCompassOverlay' not in cnf:
                cnf['Debug_ShowCompassOverlay'] = False  # For test
            if 'Debug_ShowTargetOverlay' not in cnf:
                cnf['Debug_ShowTargetOverlay'] = False  # For test
            if 'GalMap_SystemSelectDelay' not in cnf:
                cnf['GalMap_SystemSelectDelay'] = 0.5
            if 'FCDepartureAngle' not in cnf:
                cnf['FCDepartureAngle'] = 90.0
            if 'OCDepartureAngle' not in cnf:
                cnf['OCDepartureAngle'] = 90.0
            if 'PlanetDepartureSCOTime' not in cnf:
                cnf['PlanetDepartureSCOTime'] = 5.0
            if 'FleetCarrierMonitorCAPIDataPath' not in cnf:
                cnf['FleetCarrierMonitorCAPIDataPath'] = ""
            if 'AutoTuneRPYRates' not in cnf:
                cnf['AutoTuneRPYRates'] = ""
            self.config = cnf
            logger.debug("read AP json:" + str(cnf))
        else:
            write_json_file(self.config, filepath='./configs/AP.json')

    def load_ship_configs(self):
        """
        Load all the ship configs from the ship_configs.json file.
        @return: N/A
        """
        shp_cnf = read_json_file(filepath='./configs/ship_configs.json')

        # if we read
        # it then point to it, otherwise use the default table above
        if shp_cnf is not None:
            # Add default values for new entries
            if 'Ship_Configs' not in shp_cnf:
                shp_cnf['Ship_Configs'] = dict()
            self.ship_configs = shp_cnf
            ship=getattr(self,"current_ship_type",None)
            if ship in self.ship_configs.get("Ship_Configs",{}): self.current_ship_cfg=self.ship_configs["Ship_Configs"][ship]
            logger.debug("read Ships Config json:" + str(shp_cnf))
        else:
            write_json_file(self.ship_configs, filepath='./configs/ship_configs.json')

        # Load ship configuration with proper hierarchy
        if self.jn:
            ship = self.jn.ship_state()['type']
            if ship:
                self.load_ship_configuration(ship)

    def update_ship_configs(self):
        """ Update the user's ship configuration file."""
        if getattr(self,'_afc_recovery_saved',None) is not None:
            logger.info('AUTO RECOVERY: temporary ship defaults not saved');return
        # Check if a ship and not a suit (on foot)
        if self.current_ship_type in ship_size_map:
            # Ensure ship entry exists in config
            if self.current_ship_type not in self.ship_configs['Ship_Configs']:
                self.ship_configs['Ship_Configs'][self.current_ship_type] = {}
                logger.debug(f"Created new ship config entry for: {self.current_ship_type}")

            self.current_ship_cfg = self.ship_configs['Ship_Configs'][self.current_ship_type]

            self.current_ship_cfg['PitchRate'] = self.pitchrate
            self.current_ship_cfg['RollRate'] = self.rollrate
            self.current_ship_cfg['YawRate'] = self.yawrate
            self.current_ship_cfg['SunPitchUp+Time'] = self.sunpitchuptime

            write_json_file(self.ship_configs, filepath='./configs/ship_configs.json')
            logger.debug(f"Saved ship config for: {self.current_ship_type}")

    def load_ship_configuration(self, ship_type):
        """ Load ship configuration with the following priority:
            1. User's ship values from ship_configs.json file
            2. Default ship values from default_ships_cfg_sc_50.json file
            3. Hardcoded default values
        """
        self.ap_ckb('log', f"Loading ship configuration for your {ship_type}")

        # Step 1: Use hardcoded defaults
        self.rollrate = 80.0
        self.pitchrate = 33.0
        self.yawrate = 8.0
        self.sunpitchuptime = 0.0
        logger.info(f"Loaded hardcoded default configuration for {ship_type}")

        # Step 2: Try to load defaults from ship file
        if ship_type in ship_rpy_sc_50:
            ship_defaults = ship_rpy_sc_50[ship_type]
            # Use default configuration - this means it's been modified and saved to ship_configs.json
            self.rollrate = ship_defaults.get('RollRate', 80.0)
            self.pitchrate = ship_defaults.get('PitchRate', 33.0)
            self.yawrate = ship_defaults.get('YawRate', 8.0)
            self.sunpitchuptime = ship_defaults.get('SunPitchUp+Time', 0.0)
            logger.info(f"Loaded default configuration for {ship_type} from default ship cfg file")

        # Add empty entry to ship_configs for future customization
        if ship_type not in self.ship_configs['Ship_Configs']:
            self.ship_configs['Ship_Configs'][ship_type] = dict()

        # Step 3: Check if we have custom config in ship_configs.json (skip if forcing defaults)
        current_ship_cfg = self.ship_configs['Ship_Configs'][ship_type]
        # Check if the custom config has actual values (not just empty dict)
        if any(key in current_ship_cfg for key in ['RollRate', 'PitchRate', 'YawRate', 'SunPitchUp+Time']):
            # Use custom configuration - this means it's been modified and saved to ship_configs.json
            self.rollrate = current_ship_cfg.get('RollRate', 80.0)
            self.pitchrate = current_ship_cfg.get('PitchRate', 33.0)
            self.yawrate = current_ship_cfg.get('YawRate', 8.0)
            self.sunpitchuptime = current_ship_cfg.get('SunPitchUp+Time', 0.0)
            logger.info(f"Loaded your custom configuration for {ship_type} from ship_configs.json")

        for spd_dmd in ['Speed0', 'Speed50', 'Speed100', 'SCSpeed0', 'SCSpeed50', 'SCSpeed100']:
            # Check RPY Calibration
            if spd_dmd not in current_ship_cfg:
                self.ap_ckb('log', "WARNING: Perform Roll/Pitch/Yaw Calibration on this ship.")
                current_ship_cfg[spd_dmd] = dict()

            spd_dmd_dict = current_ship_cfg[spd_dmd]
            if 'RollRate' not in spd_dmd_dict:
                self.ap_ckb('log', "WARNING: Perform Roll Calibration on this ship.")
                # Default roll rates at 5, 45 and 90 deg
                spd_dmd_dict['RollRate'] = {"5.0": self.rollrate / 2,
                                            "45.0": self.rollrate,
                                            "60.0": self.rollrate}
            if 'PitchRate' not in spd_dmd_dict:
                self.ap_ckb('log', "WARNING: Perform Pitch Calibration on this ship.")
                # Default pitch rates at 0.5, 30 and 90 deg
                spd_dmd_dict['PitchRate'] = {"0.5": self.pitchrate / 2,
                                             "30.0": self.pitchrate,
                                             "60.0": self.pitchrate}
            if 'YawRate' not in spd_dmd_dict:
                self.ap_ckb('log', "WARNING: Perform Yaw Calibration on this ship.")
                # Default yaw rates at 0.5, 30 and 90 deg
                spd_dmd_dict['YawRate'] = {"0.5": self.yawrate / 2,
                                           "30.0": self.yawrate,
                                           "60.0": self.yawrate}

    def update_overlay(self):
        """ Draw the overlay data on the ED Window """
        if os.environ.get('AFC2_STANDBY')=='1' or getattr(self,'alpha_retire',False):return
        if self.config['OverlayTextEnable']:
            ap_mode = "Offline"
            if self.fsd_assist_enabled:
                ap_mode = "FSD Route Assist"
            elif self.robigo_assist_enabled:
                ap_mode = "Robigo Assist"
            elif self.sc_assist_enabled:
                ap_mode = "SC Assist"
            elif self.waypoint_assist_enabled:
                ap_mode = "Waypoint Assist"
            elif self.afk_combat_assist_enabled:
                ap_mode = "AFK Combat Assist"
            elif self.dss_assist_enabled:
                ap_mode = "DSS Assist"

            ship_state = self.jn.ship_state()['status']
            if ship_state is None:
                ship_state = '<init>'

            sclass = self.jn.ship_state()['star_class']
            if sclass is None:
                sclass = "<init>"

            location = self.jn.ship_state()['location']
            if location is None:
                location = "<init>"
            self.overlay.overlay_text('1', "AP MODE: "+ap_mode, 1, 1, (136, 53, 0), -1)
            self.overlay.overlay_text('2', "AP STATUS: "+self.ap_state, 2, 1, (136, 53, 0), -1)
            self.overlay.overlay_text('3', "SHIP STATUS: "+ship_state, 3, 1, (136, 53, 0), -1)
            self.overlay.overlay_text('4', "CURRENT SYSTEM: "+location+", "+sclass, 4, 1, (136, 53, 0), -1)
            self.overlay.overlay_text('5', "JUMPS: {} of {}".format(self.jump_cnt, self.total_jumps), 5, 1, (136, 53, 0), -1)
            self.overlay.overlay_text('6', "ETA (to System): "+self._str_eta, 6, 1, (136, 53, 0), -1)
            if self.config["ElwScannerEnable"]:
                self.overlay.overlay_text('7', "ELW SCANNER: "+self.fss_detected, 7, 1, (136, 53, 0), -1)
            self.overlay.overlay_paint()

    def update_ap_status(self, txt):
        self.ap_state = txt
        if getattr(self.afc,"health",None):self.afc.health.beat("Flight stage")
        self.update_overlay()
        self.ap_ckb('statusline', txt)

    def process_config_settings(self):
        """ Update subclasses as necessary with config setting changes. """
        if self.keys:
            self.keys.activate_window = self.config['ActivateEliteEachKey']
            self.keys.key_mod_delay = self.config['Key_ModDelay']
            self.keys.key_def_hold_time = self.config['Key_DefHoldTime']
            self.keys.key_repeat_delay = self.config['Key_RepeatDelay']

        if self.galaxy_map:
            self.galaxy_map.SystemSelectDelay = self.config['GalMap_SystemSelectDelay']

        self.target_align_outer_lim = self.config['target_align_outer_lim']
        self.target_align_inner_lim = self.config['target_align_inner_lim']

        self.cv_view = self.config['Enable_CV_View']
        self.debug_show_compass_overlay = self.config['Debug_ShowCompassOverlay']
        self.debug_show_target_overlay = self.config['Debug_ShowTargetOverlay']
        self.debug_overlay = self.config['DebugOverlay']
        self.debug_ocr = self.config['DebugOCR']
        self.debug_images = self.config['DebugImages']
        self.auto_tune_rpy = self.config['AutoTuneRPYRates']

    def draw_match_rect(self, img, pt1, pt2, color, thick):
        """ Draws the matching rectangle within the image. """
        wid = pt2[0]-pt1[0]
        hgt = pt2[1]-pt1[1]

        if wid < 20:
            # cv2.rectangle(screen, pt, (pt[0] + compass_width, pt[1] + compass_height),  (0,0,255), 2)
            cv2.rectangle(img, (int(pt1[0]), int(pt1[1])), (int(pt2[0]), int(pt2[1])), color, thick)
        else:
            len_wid = wid/5
            len_hgt = hgt/5
            half_wid = wid/2
            half_hgt = hgt/2
            tic_len = thick-1
            # top
            cv2.line(img, (int(pt1[0]), int(pt1[1])), (int(pt1[0]+len_wid), int(pt1[1])), color, thick)
            cv2.line(img, (int(pt1[0]+(2*len_wid)), int(pt1[1])), (int(pt1[0]+(3*len_wid)), int(pt1[1])), color, 1)
            cv2.line(img, (int(pt1[0]+(4*len_wid)), int(pt1[1])), (int(pt2[0]), int(pt1[1])), color, thick)
            # top tic
            cv2.line(img, (int(pt1[0]+half_wid), int(pt1[1])), (int(pt1[0]+half_wid), int(pt1[1])-tic_len), color, thick)
            # bot
            cv2.line(img, (int(pt1[0]), int(pt2[1])), (int(pt1[0]+len_wid), int(pt2[1])), color, thick)
            cv2.line(img, (int(pt1[0]+(2*len_wid)), int(pt2[1])), (int(pt1[0]+(3*len_wid)), int(pt2[1])), color, 1)
            cv2.line(img, (int(pt1[0]+(4*len_wid)), int(pt2[1])), (int(pt2[0]), int(pt2[1])), color, thick)
            # bot tic
            cv2.line(img, (int(pt1[0]+half_wid), int(pt2[1])), (int(pt1[0]+half_wid), int(pt2[1])+tic_len), color, thick)
            # left
            cv2.line(img, (int(pt1[0]), int(pt1[1])), (int(pt1[0]), int(pt1[1]+len_hgt)), color, thick)
            cv2.line(img, (int(pt1[0]), int(pt1[1]+(2*len_hgt))), (int(pt1[0]), int(pt1[1]+(3*len_hgt))), color, 1)
            cv2.line(img, (int(pt1[0]), int(pt1[1]+(4*len_hgt))), (int(pt1[0]), int(pt2[1])), color, thick)
            # left tic
            cv2.line(img, (int(pt1[0]), int(pt1[1]+half_hgt)), (int(pt1[0]-tic_len), int(pt1[1]+half_hgt)), color, thick)
            # right
            cv2.line(img, (int(pt2[0]), int(pt1[1])), (int(pt2[0]), int(pt1[1]+len_hgt)), color, thick)
            cv2.line(img, (int(pt2[0]), int(pt1[1]+(2*len_hgt))), (int(pt2[0]), int(pt1[1]+(3*len_hgt))), color, 1)
            cv2.line(img, (int(pt2[0]), int(pt1[1]+(4*len_hgt))), (int(pt2[0]), int(pt2[1])), color, thick)
            # right tic
            cv2.line(img, (int(pt2[0]), int(pt1[1]+half_hgt)), (int(pt2[0]+tic_len), int(pt1[1]+half_hgt)), color, thick)

    def calibrate_region(self, range_low, range_high, range_step, threshold: float, reg_name: str, templ_name: str, no_overlay: bool = False):
        """ Find the best scale value in the given range of scales with the passed in threshold
        @param reg_name:
        @param range_low: Lowest scaling value (0-100%)
        @param range_high: Highest scaling value (0-100%)
        @param range_step: Scaling value step increment (0-100%) for each loop
        @param threshold: The minimum threshold to match (0.0 - 1.0)
        @param templ_name: The region name i.i 'compass' or 'target'
        @param no_overlay: Do not show overlay.
        @return:
        """
        scale = 0
        max_pick = 0
        i = range_low
        while i <= range_high:
            scale_x = float(i / 100)
            scale_y = scale_x

            # reload the templates with this scale value
            self.templ.reload_templates(scale_x, scale_y)

            # do image matching on the compass and the target
            image, (minVal, maxVal, minLoc, maxLoc), match = self.scrReg.match_template_in_region_x3(reg_name, templ_name)

            if not no_overlay:
                border = 10  # border to prevent the box from interfering with future matches
                reg_pos = self.scrReg.reg[reg_name]['rect']
                width = self.scrReg.templates.template[templ_name]['width'] + border + border
                height = self.scrReg.templates.template[templ_name]['height'] + border + border
                left = reg_pos[0] + maxLoc[0] - border
                top = reg_pos[1] + maxLoc[1] - border

                if maxVal > threshold and maxVal > max_pick:
                    # Draw box around region
                    self.overlay.overlay_rect(20, (left, top), (left + width, top + height), (0, 255, 0), 2)
                    self.overlay.overlay_floating_text(20, f'Match: {maxVal:5.4f}(%)', left, top - 25, (0, 255, 0))
                else:
                    # Draw box around region
                    self.overlay.overlay_rect(21, (left, top), (left + width, top + height), (255, 0, 0), 2)
                    self.overlay.overlay_floating_text(21, f'Match: {maxVal:5.4f}(%)', left, top - 25, (255, 0, 0))

                self.overlay.overlay_paint()

            # Check the match percentage
            if maxVal > threshold:
                if maxVal > max_pick:
                    max_pick = maxVal
                    scale = i
                    # self.ap_ckb('log', 'Cal: Found match:' + f'{max_pick:5.4f}' + "% with scale:" + f'{self.scr.scaleX:5.4f}')

            # Next range
            i = i + range_step

        return scale, max_pick

    def calibrate_target(self):
        """ Routine to find the optimal scaling values for the template images. """
        msg = 'Select OK to begin Calibration. You must be in space and have a star system targeted in center screen.'
        self.vce.say(msg)
        ans = messagebox.askokcancel('Calibration', msg)
        if not ans:
            return

        self.ap_ckb('log+vce', 'Calibration starting.')

        set_focus_elite_window()

        # Draw the target and compass regions on the screen
        key = 'target'
        targ_region = self.scrReg.reg[key]
        self.overlay.overlay_rect1('calib_target', targ_region['rect'], (0, 0, 255), 2, -1)
        self.overlay.overlay_floating_text('calib_target', key, targ_region['rect'][0], targ_region['rect'][1], (0, 0, 255), -1)
        self.overlay.overlay_paint()

        # Calibrate system target
        self.calibrate_target_worker()

        # Clean up
        self.overlay.overlay_remove_rect('calib_target')
        self.overlay.overlay_remove_floating_text('calib_target')
        self.overlay.overlay_paint()

        self.ap_ckb('log+vce', 'Calibration complete.')

    def calibrate_target_worker(self):
        """ Calibrate target and screen. """
        range_low = 50  # Minimum scale (30%)
        range_high = 200  # Maximum scale (200%)
        range_step = 1  # Scale increment to step (1%)
        scale_max = 0
        max_val = 0

        # loop through the test twice. Once over the wide scaling range at 1% increments and once over a
        # small scaling range at 0.1% increments.
        # Find out which scale factor meets the highest threshold value.
        for i in range(2):
            threshold = 0.0  # Minimum match is constant. Result will always be the highest match.
            scale, max_pick = self.calibrate_region(range_low, range_high, range_step, threshold, 'target', 'target')
            if scale != 0:
                scale_max = scale
                max_val = max_pick
                range_low = scale - 5  # Current scale - 5%
                range_high = scale + 5  # Current scale + 5%
                range_step = 0.1  # Scale increment to step (0.1%)
                if i == 1:
                    self.ap_ckb('log',
                                f'Target Cal: Best rough match: {max_val:5.4f}(%) at scale: {float(scale_max / 100):5.4f}')
                else:
                    self.ap_ckb('log',
                                f'Target Cal: Best fine match: {max_val:5.4f}(%) at scale: {float(scale_max / 100):5.4f}')

            else:
                break  # no match found with threshold

        # if we found a scaling factor that meets our criteria, then save it to the resolution.json file
        if max_val != 0:
            self.ap_ckb('log', f'Target Cal: Best match: {max_val:5.4f}(%) at scale: {self.scr.scaleX:5.4f}')
            self.scr.scaleX = float(scale_max / 100)
            self.scr.scaleY = self.scr.scaleX
            self.config['ScreenScale'] = round(self.scr.scaleX, 4)

            self.scr.write_config(
                data=None)  # None means the writer will use its own scales variable which we modified
        else:
            self.ap_ckb('log',
                        f'Target Cal: Insufficient matching to meet reliability, max % match: {max_val:5.4f}(%)')

        # reload the templates with the new (or previous value)
        self.templ.reload_templates(self.scr.scaleX, self.scr.scaleY)

    def fss_detect_elw(self, scr_reg):
        """ Go into FSS, check to see if we have a signal waveform in the Earth, Water or Ammonia zone
        if so, announce finding and log the type of world found. """
        # open fss
        self.set_throttle_0()
        sleep(0.1)
        self.keys.send('ExplorationFSSEnter')
        sleep(2.5)

        # look for a circle or signal in this region
        elw_image, (minVal, maxVal, minLoc, maxLoc), match = scr_reg.match_template_in_region('fss', 'elw')
        elw_sig_image, (minVal1, maxVal1, minLoc1, maxLoc1), match = scr_reg.match_template_in_image(elw_image, 'elw_sig')

        # Scale the regions based on the target resolution.
        region = self.fss_screen.reg['analysis']
        img = self.ocr.capture_region_pct(region)

        # Log screenshot for diagnostics/training
        f = get_timestamped_filename(f'[fss_detect_elw] {self.jn.ship_state()["cur_star_system"]}', '', 'png')
        cv2.imwrite(f'{self.debug_image_folder}/{f}', img)

        # dvide the region in thirds.  Earth, then Water, then Ammonio
        wid_div3 = scr_reg.reg['fss']['width']/3

        # Exit out of FSS, we got the images we need to process
        self.keys.send('ExplorationFSSQuit')

        # Uncomment this to show on the ED Window where the region is define.  Must run this file as an App, so uncomment out
        # the main at the bottom of file
        # self.overlay.overlay_rect('fss', (scr_reg.reg['fss']['rect'][0], scr_reg.reg['fss']['rect'][1]),
        #                (scr_reg.reg['fss']['rect'][2],  scr_reg.reg['fss']['rect'][3]), (120, 255, 0),2)
        # self.overlay.overlay_paint()

        if self.cv_view:
            elw_image_d = elw_image.copy()
            elw_image_d = cv2.cvtColor(elw_image_d, cv2.COLOR_GRAY2RGB)
            # self.draw_match_rect(elw_image_d, maxLoc, (maxLoc[0]+15,maxLoc[1]+15), (255,255,255), 1)
            self.draw_match_rect(elw_image_d, maxLoc1, (maxLoc1[0]+15, maxLoc1[1]+25), (0, 0, 255), 1)
            cv2.putText(elw_image_d, f'{maxVal1:5.2f}> .70', (1, 40), cv2.FONT_HERSHEY_SIMPLEX, 0.30, (255, 255, 255), 1, cv2.LINE_AA)
            self._cv_preview('fss', elw_image_d)


        logger.info("elw detected:{0:6.2f} ".format(maxVal)+" sig:{0:6.2f}".format(maxVal1))

        # check if the circle or the signal meets probability number, if so, determine which type by its region
        # if (maxVal > 0.65 or (maxVal1 > 0.60 and maxLoc1[1] < 30) ):
        # only check for single
        if maxVal1 > 0.70 and maxLoc1[1] < 30:
            if maxLoc1[0] < wid_div3:
                sstr = "Earth"
            elif maxLoc1[0] > (wid_div3*2):
                sstr = "Water"
            else:
                sstr = "Ammonia"
            # log the entry into the elw.txt file
            f = open("elw.txt", 'a')
            f.write(self.jn.ship_state()["location"]+", Type: "+sstr +
                    ", Probabilty: {0:3.0f}% ".format((maxVal1*100)) +
                    ", Date: "+str(datetime.now())+str("\n"))
            f.close()
            self.vce.say(sstr+" like world detected ")
            self.fss_detected = sstr+" like world detected "
            logger.info(sstr+" world at: "+str(self.jn.ship_state()["location"]))
        else:
            self.fss_detected = "nothing found"

        self.set_throttle_100()

        return

    def have_destination(self, scr_reg) -> bool:
        """
        Check to see if the compass is on the screen.
        # TODO - remove this and use the status file destination. However, the status file destination does not...
        clear when the destination is unlocked, so it is possible to have the status with a destination and no...
        compass displayed. Don't know a way around this. So this is the best there is at the moment.
        """
        res = self.get_compass_target_offset()
        if res:
            return True
        else:
            return False

    def interdiction_check(self) -> bool:
        """ Checks if we are being interdicted. This can occur in SC and maybe in system jump by Thargoids
        (needs to be verified). Returns False if not interdicted, True after interdiction is detected and we
        get away. Use return result to determine the next action (continue, or do something else).
        """
        # Return if we are not being interdicted.
        if not self.status.get_flag(FlagsBeingInterdicted):
            return False

        # Interdiction detected.
        self.vce.say("Danger. Interdiction detected.")
        self.ap_ckb('log', 'Interdiction detected.')

        # Keep setting speed to zero to submit while in supercruise or system jump.
        while self.status.get_flag(FlagsSupercruise) or self.status.get_flag2(Flags2FsdHyperdriveCharging):
            self.set_throttle_0()  # Submit.
            sleep(0.5)

        # Set speed to 100%.
        self.set_throttle_100()

        # Wait for cooldown to start.
        self.status.wait_for_flag_on(FlagsFsdCooldown)

        # Boost while waiting for cooldown to complete.
        while not self.status.wait_for_flag_off(FlagsFsdCooldown, timeout=1):
            self.keys.send('UseBoostJuice')

        # Ensure we are in supercruise
        self.sc_engage(True)

        # Update journal flag.
        self.jn.ship_state()['interdicted'] = False  # reset flag
        return True

    def get_nav_offset(self, scr_reg) -> CompassOffset | None:
        """ Determine the x,y offset from center of the compass of the nav point.
        @return: Returns the x,y,z value as x,y in degrees (-90 to 90) and z as 1 or -1.
        {'x': x.xx, 'y': y.yy, 'z': -1.0|0.0|+1.0,'roll': r.rr, 'pit': p.pp, 'yaw': y.yy} | None
        Where 'roll' is:
           -180deg (6 o'clock anticlockwise) to
            0deg (12 o'clock) to
            180deg (6 o'clock clockwise)
        """
        full_compass_image = None
        # full_compass_image = scr_reg.capture_region(self.scr, 'compass', inv_col=False)
        full_compass_image = scr_reg.capture_region_percent(self.scr, 'compass')
        if full_compass_image is None:
            self.afc.heat_crop = None
            return None

        # ML test
        max_val = 0.0
        compass_quad = Quad()
        # pt = [0.0, 0.0]
        n_max_val = 0.0
        n_compass_quad = Quad()
        # n_pt = [0.0, 0.0]
        b_max_val = 0.0
        b_compass_quad = Quad()
        # b_pt = [0.0, 0.0]
        full_compass_image2 = cv2.cvtColor(full_compass_image, cv2.COLOR_BGRA2BGR)
        ml_res = self.mach_learn.model_predict(ModelType.Compass, full_compass_image2, '')
        if self.live_vision is not None:
            self.live_vision.publish('compass', full_compass_image2, ml_res)
        if ml_res and len(ml_res) > 0:
            for ml in ml_res:
                if ml.class_name == 'compass':
                    max_val = ml.match_pct
                    compass_quad = ml.bounding_quad
                    # pt = [compass_quad.left, compass_quad.top]
                if ml.class_name == 'navpoint':
                    n_max_val = ml.match_pct
                    n_compass_quad = ml.bounding_quad
                    # n_pt = [n_compass_quad.left, n_compass_quad.top]
                if ml.class_name == 'navpoint-behind':
                    b_max_val = ml.match_pct
                    b_compass_quad = ml.bounding_quad
                    # b_pt = [b_compass_quad.left, b_compass_quad.top]

        # Re-evaluate the highest-confidence geometrically valid candidates in AFC.
        # The previous last-match selection could choose a background star, then
        # clamp its position into an apparently valid direction.
        if (self.afc.active or self.afc.early.owned) and ml_res:
            compasses=[m for m in ml_res if m.class_name=='compass']
            if compasses:
                best=max(compasses,key=lambda m:m.match_pct)
                max_val,compass_quad=best.match_pct,best.bounding_quad
                points={'navpoint':[],'navpoint-behind':[]}
                for m in ml_res:
                    if m.class_name not in points:continue
                    if compass_point_geometry(compass_quad,m.bounding_quad,self._nav_cor_x,self._nav_cor_y) is not None:
                        points[m.class_name].append(m)
                    else:
                        logger.debug('AFC: rejected off-sphere %s confidence=%.3f',m.class_name,m.match_pct)
                front=max(points['navpoint'],key=lambda m:m.match_pct,default=None)
                behind=max(points['navpoint-behind'],key=lambda m:m.match_pct,default=None)
                n_max_val,n_compass_quad=(front.match_pct,front.bounding_quad) if front else (0.,Quad())
                b_max_val,b_compass_quad=(behind.match_pct,behind.bounding_quad) if behind else (0.,Quad())
                if min(n_max_val,b_max_val)>=.70 and abs(n_max_val-b_max_val)<.05:
                    logger.debug('AFC: rejected ambiguous front/behind compass %.3f/%.3f',n_max_val,b_max_val)
                    n_max_val=b_max_val=0.

        # Check compass
        if self.afc.active or self.afc.early.owned:
            self.afc.heat_crop = None
        if max_val == 0.0:
            # Log screenshot for diagnostics/training
            if self.debug_images:
                f = get_timestamped_filename('[get_nav_offset] no_compass_match', '', 'png')
                cv2.imwrite(f'{self.debug_image_folder}/{f}', full_compass_image2)
            return None
        if self.afc.active or self.afc.early.owned:
            self.afc.heat_crop = None
            if max_val >= .8:
                w,h = compass_quad.width, compass_quad.height
                l = max(0, int(compass_quad.right + .10*w))
                r = min(full_compass_image.shape[1], int(compass_quad.right + 1.40*w))
                t = max(0, int(compass_quad.top - .12*h))
                b = min(full_compass_image.shape[0], int(compass_quad.top + .72*h))
                if r-l >= 15 and b-t >= 10:
                    self.afc.heat_crop = (monotonic(), full_compass_image[t:b,l:r].copy())

        # Remember actual model-localized compass geometry even when the point is missing.
        if self.afc.active or self.afc.early.owned:
            self.afc.early.remember_compass(scr_reg.reg_pct['compass']['rect'],compass_quad,full_compass_image.shape,max_val)

        # Check navpoint
        if n_max_val == 0.0 and b_max_val == 0.0:
            # Log screenshot for diagnostics/training
            if self.debug_images:
                f = get_timestamped_filename('[get_nav_offset] no_navpoint_match', '', 'png')
                cv2.imwrite(f'{self.debug_image_folder}/{f}', full_compass_image2)
            return None

        # Check if the Nav Point is visible. If not, the Nav Point Behind may be visible
        if n_max_val > b_max_val:
            final_z_pct = 1.0  # Ahead
            n_compass_quad = n_compass_quad
        else:
            final_z_pct = -1.0  # Behind
            n_compass_quad = b_compass_quad

        # get wid/hgt of templates
        # c_left = scr_reg.reg['compass']['rect'][0]
        # c_top = scr_reg.reg['compass']['rect'][1]
        compass_region = Quad.from_rect(scr_reg.reg['compass']['rect'])
        # wid = scr_reg.templates.template['navpoint']['width']
        # hgt = scr_reg.templates.template['navpoint']['height']

        # cut out the compass from the region
        # pad = 5
        # compass_image = Screen.crop_image_pix(full_compass_image, compass_quad)

        # find the nav point within the compass box
        # navpt_image, (n_minVal, n_maxVal, n_minLoc, n_maxLoc), match = scr_reg.match_template_in_image_x3(compass_image, 'navpoint')
        # navpt_image_beh, (n_minVal, n_maxVal_beh, n_minLoc, n_maxLoc_beh), match_beh = scr_reg.match_template_in_image_x3(compass_image, 'navpoint-behind')

        # n_pt = n_maxLoc
        # n_pt_beh = n_maxLoc_beh

        # compass_x_min = 0
        # compass_x_max = compass_quad.get_width() - n_compass_quad.get_width()
        # compass_y_min = 0
        # compass_y_max = compass_quad.get_height() - n_compass_quad.get_height()

        # Check if the Nav Point is visible. If not, the Nav Point Behind may be visible
        # if n_maxVal > scr_reg.navpoint_match_thresh:
        #     final_z_pct = 1.0  # Ahead
        #     n_pt = n_maxLoc
        # else:
        #     final_z_pct = -1.0  # Behind
        #     n_pt = n_maxLoc_beh

        # Continue calc
        if compass_quad.width-n_compass_quad.width<4 or compass_quad.height-n_compass_quad.height<4: return None
        final_x_pct = 2*(((n_compass_quad.left-compass_quad.left) / (compass_quad.width - n_compass_quad.width)) - 0.5)  # X as percent (-1.0 to 1.0, 0.0 in the center)
        final_x_pct = final_x_pct - self._nav_cor_x
        final_x_pct = max(min(final_x_pct, 1.0), -1.0)

        final_y_pct = -2*(((n_compass_quad.top-compass_quad.top) / (compass_quad.height - n_compass_quad.height)) - 0.5)  # Y as percent (-1.0 to 1.0, 0.0 in the center)
        final_y_pct = final_y_pct - self._nav_cor_y
        final_y_pct = max(min(final_y_pct, 1.0), -1.0)
        if self.afc.active or self.afc.early.owned:
            # A point outside the compass sphere creates saturated +/-90 artifacts.
            if math.hypot(final_x_pct,final_y_pct)>1.08:
                logger.debug('AFC: rejected impossible compass geometry x=%.3f y=%.3f',final_x_pct,final_y_pct)
                return None

        # Calc angle in degrees starting at 0 deg at 12 o'clock and increasing clockwise
        # so 3 o'clock is +90° and 9 o'clock is -90°.
        final_roll_deg = 0.0
        if final_x_pct > 0.0:
            final_roll_deg = 90 - degrees(atan(final_y_pct/final_x_pct))
        elif final_x_pct < 0.0:
            final_roll_deg = -90 - degrees(atan(final_y_pct/final_x_pct))
        elif final_y_pct < 0.0:
            final_roll_deg = 180.0

        # 'longitudinal' radius of compass at given 'latitude'
        lng_rad_at_lat = math.cos(math.asin(final_y_pct))
        lng_rad_at_lat = max(lng_rad_at_lat, 0.001)  # Prevent div by zero

        # 'Latitudinal' radius of compass at given 'longitude'
        lat_rad_at_lng = math.sin(math.acos(final_x_pct))
        lat_rad_at_lng = max(lat_rad_at_lng, 0.001)  # Prevent div by zero

        # Pitch and yaw as a % of the max as defined by the compass circle
        pit_pct = max(min(final_y_pct/lat_rad_at_lng, 1.0), -1.0)
        yaw_pct = max(min(final_x_pct/lng_rad_at_lat, 1.0), -1.0)

        if final_z_pct > 0:
            final_pit_deg = (-1 * degrees(math.acos(pit_pct))) + 90  # Y in deg (-90.0 to 90.0, 0.0 in the center)
            final_yaw_deg = (-1 * degrees(math.acos(yaw_pct))) + 90  # X in deg (-90.0 to 90.0, 0.0 in the center)
        else:
            if final_y_pct > 0:
                final_pit_deg = degrees(math.acos(pit_pct)) + 90  # Y in deg (-90.0 to 90.0, 0.0 in the center)
            else:
                final_pit_deg = degrees(math.acos(pit_pct)) - 270  # Y in deg (-90.0 to 90.0, 0.0 in the center)

            if final_x_pct > 0:
                final_yaw_deg = degrees(math.acos(yaw_pct)) + 90  # X in deg (-90.0 to 90.0, 0.0 in the center)
            else:
                final_yaw_deg = degrees(math.acos(yaw_pct)) - 270  # X in deg (-90.0 to 90.0, 0.0 in the center)

        result = {'x': round(final_x_pct, 4), 'y': round(final_y_pct, 4), 'z': round(final_z_pct, 2),
                  'roll': round(final_roll_deg, 2), 'pit': round(final_pit_deg, 2), 'yaw': round(final_yaw_deg, 2),
                  'afc_conf': min(max_val, n_max_val if final_z_pct > 0 else b_max_val)}

        # Draw box around region
        if self.debug_overlay:
            border = 10  # border to prevent the box from interfering with future matches
            # left = c_left + compass_quad.left
            # top = c_top + compass_quad.top
            # Copy compass quad and offset to screen co-ords
            compass_to_screen = copy(compass_quad)
            compass_to_screen.offset(compass_region.left, compass_region.top)
            compass_with_border = copy(compass_to_screen)
            compass_with_border.inflate(border, border)
            nav_to_screen = copy(n_compass_quad)
            nav_to_screen.offset(compass_region.left, compass_region.top)

            self.overlay.overlay_rect('compass', (compass_with_border.left, compass_with_border.top), (compass_with_border.right, compass_with_border.bottom), (0, 255, 0), 2)
            self.overlay.overlay_rect('nav', (nav_to_screen.left, nav_to_screen.top), (nav_to_screen.right, nav_to_screen.bottom), (0, 255, 0), 2)
            self.overlay.overlay_floating_text('compass', f'Com: {max_val:5.2f} > {scr_reg.compass_match_thresh}', compass_with_border.left, compass_with_border.top - 65, (0, 255, 0))
            self.overlay.overlay_floating_text('nav', f'Nav: {n_max_val:5.2f} > {scr_reg.navpoint_match_thresh}', compass_with_border.left, compass_with_border.top - 45, (0, 255, 0))
            self.overlay.overlay_floating_text('nav_beh', f'NavB: {b_max_val:5.2f}', compass_with_border.left, compass_with_border.top - 25, (0, 255, 0))
            self.overlay.overlay_floating_text('compass_rpy', f'r: {round(final_roll_deg, 2)} p: {round(final_pit_deg, 2)} y: {round(final_yaw_deg, 2)}', compass_with_border.left, compass_with_border.bottom, (0, 255, 0))
            self.overlay.overlay_paint()

        if self.cv_view:
            # icompass_image_d = cv2.cvtColor(compass_image_gray, cv2.COLOR_GRAY2RGB)
            icompass_image_d = full_compass_image
            self.draw_match_rect(icompass_image_d, (compass_quad.left, compass_quad.top), (compass_quad.right, compass_quad.bottom), (0, 0, 255), 2)
            # cv2.rectangle(icompass_image_display, pt, (pt[0]+c_wid, pt[1]+c_hgt), (0, 0, 255), 2)
            # self.draw_match_rect(compass_image, n_pt, (n_pt[0] + wid, n_pt[1] + hgt), (255,255,255), 2)
            self.draw_match_rect(icompass_image_d, (n_compass_quad.left, n_compass_quad.top), (n_compass_quad.right, n_compass_quad.bottom), (0, 255, 0), 1)
            # cv2.rectangle(icompass_image_display, (pt[0]+n_pt[0]-pad, pt[1]+n_pt[1]-pad), (pt[0]+n_pt[0] + wid-pad, pt[1]+n_pt[1] + hgt-pad), (0, 0, 255), 2)

            #   dim = (int(destination_width/3), int(destination_height/3))

            #   img = cv2.resize(dst_image, dim, interpolation =cv2.INTER_AREA)
            icompass_image_d = cv2.rectangle(icompass_image_d, (0, 0), (1000, 60), (0, 0, 0), -1)
            cv2.putText(icompass_image_d, f'Compass: {max_val:5.4f} > {scr_reg.compass_match_thresh:5.2f}', (1, 10), cv2.FONT_HERSHEY_SIMPLEX, 0.4, (255, 255, 255), 1, cv2.LINE_AA)
            cv2.putText(icompass_image_d, f'Nav Point: {n_max_val:5.4f} > {scr_reg.navpoint_match_thresh:5.2f}', (1, 25), cv2.FONT_HERSHEY_SIMPLEX, 0.4, (255, 255, 255), 1, cv2.LINE_AA)
            # cv2.putText(icompass_image_d, f'Result: {result}', (1, 40), cv2.FONT_HERSHEY_SIMPLEX, 0.4, (255, 255, 255), 1, cv2.LINE_AA)
            cv2.putText(icompass_image_d, f'x: {final_x_pct:5.2f} y: {final_y_pct:5.2f} z: {final_z_pct:5.2f}', (1, 40), cv2.FONT_HERSHEY_SIMPLEX, 0.4, (255, 255, 255), 1, cv2.LINE_AA)
            cv2.putText(icompass_image_d, f'r: {final_roll_deg:5.2f}deg p: {final_pit_deg:5.2f}deg y: {final_yaw_deg:5.2f}deg', (1, 55), cv2.FONT_HERSHEY_SIMPLEX, 0.4, (255, 255, 255), 1, cv2.LINE_AA)
            self._cv_preview('compass', icompass_image_d)


        return result

    def get_target_offset(self, scr_reg, disable_auto_cal: bool = False) -> TargetOffset | None:
        """ Determine how far off we are from the target being in the middle of the screen
        (in this case the specified region).
        @return: {'roll': r.rr, 'pit': p.pp, 'yaw': y.yy, 'occ': True|False}, where all are in degrees
            Where 'roll' is:
            -180deg (6 o'clock anticlockwise) to
             0deg (12 o'clock) to
             180deg (6 o'clock clockwise)
            'occ' is True if the target is occluded, else False
        """
        # Clear the overlays before grabbing image
        # if self.debug_overlay:
        #     self.overlay.overlay_remove_rect('target')
        #     self.overlay.overlay_remove_floating_text('target')
        #     self.overlay.overlay_remove_floating_text('target_rpy')
        #     self.overlay.overlay_paint()

        # dst_image_unfiltered = scr_reg.capture_region(self.scr, 'target', inv_col=False)
        # Observe live geometry without changing legacy flight angles or learned profiles.
        optics = getattr(self, 'optics', None)
        camera = optics.snapshot(self.scr.screen_width, self.scr.screen_height) if optics else None
        dst_image_unfiltered = scr_reg.capture_region_percent(self.scr, 'target')
        if dst_image_unfiltered is None:
            return None

        # ML test
        max_val = 0.0
        maxVal_occ = 0.0
        target_quad = Quad()
        sel_pt = [0.0, 0.0]
        pt = [0.0, 0.0]
        pt_occ = [0.0, 0.0]
        target_occ_quad = Quad()
        target_image2 = cv2.cvtColor(dst_image_unfiltered, cv2.COLOR_BGRA2BGR)
        afc_sun=None
        self._afc_capture_bad=False
        if self.afc.active or self.afc.early.owned:
            if self.overlay.afc_ring and overlay_contaminated(target_image2):
                self.overlay.afc_capture_conflict=True
                self._afc_capture_bad=True
                self.afc.early.log('BLOCKED: own overlay captured; overlay disabled for this session')
                return None
            afc_sun=self.afc.early.measure_star(target_image2,scr_reg.reg['target']['rect'],scr_reg.reg['sun']['rect'])
        ml_res = self.mach_learn.model_predict(ModelType.Target, target_image2, '')
        if self.live_vision is not None:
            self.live_vision.publish('target', target_image2, ml_res)
        if ml_res and len(ml_res) > 0:
            for ml in ml_res:
                if ml.class_name == 'target':
                    max_val = ml.match_pct
                    target_quad = ml.bounding_quad
                    pt = [target_quad.left, target_quad.top]
                if ml.class_name == 'target-occluded':
                    maxVal_occ = ml.match_pct
                    target_occ_quad = ml.bounding_quad
                    pt_occ = [target_occ_quad.left, target_occ_quad.top]

        dst_image = target_image2
        widget_match = None

        # Check if target is occluded
        tar_quad = Quad()
        occluded = False
        if max_val > 0.0 or maxVal_occ > 0.0:
            if max_val >= maxVal_occ:
                sel_pt = pt
                sel_loc = pt
                tar_quad = target_quad
                occluded = False
            elif maxVal_occ > max_val:
                sel_pt = pt_occ
                sel_loc = pt_occ
                tar_quad = target_occ_quad
                occluded = True
        else:
            if self.debug_images:
                f = get_timestamped_filename('[get_target_offset] no_target_match', '', 'png')
                cv2.imwrite(f'{self.debug_image_folder}/{f}', dst_image_unfiltered)
            return None

        target_region = Quad.from_rect(scr_reg.reg['target']['rect'])
        if self.afc.active and self.afc.widget:
            widget_match = ring_widget(target_image2,
                (tar_quad.left, tar_quad.top, tar_quad.right, tar_quad.bottom),
                (self.scr.screen_width/2-target_region.left, self.scr.screen_height/2-target_region.top),
                max_val, occluded)
        # destination_left = scr_reg.reg['target']['rect'][0]
        # destination_top = scr_reg.reg['target']['rect'][1]
        # destination_width = scr_reg.reg['target']['width']
        # destination_height = scr_reg.reg['target']['height']

        # width = scr_reg.templates.template['target']['width']
        # height = scr_reg.templates.template['target']['height']

        target_x_max = self.scr.screen_width - tar_quad.width
        target_y_max = self.scr.screen_height - tar_quad.height

        # X as percent (-1.0 to 1.0, 0.0 in the center)
        final_x_pct = 2.0*(((tar_quad.left+target_region.left) / target_x_max) - 0.5)
        final_x_pct = 100 * max(min(final_x_pct, 1.0), -1.0)

        # Y as percent (-1.0 to 1.0, 0.0 in the center)
        final_y_pct = -2.0*(((tar_quad.top+target_region.top) / target_y_max) - 0.5)
        final_y_pct = 100 * max(min(final_y_pct, 1.0), -1.0)

        final_yaw_deg = final_x_pct / 100 * (self.hor_fov / 2)  # X in deg (-90.0 to 90.0, 0.0 in the center)
        final_pit_deg = final_y_pct / 100 * (self.ver_fov / 2)  # Y in deg (-90.0 to 90.0, 0.0 in the center)

        # Calc angle in degrees starting at 0 deg at 12 o'clock and increasing clockwise
        # so 3 o'clock is +90° and 9 o'clock is -90°.
        final_roll_deg = 0.0
        if final_x_pct > 0.0:
            final_roll_deg = 90 - degrees(atan(radians(final_pit_deg)/radians(final_yaw_deg)))
        elif final_x_pct < 0.0:
            final_roll_deg = -90 - degrees(atan(radians(final_pit_deg)/radians(final_yaw_deg)))
        elif final_y_pct < 0.0:
            final_roll_deg = 180.0

        # Draw box around region
        if self.debug_overlay:
            border = 10  # border to prevent the box from interfering with future matches
            # Copy compass quad and offset to screen co-ords
            target_to_screen = copy(tar_quad)
            target_to_screen.offset(target_region.left, target_region.top)
            target_with_border = copy(target_to_screen)
            target_with_border.inflate(border, border)

            self.overlay.overlay_rect('target', (target_with_border.left, target_with_border.top), (target_with_border.right, target_with_border.bottom), (0, 255, 0), 2)
            self.overlay.overlay_floating_text('target', f'Tar: {max_val:5.2f} > {scr_reg.target_thresh}', target_with_border.left, target_with_border.top - 45, (0, 255, 0))
            self.overlay.overlay_floating_text('target_occ', f'TarOcc: {maxVal_occ:5.2f} > {scr_reg.target_occluded_thresh}', target_with_border.left, target_with_border.top - 25, (0, 255, 0))
            self.overlay.overlay_floating_text('target_rpy', f'r: {round(final_roll_deg, 2)} p: {round(final_pit_deg, 2)} y: {round(final_yaw_deg, 2)}', target_with_border.left, target_with_border.bottom , (0, 255, 0))
            self.overlay.overlay_paint()

        if self.cv_view:
            try:
                self.draw_match_rect(dst_image, sel_pt, (sel_pt[0]+tar_quad.width, sel_pt[1]+tar_quad.height), (0, 0, 255), 2)
                dim = (int(target_region.width/2), int(target_region.height/2))

                img = cv2.resize(dst_image, dim, interpolation=cv2.INTER_AREA)
                img = cv2.rectangle(img, (0, 0), (1000, 25), (0, 0, 0), -1)
                cv2.putText(img, f'{max_val:5.4f} > {scr_reg.target_thresh:5.2f}', (1, 10), cv2.FONT_HERSHEY_SIMPLEX, 0.4, (255, 255, 255), 1, cv2.LINE_AA)
                cv2.putText(img, f'p: {round(final_pit_deg, 4)} y: {round(final_yaw_deg, 4)}',
                            (1, 25), cv2.FONT_HERSHEY_SIMPLEX, 0.4, (255, 255, 255), 1, cv2.LINE_AA)
                self._cv_preview('target', img)
                #cv2.moveWindow('target', self.cv_view_x, self.cv_view_y+425)
            except Exception as e:
                print("exception in getdest: "+str(e))


        # must be > x to have solid hit, otherwise we are facing wrong way (empty circle)
        # Added max_val ==0 as ML gives any match > 0
        # if max_val == 0 and max_val < scr_reg.target_thresh and maxVal_occ < scr_reg.target_occluded_thresh:
        if max_val > 0.0 or maxVal_occ > 0.0:
            result = {'roll': round(final_roll_deg, 2), 'pit': round(final_pit_deg, 2), 'yaw': round(final_yaw_deg, 2), 'occ': occluded,
                      'afc_conf': maxVal_occ if occluded else max_val, 'afc_widget': widget_match, 'afc_sun':afc_sun,
                      'afc_box_px': (float(tar_quad.width),float(tar_quad.height)),
                      'afc_deg_per_px': (self.hor_fov/max(1,target_x_max),self.ver_fov/max(1,target_y_max)),
                      'afc_zone': activation_geometry(widget_match, (tar_quad.left,tar_quad.top,tar_quad.right,tar_quad.bottom),
                          (target_region.left,target_region.top),self.scr.screen_width,self.scr.screen_height,self.hor_fov,self.ver_fov)}
            if camera is not None:
                x = target_region.left + (tar_quad.left + tar_quad.right) / 2
                y = target_region.top + (tar_quad.top + tar_quad.bottom) / 2
                yaw, pit = camera.angles(x, y)
                result['afc_optics'] = dict(camera.metadata(), yaw=yaw, pitch=pit, diagnostic_only=True)
        else:
            if self.debug_images:
                f = get_timestamped_filename('[get_target_offset] no_target_match', '', 'png')
                cv2.imwrite(f'{self.debug_image_folder}/{f}', dst_image_unfiltered)
            result = None

        return result

    def get_compass_target_offset(self) -> CompassTargetOffset | None:
        self.afc.star_recovery.refresh_check()
        health=self.afc.health
        if health:health.begin("Recognition")
        e=self.afc.early
        performance=self.afc.performance
        critical=not self.fsd_assist_enabled or e.owned or e.recovery or e.refueling or self.afc.star_recovery.active or e.watch_since is not None
        t=performance.before_pair(critical); self.afc.recognition_started=t
        try:
            source=self.scr.capture_source
            generation=source.generation
            result = self._get_compass_target_offset_original()
            if source.generation!=generation:
                # A recovery between compass and target invalidates the pair.
                logger.info('AFC WGC recovery: repeating recognition pair after capture interruption')
                generation=source.generation
                result=self._get_compass_target_offset_original()
                if source.generation!=generation:raise CaptureUnavailable('Repeated WGC interruption during recognition pair')
        finally:
            self.afc.recognition_ms=(monotonic()-t)*1000; self.afc.recognition_started=None
            performance.record("pair",t)
            if health:health.end("Recognition");health.beat("Flight stage")
            if self.afc.recognition_ms>2500 or t-getattr(self.afc,'recognition_log',0)>30:
                self.afc.recognition_log=t
                logger.info('AFC: recognition duration %.1fms',self.afc.recognition_ms)
        e=self.afc.early
        if self.afc.vision.enabled() and self.fsd_assist_enabled and e.positioned and not e.owned and not e.refueling and not e.recovery and not self.afc.star_recovery.active:
            d=e.status();ship=getattr(self.jn,"ship",{});target=ship.get("target")
            if e.safe_flags(d) and target and (d.get("Destination") or {}).get("Name")==target and not d["Flags"]&(FlagsFsdCharging|FlagsFsdJump):
                self.afc.vision.observe_stable(result,(ship.get("cur_star_system"),target,self.speed_demand))
        self.afc.early.publish_zone(result)
        if self.live_vision is not None:
            self.live_vision.publish_decision(result)
        return result

    def _get_compass_target_offset_original(self) -> CompassTargetOffset | None:
        """
        Gets the Navigation and Target offsets and determines the best match between the two.
        @return: A TypedDict representing the compass and/or target information.
        """
        # Check Target and Compass
        started=monotonic()
        try:nav_off1 = self.get_nav_offset(self.scrReg)
        finally:self.afc.performance.record('compass',started)
        self._afc_capture_bad=False
        started=monotonic()
        try:tar_off1 = self.get_target_offset(self.scrReg)
        finally:self.afc.performance.record('target',started)
        # Shadow-only observer consumes the same raw compass reading.
        try:
            from AFCRollShadow import observe_frame
            observe_frame(self,nav_off1 if not self._afc_capture_bad else None)
        except Exception:
            pass
        if self._afc_capture_bad: return None
        if self.afc.active or self.afc.early.owned:
            vision = self.afc.vision.evaluate(nav_off1,tar_off1)
            good = trusted(nav_off1, tar_off1)
            strong_nav = bool(nav_off1 and nav_off1.get('afc_conf',0) >= .6)
            conflict = bool(strong_nav and tar_off1 and not good and not tar_off1['occ'])
            target_good = bool(tar_off1 and not tar_off1['occ'] and tar_off1.get('afc_conf',0) >= .85 and
                               not conflict and not (strong_nav and nav_off1['z'] < 0))
            use_tar = bool(tar_off1 and (good or target_good or
                           (tar_off1['occ'] and nav_off1 and nav_off1['z'] > 0)))
            chosen = tar_off1 if use_tar else nav_off1
            if not chosen:
                return None
            w = tar_off1.get('afc_widget') if tar_off1 else None
            return {'roll': chosen['roll'], 'pit': chosen['pit'], 'yaw': chosen['yaw'],
                    'tar_occ': bool(tar_off1 and tar_off1['occ'] and use_tar),
                    'tar_behind': bool(nav_off1 and nav_off1['z'] < 0 and (strong_nav or not use_tar)),
                    'used_nav': not use_tar, 'used_tar': use_tar,
                    'afc_vision': vision, 'afc_trusted': good, 'afc_conflict': conflict, 'afc_target_good': target_good,
                    'afc_nav_good': bool(strong_nav and nav_off1['z']>0),
                    'afc_nav_conf': nav_off1.get('afc_conf',0) if nav_off1 else 0.,
                    'afc_nav_behind': bool(nav_off1 and nav_off1['z']<0),
                    'afc_nav_yaw': nav_off1['yaw'] if nav_off1 else None,
                    'afc_nav_pit': nav_off1['pit'] if nav_off1 else None,
                    'afc_inside': bool(w and w['inside']), 'afc_widget': w,
                    'afc_zone': tar_off1.get('afc_zone') if tar_off1 else None,
                    'afc_sun': tar_off1.get('afc_sun') if tar_off1 else None,
                    'afc_detail': self.afc.detail, 'afc_gain': self.afc.gain,
                    'afc_accepted': self.afc.data['accepted'], 'afc_rejected': self.afc.data['rejected'],
                    'afc_updates': self.afc.data['updates']}
        if nav_off1 and not tar_off1:
            # Compass detected and not target
            # Try to use the compass data if the target is not visible.
            # self.ap_ckb('log', 'Found Compass only for destination offset.')

            behind = nav_off1['z'] < 0
            result = {'roll': nav_off1['roll'], 'pit': nav_off1['pit'], 'yaw': nav_off1['yaw'],
                      'tar_occ': False, 'tar_behind': behind, 'used_nav': True, 'used_tar': False}
            return result

        elif tar_off1 and not nav_off1:
            # Target detected and not compass
            # self.ap_ckb('log', 'Found Target only for destination offset.')

            occ: bool = tar_off1['occ']
            behind = False
            result = {'roll': tar_off1['roll'], 'pit': tar_off1['pit'], 'yaw': tar_off1['yaw'],
                      'tar_occ': occ, 'tar_behind': behind, 'used_nav': False, 'used_tar': True}
            return result

        elif tar_off1 and nav_off1:
            # Target and Compass detected
            # self.ap_ckb('log', 'Found Compass and Target for destination offset.')

            # See what the error is between compass and target
            roll_err = abs(nav_off1['roll'] - tar_off1['roll'])
            pit_err = abs(nav_off1['pit'] - tar_off1['pit'])
            yaw_err = abs(nav_off1['yaw'] - tar_off1['yaw'])

            # Roll is not useful as a comparison because it goes wild when at p=0, y=0.
            if pit_err > 2.0 or yaw_err > 2.0:
                self.ap_ckb('log', f'Compass-Target error p: {round(pit_err, 2)}deg y: {round(yaw_err, 2)}deg')

            # We are aligned, so define the navigation correction as the current offset.
            # This won't be 100% accurate, but will be within a few degrees.
            if pit_err < 4.0 and yaw_err < 4.0:
                if abs(tar_off1['pit']) < 0.25 and abs(tar_off1['yaw']) < 0.25:
                    self._nav_cor_x = self._nav_cor_x + nav_off1['x']
                    self._nav_cor_y = self._nav_cor_y + nav_off1['y']
                    # print(f"Nav correction: 'x': {self._nav_cor_x}, 'y': {self._nav_cor_y}")

            # Prefer target (will be more accurate). Maybe add some additional logic to this later.
            use_target = True
            if use_target:
                occ: bool = tar_off1['occ']
                behind = nav_off1['z'] < 0
                result = {'roll': tar_off1['roll'], 'pit': tar_off1['pit'], 'yaw': tar_off1['yaw'],
                          'tar_occ': occ, 'tar_behind': behind, 'used_nav': False, 'used_tar': True}
                return result
            else:
                result = {'roll': nav_off1['roll'], 'pit': nav_off1['pit'], 'yaw': nav_off1['yaw'],
                          'tar_occ': False, 'tar_behind': False, 'used_nav': True, 'used_tar': False}
                return result

        else:
            # Neither Target nor Compass detected
            self.ap_ckb('log', 'Found neither Compass nor Target for destination offset.')
            return None

    def sc_disengage_label_up(self, scr_reg) -> bool:
        """ look for messages like "PRESS [J] TO DISENGAGE" or "SUPERCRUISE OVERCHARGE ACTIVE",
         if in this region then return true.
        The aim of this function is to return that a message is there, and then use OCR to determine
        what the message is. This will only use the high CPU usage OCR when necessary."""
        dis_image, (minVal, maxVal, minLoc, maxLoc), match = scr_reg.match_template_in_region('disengage', 'disengage')

        pt = maxLoc

        width = scr_reg.templates.template['disengage']['width']
        height = scr_reg.templates.template['disengage']['height']

        # # Draw box around region
        # reg_rect = scr_reg.reg['disengage']['rect']
        # if self.debug_overlay:
        #     abs_rect = [pt[0] + reg_rect[0], pt[1] + reg_rect[1], pt[0] + reg_rect[0] + width, pt[1] + reg_rect[1] + height]
        #     self.overlay.overlay_rect1('sc_disengage_label_up', abs_rect, (0, 255, 0), 2)
        #     self.overlay.overlay_floating_text('sc_disengage_label_up', f'Match: {maxVal:5.4f} > {scr_reg.disengage_thresh}', abs_rect[0], abs_rect[1] - 25, (0, 255, 0))
        #     self.overlay.overlay_paint()

        if self.cv_view:
            self.draw_match_rect(dis_image, pt, (pt[0] + width, pt[1] + height), (0,255,0), 2)
            dis_image = cv2.rectangle(dis_image, (0, 0), (1000, 25), (0, 0, 0), -1)
            cv2.putText(dis_image, f'{maxVal:5.4f} > {scr_reg.disengage_thresh}', (1, 20), cv2.FONT_HERSHEY_SIMPLEX, 0.4, (255, 255, 255), 1, cv2.LINE_AA)
            self._cv_preview('sc_disengage_label_up', dis_image)

        if maxVal > scr_reg.disengage_thresh:
            return True
        else:
            return False

    def sc_disengage(self, scr_reg) -> bool:
        """ DEPRECATED - Replaced with 'sc_disengage_label_up' and 'sc_disengage_active' using OCR.
        look for the "PRESS [J] TO DISENGAGE" image, if in this region then return true
        """
        dis_image, (minVal, maxVal, minLoc, maxLoc), match = scr_reg.match_template_in_region('disengage', 'disengage')

        pt = maxLoc

        width = scr_reg.templates.template['disengage']['width']
        height = scr_reg.templates.template['disengage']['height']

        # Draw box around region
        if self.debug_overlay:
            abs_rect = scr_reg.reg['disengage']['rect']
            self.overlay.overlay_rect1('sc_disengage', abs_rect, (0, 255, 0), 2)
            self.overlay.overlay_floating_text('sc_disengage', f'Dis: {maxVal:5.4f} > {scr_reg.disengage_thresh}', abs_rect[0], abs_rect[1] - 25, (0, 255, 0))
            self.overlay.overlay_paint()

        if self.cv_view:
            self.draw_match_rect(dis_image, pt, (pt[0] + width, pt[1] + height), (0, 255, 0), 2)
            dis_image = cv2.rectangle(dis_image, (0, 0), (1000, 25), (0, 0, 0), -1)
            cv2.putText(dis_image, f'{maxVal:5.4f} > {scr_reg.disengage_thresh}', (1, 20), cv2.FONT_HERSHEY_SIMPLEX, 0.4, (255, 255, 255), 1, cv2.LINE_AA)
            self._cv_preview('disengage', dis_image)

        if maxVal > scr_reg.disengage_thresh:
            # logger.info("'PRESS [] TO DISENGAGE' detected. Disengaging Supercruise")
            # self.ap_ckb('log+vce', "Disengaging Supercruise")
            return True
        else:
            return False

    def sc_disengage_ocr(self, scr_reg) -> bool:
        """ look for the "SUPERCRUISE OVERCHARGE ACTIVE" text using OCR, if in this region then return true. """
        # Do we have cockpit view? If not, return
        if self.status.get_gui_focus() != GuiFocusNoFocus:
            return False

        image = self.scr.get_screen_region(scr_reg.reg['disengage']['rect'])
        # TODO delete this line when COLOR_RGB2BGR is removed from get_screen()
        image = cv2.cvtColor(image, cv2.COLOR_BGR2RGB)
        mask = scr_reg.capture_region_filtered(self.scr, 'disengage')
        masked_image = cv2.bitwise_and(image, image, mask=mask)
        image = masked_image

        start_time = None
        if self.debug_overlay:
            start_time = time.time()

        # OCR the selected item
        sim_match = 0.35  # Similarity match 0.0 - 1.0 for 0% - 100%)
        sim = 0.0
        health=self.afc.health
        if health:health.begin("OCR / radar")
        started=monotonic()
        try:ocr_textlist = self.ocr.image_simple_ocr(image, 'disengage')
        finally:
            self.afc.performance.record("ocr",started)
            if health:health.end("OCR / radar")
        if ocr_textlist is not None:
            sim = self.ocr.string_similarity(self.locale["PRESS_TO_DISENGAGE_MSG"], str(ocr_textlist))
            logger.info(f"Disengage similarity with {str(ocr_textlist)} is {sim}")

        if sim > sim_match and not self.fsd_assist_enabled and not self.afc.star_recovery.active:
            self.ap_ckb('log+vce', 'Disengage Supercruise')
            self.keys.send('HyperSuperCombination')

        # Draw box around region
        if self.debug_overlay:
            elapsed_time = time.time() - start_time
            abs_rect = scr_reg.reg['disengage']['rect']
            self.overlay.overlay_rect1('sc_disengage_active', abs_rect, (0, 255, 0), 2)
            self.overlay.overlay_floating_text('sc_disengage_active', f'Diseng: {str(ocr_textlist)} ({round(elapsed_time, 4)} Secs)', abs_rect[0], abs_rect[1] - 25, (0, 255, 0))
            self.overlay.overlay_paint()

        if self.cv_view:
            image = cv2.rectangle(image, (0, 0), (1000, 30), (0, 0, 0), -1)
            cv2.putText(image, f'Text: {str(ocr_textlist)}', (1, 10), cv2.FONT_HERSHEY_SIMPLEX, 0.4, (255, 255, 255), 1, cv2.LINE_AA)
            cv2.putText(image, f'Similarity: {sim:5.4f} > {sim_match}', (1, 25), cv2.FONT_HERSHEY_SIMPLEX, 0.4, (255, 255, 255), 1, cv2.LINE_AA)
            self._cv_preview('disengage2', image)

        if sim > sim_match and not self.fsd_assist_enabled and not self.afc.star_recovery.active:
            return True

        return False

    def start_sco_monitoring(self):
        """ Start Supercruise Overcharge Monitoring. This starts a parallel thread used to detect SCO
        until stop_sco_monitoring if called. """
        self._sc_sco_active_loop_enable = True

        if self._sc_sco_active_loop_thread is None or not self._sc_sco_active_loop_thread.is_alive():
            self._sc_sco_active_loop_thread = threading.Thread(target=self._sc_sco_active_loop, daemon=True)
            self._sc_sco_active_loop_thread.start()

    def stop_sco_monitoring(self):
        """ Stop Supercruise Overcharge Monitoring. """
        self._sc_sco_active_loop_enable = False

    def _sc_sco_active_loop(self):
        """ A loop to determine is Supercruise Overcharge is active.
        This runs on a separate thread monitoring the status in the background. """
        while self._sc_sco_active_loop_enable and not self.afc.star_recovery.active:
            # deactivate if not in SC
            if not self.status.get_flag(FlagsSupercruise) and not self._sc_disengage_active:
                self.stop_sco_monitoring()
                break

            start_time = time.time()

            # Try to determine if the disengage/sco text is there
            sc_sco_is_active_ls = self.sc_sco_is_active

            # Check if SCO active in flags
            self.sc_sco_is_active = self.status.get_flag2(Flags2FsdScoActive)

            if self.sc_sco_is_active and not sc_sco_is_active_ls:
                self.ap_ckb('log+vce', "Supercruise Overcharge activated")
            if sc_sco_is_active_ls and not self.sc_sco_is_active:
                self.ap_ckb('log+vce', "Supercruise Overcharge deactivated")

            # Protection if SCO is active
            if self.sc_sco_is_active and self._sc_sco_active_loop_enable and not self.afc.star_recovery.active:
                if self.status.get_flag(FlagsOverHeating):
                    logger.info("SCO Aborting, overheating")
                    self.ap_ckb('log+vce', "SCO Aborting, overheating")
                    self.keys.send('UseBoostJuice')
                elif self.status.get_flag(FlagsLowFuel):
                    logger.info("SCO Aborting, < 25% fuel")
                    self.ap_ckb('log+vce', "SCO Aborting, < 25% fuel")
                    self.keys.send('UseBoostJuice')
                elif self.jn.ship_state()['fuel_percent'] < self.config['FuelThreasholdAbortAP']:
                    logger.info("SCO Aborting, < users low fuel threshold")
                    self.ap_ckb('log+vce', "SCO Aborting, < users low fuel threshold")
                    self.keys.send('UseBoostJuice')

            # Check SC Disengage, but only when not in SC Overcharge
            if not self.sc_sco_is_active:
                # Enable one or the other!
                # self._sc_disengage_active = self.sc_disengage(self.scrReg)

                # if self.sc_disengage_label_up(scr_reg):
                # If active, latch active flag and let it be reset when out of SC
                if not self._sc_disengage_active:
                    if not self.afc.performance.skip_route_ocr():
                        self._sc_disengage_active = self.sc_disengage_ocr(self.scrReg)
            # else:
            #     self._sc_disengage_active = False

            # Sleep upto 1 sec max. If OCR takes > 1 sec, there will be no delay
            elapsed_time = time.time() - start_time
            if elapsed_time < 1.0:
                sleep(1.0 - elapsed_time)

        # Reset disengage latch, in case it was latched.
        self._sc_disengage_active = False

    def undock(self):
        """ Performs menu action to undock from Station """
        # Go to cockpit view
        self.ship_control.goto_cockpit_view()

        # Now we are on initial menu, we go up to top (which is Refuel)
        self.keys.send('UI_Up', repeat=3)

        # down to Auto Undock and Select it...
        self.keys.send('UI_Down')
        self.keys.send('UI_Down')
        self.keys.send('UI_Select')
        self.set_throttle_0(repeat=2)

        # Performs left menu ops to request docking

    def request_docking(self):
        """ Request docking from Nav Panel. """
        self.nav_panel.request_docking()

    def dock(self):
        """ Docking sequence.  Assumes in normal space, will get closer to the Station
        then zero the velocity and execute menu commands to request docking, when granted
        will wait a configurable time for dock.  Perform Refueling and Repair.
        """
        # if not in normal space, give a few more sections as at times it will take a little bit
        if self.jn.ship_state()['status'] != "in_space":
            sleep(3)  # sleep a little longer

        if self.jn.ship_state()['status'] != "in_space":
            logger.error('In dock(), after wait, but still not in_space')

        sleep(5)  # wait 5 seconds to get to 7.5km to request docking
        self.set_throttle_50()

        if self.jn.ship_state()['status'] != "in_space":
            self.set_throttle_0()
            logger.error('In dock(), after long wait, but still not in_space')
            raise Exception('Docking failed (not in space)')

        sleep(12)
        # At this point (of sleep()) we should be < 7.5km from the station.  Go 0 speed
        # if we get docking granted ED's docking computer will take over
        self.set_throttle_0(repeat=2)
        sleep(3)  # Wait for ship to come to stop
        self.ap_ckb('log+vce', "Initiating Docking Procedure")
        # Request docking through Nav panel.
        self.request_docking()
        sleep(1)

        tries = self.config['DockingRetries']
        granted = False
        if self.jn.ship_state()['status'] == "dockinggranted":
            granted = True
        else:
            for i in range(tries):
                if self.jn.ship_state()['no_dock_reason'] == "Distance":
                    self.set_throttle_50()
                    sleep(5)
                    self.set_throttle_0(repeat=2)
                sleep(3)  # Wait for ship to come to stop
                # Request docking through Nav panel.
                self.request_docking()
                self.set_throttle_0(repeat=2)

                sleep(1.5)
                if self.jn.ship_state()['status'] == "dockinggranted":
                    granted = True
                    # Go back to navigation tab
                    # self.request_docking_cleanup()
                    break
                if self.jn.ship_state()['status'] == "dockingdenied":
                    pass

        if not granted:
            self.ap_ckb('log', 'Docking denied: '+str(self.jn.ship_state()['no_dock_reason']))
            logger.warning('Did not get docking authorization, reason:'+str(self.jn.ship_state()['no_dock_reason']))
            raise Exception('Docking failed (Did not get docking authorization)')
        else:
            self.ap_ckb('log+vce', "Docking request granted")
            # allow auto dock to take over
            for i in range(self.config['WaitForAutoDockTimer']):
                sleep(1)
                if self.jn.ship_state()['status'] == "in_station":
                    # go to top item, select (which should be refuel)
                    self.keys.send('UI_Up', hold=3)
                    self.keys.send('UI_Select')  # Refuel
                    sleep(0.5)
                    self.keys.send('UI_Right')  # Repair
                    self.keys.send('UI_Select')
                    sleep(0.5)
                    self.keys.send('UI_Right')  # Ammo
                    self.keys.send('UI_Select')
                    sleep(0.5)
                    self.keys.send("UI_Left", repeat=2)  # back to fuel
                    return

            self.ap_ckb('log', 'Auto dock timer timed out.')
            logger.warning('Auto dock timer timed out. Aborting Docking.')
            raise Exception('Docking failed (Auto dock timer timed out)')

    def is_sun_dead_ahead(self, scr_reg):
        return scr_reg.sun_percent(scr_reg.screen) > 5

    def sun_avoid(self, scr_reg, scooping: bool):
        """ Use to orient the ship to not be pointing right at the Sun
        Checks brightness in the region in front of us, if brightness exceeds a threshold
        then will pitch up until below threshold.
        @param scooping: Are we scooping this star?
        @param scr_reg:
        @return:
        """
        logger.debug('align= avoid sun')

        sleep(0.5)

        # close to core the 'sky' is very bright with close stars, if we are pitch due to a non-scoopable star
        #  which is dull red, the star field is 'brighter' than the sun, so our sun avoidance could pitch up
        #  endlessly. So we will have a fail_safe_timeout to kick us out of pitch up if we've pitch past 110 degrees,
        #  but we'll add 3 more second for pad in case the user has a higher pitch rate than the vehicle can do
        fail_safe_timeout = (120/self.pitchrate)+3
        starttime = time.time()

        # if sun in front of us, then keep pitching up until it is below us
        while self.is_sun_dead_ahead(scr_reg):
            self.afc.star_recovery.check()
            self.keys.send('PitchUpButton', state=1)

            # check if we are being interdicted
            interdicted = self.interdiction_check()
            if interdicted:
                # Continue journey after interdiction
                self.set_throttle_0()

            # if we are pitching more than N seconds break, may be in high density area star area (close to core)
            if (time.time()-starttime) > fail_safe_timeout:
                logger.debug('sun avoid failsafe timeout')
                print("sun avoid failsafe timeout")
                break

        sleep(0.35)                 # up slightly so not to overheat when scooping
        # Some ships heat up too much and need pitch up a little further
        if self.sunpitchuptime > 0.0:
            sleep(self.sunpitchuptime)
        self.keys.send('PitchUpButton', state=0)

        # Some ships run cool so need to pitch down a little if we are scooping
        if scooping and self.sunpitchuptime < 0.0:
            self.keys.send('PitchDownButton', state=1)
            sleep(-1.0 * self.sunpitchuptime)
            self.keys.send('PitchDownButton', state=0)

    def _afc_verify_start_position(self,scr_reg):
        # Only used on the first leg when the original startup skipped star passage.
        e=self.afc.early
        if not e.startup_pending or e.positioned or not self.afc.active or self.afc.auto_recovery.failsafe:return False
        try:
            for i in range(2):
                self.afc.star_recovery.refresh_check()
                ship=self._afc_recovery_context(require_safe=True)
                if not self.scr.capture_source.watchdog_available() or not e.scoop_gate(e.status(),ship) or self.is_sun_dead_ahead(scr_reg):
                    self.afc.log('START POSITION: not confirmed (capture/scoop/star)');return False
                if i==0:sleep(.5)
        except UnsafeRecovery as exc:
            self.afc.log('START POSITION: not confirmed: '+str(exc));return False
        e.positioned=True;e.startup_positioned=True;e.startup_pending=False
        self.afc.log('START POSITION: existing Supercruise position accepted after two cockpit/star checks')
        return True

    def _afc_coarse_ready(self,off):
        if not self.afc.active: return False
        early=self.afc.early
        if early.owned: return True
        if early.progress_handoff():return True
        if early.fine and early.try_start(off): return True
        return self.afc.alignment_ready

    def compass_align(self, scr_reg) -> bool:
        """ Use the compass to find the nav point position when in SC or in space.  Will then perform rotation and
        pitching to put the nav point in the middle of the compass, i.e. target right in front of us.
        @return: True if aligned, else False.
        """
        if not self._is_in_supercruise_or_space():
            logger.error('align=err1, nav_align not in super or space')
            raise Exception('nav_align not in super or space')

        self.ap_ckb('log+vce', 'Compass Align')

        # try multiple times to get aligned.  If the sun is shining on console, this it will be hard to match
        # the vehicle should be positioned with the sun below us via the sun_avoid() routine after a jump
        for ii in range(self.config['NavAlignTries']):
            off = self.get_compass_target_offset()
            if self.afc.early.forced and self.afc.early.check(): return True
            if self.afc.active and self.afc.early.progress_handoff():return True
            if off is None:
                if self.afc.early.watch_since is not None:
                    sleep(.2); continue  # do not reset a hard countdown on missing vision
                self.ap_ckb('log', 'Unable to detect compass. Rolling to new position.')
                # Try rolling if star glare is obscuring the compass
                self.ship_control.roll_clockwise_anticlockwise(90)
                continue

            logger.debug(f"Compass position: yaw: {str(off['yaw'])} pit: {str(off['pit'])}")

            if self._afc_coarse_ready(off) or (self.afc.active and self.afc.aligned(off)):
                return True

            # Reduce the closeness as we are using the target instead of compass
            close = 3.0  # in degrees

            # Check if we are close enough already
            if abs(off['yaw']) < close and abs(off['pit']) < close:
                self.ap_ckb('log', 'Compass Align complete')
                return True

            # Increase the closeness as we are using the compass only
            close = 30.0  # in degrees

            # Roll if the nav point is not directly behind us, or in front of us.
            if ((((-180 + close) < off['yaw'] < (0 - close)) or
                 ((0 + close) < off['yaw'] < (180 - close))) and
                    (((-180 + close) < off['pit'] < (0 - close)) or
                     ((0 + close) < off['pit'] < (180 - close)))):

                # Increase the closeness as we are using the compass only
                close = 8.0  # in degrees

                for i in range(20):
                    # Calc roll time based on nav point location
                    if off is None:
                        self.ap_ckb('log', 'Unable to detect compass.')
                        continue
                    if self._afc_coarse_ready(off):
                        return True
                    if abs(off['roll']) > close and (180 - abs(off['roll']) > close):
                        # Clear the overlays before moving
                        if self.debug_overlay:
                            self.overlay.overlay_remove_rect('compass')
                            self.overlay.overlay_remove_floating_text('compass')
                            self.overlay.overlay_remove_floating_text('nav')
                            self.overlay.overlay_remove_floating_text('nav_beh')
                            self.overlay.overlay_remove_floating_text('compass_rpy')
                            self.overlay.overlay_paint()

                        off = self.ship_control.roll_clockwise_anticlockwise(off['roll'], auto_tune=self.auto_tune_rpy, cur_deg=off['roll'])
                    else:
                        break

            # Reduce the closeness as we are using the target instead of compass
            close = 3.0  # in degrees

            for i in range(20):
                # Calc pitch time based on nav point location
                if off is None:
                    self.ap_ckb('log', 'Unable to detect compass.')
                    continue
                if self._afc_coarse_ready(off):
                    return True
                if abs(off['pit']) > close:
                    # Clear the overlays before moving
                    if self.debug_overlay:
                        self.overlay.overlay_remove_rect('compass')
                        self.overlay.overlay_remove_floating_text('compass')
                        self.overlay.overlay_remove_floating_text('nav')
                        self.overlay.overlay_remove_floating_text('nav_beh')
                        self.overlay.overlay_remove_floating_text('compass_rpy')
                        self.overlay.overlay_paint()

                    off = self.ship_control.pitch_up_down(off['pit'], auto_tune=self.auto_tune_rpy, cur_deg=off['pit'])
                else:
                    break

            for i in range(20):
                # Calc yaw time based on nav point location
                if off is None:
                    self.ap_ckb('log', 'Unable to detect compass.')
                    continue
                if self._afc_coarse_ready(off):
                    return True
                if abs(off['yaw']) > close:
                    # Clear the overlays before moving
                    if self.debug_overlay:
                        self.overlay.overlay_remove_rect('compass')
                        self.overlay.overlay_remove_floating_text('compass')
                        self.overlay.overlay_remove_floating_text('nav')
                        self.overlay.overlay_remove_floating_text('nav_beh')
                        self.overlay.overlay_remove_floating_text('compass_rpy')
                        self.overlay.overlay_paint()

                    off = self.ship_control.yaw_right_left(off['yaw'], auto_tune=self.auto_tune_rpy, cur_deg=off['yaw'])
                else:
                    break

            sleep(.1)
            if off is not None:
                logger.debug(f"Compass position: yaw: {str(off['yaw'])} pit: {str(off['pit'])}")

        # Not aligned
        self.ap_ckb('log+vce', 'Compass Align failed - exhausted all retries')
        self.afc.performance.alignment_failed()
        return False

    def _is_in_supercruise_or_space(self) -> bool:
        """Check if the ship is in supercruise or normal space using both journal state and status.json flags.
        The status.json flags update faster than the journal reader, so we check both to avoid race conditions.
        @return: True if in SC or Space, else False.
        """
        jn_status = self.jn.ship_state()['status']
        if jn_status == 'in_supercruise' or jn_status == 'in_space':
            return True
        if self.status.get_flag(FlagsSupercruise):
            return True
        if (not self.status.get_flag(FlagsDocked) and not self.status.get_flag(FlagsLanded)
                and not self.status.get_flag(FlagsFsdJump) and not self.status.get_flag(FlagsFsdCharging)):
            return True
        return False

    def mnvr_to_target(self, scr_reg):
        self.afc.save_references()
        self.afc.alignment_start=None; self.afc.alignment_pulses=0
        self.afc.begin()
        self.afc.early.begin_leg()
        if self.afc.active and self.fsd_assist_enabled: self.afc.early.watch_begin()
        previous = self.auto_tune_rpy
        if self.afc.active:
            self.auto_tune_rpy = False
        try:
            result=self._mnvr_to_target_base(scr_reg)
            if self.afc.alignment_start is not None and self.fsd_assist_enabled and not self.afc.early.forced and not self.afc.early.recovery:
                try: self.afc.stats.alignment(time.monotonic()-self.afc.alignment_start,self.afc.alignment_pulses,self.current_ship_type)
                except Exception: logger.exception('AFC alignment statistics failed')
            return result
        except StarDrop:
            self.afc.early.watch_stop_signal();raise
        except RecoverableChargeError as exc:
            if self.afc.early.fallback_wait(str(exc)): return
            self.afc.early.watch_end()
            self.afc.early.cancel('alignment interrupted')
            raise
        except BaseException:
            self.afc.early.watch_end()
            self.afc.early.cancel('alignment interrupted')
            raise
        finally:
            # Keep ownership/remaining deadline through jump(); normal jump claims it atomically.
            if not self.fsd_assist_enabled: self.afc.early.watch_end()
            self.afc.alignment_start=None
            self.afc.active = False
            self.afc.early.fine = False
            self.auto_tune_rpy = previous

    def _mnvr_to_target_base(self, scr_reg):
        """ Maneuver to Target using compass then target before performing a jump."""
        logger.debug('mnvr_to_target entered')

        if not self._is_in_supercruise_or_space():
            for _ in range(10):
                sleep(0.5)
                if self._is_in_supercruise_or_space():
                    break
            else:
                logger.error('align() not in sc or space')
                raise Exception('align() not in sc or space')

        self.sun_avoid(scr_reg, scooping=False)
        self._afc_verify_start_position(scr_reg)

        self.afc.alignment_start=time.monotonic()
        self.set_throttle_50()
        self.afc.early.fine = self.afc.active
        self.afc.early.progress_begin()
        res = self.compass_align(scr_reg)
        # Quick calibrate the compass
        # if res:
        #     self.quick_calibrate_compass()

        self.ap_ckb('log+vce', 'Target Align')
        if self.afc.active and self.afc.alignment_ready:
            if not self.afc.early.owned: self.set_throttle_100()
            return
        for i in range(5):
            if self.afc.early.check(): return
            if not self.afc.early.owned: self.set_throttle_50()
            align_res = self.sc_target_align(scr_reg)
            if self.afc.early.forced and self.afc.early.check(): return
            if align_res == ScTargetAlignReturn.Lost:
                if self.afc.early.owned:
                    raise RecoverableChargeError("coarse target lost while charging")
                self.afc.early.fine=self.afc.active
                self.set_throttle_50()
                self.compass_align(scr_reg)  # Compass Align

            elif align_res == ScTargetAlignReturn.Found:
                if not self.afc.early.committed and not self.afc.early.owned:
                    self.set_throttle_100()
                return

            elif align_res == ScTargetAlignReturn.Disengage:
                break

        if self.afc.early.check(): return
        if self.afc.early.fallback_wait('alignment retry limit reached'): return
        logger.error('mnvr_to_target failed 5 times')
        raise Exception('mnvr_to_target failed 5 times')

    def sc_target_align(self, scr_reg) -> ScTargetAlignReturn:
        if self.afc.active:
            self.afc.early.fine = True
            try:
                return self._afc_target_align(scr_reg)
            finally:
                self.afc.early.fine = False
        return self._sc_target_align_base(scr_reg)

    def _afc_target_align(self, scr_reg):
        # All axes share the same latched alignment decision. Choose largest error first.
        close = max(.5, min(1., self.target_align_inner_lim))
        missing = 0
        for _ in range(36):
            early = self.afc.early
            if early.check(): return ScTargetAlignReturn.Found
            if self.afc.alignment_ready: return ScTargetAlignReturn.Found
            if early.progress_handoff():return ScTargetAlignReturn.Found
            if self._sc_disengage_active:
                if early.owned:
                    early.cancel('disengage detected'); raise RuntimeError('AFC disengage during early charge')
                self.stop_sco_monitoring()
                return ScTargetAlignReturn.Disengage
            off = self.get_compass_target_offset()
            if early.forced and early.check(): return ScTargetAlignReturn.Found
            if not off or off['tar_behind'] or off['tar_occ']:
                if early.owned:
                    raise RecoverableChargeError('target lost, behind or occluded during early charge')
                if early.watch_since is not None:
                    if early.fallback_wait('target lost during armed countdown'): return ScTargetAlignReturn.Found
                    sleep(.2); continue
                if off and off['tar_occ']:
                    self.occluded_reposition(scr_reg); return ScTargetAlignReturn.Lost
                missing += 1
                if missing >= 3:
                    if early.fallback_wait('three missing target observations'): return ScTargetAlignReturn.Found
                    return ScTargetAlignReturn.Lost
                sleep(.2); continue
            missing = 0
            if early.try_start(off):
                if early.check(): return ScTargetAlignReturn.Found
                off=self.get_compass_target_offset()
                if not off: continue
            if self.afc.aligned(off): return ScTargetAlignReturn.Found
            if abs(off['yaw']) <= close and abs(off['pit']) <= close:
                sleep(.18); check=self.get_compass_target_offset()
                if (check and not check['tar_behind'] and not check['tar_occ'] and
                    not check.get('afc_conflict') and not off.get('afc_conflict') and
                    check['used_tar']==off['used_tar'] and abs(check['yaw'])<=close and abs(check['pit'])<=close):
                    self.afc.alignment_ready=True
                    self.afc.log('Stable angle alignment; stop ALL corrections')
                    return ScTargetAlignReturn.Found
                continue
            if self.debug_overlay:
                for name in ('compass','target'): self.overlay.overlay_remove_rect(name)
                for name in ('compass','nav','nav_beh','compass_rpy','target','target_occ','target_rpy'):
                    self.overlay.overlay_remove_floating_text(name)
                self.overlay.overlay_paint()
            if abs(off['pit']) >= abs(off['yaw']):
                self.ship_control.pitch_up_down(off['pit'],auto_tune=False,cur_deg=off['pit'])
            else:
                self.ship_control.yaw_right_left(off['yaw'],auto_tune=False,cur_deg=off['yaw'])
            if self.afc.alignment_ready or early.check(): return ScTargetAlignReturn.Found
        if self.afc.early.owned:
            raise RecoverableChargeError('early alignment retry limit')
        self.afc.log('Alignment retry limit reached')
        if self.afc.early.fallback_wait('fine alignment retry limit'): return ScTargetAlignReturn.Found
        return ScTargetAlignReturn.Lost

    def _sc_target_align_base(self, scr_reg) -> ScTargetAlignReturn:
        """ Align to the target, monitoring for disengage and obscured.
        @param scr_reg: The screen region class.
        @return: A string detailing the reason for the method return. Current return options:
            'lost': Lost target
            'found': Target found
            'disengage': Disengage text found
        """
        target_align_compass_mult = 3  # Multiplier to close and target_align_inner_lim when using compass for align.
        target_align_pit_off = 0.25  # In deg. To keep the target above the center line (prevent it going down out of view).

        target_pit = target_align_pit_off
        target_yaw = 0.0

        # Copy locally as we will change the values
        target_align_outer_lim = self.target_align_outer_lim
        target_align_inner_lim = self.target_align_inner_lim

        off = None
        tar_off1: CompassTargetOffset | None = None
        nav_off1 = None
        tar_off2: CompassTargetOffset | None = None
        nav_off2 = None

        # Try to get the target 5 times before quiting
        for i in range(5):
            # Check Target and Compass
            # nav_off1 = self.get_nav_offset(scr_reg)
            tar_off1 = self.get_compass_target_offset()
            if tar_off1:
                # Target detected
                off = tar_off1
                # logger.debug(f"sc_target_align x: {str(off['x'])} y:{str(off['y'])}")
                # Apply offset to keep target above center
                off['pit'] = off['pit'] - target_align_pit_off
                # elif nav_off1:
                #     # Try to use the compass data if the target is not visible.
                #     off = nav_off1
                #     self.ap_ckb('log', 'Using Compass for Target Align')

                # We are using compass align, increase the values as compass is much less accurate
                if off['used_nav']:
                    target_align_outer_lim = target_align_outer_lim * target_align_compass_mult
                    target_align_inner_lim = target_align_inner_lim * target_align_compass_mult
                    target_align_pit_off = target_align_pit_off * target_align_compass_mult

                # Check if Target is now behind us
                if off['tar_behind']:
                    self.ap_ckb('log', 'Target is behind us')
                    return ScTargetAlignReturn.Lost

                # Check if target occluded
                if tar_off1['tar_occ']:
                    self.occluded_reposition(scr_reg)
                    self.ap_ckb('log+vce', 'Target Align')

            # if self.is_destination_occluded(scr_reg):
            #     self.occluded_reposition(scr_reg)
            #     self.ap_ckb('log+vce', 'Target Align')

            # check for SC Disengage
            # if self.sc_disengage_label_up(scr_reg):
            #     if self.sc_disengage_ocr(scr_reg):
            if self._sc_disengage_active:
                # self.ap_ckb('log+vce', 'Disengage Supercruise')
                # self.keys.send('HyperSuperCombination')
                self.stop_sco_monitoring()
                return ScTargetAlignReturn.Disengage

            # Quit loop if we found Target or Compass
            if off:
                break

        # Target could not be found, return
        if tar_off1 is None:
            logger.debug("sc_target_align not finding target")
            self.ap_ckb('log', 'Target Align failed - target not found')
            return ScTargetAlignReturn.Lost

        # We have Target or Compass. Are we close to Target?
        while ((abs(off['yaw']) > target_align_outer_lim) or
               (abs(off['pit']) > target_align_outer_lim)):

            target_align_outer_lim = target_align_inner_lim  # Keep aligning until we are within this lower range.

            # Clear the overlays before moving
            if self.debug_overlay:
                self.overlay.overlay_remove_rect('compass')
                self.overlay.overlay_remove_floating_text('compass')
                self.overlay.overlay_remove_floating_text('nav')
                self.overlay.overlay_remove_floating_text('nav_beh')
                self.overlay.overlay_remove_floating_text('compass_rpy')

                self.overlay.overlay_remove_rect('target')
                self.overlay.overlay_remove_floating_text('target')
                self.overlay.overlay_remove_floating_text('target_occ')
                self.overlay.overlay_remove_floating_text('target_rpy')
                self.overlay.overlay_paint()

            # Calc pitch time based on nav point location
            logger.debug(f"sc_target_align before: pit: {off['pit']} yaw: {off['yaw']} ")

            # p_deg = 0.0
            if abs(off['pit']) > target_align_outer_lim:
                # p_deg = off['pit']
                # self.ship_control.pitch_up_down(p_deg)
                self.ship_control.pitch_up_down(off['pit'], auto_tune=self.auto_tune_rpy, cur_deg=off['pit'])

            # Calc yaw time based on nav point location
            # y_deg = 0.0
            if abs(off['yaw']) > target_align_outer_lim:
                # y_deg = off['yaw']
                # self.ship_control.yaw_right_left(y_deg)
                self.ship_control.yaw_right_left(off['yaw'], auto_tune=self.auto_tune_rpy, cur_deg=off['yaw'])

            # Check Target and Compass
            tar_off2 = self.get_compass_target_offset()
            if tar_off2:
                off = tar_off2
                logger.debug(f"sc_target_align after: pit:{off['pit']} yaw: {off['yaw']} ")
                # Apply offset to keep target above center
                off['pit'] = off['pit'] - target_align_pit_off
            # elif nav_off2:
            #     # Try to use the compass data if the target is not visible.
            #     off = nav_off2
            #     self.ap_ckb('log', 'Using Compass for Target Align')
                # Check if Target is now behind us
                if tar_off2['tar_behind'] < 0:
                    self.ap_ckb('log', 'Target is behind us')
                    return ScTargetAlignReturn.Lost

            if tar_off1 and tar_off2:
                # Check diff from before and after movement
                # TODO - At some point check/increase the RPY if we overshoot?
                pit_delta = tar_off2['pit'] - tar_off1['pit']
                yaw_delta = tar_off2['yaw'] - tar_off1['yaw']

            if tar_off2:
                # Store current offsets
                tar_off1 = tar_off2.copy()

            # Check if target occluded
            if tar_off2 and tar_off2['tar_occ']:
                self.occluded_reposition(scr_reg)
                self.ap_ckb('log+vce', 'Target Align')

            # if self.is_destination_occluded(scr_reg):
            #     self.occluded_reposition(scr_reg)
            #     self.ap_ckb('log+vce', 'Target Align')

            # check for SC Disengage
            # if self.sc_disengage_label_up(scr_reg):
            #     if self.sc_disengage_ocr(scr_reg):
            if self._sc_disengage_active:
                # self.ap_ckb('log+vce', 'Disengage Supercruise')
                # self.keys.send('HyperSuperCombination')
                self.stop_sco_monitoring()
                return ScTargetAlignReturn.Disengage

            # Check if target is outside the target region (behind us) and break loop
            if tar_off2 is None:
                logger.debug("sc_target_align lost target")
                self.ap_ckb('log', 'Target Align failed - lost target.')
                return ScTargetAlignReturn.Lost

        # # We are aligned, so define the navigation correction as the current offset. This won't be 100% accurate, but
        # # will be within a few degrees.
        # if tar_off1 and nav_off1:
        #     self._nav_cor_x = self._nav_cor_x + nav_off1['x']
        #     self._nav_cor_y = self._nav_cor_y + nav_off1['y']
        # elif tar_off2 and nav_off2:
        #     self._nav_cor_x = self._nav_cor_x + nav_off2['x']
        #     self._nav_cor_y = self._nav_cor_y + nav_off2['y']

        # self.ap_ckb('log', 'Target Align complete.')
        return ScTargetAlignReturn.Found

    def occluded_reposition(self, scr_reg):
        """ Reposition is use when the target is occluded by a planet or other.
        We pitch 90 deg down for a bit, then up 90, this should make the target underneath us
        this is important because when we do nav_align() if it does not see the Nav Point
        in the compass (because it is a hollow circle), then it will pitch down, this will
        bring the target into view quickly. """
        self.ap_ckb('log+vce', 'Target occluded, repositioning.')
        self.set_throttle_0()
        self.ship_control.pitch_up_down(-90)

        # Speed away
        self.set_throttle_100()
        sleep(15)

        self.set_throttle_0()
        self.ship_control.pitch_up_down(90)
        self.compass_align(scr_reg)
        self.set_throttle_50()

    def honk(self):
        # Do the Discovery Scan (Honk)

        if self.status.get_flag(FlagsAnalysisMode):
            if self.config['DSSButton'] == 'Primary':
                logger.debug('position=scanning')
                self.keys.send('PrimaryFire', state=1)
            else:
                logger.debug('position=scanning')
                self.keys.send('SecondaryFire', state=1)

            sleep(7)  # roughly 6 seconds for DSS

            # stop pressing the Scanner button
            if self.config['DSSButton'] == 'Primary':
                logger.debug('position=scanning complete')
                self.keys.send('PrimaryFire', state=0)
            else:
                logger.debug('position=scanning complete')
                self.keys.send('SecondaryFire', state=0)
        else:
            self.ap_ckb('log', 'Not in analysis mode. Skipping discovery scan (honk).')

    def logout(self):
        """ Performs menu action to log out of game """
        self.update_ap_status("Logout")
        self.keys.send_key('Down', SCANCODE["Key_Escape"])
        sleep(0.5)
        self.keys.send_key('Up', SCANCODE["Key_Escape"])
        sleep(0.5)
        self.keys.send('UI_Up')
        sleep(0.5)
        self.keys.send('UI_Select')
        sleep(0.5)
        self.keys.send('UI_Select')
        sleep(0.5)
        self.update_ap_status("Idle")

    def position(self, scr_reg, did_refuel=True):
        """ Position() happens after a refuel and performs
            - accelerate past sun
            - perform Discovery scan
            - perform fss (if enabled)
        @param scr_reg:
        @param did_refuel:
        @return:
        """
        logger.debug('position')
        add_time = 12

        self.set_throttle_100()

        self.vce.say("Passing star")

        # Need time to move past Sun, account for slowed ship if refueled
        pause_time = add_time
        if self.config["EnableRandomness"]:
            pause_time = pause_time+random.randint(0, 3)
        # need time to get away from the Sun so heat will dissipate before we use FSD
        self.afc.early.position_wait(pause_time)

        if self.config["ElwScannerEnable"]:
            self.fss_detect_elw(scr_reg)
            if self.config["EnableRandomness"]:
                sleep(random.randint(0, 3))
            sleep(3)
        else:
            self.afc.early.position_wait(5)  # since not doing FSS, need to give a little more time to get away from Sun, for heat

        self.vce.say("Maneuvering")

        logger.debug('position=complete')
        self.afc.early.positioned = True
        self.afc.early.startup_positioned=False;self.afc.early.startup_pending=False
        return True

    def jump(self, scr_reg):
        """ jump() happens after we are aligned to Target
        TODO: nees to check for Thargoid interdiction and their wave that would shut us down,
        if thargoid, then we wait until reboot and continue on.. go back into FSD and align
        @param scr_reg:
        @return:
        """
        self.afc.star_recovery.refresh_check()
        logger.debug('jump')

        self.vce.say("Frameshift Jump")

        # Stop SCO monitoring
        self.stop_sco_monitoring()

        early=self.afc.early
        if self.afc.auto_recovery.failsafe:
            self._afc_recovery_context(require_safe=True)
            if not self.scr.capture_source.watchdog_available():raise CaptureUnavailable('WGC unavailable before failsafe jump')
            if early.owned:raise UnsafeRecovery('Unexpected existing charge during failsafe')
            early.request_normal()  # normal aligned jump only, never hard timeout
        elif not early.owned and self.afc.enabled and self.fsd_assist_enabled and early.positioned and self.afc.options['watchdog_enabled']:
            early.request_normal()
        if early.owned:
            try:
                early.finish()
            except BaseException:
                self.afc.early.cancel('jump wait interrupted')
                raise
            self.afc.star_reference.arm_arrival()
            early.watch_end()
            self.jump_cnt += 1
            self.set_throttle_0(repeat=3)
            sleep(1)
            logger.debug('jump=complete')
            self.start_sco_monitoring()
            return True

        early.watch_end()  # legacy/unpositioned path has no independent FSD sender
        jump_tries = self.config['JumpTries']
        for i in range(jump_tries):

            if self.afc.early.owned:
                return self.jump(scr_reg)
            logger.debug('jump= try:'+str(i))
            if not self._is_in_supercruise_or_space():
                logger.error('Not ready to FSD jump. jump=err1')
                raise Exception('not ready to jump')
            sleep(0.5)
            logger.debug('jump= start fsd')

            # Initiate FSD Jump
            self.keys.send('HyperSuperCombination')

            res = self.status.wait_for_flag_on(FlagsFsdCharging, 5)
            if not res:
                logger.error('FSD failed to charge.')
                continue

            res = self.status.wait_for_flag_on(FlagsFsdJump, 30)
            if not res:
                logger.warning('FSD failure to start jump timeout.')
                if self.afc.enabled and self.status.get_flag(FlagsFsdCharging):
                    raise RuntimeError('FSD still charging after timeout; manual check required')
                self.afc.early.positioned = False
                self.mnvr_to_target(scr_reg)  # attempt realign to target
                continue

            self.afc.star_reference.start_in_jump()
            logger.debug('jump= in jump')
            # Wait for jump to complete. Should never err
            res = self.status.wait_for_flag_off(FlagsFsdJump, 360)
            if not res:
                logger.error('FSD failure to complete jump timeout.')
                continue

            self.afc.star_reference.arm_arrival()
            logger.debug('jump= speed 0')
            self.afc.early.positioned = False
            self.jump_cnt = self.jump_cnt+1
            self.set_throttle_0(repeat=3)  # Let's be triply sure that we set speed to 0% :)
            sleep(1)  # wait 1 sec after jump to allow graphics to stablize and accept inputs
            logger.debug('jump=complete')

            # Start SCO monitoring ready when we drop back to SC.
            self.start_sco_monitoring()

            # We completed the jump
            return True

        logger.error(f'FSD Jump failed {jump_tries} times. jump=err2')
        raise Exception("FSD Jump failure")

        # a set of convience routes to pitch, rotate by specified degress

    def refuel(self, scr_reg):
        """ Check if refueling needed, ensure correct start type. """
        # TODO delete this once refuel_new is proven.
        # Check if we have a fuel scoop
        has_fuel_scoop = self.jn.ship_state()['has_fuel_scoop']

        logger.debug('refuel')
        scoopable_stars = ['F', 'O', 'G', 'K', 'B', 'A', 'M']

        if self.jn.ship_state()['status'] != 'in_supercruise':
            logger.error('refuel=err1')
            return False

        is_star_scoopable = self.jn.ship_state()['star_class'] in scoopable_stars

        # if the sun is not scoopable, then set a low low threshold so we can pick up the dull red
        # sun types.  Since we won't scoop it doesn't matter how much we pitch up
        # if scoopable we know white/yellow stars are bright, so set higher threshold, this will allow us to
        #  mast out the galaxy edge (which is bright) and not pitch up too much and avoid scooping
        if is_star_scoopable == False or not has_fuel_scoop:
            scr_reg.set_sun_threshold(25)
        else:
            scr_reg.set_sun_threshold(125 if self.afc.auto_recovery.failsafe else self.config['SunBrightThreshold'])

        # Lets avoid the sun, shall we
        self.vce.say("Avoiding star")
        self.update_ap_status("Avoiding star")
        self.ap_ckb('log', 'Avoiding star')
        self.sun_avoid(scr_reg, scooping=True)

        if self.jn.ship_state()['fuel_percent'] < self.config['RefuelThreshold'] and is_star_scoopable and has_fuel_scoop:
            logger.debug('refuel= start refuel')
            self.vce.say("Refueling")
            self.ap_ckb('log', 'Refueling')
            self.update_ap_status("Refueling")

            # mnvr into position
            self.set_throttle_100()
            sleep(5)
            self.set_throttle_50()
            sleep(1.7)
            self.set_throttle_0(repeat=3)

            self.refuel_cnt += 1

            # The log will not reflect a FuelScoop until first 5 tons filled, then every 5 tons until complete
            # if we don't scoop first 5 tons with 40 sec break, since not scooping or not fast enough or not at all, then abort
            startime = time.time()
            while not self.jn.ship_state()['is_scooping'] and not self.jn.ship_state()['fuel_percent'] == 100:
                # check if we are being interdicted
                interdicted = self.interdiction_check()
                if interdicted:
                    # Continue journey after interdiction
                    self.set_throttle_0()

                if (time.time() - startime) > int(self.config['FuelScoopTimeOut']):
                    self.vce.say("Refueling abort, insufficient scooping")
                    return False

            logger.debug('refuel= wait for refuel')

            # We started fueling, so lets give it another timeout period to fuel up
            startime = time.time()
            while not self.jn.ship_state()['fuel_percent'] == 100:
                self.afc.star_recovery.check()
                # check if we are being interdicted
                interdicted = self.interdiction_check()
                if interdicted:
                    # Continue journey after interdiction
                    self.set_throttle_0()

                if ((time.time()-startime) > int(self.config['FuelScoopTimeOut'])):
                    self.vce.say("Refueling abort, insufficient scooping")
                    return True
                sleep(1)

            logger.debug('refuel=complete')
            return True

        elif is_star_scoopable == False:
            self.ap_ckb('log', 'Skip refuel - not a fuel star')
            logger.debug('refuel= needed, unsuitable star')
            self.ship_control.pitch_up_down(20)
            return False

        elif self.jn.ship_state()['fuel_percent'] >= self.config['RefuelThreshold']:
            self.ap_ckb('log', 'Skip refuel - fuel level okay')
            logger.debug('refuel= not needed')
            return False

        elif not has_fuel_scoop:
            self.ap_ckb('log', 'Skip refuel - fuel scoop not yet determined' if has_fuel_scoop is None else 'Skip refuel - no fuel scoop fitted')
            logger.debug('Fuel scoop not confirmed: %s', has_fuel_scoop)
            self.ship_control.pitch_up_down(20)
            return False

        else:
            self.ship_control.pitch_up_down(15)  # if not refueling pitch up somemore so we won't heat up
            return False

    def refuel_new(self, scr_reg):
        try:
            self.afc.star_recovery.check()
            return self._refuel_new_base(scr_reg)
        finally:
            if self.afc.early.refueling:
                self.afc.early.end_refuel()

    def _refuel_new_base(self, scr_reg):
        """ Check if refueling needed, ensure correct start type. """
        # Check if we have a fuel scoop
        has_fuel_scoop = self.jn.ship_state()['has_fuel_scoop']

        logger.debug('refuel')
        scoopable_stars = ['F', 'O', 'G', 'K', 'B', 'A', 'M']

        if self.jn.ship_state()['status'] != 'in_supercruise':
            logger.error('refuel=err1')
            return False

        is_star_scoopable = self.jn.ship_state()['star_class'] in scoopable_stars

        # if the sun is not scoopable, then set a low low threshold so we can pick up the dull red
        # sun types.  Since we won't scoop it doesn't matter how much we pitch up
        # if scoopable we know white/yellow stars are bright, so set higher threshold, this will allow us to
        #  mast out the galaxy edge (which is bright) and not pitch up too much and avoid scooping
        if is_star_scoopable == False or not has_fuel_scoop:
            scr_reg.set_sun_threshold(25)
        else:
            scr_reg.set_sun_threshold(125 if self.afc.auto_recovery.failsafe else self.config['SunBrightThreshold'])

        # Conditions to avoid refueling
        avoid_star = False
        if not is_star_scoopable:
            self.ap_ckb('log', 'Skip refuel - not a fuel star')
            avoid_star = True

        elif (self.jn.ship_state()['fuel_percent'] == 100 or
                self.jn.ship_state()['fuel_percent'] >= self.config['RefuelThreshold']):
            self.ap_ckb('log', 'Skip refuel - fuel level okay')
            avoid_star = True

        elif not has_fuel_scoop:
            self.ap_ckb('log', 'Skip refuel - fuel scoop not yet determined' if has_fuel_scoop is None else 'Skip refuel - no fuel scoop fitted')
            avoid_star = True

        # Check if we are avoiding this star
        if avoid_star:
            # Let's avoid the star, shall we
            self.update_ap_status("Avoiding star")
            self.ap_ckb('log+vce', 'Avoiding star')

            # Avoid star
            self.sun_avoid(scr_reg, scooping=False)
            # Move and additional 20 deg up to avoid scooping
            self.ship_control.pitch_up_down(20)
            return False

        # Continue refueling operation
        self.afc.early.start_refuel()
        self.ap_ckb('log+vce', 'Preparing for refuel')
        self.update_ap_status("Preparing for refuel")
        # Avoid star
        self.sun_avoid(scr_reg, scooping=True)

        # mnvr into position
        self.set_throttle_100()
        sleep(5)
        self.set_throttle_50()
        sleep(1.7)
        self.set_throttle_0(repeat=3)

        self.refuel_cnt += 1

        # A fresh game flag confirms acquisition; the configured timeout remains
        # a bounded initial wait. Never interpret a missing Status.json as clear.
        startime = monotonic()
        while True:
            self.afc.star_recovery.refresh_check()
            d=self.afc.early.status()
            ship=self.jn.ship_state()
            if fuel_full(d,ship):
                self.ap_ckb('log', 'Refueling complete')
                self.ship_control.pitch_up_down(20)
                return True
            if d and d['Flags']&FlagsScoopingFuel:
                break
            if self.interdiction_check():
                self.set_throttle_0()
            if monotonic()-startime>=int(self.config['FuelScoopTimeOut']):
                logger.info('AFC refuel: acquisition timeout; no confirmed scoop')
                self.vce.say("Refueling abort, insufficient scooping")
                return False
            sleep(.25)

        logger.debug('refuel=refueling')
        self.ap_ckb('log+vce', 'Refueling')
        self.update_ap_status("Refueling")
        progress=ScoopProgress(monotonic(),self.config['FuelScoopTimeOut'],d,ship)
        while True:
            self.afc.star_recovery.check()
            if self.interdiction_check():
                self.set_throttle_0()
            d=self.afc.early.status()
            ship=self.jn.ship_state()
            outcome=progress.observe(monotonic(),d,ship)
            if outcome!='wait':
                logger.info('AFC refuel: %s; fuel=%s/%s; journal=%s; status_scoop=%s',
                            outcome,progress.best,ship.get('fuel_capacity'),ship.get('is_scooping'),
                            None if d is None else bool(d['Flags']&FlagsScoopingFuel))
                if outcome=='full':
                    self.ap_ckb('log', 'Refueling complete')
                else:
                    self.ap_ckb('log', 'Refueling incomplete: '+outcome)
                    self.vce.say("Refueling abort, insufficient scooping")
                self.ship_control.pitch_up_down(20)
                return True
            sleep(1)

    def waypoint_undock_seq(self):
        self.update_ap_status("Executing Undocking/Launch")

        # Store current location (on planet or in space)
        on_planet = self.status.get_flag(FlagsHasLatLong)
        on_orbital_construction_site = self.jn.ship_state()['exp_station_type'] == StationType.SpaceConstructionDepot
        fleet_carrier = self.jn.ship_state()['exp_station_type'] == StationType.FleetCarrier
        squadron_fleet_carrier = self.jn.ship_state()['exp_station_type'] == StationType.SquadronCarrier
        starport_outpost = not on_planet and not on_orbital_construction_site and not fleet_carrier and not squadron_fleet_carrier

        # Leave starport or planetary port
        if not on_planet:
            # Check that we are docked
            if self.status.get_flag(FlagsDocked):
                # Check if we have an advanced docking computer
                if not self.jn.ship_state()['has_adv_dock_comp']:
                    self.ap_ckb('log', "Unable to undock. Advanced Docking Computer not confirmed.")
                    logger.warning('Unable to undock. Advanced Docking Computer not confirmed.')
                    raise Exception('Unable to undock. Advanced Docking Computer not confirmed.')

                # Undock from station
                self.undock()

                # need to wait until undock complete, that is when we are back in_space
                # TODO - This maybe an FDEV error. On leaving a FC, no music was played so the journal never logged that we went into space.
                while self.jn.ship_state()['status'] != 'in_space':
                    sleep(1)

                # If we are on a Fleet Carrier/Squadron Carrier we will pitch up 90 deg and fly away to avoid planet
                if fleet_carrier or squadron_fleet_carrier:
                    self.ap_ckb('log+vce', 'Maneuvering')
                    # The pitch rates are defined in SC, not normal flights, so bump this up a bit
                    self.ship_control.pitch_up_down(self.config['FCDepartureAngle'])

                    self.update_ap_status("Undock Complete, accelerating")

                    # Engage Supercruise
                    self.sc_engage(True)

                    # Wait the configured time before continuing
                    self.ap_ckb('log', 'Flying for configured FC departure time.')
                    sleep(self.config['FCDepartureTime'])

                # If we are on an Orbital Construction Site we will need to pitch up 90 deg to avoid crashes
                if on_orbital_construction_site:
                    self.ap_ckb('log+vce', 'Maneuvering')
                    # The pitch rates are defined in SC, not normal flights, so bump this up a bit
                    self.ship_control.pitch_up_down(self.config['OCDepartureAngle'])

                if starport_outpost or on_orbital_construction_site:
                    # In space (launched from starport or outpost etc.) OR construction site
                    self.update_ap_status("Undock Complete, accelerating")

                    # Engage Supercruise
                    self.sc_engage(True)

        elif on_planet:
            # Check if we are on a landing pad (docked), or landed on the planet surface
            if self.status.get_flag(FlagsDocked):
                # We are on a landing pad (docked)
                # Check if we have an advanced docking computer
                if not self.jn.ship_state()['has_adv_dock_comp']:
                    self.ap_ckb('log', "Unable to undock. Advanced Docking Computer not confirmed.")
                    logger.warning('Unable to undock. Advanced Docking Computer not confirmed.')
                    raise Exception('Unable to undock. Advanced Docking Computer not confirmed.')

                # Undock from port
                self.undock()

                # need to wait until undock complete, that is when we are back in_space
                while self.jn.ship_state()['status'] != 'in_space':
                    sleep(1)
                self.update_ap_status("Undock Complete, accelerating")

            elif self.status.get_flag(FlagsLanded):
                # We are on planet surface (not docked at planet landing pad)
                # Hold UP for takeoff
                self.keys.send('UpThrustButton', hold=6)
                self.keys.send('LandingGearToggle')
                self.update_ap_status("Takeoff Complete, accelerating")

            # Undocked or off the surface, so leave planet
            self.set_throttle_50()
            # Wait for throttle to take effect.
            sleep(2.0)

            # The pitch rates are defined in SC, not normal flights, so bump this up a bit
            self.ship_control.pitch_up_down(90)

            # Engage Supercruise
            self.sc_engage(True)

            # Enable SCO. If SCO not fitted, this will do nothing.
            self.keys.send('UseBoostJuice')

            # Wait until out of orbit.
            res = self.status.wait_for_flag_off(FlagsHasLatLong, timeout=60)  # This takes too long to update
            # TODO - wait_for_flag_off(FlagsHasLatLong) takes too long when SCO is active and sends us far from the
            #  planet which is not useful when we are doing exobiology stuff and want to go back to the planet.
            #  The below tries to help do this, but is not very effective. Maybe another flag would be useful?
            # dly = self.config['PlanetDepartureSCOTime']
            # if dly > 0.0:
            #     sleep(dly)

            # TODO - do we need to check if we never leave orbit?

            # Disable SCO. If SCO not fitted, this will do nothing.
            self.keys.send('UseBoostJuice')

    def sc_engage(self, boost: bool) -> bool:
        """ Engages supercruise, then returns us to 50% speed, unless we are in SC already.
        """
        # Check if we are already in SC
        if self.status.get_flag(FlagsSupercruise):
            # Start SCO monitoring
            self.start_sco_monitoring()
            return True

        self.set_throttle_100()

        # While Mass Locked, keep boosting.
        while self.status.get_flag(FlagsFsdMassLocked):
            if boost:
                self.keys.send('UseBoostJuice')
            sleep(1)

        # Engage Supercruise
        self.keys.send('Supercruise')

        # Start SCO monitoring
        self.start_sco_monitoring()

        # Wait for jump to supercruise, keep boosting.
        while not self.status.get_flag(FlagsFsdJump):
            if boost:
                self.keys.send('UseBoostJuice')
            sleep(1)

        # Wait for supercruise
        self.status.wait_for_flag_on(FlagsSupercruise, timeout=30)

        # Revert to 50%
        self.set_throttle_50()

        return True

    def waypoint_assist(self, keys, scr_reg):
        """ Processes the waypoints, performing jumps and sc assist if going to a station
        also can then perform trades if specific in the waypoints file."""
        self.waypoint.waypoint_assist(keys, scr_reg)

    def jump_to_system(self, scr_reg) -> bool:
        """ Jumps to the currently targeted system. Returns True if we successfully travel there, else False. """
        # Disabled the below because when docking, after a system was selected, the status file did not update, so the
        # current status was never updated.
        # # Current in game destination
        # status = self.status.get_cleaned_data()
        # destination_body = status['Destination_Body']  # The body number (0 for prim star)
        # destination_name = status['Destination_Name']  # The system/body/station/settlement name
        #
        # # Check we have a route and that we have a destination to a star (body 0).
        # # We can have one without the other.
        # if destination_body != 0 or destination_name == "":
        #     self.ap_ckb('log', "A valid destination system is not selected.")
        #     return False

        # Check if the current nav route is to the target system
        last_nav_route_sys = self.nav_route.get_last_system().upper()
        if last_nav_route_sys == '':
            self.ap_ckb('log', "A valid destination system is not selected.")
            return False

        # if we are starting the waypoint docked at a station, we need to undock first
        if self.status.get_flag(FlagsDocked) or self.status.get_flag(FlagsLanded):
            self.waypoint_undock_seq()

        # Ensure we are in supercruise
        self.sc_engage(False)

        # Route sent...  FSD Assist to that destination
        fin = self.fsd_assist(scr_reg)
        if fin == FSDAssistReturn.Failed:
            return False

        return True

    def supercruise_to_station(self, scr_reg, station_name: str) -> bool:
        """ Supercruise to the specified target, which may be a station, FC, body, signal source, etc.
        Returns True if we travel successfully travel there, else False. """
        # If waypoint file has a Station Name associated then attempt targeting it
        self.update_ap_status(f"Targeting Station: {station_name}")
        # res = self.nav_panel.lock_destination(station_name)
        # if not res:
        #    return False

        # if we are starting the waypoint docked at a station, we need to undock first
        if self.status.get_flag(FlagsDocked) or self.status.get_flag(FlagsLanded):
            self.waypoint_undock_seq()

        # Ensure we are in supercruise
        self.sc_engage(False)

        # Successful targeting of Station, lets go to it
        sleep(3)  # Wait for compass to stop flashing blue!
        if self.have_destination(scr_reg):
            self.ap_ckb('log', " - Station: " + station_name)
            self.update_ap_status(f"SC to Station: {station_name}")
            self.sc_assist(scr_reg)
        else:
            self.ap_ckb('log', f" - Could not target station: {station_name}")
            return False

        return True

    def fsd_assist(self, scr_reg) -> FSDAssistReturn:
        """ FSD Route Assist. Jumps repeatedly to the destination system then returns.
        @return: True when arrived in system and no in-system target exists. False when
        arrived in system and an in-system target does exist."""
        # TODO - can we enable this? Seems like a better way
        # nav_route_parser = NavRouteParser()
        self.afc.early.positioned = False
        self.afc.early.startup_positioned=False;self.afc.early.startup_pending=False
        self.afc.early.reset_scoop()
        if self.afc.early.owned and not self.afc.early.reconcile_arrived_ownership():
            raise RuntimeError('AFC previous FSD ownership unresolved; restart only after manually checking the ship')
        logger.debug('self.jn.ship_state='+str(self.jn.ship_state()))

        resumed=getattr(self,'alpha_resume',None)
        self.alpha_resume=None
        if resumed:
            from AFC2Mission import valid,restore,atomic
            from pathlib import Path
            session=Path(os.environ["AFC_ALPHA_CONTROL_SESSION"])
            record=resumed["record"];kind=resumed["kind"]
            try:
                from AFC2Control import owns,command
                if not owns() or not command('focus') or not valid(self.afc.early.status(),self.jn.ship_state(),record,kind):
                    raise UnsafeRecovery("Live route changed before takeover")
                if not self.scr.capture_source.watchdog_available():raise CaptureUnavailable("Capture unavailable")
                restore(self,record,kind)
                if kind=='cold':self.set_throttle_0(repeat=3)
                self.speed_demand='SCSpeed0'
                self.afc.log("AFC2: "+kind+" handover route resumed")
                atomic(session/"resume-result.json",{"token":resumed["token"],"result":"resumed","at":time.time()})
            except Exception as exc:
                atomic(session/"resume-result.json",{"token":resumed["token"],"result":"refused","reason":str(exc)})
                return FSDAssistReturn.Failed
        if self.fsd_assist_enabled and self.afc.stats.snapshot()['active']:
            route_started=self.afc.stats.route_started
        else:
            route_started=time.time(); self.afc.stats.start_route(); self.afc.stats.set_active(True)
        self._eta=0; self._str_eta="--:--:--"

        # TODO - can we enable this? Seems like a better way
        # if nav_route_parser.get_last_system() is not None:
        if self.jn.ship_state()['target']:
            # if we are starting the waypoint docked at a station, we need to undock first
            if self.status.get_flag(FlagsDocked) or self.status.get_flag(FlagsLanded):
                self.update_overlay()
                self.waypoint_undock_seq()

        # If we are already in supercruise (e.g. manual restart), check if the sun is ahead
        # and perform the same post-jump sequence: refuel (which includes sun_avoid with
        # correct brightness threshold), then position to fly past the star
        # TODO - Add this to SC Assist and Waypoint Assist?
        try:
            if resumed and resumed["kind"]=="warm":
                self.start_sco_monitoring()
                self._afc_post_arrival(scr_reg)
            elif self._is_in_supercruise_or_space() and self.is_sun_dead_ahead(scr_reg):
                refueled = self.refuel_new(scr_reg)
                self.update_ap_status("Maneuvering")
                self.position(scr_reg, refueled)
            elif self._is_in_supercruise_or_space():
                self.afc.early.startup_pending=True
        except StarDrop:
            self.afc.star_recovery.run(scr_reg)

        # Keep jumping as long as there is a system to jump to.
        # TODO - can we enable this? Seems like a better way
        # while nav_route_parser.get_last_system() is not None:
        while self.jn.ship_state()['target']:
            try:
                self.afc.star_recovery.check()
                self._afc_route_leg(scr_reg,route_started)
                if getattr(self,'alpha_retire',False):return FSDAssistReturn.Handover
            except StarDrop:
                self.afc.star_recovery.run(scr_reg)
                continue
            if self.jn.ship_state()['fuel_percent'] < self.config['FuelThreasholdAbortAP']:
                self.ap_ckb('log', "AP Aborting, low fuel")
                self.vce.say("AP Aborting, low fuel")
                return FSDAssistReturn.Failed

        sleep(2)  # wait until screen stabilizes from possible last positioning

        # if there is no destination defined, we are done
        if not self.have_destination(scr_reg):
            self.set_throttle_0()
            self.ap_ckb('log+vce', f"Destination reached, distance jumped:"+str(int(self.total_dist_jumped))+" lightyears")
            if self.config["AutomaticLogout"]:
                sleep(5)
                self.logout()
            return FSDAssistReturn.Complete
        else:
            self.set_throttle_100()
            self.ap_ckb('log+vce', "System reached, preparing for supercruise")
            sleep(1)
            return FSDAssistReturn.Partial

    def _afc_route_leg(self,scr_reg,route_started):
        self.update_overlay()
        test=self.afc.fault_test;early=self.afc.early
        if test.pending() and early.positioned and not early.owned and not self.afc.auto_recovery.failsafe and not self.afc.star_recovery.active and self.afc.options['auto_recovery_limit']>0:
            try:self._afc_recovery_context(require_safe=True)
            except UnsafeRecovery:pass
            else:
                if not self.jn.ship_state().get('is_scooping') and test.consume():
                    self.afc.log('FAULT TEST: one simulated capture loss at safe route boundary')
                    raise CaptureUnavailable('FAULT TEST: simulated capture unavailable')

        if self.jn.ship_state()['status'] == 'in_space' or self.jn.ship_state()['status'] == 'in_supercruise':
            self.update_ap_status("Align")
            leg=self.jn.ship_state(); leg_origin=leg.get('cur_star_system'); leg_target=leg.get('target')

            self.mnvr_to_target(scr_reg)

            self.update_ap_status("Jump")

            self.jump(scr_reg)
            ship=self.jn.ship_state()
            # A requested handover needs the actual FSDJump event, not the
            # timing of the statistics collector or a single journal sample.
            request=self._afc_pending_warm()
            if request and leg_origin!=leg_target and leg_target:
                end=monotonic()+3.
                while ship.get("cur_star_system")!=leg_target and monotonic()<end and self.fsd_assist_enabled and not self.terminate:
                    if not self._afc_pending_warm():break
                    sleep(.10);ship=self.jn.ship_state()
            arrived=self.afc.stats.arrival(ship,leg_origin,leg_target,route_started)
            if arrived:
                self.afc.star_reference.capture(ship)
                self.afc.performance.confirmed_arrival(ship,self.afc.stats)
                if self.afc.auto_recovery.arrived():self._afc_restore_recovery_settings()
            self.total_dist_jumped += ship['dist_jumped']
            from EDAPFlightStats import duration
            estimate=self.afc.eta.estimate(self,self.afc.stats.snapshot(),ship,force=True)
            remaining=estimate['remaining']; avg=estimate['average']
            self.total_jumps=self.jump_cnt+remaining if remaining is not None else self.jump_cnt
            self._eta=estimate['seconds'] or 0
            self._str_eta=duration(estimate['seconds'],hours=True)
            self.update_overlay()
            self.ap_ckb('jumpcount', f"Dist: {self.total_dist_jumped:,.1f}ly  Jumps: {self.jump_cnt} / {self.total_jumps if remaining is not None else '?'}  @{round(avg) if avg else '?'}s/j  Fu#: {self.refuel_cnt} ETA: {self._str_eta}")
            self.ap_ckb('log','ETA (to System): '+self._str_eta+' | '+estimate['state'])

            confirmed=bool(leg_target and leg_origin!=leg_target and ship.get("cur_star_system")==leg_target and ship.get("afc_arrival_epoch"))
            if confirmed and self._afc_warm_boundary():return
            if request and not confirmed:
                from AFC2Mission import progress
                progress(os.environ["AFC_ALPHA_CONTROL_SESSION"],request["token"],"WAIT_BOUNDARY","Arrival journal not confirmed; retry next jump")
            self._afc_post_arrival(scr_reg)

    def _afc_pending_warm(self):
        if not os.environ.get("AFC_ALPHA_CONTROL_SESSION") or not self.fsd_assist_enabled or self.terminate:return None
        from AFC2Control import read
        from pathlib import Path
        request=read(Path(os.environ["AFC_ALPHA_CONTROL_SESSION"])/"request.json")
        if request.get("kind")=="warm" and request.get("mode")=="FSD" and time.time()<request.get("deadline",0):
            return request
        return None

    def _afc_warm_boundary(self):
        """At verified arrival, allow a bounded journal/status synchronization window."""
        request=self._afc_pending_warm()
        if not request:return False
        from AFC2Control import read,atomic,owns
        from AFC2Mission import valid,snapshot,validation_reason,progress
        from pathlib import Path
        session=Path(os.environ["AFC_ALPHA_CONTROL_SESSION"])
        end=monotonic()+4.
        reason=""
        while True:
            current=self._afc_pending_warm()
            if not current or current["token"]!=request["token"] or not owns():return False
            if self.afc.early.owned or self.afc.star_recovery.active or self.afc.auto_recovery.failsafe:
                reason="FSD or recovery routine owns flight";break
            record=snapshot(self)
            reason=validation_reason(record["status"],record["ship"],record)
            if not reason and self.speed_demand!='SCSpeed0':
                # Only request zero after live flags and route have been verified.
                self.set_throttle_0()
                if self.speed_demand!='SCSpeed0':reason="Zero throttle not established"
            if not reason:break
            progress(session,request["token"],"WAIT_BOUNDARY",reason)
            if monotonic()>=end:break
            sleep(.15)
        if reason:
            progress(session,request["token"],"WAIT_BOUNDARY",reason+"; retry next jump")
            self.afc.log("AFC2 warm deferred: "+reason)
            return False
        self.stop_sco_monitoring()
        self.afc.early.watch_stop_signal()
        for worker in (self.afc.early.watch_thread,self._sc_sco_active_loop_thread,self.honk_thread):
            if worker and worker is not threading.current_thread() and worker.is_alive():
                worker.join(.75)
                if worker.is_alive():
                    progress(session,request["token"],"WAIT_BOUNDARY","Control thread still running: "+worker.name)
                    self.afc.log("AFC2 warm deferred: control thread still running "+worker.name)
                    self.start_sco_monitoring();return False
        if not self.fsd_assist_enabled:return False
        self.keys.release_all_keys()
        record=snapshot(self,include_learning=True)
        reason=validation_reason(record["status"],record["ship"],record)
        if reason:
            progress(session,request["token"],"WAIT_BOUNDARY",reason)
            self.afc.log("AFC2 warm deferred after quiesce: "+reason)
            self.start_sco_monitoring();return False
        progress(session,request["token"],"BOUNDARY","Verified arrival; waiting for target acceptance")
        self.afc.log("AFC2: warm checkpoint ready")
        atomic(session/"boundary.json",{"token":request["token"],"record":record})
        deadline=monotonic()+12
        while monotonic()<deadline and self.fsd_assist_enabled and not self.terminate:
            decision=read(session/"decision.json")
            if decision.get("token")==request["token"]:
                if decision.get("action")=="retire":
                    self.alpha_retire=True;self.alpha_handover_request=None
                    return True
                if decision.get("action")=="cancel":break
            if not owns():
                self.alpha_retire=True;self.alpha_handover_request=None
                return True
            sleep(.05)
        # Revoke any stale boundary before resuming the old route.
        atomic(session/"boundary.json",{"token":request["token"],"cancelled":True})
        progress(session,request["token"],"WAIT_BOUNDARY","Checkpoint expired or cancelled; source continues")
        self.alpha_handover_request=None
        if not owns():
            self.alpha_retire=True;return True
        self.start_sco_monitoring()
        return False

    def _afc_post_arrival(self,scr_reg):
        self.honk_thread = threading.Thread(target=self.honk, daemon=True)
        self.honk_thread.start()
        off = self.get_compass_target_offset()
        if off:
            self.ship_control.roll_clockwise_anticlockwise(off['roll'], auto_tune=self.auto_tune_rpy, cur_deg=off['roll'])
        self.afc.early.reset_scoop()
        refueled = self.refuel_new(scr_reg)
        self.update_ap_status("Maneuvering")
        self.position(scr_reg, refueled)


    def sc_assist(self, scr_reg, do_docking=True):
        """ Supercruise Assist loop to travel to target in system and perform autodock.
        """
        logger.debug("Entered sc_assist")

        # Goto cockpit view
        self.ship_control.goto_cockpit_view()

        align_failed = False
        # see if we have a compass up, if so then we have a target
        if not self.have_destination(scr_reg):
            self.ap_ckb('log', "Quiting SC Assist - Compass not found. Rotate ship and try again.")
            logger.debug("Quiting sc_assist - compass not found")
            return
        # else:
        #     # Quick calibrate the compass
        #     self.quick_calibrate_compass()

        # if we are starting the waypoint docked at a station or landed, we need to undock/takeoff first
        if self.status.get_flag(FlagsDocked) or self.status.get_flag(FlagsLanded):
            self.update_overlay()
            self.waypoint_undock_seq()

        # Ensure we are in supercruise
        self.sc_engage(False)
        self.jn.ship_state()['interdicted'] = False

        # Ensure we are 50%, don't want the loop of shame
        # Align Nav to target
        self.set_throttle_50()
        res = self.compass_align(scr_reg)  # Compass Align

        self.ap_ckb('log+vce', 'Target Align')
        self.set_throttle_50()
        align_res = self.sc_target_align(scr_reg)

        # Loop forever keeping tight align to target, until we get SC Disengage popup
        while True:
            sleep(0.05)
            if (self.jn.ship_state()['status'] == 'in_supercruise' or self.status.get_flag(FlagsSupercruise) or
                    self._sc_disengage_active):
                # Align and stay on target. If false is returned, we have lost the target behind us.
                # self.set_speed_50()
                align_res = self.sc_target_align(scr_reg)
                if align_res == ScTargetAlignReturn.Lost:
                    # Continue ahead before aligning to prevent us circling the target
                    # self.set_speed_100()
                    sleep(10)
                    self.set_throttle_50()
                    self.compass_align(scr_reg)  # Compass Align

                elif align_res == ScTargetAlignReturn.Found:
                    pass

                elif align_res == ScTargetAlignReturn.Disengage:
                    break

            elif self.status.get_flag2(Flags2GlideMode):
                # Gliding - wait to complete
                logger.debug("Gliding")
                self.status.wait_for_flag2_off(Flags2GlideMode, 30)
                break
            else:
                # if we dropped from SC, then we rammed into planet
                logger.debug("No longer in supercruise")
                align_failed = True
                break

            # check if we are being interdicted
            interdicted = self.interdiction_check()
            if interdicted:
                # Continue journey after interdiction
                self.set_throttle_50()
                self.compass_align(scr_reg)  # realign with station

            # check for SC Disengage
            # if self.sc_disengage_label_up(scr_reg):
            #     if self.sc_disengage_ocr(scr_reg):
            if self._sc_disengage_active:
                # self.ap_ckb('log+vce', 'Disengage Supercruise')
                # self.keys.send('HyperSuperCombination')
                self.stop_sco_monitoring()
                break

        # if no error, we must have gotten disengage
        if not align_failed and do_docking:
            sleep(4)  # wait for the journal to catch up

            # Check if this is a target we cannot dock at
            skip_docking = False
            if not self.jn.ship_state()['has_adv_dock_comp'] and not self.jn.ship_state()['has_std_dock_comp']:
                self.ap_ckb('log', "Skipping docking. Docking Computer not confirmed.")
                skip_docking = True

            if not self.jn.ship_state()['SupercruiseDestinationDrop_type'] is None:
                if (self.jn.ship_state()['SupercruiseDestinationDrop_type'].startswith("$USS_Type")
                        # Bulk Cruisers
                        or "-class Cropper" in self.jn.ship_state()['SupercruiseDestinationDrop_type']
                        or "-class Hauler" in self.jn.ship_state()['SupercruiseDestinationDrop_type']
                        or "-class Reformatory" in self.jn.ship_state()['SupercruiseDestinationDrop_type']
                        or "-class Researcher" in self.jn.ship_state()['SupercruiseDestinationDrop_type']
                        or "-class Surveyor" in self.jn.ship_state()['SupercruiseDestinationDrop_type']
                        or "-class Traveller" in self.jn.ship_state()['SupercruiseDestinationDrop_type']
                        or "-class Tanker" in self.jn.ship_state()['SupercruiseDestinationDrop_type']):
                    self.ap_ckb('log', "Skipping docking. No docking privilege at MegaShips.")
                    skip_docking = True

            if not skip_docking:
                # go into docking sequence
                self.dock()
                self.ap_ckb('log+vce', "Docking complete, refueled, repaired and re-armed")
                self.update_ap_status("Docking Complete")
            else:
                self.set_throttle_0()
        else:
            self.vce.say("Exiting Supercruise, setting throttle to zero")
            self.set_throttle_0()  # make sure we don't continue to land
            self.ap_ckb('log', "Supercruise dropped, terminating SC Assist")

        self.ap_ckb('log+vce', "Supercruise Assist complete")

    def robigo_assist(self):
        self.robigo.loop(self)

    # Simply monitor for Shields down so we can boost away or our fighter got destroyed
    # and thus redeploy another one
    def afk_combat_loop(self):
        while True:
            if not self.afk_combat.check_shields_up():
                set_focus_elite_window()
                self.vce.say("Shields down, evading")
                self.afk_combat.evade()
                # after supercruise the menu is reset to top
                self.afk_combat.launch_fighter()  # at new location launch fighter
                break

            if self.afk_combat.check_fighter_destroyed():
                set_focus_elite_window()
                self.vce.say("Fighter Destroyed, redeploying")
                self.afk_combat.launch_fighter()  # assuming two fighter bays

        self.vce.say("Terminating AFK Combat Assist")

    def dss_assist(self):
        while True:
            sleep(0.5)
            if self.jn.ship_state()['status'] == 'in_supercruise':
                cur_star_system = self.jn.ship_state()['cur_star_system']
                if cur_star_system != self._prev_star_system:
                    self.update_ap_status("DSS Scan")
                    self.ap_ckb('log', 'DSS Scan: '+cur_star_system)
                    set_focus_elite_window()
                    self.honk()
                    self._prev_star_system = cur_star_system
                    self.update_ap_status("Idle")

    def single_waypoint_assist(self) -> bool:
        """
        Travel to a system or station or both.
        :return: True on success, else False.
        """
        if self._single_waypoint_system == "" and self._single_waypoint_station == "":
            return False

        if self._single_waypoint_system != "":
            self.ap_ckb('log+vce', f"Targeting system {self._single_waypoint_system}.")
            # Select destination in galaxy map based on name
            res = self.galaxy_map.set_gal_map_destination_text(self, self._single_waypoint_system, self.jn.ship_state)
            if res:
                self.ap_ckb('log', f"System has been targeted.")
            else:
                self.ap_ckb('log+vce', f"Unable to target {self._single_waypoint_system} in Galaxy Map.")
                return False

            # Jump to destination
            res = self.jump_to_system(self.scrReg)
            if not res:
                return False

        if self._single_waypoint_station != "":
            res = self.nav_panel.lock_destination(self._single_waypoint_station)
            if not res:
               return False

            res = self.supercruise_to_station(self.scrReg, self._single_waypoint_station)
            if not res:
                return False

        # If no problem occurred, must have been successful.
        return True

    def ctype_async_raise(self, thread_obj, exception):
        """ Raising an exception to the engine loop thread, so we can terminate its execution
        if thread was in a sleep, the exception seems to not be delivered
        @param thread_obj:
        @param exception:
        @return:
        """
        found = False
        target_tid = 0
        for tid, tobj in threading._active.items():
            if tobj is thread_obj:
                found = True
                target_tid = tid
                break

        if not found:
            # Thread already exited, nothing to interrupt
            return

        ret = ctypes.pythonapi.PyThreadState_SetAsyncExc(ctypes.c_long(target_tid),
                                                         ctypes.py_object(exception))
        # ref: http://docs.python.org/c-api/init.html#PyThreadState_SetAsyncExc
        if ret == 0:
            raise ValueError("Invalid thread ID")
        elif ret > 1:
            # Huh? Why would we notify more than one threads?
            # Because we punch a hole into C level interpreter.
            # So it is better to clean up the mess.
            ctypes.pythonapi.PyThreadState_SetAsyncExc(target_tid, 0)
            raise SystemError("PyThreadState_SetAsyncExc failed")

    #
    # Setter routines for state variables
    #
    def set_fsd_assist(self, enable=True):
        if not enable:
            if getattr(self,"srs_waiting",False):self.srs_cancel=True
            arrival=getattr(self,'_afc_arrival_recovery',None)
            if arrival is not None:arrival.cancel()
        if enable and (getattr(self,'remote_target_busy',False) or self.afc.calibration.busy or self.afc.lighthouse_test.busy or getattr(self,'alpha_retire',False) or self.afc_route_busy):return
        if not enable:self.afc.fault_test.cancel()
        if not enable and self.fsd_assist_enabled:
            self.fsd_assist_enabled = False
            self.afc.early.watch_stop_signal()
            self.afc.stats.set_active(False)
            if self.ap_thread is not None and self.ap_thread.is_alive():
                self.ctype_async_raise(self.ap_thread, EDAP_Interrupt)
        if enable and not self.fsd_assist_enabled:
            import uuid
            self.alpha_mission_id=(self.alpha_resume or {}).get("record",{}).get("mission_id") or uuid.uuid4().hex
            self.afc.auto_recovery.reset()
            self.afc.performance.start_route()
            self.afc.stats.start_route();self.afc.stats.set_active(True)
        self.fsd_assist_enabled = enable

    def set_sc_assist(self, enable=True):
        if enable and (getattr(self,'remote_target_busy',False) or self.afc.calibration.busy or self.afc.lighthouse_test.busy):return
        if not enable and self.sc_assist_enabled:
            if self.ap_thread is not None and self.ap_thread.is_alive():
                self.ctype_async_raise(self.ap_thread, EDAP_Interrupt)
        self.sc_assist_enabled = enable

    def set_waypoint_assist(self, enable=True):
        if enable and (getattr(self,'remote_target_busy',False) or self.afc.calibration.busy or self.afc.lighthouse_test.busy):return
        if not enable and self.waypoint_assist_enabled:
            if self.ap_thread is not None and self.ap_thread.is_alive():
                self.ctype_async_raise(self.ap_thread, EDAP_Interrupt)
        self.waypoint_assist_enabled = enable

    def set_robigo_assist(self, enable=True):
        if enable and (getattr(self,'remote_target_busy',False) or self.afc.calibration.busy or self.afc.lighthouse_test.busy):return
        if not enable and self.robigo_assist_enabled:
            if self.ap_thread is not None and self.ap_thread.is_alive():
                self.ctype_async_raise(self.ap_thread, EDAP_Interrupt)
        self.robigo_assist_enabled = enable

    def set_afk_combat_assist(self, enable=True):
        if enable and (getattr(self,'remote_target_busy',False) or self.afc.calibration.busy or self.afc.lighthouse_test.busy):return
        if not enable and self.afk_combat_assist_enabled:
            if self.ap_thread is not None and self.ap_thread.is_alive():
                self.ctype_async_raise(self.ap_thread, EDAP_Interrupt)
        self.afk_combat_assist_enabled = enable

    def set_dss_assist(self, enable=True):
        if enable and (getattr(self,'remote_target_busy',False) or self.afc.calibration.busy or self.afc.lighthouse_test.busy):return
        if not enable and self.dss_assist_enabled:
            if self.ap_thread is not None and self.ap_thread.is_alive():
                self.ctype_async_raise(self.ap_thread, EDAP_Interrupt)
        self.dss_assist_enabled = enable

    def set_single_waypoint_assist(self, system: str, station: str, enable=True):
        if enable and (getattr(self,'remote_target_busy',False) or self.afc.calibration.busy or self.afc.lighthouse_test.busy):return
        if not enable and self.single_waypoint_enabled:
            if self.ap_thread is not None and self.ap_thread.is_alive():
                self.ctype_async_raise(self.ap_thread, EDAP_Interrupt)
        self._single_waypoint_system = system
        self._single_waypoint_station = station
        self.single_waypoint_enabled = enable

    def set_cv_view(self, enable=True, x=0, y=0):
        self.cv_view = enable
        self.config['Enable_CV_View'] = int(enable)
        self.update_config()
        if self.live_vision is not None:
            self.live_vision.set_legacy(enable)

    def _cv_preview(self,kind,image):
        if self.cv_view and self.live_vision is not None:
            self.live_vision.publish_legacy(kind,image)

    def set_randomness(self, enable=False):
        self.config["EnableRandomness"] = enable

    def set_activate_elite_eachkey(self, enable=False):
        self.config["ActivateEliteEachKey"] = enable

    def set_automatic_logout(self, enable=False):
        self.config["AutomaticLogout"] = enable

    def set_overlay(self, enable=False):
        # TODO: apply the change without restarting the program
        self.config["OverlayTextEnable"] = enable
        if not enable:
            self.overlay.overlay_clear()

        self.overlay.overlay_paint()

    def set_voice(self, enable=False):
        if enable:
            self.vce.set_on()
        else:
            self.vce.set_off()

    def set_fss_scan(self, enable=False):
        self.config["ElwScannerEnable"] = enable

    def set_log_error(self, enable=False):
        self.config["LogDEBUG"] = False
        self.config["LogINFO"] = False
        logger.setLevel(logging.ERROR)

    def set_log_debug(self, enable=False):
        self.config["LogDEBUG"] = True
        self.config["LogINFO"] = False
        logger.setLevel(logging.DEBUG)

    def set_log_info(self, enable=False):
        self.config["LogDEBUG"] = False
        self.config["LogINFO"] = True
        logger.setLevel(logging.INFO)

    def quit(self):
        """ quit() is important to call to clean up, if we don't terminate the threads we created the AP will
        hang on exit have then kill python exec.
        @return:
        """
        self.afc.calibration.cancel()
        self.afc.lighthouse_test.cancel()
        self.keys.release_all_keys()
        if self.vce != None:
            self.vce.quit()
        if self.overlay != None:
            self.overlay.overlay_quit()
        self.terminate = True
        self.scr.capture_source.close()

    def _afc_recovery_context(self,require_safe=False):
        # Never steal focus or send keys to menus/hyperspace, uncertain ship or destination.
        from EDAP_data import FlagsInMainShip,FlagsSupercruise,FlagsFsdCharging,FlagsFsdJump,Flags2FsdHyperdriveCharging,Flags2FsdScoActive,FlagsOverHeating,FlagsBeingInterdicted,FlagsIsInDanger,FlagsLowFuel
        import win32gui
        if not self.fsd_assist_enabled or self.terminate:raise EDAP_Interrupt()
        d=self.afc.early.status();ship=self.jn.ship_state();target=ship.get('target');origin=ship.get('cur_star_system')
        if (not d or d.get('GuiFocus')!=0 or not d['Flags']&FlagsInMainShip or not d['Flags']&FlagsSupercruise or d['Flags']&(FlagsFsdCharging|FlagsFsdJump|FlagsOverHeating|FlagsBeingInterdicted|FlagsIsInDanger|FlagsLowFuel) or d['Flags2']&(Flags2FsdHyperdriveCharging|Flags2FsdScoActive) or ship.get('status')!='in_supercruise' or not target or not origin or target==origin or (d.get('Destination') or {}).get('Name')!=target or ship.get('type')!=self.current_ship_type or win32gui.GetForegroundWindow()!=win32gui.FindWindow(None,'Elite - Dangerous (CLIENT)')):
            raise UnsafeRecovery('Fresh cockpit/ship/route/FSD state not safe; manual check required')
        if require_safe and not self.afc.early.safe_flags(d):raise UnsafeRecovery('Failsafe jump safety flags not clear')
        return ship

    def _afc_apply_recovery_settings(self):
        if getattr(self,'_afc_recovery_saved',None) is not None:return
        self._afc_recovery_saved=(self.current_ship_cfg,self.rollrate,self.pitchrate,self.yawrate,self.sunpitchuptime,self.auto_tune_rpy,self.scrReg.sun_threshold)
        # Same default hierarchy as load_ship_configuration, temporary only.
        d=ship_rpy_sc_50.get(self.current_ship_type,{})
        self.rollrate=d.get('RollRate',80.);self.pitchrate=d.get('PitchRate',33.);self.yawrate=d.get('YawRate',8.);self.sunpitchuptime=d.get('SunPitchUp+Time',0.);self.auto_tune_rpy=False
        self.current_ship_cfg={s:{'RollRate':{'5.0':self.rollrate/2,'45.0':self.rollrate,'60.0':self.rollrate},'PitchRate':{'0.5':self.pitchrate/2,'30.0':self.pitchrate,'60.0':self.pitchrate},'YawRate':{'0.5':self.yawrate/2,'30.0':self.yawrate,'60.0':self.yawrate}} for s in ('Speed0','Speed50','Speed100','SCSpeed0','SCSpeed50','SCSpeed100')}
        self.afc.log('AUTO RECOVERY: factory ship rate defaults active; no learning writes')

    def _afc_restore_recovery_settings(self):
        saved=getattr(self,'_afc_recovery_saved',None)
        if saved is not None:
            self.current_ship_cfg,self.rollrate,self.pitchrate,self.yawrate,self.sunpitchuptime,self.auto_tune_rpy,sun_threshold=saved;self.scrReg.set_sun_threshold(sun_threshold);self._afc_recovery_saved=None

    def _afc_prepare_recovery(self):
        # The failed stack has unwound on this same route worker. Stop its subordinate workers before reinitializing.
        old=self.afc.early;old.watch_stop_signal();self.stop_sco_monitoring();self.keys.release_all_keys()
        ship=self._afc_recovery_context()
        # A completed, recorded arrival may leave the committed bit latched until the next leg.
        completed=old.target==ship.get('cur_star_system') and self.afc.stats.snapshot().get('last_arrival')==[ship.get('cur_star_system'),ship.get('afc_arrival_epoch')]
        if old.owned or old.committed and not completed or self.afc.star_recovery.active:raise UnsafeRecovery('Unresolved FSD or star recovery ownership')
        self.set_throttle_0()
        for worker in (old.watch_thread,self._sc_sco_active_loop_thread,self.honk_thread):
            if worker is None or worker is threading.current_thread():continue
            deadline=monotonic()+getattr(old,'recovery_policy',{}).get('auto_worker_wait',8)
            while worker.is_alive() and monotonic()<deadline and self.fsd_assist_enabled:worker.join(.1)
            if worker.is_alive():raise UnsafeRecovery('Previous flight worker still running; no concurrent restart')
        old.watch_end()
        fresh=self._afc_recovery_context()
        context=(ship.get('cur_star_system'),ship.get('target'))
        if (fresh.get('cur_star_system'),fresh.get('target'))!=context:raise UnsafeRecovery('Route changed during recovery')
        self._afc_apply_recovery_settings()
        self.scrReg.set_sun_threshold(125 if fresh.get('afc_current_star_class') in ('O','B','A','F','G','K','M') else 25)
        self.scr.capture_source.restart_for_route()
        fresh=self._afc_recovery_context()
        if (fresh.get('cur_star_system'),fresh.get('target'))!=context:raise UnsafeRecovery('Route changed during recovery')
        self.afc.early=EarlyFSD(self.afc);self.afc.active=False;self.afc.begin();self.afc.active=False
        self.afc.alignment_start=None;self.afc.alignment_pulses=0;self.afc.last_used={}
        with self.afc.vision.lock:
            self.afc.vision.generation+=1;self.afc.vision.stable_prior=None;self.afc.vision.live={}
        self._sc_disengage_active=False
        self.update_ap_status('Auto Recovery / Failsafe')

    def _afc_release_after_interrupt(self):
        # A queued asynchronous stop may arrive while handling another error.
        # Prevent further stop injections and retry the idempotent key release.
        self.fsd_assist_enabled=False
        for attempt in range(2):
            try:
                self.keys.release_all_keys()
                return
            except EDAP_Interrupt:
                logger.debug('AFC: stop interrupt during key cleanup; retrying')
        logger.error('AFC: key release interrupted twice; raising for supervised recovery')
        raise EDAP_Interrupt()

    def engine_loop(self):
        """
        This function will execute in its own thread and will loop forever until the self.terminate flag is set
        @return:
        """
        while not self.terminate and not self.alpha_retire:
            if getattr(self,'remote_target_busy',False):
                sleep(.05);continue
            if self.afc.lighthouse_test.busy:
                self.afc.lighthouse_test.run_pending()
                continue
            # TODO - Remove these show compass/target all the time
            if self.debug_show_compass_overlay:
                self.get_nav_offset(self.scrReg)
            if self.debug_show_target_overlay:
                self.get_target_offset(self.scrReg, True)

            # TODO - Enable for test
            # self.start_sco_monitoring()

            # Initial calibration runs on this same flight engine, never a second key sender.
            if self.afc.calibration.busy:
                self.afc.calibration.run_pending()
                continue

            # Ship calibration functions
            if self.ship_tst_roll_enabled:
                self.ship_control.ship_calibrate_roll()
                self.ship_tst_roll_enabled = False
            if self.ship_tst_pitch_enabled:
                self.ship_control.ship_calibrate_pitch()
                self.ship_tst_pitch_enabled = False
            if self.ship_tst_yaw_enabled:
                self.ship_control.ship_calibrate_yaw()
                self.ship_tst_yaw_enabled = False

            if self.fsd_assist_enabled:
                logger.debug("Running fsd_assist")
                set_focus_elite_window()
                self.update_overlay()
                self.jump_cnt = 0
                self.refuel_cnt = 0
                self.total_dist_jumped = 0
                self.total_jumps = 0
                fin = True
                self.afc_route_busy=True
                self.afc_route_thread=threading.current_thread()
                resume=None
                while True:
                    arrival=None;srs_request=None
                    # could be deep in call tree when user disables FSD, so need to trap that exception
                    try:
                        if resume is not None:
                            attempt,ship=resume;resume=None
                            try:attempt.hand_back(self,ship)
                            except BaseException as exc:
                                attempt.finish(self,"cancelled" if attempt.stop.is_set() else "failed",str(exc));raise
                        fin = self.afc.auto_recovery.run(lambda:self.fsd_assist(self.scrReg),self._afc_prepare_recovery,lambda:self.fsd_assist_enabled and not self.terminate)
                    except EDAP_Interrupt:
                        logger.debug("Caught stop exception")
                        self._afc_release_after_interrupt()
                    except Exception as e:
                        try:
                            from AFC2SRS import terminal_record
                            srs_request=terminal_record(self,e)
                        except Exception:logger.exception("SRS terminal checkpoint refused")
                        # Only select the exact original terminal error. No new
                        # behavior in the normal flight or old rescue routines.
                        try:
                            from AFC2ArrivalRecovery import prepare
                            arrival=prepare(self,e)
                            if arrival is not None:self._afc_arrival_recovery=arrival
                        except Exception:logger.exception("Arrival Recovery selection failed")
                        self._afc_release_after_interrupt()
                        logger.debug("FSD Assist trapped generic:"+str(e))
                        print("Trapped generic:"+str(e))
                        traceback.print_exc()
                        if self.afc.auto_recovery.emergency:
                            self.afc.early.watch_stop_signal()
                            self.stop_sco_monitoring()
                            try:
                                if not self.afc.early.owned:
                                    self._afc_recovery_context();self.set_throttle_0()
                            except Exception:logger.warning('AUTO RECOVERY: no emergency throttle command; unsafe/unconfirmed cockpit')
                            self.ap_ckb('log','AUTO RECOVERY: EMERGENCY MODE - manual inspection required')
                        elif self.afc.early.force_error:
                            try:
                                self.afc.early.stop_after_failure()
                            except Exception:
                                logger.exception('AFC fallback stop throttle failed')
                            self.ap_ckb('log', self.afc.early.force_error)
    
                    self._afc_restore_recovery_settings()
                    if self.afc.auto_recovery.failsafe and not self.afc.auto_recovery.emergency:self.afc.auto_recovery.set_state('Stopped','route ended before recovery jump was confirmed')
                    self.afc.auto_recovery.failsafe=False
                    self.stop_sco_monitoring()
                    self.fsd_assist_enabled = False
                    self.afc.fault_test.cancel()
                    self.afc.stats.set_active(False)
                    self.afc.early.watch_end()
                    if srs_request is not None:
                        try:
                            from AFC2SRS import request_after_cleanup
                            recovered=request_after_cleanup(self,srs_request)
                        except Exception:
                            logger.exception("SRS terminal handover failed");recovered=None
                        if recovered is not None:
                            self.alpha_resume=recovered
                            self.afc.stats.set_active(True);self.fsd_assist_enabled=True
                            continue
                        break
                    if arrival is None:break
                    try:
                        verified=arrival.wait(self)
                    except EDAP_Interrupt:
                        arrival.finish(self,"cancelled","Manual stop")
                        self._afc_release_after_interrupt()
                        break
                    except Exception as exc:
                        arrival.finish(self,"failed",str(exc))
                        logger.exception("Arrival Recovery terminal wait failed")
                        break
                    if verified is None:break
                    resume=(arrival,verified)
                    # Original runner re-enters on this same thread, without
                    # resetting mission identity or route statistics.
                self.ap_ckb('fsd_stop')
                self.afc_route_busy=False
                self.afc_route_thread=None
                self.update_overlay()

                # if fsd_assist returned false then we are not finished, meaning we have an in system target
                # defined.  So lets enable Supercruise assist to get us there
                # Note: this is tricky, in normal FSD jumps the target is pretty much on the other side of Sun
                #  when we arrive, but not so when we are in the final system
                if fin == FSDAssistReturn.Partial:
                    self.ap_ckb("sc_start")

                # drop all out debug windows
                # cv2.destroyAllWindows()
                # cv2.waitKey(10)

            elif self.sc_assist_enabled:
                logger.debug("Running sc_assist")
                set_focus_elite_window()
                self.update_overlay()
                try:
                    self.update_ap_status("SC to Target")
                    self.sc_assist(self.scrReg)
                except EDAP_Interrupt:
                    logger.debug("Caught stop exception")
                    self.keys.release_all_keys()
                except Exception as e:
                    print("Trapped generic:"+str(e))
                    logger.debug("SC Assist trapped generic:"+str(e))
                    traceback.print_exc()

                self.stop_sco_monitoring()
                logger.debug("Completed sc_assist")
                self.sc_assist_enabled = False
                self.ap_ckb('sc_stop')
                self.update_overlay()

            elif self.waypoint_assist_enabled:
                logger.debug("Running waypoint_assist")

                set_focus_elite_window()
                self.update_overlay()
                self.jump_cnt = 0
                self.refuel_cnt = 0
                self.total_dist_jumped = 0
                self.total_jumps = 0
                try:
                    self.waypoint_assist(self.keys, self.scrReg)
                except EDAP_Interrupt:
                    logger.debug("Caught stop exception")
                    self.keys.release_all_keys()
                except Exception as e:
                    print("Trapped generic:"+str(e))
                    logger.debug("Waypoint Assist trapped generic:"+str(e))
                    traceback.print_exc()

                self.stop_sco_monitoring()
                self.waypoint_assist_enabled = False
                self.ap_ckb('waypoint_stop')
                self.update_overlay()

            elif self.robigo_assist_enabled:
                logger.debug("Running robigo_assist")
                set_focus_elite_window()
                self.update_overlay()
                try:
                    self.robigo_assist()
                except EDAP_Interrupt:
                    logger.debug("Caught stop exception")
                    self.keys.release_all_keys()
                except Exception as e:
                    print("Trapped generic:"+str(e))
                    logger.debug("Robigo Assist trapped generic:"+str(e))
                    traceback.print_exc()

                self.stop_sco_monitoring()
                self.robigo_assist_enabled = False
                self.ap_ckb('robigo_stop')
                self.update_overlay()

            elif self.afk_combat_assist_enabled:
                self.update_overlay()
                try:
                    self.afk_combat_loop()
                except EDAP_Interrupt:
                    logger.debug("Stopping afk_combat")
                    self.keys.release_all_keys()
                except Exception as e:
                    print("Trapped generic:" + str(e))
                    logger.debug("AFK Combat Assist trapped generic:" + str(e))
                    traceback.print_exc()

                self.stop_sco_monitoring()
                self.afk_combat_assist_enabled = False
                self.ap_ckb('afk_stop')
                self.update_overlay()

            elif self.dss_assist_enabled:
                logger.debug("Running dss_assist")
                set_focus_elite_window()
                self.update_overlay()
                try:
                    self.dss_assist()
                except EDAP_Interrupt:
                    logger.debug("Stopping DSS Assist")
                    self.keys.release_all_keys()
                except Exception as e:
                    print("Trapped generic:" + str(e))
                    logger.debug("DSS Assist trapped generic:" + str(e))
                    traceback.print_exc()

                self.dss_assist_enabled = False
                self.ap_ckb('dss_stop')
                self.update_overlay()

            elif self.single_waypoint_enabled:
                self.update_overlay()
                try:
                    self.single_waypoint_assist()
                except EDAP_Interrupt:
                    logger.debug("Stopping Single Waypoint Assist")
                    self.keys.release_all_keys()
                except Exception as e:
                    print("Trapped generic:" + str(e))
                    logger.debug("Single Waypoint Assist trapped generic:" + str(e))
                    traceback.print_exc()

                self.stop_sco_monitoring()
                self.single_waypoint_enabled = False
                self.ap_ckb('single_waypoint_stop')
                self.update_overlay()

            # Check once EDAPGUI loaded to prevent errors logging to the listbox before loaded
            if self.gui_loaded:
                # Check if ship has changed
                ship = self.jn.ship_state()['type']
                # Check if a ship and not a suit (on foot)
                if ship not in ship_size_map:
                    # Clear current ship
                    self.current_ship_type = None
                    self.current_ship_cfg = None
                else:
                    ship_fullname = get_ship_fullname(ship)

                    equipment = self.jn.ship_state()
                    signature = (ship, equipment.get('ship_id'), *(equipment.get(k) for k in
                                 ('has_fuel_scoop','has_adv_dock_comp','has_std_dock_comp','has_supercruise_assist','has_sco_fsd')))
                    if signature != self.afc_module_signature:
                        self.afc_module_signature = signature
                        for key, name in (('has_fuel_scoop','Fuel Scoop'),('has_adv_dock_comp','Advanced Docking Computer'),
                                          ('has_std_dock_comp','Standard Docking Computer'),('has_supercruise_assist','Supercruise Assist'),
                                          ('has_sco_fsd','SCO FSD')):
                            value = equipment.get(key)
                            state = 'fitted' if value is True else 'not fitted' if value is False else 'not yet determined'
                            self.ap_ckb('log', f"{ship_fullname}: {name}: {state}")
                            if value is False and key in ('has_fuel_scoop','has_adv_dock_comp'):
                                self.ap_ckb('log+vce', f"Warning, your {ship_fullname} is not fitted with a {name}.")
                    # Check if ship changed or just loaded
                    if ship != self.current_ship_type:
                        if self.current_ship_type is not None:
                            cur_ship_fullname = get_ship_fullname(self.current_ship_type)
                            self.ap_ckb('log+vce', f"Switched ship from your {cur_ship_fullname} to your {ship_fullname}.")
                        else:
                            self.ap_ckb('log+vce', f"Welcome aboard your {ship_fullname}.")

                        # Store ship for change detection BEFORE loading config and GUI update
                        self.current_ship_type = ship

                        # Load ship configuration with proper hierarchy
                        self.load_ship_configuration(ship)

                        # Update current ship config
                        self.current_ship_cfg = self.ship_configs['Ship_Configs'][self.current_ship_type]

                        # Update GUI with ship config
                        self.ap_ckb('update_ship_cfg')

                        # Reload templates for this ship
                        self.templ.reload_templates(self.scr.scaleX, self.scr.scaleY)

            self.update_overlay()
            cv2.waitKey(10)
            # Catch EDAP_Interrupt raised while idle to prevent killing the engine loop
            try:
                sleep(1)
            except EDAP_Interrupt:
                logger.debug("EDAP_Interrupt caught in engine_loop idle")

    def set_throttle_0(self, repeat=1):
        if getattr(self,'remote_target_busy',False) or self.afc.calibration.busy or self.afc.lighthouse_test.busy:return
        if self.status.get_flag(FlagsSupercruise):
            self.speed_demand = 'SCSpeed0'
            self.ap_ckb('log', f"Setting throttle to 0% (in SC).")
        else:
            self.speed_demand = 'Speed0'
            self.ap_ckb('log', f"Setting throttle to 0%.")

        self.keys.send('SetSpeedZero', repeat)

    def set_throttle_50(self, repeat=1):
        if getattr(self,'remote_target_busy',False) or self.afc.calibration.busy or self.afc.lighthouse_test.busy:return
        self.afc.star_recovery.check()
        early = self.afc.early
        # Serialize with FSD ownership changes; do not even change the rate profile
        # if the command is refused. Emergency zero-throttle remains available.
        with early.watch_lock:
            if self.fsd_assist_enabled and (early.owned or early.recovery or early.force_error):
                if early.owned:
                    self.ap_ckb('log', 'AFC: FSD: 50% throttle suppressed while charge owned')
                return
            if self.status.get_flag(FlagsSupercruise):
                self.speed_demand = 'SCSpeed50'
                self.ap_ckb('log', 'Setting throttle to 50% (in SC).')
            else:
                self.speed_demand = 'Speed50'
                self.ap_ckb('log', 'Setting throttle to 50%.')
            early.motion('SetSpeed50',repeat,0,'throttle')

    def set_throttle_100(self, repeat=1):
        if getattr(self,'remote_target_busy',False) or self.afc.calibration.busy or self.afc.lighthouse_test.busy:return
        self.afc.star_recovery.check()
        if self.status.get_flag(FlagsSupercruise):
            self.speed_demand = 'SCSpeed100'
            self.ap_ckb('log', f"Setting throttle to 100% (in SC).")
        else:
            self.speed_demand = 'Speed100'
            self.ap_ckb('log', f"Setting throttle to 100%.")

        self.keys.send('SetSpeed100', repeat)


def delete_old_log_files():
    """ Deleted old .log files from the main folder."""
    folder = '.'
    n = 5  # days

    current_time = time.time()
    day = 86400  # seconds in a day

    for filename in os.listdir(folder):
        file_path = os.path.join(folder, filename)
        if os.path.isfile(file_path):
            if filename.endswith('.log'):
                file_time = os.path.getmtime(file_path)
                if file_time < current_time - day * n:
                    print(f"Deleting file: '{file_path}'")
                    os.remove(file_path)


def strfdelta(tdelta, fmt='{H:02}h {M:02}m {S:02.0f}s', inputtype='timedelta'):
    """Convert a datetime.timedelta object or a regular number to a custom
    formatted string, just like the stftime() method does for datetime.datetime
    objects.

    The fmt argument allows custom formatting to be specified.  Fields can
    include seconds, minutes, hours, days, and weeks.  Each field is optional.

    Some examples:
        '{D:02}d {H:02}h {M:02}m {S:02.0f}s' --> '05d 08h 04m 02s' (default)
        '{W}w {D}d {H}:{M:02}:{S:02.0f}'     --> '4w 5d 8:04:02'
        '{D:2}d {H:2}:{M:02}:{S:02.0f}'      --> ' 5d  8:04:02'
        '{H}h {S:.0f}s'                       --> '72h 800s'

    The inputtype argument allows tdelta to be a regular number instead of the
    default, which is a datetime.timedelta object.  Valid inputtype strings:
        's', 'seconds',
        'm', 'minutes',
        'h', 'hours',
        'd', 'days',
        'w', 'weeks'
    """

    # Convert tdelta to integer seconds.
    if inputtype == 'timedelta':
        remainder = tdelta.total_seconds()
    elif inputtype in ['s', 'seconds']:
        remainder = float(tdelta)
    elif inputtype in ['m', 'minutes']:
        remainder = float(tdelta)*60
    elif inputtype in ['h', 'hours']:
        remainder = float(tdelta)*3600
    elif inputtype in ['d', 'days']:
        remainder = float(tdelta)*86400
    elif inputtype in ['w', 'weeks']:
        remainder = float(tdelta)*604800
    else:
        remainder = 0.0

    f = Formatter()
    desired_fields = [field_tuple[1] for field_tuple in f.parse(fmt)]
    possible_fields = ('Y', 'm', 'W', 'D', 'H', 'M', 'S', 'mS', 'µS')
    constants = {'Y': 86400*365.24, 'm': 86400*30.44, 'W': 604800, 'D': 86400, 'H': 3600, 'M': 60, 'S': 1, 'mS': 1/pow(10, 3), 'µS': 1/pow(10, 6)}
    values = {}
    for field in possible_fields:
        if field in desired_fields and field in constants:
            quotient, remainder = divmod(remainder, constants[field])
            values[field] = int(quotient) if field != 'S' else quotient + remainder
    return f.format(fmt, **values)


def get_timestamped_filename(prefix: str, suffix: str, extension: str):
    """ Get timestamped filename with milliseconds.
    @return: String in the format of 'prefix yyyy-mm-dd hh-mm-ss.xxx suffix.extension'
    """
    now = datetime.now()
    x = now.strftime("%Y-%m-%d %H-%M-%S.%f")[:-3]  # Date time with mS.
    if prefix != '':
        x = prefix + ' ' + x
    if suffix != '':
        x = x + ' ' + suffix
    x = x + "." + extension
    return x


def dummy_cb(msg, body=None):
    pass


#
# This main is for testing purposes.
#
def main():
    # handle = win32gui.FindWindow(0, "Elite - Dangerous (CLIENT)")
    # if handle != None:
    #    win32gui.SetForegroundWindow(handle)  # put the window in foreground

    delete_old_log_files()

    ed_ap = EDAutopilot(cb=dummy_cb, do_thread=False)

    # for x in range(10):
    #     ed_ap.keys.send('RollLeftButton', 0.04)
    # sleep(1)

    set_focus_elite_window()
    ed_ap.set_throttle_50()
    sleep(0.25)

    tar_off = ed_ap.get_target_offset(ed_ap.scrReg)
    if tar_off:
        off = tar_off
        logger.debug(f"sc_target_align before: pit:{off['pit']} yaw: {off['yaw']} ")

    # ed_ap.rotateLeft(1)
    x = 10
    ed_ap.pitchrate = 16.0
    ed_ap.ship_control.pitch_up_down(-x)

    sleep(.5)

    tar_off = ed_ap.get_target_offset(ed_ap.scrReg)
    if tar_off:
        off = tar_off
        logger.debug(f"sc_target_align after: pit:{off['pit']} yaw: {off['yaw']} ")

    sleep(.5)

    ed_ap.ship_control.pitch_up_down(x)

    # ed_ap.yawLeft(1)

    # for x in range(10):
    #     ed_ap.keys.send('PitchUpButton', 0.04)
    # sleep(1)
    # for x in range(10):
    #     ed_ap.keys.send('YawLeftButton', 0.04)
    #
    #     target_align(scrReg)
    #     print("Calling nav_align")
    #     ed_ap.nav_align(ed_ap.scrReg)
    #     ed_ap.fss_detect_elw(ed_ap.scrReg)
    #
    #     loc = get_destination_offset(scrReg)
    #     print("get_dest: " +str(loc))
    #     loc = get_nav_offset(scrReg)
    #     print("get_nav: " +str(loc))
    #     cv2.waitKey(0)
    #     print("Done nav")
    #     sleep(8)

    # ed_ap.overlay.overlay_quit()


if __name__ == "__main__":
    main()
