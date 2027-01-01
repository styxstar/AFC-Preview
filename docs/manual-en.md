# Foreword and Acknowledgements

**A heartfelt thank-you to Stumpii**

At the beginning of this documentation, I would like to express my sincere thanks to Stumpii—for his project, his ideas and the work he has put into it.

I had already started thinking about how an autopilot for Elite Dangerous might work and which tasks it could handle during longer journeys. His project, however, was the decisive spark for me. It gave those early thoughts a concrete foundation, inspired further ideas and encouraged me to pursue them. The development presented here builds on his ideas and his work. I want to acknowledge that origin clearly and give it the credit it deserves.

My own flights gradually led to further goals: having a dependable companion for long journeys, handling unusual situations more reliably and understanding why the autopilot makes a particular decision. Many of the additional routines, displays and diagnostic tools grew out of those practical observations. Reliability has been, and remains, the main priority.

My own programming knowledge is limited. I therefore used ChatGPT and Codex to help organise my thoughts, understand technical concepts and put my ideas into practice. My own contribution centres on requirements, observations during flights and repeated practical testing. Even with this support, every change takes time and needs careful testing.

This is a spare-time project, developed alongside work, family life and children. New ideas sometimes arrive faster than the next opportunity for a long test flight. And occasionally, real life takes the controls—without asking the autopilot first.

This documentation aims to explain what has been added, why particular decisions were made and where the current version’s limitations lie. It should make clear what has already proved useful in practice, what remains experimental and what is still only an idea.

**My thanks go to Stumpii for the foundation and the inspiration. His project was the spark that encouraged me to turn my early thoughts into something concrete.**

---

# 01  Purpose, origins and documented version

This documentation presents AFC as an extended autopilot for ordinary travel in Elite Dangerous. It is intended for users and developers who want to understand why particular routines, measurements and controls are present. Each major addition is explained in terms of its motivation, where it intervenes and the limits of the evidence available so far.

The technical reference is **AFC 2.0.0-alpha.52 with FC-A and FC-B 0.1.81**. The documented source version is the published commit ba2bb2f298a2bd688b9cc589dae2be6eff8d814f. Normal flight on the laptop takes place with SRS and VSS disabled. The interface shown reported SRS 0.1.21 as installed but offline; VSS was not installed. This describes the operating scope, rather than asserting that every module file or integration point is absent.

**SRS (Star Recovery System) is the optional star-recovery add-on; its interface is integrated, while the module is separately managed and explicitly experimental.** Successful testing in the project's own flights has so far been reported with the Caspian Explorer. **VSS is a research project for automatic system surveying and is included here as a placeholder; it is not yet ready for release to the recipient.** The result of the new Cobra Mk V flight on 31 December was not available at the editorial cutoff.

## The personal starting point

My original aim was a reliable autopilot for longer journeys. During my flights, I had occasionally observed the controls getting stuck, the ship continuing straight ahead, or the autopilot shutting down completely. Those experiences led to the ideas for the additions presented here. Reliability was the main priority.

This account describes personal observations during those earlier flights. It is not a general assessment of every EDAPGui flight or installation. The existing work in the original project provided the foundation that made these extensions possible.

## Origins and contributions

The starting point was the EDAPGui version in use at the time. The repository credits Stumpii/EDAPGui and SumZer0-git/EDAPGui as upstream foundations, and skai2/EDAutopilot as an earlier basis. The technical attribution distinguishes inherited tasks, AFC additions and areas that have evolved together. It does not replace a line-by-line authorship analysis.

| Origin | Areas | Interpretation |
| --- | --- | --- |
| EDAPGui and earlier foundations | FSD Route Assist, original jump/refueling/star-avoidance sequences, Supercruise and Waypoint tasks, basic image/journal processing, and the traditional control pages. | Inherited foundation. Today’s files may contain additional AFC integration points and adaptations. |
| AFC project extensions | Adaptive AFC steering additions, Watchdog, Lighthouse, additional recovery paths; Supervisor, multiple FC instances, data bus and controlled handovers. | Additions arising from the documented requirements and development reports, implemented with AI assistance. |
| AFC diagnostics and measurements | Additional brightness samples, AHC references, star references, training photos, observation/recovery statistics and passive evaluations. | Extend the existing image and logging functions. Not every image capture or log originated in AFC. |
| Inherited and further developed | Menu structure, settings, access to calibration, web interface and integration of the original flight sequences. | Existing functions are reorganized or extended with interfaces. A new interface does not automatically mean new flight logic. |
| Separate extensions | SRS; VSS as an ongoing development project. | Independent add-on modules. Normal AFC travel remains the focus of the initial presentation. |

The subsequently protected **Alpha 27 flight version already contains AFC additions**. When this documentation refers to a preserved flight foundation, it means that fixed reference version, rather than unchanged original code from Stumpii.

## AI assistance and a spare-time project

The requirements, observations and practical tests come from my own use of the software. As my programming knowledge is limited, I used ChatGPT and Codex to support implementation and documentation. AI helped with analysis, wording and programming. A plausible suggestion was not the same as a passed flight test.

Development and testing take place in my spare time. Between work, family and children, real life occasionally has the higher control priority. That is why some experiments and improvements take a little longer.

## How to read the evidence

**Source-code findings** describe the documented build. **Technical verification** describes a particular comparison or test setup. **Practical reports** describe observed flights. **Concepts** are ideas whose implementation or broader testing is still outstanding. These levels are explicitly distinguished throughout the document.

