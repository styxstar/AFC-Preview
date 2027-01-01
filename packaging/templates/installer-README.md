# AFC Preview · Alpha 52

Supervisor **2.0.0-alpha.52** · FC-A / FC-B **0.1.81** · Preview **alpha52-preview.2**

## Deutsch

Dies ist eine festgeschriebene Vorstellungsversion von AFC. Sie enthält die Navigation mit zwei getrennt verwalteten Flight Computers. Die Programmgrundlage stammt aus Commit `ba2bb2f298a2bd688b9cc589dae2be6eff8d814f` von `styxstar/EDAPGui-AFC-2`. Preview .2 übersetzt ausschließlich 22 Sub-Mode-Oberflächen-, Autostart- und Bestätigungstexte in `AFC2SubMode.py` und `AFC2NativeUI.py` ins Englische; die Flug-/Steuerungslogik bleibt unverändert. Alle übrigen Programm- und Ressourcendateien behalten ihre ursprünglichen Bytes. Diese Lieferung ist daraus abgeleitet: interne Dokumentation wurde entfernt und durch öffentliche Preview-Hinweise ersetzt. Sie ist kein Original-Gesamtupdate und keine Kopie einer persönlichen Laptop-Installation. `PREVIEW-PROVENANCE.json` dokumentiert Herkunft, Datei-Prüfsummen und Änderungen.

### Neu installieren

1. Das vollständige **Windows-x64-Installations-ZIP** herunterladen und in einen neuen, eigenen lokalen Ordner entpacken. Eine vorhandene AFC-Installation nicht überlagern. Der Quellcode-Download von GitHub allein ist kein fertig vorbereitetes Installationspaket.
2. Laufende AFC-Flugcomputer regulär beenden. `Start-AFC-2.0-Alpha.bat` öffnen und die angebotene Erstinitialisierung bestätigen. Python 3.11 x64 mit Tkinter wird gesucht; bei Bedarf kann der vorhandene Installationsweg Python über winget beziehen. Die eigene Python-Umgebung und ihre Bibliotheken benötigen Internetzugang. Dies ist kein vollständiger Offline-Installer.
3. Der vorhandene Installer prüft die lokale Navigations-Payload und bereitet FC-A und FC-B vor. Anschließend öffnet der Launcher den Supervisor. Das startet keinen autonomen Flug.
4. Vor dem ersten Flug Spiel-/HUD-Erkennung, Tastenbelegung und schiffsbezogene Kalibrierung prüfen. Die historischen Hilfen [Kalibrierung](flight-computers/A/docs/Calibration.md) und [Roll/Pitch/Yaw](flight-computers/A/docs/RollPitchYaw.md) stammen aus der EDAPGui-Grundlage; Oberflächendetails können vom aktuellen AFC-Menü abweichen. Einige Kalibrierungs- und Testaktionen steuern das Schiff tatsächlich.
5. Für die Basisvorstellung **SRS und VSS ausgeschaltet lassen**. Erst eine bewusst gewählte Route und der manuelle Start des Assist starten die Flugroutine.

### Optionale Module und Updates

**SRS – EXPERIMENTAL:** Die Schnittstelle ist in AFC vorhanden. Ein separat angebotenes SRS-Paket gehört nicht zur Basisinstallation. Bisherige erfolgreiche Erprobung wurde vom Betreiber nur mit der Caspian berichtet. Ein bereitgestelltes lokales SRS-Modulpaket kann bei gestoppten FC-Prozessen über **Add module ZIP** aufgenommen werden; Installation, Prozessstart, Auswahl und Steuerungsübergabe sind getrennte Schritte. Die erste Vorstellung erfolgt ohne SRS.

**VSS – Forschungsplatzhalter:** VSS wird mit dieser Preview nicht ausgeliefert und ist für die Weitergabe noch nicht freigegeben. Forschungsziele sind zuverlässige Wahrnehmung, das Wiederfinden von Quellen und eine zielgerichtete vollständige Untersuchung. Die vorhandenen AFC-Anschlussdateien sind keine VSS-Forschungsinstallation.

