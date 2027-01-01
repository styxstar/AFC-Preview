# 1 · Überblick und Installation

**Kurzstart · Deutsch · Stand 31.12.2026**

**Zum Lesen ist keine Installation nötig:** Handbücher und Kurzstarts stehen [direkt auf GitHub](https://github.com/styxstar/AFC-Preview/tree/main/docs) und als separate PDFs bereit. Die Installation wird erst für einen eigenen Testflug benötigt und enthält keine Handbücher oder Kurzstarts.

Fester Stand: **AFC 2.0.0-alpha.52 mit FC-A/FC-B 0.1.81**. **SRS ist ein separates, experimentelles Zusatzmodul. VSS ist in Entwicklung und wird nicht mitgeliefert.** Die folgenden Schritte führen durch eine frische Installation und einen kurzen, beaufsichtigten Routenflug.

## Voraussetzungen

| Was | Für diesen Stand erforderlich |
| --- | --- |
| Rechner | Windows 10/11, x64; Elite Dangerous läuft auf diesem Rechner. |
| Python | Python **3.11 x64 einschließlich Tcl/Tk / tkinter**. Der Installer prüft genau diese Version; ein beliebiges neueres Python genügt nicht. |
| Installation | Ein eigenes, leeres, beschreibbares Verzeichnis, z. B. `C:\AFC-Preview`. Keine bestehende AFC-Installation überschreiben. |
| Internet | Für Python bei Bedarf und die Python-Pakete. Anschließend prüft das Skript die installierten Bibliotheken und mitgelieferten Modelle. Das ZIP ist kein vollständig offline installierbares Paket. |
| Zugang | Für das öffentliche Preview und den lokalen Betrieb ist **keine Anmeldung am privaten Entwicklungsrepository** erforderlich. |

## ZIP installieren und starten

1. Öffne die [Repository-Startseite](https://github.com/styxstar/AFC-Preview) und dort **Releases**. Lade zum Ausprobieren `AFC-Preview-2.0.0-alpha.52-Windows-x64.zip` herunter.
2. Entpacke das ZIP vollständig in das neue Verzeichnis. Starte nichts direkt im ZIP. `Start-AFC-2.0-Alpha.bat`, `Install-AFC2-Runtime.ps1` und der Ordner `payload` gehören zusammen.
3. Beende gegebenenfalls laufende AFC-Flugcomputer einer anderen Installation. Elite selbst darf geöffnet bleiben.
4. Starte `Start-AFC-2.0-Alpha.bat`. Bestätige **Initialize AFC here** mit **Y**. Der Starter ruft `Install-AFC2-Runtime.ps1 -InstallPython` auf.
5. Ist passendes Python nicht vorhanden, versucht das Skript die Installation über **winget**. Falls winget fehlt oder Python nicht gefunden wird: Python 3.11 x64 mit Tcl/Tk installieren, anschließend den erneuten Installationshinweis unten beachten.
6. Warte auf **AFC 2.0 runtime ready.** Die Installation erstellt eine eigene `venv`, prüft das Payload und bereitet beide Flugcomputer vor. Der Starter öffnet danach den Supervisor; er startet keinen Routenflug.
7. Für spätere Starts genügt dieselbe BAT-Datei. Prüfe im Supervisor den Stand **2.0.0-alpha.52** und bei den Flugcomputern **0.1.81**.

**Bei abgebrochener Erstinstallation:** `AFC2-install.log` aufheben und für einen neuen Versuch ein anderes leeres Verzeichnis verwenden. Das Skript verweigert bereits angelegte Installationsreste. Die Schritte oben beschreiben die ZIP-Variante.

**Updates:** Dieses Preview bleibt auf dem dokumentierten Stand. Eingebaute Update- und Programmreparaturpfade verweisen noch auf die private Entwicklung. Neue Preview-Stände deshalb manuell aus dem öffentlichen Repository in ein neues Verzeichnis laden.

Quellen: Paketabgrenzung und Installationsprüfung; `Install-AFC2-Runtime.ps1` L1–143; `Start-AFC-2.0-Alpha.bat` L1–65; `AFC2SetupPrepare.py` L1–32. Quellreferenz: `ba2bb2f298a2bd688b9cc589dae2be6eff8d814f`. Vollständige Quellen und Grenzen stehen in der begleitenden Dokumentation, Kapitel 12–15.

# 2 · Spiel, Tasten und Bilder vorbereiten

## Elite und FC-A öffnen

Starte Elite Dangerous, lade deinen Commander ins Cockpit und verwende für den ersten Test ein bekanntes Schiff. Stelle die **Standard-HUD-Farben**, gut erkennbare Instrumente und eine feste Auflösung/FOV ein; randloser Betrieb ist die dokumentierte Ausgangskonfiguration. Die HUD-Helligkeit lässt sich im rechten Schiffsmenü unter **SHIP → INTERFACE BRIGHTNESS** erhöhen. Ändere Auflösung, Fenstergröße oder FOV nicht während des Tests.

Wähle im Supervisor **Main → Start FC-A**. **ACTIVE** bedeutet, dass FC-A die Steuerberechtigung besitzt; **IDLE** bedeutet, dass noch kein Assist läuft. FC-B kann für diesen Kurztest offline bleiben. Unter **FC-A → Sub Mode** bleiben **SRS – Star Recovery System** und **VSS – Automatic System Exploration** ausgeschaltet.

## Elite-Tasten und AFC-Hotkeys sind zwei verschiedene Dinge

Der AFC liest die zuletzt geänderte `.binds`-Datei aus den lokalen Elite-Einstellungen. Benötigte Aktionen müssen dort eine gültige **Tastaturbelegung** besitzen; eine ausschließliche Joystick-/Controller-Belegung reicht dafür nicht. Fehlende Zuordnungen erscheinen als `does not have a valid keyboard keybind` im FC-Protokoll. Prüfe die gemeldete Bindings-Datei und korrigiere diese Meldungen in Elite. **Nach Änderungen den FC geordnet neu starten**, damit er die Belegungen neu einliest.

Zu den geprüften Aktionen gehören Pitch/Yaw/Roll, Geschwindigkeit 0/50/100 %, FSD/Supercruise, nächstes Routensystem, UI-Navigation, Karten und Scanner. Die vollständige Liste ergibt sich aus dem Startprotokoll und `EDKeys.py`; nicht jede Aktion wird bei einem einfachen Routenflug tatsächlich benutzt. Bestehende eigene Belegungen dürfen verwendet werden.

Öffne **Configuration → FC-A → Live Settings → BUTTONS**. Kontrolliere **Start FSD** und **Stop All**. Die Programmvorgaben sind `home` (Pos1) bzw. `end` (Ende), **Hotkeys sind standardmäßig deaktiviert**. Wähle konfliktfreie Tasten, aktiviere **Enable Hotkeys (toggle after hotkey change)** und speichere mit **Save All Settings**. Nach einer Hotkey-Änderung den Schalter aus- und wieder einschalten. Teste **Stop All** schon im Leerlauf. Auf manchen Laptops erfordern Pos1/Ende zusätzlich Fn.

Für den Discovery-Scan muss die aktuelle Elite-Feuergruppe zum **D-Scanner (Honk) Button: Primary / Secondary** in **BUTTONS** passen.

## Bilderfassung und Kalibrierung

1. Öffne **Configuration → FC-A → Live Debug/Test → Live Vision**. Prüfe **Capture Method:**; für die Fensteraufnahme heißt die Auswahl **Elite Dangerous Window (WGC)**. Ein Methodenwechsel ist nur bei gestoppten Assists möglich. WGC benötigt ein geöffnetes, nicht minimiertes Elite-Fenster mit unveränderter Geometrie.
2. Prüfe unter **Configuration → FC-A → Live Calibration → Region Calibration** die benötigten Bildbereiche. **Region:** wählen, die jeweilige **Procedure:** lesen, dann bei Bedarf **Left / Top / Right / Bottom** anpassen. Zuerst den Hauptbereich, danach gegebenenfalls **Sub-region:** prüfen.
3. Speichere Änderungen mit **Save All Calibrations** und starte den FC danach geordnet neu. Bereiche, deren Anleitung „Do not change“ sagt, werden aus anderen Bereichen berechnet.
4. Für **Target Calibration → Calibrate Target**: Assists stoppen, sicher im freien Raum stehen bzw. im Supercruise fliegen und ein Sternsystem mittig sichtbar anvisieren. Die Zielkalibrierung ermittelt die Bildskalierung; sie ersetzt keine Schiffssteuerkurve. Ergebnis im Log prüfen und FC neu starten.

**AFC Learning → Calibrate** ist eine andere Funktion: Sie bewegt das Schiff zur Messung von Steuerachsen. Sie gehört nicht zur bloßen Bildkalibrierung dieses Kurzstarts. Eine ruhende Live-Vision-Anzeige kann „No input yet“ zeigen, bis Erkennung tatsächlich Daten liefert.

Quellen: `EDKeys.py` L34–80, L84–141, L245–258; `ED_AP.py` L320–323, L359, L726–799; `EDAPGui.py` L361–375, L1620–1635, L1691; `EDAPCalibration.py` L66–207, L279–315; `EDAPLiveVision.py` L614–640, L711–723; `docs/Calibration.md`.

# 3 · Der erste kurze Routenflug

## Vor dem Start

Wähle eine kurze Route mit wenigen Sprüngen und bleibe an den Bedienelementen. Die folgende Startlage vermeidet zusätzliche Aufgaben wie Abdocken oder Landen:

1. Verwende ein ausreichend betanktes Schiff mit funktionierendem FSD und einem passenden Fuel Scoop. Prüfe Reichweite, Routenerreichbarkeit und Nachfüllmöglichkeiten selbst.
2. Fliege zunächst manuell in eine freie, übersichtliche Supercruise-Situation. Halte Abstand zu Stern und Hindernissen; die Route wird nicht zur Umgehung einer bereits kritischen Lage gestartet.
3. Plotte die Route in der **Galaxiekarte**, wähle das nächste System der Route und kehre ins Cockpit zurück. Für den ersten Versuch bietet sich **Fastest Routes / schnellste Route** an. Es geht um einen Funktionstest mit wenigen Sprüngen, nicht um eine lange unbeaufsichtigte Reise.
4. Prüfe Commander und Schiff in der AFC-Anzeige, einen plausiblen Routenzustand und **FC-A ACTIVE / IDLE**. SRS und VSS bleiben aus. Die Stop-Taste und **Stop all assists** müssen dir bekannt sein.

## Starten und beobachten

Aktiviere auf **Main** den Button **Start / Stop FSD Route Assist**. Alternativ nutze den zuvor aktivierten und geprüften **Start FSD**-Hotkey, während Elite den Fokus hat. Damit beginnt die Routenassistenz; **Start FC-A** allein startet sie nicht.

Belasse das Spiel während der Steuerung im Vordergrund. Beobachte zunächst die Ausrichtung, den FSD-Start und die bestätigte Ankunft. **Mission Timer** zeigt den Missionsverlauf, bestätigte Sprünge sowie Beobachtungs- und Wiederanlaufzustände. Ein grünes **ACTIVE** ist allein noch kein Nachweis für eine laufende oder erfolgreiche Route.

Bei wiederholtem Drehen ohne sinnvolle Ausrichtung, fehlenden Bildern, unplausibler Route oder sonstigem unerwartetem Verhalten: Assist stoppen, selbst übernehmen und die konkrete Stelle anhand der Logs prüfen. Kalibrierung und Developer Options nicht während eines laufenden Versuchs verändern.

## Stoppen ist nicht dasselbe wie den FC zu schließen

| Bedienelement | Wirkung und Einsatz |
| --- | --- |
| **Stop all assists** auf Main | Beendet die Assists; FC und Supervisor bleiben für Kontrolle und Diagnose geöffnet. Der normale erste Stop-Weg. |
| **Stop All**-Hotkey | Beendet die Assists über die eingerichtete globale Taste. Funktioniert nur, wenn Hotkeys aktiviert und korrekt registriert sind. |
| **Start / Stop FSD Route Assist** | Schaltet die Routenassistenz um. Für einen allgemeinen Abbruch aller Assists den eigenen Stop-Button verwenden. |
| **Shutdown FC-A** / **Shutdown active FC** | Fährt den Flugcomputer geordnet herunter. Nach dem Assist-Stopp und der manuellen Übernahme verwenden. |
| **Force shutdown FC-A** | Erzwingt das Prozessende, wenn ein geordnetes Herunterfahren nicht mehr reagiert. Dies ist kein normaler Routenstopp; es gibt dadurch keine automatische Übernahme durch FC-B. |

**Übernimm nach dem Stop selbst die Kontrolle.** Ein Software-Stopp bringt das Schiff nicht augenblicklich zum Stillstand und macht einen bereits laufenden Hyperraumsprung nicht rückgängig. Prüfe den tatsächlichen Flugzustand im Cockpit.

Notiere Ergebnis, beobachtete Sprünge und die Uhrzeit etwaiger Auffälligkeiten. Verlängere die Route erst danach. Jede neue Kombination aus Schiff, Bildschirm und Belegungen braucht einen eigenen Funktionstest.

Quellen: `AFC-module.json` (FSD- und Stop-Befehle); `AFCAlphaSupervisor.py` (Main, Prozesssteuerung und Befehlsweitergabe); `EDAPGui.py` L361–375, L458 ff.; `README.md` (FSD Route Assist und Voraussetzungen). Zu Mission Timer und den getrennten Recovery-Stufen: Dokumentation, Kapitel 3–9.

# 4 · Diagnose und optionales SRS

## Wenn etwas nicht wie erwartet läuft

| Beobachtung | Sinnvoller nächster Schritt |
| --- | --- |
| Python-/Installationsfehler | `AFC2-install.log` lesen. Python 3.11 x64 mit Tcl/Tk und Internet prüfen. Bei abgebrochener Erstinstallation ein neues leeres Verzeichnis verwenden. |
| Programm startet nicht | `AFC2-launch-check.log` und ggf. `AFC2-startup.log` aufheben. Fehlende Programmdateien: öffentliches Preview-ZIP in ein neues Verzeichnis entpacken. Interne Programmreparatur nutzt noch die private Quelle. |
| Vollständige Installation meldet defekte Python-Laufzeit | Alle FCs und den Supervisor schließen. **Runtime repair** erneuert die Python-Umgebung, protokolliert in `AFC2-runtime-repair.log`. Dies ist keine Programmreparatur. |
| Tasten, Ziel oder Bilder passen nicht | Assist stoppen. Eingelesene Bindings, fehlende Tasten, Capture-Status, Auflösung/FOV und Kalibrierung prüfen. Nach Belegungs-/Kalibrierungsänderungen FC neu starten. |
| **SRS OFFLINE**, VSS nicht installiert | Beim reinen AFC-Vorführstand erwartbar. Der normale Routenflug braucht diese Module nicht. |

## Einen Fehler nachvollziehbar melden

Notiere **Supervisor-/FC-Version**, Schiff, Capture-Methode, Auflösung, Routensituation, Uhrzeit und beobachtetes Verhalten. Wichtig ist auch, ob SRS/VSS ausgeschaltet waren und ob du selbst eingegriffen hast. Sichere das FC-Protokoll unter `flight-computers\A\logs\autopilot.log` zusammen mit den passenden Supervisor-Protokollen. Bei aktiviertem Webinterface bietet **Logdateien → Alle Diagnosedateien als ZIP herunterladen** einen Diagnoseexport.

Bildbereiche, Messwerte und Logs helfen, Fehler und Verbesserungen zu untersuchen; sie belegen allein keinen Steuerungserfolg. Prüfe Exporte vor dem Weitergeben und teile nur die gewünschten Dateien. Das Erstellen eines Diagnose-ZIPs versendet keine Daten.

## Optional: SRS separat installieren

**SRS 0.1.21 – EXPERIMENTAL.** Erfolgreiche praktische Tests wurden bislang nur mit der **Caspian** berichtet. Das Basispaket braucht SRS nicht; für den ersten AFC-Test bleibt es ausgeschaltet.

1. Lade `AFC-SRS-0.1.21-EXPERIMENTAL.zip` mit seiner passenden `.zip.sha256`-Datei aus dem öffentlichen Preview-Release. Beide Dateien im selben Ordner behalten und nicht umbenennen.
2. Stoppe Assists und übernimm manuell. Fahre **alle FC-/Modulprozesse** geordnet herunter; lasse den Supervisor offen.
3. Wähle lokal **Configuration → Flight Computer Modules → Add module ZIP** und das SRS-ZIP. Bestätige die Vertrauensabfrage nur für das gewünschte veröffentlichte Paket: Es enthält ausführbaren Modulcode. Diese Funktion ist im Webinterface nicht verfügbar.
4. Prüfe die Modulversion. **Installed**, **Process**, **Ready**, **Enabled** und **Control** sind getrennte Zustände (Werte: **yes/no**). Installation oder Prozessstart allein aktivieren keine Rettung. Einen SRS-Versuch erst nach der Erklärung im Handbuch planen.

**Developer Options** sind keine notwendigen Erstinstallationsschritte.

**Weiterlesen:** Menüs, Flugroutine, Recovery und Geschichte stehen im [Dokumentationsbereich auf GitHub](https://github.com/styxstar/AFC-Preview/tree/main/docs), direkt online lesbar und als separate PDFs. **Online HELP** im Programm kann ältere Upstream-Dokumentation öffnen.

Quellen: `AFCAlphaSupervisor.py` L34–46, L1653–1664; `AFC2Web.py` L151, L197–198, L312–352; `Start-AFC-2.0-Alpha.bat`; `Install-AFC2-Runtime.ps1`. SRS-Testumfang: berichtete Projekterfahrung. Diese Anleitung dokumentiert den geprüften Quellstand; sie ersetzt keinen realen Windows-/Flugtest des Empfängers.
