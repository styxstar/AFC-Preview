# AFC Preview · Alpha52 / FC 0.1.81

[English](#english) · [Deutsch](#deutsch)

## English

A pinned presentation build for a separate **fresh Windows x64 installation**, with FC-A and FC-B navigation. No VSS research module or personal settings, logs or learning stores are included. The separate VSS Vision Lab is a small test and research environment for image recognition; it is not part of AFC and is not supplied or installed. The included AFC/Lighthouse Vision Lab is a distinct diagnostic tool explained in the manual. Program/resource files retain the documented source bytes; public delivery documentation and package metadata are identified as a derivation.

### Read first: documentation on GitHub

The guides are directly accessible on the repository page **without installing anything**:

- [Documentation index – English and German](https://github.com/styxstar/AFC-Preview/blob/main/docs/README.md)
- [English quick start](https://github.com/styxstar/AFC-Preview/blob/main/docs/quickstart-en.md)
- [English manual](https://github.com/styxstar/AFC-Preview/blob/main/docs/manual-en.md)

Separate PDFs of every guide are available in the documentation section. The installer and program ZIP do not contain the manuals. Editorial corrections can be published independently of the program.

### Program downloads

- **Optional native installer:** `AFC-Preview-2.0.0-alpha.52-Setup.exe` installs the program into a separate empty destination.
- **ZIP for a fresh installation:** Fully extract `AFC-Preview-2.0.0-alpha.52-Windows-x64.zip` into a new empty folder and run `Start-AFC-2.0-Alpha.bat`. Answer Y to `Initialize AFC here`.
- **SRS (Star Recovery System):** `AFC-SRS-0.1.21-EXPERIMENTAL.zip` is a separate optional module for recovery after a star-related emergency drop. Successful practical tests have so far been reported only with the Caspian. Leave it disabled for the first AFC flight. Install locally through `Configuration → Flight Computer Modules → Add module ZIP` while all FC/module processes are stopped.

**Python 3.11 x64 with Tcl/Tk** is required. The unchanged bootstrap can install missing Python through winget and then prepares its own Python environment. Both installation paths require internet access for runtime packages. GitHub's general source-code download is not a prepared installer package.

Local Preview use **does not require access to the private development repository**. Built-in update, module-download and program-repair paths still use that development source. Obtain public Preview builds manually from this repository; this delivery is not a full AFC upgrade package.

## Deutsch

Festgeschriebene Vorstellungsversion für eine eigene **Neuinstallation unter Windows x64**. Navigation mit FC-A und FC-B; kein VSS-Forschungsmodul und keine persönlichen Einstellungen, Logs oder Lerndaten. Das separate VSS Vision Lab ist eine kleine Test- und Forschungsumgebung für die Bilderkennung; es ist kein Bestandteil von AFC und wird nicht mitgeliefert oder installiert. Das enthaltene AFC/Lighthouse Vision Lab ist ein anderes Diagnosewerkzeug und wird im Handbuch erklärt. Programm- und Ressourcendateien wurden aus dem dokumentierten Quellstand übernommen; die öffentlichen Lieferdokumente und Paketmetadaten sind eine gekennzeichnete Ableitung.

### Zuerst lesen: Dokumentation auf GitHub

Die Anleitungen sind **ohne Installation** direkt auf der Repository-Seite zugänglich:

- [Dokumentationsübersicht – Deutsch und Englisch](https://github.com/styxstar/AFC-Preview/blob/main/docs/README.md)
- [Deutscher Kurzstart](https://github.com/styxstar/AFC-Preview/blob/main/docs/quickstart-de.md)
- [Deutsches Handbuch](https://github.com/styxstar/AFC-Preview/blob/main/docs/manual-de.md)

Zu allen Anleitungen stehen im Dokumentationsbereich separate PDF-Dateien bereit. Installer und Programm-ZIP enthalten keine Handbücher. Redaktionelle Korrekturen können unabhängig vom Programm veröffentlicht werden.

### Programm-Downloads

- **Optionaler nativer Installer:** `AFC-Preview-2.0.0-alpha.52-Setup.exe` installiert das Programm in einen eigenen, leeren Zielordner.
- **ZIP für eine Neuinstallation:** `AFC-Preview-2.0.0-alpha.52-Windows-x64.zip` vollständig in einen neuen, leeren Ordner entpacken und `Start-AFC-2.0-Alpha.bat` starten. `Initialize AFC here` mit Y bestätigen.
- **SRS (Star Recovery System):** `AFC-SRS-0.1.21-EXPERIMENTAL.zip` ist ein getrenntes, optionales Modul zur Rettung nach einem sternbedingten Notabwurf. Erfolgreiche praktische Tests wurden bislang nur mit der Caspian berichtet. Beim ersten AFC-Flug ausgeschaltet lassen. Lokale Installation bei gestoppten FC-/Modulprozessen über `Configuration → Flight Computer Modules → Add module ZIP`.

Benötigt wird **Python 3.11 x64 mit Tcl/Tk**. Der unveränderte Bootstrap kann fehlendes Python über winget installieren; anschließend richtet er seine eigene Python-Umgebung ein. Beide Installationswege benötigen Internet für die Laufzeitpakete. GitHubs allgemeiner Quellcode-Download ist kein vorbereitetes Installationspaket.

Der lokale Preview-Betrieb benötigt **keinen Zugang zum privaten Entwicklungsrepository**. Integrierte Update-, Moduldownload- und Programmreparaturpfade verwenden weiterhin die Entwicklungsquelle. Öffentliche Preview-Stände deshalb manuell aus diesem Repository beziehen; diese Lieferung ist kein vollständiges AFC-Upgrade-Paket.

## Validation and provenance

Publication requires successful manifest/source identity checks, deterministic ZIP reconstruction, original archive/module validators, fresh A/B preparation, the original protected-flight comparison helpers against the pinned source, native installer smoke checks and the unchanged production bootstrap's dependency/import/model checks. Package and native setup checks confirm that no handbook PDFs are installed.

The native setup smoke test substitutes the original CI-only bootstrap; the full production bootstrap runs separately without launching AFC. The CI does **not** run Elite Dangerous, native AFC windows, live capture or a real flight. The EXE is unsigned. ZIP timestamps, ordering and storage method are fixed; EXE byte reproducibility is not claimed.

`PREVIEW-BUILD-REPORT.json`, `PREVIEW-WINDOWS-VALIDATION.json` and `SHA256SUMS.txt` identify the nine release files and fresh Windows checks. Adjacent `.sha256` files are provided for both ZIPs and the production EXE. The smoke-test executable is not distributed.

Original source reference: `ba2bb2f298a2bd688b9cc589dae2be6eff8d814f`. Public program tag: `v2.0.0-alpha.52-preview.1`.

## Separate documentation and program / Dokumentation und Programm getrennt · 31.12.2026

The manuals use a personal first-person introduction and neutral technical and historical wording. They are maintained in the repository's documentation section. The program version remains Alpha 52 / FC 0.1.81; the navigation payload and separate SRS package retain their original bytes. The installer ZIP and EXE have been rebuilt and checked without the manuals.

The Windows validation reports remain available with the release. Earlier Actions runs with old author metadata were removed after the technical reports were preserved. The successful read-only publication check records the verified program release and the documentation revision checked at that time; later editorial changes do not replace the pinned program or its Windows evidence.

Die Handbücher verwenden einen persönlichen Einstieg in der Ich-Form und neutrale technische und historische Formulierungen. Sie liegen ausschließlich im Dokumentationsbereich des Repositories. Der Programmstand bleibt Alpha 52 / FC 0.1.81; Navigationspayload und separates SRS-Paket behalten ihre ursprünglichen Bytes. Installations-ZIP und EXE wurden ohne die Handbücher neu gepackt und geprüft.

Die Windows-Prüfberichte bleiben beim Release erhalten. Frühere Actions-Ausführungen mit alten Autorenangaben wurden nach Sicherung der technischen Berichte entfernt. Die erfolgreiche lesende Veröffentlichungsprüfung dokumentiert das geprüfte Programmrelease und die damalige Dokumentationsfassung; spätere redaktionelle Änderungen ersetzen weder den festgeschriebenen Programmstand noch dessen Windows-Nachweise.
