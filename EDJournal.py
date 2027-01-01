from __future__ import annotations

import json
import os
import threading
from enum import Enum
from os import environ
from os.path import join, getmtime, abspath
from json import loads
from time import sleep, time
from datetime import datetime

from EDAP_data import ship_size_map, ship_name_map
from EDlogger import logger
from WindowsKnownPaths import *

"""
File EDJournal.py  (leveraged the EDAutopilot on github, turned into a 
                   class and enhanced, see https://github.com/skai2/EDAutopilot

Description: This file perform journal file processing.  It opens the latest updated Journal* 
file in the Saved directory, loads in the entries.  Specific entries are stored in a dictionary.
Every time the dictionary is access the file will be read and if new lines exist those will be loaded
and parsed.

The dictionary can be accesses via:  
    jn = EDJournal()

    print("Ship = ", jn.ship_state())
    ... jn.ship_state()['shieldsup']

Design:
  - open the file once
  - when accessing a field in the ship_state() first see if more to read from open file, if so 
    process it
    - also check if a new journal file present, if so close current one and open new one
 
Author: sumzer0@yahoo.com
"""

"""                             
TODO: thinking self.ship()[name]  uses the same names as in the journal, so can lookup same construct     
"""


class StationType(Enum):
    Unknown = 0
    Starport = 1  # Coriolis, Orbis, Ocellus, Dodec or Asteroid Base...
    Outpost = 2  # Outpost
    FleetCarrier = 3  # Fleet Carrier
    SquadronCarrier = 4  # Squadron Fleet Carrier
    ColonisationShip = 5  # Colonisation Ship
    SpaceConstructionDepot = 6  # Orbital Construction Depot
    PlanetaryConstructionDepot = 7  # Planet Construction Depot
    SurfaceStation = 8  # Surface Station or Crater Outpost (Crater Outpost appears to be an Engineer's Surface Base)
    MegaShip = 9  # Upstream 1.9.4

def get_ship_size(ship: str) -> str:
    """ Gets the ship size from the journal ship name.
        @ship:  The ship name from the journal (i.e. 'diamondbackxl').
        @return: The ship size ('S', 'M', 'L' or '' if ship not found or size not valid).
    """
    if ship.lower() in ship_size_map:
        return ship_size_map[ship.lower()]
    else:
        return ''


def get_ship_fullname(ship: str) -> str:
    """ Gets the ship full name from the journal ship name.
        @ship:  The ship name from the journal (i.e. 'diamondbackxl').
        @return: The ship full name ('Diamondback Explorer' or '' if ship not found).
    """
    if ship.lower() in ship_name_map:
        return ship_name_map[ship.lower()]
    else:
        return ''


MODULE_CHECKS = {
    'has_fuel_scoop': 'fuelscoop',
    'has_adv_dock_comp': 'dockingcomputer_advanced',
    'has_std_dock_comp': 'dockingcomputer_standard',
    'has_sco_fsd': 'overcharge',
    'has_supercruise_assist': 'supercruiseassist',
}

def module_present(modules, token):
    if not isinstance(modules, list) or not modules:
        return None
    unknown = False
    for module in modules:
        if not isinstance(module, dict) or not isinstance(module.get('Item'), str):
            unknown = True
            continue
        if token == 'overcharge' and module.get('Slot') != 'FrameShiftDrive':
            if 'Slot' not in module: unknown = True
            continue
        if token in module['Item'].lower(): return True
    return None if unknown else False

def check_fuel_scoop(modules): return module_present(modules, 'fuelscoop')
def check_adv_docking_computer(modules): return module_present(modules, 'dockingcomputer_advanced')
def check_std_docking_computer(modules): return module_present(modules, 'dockingcomputer_standard')
def check_sco_fsd(modules): return module_present(modules, 'overcharge')
def check_supercruise_assist(modules): return module_present(modules, 'supercruiseassist')

