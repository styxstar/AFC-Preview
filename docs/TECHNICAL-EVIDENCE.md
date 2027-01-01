# Technical evidence · AFC Alpha 52 Preview

**Original documentation: 31 December 2026 · Revision: 1 January 2027 · Preview tag: `v2.0.0-alpha.52-preview.2`**

[English](#english) · [Deutsch](#deutsch) · [Documentation](README.md) · [Preview scope](PREVIEW-SCOPE.md) · [Repository overview](../README.md)

This document is a reviewed summary of source comparisons, test implementations and archived development/flight analyses. It replaces the public need to open internal README history and Alpha 38/52 development notes. It is not a new game-flight report, a new Windows installation test or a transcript of private logs.

This report, the manuals and the quickstarts can be read directly on GitHub. Separate PDF editions are linked in the [documentation index](README.md). Reading does not require installing AFC; the program installer does not install these manuals or quickstarts.

## English

### Current preview revision .2

The change from revision .1 to .2 is limited to English Sub Mode labels and messages and the corresponding documentation. The interface now uses **VSS – Automatic System Exploration**, **Installed**, **Process**, **Ready**, **Enabled**, **Control**, **yes/no**, and **Changes apply at the next handover**. Flight decisions, readiness checks, handover conditions and input authority are unchanged. This text correction is not a new game-flight qualification. The historical Alpha 27/51/52 comparisons and field reports below remain historical evidence; current package checks are recorded in the validation report attached to revision .2.

### 1. Recorded source version and heritage

The included program sources come from Alpha 52 source identifier `ba2bb2f298a2bd688b9cc589dae2be6eff8d814f`. Preview revision .2 changes only Sub Mode UI and status-message text; flight and control-authority logic are unchanged from revision .1. This does not describe the entire former repository tree: public documentation and packaging are new, and research material and personal data are filtered out. The public release is fixed by the preview tag above. [Scope](PREVIEW-SCOPE.md)

EDAPGui is the inherited foundation. The development documentation credits Stumpii/EDAPGui and SumZer0-git/EDAPGui, with skai2/EDAutopilot as an earlier basis. FSD Route Assist, other traditional assists, image processing, input and calibration were not invented from scratch for AFC. The current application combines that foundation with AFC additions. No complete line-by-line authorship audit was performed. [Heritage and license](../README.md#heritage-and-collaboration)

### 2. Why a protected flight reference was introduced

Following reported regressions, Alpha 38 on 20 December restored the established **AFC Alpha 27 normal-flight logic** as the reference while retaining the newer interface, process management and diagnostics. Alpha 27 itself already contained AFC additions; it is not an unchanged copy of pure upstream code.

Later recovery work was intended to operate outside the existing normal sequence or at defined endpoints. “Protected” therefore means targeted comparisons, not technically impossible changes or a guarantee for every configuration. The old internal star-recovery approach was superseded during development; the current small `EDAPStarRecovery.py` adapter passes events to the separate optional-service structure. [ED_AP.py][edap] · [EDAPStarRecovery.py][staradapter] · [AFC2SRS.py][srs]

### 3. What was actually compared

| Check | Recorded finding | Limit |
| --- | --- | --- |
| AST comparison of `ED_AP.py`, Alpha 27 → Alpha 52 | 97 of 101 function/method definitions unchanged; within `EDAutopilot`, 92 of 96 methods. No definitions added or removed in this comparison. | Code structure was compared without location attributes. This does not establish identity of comments, other modules, settings or runtime environments. |
| Protected files, Alpha 51 → Alpha 52 | The 24 files listed below had identical Git blobs. | A scoped file comparison, not equality of the whole application. |
| Existing A/B regression checks | `test_afc52_flight.py` requires protected-file comparisons for both roles and uses eight simulated traces from `test_afc51_flight.py`. | Game, input, journal and status operations are replaced by controlled test states. These are not eight real flights. |
| Historical Alpha 52 Windows test run | The run inspected during the development review had completed successfully. The technical/acceptance reports from that time describe additional process, handover and update checks. | This summarizes the recorded result. The private run artifact is not published; it is neither a new test of the public package nor a real-flight acceptance test. |

The AST counts come from the source audit performed for this documentation. Alpha 27 reference: `f67881372d7c7b24cf07fe3e5a3cf8a48a5fd7b2`. Alpha 51 protected-file reference: `aecb847e42336a3faf9b14a60d288500988ea60d`. These identifiers record provenance; they do not imply that the complete historical Git database is included in this public snapshot.

The four changed definitions in `ED_AP.py` are:

| Definition | Nature of the change |
| --- | --- |
| `engine_loop` | Added terminal Arrival/SRS paths after the existing failure endpoint. |
| `set_fsd_assist` | Takes the stop conditions of those paths into account. |
| `_afc_prepare_recovery` | Bounded adjustment of the subordinate-worker wait, preserving its original default. |
| `_get_compass_target_offset_original` | Passive RollShadow observation hook. |

Sources: [ED_AP.py][edap], [test_afc51_flight.py][test51], [test_afc52_flight.py][test52].

The full set of 24 protected files is listed below. The comparison tests use `git show` to read earlier versions. A fresh public snapshot lacking those historical Git objects cannot reproduce the historical comparison merely by launching the test file. This dependency is not evidence of a flight defect and must not be hidden behind invented “passed” results.

### 4. Distinguishing simulation from actual intervention

The eight simulated traces are `normal`, `owned`, `no-charge`, `charging-timeout`, `abort`, `watchdog`, `light` and `watch`. They cover selected jump paths, charge ownership, failure/abort handling and bounded Lighthouse/Watchdog sequences. Each FC role receives separate test states. They do not load personal production settings or send real game inputs. [test_afc51_flight.py][test51]

The UI also distinguishes two tests. **Run offline simulation** sends no game commands and changes no real flight statistics. **Arm one-shot live test**, after confirmation, arms one simulated capture failure at a validated procedure boundary; subsequent recovery, counters and a possible assist stop are real. Arming expires after five minutes and can be cancelled with **Cancel armed test**. No such live test was triggered for this documentation. [EDAPLiveVision.py][livevision]

A successful source comparison, simulation or package build alone establishes neither reliable recognition of every game situation nor a successful flight on another ship or computer.

### 5. Architecture and diagnostics in the reviewed version

| Area | Reviewed interpretation | Source entry points |
| --- | --- | --- |
| Supervisor, FC-A/B and data bus | Separate processes and state exchange. Input authority is a distinct permission; a running or ready process does not automatically control the ship. | [AFCAlphaSupervisor.py][supervisor], [AFC2Control.py][control] |
| Watchdog and Lighthouse | Conditional active interventions within a jump attempt. Lighthouse is active optical search; optional image storage is separate. They are not a rigid universal recovery chain. | [EDAPEarlyFSD.py][early], [EDAPLighthouseSearch.py][lighthouse] |
| Auto Recovery | Bounded restart after eligible capture/recovery-timeout failures, with renewed context checks. | [EDAPAFC.py][afc], [ED_AP.py][edap] |
| Arrival Recovery | For specific terminal arrival failures: after the original cleanup, wait passively, verify arrival and context again, and where eligible resume the existing route mission. | [AFC2ArrivalRecovery.py][arrival] |
| SRS | Integrated, separately managed optional service. Handoff requires suitable permissions, fresh observations and readiness. Experimental and off in the base profile. | [AFC2SRS.py][srs], [SRS sources][srssource] |
| Measurement collections | Additional measurement/image collections can be switched off and support later analysis. Storage alone does not change flight logic. Required perception and active learning/steering paths are separate. | [EDAPAHC.py][ahc], [EDAPStarReference.py][starref], [EDAPAdaptiveVision.py][adaptive] |

VSS is solely an absent research placeholder in this release. Open perception, source reacquisition and complete-investigation questions explain why no released runtime module is included. Internal research approaches are not documented here.

### 6. Short evidenced history and flight reports

This chronology is a reviewed summary of earlier development notes, conversation analyses and flight evaluations, not a complete commit log. Private raw archives are not published and were not completely recounted for this documentation.

| Period in 2026 | Recorded development |
| --- | --- |
| Late November | AFC steering additions, Watchdog, recovery experiments and the Lighthouse concept, motivated by reliability and understandable responses to missing progress. |
| Early December | Supervisor with separate FC-A/B, controlled handovers, shared state and a reorganized interface. |
| 13–16 December | Long Cobra Mk V laptop flights and repeated diagnostic analyses. |
| 20 December | Alpha 38 restores Alpha 27 normal flight as the reference while retaining the newer interface. |
| From 21 December | Arrival Recovery and separate optional star recovery, later integrated under the SRS name. |
| 31 December | Public presentation of a fixed normal AFC version with a separate experimental extension. |

| Earlier flight report | Result of the analysis at the time | Limitation |
| --- | --- | --- |
| Cobra Mk V, 13–14 December, Alpha 27 / FC 0.1.57 | 673 confirmed jumps, 18 h 1 min, route completed; 0 FC restarts and 5/5 successful Lighthouse interventions. | One continuous historical reference flight, not a new Alpha 52 test. |
| Cobra Mk V, 14 December, Alpha 27 | 479 successful jumps: 169 before interruption and 310 after resumption; 13 h 43 min active flight time, 29/29 successful Lighthouse interventions. | Not one uninterrupted overall run. |
| Cobra Mk V, 15–16 December, Alpha 31 / FC 0.1.61 | 264 confirmed arrivals, including 220 after manual intervention; then almost six hours without another interruption, 7/7 successful Lighthouse interventions. | An earlier incident at a star required intervention. |
| Handheld, 2 December | Intermediate result: 95 of 212 planned jumps after 2:31:45 active flight time, four successful Watchdog interventions and one Auto Recovery. | The seven jumps analyzed earlier are part of these 95. Completion of the full route is not established. |
| SRS | The user has so far reported successful practical testing only with the Caspian Explorer. | No blanket approval for other ships or devices. |

The two Alpha 27 journeys total 1,152 successful jumps, not all testing. Other desktop flights were reported, but no additional success statistics are assigned here without a corresponding numerical basis.

The documented current laptop version was identified from the displayed versions and user confirmation. **No new physical inspection of the laptop**, its installed source files or its personal configuration was performed for this publication. The result of the newly started Cobra flight on 31 December was not available at the editorial cutoff.

## Deutsch

### Aktuelle Preview-Revision .2

Der Wechsel von Revision .1 zu .2 beschränkt sich auf englische Sub-Mode-Beschriftungen und Meldungen sowie die zugehörige Dokumentation. Die Oberfläche verwendet nun **VSS – Automatic System Exploration**, **Installed**, **Process**, **Ready**, **Enabled**, **Control**, **yes/no** und **Changes apply at the next handover**. Flugentscheidungen, Bereitschaftsprüfungen, Übergabebedingungen und Eingabehoheit bleiben unverändert. Diese Textkorrektur ist keine neue Flugabnahme. Die nachfolgenden historischen Alpha-27/51/52-Vergleiche und Flugberichte behalten ihre historische Bedeutung; aktuelle Paketprüfungen stehen im Prüfbericht beim Release der Revision .2.

### 1. Festgehaltener Quellstand und Herkunft

Die enthaltenen Programmquellen stammen aus dem Alpha-52-Entwicklungsstand mit der Quellkennung `ba2bb2f298a2bd688b9cc589dae2be6eff8d814f`. Preview-Revision .2 ändert nur Sub-Mode-Oberflächen- und Statusmeldetexte; Fluglogik und Steuerungsautorität bleiben gegenüber Revision .1 unverändert. Diese Aussage betrifft nicht den gesamten früheren Repository-Baum: öffentliche Dokumentation und Paketabgrenzung sind neu, Forschungsunterlagen und persönliche Daten sind ausgefiltert. Das öffentliche Release ist über den oben genannten Preview-Tag festgelegt. [Umfang](PREVIEW-SCOPE.md)

EDAPGui bildet die übernommene Grundlage. Die Entwicklungsdokumentation nennt Stumpii/EDAPGui und SumZer0-git/EDAPGui sowie skai2/EDAutopilot als frühere Basis. FSD Route Assist, weitere klassische Assists, Bildverarbeitung, Eingaben und Kalibrierung wurden nicht für AFC von Grund auf neu erfunden. Die heutige Anwendung verbindet diese Grundlage mit AFC-Ergänzungen. Eine vollständige zeilenweise Urheberschaftsanalyse wurde nicht durchgeführt. [Herkunft und Lizenz](../README.md#herkunft-und-zusammenarbeit)

### 2. Warum ein geschützter Flugstand eingeführt wurde

Nach gemeldeten Regressionen wurde mit Alpha 38 am 20. Dezember die bereits bewährte **AFC-Alpha-27-Normalfluglogik** wieder zum Bezugspunkt. Die neuere Oberfläche, Prozessverwaltung und Diagnose sollten erhalten bleiben. Alpha 27 enthielt selbst schon AFC-Ergänzungen; es ist keine unveränderte Kopie eines reinen Upstream-Stands.

Spätere Wiederherstellung sollte außerhalb des bestehenden Normalablaufs oder an definierten Endpunkten ansetzen. „Geschützt“ bedeutet daher gezielte Vergleichsprüfungen, nicht technisch unmögliche Änderungen und nicht eine Garantie für jede Konfiguration. Der alte interne Sternrettungsansatz wurde im Verlauf abgelöst; der aktuelle kleine Adapter `EDAPStarRecovery.py` vermittelt Ereignisse an die getrennte optionale Dienststruktur. [ED_AP.py][edap] · [EDAPStarRecovery.py][staradapter] · [AFC2SRS.py][srs]

### 3. Was tatsächlich verglichen wurde

| Prüfung | Festgehaltener Befund | Aussagegrenze |
| --- | --- | --- |
| AST-Vergleich von `ED_AP.py`, Alpha 27 → Alpha 52 | 97 von 101 Funktions-/Methodendefinitionen unverändert; innerhalb von `EDAutopilot` 92 von 96 Methoden. Keine hinzugefügten oder entfernten Definitionen in diesem Vergleich. | Verglichen wurde die Codestruktur ohne Positionsattribute. Kommentare, übrige Module, Einstellungen und Laufzeitumgebung sind damit nicht als identisch bewiesen. |
| Geschützte Dateien, Alpha 51 → Alpha 52 | Die 24 unten aufgeführten Dateien hatten identische Git-Blobs. | Das ist ein begrenzter Dateivergleich, kein Vergleich der gesamten Anwendung. |
| Vorhandene A/B-Regressionsprüfungen | `test_afc52_flight.py` verlangt den geschützten Dateivergleich für beide Rollen und verwendet acht simulierte Ablaufspuren aus `test_afc51_flight.py`. | Die Testimplementierung ersetzt Spiel-, Eingabe-, Journal- und Statuszugriffe durch kontrollierte Testzustände. Das sind keine acht realen Flüge. |
| Historischer Alpha-52-Windows-Prüflauf | Der in der Entwicklungsprüfung eingesehene Lauf war erfolgreich abgeschlossen. Die damaligen Technik-/Abnahmeberichte beschreiben weitere Prozess-, Übergabe- und Updateprüfungen. | Hier wird das damalige Ergebnis zusammengefasst. Das private Laufartefakt wird nicht veröffentlicht; daraus folgt weder ein neuer Test des öffentlichen Pakets noch eine reale Flugabnahme. |

Die AST-Zahlen stammen aus der für diese Dokumentation durchgeführten Quellauswertung. Alpha-27-Referenz: `f67881372d7c7b24cf07fe3e5a3cf8a48a5fd7b2`. Alpha-51-Referenz der geschützten Dateien: `aecb847e42336a3faf9b14a60d288500988ea60d`. Diese Kennungen dienen der Herkunftszuordnung; sie behaupten nicht, dass die vollständige historische Git-Datenbank in diesem öffentlichen Snapshot enthalten ist.

Die vier geänderten Definitionen in `ED_AP.py` sind:

| Definition | Einordnung der Änderung |
| --- | --- |
| `engine_loop` | Ergänzte terminale Arrival-/SRS-Pfade nach dem bisherigen Fehlerende. |
| `set_fsd_assist` | Berücksichtigung der Stop-Bedingungen dieser Pfade. |
| `_afc_prepare_recovery` | Begrenzt einstellbares Warten auf Nebenworker, mit dem ursprünglichen Standardwert. |
| `_get_compass_target_offset_original` | Passiver Beobachtungshook für RollShadow. |

Quellen: [ED_AP.py][edap], [test_afc51_flight.py][test51], [test_afc52_flight.py][test52].

Die 24 geschützten Dateien sind im gemeinsamen [Dateiverzeichnis](#protected-file-set) unten vollständig benannt. Die Vergleichstests lesen frühere Versionen mit `git show`. Ein frischer öffentlicher Snapshot ohne diese historischen Git-Objekte kann den historischen Test deshalb nicht allein durch Starten der Testdatei reproduzieren. Diese Abhängigkeit ist kein Nachweis eines Flugfehlers und darf nicht durch erfundene „bestanden“-Meldungen verdeckt werden.

### 4. Simulation und tatsächliche Eingriffe auseinanderhalten

Die acht simulierten Spuren heißen `normal`, `owned`, `no-charge`, `charging-timeout`, `abort`, `watchdog`, `light` und `watch`. Sie prüfen ausgewählte Sprungpfade, Ladungsbesitz, Fehler-/Abbruchreaktionen sowie begrenzte Lighthouse- und Watchdog-Sequenzen. Beide FC-Rollen erhalten getrennte Testzustände. Die Tests laden keine persönlichen Produktionseinstellungen und führen keine echten Spieleingaben aus. [test_afc51_flight.py][test51]

Auch in der Oberfläche sind zwei Testarten getrennt: **Run offline simulation** arbeitet ohne Spielbefehle und ohne echte Flugstatistiken. **Arm one-shot live test** stellt nach Bestätigung einen einmaligen simulierten Capture-Fehler an einer geprüften Ablaufgrenze scharf; danach sind Recovery, Zähler und ein möglicher Assist-Stopp real. Die Scharfschaltung verfällt nach fünf Minuten und kann mit **Cancel armed test** zurückgenommen werden. Diese Dokumentation hat keinen solchen Live-Test ausgelöst. [EDAPLiveVision.py][livevision]

Ein erfolgreicher Quellvergleich, eine Simulation oder ein Paketbau allein belegt weder die sichere Erkennung jeder Spielsituation noch einen erfolgreichen Flug auf einem anderen Schiff oder Rechner.

### 5. Architektur und Diagnose im geprüften Stand

| Bereich | Geprüfte Einordnung | Quellzugang |
| --- | --- | --- |
| Supervisor, FC-A/B und Datenbus | Getrennte Prozesse und Zustandsaustausch. Eingabehoheit ist eine eigene Berechtigung; ein laufender oder bereiter Prozess steuert nicht automatisch. | [AFCAlphaSupervisor.py][supervisor], [AFC2Control.py][control] |
| Watchdog und Lighthouse | Bedingte aktive Eingriffe innerhalb eines Sprungversuchs. Lighthouse ist aktive optische Suche; seine optionale Bildspeicherung ist davon getrennt. Keine starre universelle Rettungskette. | [EDAPEarlyFSD.py][early], [EDAPLighthouseSearch.py][lighthouse] |
| Auto Recovery | Begrenzter Wiederanlauf für geeignete Capture-/Recovery-Timeout-Fehler mit erneuter Kontextprüfung. | [EDAPAFC.py][afc], [ED_AP.py][edap] |
| Arrival Recovery | Für bestimmte terminale Ankunftsfehler: nach dem bisherigen Cleanup passiv warten, Ankunft und Kontext erneut prüfen, gegebenenfalls den bestehenden Routenauftrag fortsetzen. | [AFC2ArrivalRecovery.py][arrival] |
| SRS | Integrierter, separat verwalteter optionaler Dienst. Nur bei passenden Freigaben, frischen Beobachtungen und Bereitschaft ist eine Übergabe möglich. Experimentell; im Basisprofil aus. | [AFC2SRS.py][srs], [SRS-Quellen][srssource] |
| Messsammlungen | Abschaltbare zusätzliche Mess-/Bildsammlungen dienen späterer Analyse. Das Speichern allein verändert keine Fluglogik. Pflicht-Wahrnehmung und aktive Lern-/Steuerpfade bleiben davon verschieden. | [EDAPAHC.py][ahc], [EDAPStarReference.py][starref], [EDAPAdaptiveVision.py][adaptive] |

VSS ist in dieser Veröffentlichung ausschließlich ein fehlender Forschungsplatzhalter. Offene Wahrnehmung, Wiederfinden von Quellen und vollständige Untersuchung begründen, warum daraus hier kein freigegebenes Laufzeitmodul wird. Seine internen Forschungsansätze werden nicht dokumentiert.

### 6. Belegte kurze Entwicklungsgeschichte und Flugberichte

Die folgende Chronik ist eine geprüfte Zusammenfassung früherer Entwicklungsnotizen, Gesprächsauswertungen und Fluganalysen. Sie ist kein lückenloses Commit-Protokoll. Die privaten Roharchive werden nicht veröffentlicht und wurden für diese Dokumentation nicht vollständig neu ausgezählt.

| Zeitraum 2026 | Belegter Entwicklungsschritt |
| --- | --- |
| Ende November | AFC-Steuerergänzungen, Watchdog, Wiederherstellungsversuche und Lighthouse-Idee. Motivation: Zuverlässigkeit und nachvollziehbare Reaktionen auf fehlenden Fortschritt. |
| Anfang Dezember | Supervisor mit getrennten FC-A/B, kontrollierten Übergaben, zentralen Zuständen und überarbeiteter Bedienung. |
| 13.–16. Dezember | Lange Cobra-Mk-V-Flüge auf einem Laptop; wiederholte Diagnoseauswertungen. |
| 20. Dezember | Alpha 38 stellt den Alpha-27-Normalflug wieder als Referenz her; spätere Oberfläche bleibt erhalten. |
| Ab 21. Dezember | Arrival Recovery und getrennte optionale Sternrettung; später unter dem Namen SRS integriert. |
| 31. Dezember | Öffentliche Vorstellung eines festgehaltenen normalen AFC-Stands mit getrenntem experimentellem Zusatzmodul. |

| Früherer Flugbericht | Ergebnis der damaligen Auswertung | Begrenzung |
| --- | --- | --- |
| Cobra Mk V, 13.–14.12., Alpha 27 / FC 0.1.57 | 673 bestätigte Sprünge, 18 h 1 min, Route abgeschlossen; 0 FC-Neustarts und 5/5 erfolgreiche Lighthouse-Einsätze. | Zusammenhängender historischer Referenzflug; kein neuer Alpha-52-Test. |
| Cobra Mk V, 14.12., Alpha 27 | 479 erfolgreiche Sprünge; 169 vor Abbruch, 310 nach Wiederaufnahme; 13 h 43 min aktive Flugzeit, 29/29 erfolgreiche Lighthouse-Einsätze. | Kein unterbrechungsfreier Gesamtlauf. |
| Cobra Mk V, 15.–16.12., Alpha 31 / FC 0.1.61 | 264 bestätigte Ankünfte, davon 220 nach manuellem Eingriff; anschließend fast sechs Stunden ohne weiteren Abbruch, 7/7 erfolgreiche Lighthouse-Einsätze. | Früherer Sternzwischenfall erforderte Eingriff. |
| Handheld, 02.12. | Zwischenstand: 95 von 212 geplanten Sprüngen nach 2:31:45 aktiver Flugzeit; vier erfolgreiche Watchdog-Eingriffe und eine Auto Recovery. | Die früher ausgewerteten sieben Sprünge sind ein Teilstück dieser 95. Kein Nachweis des vollständigen Routenabschlusses. |
| SRS | Erfolgreiche praktische Erprobung vom Nutzer bisher nur mit der Caspian Explorer berichtet. | Keine allgemeine Freigabe anderer Schiffe oder Geräte. |

Die beiden Alpha-27-Reisen ergeben zusammen 1.152 erfolgreiche Sprünge; dies ist keine Gesamtzählung aller Tests. Andere Desktop-Flüge wurden berichtet, erhalten hier ohne entsprechende Zahlenbasis keine zusätzliche Erfolgsstatistik.

Der aktuell dokumentierte Laptop-Programmstand wurde anhand der gezeigten Versionsanzeigen und Nutzerbestätigung identifiziert. Für diese Veröffentlichung erfolgte **keine neue physische Prüfung des Laptops**, seiner installierten Quelldateien oder seiner persönlichen Konfiguration. Das Ergebnis des neu gestarteten Cobra-Flugs vom 31. Dezember lag bei Redaktionsschluss nicht vor.

## Protected file set

The Alpha 52 test defines this 24-file set. Names refer to files at the public repository root; the test source remains the authoritative definition. [test_afc52_flight.py][test52]

```text
ED_AP.py                 EDAPAFC.py              EDKeys.py
EDAPEarlyFSD.py           EDAPLighthouse.py       EDAPLighthouseSearch.py
EDAPStarRecovery.py       EDAPFlightStats.py      EDShipControl.py
EDAPOptics.py             AFC2ArrivalRecovery.py  AFC2RecoveryPolicy.py
AFC2Mission.py            AFC2SurveyGate.py       directinput.py
EDJournal.py              EDAPCapture.py          EDAPHealth.py
EDAPProgramSettings.py    EDAPFlightDisplay.py    EDAPWebDesktop.py
EDAPWebMirror.py          AFCRollShadow.py        Overlay.py
```

## Public source references

All code links below are fixed to `v2.0.0-alpha.52-preview.2`. They become available with publication of that tag. File-level links are intentional: the explanations often concern several functions or non-contiguous regions. This public summary does not link to private job logs, personal archives, host identities or account data.

[edap]: https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.2/ED_AP.py
[staradapter]: https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.2/EDAPStarRecovery.py
[srs]: https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.2/AFC2SRS.py
[srssource]: https://github.com/styxstar/AFC-Preview/tree/v2.0.0-alpha.52-preview.2/modules/star-recovery
[test51]: https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.2/test_afc51_flight.py
[test52]: https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.2/test_afc52_flight.py
[livevision]: https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.2/EDAPLiveVision.py
[supervisor]: https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.2/AFCAlphaSupervisor.py
[control]: https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.2/AFC2Control.py
[early]: https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.2/EDAPEarlyFSD.py
[lighthouse]: https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.2/EDAPLighthouseSearch.py
[afc]: https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.2/EDAPAFC.py
[arrival]: https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.2/AFC2ArrivalRecovery.py
[ahc]: https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.2/EDAPAHC.py
[starref]: https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.2/EDAPStarReference.py
[adaptive]: https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.2/EDAPAdaptiveVision.py
