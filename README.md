# AFC Preview · Alpha 52

**AFC 2.0.0-alpha.52 · Flight Computers 0.1.81 · Windows x64**

**English** · [Deutsch](#deutsch) · [Documentation](docs/README.md) · [Program downloads](#program-downloads)

AFC builds on EDAPGui. This public preview presents normal route flight with FC-A and FC-B, the Supervisor, diagnostics and settings, with an emphasis on reliable and understandable flight behavior.

## Documentation

**Read the guides directly on GitHub before installing.** Online documentation and PDFs are maintained separately from the program.

| Guide | Language | Read online | PDF |
| --- | --- | --- | --- |
| First start | English | [Quick start](docs/quickstart-en.md) | [Open PDF](docs/pdf/AFC-Preview-Alpha52-Quick-Start-EN.pdf) |
| Full user and developer documentation | English | [Manual](docs/manual-en.md) | [Open PDF](docs/pdf/AFC-Alpha52-Developer-and-User-Documentation.pdf) |
| Erster Start | Deutsch | [Kurzstart](docs/quickstart-de.md) | [PDF öffnen](docs/pdf/AFC-Preview-Alpha52-Kurzstart-DE.pdf) |
| Ausführliche Bedienungs- und Entwicklerdokumentation | Deutsch | [Handbuch](docs/manual-de.md) | [PDF öffnen](docs/pdf/AFC-Alpha52-Entwickler-und-Bedienungsdokumentation.pdf) |

The manuals explain origins, motivation, architecture, flight flow, menu options, measurements, development history and the limits of testing so far. Project-specific tools are introduced by their purpose, relationship to AFC and development status. Further evidence: [Technical evidence](docs/TECHNICAL-EVIDENCE.md) · [Preview scope](docs/PREVIEW-SCOPE.md).

## Program downloads

The public delivery tag is **`v2.0.0-alpha.52-preview.2`**. Downloads are attached to the [release](https://github.com/styxstar/AFC-Preview/releases/tag/v2.0.0-alpha.52-preview.2). The installer and program ZIP do not contain the manuals; use the documentation section above.

| File | Contents |
| --- | --- |
| [AFC-Preview-2.0.0-alpha.52-Setup.exe](https://github.com/styxstar/AFC-Preview/releases/download/v2.0.0-alpha.52-preview.2/AFC-Preview-2.0.0-alpha.52-Setup.exe) | Native Windows installer for a separate fresh installation. |
| [AFC-Preview-2.0.0-alpha.52-Windows-x64.zip](https://github.com/styxstar/AFC-Preview/releases/download/v2.0.0-alpha.52-preview.2/AFC-Preview-2.0.0-alpha.52-Windows-x64.zip) | Base navigation and Supervisor package, without separate SRS or VSS runtime modules. |
| [AFC-SRS-0.1.21-EXPERIMENTAL.zip](https://github.com/styxstar/AFC-Preview/releases/download/v2.0.0-alpha.52-preview.2/AFC-SRS-0.1.21-EXPERIMENTAL.zip) | Separate optional star-recovery add-on, explicitly experimental. |

## Using this preview

### Installation and first flight

Read the [quick-start guide](docs/quickstart-en.md) first. Extract the program ZIP into a **new, empty directory**. Its `Start-AFC-2.0-Alpha.bat` launcher initializes the runtime. Alternatively, the setup EXE installs the program into a separate empty destination. Python 3.11 x64 with Tcl/Tk and internet access for dependency installation are required. The launcher does not start a route flight.

**Keep SRS and VSS off for the first short, supervised route flight.** SRS (Star Recovery System) is the separately managed, experimental add-on for recovery after a confirmed star-related emergency; successful practical testing has so far been reported only with the Caspian Explorer. VSS is the automatic system-survey research project; this preview shows its integration point as a placeholder and does not include its runtime module. Visible interfaces or options do not establish installation or permission to control the ship.

Preview .2 translates 22 Sub Mode UI, autostart and confirmation string literals in `AFC2SubMode.py` and `AFC2NativeUI.py` into English. Flight/control logic, Alpha 52 / FC 0.1.81 / SRS 0.1.21 identities and runtime dependency pins are unchanged. The two translated files have new hashes; all other program/resource files retain the reviewed source bytes. Public documentation and packaging are also derived; private research documents and personal raw logs are omitted. The built-in update and program-repair paths still use the development source. Obtain future public previews manually as new, separate installations. GitHub's general source-code download is not a prepared installer package.

### What does “Vision Lab” mean?

The **AFC/Lighthouse Vision Lab** is an included diagnostic tool for comparing different processing variants of the same game image. The **VSS Vision Lab** is a separate, small test and research environment used to develop and evaluate image recognition. It is not part of AFC and is not supplied or installed with this preview. The manuals explain this distinction at the first mention and in the glossary.

### Heritage and collaboration

The foundations are [Stumpii/EDAPGui](https://github.com/Stumpii/EDAPGui), [SumZer0-git/EDAPGui](https://github.com/SumZer0-git/EDAPGui) and the earlier [skai2/EDAutopilot](https://github.com/skai2/EDAutopilot). The original [MIT LICENSE](LICENSE), including **Copyright (c) 2019 SKai2**, is retained. AFC extends that work; it does not claim to be a complete rewrite or a line-by-line sole-authorship record.

My original aim was a reliable autopilot for longer journeys. The requirements, observations and practical tests come from my own use of the software. As my programming knowledge is limited, I used ChatGPT and Codex to support implementation and documentation.

Development and testing take place in my spare time. Between work, family and children, real life occasionally has the higher control priority. That is why some experiments and improvements take a little longer. The [technical evidence](docs/TECHNICAL-EVIDENCE.md) distinguishes source comparisons, simulations and actual flight reports.

## Validation

For each published release, [PREVIEW-WINDOWS-VALIDATION.json](https://github.com/styxstar/AFC-Preview/releases/download/v2.0.0-alpha.52-preview.2/PREVIEW-WINDOWS-VALIDATION.json) identifies its exact source commit, workflow run, checks and limitations. Publication requires successful Windows package, setup, dependency and model checks. No live flight is performed by that workflow. Documentation can receive editorial updates independently of the program version.

Preview .1 remains available under its original tag and is not overwritten. The validation report attached to each release is the reference for that release's completed checks and limitations. Later editorial changes do not replace the pinned program or its Windows evidence.

## Deutsch

AFC baut auf EDAPGui auf. Diese öffentliche Vorstellung zeigt den normalen Routenflug mit FC-A und FC-B, den Supervisor sowie die Diagnose- und Einstellmöglichkeiten. Der Schwerpunkt liegt auf zuverlässigem und nachvollziehbarem Flugverhalten.

**Die deutschen Handbücher und Kurzstarts sind oben direkt zum Lesen und als PDF verlinkt. Eine Installation ist dafür nicht nötig.** Installer und Programm-ZIP enthalten nur die Programmauslieferung; redaktionelle Änderungen an den Anleitungen benötigen keinen neuen Installer.

### Installation und erster Flug

Lies zuerst den [Kurzstart](docs/quickstart-de.md). Das ZIP wird in ein **neues, leeres Verzeichnis** entpackt. Der enthaltene Starter `Start-AFC-2.0-Alpha.bat` initialisiert die Laufzeit. Alternativ installiert die Setup-EXE das Programm in einen eigenen, leeren Zielordner. Benötigt werden Python 3.11 x64 mit Tcl/Tk sowie Internet für die Installation der Abhängigkeiten. Der Starter beginnt keinen Routenflug.

**Für den ersten kurzen, beaufsichtigten Routenflug bleiben SRS und VSS aus.** SRS (Star Recovery System) ist das separat verwaltete, experimentelle Zusatzmodul zur Rettung nach einem bestätigten Sternnotfall; erfolgreiche praktische Erprobung wurde bisher nur mit der Caspian Explorer berichtet. VSS ist das Forschungsprojekt zur automatischen Systemerkundung; die Vorschau zeigt seinen Anschluss als Platzhalter und enthält kein VSS-Laufzeitmodul. Sichtbare Anschlüsse oder Optionen bedeuten keine Installation oder Steuerungsfreigabe.

Preview .2 übersetzt 22 Oberflächen-, Autostart- und Bestätigungstexte des Sub Mode in `AFC2SubMode.py` und `AFC2NativeUI.py` ins Englische. Flug-/Steuerungslogik, die Kennungen Alpha 52 / FC 0.1.81 / SRS 0.1.21 und die festgelegten Laufzeitabhängigkeiten bleiben unverändert. Die zwei übersetzten Dateien haben neue Prüfsummen; alle übrigen Programm- und Ressourcendateien behalten ihre geprüften Quellbytes. Auch Dokumentations- und Verpackungsinhalte sind öffentlich abgeleitet; private Forschungsunterlagen und persönliche Rohprotokolle sind nicht enthalten. Die eingebauten Update- und Programmreparaturpfade verwenden weiterhin die Entwicklungsquelle. Neue öffentliche Preview-Stände daher manuell als neue separate Installation beziehen. GitHubs allgemeiner Quellcode-Download ist kein vorbereitetes Installationspaket.

### Was bedeutet „Vision Lab“?

Das **AFC/Lighthouse Vision Lab** ist ein enthaltenes Diagnosewerkzeug zum Vergleich verschiedener Aufbereitungen desselben Spielbildes. Das **VSS Vision Lab** ist eine separate kleine Test- und Forschungsumgebung zur Entwicklung und Erprobung der Bilderkennung. Es ist kein Bestandteil von AFC und wird mit dieser Vorschau weder mitgeliefert noch installiert. Die Handbücher erklären diesen Unterschied bei der ersten Erwähnung und im Glossar.

### Herkunft und Zusammenarbeit

Die Grundlagen stammen aus [Stumpii/EDAPGui](https://github.com/Stumpii/EDAPGui), [SumZer0-git/EDAPGui](https://github.com/SumZer0-git/EDAPGui) und dem früheren [skai2/EDAutopilot](https://github.com/skai2/EDAutopilot). Die ursprüngliche [MIT LICENSE](LICENSE) mit **Copyright (c) 2019 SKai2** bleibt erhalten. AFC ergänzt diese Arbeit; es beansprucht keine vollständige Neuentwicklung oder zeilenweise Alleinautorenschaft.

Mein ursprüngliches Ziel war ein zuverlässiger Autopilot für längere Reisen. Die Anforderungen, Beobachtungen und Praxistests stammen aus meiner eigenen Nutzung. Da meine Programmierkenntnisse begrenzt sind, habe ich ChatGPT und Codex zur Unterstützung bei der Umsetzung und Dokumentation eingesetzt.

Entwicklung und Tests finden in meiner Freizeit statt. Zwischen Beruf, Familie und Kindern hat das echte Leben allerdings gelegentlich die höhere Steuerungspriorität. Deshalb brauchen manche Versuche und Verbesserungen etwas länger. Die [technischen Nachweise](docs/TECHNICAL-EVIDENCE.md) trennen Quellprüfung, Simulation und tatsächliche Flugberichte.

### Prüfstand

Der Windows-Prüfbeleg beim jeweiligen Programm-Release nennt den Quellstand, die ausgeführten Paket-, Installations-, Abhängigkeits- und Modellprüfungen sowie ihre Ergebnisse und Grenzen. Ein Liveflug gehört nicht zu diesem Prüflauf. Spätere redaktionelle Änderungen an der Dokumentation sind davon getrennt.