Sources: [S1: README.md](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/docs/TECHNICAL-EVIDENCE.md) · [S2: docs/ALPHA38-FLIGHT-BASELINE.md](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/docs/TECHNICAL-EVIDENCE.md) · [S3: docs/ALPHA52-TECHNIK.md](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/docs/TECHNICAL-EVIDENCE.md) · [S4: Alpha 52 release](https://github.com/styxstar/AFC-Preview/releases/tag/v2.0.0-alpha.52-preview.1)

Historical and personal basis: H1–H3 in the sources chapter.

# 02  Architecture and the reasons behind the routines

The Supervisor manages programs and their states. The flight computers perform navigation. The central input broker decides who may send keyboard and mouse commands at any given moment. FC-A and FC-B use the same published navigation program in separate processes and directories; their states and local data are separate.

**Control authority** means actual permission to issue input. A process can be running, ready and displaying its interface without controlling the ship. Previously held keys must be released before new authority is granted. A warm handover waits for a suitable confirmed checkpoint; a cold handover revokes the existing authority immediately.

The **data bus** carries state, interface, configuration and handover messages between processes. In managed operation, names such as mission.json or ready.json also identify message topics in memory; they should not all be interpreted as control files that are constantly rewritten. The bus and the input broker serve different purposes.

Sources: [S5: AFCAlphaSupervisor.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/AFCAlphaSupervisor.py) · [S6: AFC2Control.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/AFC2Control.py)

| Observation / need | Addition | Purpose and actual effect |
| --- | --- | --- |
| The ship keeps flying but does not reach the next jump. | Watchdog | Monitors suitable flight states and its own deadline. Under its status and target checks, it may trigger a single FSD request; this is an active control function. |
| The direction cannot be determined reliably from the image. | Lighthouse | Systematically searches for a usable reference and takes exclusive control of this visual recovery path. Visual memory and search maneuvers are part of its active function. |
| Image capture or a suitable recovery attempt fails. | Auto Recovery | Brings the failed sequence to a controlled end and, with a valid context, restarts on the same route worker with a limited number of attempts. |
| A jump has begun, but arrival has not yet been confirmed. | Arrival Recovery | Waits for a matching, safe arrival only after the terminal error and original cleanup. The waiting phase sends no flight commands. |
| Multiple computers and optional services need to work together. | Supervisor, data bus and authority management | Separate process operation, readiness, mission and permission to issue input. A service failure must not automatically terminate the navigation FCs as well. |
| A log does not explain what was actually visible in the image. | Additional measurements and reference images | Provide material for later analysis and optimization. Saving them alone does not change the flight sequence. |

Sources: [S7: EDAPEarlyFSD.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/EDAPEarlyFSD.py) · [S8: EDAPLighthouseSearch.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/EDAPLighthouseSearch.py) · [S9: EDAPAFC.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/EDAPAFC.py) · [S10: AFC2ArrivalRecovery.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/AFC2ArrivalRecovery.py) · [S3: docs/ALPHA52-TECHNIK.md](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/docs/TECHNICAL-EVIDENCE.md)

## Read the code from the mission down to the individual decision

A useful starting point is the Supervisor and the route mission, followed by alignment and FSD ownership, and only then the individual recovery or image-processing routines. Otherwise, a helper function can appear to be a second independent pilot even though it only operates within an already controlled call.

| Reading step | Starting point | Question |
| --- | --- | --- |
| 1 | README.md; docs/ALPHA38-FLIGHT-BASELINE.md | Where does the application come from, and which flight foundation was deliberately preserved? |
| 2 | AFCAlphaSupervisor.py; AFC2Control.py: InputGate / DataBus | Which processes are running, who may control the ship, and how are states transferred? |
| 3 | ED_AP.py: engine_loop, fsd_assist, _afc_route_leg, _afc_post_arrival | How is a route mission executed and ended? |
| 4 | EDAPEarlyFSD.py: try_start, request_normal, watch_observe, watch_tick, finish | Who owns the FSD attempt, and which permissions and confirmations are required? |
| 5 | EDAPLighthouseSearch.py; EDAPAFC.py: AutoRecovery; AFC2ArrivalRecovery.py | Which specific failure leads to which bounded recovery? |
| 6 | EDAPAHC.py; EDAPStarReference.py; AFCRollShadow.py; EDAPAdaptiveVision.py | What is collected, what is only evaluated, and what actually affects control? |
| 7 | AFC2ConfigView.py; docs/AFC-settings-schema.json; test_afc51_flight.py; test_afc52_flight.py | How do the visible options work, and which parts do the protection checks cover? |

# 03  Flight sequence: the normal route cycle

```mermaid
flowchart TD
    %% Repeated end fields, if present, denote the same outcome.
    start("`Prepare route start`"):::start
    target{"`Jump target?`"}:::decision
    flight("`Align → jump
Additional paths: Figs. 2/3`"):::normal
    transfer{"`Arrival confirmed
+ handover ready?`"}:::decision
    post("`Honk · Pass the star
Refuel if needed · Position`"):::normal
    low{"`Fuel
too low?`"}:::decision
    stop("`End the route`"):::failure
    dest{"`In-system
target?`"}:::decision
    sc("`SC Assist`"):::normal
    done("`Complete`"):::success
    handover("`Another FC takes over`"):::normal
    start --> target
    target -->|"yes"| flight
    target -->|"no"| dest
    flight --> transfer
    transfer -->|"yes"| handover
    transfer -->|"no"| post
    post --> low
    low -->|"yes"| stop
    low -->|"no"| target
    dest -->|"yes"| sc
    dest -->|"no"| done
    classDef normal fill:#EAF3FF,stroke:#648CC4,color:#183B61,stroke-width:1.5px;
    classDef decision fill:#FFF5D9,stroke:#C5A65A,color:#654E1D,stroke-width:1.5px;
    classDef start fill:#DDF1EC,stroke:#518D80,color:#164F45,stroke-width:1.5px;
    classDef success fill:#E4F4ED,stroke:#5B9B7D,color:#245840,stroke-width:1.5px;
    classDef failure fill:#FDECEC,stroke:#C77575,color:#713A3A,stroke-width:1.5px;
    classDef optional fill:#F2EAFE,stroke:#9B7DC3,color:#593A7D,stroke-width:1.5px;
    classDef intervention fill:#EAEFFD,stroke:#7B8FC6,color:#344F87,stroke-width:1.5px;
    linkStyle default stroke:#63768D,stroke-width:1.5px;
```

[Open diagram as SVG](diagrams/flight_01_normal_en.svg)

**Figure 1: Normal FSD route flight.** The entry sequence takes the existing flight state into account. A route leg aligns with the target, performs the jump and evaluates arrival. A requested warm handover is handled at the intended confirmed boundary. Honk, passage around the star, the refueling decision and positioning for the next leg follow.

The honk runs in an auxiliary worker. The diagram condenses individual internal checks; needing fuel alone is not sufficient for refueling—the scoop and a suitable star must also be present. The absence of another jump target can mean that the route is complete or that Supercruise Assist should follow. No VSS handover occurs in the base configuration being demonstrated.

Sources: [S11: ED_AP.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/ED_AP.py) · [S7: EDAPEarlyFSD.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/EDAPEarlyFSD.py) · [S12: AFC2SurveyFlight.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/AFC2SurveyFlight.py)

# 04  Interventions within a jump attempt

```mermaid
flowchart TD
    %% Repeated end fields, if present, denote the same outcome.
    start("`Current jump attempt`"):::start
    due{"`Watchdog armed
+ time up?`"}:::decision
    guard{"`FSD unowned;
state/target valid?`"}:::decision
    request("`Request FSD once
Await confirmation`"):::intervention
    transition{"`Jump transition?`"}:::decision
    light{"`Lighthouse active
or permitted?`"}:::decision
    recovery("`Guarded
realignment`"):::intervention
    lighthouse("`Exclusive visual search
Bounded individual trials`"):::intervention
    regular("`Normal flight
or waiting`"):::normal
    hold("`No new FSD keypress
Pause / error`"):::normal
    arrival("`Verify arrival
Return / error`"):::success
    start --> due
    due -->|"no"| regular
    due -->|"yes"| guard
    guard -->|"no"| hold
    guard -->|"yes"| request
    request -->|"confirmed"| transition
    transition -->|"yes"| arrival
    transition -->|"no"| light
    light -->|"no"| recovery
    light -->|"yes"| lighthouse
    recovery --> transition
    lighthouse --> transition
    classDef normal fill:#EAF3FF,stroke:#648CC4,color:#183B61,stroke-width:1.5px;
    classDef decision fill:#FFF5D9,stroke:#C5A65A,color:#654E1D,stroke-width:1.5px;
    classDef start fill:#DDF1EC,stroke:#518D80,color:#164F45,stroke-width:1.5px;
    classDef success fill:#E4F4ED,stroke:#5B9B7D,color:#245840,stroke-width:1.5px;
    classDef failure fill:#FDECEC,stroke:#C77575,color:#713A3A,stroke-width:1.5px;
    classDef optional fill:#F2EAFE,stroke:#9B7DC3,color:#593A7D,stroke-width:1.5px;
    classDef intervention fill:#EAEFFD,stroke:#7B8FC6,color:#344F87,stroke-width:1.5px;
    linkStyle default stroke:#63768D,stroke-width:1.5px;
```

[Open diagram as SVG](diagrams/flight_02_watchdog_lighthouse_en.svg)

**Figure 2: Conditional Watchdog and Lighthouse interventions.** The Watchdog can request its intended FSD attempt only after it has been armed and the context checks have passed. An existing charge is adopted; another keypress must not blindly switch it off again. Lighthouse requires the corresponding confirmed forced charge, its permissions and the relevant lack of visual progress.

Lighthouse retires the previous Watchdog when it takes over. The optional recovery timeout does not limit the active Lighthouse search. A successful authorization or a visible jump transition is not yet a confirmed arrival. Bounded corrective movements and the more detailed guards are described in the code and the options catalog.

Sources: [S7: EDAPEarlyFSD.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/EDAPEarlyFSD.py) · [S8: EDAPLighthouseSearch.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/EDAPLighthouseSearch.py)

# 05  Errors, resumption and optional services

```mermaid
flowchart TD
    %% Repeated end fields, if present, denote the same outcome.
    start("`Technical error`"):::start
    choose{"`Which path
is permitted?`"}:::decision
    stop_none("`Route remains
stopped`"):::failure
    auto("`Auto Recovery
Capture failure /
RecoveryTimeout`"):::intervention
    a("`Bounded restart
Check the context`"):::intervention
    resume_a("`Resume
FSD Route Assist`"):::success
    stop_a("`Route remains
stopped`"):::failure
    arrival("`Arrival Recovery
Exact error;
arrival candidate`"):::intervention
    b("`Wait passively
Verify arrival`"):::intervention
    resume_b("`Resume
FSD Route Assist`"):::success
    stop_b("`Route remains
stopped`"):::failure
    srs("`SRS · experimental
StarDrop + enabled
Service ready`"):::optional
    c("`Exclusive handover
Verify handback`"):::optional
    resume_c("`Resume
FSD Route Assist`"):::success
    stop_c("`Route remains
stopped`"):::failure
    start --> choose
    choose -->|"none"| stop_none
    choose --> auto
    auto --> a
    a -->|"successful"| resume_a
    a -->|"otherwise"| stop_a
    resume_a ~~~ stop_a
    choose --> arrival
    arrival --> b
    b -->|"verified"| resume_b
    b -->|"otherwise"| stop_b
    resume_b ~~~ stop_b
    choose -.-> srs
    srs -.-> c
    c -.->|"verified"| resume_c
    c -.->|"otherwise"| stop_c
    resume_c ~~~ stop_c
    classDef normal fill:#EAF3FF,stroke:#648CC4,color:#183B61,stroke-width:1.5px;
    classDef decision fill:#FFF5D9,stroke:#C5A65A,color:#654E1D,stroke-width:1.5px;
    classDef start fill:#DDF1EC,stroke:#518D80,color:#164F45,stroke-width:1.5px;
    classDef success fill:#E4F4ED,stroke:#5B9B7D,color:#245840,stroke-width:1.5px;
    classDef failure fill:#FDECEC,stroke:#C77575,color:#713A3A,stroke-width:1.5px;
    classDef optional fill:#F2EAFE,stroke:#9B7DC3,color:#593A7D,stroke-width:1.5px;
    classDef intervention fill:#EAEFFD,stroke:#7B8FC6,color:#344F87,stroke-width:1.5px;
    linkStyle default stroke:#63768D,stroke-width:1.5px;
    linkStyle 1 stroke:#BA7474,stroke-width:1.5px;
    linkStyle 4 stroke:#5B9B7D,stroke-width:1.5px;
    linkStyle 5 stroke:#BA7474,stroke-width:1.5px;
    linkStyle 9 stroke:#5B9B7D,stroke-width:1.5px;
    linkStyle 10 stroke:#BA7474,stroke-width:1.5px;
    linkStyle 14 stroke:#5B9B7D,stroke-width:1.5px;
    linkStyle 15 stroke:#BA7474,stroke-width:1.5px;
```

[Open diagram as SVG](diagrams/flight_03_recovery_en.svg)

**Figure 3: Recovery according to the error.** These routines do not form a fixed recovery ladder. Auto Recovery handles eligible RecoveryTimeout/capture failures. After the original cleanup, Arrival Recovery applies only to three precisely named terminal transition errors: normal flight, Watchdog or Lighthouse with a transition begun but arrival unconfirmed. SRS requires a confirmed StarDrop, explicit opt-in, fresh confirmation that the service is ready, and a valid context. Repeated end fields denote the same state and are shown separately for each path to keep the diagram readable.

Arrival Recovery observes passively during its waiting phase. The existing route mission resumes only after arrival has been checked again. SRS remains experimental and is off in the base configuration shown. Without the appropriate permissions, the flight remains stopped; the presence of a module name does not automatically authorize it to take control.

Sources: [S11: ED_AP.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/ED_AP.py) · [S9: EDAPAFC.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/EDAPAFC.py) · [S10: AFC2ArrivalRecovery.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/AFC2ArrivalRecovery.py) · [S13: AFC2SRS.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/AFC2SRS.py)

# 06  Why measurements and images are collected

The additional measurements are intended to **enable later analysis and targeted optimization**. A text log saying “target not found” leaves many possible causes unresolved. An associated reference image can show whether the target was obscured, the crop was wrong, the background was too bright or several image features looked similar. Measurements and timing information help associate the observation with the correct part of the flight.

The scientific idea lies in the working method: observe, record the conditions, develop an explanation, make a targeted change and check the result again. Inspiration from astronomy and image processing led, among other things, to comparisons of multiple images, contrast analysis and investigation of star brightness. This describes a methodological aim, rather than a scientifically validated overall control system.

## Perception, archiving and learning serve different purposes

Compass/target detection and the active Lighthouse search provide information for current control decisions. A preview makes that information visible. An image archive stores material for later investigation. An adaptive steering curve or the explicitly experimental Adaptive Vision, by contrast, can actually affect future control decisions.

The distinction is therefore: **collecting measurements is not automatically learning, and learning is not always merely passive recording.** Additional storage can be disabled selectively for the collections below; the image recognition needed for navigation remains a separate function.

| Collection / switch | Purpose of the data | Default and storage behavior |
| --- | --- | --- |
| Learn star brightness / star_learning | Compact brightness histograms linked to the observation context, for later threshold and failure analysis. No automatic threshold changes. | On. Measurement files are appended to; a bounded internal buffer is not evidence of an overall disk-storage limit. |
| Star reference capture / star_reference | WGC arrival references and contrast/area measurements; analysis during hyperspace idle time. Star class and available temperature/radius data support diagnostic comparisons. | Off. Up to 2,000 measurement rows and 128 JPGs; older images from this reference collection are rotated. |
| AHC reference collection / ahc_collect | Passive compass and target references with metadata; unverified samples do not become a trained model merely by being collected. | On. Default 128 MiB; collection stops when the limit is reached, and existing images are retained. |
| Enable training photos / photo_enabled | WGC images during departure/charging for later analysis and training preparation. The storage switch does not change flight recognition. | Off. Separate image-count and MiB limits; 0 means unlimited. Collection stops at the limit, and old files are not deleted. |
| Save Lighthouse diagnostic images / lighthouse_images | Saved original, candidate and filtered images help explain the active search afterward. | On. Can be disabled independently of Enable Lighthouse. No unsupported general disk-storage limit is claimed here. |

Sources: [S14: docs/AFC-settings-schema.json](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/docs/AFC-settings-schema.json) · [S15: EDAPAHC.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/EDAPAHC.py) · [S16: EDAPStarReference.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/EDAPStarReference.py) · [S17: EDAPDeparturePhotos.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/EDAPDeparturePhotos.py) · [S8: EDAPLighthouseSearch.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/EDAPLighthouseSearch.py) · [S7: EDAPEarlyFSD.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/EDAPEarlyFSD.py)

## What the astronomy connection means in practice

The AFC diagnostic routine **StarReference** can examine how image brightness and contiguous bright areas relate to star class and other available stellar parameters. This helps assess whether an observed effect is more closely related to the star, its rendering or recognition. The central image crop used for this purpose is an uncalibrated approximation; it does not establish verified star segmentation or a physical measuring instrument.

The **AFC/Lighthouse Vision Lab** is a diagnostic tool included in AFC. It compares different processing variants of the same captured game image to help investigate image-recognition problems.

The **VSS Vision Lab** is a separate small test and research environment for experiments with image recognition. It is not part of AFC and is neither supplied nor installed with this preview. The similar name refers to an independent research tool here.

The read-only **Roll Shadow** observer (AFCRollShadow.py) evaluates observed roll movements and possible calibration corrections; it sends no flight inputs and does not apply its suggestions automatically. Active curve adaptation and Adaptive Vision are therefore described separately.

## Disabling collection and managing resources

The collection switches are listed in the developer section. Disabling a collection prevents future additional recordings once the setting has taken effect; it does not indiscriminately delete the data already collected. Preview, live web images and storage have separate switches. “Preview off” therefore does not mean “image recognition off.”

Passive means that the collection issues no flight commands of its own. Processing and storage still consume computing time and storage space. Bounded collections and optional additional recording help match the amount of data to the test objective. The catalog documents the build defaults; the actual laptop values must be determined from its configuration.

Sources: [S18: EDAPVisionLab.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/EDAPVisionLab.py) · [S19: AFCRollShadow.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/AFCRollShadow.py) · [S20: EDAPAdaptiveVision.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/EDAPAdaptiveVision.py) · [S21: EDAPLiveVision.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/EDAPLiveVision.py)


# 07  Menu structure and everyday operation

The interface grew to accommodate multiple flight computers, shared settings, additional services and diagnostic functions. Its redesign therefore groups three tasks: **operation in the Main area**, **observation in Mission Timer and Data Bus**, and **configuration in Configuration**. Collection and development options that are needed less often are accessible separately.

The original FC pages Settings, Debug/Test and Calibration have been organised centrally as Live pages. They still exist in the code. This keeps the operational FC view clearer; settings described by a schema can also be displayed and edited without a running FC. A greyed-out action can indicate an unsuitable state or missing readiness.

## Status terminology

| Term | Meaning in this interface |
| --- | --- |
| **ACTIVE** | This FC holds the active role/input authority. It does not automatically mean that an FSD route flight is currently running. An active FC can be in mission mode **IDLE**. |
| **STANDBY / READY** | The process exists and is prepared as a target; there is no second FC controlling the ship simultaneously. Warm handover requires fresh readiness from the compatible target. |
| **OFFLINE / stopped** | The module process is not running. This is the prerequisite for settings with `apply=offline`. Stopping only a flight task is not sufficient. |

In Sub Mode, **Installiert** (installed), **Prozess** (process), **Bereit** (ready), **Aktiviert** (enabled) and **Steuerung** (control) are displayed separately. Installing or starting SRS does not, by itself, give it control authority. SRS and VSS remain switched off for the initial presentation. Their visible integration points explain how the system can be extended.

## Main: module processes

| Exact UI label | Actual effect | Limits / distinction |
| --- | --- | --- |
| **Start FC-A**, **Start FC-B**, and correspondingly **Start SRS** | Starts the selected module's process. The first navigation FC receives the active role; when an active instance already exists, another navigation FC starts as a prepared standby. SRS starts in standby. | Starting the process is not an explicit start of the FSD Route Assist. An ongoing handover, update, already running process or interrupted update can block startup. |
| **Shutdown FC-A / FC-B / SRS** | Requests an orderly shutdown. A shutdown signal is sent to a standby; for the active FC, the `stop-worker` command is forwarded to the FC. | An active navigation FC cannot be shut down this way while another navigation standby exists: transfer authority first or shut down the standby. SRS/VSS in standby are treated differently from additional navigation FCs. |
| **Force shutdown …** | Forces termination of the managed navigation-FC or SRS process; active input authority is revoked. | Unsaved session data may be lost; this triggers **no automatic takeover** by the other FC. There is a local confirmation dialog and a confirmation flag in the web interface. VSS has a special path for saving its session, so this must not be described as an immediate `kill` for every module type. |
| **Autostart** on service pages | Saves the startup preference for the corresponding service. | Available locally only. A service being ready to start is not the same as enabling a flight Sub Mode. |
| **Shutdown active FC** | The same orderly shutdown function for the currently active FC. | Distinct from **Stop all assists**: this terminates the FC process. |

## Main: handovers

| Exact UI label | Actual effect |
| --- | --- |
| **Target FC** | Selects a target compatible with the current mission and handover contract. Selecting it alone transfers nothing. |
| **Warm handover** | Requests a handover at a confirmed module checkpoint. The current FC continues flying until that point. The target must be registered as READY; its readiness must be no more than five seconds old. Exclusive input authority is transferred only after validation. The previous FC is parked. |
| **Cold handover** | Immediately revokes the previous FC's authority and terminates its process. Takeover by a compatible target is then prepared. In a freshly verified safe cockpit state, the Supervisor may issue a zero-throttle command. This affects the flight; it is not a harmless display function. |
| **Cancel pending warm handover** | Cancels a warm handover that has not yet transferred authority. The computers normally remain running. Once authority has been revoked/transferred, this cancellation is no longer freely available. |
| **Modulauftrag stoppen** | Context-dependent label for the same cancellation control during an SRS/VSS task or an unresolved handback. In that case, the module task is stopped. |
| **Rücknahme prüfen** | Appears when a handback is held or unresolved. Requests another check before returning control to the original FC. Available locally only. The button does not itself authorise flight. |

## Main: commands of the active module

| UI | Command | Purpose |
| --- | --- | --- |
| **Start / Stop FSD Route Assist** | `fsd.route.toggle` | Starts or stops the FSD Route Assist in the active navigation FC. |
| **Stop all assists** | `flight.stop` | Sends a request to stop the assist functions to the active module. Shutting down the process is a different action. If a VSS task is involved, the shared cancellation path is used. |
| **Reset flight statistics** | `flight.stats.reset` | Resets flight statistics through the active FC. This changes data; it is not merely a display operation. |

The Supervisor / handover log area can be filtered by order, severity and search text; Auto Scroll follows new entries. These filters change the display, not flight decisions that have already been made.

## Mission Timer and flight statistics

This page displays data already published by the FC. The timer is an observation instrument. Changing the display or a statistical analysis does not itself optimise the flight.

| Display / option | Meaning |
| --- | --- |
| **CURRENT SYSTEM** / **LAST CONFIRMED SYSTEM**, **NEXT SYSTEM**, **STAR CLASS** | Verified or last-confirmed navigation data. Stale data or data for a ship in transit are shown as such rather than presented as a current position. |
| **SESSION ACTIVE TIME**, **TIME IN SYSTEM**, **FSD IN**, **FSD STATUS** | Time and FSD-state displays from the existing FC snapshot. |
| **MIN TIME (SESSION)**, **AVG TIME (SESSION)**, **MAX TIME (SESSION)** | Measured jump intervals for the session. |
| Jump bars | Recent jumps, with details on hover; refuelling and Watchdog/Lighthouse/Failsafe involvement may be marked. |
| **ETA TO DESTINATION**, route progress | Estimated remaining time and number of jumps. A missing route is shown as **Route unavailable**. The ETA is an estimate, not a promise of success. |
| **WATCHDOG STATISTICS – CURRENT SESSION** | Starts, Expired, Completed, Failed. |
| **LIGHTHOUSE STATISTICS – CURRENT SESSION** | Activations, Recovered, Failed, In progress; also success rate, average/maximum duration and interruptions where measured. |
| **AUTO RECOVERY** / **ARRIVAL RECOVERY** | Separate state/result displays for these mechanisms. These are not SRS success messages. |
| **Flight statistics** | Opens the history containing jump intervals, alignment time after star avoidance and yaw/pitch pulses. Table: Arrival, Duration, Refuel, Net flight, WD, LH, FS, From, To. |
| **Reset statistics** | Explicitly asks whether to delete all lifetime and session flight statistics. According to the dialog, learning data remain separate. The reset command is then sent to the active FC. |

## Data Bus

The bus view makes connections, message traffic and published states visible. It helps determine whether a module is still supplying current data and whether displayed information is stale. Receiving a READY signal does not replace the other checks required for a control handover.

Sources: [S5: AFCAlphaSupervisor.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/AFCAlphaSupervisor.py) · [S22: AFC2NativeUI.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/AFC2NativeUI.py) · [S23: AFC2TimerView.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/AFC2TimerView.py) · [S24: AFC2Mission.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/AFC2Mission.py) · [S25: AFC2Observation.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/AFC2Observation.py) · [S6: AFC2Control.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/AFC2Control.py) · [S26: AFC2SubMode.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/AFC2SubMode.py)


# 08  Configuration, modules and displays

## Configuration Management

This page controls which compatible settings are shared between navigation FCs. Shared options, personal ship calibration, runtime state and a complete installation are different categories of data.

| Exact UI label | Effect |
| --- | --- |
| **Mode: Shared** | Mutually compatible idle settings that navigation FCs declare as shareable are shared centrally. This does not make every file or parameter identical. |
| **Mode: Independent** | No options are applied jointly; local FC values remain authoritative. Automatic transfer of learning data during handover is not enabled in this mode, even if the checkbox was previously selected. |
| **Mode: Hybrid** | Only the selected compatible setting groups are shared. |
| **Source FC** | The source from which the values to be shared are taken when the mode is applied. This is not automatically the active FC. |
| Group checkboxes | Determine the shared groups in Hybrid mode. |
| **Transfer compatible learning data on handover** | Allows compatible learning data to be transferred at the handover point. This is neither general file synchronisation nor the start of training. The transfer additionally checks for the same module type and a mode other than Independent. |
| **Apply configuration mode (all FCs stopped)** | Saves/applies the mode, groups, source and learning-transfer preference. All workers must be stopped, and handovers and updates must be complete. |
| **Profile / defaults scope** | Determines whether the following profile/default operation applies to Shared or to a particular FC. |
| **Copy source → target** | Copies compatible local options from the source FC to the target FC. Options already managed as Shared are excluded. |
| **Restore defaults (scope)** | Restores the defaults defined by the relevant schema within the selected scope. |
| **Profile**, **Save profile**, **Load profile** | Saves or loads compatible setting values as a named profile in `configuration-profiles`. This is not a complete installation or a flight-state backup. Even saving a profile is protected by the offline requirement here. |
| **Compare settings** | Compares the supported effective values of source and target; display only. |

## Settings for a particular FC

Under each FC are its schema-defined groups, together with Live Settings, Live Debug/Test, Live Calibration and FC Updates. The Live pages require that particular FC to be running. Reload loads saved values into the relevant view; Save settings saves the displayed group according to its application contract.

Calibration and settings transfers check the source/target module and matching contracts. Calibrations remain specific to each FC. Copying settings does not replace checking whether a calibration matches your own ship and display configuration.

Sources: [S27: AFC2Config.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/AFC2Config.py) · [S28: AFC2ConfigView.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/AFC2ConfigView.py) · [S5: AFCAlphaSupervisor.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/AFCAlphaSupervisor.py)

## Flight Computer Modules

Module management changes the composition of the installation. Adding, unloading, reloading or deleting modules requires the designated maintenance conditions: all FC processes stopped, no active authority, no pending handover and no update. An FC that is merely idle in state IDLE is still a running process.

| Exact UI label | Effect / condition |
| --- | --- |
| **Update** in a module row | Opens that module's individual update page. Does not perform an update yet. |
| **Protected** for A/B | The base FCs A and B cannot be unloaded/deleted here. This label concerns module management; it does not automatically mean that the source code of every flight function is immutable. |
| **Unload** | Removes an additional module from the active registry and interface. Program files, settings and logs are retained; the slot ID remains reserved. Confirmation is provided. |
| **Reload** | Registers a previously unloaded module again with its retained data. This callback does not automatically start its process. |
| **Delete…** | Permanently removes an already unloaded additional module, including its local settings, calibration and logs. Local only, with explicit confirmation. |
| **Add navigation FC** | Obtains the navigation package corresponding to the Supervisor version and adds another independent navigation-FC instance. |
| **Add module ZIP** | Installs a locally selected, verified module archive; the dialog points out that it contains executable Python code. Local only. |
| **SRS installieren** / **VSS installieren** | Obtains the official service package that has been checked for compatibility. Local only. Services already registered or unloaded are not added a second time. |

Sources: [S5: AFCAlphaSupervisor.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/AFCAlphaSupervisor.py)

## Logging

**Log destination (all modules)** configures an additional central diagnostics mirror. Browse selects the target folder, Apply saves it, and Local only switches off the additional mirror. Local logs remain the source of record. The destination is organised by host and AFC-2.0; the setting is stored in afc2-log-settings.json. Background copies are attempted approximately every ten seconds. If the destination is unavailable, the problem is reported and mirroring is stopped.

**Export Star Learning Data** and **Export Complete Learning Data** create local ZIP exports of the files catalogued for those purposes. They do not delete data or train models, and they do not automatically send data to ChatGPT or the developer. The native export buttons use a Save dialog, cannot be operated through the web interface, and reject totals over 512 MiB in this path.

Sources: [S5: AFCAlphaSupervisor.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/AFCAlphaSupervisor.py) · [S29: AFC2Logs.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/AFC2Logs.py)

## On-Screen Display

The additional compact OSD displays existing UI data. It is separate from the classic EDAP overlay and FSD activation ring. It does not request a new screen capture itself. Permission to display it takes account of the OSD's exclusion from WGC captures; if exclusion is not confirmed or capture conflicts exist, it remains hidden.

| UI | Default | Effect |
| --- | --- | --- |
| **Enable extended OSD** | off | Enables the additional OSD when the display/capture prerequisites are met. |
| **Classic EDAP status (optional)** | off | Includes the classic EDAP status in the additional display. |
| **Mission statistics and route progress** | on | Shows the mission/route block. |
| **Rescue statistics** | on | Shows the rescue-statistics block. |
| **Last 10 jumps** | on | Displays the last ten jumps. |
| **Active rescue countdown / state** | on | Displays the active rescue countdown/state. |
| **Show dark background** | on | Draws a dark background. |
| **X offset (game client px)** | 50 | Horizontal offset within the game window, 0–8,000 px. |
| **Y offset (game client px)** | 90 | Vertical offset, 0–8,000 px. |
| **Font size (px)** | 12 | 9–24 px. |
| **Opacity (%)** | 85 | 20–100%. |
| **Reload** | – | Loads saved values into the form fields. |
| **Save OSD settings** | – | Writes `afc2-osd.json`; a compatible active FC reads this display-only preference. No general FC shutdown is required. |

Sources: [S30: AFC2OSD.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/AFC2OSD.py)

## Arrival Recovery

**Enable Arrival Recovery** and **Save Arrival Recovery settings** save afc2-arrival-recovery.json. If the file is absent, the function is enabled by default; an invalid file is not treated as authorisation. This save callback does not require the FC to be fully stopped. A path that is already waiting continues checking whether the function is enabled.

The switch affects the additional passive waiting window after the designated terminal arrival errors. It does not start an optical search or enable SRS. The duration can be configured in Developer Options. Switching it off retains the original terminal stop.

Sources: [S10: AFC2ArrivalRecovery.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/AFC2ArrivalRecovery.py)

## Web Interface

**Enable Web**, the port field and **Apply Web** control the local Supervisor web server. The permitted port range is 1024–65535, with a default of 8765. Apply Web is available locally and restarts the server with the new setting where applicable. The values are stored in afc2-web-settings.json. The implementation is intended for private/trusted local address contexts.

The browser interface presents the same existing controls. Enabled control buttons can trigger real actions. **Live images** is a separate image subscription for this web view; switching it off disables neither flight recognition nor all diagnostic collections. **Interface scale** scales the browser display, and **Reset** resets that scale. Actions reserved for local operation remain marked accordingly.

Sources: [S31: AFC2Web.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/AFC2Web.py) · [S5: AFCAlphaSupervisor.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/AFCAlphaSupervisor.py)

## Updates

| UI | Effect / prerequisites |
| --- | --- |
| **Check for Updates**, quick button **⟳** | Looks for a suitable update offer; does not yet load a new running flight routine. An offer requires a tag, description of changes, SHA256 and commit reference. |
| **Install Update**, quick button **↓** | Downloads/verifies the offered complete update and launches the updater after approval; AFC is restarted. Before installation, all FCs and services must be stopped and maintenance/handover operations completed. A completed download is retained if approval to proceed is missing. |
| **Install local ZIP** | Opens a verified AFC update archive locally. Available locally only. The same installation restrictions apply. |
| **Vorversion** | Restores the available backed-up program version, including the module assignment, and restarts AFC. Local only; requires an existing rollback backup. This must not be described as a universal reset of all user data. |

The individual pages **FC Updates / SRS · Updates / VSS · Updates** are separate. Updates suchen checks the offer, Update installieren updates the individual module, Local ZIP opens a local module archive, and Vorige Modulversion wiederherstellen uses that module's existing rollback backup. As a basic requirement, the affected module must be stopped; pending handovers, reservations or interrupted updates can impose additional restrictions. Local ZIP is reserved for local operation.

Sources: [S5: AFCAlphaSupervisor.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/AFCAlphaSupervisor.py) · [S28: AFC2ConfigView.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/AFC2ConfigView.py) · [S32: EDAPUpdater.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/EDAPUpdater.py)


# 09  Developer Options: distinguishing collection from intervention

**Configuration → Developer Options → Developer Options…** opens an additional, non-modal window. Close closes this window. The FC tabs offer selected advanced settings; alongside them are the installation-wide recovery policy and permission to transfer legacy calibration.

The area contains **21 actual settings**: twelve FC schema fields, seven time values and two further checkboxes. The twelve FC fields are part of the complete catalogue of 38 options in the next chapter, where their defaults, ranges and precise effects are explained.

| Group | Visible FC options | Classification |
| --- | --- | --- |
| Lighthouse | Enable Lighthouse; Save Lighthouse diagnostic images | Active optical rescue, with separately switchable image storage. |
| Recovery & Failsafe | Enable recovery timeout; Auto Recovery after timeout; Auto Recovery attempts (0 = off) | Active recovery conditions and attempt limit. |
| Star Learning | Learn star brightness; Star reference capture | Passive measurement/reference collections for later analysis. |
| Vision & Recognition | AHC reference collection; AHC limit (MiB) | Passive HUD references with a storage limit. |
| Training photos | Enable training photos; Maximum photos (0 = unlimited); Storage limit (0 = unlimited) | Passive additional WGC recording with two independent limits. |

Reload and Save settings apply to the displayed group. Nine of these FC fields support Idle application and Shared configuration; the three Training photos fields are local and require a stopped FC under the central contract. Opening the window does not automatically enable the functions.

Some internal filter IDs are not yet defined as options in the Alpha52 schema. They do not create additional visible functions. Live Debug/Test is a different menu branch; diagnostic headings alone do not tell you whether the test actions present there can issue inputs.

Sources: [S28: AFC2ConfigView.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/AFC2ConfigView.py) · [S14: docs/AFC-settings-schema.json](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/docs/AFC-settings-schema.json)

## Transferring legacy resolution calibration

**Enable legacy resolution calibration transfer** is off by default and saves its preference in afc2-display-settings.json. The switch permits transfer of the old Resolution / template scales group, which is otherwise blocked. It does not itself transfer values, change the game resolution or start calibration.

The actual transfer still requires the source/target FC to be stopped, handovers/updates to be complete, and matching contracts. The old resolution file is retained for compatibility.

## Recovery & Abort Handling: installation-wide limits

These settings are stored together in afc2-recovery-policy.json. They apply to the installation and compatible modules, independently of the Shared/Independent mode of the FC options. **Save settings** is blocked while any worker is running or a handover or update is pending. **Reload** loads the file. **Original defaults** initially only fills in the fields; Save settings writes them to disk. According to the dialog, they take effect at the next worker start.

### Arrival Recovery wait (s) / `arrival_wait`

**Default:** 120 s · **Range:** 60–300 s

Additional passive observation window after the terminal arrival timeout. No active control occurs within the waiting function.

### Arrival: previous controller stop (s) / `arrival_worker_wait`

**Default:** 3 s · **Range:** 3–30 s

The Arrival path may wait this long for previous controller threads to end. If they are still active afterwards, it aborts rather than continuing in parallel.

### Watchdog: WGC unavailable (s) / `watchdog_capture_wait`

**Default:** 12 s · **Range:** 12–60 s

Tolerated temporary WGC unavailability during ongoing Watchdog observation. The Watchdog pauses in this state; exceeding the limit produces a failure. This does not authorise blind control.

### Forced FSD: status unavailable (s) / `forced_status_wait`

**Default:** 20 s · **Range:** 20–120 s

Waiting budget for missing status during forced FSD charging. If status does not become available again, the path ends this operation with an error.

### Auto Recovery: previous controller stop (s) / `auto_worker_wait`

**Default:** 8 s · **Range:** 8–30 s

Join/wait budget for each previous subordinate worker during restart preparation. Workers that are still alive prevent a concurrent restart.

### SRS: guard retry (s) / `srs_guard_retry`

**Default:** 0.6 s · **Range:** 0.6–5.0 s, in 0.1 s steps

A brief retry of status/context checks before a guarded SRS action; permitted only with no held inputs, its own authority and an unchanged context. A waiting interval cannot replace a valid guard result.

### SRS: invalid observation (s) / `srs_invalid_wait`

**Default:** 2 s · **Range:** 2–15 s

When an observation is invalid, SRS releases inputs, revokes permission for the escape manoeuvre and tolerates the gap up to this budget; beyond it, the operation fails.

### Arrival Recovery: wait for temporarily missing/unreadable data instead of aborting / `retry_transient_arrival`

**Default:** off · **Range:** on/off

Only within the existing passive Arrival wait: temporarily missing identity/system data, a missing arrival address, an unknown fuel level or applicable read/JSON errors may be observed again. Confirmed danger, a changed ship/Commander, route changes, an unexpected system or an operator stop remain reasons to abort. No flight commands are sent when evidence is missing.

Sources: [S33: AFC2RecoveryPolicy.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/AFC2RecoveryPolicy.py) · [S10: AFC2ArrivalRecovery.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/AFC2ArrivalRecovery.py) · [S7: EDAPEarlyFSD.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/EDAPEarlyFSD.py) · [S11: ED_AP.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/ED_AP.py) · [S28: AFC2ConfigView.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/AFC2ConfigView.py) · [S34: modules/star-recovery/StarRecoveryCore.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/modules/star-recovery/StarRecoveryCore.py)

Longer waiting budgets do not replace valid state checks. At the same time, other Developer switches can change the scope of active rescue, such as Enable Lighthouse or an Auto Recovery limit of zero. The entire developer area must therefore not be described as purely passive diagnostics.



# 10  Complete AFC option catalogue

This catalogue covers **all 38 options in the Alpha 52 navigation schema**. The labels match the application interface; the explanations describe the code paths that were actually reviewed.

**Defaults are build defaults, not values read from the laptop.** Existing individual settings may differ. Application timing refers to central Configuration: **Idle** means application at a suitable idle state; saved changes may initially remain pending. **Offline** means that the selected FC process must be stopped and the setting is applied when it starts. Stopping an assist alone is not sufficient.

27 options are declared Idle/shared-capable, and eleven Offline/local. Shared applies only between compatible navigation FCs; Hybrid shares the selected compatible groups. SRS/VSS service schemas and personal calibrations are not automatically included. Older local diagnostic controls sometimes use their own application paths; the central contract must not be applied to every internal setter function.

Sources: [S14: docs/AFC-settings-schema.json](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/docs/AFC-settings-schema.json) · [S27: AFC2Config.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/AFC2Config.py) · [S28: AFC2ConfigView.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/AFC2ConfigView.py)

## Watchdog

### Enable Watchdog

**Default:** On · **Values:** On / Off · **Application:** Idle · shared-capable

**Location:** Configuration → Flight Computer → Watchdog

**ID:** `watchdog_enabled` · **File/key:** `configs/afc_options.json` → `watchdog_enabled`

Enables additional monitoring when navigation does not progress to the next jump after passing the star. Following a confirmed forward alignment, or an eligible startup/stall path, the Watchdog can request FSD charging once. It continues to check the game state and the selected destination.

An active reliability function. It is not a general background restart mechanism or SRS star recovery. At expiry, the optical clearance can be bypassed, so this is more than a warning message.

Sources: [S7: EDAPEarlyFSD.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/EDAPEarlyFSD.py)

### Watchdog delay (seconds)

**Default:** 30 · **Values:** 30–300 s; step 15 · **Application:** Idle · shared-capable

**Location:** Configuration → Flight Computer → Watchdog

**ID:** `watchdog_seconds` · **File/key:** `configs/afc_options.json` → `watchdog_seconds`

Waiting time from the point at which the Watchdog has been armed until its one-time FSD attempt. The countdown does not automatically start when the program starts or immediately upon every arrival. Certain states pause or discard it; individual missing optical samples do not extend a running countdown.

Distinguish this from the separate progress, capture and recovery time limits. The code rounds to 15-second steps and limits the value to 30–300 seconds.

Sources: [S7: EDAPEarlyFSD.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/EDAPEarlyFSD.py) · [S9: EDAPAFC.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/EDAPAFC.py)

## Recovery & Failsafe

### Enable recovery timeout

**Default:** Off · **Values:** On / Off · **Application:** Idle · shared-capable

**Location:** Configuration → Developer Options → FC → Recovery & Failsafe

**ID:** `recovery_timeout_enabled` · **File/key:** `configs/afc_options.json` → `recovery_timeout_enabled`

Enables the optional time limit for FSD charging forced by the Watchdog that has not yet completed. This particular time limit does not apply when the switch is off. Other checks of game state, data freshness or failed transitions remain in place.

Developer option. The schema/program default is OFF. Once Lighthouse takes over optical recovery, this timer is suspended; it is not an overall duration limit for Lighthouse.

Sources: [S7: EDAPEarlyFSD.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/EDAPEarlyFSD.py)

### Recovery timeout (seconds)

**Default:** 120 · **Values:** 1–86400 s; step 1 · **Application:** Idle · shared-capable

**Location:** Configuration → Flight Computer → Recovery & Failsafe

**ID:** `recovery_timeout_seconds` · **File/key:** `configs/afc_options.json` → `recovery_timeout_seconds`

Sets the optional recovery time limit, measured from the start of the forced FSD charge attempt. The value applies only while Enable recovery timeout is on, no jump has been confirmed and Lighthouse is not active.

Central schema range: 1–86,400 seconds. The older direct AFC setter checks only a minimum of 1 second; this documentation uses the stricter central UI contract.

Sources: [S7: EDAPEarlyFSD.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/EDAPEarlyFSD.py) · [S9: EDAPAFC.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/EDAPAFC.py)

### Auto Recovery after timeout

**Default:** On · **Values:** On / Off · **Application:** Idle · shared-capable

**Location:** Configuration → Developer Options → FC → Recovery & Failsafe

**ID:** `recovery_timeout_auto` · **File/key:** `configs/afc_options.json` → `recovery_timeout_auto`

Allows a handoff to Auto Recovery after an eligible recovery timer expires. A confirmed FSD charge must first be cancelled in a controlled manner, and FSD idle must be verified. If this option is off or the attempt limit is zero, this path ends with an error instead of an automatic restart attempt.

Developer option. This does not permit blindly toggling an unknown FSD charge. It applies only with the recovery timer enabled and a positive Auto Recovery attempt limit.

Sources: [S7: EDAPEarlyFSD.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/EDAPEarlyFSD.py)

### Warning / compass realignment

**Default:** On · **Values:** On / Off · **Application:** Idle · shared-capable

**Location:** Configuration → Flight Computer → Recovery & Failsafe

**ID:** `warning_rescue` · **File/key:** `configs/afc_options.json` → `warning_rescue`

Allows alignment recovery using a confirmed warning triangle or suitable compass signals during an owned FSD charge. This includes bounded corrective movements and permission to enter further optical search/Lighthouse paths.

Has an active steering effect. The switch governs both recovery signals, not merely whether a warning symbol is displayed. OFF also blocks the corresponding Lighthouse permission, even if Enable Lighthouse is on.

Sources: [S7: EDAPEarlyFSD.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/EDAPEarlyFSD.py)

### Enable SRS

**Default:** Off · **Values:** On / Off · **Application:** Idle · shared-capable

**Location:** FC → Sub Mode

**ID:** `star_emergency` · **File/key:** `configs/afc_options.json` → `star_emergency`

Stores whether a confirmed star emergency may be delegated to the integrated, separately managed SRS module when that module is available and ready. The request is generated only at the terminal error boundary of the normal flight procedure; subordinate workers must have stopped before control can be transferred.

EXPERIMENTAL. SRS is integrated and connected as an optional extension; it remains OFF in the documented initial presentation profile. The historical key star_emergency remains, but this switch does not start the old internal star-escape routine. Installed, process running, ready, enabled and actual control ownership are different states. The user has so far reported successful practical testing only with the Caspian Explorer.

Sources: [S13: AFC2SRS.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/AFC2SRS.py) · [S26: AFC2SubMode.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/AFC2SubMode.py)

### Auto Recovery attempts (0 = off)

**Default:** 3 · **Values:** 0–10; step 1 · **Application:** Idle · shared-capable

**Location:** Configuration → Developer Options → FC → Recovery & Failsafe

**ID:** `auto_recovery_limit` · **File/key:** `configs/afc_options.json` → `auto_recovery_limit`

Limits automatic restart attempts after the capture failures or eligible recovery timeouts covered by this mechanism. Zero disables these automatic attempts. Failsafe flight temporarily uses fixed ship steering values; the normal state is restored after a confirmed arrival.

Developer option. It does not retry arbitrary errors indefinitely. Learned curves are not overwritten on this path; the previous configuration is preserved. Auto Recovery is independent of experimental SRS.

Sources: [S9: EDAPAFC.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/EDAPAFC.py) · [S11: ED_AP.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/ED_AP.py)

## FSD & Navigation

### VSS – Automatische Systemerkundung

**Default:** Off · **Values:** On / Off · **Application:** Idle · shared-capable

**Location:** FC → Sub Mode

**ID:** `vss_enabled` · **File/key:** `configs/afc_options.json` → `vss_enabled`

Prepared integration point for the automatic system-survey research project. The switch stores the preference for a possible future handoff to a suitable ready module; it neither installs the module nor grants control authority on its own.

RESEARCH / PLACEHOLDER. Not yet approved for release to the recipient and outside the demonstration scope. Open work concerns reliable perception, source reacquisition and a focused, complete investigation. Internal research approaches are not presented here. The option remains OFF in the base operating profile.

Sources: [S12: AFC2SurveyFlight.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/AFC2SurveyFlight.py) · [S26: AFC2SubMode.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/AFC2SubMode.py)

### Smooth steering

**Default:** Off · **Values:** On / Off · **Application:** Idle · shared-capable

**Location:** Configuration → Flight Computer → FSD & Navigation

**ID:** `smooth` · **File/key:** `configs/afc_options.json` → `smooth`

Uses a smoothed version of the existing rotation-rate curve when calculating the effective steering curve. Confirmed learning values receive greater weight. This calculation does not replace the stored raw curve.

Affects calculated control pulses. Smoothing is bypassed in Failsafe mode and when AFC is disabled.

Sources: [S9: EDAPAFC.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/EDAPAFC.py)

### Early FSD

**Default:** On · **Values:** On / Off · **Application:** Idle · shared-capable

**Location:** Configuration → Flight Computer → FSD & Navigation

**ID:** `early_fsd` · **File/key:** `configs/afc_options.json` → `early_fsd`

Allows the FSD charge request to begin inside the verified activation angle while fine alignment can continue. Requirements include confirmed passage of the star, a valid course, a suitable game state and a satisfied refuelling/scoop gate.

OFF disables the early charging path, not the whole normal FSD Route Assist and not automatically the Watchdog. A brightness warning alone does not prevent charging on this path.

Sources: [S7: EDAPEarlyFSD.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/EDAPEarlyFSD.py)

### Activation radius (degrees)

**Default:** 10 · **Values:** 1–10 deg; step 0.5 · **Application:** Idle · shared-capable

**Location:** Configuration → Flight Computer → FSD & Navigation

**ID:** `activation_angle` · **File/key:** `configs/afc_options.json` → `activation_angle`

Angular tolerance around the detected route destination for Early FSD; within this radius, charging can begin if the remaining checks pass. The same angle determines the geometry of the displayed activation ring.

An angular limit, not a pixel radius or a general safe distance from the star. A larger value permits charging earlier with more residual misalignment; the other checks are still required.

Sources: [S7: EDAPEarlyFSD.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/EDAPEarlyFSD.py)

### Show activation ring

**Default:** On · **Values:** On / Off · **Application:** Idle · shared-capable

**Location:** Configuration → Flight Computer → FSD & Navigation

**ID:** `fsd_overlay` · **File/key:** `configs/afc_options.json` → `fsd_overlay`

Displays the coloured activation ring in the flight overlay when FSD Route Assist and AFC are active and fresh, credible target geometry is available.

Display option. Hiding the ring does not disable Early FSD or its underlying recognition.

Sources: [S7: EDAPEarlyFSD.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/EDAPEarlyFSD.py)

## Lighthouse

### Enable Lighthouse

**Default:** On · **Values:** On / Off · **Application:** Idle · shared-capable

**Location:** Configuration → Developer Options → FC → Lighthouse

**ID:** `lighthouse_enabled` · **File/key:** `configs/afc_options.json` → `lighthouse_enabled`

Allows Lighthouse to act as the final optical recovery layer when normal alignment and the confirmed Watchdog charge attempt do not complete the jump. Lighthouse takes exclusive control within the existing route worker, replacing the previous optical search path there.

Developer option, ON by default. OFF removes this recovery layer. Warning / compass realignment must also be enabled. Lighthouse performs active optical navigation; it is not the experimental separate SRS star-recovery module. Game-state checks and input permissions continue to apply.

Sources: [S7: EDAPEarlyFSD.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/EDAPEarlyFSD.py)

### Save Lighthouse diagnostic images

**Default:** On · **Values:** On / Off · **Application:** Idle · shared-capable

**Location:** Configuration → Developer Options → FC → Lighthouse

**ID:** `lighthouse_images` · **File/key:** `configs/afc_options.json` → `lighthouse_images`

Saves diagnostic images of the original frame, detected candidate and active filter during Lighthouse recovery. The image writer is created only when it is actually needed.

Developer/diagnostic option. These files support later fault analysis. Turning off this image storage does not disable Lighthouse recovery. The schema/program default is ON; an explicitly saved user choice is preserved.

Sources: [S8: EDAPLighthouseSearch.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/EDAPLighthouseSearch.py)

### Warning search radius (%)

**Default:** 14 · **Values:** 6–24 %; step 1 · **Application:** Idle · shared-capable

**Location:** Configuration → Flight Computer → Lighthouse

**ID:** `warning_radius` · **File/key:** `configs/afc_options.json` → `warning_radius`

Enlarges or reduces the warning-triangle search region around normalised screen position x=0.50 / y=0.355. A recently found position is first searched in a smaller region; the full configured region is searched if necessary.

Despite being grouped under Lighthouse, this is the percentage search radius for warning-symbol recognition. It does not change the optical camera field of view (FOV) or the Early FSD activation angle.

Sources: [S7: EDAPEarlyFSD.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/EDAPEarlyFSD.py)

## Vision & Recognition

### Pixel brightness threshold

**Default:** 125 · **Values:** 0–255; step 1 · **Application:** Idle · shared-capable

**Location:** Configuration → Flight Computer → Vision & Recognition

**ID:** `star_threshold` · **File/key:** `configs/afc_options.json` → `star_threshold`

Manual greyscale threshold above which pixels count as bright in the AFC brightness measurement. A higher threshold counts fewer pixels as bright. It applies when Use default star thresholds is off.

Changing this value automatically disables use of the EDAP default threshold, unless a different value for that default switch is explicitly supplied at the same time. It does not classify stars or provide a self-learning FSD permission.

Sources: [S7: EDAPEarlyFSD.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/EDAPEarlyFSD.py) · [S9: EDAPAFC.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/EDAPAFC.py) · [S27: AFC2Config.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/AFC2Config.py)

### Bright area warning (%)

**Default:** 5 · **Values:** 1–100 %; step 0.1 · **Application:** Idle · shared-capable

**Location:** Configuration → Flight Computer → Vision & Recognition

**ID:** `star_area` · **File/key:** `configs/afc_options.json` → `star_area`

Limit for the proportion of bright pixels in the evaluated star region. Early FSD merely logs an excess as a warning. Optical recovery/search paths also use the same limit to assess a sufficiently clear direction or to permit forward thrust.

Distinguish its two roles explicitly: an advisory measurement at normal Early FSD start, but part of movement permission during optical recovery. The percentage is an image-area proportion, not an astronomical stellar diameter.

Sources: [S7: EDAPEarlyFSD.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/EDAPEarlyFSD.py) · [S8: EDAPLighthouseSearch.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/EDAPLighthouseSearch.py)

### Use default star thresholds

**Default:** On · **Values:** On / Off · **Application:** Idle · shared-capable

**Location:** Configuration → Flight Computer → Vision & Recognition

**ID:** `star_default_threshold` · **File/key:** `configs/afc_options.json` → `star_default_threshold`

Uses the brightness threshold currently set in the EDAP star region instead of the manual AFC value. The existing flight code sets 25 for non-scoopable stars or when no fuel scoop is fitted; otherwise it uses the configured SunBrightThreshold, or 125 in Failsafe.

The frequently displayed shorthand 125 / 25 describes the usual defaults. Outside Failsafe, the normal bright-star threshold may differ through the original SunBrightThreshold configuration; do not describe it as invariably 125.

Sources: [S7: EDAPEarlyFSD.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/EDAPEarlyFSD.py) · [S11: ED_AP.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/ED_AP.py)

### Adaptive Vision

**Default:** Off · **Values:** On / Off · **Application:** Idle · shared-capable

**Location:** Configuration → Flight Computer → Vision & Recognition

**ID:** `adaptive_vision` · **File/key:** `configs/afc_options.json` → `adaptive_vision`

Enables bounded adaptation of confidence thresholds used for steering decisions from compass and target recognition. Independently corroborated stable observations or suitable motion observations can change these thresholds within fixed lower limits, potentially permitting additional steering corrections.

EXPERIMENTAL steering function, OFF by default. It is not simply an image collection. It changes neither the original angle values nor directly the FSD zone/permission classification; it is disabled during Failsafe.

Sources: [S20: EDAPAdaptiveVision.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/EDAPAdaptiveVision.py)

### AHC reference collection

**Default:** On · **Values:** On / Off · **Application:** Idle · shared-capable

**Location:** Configuration → Developer Options → FC → Vision & Recognition

**ID:** `ahc_collect` · **File/key:** `configs/afc_options.json` → `ahc_collect`

Collects passive HUD references from compass/target images already used for recognition, including detection boxes, screen geometry, ship, FOV, flight phase and time. Storage uses a bounded background queue.

Developer/diagnostic option. It does not retrain a model, apply calibration or issue its own flight commands. Candidates are explicitly stored as unverified. Collection does not depend on the native preview being visible.

Sources: [S21: EDAPLiveVision.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/EDAPLiveVision.py) · [S15: EDAPAHC.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/EDAPAHC.py)

### AHC limit (MiB)

**Default:** 128 · **Values:** 32 / 64 / 128 / 256 MiB · **Application:** Idle · shared-capable

**Location:** Configuration → Developer Options → FC → Vision & Recognition

**ID:** `ahc_limit_mb` · **File/key:** `configs/afc_options.json` → `ahc_limit_mb`

Upper storage limit for the full AHC archive of PNGs and JSON metadata. Before writing, the collector checks whether the next pair fits within the remaining budget; otherwise it stops collecting.

Developer/diagnostic option. The unit is MiB (1,048,576 bytes), despite the historical *_mb key. Reaching or lowering the limit does not delete existing AHC images. Additional sample limits apply to each image/ship/position group.

Sources: [S15: EDAPAHC.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/EDAPAHC.py)

### Enable preview

**Default:** On · **Values:** On / Off · **Application:** Idle · shared-capable

**Location:** Configuration → Flight Computer → Vision & Recognition

**ID:** `preview_enabled` · **File/key:** `configs/afc_options.json` → `preview_enabled`

Turns the native AFC recognition preview on or off. With OFF, preview tiles are hidden or cleared; the actual flight recognition continues.

Display/workload option. AHC collection and separately enabled web live images have their own switches and may remain active. Do not confuse this with Capture method or turning off all image acquisition.

Sources: [S21: EDAPLiveVision.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/EDAPLiveVision.py)

### Preview size (%)

**Default:** 50 · **Values:** 25 / 50 / 75 / 100 % · **Application:** Idle · shared-capable

**Location:** Configuration → Flight Computer → Vision & Recognition

**ID:** `preview_percent` · **File/key:** `configs/afc_options.json` → `preview_percent`

Limits the size of the native preview to the selected proportion of the input image size. The image is also fitted to the available preview tile.

Display option. Scaling occurs only when the preview is rendered; it does not change recognition coordinates, screen calibration or the size of the model input region.

Sources: [S21: EDAPLiveVision.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/EDAPLiveVision.py)

### Preview FPS

**Default:** 2.5 · **Values:** 1 / 2.5 / 5 Hz · **Application:** Idle · shared-capable

**Location:** Configuration → Flight Computer → Vision & Recognition

**ID:** `preview_fps` · **File/key:** `configs/afc_options.json` → `preview_fps`

Requested upper refresh rate of the recognition preview. Standard uses this value; Manual and Adaptive can reduce it further through their additional preview budgets. Failsafe limits the preview to 1 Hz.

This is not a guaranteed achieved FPS or the capture frame rate. Previews reuse existing recognition results. Web live images also require their separate permission.

Sources: [S35: EDAPPerformance.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/EDAPPerformance.py) · [S21: EDAPLiveVision.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/EDAPLiveVision.py)

## Star Learning

### Learn star brightness

**Default:** On · **Values:** On / Off · **Application:** Idle · shared-capable

**Location:** Configuration → Developer Options → FC → Star Learning

**ID:** `star_learning` · **File/key:** `configs/afc_options.json` → `star_learning`

Writes compact brightness histograms with star class, system, angle, fuel level and the decision made at that time to afc_star_samples.jsonl. Recording is limited to at most one entry every two seconds and is skipped in Failsafe.

Developer/observation option. Here, Learn means collecting data for later analysis. This path does not automatically change brightness or FSD thresholds. It is not an image-archive switch.

Sources: [S7: EDAPEarlyFSD.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/EDAPEarlyFSD.py)

### Star reference capture

**Default:** Off · **Values:** On / Off · **Application:** Idle · shared-capable

**Location:** Configuration → Developer Options → FC → Star Learning

**ID:** `star_reference` · **File/key:** `configs/afc_options.json` → `star_reference`

Takes suitable existing WGC images shortly after a confirmed arrival. Features such as brightness and connected bright areas are evaluated during the next confirmed hyperspace jump and stored with star/scan metadata.

Developer/observation option, OFF by default. It issues no flight commands and learns no FSD thresholds. At most 2,000 measurement rows and 128 reference JPGs are retained; older reference images are rotated out. This differs from the AHC and Departure Photos collections.

Sources: [S16: EDAPStarReference.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/EDAPStarReference.py) · [S36: EDAPLearningTab.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/EDAPLearningTab.py)

## Performance

### Performance mode

**Default:** Adaptive · **Values:** Standard / Manual / Adaptive · **Application:** Offline · FC-local

**Location:** Configuration → Flight Computer → Performance

**ID:** `performance_mode` · **File/key:** `configs/afc_performance.json` → `mode`

Standard runs ordinary recognition calls without an additional Hz cap. Manual uses the manual recognition/preview limits. Adaptive starts conservatively and adjusts optional preview work and the ordinary recognition rate within bounds according to measured CPU load and GUI delays.

Workload control, not an additional flight mode. The ordinary rate limiter does not delay critical FSD/recovery checks. Adaptive may temporarily fall back to Standard after alignment failures. Hardware-dependent values remain local.

Sources: [S35: EDAPPerformance.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/EDAPPerformance.py)

### Recognition cap

**Default:** 5 · **Values:** 2–10 Hz; step 0.5 · **Application:** Offline · FC-local

**Location:** Configuration → Flight Computer → Performance

**ID:** `manual_hz` · **File/key:** `configs/afc_performance.json` → `manual_hz`

Maximum call rate of ordinary paired compass/target recognition in Manual mode. A short wait can be inserted between two non-critical calls to enforce the limit.

It is neither a minimum throughput nor capture FPS. Critical checks bypass this waiting limit; Standard has no additional pair-rate cap, while Adaptive uses its own budget.

Sources: [S35: EDAPPerformance.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/EDAPPerformance.py)

### Preview cap

**Default:** 2.5 · **Values:** 1–5 Hz; step 0.5 · **Application:** Offline · FC-local

**Location:** Configuration → Flight Computer → Performance

**ID:** `manual_preview` · **File/key:** `configs/afc_performance.json` → `manual_preview`

Additional upper preview limit for Manual mode. The effective rate is the lower of Preview FPS and this Manual limit.

Affects display, not the actual FSD safety check. Relevant only to Manual; Adaptive has its own dynamic preview budget.

Sources: [S35: EDAPPerformance.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/EDAPPerformance.py)

### Skip unused OCR

**Default:** On · **Values:** On / Off · **Application:** Offline · FC-local

**Location:** Configuration → Flight Computer → Performance

**ID:** `manual_skip_ocr` · **File/key:** `configs/afc_performance.json` → `manual_skip_ocr`

In Manual mode during FSD Route Assist, suppresses the radar/SC-disengage OCR call that is unused in that context. Adaptive and Failsafe already skip this call.

It does not disable OCR globally. According to the code, the separate SCO status/heat/fuel monitoring and SC Assist are unaffected by this particular skipped call.

Sources: [S35: EDAPPerformance.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/EDAPPerformance.py) · [S21: EDAPLiveVision.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/EDAPLiveVision.py)

### Automatic Standard fallback

**Default:** On · **Values:** On / Off · **Application:** Offline · FC-local

**Location:** Configuration → Flight Computer → Performance

**ID:** `fallback_enabled` · **File/key:** `configs/afc_performance.json` → `fallback_enabled`

Allows Adaptive Performance to fall back to Standard after the configured number of failed alignments. On the second such fallback, automatic return is locked until the state is explicitly reset.

Concerns the Performance mode, not SRS, the Watchdog or an automatic capture-backend switch. Changing mode, or using Resume Adaptive / clear fallback, clears the fallback state.

Sources: [S35: EDAPPerformance.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/EDAPPerformance.py) · [S21: EDAPLiveVision.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/EDAPLiveVision.py)

### Failed alignments

**Default:** 2 · **Values:** 1–5; step 1 · **Application:** Offline · FC-local

**Location:** Configuration → Flight Computer → Performance

**ID:** `fallback_failures` · **File/key:** `configs/afc_performance.json` → `fallback_failures`

Number of reported failed alignments after which Adaptive changes to Standard when the fallback function is enabled. A confirmed arrival clears the failure counter.

Relevant only with Performance mode = Adaptive and Automatic Standard fallback enabled. Counts alignment failures, not lost frames or arbitrary log errors.

Sources: [S35: EDAPPerformance.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/EDAPPerformance.py)

### Stable jumps

**Default:** 3 · **Values:** 1–10; step 1 · **Application:** Offline · FC-local

**Location:** Configuration → Flight Computer → Performance

**ID:** `fallback_jumps` · **File/key:** `configs/afc_performance.json` → `fallback_jumps`

Number of consecutive confirmed stable jumps required to return to Adaptive after a fallback that has not been locked. Stable here means no reported alignment failure, Watchdog intervention or active Failsafe.

A second fallback locks automatic return; reaching this number then does not cause an automatic mode change. This counter is not a general proof of flight reliability.

Sources: [S35: EDAPPerformance.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/EDAPPerformance.py)

## Capture

### Capture method

**Default:** WGC · **Values:** MSS / WGC · **Application:** Offline · FC-local

**Location:** Configuration → Flight Computer → Capture

**ID:** `capture_method` · **File/key:** `configs/afc_capture.json` → `method`

Selects the image source: MSS captures the monitor region; WGC captures the calibrated Elite Dangerous window. WGC checks visibility, window geometry and the freshness of delivered frames, among other conditions.

Schema and current program default: WGC. The choice is machine-/FC-specific. Preview settings alone do not replace this source. Unavailable WGC is recorded as an error; this is not a promise of a silent general backend switch.

Sources: [S37: EDAPCapture.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/EDAPCapture.py)

## Training photos

### Enable training photos

**Default:** Off · **Values:** On / Off · **Application:** Offline · FC-local

**Location:** Configuration → Developer Options → FC → Training photos

**ID:** `photo_enabled` · **File/key:** `configs/afc_departure_photos.json` → `enabled`

Saves passive training photos and metadata during eligible FSD departure/charging phases from existing fresh WGC frames. Initially, samples are offered no more than once every two seconds, later once every ten seconds, with a maximum of 60 images per charge phase.

Developer/data-collection option, OFF by default. WGC only; requires FSD Route Assist and a suitable game state. Saving the images does not automatically train recognition or change flight control.

Sources: [S17: EDAPDeparturePhotos.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/EDAPDeparturePhotos.py)

### Maximum photos (0 = unlimited)

**Default:** 0 · **Values:** 0–1000000000; step 1 · **Application:** Offline · FC-local

**Location:** Configuration → Developer Options → FC → Training photos

**ID:** `photo_limit_images` · **File/key:** `configs/afc_departure_photos.json` → `limit_images`

Limits the total number of stored Departure training images. Further collection stops when the limit is reached; zero means no global image-count limit.

Developer/data-collection option. Existing originals are retained. Even with zero, the timing limits and maximum of 60 images per charge phase still apply.

Sources: [S17: EDAPDeparturePhotos.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/EDAPDeparturePhotos.py)

### Storage limit (0 = unlimited)

**Default:** 0 · **Values:** 0–1000000000 MiB; step 1 · **Application:** Offline · FC-local

**Location:** Configuration → Developer Options → FC → Training photos

**ID:** `photo_limit_mib` · **File/key:** `configs/afc_departure_photos.json` → `limit_bytes`

Limits storage used by Departure training photos, including PNG/JSON files. The UI value in MiB is converted to bytes for afc_departure_photos.json, where the key is named limit_bytes.

Developer/data-collection option. Zero means no global storage limit. The limit stops new captures; it deletes neither older images nor metadata.

Sources: [S17: EDAPDeparturePhotos.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/EDAPDeparturePhotos.py)

# 11  Classic FC pages and their options

The original Main/Live Settings controls remain part of the application. The following 52 compact mappings describe the header, flight/ship controls and relevant classic settings. They are not part of the 38-option AFC schema; its Idle/Offline/Shared contract does not automatically apply here.

The precise origin of an individual field present today cannot be determined from its name alone in files that have been developed jointly over time. This chapter describes its current effect; the provenance matrix in Chapter 1 classifies the functional areas.

## Shared FC header

| Control | Effect and classification |
| --- | --- |
| **Load All Settings** | In this implementation, reloads the stored ship configurations. The broad button name covers more than its current handler: load_settings calls only load_ship_configs. |
| **Save All Settings** | Reads the form values and saves the AP configuration, ship curves and OCR/region calibration. |
| **Online HELP** | Opens the external help page for the selected classic tab. The linked help comes from the original EDAPGui project and may not explain every AFC addition. |

Sources: [S38: EDAPGui.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/EDAPGui.py)

## Main · MODE

| Control | Effect and classification |
| --- | --- |
| **FSD Route Assist** | Starts or stops FSD route flight through the jump destinations selected in the game, including the existing arrival/refuelling/star-avoidance procedures. |
| **Supercruise Assist** | Starts or stops the existing target-following procedure in Supercruise; the station path can continue through docking. A separate assist function; evidence from long FSD flights does not automatically validate every station/autodock situation. |
| **Waypoint Assist** | Starts or stops the existing waypoint mode for named systems and plotted routes from the waypoint configuration. |
| **Robigo Assist** | Starts or stops the existing dedicated Robigo routine. Present as an inherited specialist mode; do not claim new functional validation from the Cobra route flights. |
| **AFK Combat Assist** | Enables or disables the existing AFK combat mode; competing assist modes are disabled in the user interface. Outside the scope of the FSD long-distance test described here. |
| **DSS Assist** | In the existing routine, triggers the Discovery honk when a new system is reached in Supercruise. The historical name DSS does not mean an automatic Detailed Surface Scanner or surface mapping here. |

Sources: [S38: EDAPGui.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/EDAPGui.py) · [S11: ED_AP.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/ED_AP.py)

## Main · SHIP

| Control | Effect and classification |
| --- | --- |
| **SunPitchUp +/- Time:** | Additional star-avoidance movement in seconds: a positive value extends pitch-up; a negative value adds the corresponding duration of pitch-down afterwards while scooping. |
| **Enable Auto-tune RPY** | Sets the option for the existing automatic tuning of roll/pitch/yaw response values. The runtime variable is applied through process_config_settings and used in the corresponding manoeuvres. Can change steering/learning behaviour; do not equate it with passive reference collection or RollShadow. |
| **0% Throttle** | Sends the throttle command for 0 percent to flight control. |
| **50% Throttle** | Sends the throttle command for 50 percent to flight control. |
| **100% Throttle** | Sends the throttle command for 100 percent to flight control. |
| **Align to Target** | Calls active compass alignment to the selected target; the ship may turn. |
| **Throttle:** | Selects the speed profile for the subsequent curve editors, for example SCSpeed50. Selecting a value does not itself issue a throttle command. The separate 0/50/100% buttons do that. |
| **Edit Roll Curve** | Opens the corresponding rotation-rate curve for the selected ship/speed profile. Confirmed changes are applied to that profile and must subsequently be saved. |
| **Edit Pitch Curve** | Opens the corresponding rotation-rate curve for the selected ship/speed profile. Confirmed changes are applied to that profile and must subsequently be saved. |
| **Edit Yaw Curve** | Opens the corresponding rotation-rate curve for the selected ship/speed profile. Confirmed changes are applied to that profile and must subsequently be saved. |

Sources: [S38: EDAPGui.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/EDAPGui.py) · [S11: ED_AP.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/ED_AP.py)

## Live Settings · AUTOPILOT

| Control | Effect and classification |
| --- | --- |
| **Sun Bright Threshold** | Greyscale threshold for the original star-brightness recognition. For scoopable stars with a scoop fitted, the normal flight path sets the star region to this value; the separate low threshold applies in the other cases. Distinguish it from the manual AFC field star_threshold; the two are linked through Use default star thresholds. |
| **Nav Align Tries** | Number of attempts in the original compass-alignment routine. |
| **Jump Tries** | Attempt limit for the original jump/FSD-request procedure. Not the same setting as the Watchdog delay or Auto Recovery attempts. |
| **Docking Retries** | How many times docking permission can be requested again after the first request; the existing procedure also includes a short approach when distance is the problem. |
| **Wait For Autodock** | Waiting time after docking permission is granted, during which the in-game Autodock is expected to reach the station state. |
| **Enable Randomness** | Adds random extra delays of 0 to 3 seconds at defined points in the existing star-passage/FSS procedure. Not an additional reliability check or a guaranteed protection against any form of detection. |
| **Automatic logout** | In the documented FSD-completion branch, logs out after the route destination has been reached and no further destination exists; throttle is first set to zero and the procedure waits. Distinguish this from the Mission Timer or closing the AFC process. |

Sources: [S38: EDAPGui.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/EDAPGui.py) · [S11: ED_AP.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/ED_AP.py)

## Live Settings · BUTTONS

| Control | Effect and classification |
| --- | --- |
| **D-Scanner (Honk) Button: Primary / Secondary** | Selects whether the Discovery honk holds PrimaryFire or SecondaryFire; the corresponding fire group must be assigned in the game. |
| **Enable Hotkeys (toggle after hotkey change)** | Registers or removes global hotkeys for starting assists and stopping all assists. Toggle again after changing the key fields. |
| **Start FSD** | Hotkey for starting FSD Route Assist. Applies when hotkeys are registered/enabled; these fields are not Elite key-binding files. |
| **Start SC** | Hotkey for starting Supercruise Assist. Applies when hotkeys are registered/enabled; these fields are not Elite key-binding files. |
| **Start Robigo** | Hotkey for starting Robigo Assist. Applies when hotkeys are registered/enabled; these fields are not Elite key-binding files. |
| **Stop All** | Hotkey for stopping all assists; does not automatically close the program. Applies when hotkeys are registered/enabled; these fields are not Elite key-binding files. |

Sources: [S38: EDAPGui.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/EDAPGui.py) · [S11: ED_AP.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/ED_AP.py)

## Live Settings · FUEL

| Control | Effect and classification |
| --- | --- |
| **Refuel Threshold** | Below this fuel level, the existing route attempts to refuel at a suitable star with a fuel scoop fitted. Refuelling is skipped when the tank level is sufficient. |
| **Scoop Timeout** | Time limit until the first confirmed scoop and against a lack of fuel progress. During refuelling, an actual increase in fuel level resets the progress timer. The older shorthand “time until the tank is full” would be too imprecise: refuelling that continues to make progress may take longer. ScoopProgress uses a minimum of 5 seconds. |
| **Fuel Threshold Abort** | Stops FSD Assist after a route leg if the reported fuel level is below this limit. The spelling error Threashold is part of the existing configuration key. |

Sources: [S38: EDAPGui.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/EDAPGui.py) · [S11: ED_AP.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/ED_AP.py) · [S39: EDAPRefuel.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/EDAPRefuel.py)

## Live Settings · OVERLAY

| Control | Effect and classification |
| --- | --- |
| **Enable** | Switches the original FC text overlay; turning it off clears the overlay. A separate legacy overlay option; do not equate it with the central Supervisor On-Screen Display or Show activation ring. The setter still contains a TODO concerning fully immediate application. |
| **X Offset** | Horizontal starting position of the original FC text overlay. |
| **Y Offset** | Vertical starting position of the original FC text overlay. |
| **Font Size** | Font size of the original FC text overlay. |

Sources: [S38: EDAPGui.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/EDAPGui.py) · [S11: ED_AP.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/ED_AP.py)

## Live Settings · KEYS

| Control | Effect and classification |
| --- | --- |
| **Activate Elite for each key** | Enables the existing option to bring the Elite window to the foreground before key inputs or input groups. Does not override the Supervisor’s additional input-authority checks. |
| **Modifier Key Delay** | Delay before/after a modifier-key combination so that the modifier is recognised. |
| **Default Hold Time** | Default duration of a key press where the specific call does not provide its own duration. |
| **Repeat Key Delay** | Delay between repeated key presses. |

Sources: [S38: EDAPGui.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/EDAPGui.py) · [S11: ED_AP.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/ED_AP.py)

## Live Settings · VOICE

| Control | Effect and classification |
| --- | --- |
| **Enable** | Turns the existing voice output on or off. Display/output behaviour; it does not replace an in-flight status check. |

Sources: [S38: EDAPGui.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/EDAPGui.py) · [S11: ED_AP.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/ED_AP.py)

## Live Settings · ELW SCANNER

| Control | Effect and classification |
| --- | --- |
| **Enable** | In the existing route procedure, opens FSS, checks the signal band for indications in the Earth-like, water-world or ammonia-world region, and reports matching candidates. A diagnostic image is also produced. An active older scanner, not VSS and not a complete system survey. The VSS availability check explicitly excludes this scanner being enabled at the same time: AFC2SurveyFlight.py:221–226. |

Sources: [S38: EDAPGui.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/EDAPGui.py) · [S11: ED_AP.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/ED_AP.py)

## Live Settings · AFK Combat

| Control | Effect and classification |
| --- | --- |
| **Command SLF to Attack At Will** | Sets the existing AFK Combat option for the SLF Attack At Will command. The mapping to the option has been checked; the internal combat/SLF routine was not separately functionally tested for this FSD documentation. |

Sources: [S38: EDAPGui.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/EDAPGui.py)

## Live Debug/Test

| Control | Effect and classification |
| --- | --- |
| **Enable CV View** | Switches the older computer-vision diagnostic view through the existing CV View path. Distinguish it from AFC Live Vision and the separate web Live images switch. |
| **Debug + Info + Errors / Info + Errors / Errors only (default)** | Selects the Debug, Info or Error logging level. The UI word “default” is not evidence of the actually loaded default: load_config initially sets LogDEBUG and LogINFO to True; an existing AP.json may differ. |
| **Debug Overlay** | Turns additional debug displays over the game on or off. |
| **Debug OCR - Writes OCR output to 'ocr-output' folder** | Enables additional OCR diagnostic output. Separate from Star Learning, AHC and Departure Photos. |
| **Debug Images - Writes debug images to 'debug-output' folder** | Enables the existing debug-image outputs. Individual specialist routines may have their own image storage; this is not a universal switch for every image file. |
| **Single Waypoint Assist · System / Station** | Starts or stops a single waypoint task to a system, a station or both; System and Station are the associated destination fields. Active navigation despite its placement under Debug/Test. |

Sources: [S38: EDAPGui.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/EDAPGui.py) · [S11: ED_AP.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/ED_AP.py)

## Additional FC tabs

### Main

FC-A / FC-B → Main

Start/stop the available assist modes, display flight information and logs, and access the original ship controls. Throttle buttons and Align to Target can issue real game inputs. The SunPitchUp time, Auto-tune RPY and curve editors affect ship steering; this is not a purely passive overview page.

Sources: [S38: EDAPGui.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/EDAPGui.py)

### Sub Mode

FC-A / FC-B → Sub Mode

Opt-in for the integrated optional SRS service and the VSS research integration point. Installed, Process, Ready, Enabled and Control are shown separately. An installed/offline service is not active; an enabled checkbox does not yet grant input authority. Changes apply at the next eligible handoff. Both checkboxes remain OFF for the initial presentation profile; VSS is not ready for release to the recipient.

Sources: [S26: AFC2SubMode.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/AFC2SubMode.py)

### Settings / Live Settings

Configuration → selected FC → Live Settings

The original Settings page of the running FC remains available as a live view. It contains the original autopilot/game/application parameters and is separate from the 38 schema-defined AFC extension options. Central Configuration can also edit schema-defined values while the FC is stopped.

Sources: [S38: EDAPGui.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/EDAPGui.py) · [S5: AFCAlphaSupervisor.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/AFCAlphaSupervisor.py)

### Debug/Test / Live Debug/Test

Configuration → selected FC → Live Debug/Test

Log levels, Open Log File, Debug Overlay, OCR file output and Debug Images output. This page also contains Single Waypoint Assist: that is an active assist function, not merely a diagnostic. Diagnostic images in debug-output are separate from AHC, Star References, Departure Photos and Lighthouse image collections.

Sources: [S38: EDAPGui.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/EDAPGui.py) · [S5: AFCAlphaSupervisor.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/AFCAlphaSupervisor.py)

### Calibration / Live Calibration

Configuration → selected FC → Live Calibration

Adjust image regions and subregions, save or reset calibration, use Target Calibration and access Lighthouse visibility regions. These settings determine which image regions the existing recognition evaluates. Do not equate this with rotation-rate calibration under AFC Learning.

Sources: [S40: EDAPCalibration.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/EDAPCalibration.py) · [S5: AFCAlphaSupervisor.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/AFCAlphaSupervisor.py)

### AFC Learning

FC-A / FC-B → AFC Learning

Supervised initial steering calibration by profile and axis: Check reference verifies the reference; Calibrate measures the axis; Apply replaces only the corresponding local curve and backs up the previous one; Abort cancels. Throttle buttons control the ship. Below these controls is the passive Star reference collection with its measurement status.

Sources: [S36: EDAPLearningTab.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/EDAPLearningTab.py)

### Updates / FC Updates

FC Updates tab; managed updates under Configuration → selected FC → FC Updates

Local update tab showing the installed/previous version, update checks and release notes. Under the Alpha Supervisor it explicitly directs the user to Supervisor slot updates; local installation/rollback execution is treated as active/blocked in managed mode. Explain updates through central FC management.

Sources: [S32: EDAPUpdater.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/EDAPUpdater.py) · [S5: AFCAlphaSupervisor.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/AFCAlphaSupervisor.py)

### Waypoints / Colonization / TCE

Additional FC tabs

The original pages for waypoint editing, Colonization planning and TCE integration remain as separate tabs. Their visibility alone is not evidence that they were tested in the Cobra laptop trials; this documentation claims no new validation of those functions.

Sources: [S38: EDAPGui.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/EDAPGui.py)

### AFC diagnostic views

AFC Live Vision / existing diagnostic display

FSD, Performance, Stats, Health, AHC and Logs group status displays and diagnostics. Performance settings and resets of learned values have an active effect. The Health page distinguishes two kinds of recovery tests:

| Health control | Effect |
| --- | --- |
| **Run offline simulation** | Simulates the selected scenario (capture, persistent, timeout or alignment), with no game commands and no changes to real flight statistics. |
| **Arm one-shot live test** | After explicit confirmation, arms one simulated capture failure for the next validated safe boundary in the running procedure. The real recovery routine and real counters then apply; the assist may stop. Arming expires after five minutes. |
| **Cancel armed test** | Cancels a test that is still armed and pending. |

The live test is available only while FSD Route Assist is active, Auto Recovery is greater than zero and failsafe is inactive. Its confirmation asks the operator to remain at the controls. These buttons belong to the Health diagnostic page, not to the twelve FC fields under Developer Options.

Sources: [S21: EDAPLiveVision.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/EDAPLiveVision.py)


# 12  Flight protection, evidence and limits

## What “protected flight core” means

Following observed regressions, Alpha 38 restored the proven Alpha 27 normal-flight logic as the reference. Later additions were intended to operate outside that existing sequence or at explicitly defined endpoints. Automated source and sequence comparisons make unintended changes visible.

Protected does not mean that a change would be technically impossible. It means that defined files and selected behavior are deliberately compared. Personal settings, game states and code paths outside that coverage remain separate influences.

| Check | Finding | Limit of the evidence |
| --- | --- | --- |
| ED_AP.py: Alpha 27 → Alpha 52 | 97 of 101 function/method definitions are unchanged in the AST comparison. Within the EDAutopilot class itself, 92 of 96 methods are unchanged. | AST identity concerns code structure; comments and line positions are irrelevant to that comparison. It does not establish equivalence of the entire application or an individual configuration. |
| Protected files: Alpha 51 → Alpha 52 | 24 named protected files have identical Git blobs. | A defined set of files, rather than a claim that every file in the release remained unchanged. |
| Selected sequence comparisons | Eight simulated sequences for each role, FC-A and FC-B, with identical comparison traces; these include normal/already-owned charging, failure to charge, timeout, interruption, Watchdog and a Lighthouse segment. | A controlled test setup with substituted game/status/input interfaces; not a real long-duration flight or complete coverage of every failure sequence. |
| Alpha 52 release verification | The associated Windows GitHub run completed successfully; published technical and acceptance reports describe further process, handover and update checks. | Simulated game states and test receivers must be distinguished from actual Elite operation. The reports state their specific limitations. |

The four changed definitions in ED_AP.py can be identified: engine_loop adds the terminal Arrival/SRS paths; set_fsd_assist takes their stop conditions into account; _afc_prepare_recovery uses a worker-wait interval adjustable within bounds, with the original default; _get_compass_target_offset_original contains the passive roll observation hook.

The normal functions sun_avoid, mnvr_to_target, jump, refuel, fsd_assist, _afc_route_leg and _afc_post_arrival remained unchanged in this comparison. The comparison concerns the documented sources. A version display on a Windows computer alone does not establish complete file equivalence for that installation.

Sources: [S2: docs/ALPHA38-FLIGHT-BASELINE.md](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/docs/TECHNICAL-EVIDENCE.md) · [S11: ED_AP.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/ED_AP.py) · [S41: test_afc51_flight.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/test_afc51_flight.py) · [S42: test_afc52_flight.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/test_afc52_flight.py) · [S3: docs/ALPHA52-TECHNIK.md](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/docs/TECHNICAL-EVIDENCE.md) · [S43: docs/ALPHA52-ABNAHME.md](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/docs/TECHNICAL-EVIDENCE.md) · [S44: Alpha 52 Windows test run](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/docs/TECHNICAL-EVIDENCE.md)

## What already works and what remains open

| Area | Evidence-based assessment |
| --- | --- |
| Normal travel | Long historical Cobra flights and further platform tests are available. The current Alpha 52 laptop flight will be evaluated separately. |
| Watchdog / Lighthouse | Successful interventions are documented for specific historical flights. A measured success rate applies to the flight concerned, not to every conceivable situation. |
| Supervisor, handovers, updates | Functionally supported by the code and named technical checks; individual historical handovers were also confirmed during user operation. |
| Measurement/diagnostic collections | Present as recording functions and a basis for analysis. This does not imply automatically improved recognition or a general quality guarantee. |
| SRS | Integrated and optional. EXPERIMENTAL; according to the current user report, successful testing has so far been limited to the Caspian Explorer. |
| VSS | Research project and visible placeholder; not yet ready for this distribution. |
| New demonstration package | Defining the fixed package contents and verifying its first launch are separate tasks. An existing update package is not automatically a tested package for a new installation. |

Basis: H1–H3 and the technical sources linked above.

# 13  Development history and practical testing

This chronology was reconstructed from the conversations, analyses and concept documents of the time; it is not a complete commit log. The old internal star-recovery routine appears only as a historical predecessor.

| Period in 2026 | Development | Motivation / interpretation |
| --- | --- | --- |
| October: earlier work | Passive visual observation of HUD, input, journal and status. | Preserve flight observations in a traceable form. These earlier Observer/EAP experiments are independent preparatory work. |
| 27 November | First AFC additions, initially adaptive yaw control; followed by Watchdog and visible timing information. | Better understand the ship’s response and detect lack of progress. |
| 28–30 November | Experimental recovery attempts, Auto Recovery and variable search maneuvers; these led to the Lighthouse idea. | Regain orientation after failures or loss of a visual reference. |
| 2 December | Passive Lighthouse Vision Lab, inspired by astronomical image analysis; documented handheld flight. | Compare difficult images and gain practical experience on another device. |
| 3–4 December | AFC 2.0 with Supervisor, separate FC-A/B and controlled handover. | Clearly organize programs, states and permission to issue input. The user confirmed a hard B→A handover. |
| From early December | Data bus, shared/independent settings, web access, portable paths and module management. | Structure operation across multiple computers and extensions; exchange shared states reliably. |
| 13–16 December | Long Cobra Mk V flights on the laptop, with repeated diagnostic submissions. | Assess long-duration behavior and specific recovery interventions from real flight records. |
| Mid-December | Further work on menus, calibration, colored/filterable logs and saved brightness measurements. | Keep the growing scope usable and investigate causes systematically. |
| 20 December | Alpha 38 returns to the Alpha 27 normal-flight logic while retaining the newer interface. Alpha 39 adds the OSD. | Protect proven flight behavior and place new interventions within defined limits. |
| From 21 December | Arrival Recovery and a separate star-recovery module, later named SRS. | Clearly separated recovery at the terminal failure boundary. The early internal star-recovery approach was superseded during development. |
| Late December | Further work on optional module interfaces, communication interruptions and resumption. | Preserve navigation processes and missions in a controlled way during disruptions. VSS remains a separate research project. |
| 31 December | Documentation and a fixed presentation of the normal laptop version. | Explain the additions technically and enable an exchange of experience with the original developer. |

## Cobra Mk V: the main long-duration reference

A new Commander on an additional account flew on the laptop; the flights were regularly documented with logs and diagnostic packages. According to the first-hand account, that Commander reached the Elite exploration rank during the long journeys. This does not imply a rank mechanic based solely on jump count.

| Flight / version | Result documented at the time | Limits / recovery interventions |
| --- | --- | --- |
| 13–14 December · Alpha 27 / FC 0.1.57 | 673 confirmed jumps, route completed, 18 h 1 min; approximately 17,000 ly according to the report at the time. | 0 FC restarts; 5/5 Lighthouse interventions successful. One continuous reference flight. |
| 14 December · Alpha 27 · Destination: Colonia | 479 successful jumps, 13 h 43 min of active flight time; approximately 7,407 ly logged. | 169 jumps before an interruption, 310 after resumption; 29/29 Lighthouse interventions successful. Not one uninterrupted overall run. |
| 15–16 December · Alpha 31 / FC 0.1.61 | 264 confirmed arrivals in total, including 220 after manual intervention; then almost six hours without another interruption. | An earlier incident at a star required intervention; 7/7 Lighthouse interventions successful. Shows both successful segments and a specific limitation. |

The two Alpha 27 journeys total 1,152 successful jumps; this is not the total for all tests. The Colonia intermediate report is not counted twice. These figures come from the analyses made at the time; the recovered raw archives were not completely recounted here.

## Desktop PC and handheld

Desktop flights with the Caspian Explorer are distinct from the Cobra/second-account flights on the laptop. For the **MSI Claw**, an intermediate result of **95 of the 212 planned jumps after 2:31:45 of active flight time** was documented on 2 December. The display showed four successful Watchdog interventions and one Auto Recovery.

The seven Claw jumps analyzed earlier are part of these 95. This intermediate result does not establish completion of the 212-jump route. The passages analyzed do not unambiguously identify the ship and Commander used for this handheld flight.

## Outlook without promises of maturity

Further ideas include more comprehensive automatic ship calibration, smoother experimental star passage (Adaptive Star Passage) and more reproducible data analysis. Their maturity varies; these capabilities are not promised for the normal travel configuration presented here.

VSS remains a research placeholder: reliable perception, source reacquisition and targeted, complete investigation are open issues. Its internal approaches and experimental history are outside this presentation.

Sources: [S2: docs/ALPHA38-FLIGHT-BASELINE.md](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/docs/TECHNICAL-EVIDENCE.md) · [S1: README.md](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/docs/TECHNICAL-EVIDENCE.md)

Basis: H1–H3. This does not provide blanket approval for all ship/device combinations.

# 14  Reference package and getting started

## The fixed public demonstration version

Share the [repository home page](https://github.com/styxstar/AFC-Preview) to introduce the project. Manuals and quickstarts are available under [Documentation](https://github.com/styxstar/AFC-Preview/tree/main/docs), directly readable on GitHub and as separate PDFs. **No installation is needed to read them.** The fixed program reference is **v2.0.0-alpha.52-preview.1**; ongoing development remains separate. The repository preserves the published program version, not personal settings, flight logs, learned data or internal research.

| Component | Recorded scope |
| --- | --- |
| Supervisor | AFC 2.0.0-alpha.52. |
| Navigation | FC-A and FC-B, each at 0.1.81. |
| SRS | Separate download, version 0.1.21; optional and clearly EXPERIMENTAL. Disabled during the normal demonstration flight. |
| VSS | Research placeholder. No VSS runtime module, research documents or learned stores are distributed. Existing AFC integration interfaces remain in the source code. |
| Settings | A new, separate installation using program defaults. No personal laptop configuration is copied. Bindings, capture and ship settings must suit the individual environment. |
| Documentation | German/English manuals and four-page quickstarts are separate under docs: readable online and as PDFs. They are not installed with the program. |

**Program download:** AFC-Preview-2.0.0-alpha.52-Windows-x64.zip or the separately offered setup EXE under **Releases**. The ZIP contains first-installation files, the navigation payload, licensing and provenance information, without manuals or quickstarts. It has no preconfigured Python environment. First setup requires Python 3.11 x64 with Tkinter and Internet access for dependencies; missing Python can be obtained through winget.

**Optional add-on:** AFC-SRS-0.1.21-EXPERIMENTAL.zip and its matching .sha256 file. SRS is added separately through local module import. The base package does not install or activate it automatically. Successful SRS field experience has so far been reported with the tested Caspian; this is not a general release qualification for other ships.

This delivery derives from original Alpha 52 commit **ba2bb2f298a2bd688b9cc589dae2be6eff8d814f**. All 141 navigation program files retain their exact original bytes, as do the four model files. Public notes replace internal development documents. Package metadata and archive checksums therefore differ from the original full update. **PREVIEW-PROVENANCE.json** lists provenance and checksums.

Screenshots and the information supplied for the practical test identify the visible laptop version. The demonstration packages are not an image of every file or setting on that laptop. At the editorial cutoff, a newly started Cobra Mk V journey is not yet a completed test of this public package.

Sources: [S4: Public preview release](https://github.com/styxstar/AFC-Preview/releases/tag/v2.0.0-alpha.52-preview.1) · [Package scope](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/docs/PREVIEW-SCOPE.md) · [File provenance](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/PREVIEW-PROVENANCE.json).

## First installation and a short first flight

1. Download the Windows-x64 installation ZIP from the release page and extract it into a new, empty local folder. Do not overlay an existing installation. GitHub's automatically generated source archive is not the prepared first-installation bundle.
2. Close running AFC processes normally before setup. Open **Start-AFC-2.0-Alpha.bat** in the new folder and confirm **Initialize AFC here → Y**. Initialization prepares FC-A and FC-B; it does not start autonomous flight.
3. Follow the [English quickstart on GitHub](https://github.com/styxstar/AFC-Preview/blob/main/docs/quickstart-en.md). In the game, check the ship, route, required key bindings and image/ship calibration. Calibration and live-test actions can send real input to the game. Resolve missing bindings or reference warnings first.
4. Start the intended navigation FC. **ACTIVE** means input authority; the actual mission may still be **IDLE**. Leave SRS and VSS disabled under **Sub Mode** for the reference flight.
5. Deliberately start **FSD Route Assist** on a short prepared route and observe the first flight. A successful flight on another computer does not make this package already calibrated for the current environment.
6. **Stop all assists** or the assist toggle ends the mission. **Shutdown** ends the FC process. Preserve version details and anomalies through local logs or diagnostic export; an export is not automatically sent to anyone else.

## Public preview and later updates

Downloading and running this package locally does not require access to the private development repository. The original update, module-download and some program-repair controls still point to that repository, however. No automatic public preview update channel has been configured. The documented public route is an explicitly provided new package installed separately. Runtime repair and repair of damaged program files are different operations; the quick-start guide explains that boundary.

Each release identifies the files actually offered, their checksums and the technical validation status. Package validation and a Windows installation check do not replace an in-game flight test. Personal flight results are added separately as field evidence.

# 15  Sources, terminology and documentation limits

Clickable code links point to the fixed public preview tag. The included program files preserve the exact bytes of the stated Alpha 52 source. S1, S2, S3, S43, S44 and S45 refer to earlier internal documents or validation runs; their links lead to an explicitly identified public evidence summary. That summary is not the complete original archive and does not replace personal runtime data. Fully rerunning the published historical tests may require the older Git baselines identified in those files.

**Public repository:** styxstar/AFC-Preview

**Public release:** v2.0.0-alpha.52-preview.1

**Original program commit:** ba2bb2f298a2bd688b9cc589dae2be6eff8d814f

## Technical sources

| ID | Recorded source |
| --- | --- |
| S1 | [README.md](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/docs/TECHNICAL-EVIDENCE.md) |
| S2 | [docs/ALPHA38-FLIGHT-BASELINE.md](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/docs/TECHNICAL-EVIDENCE.md) |
| S3 | [docs/ALPHA52-TECHNIK.md](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/docs/TECHNICAL-EVIDENCE.md) |
| S4 | [Alpha 52 release](https://github.com/styxstar/AFC-Preview/releases/tag/v2.0.0-alpha.52-preview.1) |
| S5 | [AFCAlphaSupervisor.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/AFCAlphaSupervisor.py) |
| S6 | [AFC2Control.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/AFC2Control.py) |
| S7 | [EDAPEarlyFSD.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/EDAPEarlyFSD.py) |
| S8 | [EDAPLighthouseSearch.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/EDAPLighthouseSearch.py) |
| S9 | [EDAPAFC.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/EDAPAFC.py) |
| S10 | [AFC2ArrivalRecovery.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/AFC2ArrivalRecovery.py) |
| S11 | [ED_AP.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/ED_AP.py) |
| S12 | [AFC2SurveyFlight.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/AFC2SurveyFlight.py) |
| S13 | [AFC2SRS.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/AFC2SRS.py) |
| S14 | [docs/AFC-settings-schema.json](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/docs/AFC-settings-schema.json) |
| S15 | [EDAPAHC.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/EDAPAHC.py) |
| S16 | [EDAPStarReference.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/EDAPStarReference.py) |
| S17 | [EDAPDeparturePhotos.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/EDAPDeparturePhotos.py) |
| S18 | [EDAPVisionLab.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/EDAPVisionLab.py) |
| S19 | [AFCRollShadow.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/AFCRollShadow.py) |
| S20 | [EDAPAdaptiveVision.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/EDAPAdaptiveVision.py) |
| S21 | [EDAPLiveVision.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/EDAPLiveVision.py) |
| S22 | [AFC2NativeUI.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/AFC2NativeUI.py) |
| S23 | [AFC2TimerView.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/AFC2TimerView.py) |
| S24 | [AFC2Mission.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/AFC2Mission.py) |
| S25 | [AFC2Observation.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/AFC2Observation.py) |
| S26 | [AFC2SubMode.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/AFC2SubMode.py) |
| S27 | [AFC2Config.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/AFC2Config.py) |
| S28 | [AFC2ConfigView.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/AFC2ConfigView.py) |
| S29 | [AFC2Logs.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/AFC2Logs.py) |
| S30 | [AFC2OSD.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/AFC2OSD.py) |
| S31 | [AFC2Web.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/AFC2Web.py) |
| S32 | [EDAPUpdater.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/EDAPUpdater.py) |
| S33 | [AFC2RecoveryPolicy.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/AFC2RecoveryPolicy.py) |
| S34 | [modules/star-recovery/StarRecoveryCore.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/modules/star-recovery/StarRecoveryCore.py) |
| S35 | [EDAPPerformance.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/EDAPPerformance.py) |
| S36 | [EDAPLearningTab.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/EDAPLearningTab.py) |
| S37 | [EDAPCapture.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/EDAPCapture.py) |
| S38 | [EDAPGui.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/EDAPGui.py) |
| S39 | [EDAPRefuel.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/EDAPRefuel.py) |
| S40 | [EDAPCalibration.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/EDAPCalibration.py) |
| S41 | [test_afc51_flight.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/test_afc51_flight.py) |
| S42 | [test_afc52_flight.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/test_afc52_flight.py) |
| S43 | [docs/ALPHA52-ABNAHME.md](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/docs/TECHNICAL-EVIDENCE.md) |
| S44 | [Alpha 52 Windows test run](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/docs/TECHNICAL-EVIDENCE.md) |
| S45 | [build_afc52.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/docs/TECHNICAL-EVIDENCE.md) |
| S46 | [AFC2Upgrade.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/AFC2Upgrade.py) |

## Historical and personal sources

**H1 – Project discussion of 31 December 2026.** The motivation to improve reliability, the programming background, AI assistance, work/family/children, the second Commander and Elite exploration rank, successful SRS experience so far with the Caspian, and the scope and purpose of the presentation.

**H2 – AFC-Entwicklungsgeschichte-und-Ideenstand-2026-12-31.md, working draft 4.** Reconstruction from saved conversation exports, the diagnostic analyses made at the time, and concept documents. The long-flight figures come from those earlier analyses. Private archive links and personal flight logs are not embedded here.

**H3 – The laptop interface shown and the user’s current confirmation.** The screenshots from 31 December 2026 establish the visible versions and module states at the moments captured. The newly started Cobra Mk V flight without SRS/VSS was confirmed in the project discussion. A completed result from that flight is not included at the editorial cutoff.

## Terminology

| Term | Meaning in this document |
| --- | --- |
| AFC | The extended application built on EDAPGui and its navigation functions. |
| Supervisor | Management of modules, states, settings and controlled handovers. |
| FC | Flight Computer; here, a separate navigation instance such as FC-A or FC-B. |
| FSD | Frame Shift Drive; in these route legs, the jump between systems. |
| WGC / MSS | Windows Graphics Capture / alternative screen capture. Capture, preview and storage are distinct. |
| AHC | The name of the existing HUD/compass/target reference collection; collecting these samples does not automatically produce a trained model. |
| Idle / Offline | An idle mission / a stopped module process; these states are different. |
| Shared / Independent / Hybrid | Modes for compatible FC settings that can be shared. |
| SRS | Star Recovery System: integrated, separately managed, optional, experimental. |
| VSS | Research project for system exploration; included here only as a prepared integration point / placeholder. |
| AFC/Lighthouse Vision Lab | A diagnostic tool included in AFC for comparing image-processing variants. |
| VSS Vision Lab | A separate image-recognition test/research environment; not part of AFC and not supplied. |

## Scope and limits

This AI-assisted version 1.0 (31 December 2026) covers the AFC additions, three sequence diagrams, Supervisor operation, 38 navigation-schema options, developer options and 52 traditional FC controls. Inherited specialist tasks are not covered in full; internal VSS research is excluded. New field findings, further package checks and program changes are documented in an addendum.