Die integrierten Update-, Moduldownload- und gegebenenfalls Programmreparatur-Schaltflächen zeigen weiterhin auf das Entwicklungsrepository. Ohne dessen Zugangsrechte können diese Funktionen fehlschlagen. Es gibt keinen eingerichteten öffentlichen automatischen Preview-Updatekanal. Öffentliche Dateien, Dokumentation und Hinweise: **https://github.com/styxstar/AFC-Preview**. Für den lokalen AFC-Betrieb ist kein Zugang zum Entwicklungsrepository erforderlich. **Online HELP** verweist teilweise auf ältere EDAPGui-Hilfen; die separat bereitgestellten deutschen und englischen AFC-Handbücher erklären die Preview.

## English

This is a fixed AFC presentation build with two separately managed navigation flight computers. The program baseline is commit `ba2bb2f298a2bd688b9cc589dae2be6eff8d814f` of `styxstar/EDAPGui-AFC-2`. Preview .2 translates only 22 Sub Mode UI, autostart and confirmation string literals in `AFC2SubMode.py` and `AFC2NativeUI.py` into English; flight/control logic is unchanged. All other program and resource files retain their original bytes. The delivery is a documented derivation: internal documents were removed and public Preview guidance was added. It is not the original full update and contains no copied personal laptop installation. See `PREVIEW-PROVENANCE.json` for provenance, hashes and the documented changes.

### Fresh installation

1. Download the complete **Windows x64 installation ZIP** and extract it into a new dedicated local folder. Do not overlay an existing AFC installation. GitHub's source-code download alone is not a prepared installer bundle.
2. Stop running AFC flight computers normally. Open `Start-AFC-2.0-Alpha.bat` and confirm first-time initialization. The existing installer looks for Python 3.11 x64 with Tkinter and can obtain missing Python through winget. Its separate Python environment and dependencies require internet access; this is not a fully offline installer.
3. The installer verifies the bundled navigation payload and prepares FC-A and FC-B. The launcher then opens the Supervisor. This does not start an autonomous flight.
4. Check game/HUD detection, key bindings and ship-specific calibration before the first flight. The inherited [calibration](flight-computers/A/docs/Calibration.md) and [roll/pitch/yaw](flight-computers/A/docs/RollPitchYaw.md) guides describe the EDAPGui foundation; some UI details differ from AFC. Some calibration and test actions issue real ship commands.
5. Leave **SRS and VSS disabled** for the base presentation. A route and a deliberate manual assist start are required to begin the flight routine.

### Optional modules and updates

**SRS – EXPERIMENTAL:** AFC contains the integration interface. A separately supplied SRS package is not part of this base installation. The operator has reported successful testing only with the Caspian so far. A supplied local module package can be added through **Add module ZIP** while all FC processes are stopped. Installation, process start, selection and authority handover are separate steps. The first presentation uses navigation without SRS.

**VSS – research placeholder:** VSS is not supplied and is not ready for release to the recipient. Research aims are reliable perception, source reacquisition and complete, focused investigation. The AFC integration files do not constitute a VSS research installation.

Built-in update, module-download and program-repair actions still point to the development repository and may fail without access. No public automatic Preview update channel has been configured. Public files, documentation and announcements: **https://github.com/styxstar/AFC-Preview**. Local AFC operation does not require access to the development repository. Some **Online HELP** links lead to older EDAPGui pages; use the separately supplied German and English AFC manuals for this Preview.

## Herkunft / Attribution

AFC builds on EDAPGui work by Stumpii and SumZer0-git, with earlier EDAutopilot ancestry by skai2. The inherited source retains its original comments and notices. AFC-specific extensions and documentation were developed with AI assistance, including ChatGPT and Codex. This statement does not claim individual authorship for every line. The original `LICENSE` is included.

## Technischer Lieferumfang / Delivery boundary

The internal path `payload/AFC-update.zip` is a compatibility name for fresh-install preparation. Its metadata identifies a derived **FC** navigation payload. It must not be offered as a full AFC update. No VSS worker, VSS runtime, personal settings, live logs, saved routes or personal research data are bundled. Included model files are the existing navigation recognition resources. Existing AFC integration identifiers and control behavior are unchanged; the two UI translation files are explicitly recorded as derivatives.
