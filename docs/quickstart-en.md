# 1 · Overview and installation

**Quick start · English · As of 31 December 2026**

**No installation is needed to read:** Manuals and quickstarts are available [directly on GitHub](https://github.com/styxstar/AFC-Preview/tree/main/docs) and as separate PDFs. Installation is needed only for a test flight of your own and does not include manuals or quickstarts.

Fixed version: **AFC 2.0.0-alpha.52 with FC-A/FC-B 0.1.81**. **SRS is a separate, experimental add-on. VSS is under development and is not included.** The steps below cover a fresh installation and a short, supervised route flight.

## Requirements

| Item | Required for this build |
| --- | --- |
| Computer | Windows 10/11, x64; Elite Dangerous runs on this computer. |
| Python | Python **3.11 x64 including Tcl/Tk / tkinter**. The installer checks this exact version; an arbitrary newer Python is not sufficient. |
| Installation | A separate, empty, writable folder, for example `C:\AFC-Preview`. Do not overwrite an existing AFC installation. |
| Internet | For Python if needed and for Python packages. The script then checks the installed libraries and bundled models. The ZIP is not a fully offline installer. |
| Access | The public preview and local operation **do not require a login to the private development repository**. |

## Install and launch the ZIP package

1. Open the [repository home page](https://github.com/styxstar/AFC-Preview), then **Releases**. To try the program, download `AFC-Preview-2.0.0-alpha.52-Windows-x64.zip`.
2. Extract the complete ZIP into the new folder. Do not launch files from inside the ZIP. `Start-AFC-2.0-Alpha.bat`, `Install-AFC2-Runtime.ps1` and the `payload` folder belong together.
3. Close any AFC flight computers running from another installation. Elite itself may remain open.
4. Run `Start-AFC-2.0-Alpha.bat`. Answer **Y** to **Initialize AFC here**. The launcher runs `Install-AFC2-Runtime.ps1 -InstallPython`.
5. If suitable Python is missing, the script tries to install it using **winget**. If winget is unavailable or Python cannot be found, install Python 3.11 x64 with Tcl/Tk, then follow the retry guidance below.
6. Wait for **AFC 2.0 runtime ready.** Installation creates a separate `venv`, verifies the payload and prepares both flight computers. The launcher then opens the supervisor; it does not start a route flight.
7. Use the same BAT file for later launches. Check **2.0.0-alpha.52** in the supervisor and **0.1.81** for the flight computers.

**After an interrupted first installation:** Keep `AFC2-install.log` and use another empty folder for a new attempt. The script refuses existing installation remnants. The steps above describe the ZIP version.

**Updates:** This preview stays on the documented build. Built-in update and program-repair paths still point at private development. Download new preview builds manually from the public repository into a new folder.

Sources: Package scope and installation review; `Install-AFC2-Runtime.ps1` L1–143; `Start-AFC-2.0-Alpha.bat` L1–65; `AFC2SetupPrepare.py` L1–32. Source reference: `ba2bb2f298a2bd688b9cc589dae2be6eff8d814f`. Full references and limitations are in the accompanying documentation, Chapters 12–15.

# 2 · Prepare the game, keys and images

## Open Elite and FC-A

Start Elite Dangerous, load your commander into the cockpit and use a familiar ship for the first test. Use **default HUD colours**, clearly visible instruments and a fixed resolution/FOV; borderless mode is the documented starting configuration. HUD brightness can be increased in the right-hand ship panel under **SHIP → INTERFACE BRIGHTNESS**. Do not change resolution, window dimensions or FOV during the test.

In the supervisor, choose **Main → Start FC-A**. **ACTIVE** means FC-A owns control authority; **IDLE** means no assist is running yet. FC-B may remain offline for this short test. Under **FC-A → Sub Mode**, leave **SRS – Star Recovery System** and **VSS – Automatische Systemerkundung** disabled.

## Elite bindings and AFC hotkeys are different

AFC reads the most recently modified `.binds` file from the local Elite settings. Required actions must have valid **keyboard bindings** there; joystick/controller-only bindings do not provide these keys. Missing assignments appear as `does not have a valid keyboard keybind` in the FC log. Check which bindings file was loaded and correct the reported assignments in Elite. **Restart the FC normally after changes** so that it reads the bindings again.

The checked actions include pitch/yaw/roll, speed 0/50/100%, FSD/supercruise, next route system, UI navigation, maps and scanners. The complete list is in the startup log and `EDKeys.py`; a simple route flight does not actually use every action. Your existing personal bindings can be used.

Open **Configuration → FC-A → Live Settings → BUTTONS**. Check **Start FSD** and **Stop All**. The program defaults are `home` and `end`, respectively, but **hotkeys are disabled by default**. Choose keys that do not conflict, enable **Enable Hotkeys (toggle after hotkey change)** and save with **Save All Settings**. After editing a hotkey, switch this checkbox off and on again. Test **Stop All** while idle. On some laptops Home/End also require Fn.

For the discovery scan, the current Elite fire group must match **D-Scanner (Honk) Button: Primary / Secondary** under **BUTTONS**.

## Capture and calibration

1. Open **Configuration → FC-A → Live Debug/Test → Live Vision**. Check **Capture Method:**; the window-capture option is **Elite Dangerous Window (WGC)**. Changing the method requires stopped assists. WGC needs an open, non-minimized Elite window with unchanged geometry.
2. Under **Configuration → FC-A → Live Calibration → Region Calibration**, check the image areas you need. Select **Region:**, read its **Procedure:**, then adjust **Left / Top / Right / Bottom** if necessary. Check the main region first, then **Sub-region:** if needed.
3. Save changes with **Save All Calibrations**, then restart the FC normally. Regions whose procedure says “Do not change” are calculated from other regions.
4. For **Target Calibration → Calibrate Target**: stop assists, remain safely in open space or supercruise, and aim at a star-system target visible in the centre of the screen. Target calibration determines image scaling; it does not replace a ship steering curve. Check the result in the log and restart the FC.

**AFC Learning → Calibrate** is a different function: it moves the ship to measure steering axes. It is not part of this guide’s image calibration. An idle Live Vision panel may show “No input yet” until recognition actually supplies data.

Sources: `EDKeys.py` L34–80, L84–141, L245–258; `ED_AP.py` L320–323, L359, L726–799; `EDAPGui.py` L361–375, L1620–1635, L1691; `EDAPCalibration.py` L66–207, L279–315; `EDAPLiveVision.py` L614–640, L711–723; `docs/Calibration.md`.

# 3 · Your first short route flight

## Before starting

Choose a short route with a few jumps for the first attempt, and stay at the controls. The following starting position reduces additional tasks such as undocking, landing or travelling within a system:

1. Use a sufficiently fuelled ship with a working FSD and suitable fuel scoop. Check jump range, route reachability and refuelling opportunities yourself.
2. First fly manually into an open, straightforward supercruise situation. Keep clear of the star and obstacles; do not start a route as a way out of an already critical situation.
3. Plot the route in the **Galaxy Map**, select the next system in that route and return to the cockpit. **Fastest Routes** is a useful starting choice for this first attempt. The aim is a functional check over a few jumps, not a long unattended journey.
4. Check the commander and ship displayed in AFC, a plausible route state and **FC-A ACTIVE / IDLE**. Keep SRS and VSS disabled. Make sure you know the stop key and **Stop all assists**.

## Start and observe

On **Main**, use **Start / Stop FSD Route Assist**. Alternatively, use the **Start FSD** hotkey you have enabled and checked, with Elite focused. This starts route assistance; **Start FC-A** by itself does not.

Keep the game in the foreground while it is being controlled. Initially watch alignment, FSD activation and confirmed arrival. **Mission Timer** displays mission progress, confirmed jumps, observation and recovery states. A green **ACTIVE** indicator alone does not demonstrate that a route is running or succeeding.

If the ship repeatedly turns without useful alignment, images are missing, the route is implausible or other unexpected behaviour occurs: stop the assist, take control and examine the specific event using the logs. Do not change calibration or Developer Options during a running trial.

## Stopping an assist is different from closing the FC

| Control | Effect and use |
| --- | --- |
| **Stop all assists** on Main | Ends the assists; FC and supervisor remain open for checking and diagnostics. This is the normal first way to stop. |
| **Stop All** hotkey | Ends the assists using the configured global key. It works only when hotkeys are enabled and correctly registered. |
| **Start / Stop FSD Route Assist** | Toggles route assistance. Use the dedicated stop control to cancel all assists generally. |
| **Shutdown FC-A** / **Shutdown active FC** | Shuts down the flight computer normally. Use after stopping assistance and taking manual control. |
| **Force shutdown FC-A** | Forces the process to end if normal shutdown no longer responds. This is not a normal route stop; it does not automatically transfer control to FC-B. |

**Take manual control after stopping.** Stopping software does not instantly halt the ship or undo a hyperspace jump already in progress. Check the actual flight state in the cockpit.

After the trial, note the result, number of observed jumps and, if relevant, the time of any anomaly. Extend the route only afterwards. A new combination of ship, display and bindings needs its own first functional check.

Sources: `AFC-module.json` (FSD and stop commands); `AFCAlphaSupervisor.py` (Main, process control and command forwarding); `EDAPGui.py` L361–375, L458 onward; `README.md` (FSD Route Assist and requirements). For Mission Timer and the separate recovery stages, see the documentation, Chapters 3–9.

# 4 · Diagnostics and optional SRS

## If something does not work as expected

| Observation | Useful next step |
| --- | --- |
| Python/installation error | Read `AFC2-install.log`. Check Python 3.11 x64 with Tcl/Tk and Internet access. After an interrupted first installation, use a new empty folder. |
| Program does not start | Keep `AFC2-launch-check.log` and, if present, `AFC2-startup.log`. If program files are missing, extract the public preview ZIP into a new empty folder; internal program repair still uses the private source. |
| A complete existing installation reports a broken Python runtime | Close all FCs and the supervisor first. The offered **Runtime repair** rebuilds the Python environment; its log is `AFC2-runtime-repair.log`. This differs from program repair. |
| Keys, target or images do not match | Stop the assist. Check the Elite bindings file that was read, missing keys, capture status, resolution/FOV and calibration. Restart the FC after binding/calibration changes. |
| **SRS OFFLINE**, VSS not installed | This is expected for an AFC-only demonstration. Normal route flight does not require installing or enabling these modules. |

## Report an issue with useful context

Record **supervisor/FC version**, ship, capture method, resolution, route situation, time and observed behaviour. Also state whether SRS/VSS were disabled and whether you intervened manually. Save the FC log under `flight-computers\A\logs\autopilot.log` together with the relevant supervisor logs. If the web interface is enabled, **Logdateien → Alle Diagnosedateien als ZIP herunterladen** offers a diagnostic export.

Image regions, measurements and logs help investigate faults and improvements; alone they do not prove successful control. Review exports before sharing and share only the intended files. Creating a diagnostic ZIP does not send any data.

## Optional: install SRS separately

**SRS 0.1.21 – EXPERIMENTAL.** Successful practical tests have so far been reported only with the **Caspian**. The base package does not need SRS; leave it disabled for the first AFC test.

1. Download `AFC-SRS-0.1.21-EXPERIMENTAL.zip` with its matching `.zip.sha256` file from the public preview release. Keep both files in the same folder and do not rename them.
2. Stop assists, take manual control and shut down **all FC/module processes** normally. Leave the supervisor open.
3. Locally open **Configuration → Flight Computer Modules → Add module ZIP** and select the SRS ZIP. Review the trust prompt for executable module code and confirm only the intended published package. This installation is a local function, not a web control.
4. Check the module version. **Installiert** (installed), **Prozess** (process), **Bereit** (ready), **Aktiviert** (enabled) and **Steuerung** (control) describe different states. Installation or a running SRS process alone does not activate a rescue intervention. Plan an SRS trial only after reading its separate explanation in the manual.

**Developer Options**, test injections and steering-axis calibration are not required first-installation steps.

**Further reading:** Menus, the flight routine, recovery and history are in the [documentation area on GitHub](https://github.com/styxstar/AFC-Preview/tree/main/docs), directly readable online and as separate PDFs. The program’s **Online HELP** may open older upstream documentation.

Sources: `AFCAlphaSupervisor.py` L34–46, L1653–1664; `AFC2Web.py` L151, L197–198, L312–352; `Start-AFC-2.0-Alpha.bat`; `Install-AFC2-Runtime.ps1`. SRS test coverage: reported project experience. This guide documents the reviewed source build; it does not replace a real Windows/flight test by the recipient.