def check_station_type(station_type: str, station_name: str, station_services: list[str]) -> StationType:
    """ Gets the station type.
        @station_type:  The station type from the journal (i.e. 'Coriolis').
        @station_name:  The station name from the journal (i.e. 'ColonisationShip').
        @return: The station type:
            Starport
            Outpost
            etc.
    """
    station_type_upper = station_type.upper()
    station_name_upper = station_name.upper()
    station_services_upper = [s.upper() for s in station_services]

    if station_type_upper == 'SurfaceStation'.upper():
        # Special case, for some reason the colonisation ship is a SurfaceStation in the journal.
        if 'ColonisationShip'.upper() in station_name_upper:
            return StationType.ColonisationShip
        else:
            return StationType.SurfaceStation
    elif station_type_upper == 'CraterOutpost'.upper():
        return StationType.SurfaceStation

    elif station_type_upper == 'FleetCarrier'.upper():
        if 'squadronBank'.upper() in station_services_upper:
            return StationType.SquadronCarrier
        else:
            return StationType.FleetCarrier

    elif station_type_upper == 'SpaceConstructionDepot'.upper():
        return StationType.SpaceConstructionDepot
    elif station_type_upper == 'PlanetaryConstructionDepot'.upper():
        return StationType.PlanetaryConstructionDepot

    elif station_type_upper == 'Coriolis'.upper():
        return StationType.Starport
    elif station_type_upper == 'Orbis'.upper():
        return StationType.Starport
    elif station_type_upper == 'Ocellus'.upper():
        return StationType.Starport
    elif station_type_upper == 'Bernal'.upper():  # Bernal (Sphere) is an Ocellus.
        return StationType.Starport
    elif station_type_upper == 'Dodec'.upper():
        return StationType.Starport
    elif station_type_upper == 'AsteroidBase'.upper():
        return StationType.Starport

    elif station_type_upper == 'MegaShip'.upper():
        return StationType.MegaShip

    elif station_type_upper == 'Outpost'.upper():
        return StationType.Outpost
    else:
        # Default to starport
        print(f"Unknown station type: {station_type}. Please contact the developers for it to be added to 'check_station_type'.")
        return StationType.Unknown


