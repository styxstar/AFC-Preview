# Preview scope · AFC Alpha 52

**Original documentation: 31 December 2026 · Revision: 1 January 2027 · Fixed preview: `v2.0.0-alpha.52-preview.2`**

[English](#english) · [Deutsch](#deutsch) · [Documentation](README.md) · [Technical evidence](TECHNICAL-EVIDENCE.md) · [Repository overview](../README.md)

## English

### Scope of the public presentation

This preview explains normal AFC route flight. The fixed program version is **Supervisor 2.0.0-alpha.52 with FC-A and FC-B 0.1.81**. It matches the version displayed in the supplied laptop screenshots and confirmed by the user. The preview is a fresh, separate installation of that source version, not a copy of personal laptop settings, learned values, logs or credentials.

| Component | Public scope |
| --- | --- |
| `AFC-Preview-2.0.0-alpha.52-Windows-x64.zip` | AFC navigation with both FC roles, Supervisor, interface, diagnostics and configuration. Separate SRS/VSS runtime modules are omitted. |
| `AFC-SRS-0.1.21-EXPERIMENTAL.zip` | Separate optional SRS module package. The base installation works without it. |
| Program sources at the repository root | Selected Alpha 52 program files, with the text-only Sub Mode changes in preview revision .2. Flight and control-authority logic are unchanged. Public documentation is separately maintained. |
| `modules/star-recovery` | Publicly inspectable SRS source. Its presence in the repository neither installs nor enables that module in the base installation. |
| German/English documentation | Separate under `docs`: manuals and quickstarts directly readable on GitHub and as PDFs. Covers motivation, heritage, flight sequence, menus, options, measurements and testing; not installed with the program. |
| VSS | Research placeholder. Its executable research module and internal research documents are not included or approved for distribution. |

Share the [repository home page](../README.md) to introduce the project. The [documentation area](README.md) contains both manuals and quickstarts and their separate PDFs. **No program installation is needed to read them.** Program releases contain installation files and validation reports; manuals and quickstarts remain independently available in the repository.

### Preview revision .2: Sub Mode text only

Revision .2 (1 January 2027) replaces the remaining German Sub Mode labels and status messages with English text: **VSS – Automatic System Exploration**, **Installed**, **Process**, **Ready**, **Enabled**, **Control**, **yes/no**, and **Changes apply at the next handover**. Only this interface/message text and the matching documentation change. Flight routines, readiness checks, handover conditions and control-authority logic are identical to revision .1. Other parts of the interface retain their existing language.

### Initial use and updates

For a test flight of your own, download the program under **Releases**. Extract the ZIP version into a new, empty, writable directory; its BAT launcher and installation script belong together. The [English quickstart](quickstart-en.md) covers launch, calibration and bindings before a short supervised route flight. **Keep SRS and VSS off for this first presentation.** Starting an FC does not start a route mission.

The existing private development and this public preview use **separate distribution paths**. The internal updater and program-repair paths are unchanged; preview revision .2 changes only Sub Mode UI/message text. Built-in update and program-repair features may therefore still refer to the private development source; they are not a promised public update channel. Install future previews manually from a named public release into a new directory. Providing this documentation does not change an existing flight or working installation.

### SRS is optional and experimental

SRS is integrated through existing AFC interfaces and managed separately. It must be installed, started, ready and explicitly enabled; these are distinct states. A running service does not automatically obtain input authority. Normal AFC route flight does not require SRS.

Successful practical SRS testing has so far been reported only with the **Caspian Explorer**. That does not approve every ship, computer or failure scenario. The earlier internal star-recovery approach belongs to the development history; the current switch does not secretly start that old routine.

### Why images, measurements and module interfaces remain visible

The base uses images and game state for ongoing navigation. Additional collections that can be switched off support later fault analysis and optimization. Saving an image alone does not change flight logic. Active optical search and adaptive steering/learning paths are separate functions; a diagnostic window is not automatically a passive display. The manuals identify the respective controls and their effects.

Prepared VSS interfaces remain visible in the AFC sources and, where applicable, the interface; their control logic is unchanged. They do not supply a research module or promise maturity. Reliable perception, source reacquisition and complete investigation remain open questions. Internal experiments and research details are outside this publication.

### What the evidence covers

The accompanying [evidence report](TECHNICAL-EVIDENCE.md) separates source comparisons, existing simulation-based regression tests and earlier real-flight reports. No historical long flight is presented as a new test of this public package. The laptop version is identified from screenshots and user confirmation; no new physical inspection of the device or its installed files was performed. This edition does not rely on a completed result from the new Cobra flight started on 31 December.

## Deutsch

### Umfang der öffentlichen Vorstellung

Diese Vorschau soll den normalen AFC-Routenflug nachvollziehbar vorstellen. Der feste Programmstand ist **Supervisor 2.0.0-alpha.52 mit FC-A und FC-B 0.1.81**. Er entspricht der Programmversion, die auf den vorgelegten Laptop-Screenshots angezeigt und vom Nutzer bestätigt wurde. Die Vorschau ist eine frische, getrennte Installation dieses Quellstands; sie ist keine Kopie persönlicher Laptop-Einstellungen, Lernwerte, Logs oder Zugangsdaten.

| Bestandteil | Öffentlicher Umfang |
| --- | --- |
| `AFC-Preview-2.0.0-alpha.52-Windows-x64.zip` | AFC-Navigation mit beiden FC-Rollen, Supervisor, Oberfläche, Diagnose- und Konfigurationsfunktionen. Ohne separate SRS-/VSS-Laufzeitmodule. |
| `AFC-SRS-0.1.21-EXPERIMENTAL.zip` | Separates optionales SRS-Modulpaket. Die Grundinstallation funktioniert ohne dieses Paket. |
| Programmquellen im Repository-Root | Ausgewählte Alpha-52-Programmdateien mit den reinen Sub-Mode-Textänderungen der Preview-Revision .2. Fluglogik und Steuerungsautorität bleiben unverändert. Öffentliche Dokumentation wird separat gepflegt. |
| `modules/star-recovery` | Öffentlich einsehbarer SRS-Quellcode. Seine Anwesenheit im Repository installiert oder aktiviert das Modul nicht in der Grundinstallation. |
| DE-/EN-Dokumentation | Separat unter `docs`: Handbücher und Kurzstarts direkt auf GitHub lesbar und als PDF. Erläutern Motivation, Herkunft, Flugablauf, Menüs, Optionen, Messungen und Erprobung; werden nicht mit dem Programm installiert. |
| VSS | Forschungsplatzhalter. Das ausführbare Forschungsmodul und interne Forschungsunterlagen sind nicht enthalten und nicht für die Weitergabe freigegeben. |

Zum Vorstellen genügt die [Repository-Startseite](../README.md). Der [Dokumentationsbereich](README.md) enthält beide Handbücher und Kurzstarts sowie deren separate PDFs. **Zum Lesen muss kein Programm installiert werden.** Die Programm-Releases enthalten die Installationsdateien und Prüfberichte; die Handbücher und Kurzstarts bleiben unabhängig davon im Repository.

### Preview-Revision .2: nur Sub-Mode-Texte

Revision .2 (1. Januar 2027) ersetzt die verbliebenen deutschen Sub-Mode-Beschriftungen und Statusmeldungen durch englische Texte: **VSS – Automatic System Exploration**, **Installed**, **Process**, **Ready**, **Enabled**, **Control**, **yes/no** und **Changes apply at the next handover**. Geändert werden nur diese Oberflächen-/Meldetexte und die zugehörige Dokumentation. Flugroutinen, Bereitschaftsprüfungen, Übergabebedingungen und Steuerungsautorität sind gegenüber Revision .1 identisch. Andere Oberflächenbereiche behalten ihre bisherige Sprache.

### Normaler Einstieg und Aktualisierung

Für einen eigenen Testflug das Programm unter **Releases** herunterladen. Die ZIP-Variante in ein neues, leeres, beschreibbares Verzeichnis entpacken; BAT-Starter und Installationsskript gehören zusammen. Der [deutsche Kurzstart](quickstart-de.md) erklärt Start, Kalibrierung und Bindings vor einem kurzen beaufsichtigten Routenflug. **SRS und VSS bleiben für diese Erstvorstellung ausgeschaltet.** Ein gestarteter FC ist noch kein gestarteter Routenauftrag.

Die bestehende private Entwicklung und diese öffentliche Vorschau sind **getrennte Bezugswege**. Der interne Updater und die Programmreparaturpfade bleiben unverändert; Preview-Revision .2 ändert nur Sub-Mode-Oberflächen- und Meldetexte. Eingebaute Update- und Programmreparaturfunktionen können daher weiterhin auf die private Entwicklungsquelle verweisen; sie sind kein zugesicherter öffentlicher Updatekanal. Neue Preview-Stände manuell aus einem bezeichneten öffentlichen Release in ein neues Verzeichnis installieren. Ein bestehender Flug oder eine funktionierende Installation wird durch das Bereitstellen dieser Dokumentation nicht verändert.

### SRS ist optional und experimentell

SRS ist im AFC über vorhandene Schnittstellen integriert und wird separat verwaltet. Das Modul muss installiert, gestartet, bereit und ausdrücklich freigegeben sein; diese Zustände sind nicht gleichbedeutend. Selbst ein laufender Dienst erhält nicht automatisch die Eingabehoheit. Der normale AFC-Routenflug benötigt SRS nicht.

Erfolgreiche praktische SRS-Erprobung wurde bisher nur mit der **Caspian Explorer** berichtet. Das ist keine Freigabe sämtlicher Schiffe, Rechner oder Störsituationen. Der frühere interne Sternrettungsansatz gehört zur Entwicklungsgeschichte; der heutige Schalter ist kein versteckter Start dieser alten Routine.

### Warum noch Bilder, Messungen und Modulanschlüsse sichtbar sind

Die Basis benutzt Bilder und Spielzustände für die laufende Navigation. Zusätzlich vorhandene, abschaltbare Sammlungen unterstützen spätere Fehleranalyse und Optimierung. Das Speichern eines Bildes verändert für sich keine Fluglogik. Aktive optische Suche und adaptive Steuer-/Lernpfade sind eigene Funktionen; ein Diagnosefenster ist deshalb nicht pauschal nur eine passive Anzeige. Die Handbücher nennen die jeweiligen Schalter und ihre Wirkung.

Vorbereitete VSS-Anschlüsse bleiben in den AFC-Quellen und gegebenenfalls in der Oberfläche sichtbar; ihre Steuerlogik ist unverändert. Sie sind kein mitgeliefertes Forschungsmodul und kein Reifeversprechen. Zuverlässige Wahrnehmung, Wiederfinden von Quellen und vollständige Untersuchung sind noch offen. Interne Versuche und Forschungsdetails gehören nicht zu dieser Veröffentlichung.

### Was die Nachweise abdecken

Der begleitende [Nachweisbericht](TECHNICAL-EVIDENCE.md) trennt Quellvergleiche, vorhandene simulationsbasierte Regressionstests und frühere reale Flugberichte. Kein hier genannter historischer Langflug wird als neuer Test dieses öffentlichen Pakets ausgegeben. Die Versionszuordnung zum Laptop beruht auf Screenshots und Nutzerbestätigung; eine neue physische Prüfung des Geräts oder seiner installierten Dateien erfolgte nicht. Ein abgeschlossenes Ergebnis des neu gestarteten Cobra-Flugs vom 31. Dezember liegt dieser Fassung nicht zugrunde.