class EDJournal:
    def __init__(self, cb):
        self.ap_ckb = cb
        self.lock = threading.RLock()
        self._loadout_search_key = None
        self.last_mod_time = None
        self.log_file = None
        self.current_log = self.get_latest_log()
        self.open_journal(self.current_log)
        self._prev_const_depot_details = None

        self.ship = {
            'time': (datetime.now() - datetime.fromtimestamp(getmtime(self.current_log))).seconds,
            'odyssey': True,
            'status': 'in_space',
            'type': None,
            'ship_id': None,
            'afc_loadout_source': None,
            'location': None,
            'star_class': None,
            'afc_current_star_class': None,
            'afc_pending_star': None,
            'afc_commander': None,
            'afc_arrival_body': None,
            'afc_arrival_address': None,
            'afc_arrival_scan': {},
            'afc_arrival_epoch': None,
            'afc_system_timer_epoch': None,
            'afc_game_loaded': False,
            'afc_route_clear_epoch': None,
            'afc_route_remaining': None,
            'target': None,
            'fighter_destroyed': False,
            'shieldsup': True,
            'under_attack': None,
            'interdicted': False,
            'no_dock_reason': None,
            'mission_completed': 0,
            'mission_redirected': 0,
            'body': None,
            'dist_jumped': 0,
            'jumps_remains': 0,
            'fuel_capacity': None,
            'fuel_level': None,
            'fuel_percent': None,
            'is_scooping': False,
            'cur_star_system': "",
            'cur_station': "",
            'cur_station_type': "",
            'exp_station_type': StationType.Unknown,
            'cargo_capacity': None,
            'ship_size': None,
            'has_fuel_scoop': None,
            'sc_exit_body_type': '', 'afc_sc_exit_epoch': None, 'afc_heat_sink_ammo': None,
            'SupercruiseDestinationDrop_type': None,
            'has_adv_dock_comp': None,
            'has_std_dock_comp': None,
            'has_sco_fsd': None,
            'has_supercruise_assist': None,
            'StationServices': None,
            'ConstructionDepotDetails': dict[str, any],
            'MarketID': 0,
        }
        self.ship_state()    # load up from file
        self.reset_items()

    def get_file_modified_time(self) -> float:
        return os.path.getmtime(self.current_log)

    # these items do not have respective log entries to clear them.  After initial reading of log file, clear these items
    # also the App will need to reset these to False after detecting they were True    
    def reset_items(self):
        self.ship['under_attack'] = False
        self.ship['fighter_destroyed'] = False

    def get_latest_log(self, path_logs=None):
        """Returns the full path of the latest (most recent) elite log file (journal) from specified path"""
        if not path_logs:
            path_logs = get_path(FOLDERID.SavedGames, UserHandle.current) + "\Frontier Developments\Elite Dangerous"
        # On Windows the directory entry already contains file type and mtime.
        # Enumerate anew (also on an unchanged directory), preserve the original
        # prefix and first-in-directory tie break. Do not retain DirEntry objects.
        latest_log = best = None
        with os.scandir(path_logs) as listing:
            for entry in listing:
                if not entry.name.startswith('Journal.'):
                    continue
                try:
                    if not entry.is_file():
                        continue
                    modified = entry.stat().st_mtime
                except FileNotFoundError:
                    continue  # rotated while enumerating
                if best is None or modified > best:
                    latest_log, best = entry.path, modified
        return latest_log

    def open_journal(self, log_name):
        # if journal file is open then close it
        if self.log_file is not None:
            self.log_file.close()

        logger.info("Opening new Journal: "+log_name)

        # open the latest journal
        self.log_file = open(log_name, encoding="utf-8")
        opened = os.fstat(self.log_file.fileno())
        self._file_id = (opened.st_dev, opened.st_ino)
        self.current_log = log_name
        self.last_mod_time = None

    def clear_modules(self):
        for key in MODULE_CHECKS:
            self.ship[key] = None
        self.ship['afc_heat_sink_ammo'] = None
        self.ship['afc_heat_sink_loadout_epoch'] = None
        self.ship['afc_loadout_source'] = None
        self._loadout_search_key = None

    def identify_ship(self, log):
        typ = str(log.get('Ship','')).lower()
        sid = log.get('ShipID')
        if typ != self.ship.get('type') or sid != self.ship.get('ship_id'):
            self.clear_modules()
        self.ship['type'] = typ
        self.ship['ship_id'] = sid
        self.ship['ship_size'] = get_ship_size(typ)

    def read_modules(self, log, source):
        modules = log.get('Modules')
        for key, token in MODULE_CHECKS.items():
            self.ship[key] = module_present(modules, token)
        self.ship['afc_heat_sink_loadout_epoch'] = log.get('timestamp')
        try:
            self.ship['afc_heat_sink_ammo'] = sum(
                int(m.get('AmmoInClip',0) or 0)+int(m.get('AmmoInHopper',0) or 0)
                for m in modules if isinstance(m,dict) and 'heatsinklauncher' in str(m.get('Item','')).lower() and m.get('On',True))
        except (TypeError, ValueError, OverflowError):
            self.ship['afc_heat_sink_ammo'] = None
            logger.warning('AFC Loadout: heat sink ammunition unknown')
        self.ship['afc_loadout_source'] = source if isinstance(modules,list) and modules else None
        logger.info('AFC Loadout ship=%s ID=%s source=%s modules=%s status=%s',
                    self.ship.get('type'),self.ship.get('ship_id'),source,
                    [m.get('Item') for m in modules if isinstance(m,dict)] if isinstance(modules,list) else None,
                    {k:self.ship[k] for k in MODULE_CHECKS})

    def restore_loadout(self):
        sid,typ,commander = (self.ship.get(k) for k in ('ship_id','type','afc_commander'))
        key = (self.current_log,sid,typ,commander)
        if not sid or not typ or not commander or self.ship.get('afc_loadout_source') or self._loadout_search_key == key:
            return
        self._loadout_search_key = key
        from pathlib import Path
        current = Path(self.current_log)
        # Search only earlier journal files, never replay their flight events.
        for path in sorted(current.parent.glob('Journal.*.log'),reverse=True):
            if path.name >= current.name: continue
            identity = None
            candidate = None
            invalidated = False
            try:
                with path.open(encoding='utf-8') as stream:
                    for line in stream:
                        try: event = loads(line)
                        except ValueError: continue
                        kind = event.get('event')
                        if kind in ('Commander','LoadGame'):
                            identity = event.get('Commander') or event.get('Name') or identity
                        if identity != commander: continue
                        if event.get('ShipID') == sid and kind in ('ModuleBuy','ModuleSell','ModuleSwap','ShipyardSell'):
                            candidate = None
                            invalidated = True
                        if kind == 'Loadout' and event.get('ShipID') == sid and str(event.get('Ship','')).lower() == typ:
                            candidate = event
                            invalidated = False
                if candidate is not None:
                    self.read_modules(candidate,'historical '+path.name)
                    # Historical ammo count is not evidence of current ammunition.
                    self.ship['afc_heat_sink_ammo'] = None
                    self.ship['afc_heat_sink_loadout_epoch'] = None
                    return
                if invalidated: return
            except OSError:
                continue

    def parse_line(self, log):
        # parse data
        try:
            # parse ship status
            log_event = log['event']

            # If fileheader, pull whether running Odyssey or Horizons
            if log_event in ('Shutdown','Fileheader') or (log_event=='Music' and log.get('MusicTrack')=='MainMenu'):
                self.ship['afc_game_loaded']=False
                self.ship['afc_system_timer_epoch']=None
            elif log_event in ('LoadGame','Location','Undocked','Docked','FSDJump'):
                self.ship['afc_game_loaded']=True
            if log_event in ('Commander','LoadGame') and log.get('Name' if log_event=='Commander' else 'Commander'):
                commander=log.get('Name' if log_event=='Commander' else 'Commander')
                if commander != self.ship.get('afc_commander'): self.clear_modules()
                self.ship['afc_commander']=commander
            if log_event == 'LoadGame':
                self.ship['afc_arrival_scan']={}
                self.ship['afc_arrival_address']=None
                self.ship['afc_system_timer_epoch']=None
                self.ship['afc_route_remaining']=None
                self.clear_modules()
            if log_event == 'Fileheader':
                #self.ship['odyssey'] = log['Odyssey']
                self.ship['odyssey'] = True   # hardset to true for ED 4.0 since menus now same for Horizon

            elif log_event == 'ShieldState':
                if log['ShieldsUp'] == True:
                    self.ship['shieldsup'] = True
                else:
                    self.ship['shieldsup'] = False

            elif  log_event == 'UnderAttack':
                self.ship['under_attack'] = True

            elif  log_event == 'FighterDestroyed':
                self.ship['fighter_destroyed'] = True

            elif  log_event == 'MissionCompleted':
                self.ship['mission_completed'] = self.ship['mission_completed'] + 1  

            elif  log_event == 'MissionRedirected':
                self.ship['mission_redirected'] = self.ship['mission_redirected'] + 1  

            elif log_event == 'StartJump':
                self.ship['status'] = str('starting_'+log['JumpType']).lower()
                self.ship['SupercruiseDestinationDrop_type'] = None
                if log['JumpType'] == 'Hyperspace':
                    self.ship['star_class'] = log['StarClass']
                    self.ship['afc_pending_star'] = (log.get('StarSystem'), log.get('SystemAddress'), log.get('StarClass'))

            elif log_event == 'SupercruiseEntry' or log_event == 'FSDJump':
                self.ship['status'] = 'in_supercruise'
                self.ship['sc_exit_body_type'] = ''

            elif log_event == "DockingGranted":
                self.ship['status'] = 'dockinggranted'

            elif log_event == "DockingDenied":
                self.ship['status'] = 'dockingdenied'
                self.ship['no_dock_reason'] = log['Reason']

            elif log_event == 'SupercruiseExit':
                # {
                # "timestamp": "2025-06-14T20:39:18Z",
                # "event": "SupercruiseExit",
                # "Taxi": false,
                # "Multicrew": false,
                # "StarSystem": "Ho Hsi",
                # "SystemAddress": 3412091472243,
                # "Body": "Ho Hsi 2",
                # "BodyID": 10,
                # "BodyType": "Null" (e.g. the barycentre of a binary star system) | "Star" | "Planet" |
                #       "PlanetaryRing" | "StellarRing" | "Station" | "AsteroidCluster"
                # }
                self.ship['status'] = 'in_space'
                self.ship['body'] = log['Body']
                self.ship['sc_exit_body_type'] = log.get('BodyType', '')
                try:self.ship['afc_sc_exit_epoch']=datetime.fromisoformat(log['timestamp'].replace('Z','+00:00')).timestamp()
                except (KeyError,ValueError,TypeError):self.ship['afc_sc_exit_epoch']=None

            elif log_event == 'SupercruiseDestinationDrop':
                # {
                # "timestamp": "2025-06-14T20:39:15Z",
                # "event": "SupercruiseDestinationDrop",
                # "Type": "STAR BLAZE V2V-65W",
                # "Threat": 0,
                # "MarketID": 3712238848
                # }
                self.ship['SupercruiseDestinationDrop_type'] = log['Type']

            elif log_event == 'DockingCancelled':
                self.ship['status'] = 'in_space'
                
            elif log_event == 'Undocked':
                self.ship['status'] = 'starting_undocking'
                try: self.ship['afc_system_timer_epoch'] = datetime.fromisoformat(log['timestamp'].replace('Z','+00:00')).timestamp()
                except (KeyError, ValueError, TypeError): self.ship['afc_system_timer_epoch'] = time()
                #self.ship['status'] = 'in_space'

            elif log_event == 'DockingRequested':
                self.ship['status'] = 'starting_docking'

            elif log_event == "Music" and log['MusicTrack'] == "DockingComputer":
                if self.ship['status'] == 'starting_undocking':
                    self.ship['status'] = 'in_undocking'
                elif self.ship['status'] == 'starting_docking':
                    self.ship['status'] = 'in_docking'

            elif log_event == "Music" and log['MusicTrack'] == "NoTrack" and self.ship['status'] == 'in_undocking':
                self.ship['status'] = 'in_space'
                
                # for unodck from outpost
            elif log_event == "Music" and log['MusicTrack'] == "Exploration" and self.ship['status'] == 'in_undocking':
                self.ship['status'] = 'in_space'

            elif log_event == 'Docked':
                self.ship['afc_system_timer_epoch'] = None
                # {"timestamp": "2024-09-29T00:47:08Z", "event": "Docked", "StationName": "Filipchenko City",
                #  "StationType": "Coriolis", "Taxi": false, "Multicrew": false, "StarSystem": "G 139-50",
                #  "SystemAddress": 13864557225401, "MarketID": 3229027584,
                #  "StationFaction": {"Name": "Pixel Bandits Security Force"},
                #  "StationGovernment": "$government_Democracy;", "StationGovernment_Localised": "Democracy",
                #  "StationServices": ["dock", "autodock", "blackmarket", "commodities", "contacts", "exploration",
                #                      "missions", "outfitting", "crewlounge", "rearm", "refuel", "repair", "shipyard",
                #                      "tuning", "engineer", "missionsgenerated", "flightcontroller", "stationoperations",
                #                      "powerplay", "searchrescue", "materialtrader", "stationMenu", "shop", "livery",
                #                      "socialspace", "bartender", "vistagenomics", "pioneersupplies", "apexinterstellar",
                #                      "frontlinesolutions"], "StationEconomy": "$economy_HighTech;",
                #  "StationEconomy_Localised": "High Tech", "StationEconomies": [
                #     {"Name": "$economy_HighTech;", "Name_Localised": "High Tech", "Proportion": 0.800000},
                #     {"Name": "$economy_Refinery;", "Name_Localised": "Refinery", "Proportion": 0.200000}],
                #  "DistFromStarLS": 6.950547, "LandingPads": {"Small": 6, "Medium": 12, "Large": 7}}
                self.ship['status'] = 'in_station'
                self.ship['location'] = log['StarSystem']
                self.ship['cur_star_system'] = log['StarSystem']
                self.ship['cur_station'] = log['StationName']
                self.ship['cur_station_type'] = log['StationType']
                self.ship['StationServices'] = log['StationServices']
                self.ship['exp_station_type'] = check_station_type(log['StationType'], log['StationName'], self.ship['StationServices'])
                self.ship['MarketID'] = log['MarketID']

                # parse location
            elif log_event == 'Location':
                if self.ship.get('cur_star_system') != log.get('StarSystem'):
                    self.ship['afc_current_star_class'] = None
                    self.ship['afc_pending_star'] = None
                    self.ship['afc_arrival_epoch'] = None
                self.ship['location'] = log['StarSystem']
                self.ship['cur_star_system'] = log['StarSystem']
                self.ship['cur_station'] = log['StationName']
                self.ship['cur_station_type'] = log['StationType']
                if 'StationServices' in log:
                    self.ship['StationServices'] = log['StationServices']
                else:
                    self.ship['StationServices'] = []
                self.ship['exp_station_type'] = check_station_type(log['StationType'], log['StationName'], self.ship['StationServices'])
                self.ship['MarketID'] = log['MarketID']
                if log['Docked'] == True:
                    self.ship['status'] = 'in_station'
                    self.ship['afc_system_timer_epoch'] = None
                elif self.ship.get('afc_system_timer_epoch') is None:
                    try: self.ship['afc_system_timer_epoch'] = datetime.fromisoformat(log['timestamp'].replace('Z','+00:00')).timestamp()
                    except (KeyError, ValueError, TypeError): self.ship['afc_system_timer_epoch'] = time()

            elif log_event == 'Interdicted':
                self.ship['interdicted'] = True

            # parse ship type
            elif log_event == 'LoadGame':
                self.identify_ship(log)

            # Parse Loadout
            # When written: at startup, when loading from main menu, or when switching ships,
            # or after changing the ship in Outfitting, or when docking SRV back in mothership
            elif log_event == 'Loadout':
                self.identify_ship(log)
                self.ship['cargo_capacity'] = log.get('CargoCapacity')
                self.read_modules(log, 'current')
            elif log_event in ('ShipyardSwap','ShipyardNew','ShipyardBuy'):
                self.clear_modules()
                self.ship['ship_id'] = log.get('ShipID') or log.get('NewShipID')
                self.ship['type'] = str(log.get('ShipType') or log.get('Ship') or '').lower() or None
            elif log_event in ('ModuleBuy','ModuleSell','ModuleSwap'):
                self.clear_modules()
                # Do not recover a pre-outfitting loadout until a new complete one arrives.
                self._loadout_search_key = (self.current_log,self.ship.get('ship_id'),self.ship.get('type'),self.ship.get('afc_commander'))

            # parse fuel
            if 'FuelLevel' in log and self.ship['type'] != 'TestBuggy':
                self.ship['fuel_level'] = log['FuelLevel']
            if 'FuelCapacity' in log and self.ship['type'] != 'TestBuggy':
                    try:
                        self.ship['fuel_capacity'] = log['FuelCapacity']['Main']
                    except:
                        self.ship['fuel_capacity'] = log['FuelCapacity']
            if log_event == 'FuelScoop' and 'Total' in log:
                self.ship['fuel_level'] = log['Total']
            if self.ship['fuel_level'] and self.ship['fuel_capacity']:
                self.ship['fuel_percent'] = round((self.ship['fuel_level'] / self.ship['fuel_capacity'])*100)
            else:
                self.ship['fuel_percent'] = 10

            # parse scoop
            # 
            if log_event == 'FuelScoop' and self.ship['time'] < 10 and self.ship['fuel_percent'] < 100:
                self.ship['is_scooping'] = True
            else:
                self.ship['is_scooping'] = False

            if log_event == 'FSDJump':
                try: self.ship['afc_arrival_epoch'] = datetime.fromisoformat(log['timestamp'].replace('Z','+00:00')).timestamp()
                except (KeyError, ValueError, TypeError): self.ship['afc_arrival_epoch'] = time()
                self.ship['afc_system_timer_epoch'] = self.ship['afc_arrival_epoch']
                pending = self.ship.get('afc_pending_star')
                matched = pending and ((pending[1] is not None and pending[1] == log.get('SystemAddress')) or (pending[0] and pending[0] == log.get('StarSystem')))
                self.ship['afc_current_star_class'] = log.get('StarClass') or (pending[2] if matched else None)
                self.ship['afc_arrival_body']=log.get('BodyID')
                self.ship['afc_arrival_address']=log.get('SystemAddress')
                self.ship['afc_arrival_scan']={}
                self.ship['afc_pending_star'] = None
                self.ship['location'] = log['StarSystem']
                self.ship['cur_star_system'] = log['StarSystem']
#TODO                if 'StarClass' in log:
#TODO                    self.ship['star_class'] = log['StarClass']

            if log_event=='Scan' and log.get('StarType') and self.ship.get('afc_arrival_address') is not None and log.get('SystemAddress')==self.ship['afc_arrival_address']:
                body=self.ship.get('afc_arrival_body')
                if (body is not None and log.get('BodyID')==body) or (body is None and log.get('BodyName')==self.ship.get('cur_star_system')):
                    self.ship['afc_arrival_scan']={k:log[k] for k in ('StarType','Subclass','Radius','SurfaceTemperature','AbsoluteMagnitude','StellarMass','Luminosity') if k in log}

            # parse target
            if log_event == 'FSDTarget':
                count=log.get('RemainingJumpsInRoute')
                self.ship['afc_route_remaining']=count if type(count) is int and count>=0 else None
                if log['Name'] == self.ship['location']:
                    self.ship['target'] = None
                    self.ship['jumps_remains'] = 0
                else:
                    self.ship['target'] = log['Name']
                    try:
                            self.ship['jumps_remains'] = log['RemainingJumpsInRoute']
                    except:
                        pass
                            #
                            #    'Log did not have jumps remaining. This happens most if you have less than .' +
                            #    '3 jumps remaining. Jumps remaining will be inaccurate for this jump.')


            elif log_event == 'FSDJump':
                if self.ship['location'] == self.ship['target']:
                    self.ship['target'] = None
                    self.ship['afc_route_remaining']=None
                self.ship['dist_jumped'] = log["JumpDist"]

            # parse nav route clear
            elif log_event == 'NavRouteClear':
                self.ship['afc_route_remaining']=None
                try: self.ship['afc_route_clear_epoch']=datetime.fromisoformat(log['timestamp'].replace('Z','+00:00')).timestamp()
                except (KeyError,ValueError,TypeError): self.ship['afc_route_clear_epoch']=time()
                self.ship['target'] = None
                self.ship['jumps_remains'] = 0

            elif log_event == 'CarrierJump':
                if self.ship.get('cur_star_system') != log.get('StarSystem'):
                    self.ship['afc_current_star_class'] = None
                    self.ship['afc_pending_star'] = None
                self.ship['location'] = log['StarSystem']
                self.ship['cur_star_system'] = log['StarSystem']
                self.ship['cur_station'] = log['StationName']
                self.ship['cur_station_type'] = log['StationType']
                self.ship['StationServices'] = log['StationServices']
                self.ship['exp_station_type'] = check_station_type(log['StationType'], log['StationName'], self.ship['StationServices'])
                self.ship['MarketID'] = log['MarketID']

            elif log_event == 'ColonisationConstructionDepot':
                # {"timestamp": "2025-06-24T02:20:26Z", "event": "ColonisationConstructionDepot",
                #  "MarketID": 3953149698, "ConstructionProgress": 0.396292, "ConstructionComplete": false,
                #  "ConstructionFailed": false, "ResourcesRequired": [
                #      {"Name": "$aluminium_name;", "Name_Localised": "Aluminium", "RequiredAmount": 1278,
                #       "ProvidedAmount": 1278, "Payment": 3239},
                #      {"Name": "$fruitandvegetables_name;", "Name_Localised": "Fruit and Vegetables",
                #       "RequiredAmount": 9, "ProvidedAmount": 9, "Payment": 865},
                #      {"Name": "$waterpurifiers_name;", "Name_Localised": "Water Purifiers", "RequiredAmount": 13,
                #       "ProvidedAmount": 13, "Payment": 849}]}
                self._prev_const_depot_details = self.ship['ConstructionDepotDetails']
                self.ship['ConstructionDepotDetails'] = {'MarketID': log['MarketID'],
                                                         'ConstructionProgress': log['ConstructionProgress'],
                                                         'ConstructionComplete': log['ConstructionComplete'],
                                                         'ConstructionFailed': log['ConstructionFailed'],
                                                         'ResourcesRequired': log['ResourcesRequired']}
                # Process the construction depot details
                self.process_construction_depot_details()

        # exceptions
        except Exception as e:
            #logger.exception("Exception occurred")
            print(e)

    def process_construction_depot_details(self):
        # TODO - save this construction data to a construction.json with multiple markets and update it
        #  locally and from Inara in case other commanders deliver goods.
        if self._prev_const_depot_details != self.ship['ConstructionDepotDetails']:
            # Load construction dict
            filepath = './configs/construction.json'
            if os.path.exists(filepath):
                const = read_construction(filepath)
            else:
                const = {}

            # Get construction details
            dic = self.ship['ConstructionDepotDetails']
            if isinstance(dic, dict):
                # If Market is the current location, use the station name
                mrk = dic.get('MarketID')
                str_mrk = str(mrk)
                if mrk == self.ship['MarketID']:
                    stn = self.ship['cur_station']
                else:
                    stn = dic.get('MarketID')

                # Check if market in construction dict
                if str_mrk not in const:
                    const[str_mrk] = {}

                system = self.ship['cur_star_system']

                # Add station to the dictionary
                const[str_mrk]['SystemName'] = system
                const[str_mrk]['StationName'] = stn
                const[str_mrk]['MarketID'] = dic.get('MarketID')
                const[str_mrk]['Include'] = True
                const[str_mrk]['ConstructionProgress'] = dic.get('ConstructionProgress')
                const[str_mrk]['ConstructionComplete'] = dic.get('ConstructionComplete')
                const[str_mrk]['ConstructionFailed'] = dic.get('ConstructionFailed')
                const[str_mrk]['ResourcesRequired'] = dic.get('ResourcesRequired')

                # Get the list of resources required.
                res = dic.get('ResourcesRequired')
                if isinstance(res, list):
                    first = True
                    for good in res:
                        if good['RequiredAmount'] > good['ProvidedAmount']:
                            need = good['RequiredAmount'] - good['ProvidedAmount']
                            if first:
                                self.ap_ckb('log', f"Construction Depot Details for '{stn}'...")
                                first = False
                            self.ap_ckb('log', f"   Need {need} of {good['Name_Localised']}.")

                # Save file
                filepath = './configs/construction.json'
                write_construction(const, filepath)

    def visit_snapshot(self):
        """One locked sample for service binding, never share the mutable ship."""
        with self.lock:
            try:
                state = self.ship_state()
            except (OSError, ValueError):
                return {}
            return dict(state) if self._journal_present else {}

    def ship_state(self):
        with self.lock:
            latest_log = self.get_latest_log()
            self._journal_present = latest_log is not None
            if latest_log is None:
                return self.ship
            stat = os.stat(latest_log)
            # Verify the selected file on every read. Rotation can replace the
            # same name (even with equal mtime/size), or shorten an open file.
            if (self.current_log != latest_log or self.log_file.closed
                    or self._file_id != (stat.st_dev, stat.st_ino)
                    or stat.st_size < self.log_file.tell()):
                self.open_journal(latest_log)
                stat = os.fstat(self.log_file.fileno())
            mtime = (stat.st_mtime_ns, stat.st_size)
            if mtime == self.last_mod_time:
                return self.ship
            cnt = 0
            incomplete = False
            while True:
                pos = self.log_file.tell()
                line = self.log_file.readline()
                if not line: break
                if not line.endswith('\n'):
                    self.log_file.seek(pos)
                    incomplete = True
                    break
                try: log = loads(line)
                except ValueError:
                    logger.warning('AFC Journal: invalid complete line skipped')
                    continue
                cnt += 1
                current_jrnl = self.ship.copy()
                self.parse_line(log)
                if self.ship != current_jrnl:
                    logger.debug('Journal*.log: read: '+str(cnt)+' ship: '+str(self.ship))
            self.restore_loadout()
            self.last_mod_time = None if incomplete else mtime
            return self.ship


def write_construction(data, filename='./configs/construction.json'):
    #  TODO - move to separate class/file
    if data is None:
        return False
    try:
        with open(filename, "w") as fp:
            json.dump(data, fp, indent=4)
            return True
    except Exception as e:
        logger.warning("EDJournal.py write_construction error:" + str(e))
        return False


def read_construction(filename='./configs/construction.json'):
    #  TODO - move to separate class/file
    s = None
    try:
        with open(filename, "r") as fp:
            s = json.load(fp)
    except Exception as e:
        logger.warning("EDJournal.py read_construction error:"+str(e))
    return s


def dummy_cb(msg, body=None):
    pass


def main():
    jn = EDJournal(cb=dummy_cb)
    while True:
        sleep(5)
        print("Ship = ", jn.ship_state())


if __name__ == "__main__":
    main()


