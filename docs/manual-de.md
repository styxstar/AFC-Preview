# Vorwort und Dank

**Ein großes Dankeschön an Stumpii**

Am Anfang dieser Dokumentation möchte ich Stumpii ein großes Dankeschön aussprechen – für sein Projekt, seine Ideen und die Arbeit, die er darin investiert hat.

Ich hatte zwar schon vorher erste Gedanken dazu, wie ein Autopilot für Elite Dangerous funktionieren könnte und welche Aufgaben er mir auf längeren Reisen abnehmen sollte. Sein Projekt war für mich jedoch der entscheidende Funke. Es gab meinen Überlegungen eine konkrete Grundlage, weckte neue Ideen und brachte mich dazu, diese weiterzuverfolgen. Die hier vorgestellte Weiterentwicklung baut auf seinen Ideen und seiner Arbeit auf. Diesen Ursprung möchte ich ausdrücklich anerkennen und würdigen.

Aus meinen eigenen Flügen entstanden nach und nach weitere Wünsche: einen möglichst zuverlässigen Begleiter für lange Reisen zu haben, ungewöhnliche Situationen besser aufzufangen und nachvollziehen zu können, warum der Autopilot eine bestimmte Entscheidung trifft. Viele der zusätzlichen Routinen, Anzeigen und Diagnosemöglichkeiten gehen auf solche praktischen Beobachtungen zurück. Im Mittelpunkt stand und steht dabei die Zuverlässigkeit.

Meine eigenen Programmierkenntnisse sind begrenzt. Deshalb habe ich ChatGPT und Codex zur Unterstützung genutzt, um meine Gedanken zu ordnen, technische Zusammenhänge besser zu verstehen und meine Ideen umzusetzen. Mein eigener Beitrag liegt vor allem in den Anforderungen, den Beobachtungen während der Flüge und den wiederholten Praxistests. Auch mit dieser Unterstützung braucht jede Änderung Zeit und sorgfältige Erprobung.

Das Ganze entsteht als Freizeitprojekt zwischen Beruf, Familie und Kindern. Neue Ideen sind manchmal schneller da als die nächste Gelegenheit für einen ausgiebigen Testflug. Und gelegentlich übernimmt eben das echte Leben die Steuerung – ganz ohne Rückfrage beim Autopiloten.

Diese Dokumentation soll verständlich machen, was ergänzt wurde, warum bestimmte Entscheidungen getroffen wurden und wo die Grenzen des aktuellen Stands liegen. Sie soll offen zeigen, was sich bereits in der Praxis bewährt hat, was noch experimentell ist und was zunächst eine Idee bleibt.

**Mein Dank gilt Stumpii für die Grundlage und die Inspiration. Sein Projekt war der Funke, der mich dazu gebracht hat, aus meinen ersten Gedanken etwas Konkretes zu machen.**

---

# 01  Zweck, Herkunft und dokumentierter Stand

Diese Dokumentation stellt den AFC als erweiterten Autopiloten für normale Reiseflüge in Elite Dangerous vor. Sie richtet sich an Anwender und an Entwickler, die nachvollziehen möchten, warum bestimmte Routinen, Messungen und Bedienelemente vorhanden sind. Zu jeder wichtigen Ergänzung gehören der Anlass, der Eingriffspunkt und die Grenze des bisherigen Nachweises.

Die technische Referenz ist **AFC 2.0.0-alpha.52 mit FC-A und FC-B 0.1.81**. Der dokumentierte Quellstand ist der veröffentlichte Commit ba2bb2f298a2bd688b9cc589dae2be6eff8d814f. Der normale Laptopflug erfolgt ohne aktiviertes SRS und VSS. Die gezeigte Oberfläche meldete SRS 0.1.21 als installiert, aber offline; VSS war nicht installiert. Damit ist der Betriebsumfang beschrieben, nicht die Abwesenheit sämtlicher Moduldateien oder Integrationsstellen.

**SRS (Star Recovery System) ist das optionale Zusatzmodul zur Sternrettung; die Anbindung ist integriert, das Modul separat verwaltet und ausdrücklich experimentell.** Erfolgreiche eigene Erprobung wurde bisher mit der Caspian Explorer berichtet. **VSS ist ein Forschungsprojekt zur automatischen Systemerkundung und wird hier als Platzhalter geführt; es ist noch nicht für die Weitergabe freigegeben.** Das neue Cobra-Mk-V-Flugergebnis vom 31. Dezember liegt bei Redaktionsschluss noch nicht vor.

## Der persönliche Ausgangspunkt

Mein ursprüngliches Ziel war ein zuverlässiger Autopilot für längere Reisen. Bei meinen Flügen hatte ich gelegentlich beobachtet, dass die Steuerung hängen blieb, das Schiff nur noch geradeaus flog oder sich der Autopilot vollständig abschaltete. Daraus entstanden die Ideen für die hier vorgestellten Ergänzungen. Im Vordergrund stand dabei die Zuverlässigkeit.

Diese Schilderung beschreibt eigene Beobachtungen bei den damaligen Flügen. Sie ist keine allgemeine Bewertung aller Flüge oder Installationen von EDAPGui. Die vorhandene Arbeit des ursprünglichen Projekts war die Grundlage, auf der diese Erweiterungen überhaupt möglich wurden.

## Herkunft und eigener Beitrag

Ausgangspunkt war die damals verwendete EDAPGui-Version. Das Repository nennt Stumpii/EDAPGui und SumZer0-git/EDAPGui als Upstream-Grundlagen sowie skai2/EDAutopilot als ältere Basis. Die fachliche Zuordnung unterscheidet übernommene Aufgaben, AFC-Ergänzungen und gemeinsam gewachsene Bereiche. Sie ersetzt keine zeilenweise Urheberschaftsanalyse.

| Herkunft | Bereiche | Einordnung |
| --- | --- | --- |
| EDAPGui und frühere Grundlagen | FSD Route Assist, ursprüngliche Sprung-/Tank-/Sternumgehungsabläufe, Supercruise- und Waypoint-Aufgaben, grundlegende Bild-/Journalverarbeitung, klassische Bedienseiten. | Übernommene Grundlage. Die heutigen Dateien können zusätzliche AFC-Anschlüsse und Anpassungen enthalten. |
| AFC-Projekterweiterungen | Adaptive AFC-Steuerergänzungen, Watchdog, Lighthouse, zusätzliche Recovery-Pfade; Supervisor, mehrere FC-Instanzen, Datenbus und kontrollierte Übergaben. | Aus den dokumentierten eigenen Anforderungen und Entwicklungsberichten hervorgegangene Ergänzungen; KI-unterstützt umgesetzt. |
| AFC-Diagnose und Messungen | Zusätzliche Helligkeitsproben, AHC-Referenzen, Sternreferenzen, Trainingsfotos, Beobachtungs-/Rettungsstatistik und passive Auswertungen. | Ergänzen die bereits vorhandenen Bild- und Logfunktionen. Nicht jede Bildaufnahme und nicht jedes Log stammt ursprünglich aus AFC. |
| Übernommen und weiterbearbeitet | Menüstruktur, Einstellungen, Kalibrierungszugang, Weboberfläche und Einbindung der ursprünglichen Flugabläufe. | Bestehende Funktionen werden neu geordnet oder um Schnittstellen ergänzt. Neue Oberfläche bedeutet nicht automatisch neue Fluglogik. |
| Separate Erweiterungen | SRS; VSS als weiterlaufendes Entwicklungsprojekt. | Eigenständige Zusatzmodule. Für die erste Vorstellung bleibt der normale AFC-Reiseflug maßgeblich. |

Der später geschützte **Alpha-27-Flugstand enthält bereits AFC-Ergänzungen**. Wenn diese Dokumentation von einer erhaltenen Fluggrundlage spricht, meint sie diesen festgehaltenen Referenzstand, nicht unveränderten Originalcode von Stumpii.

## KI-Unterstützung und Freizeitprojekt

Die Anforderungen, Beobachtungen und Praxistests stammen aus meiner eigenen Nutzung. Da meine Programmierkenntnisse begrenzt sind, habe ich ChatGPT und Codex zur Unterstützung bei der Umsetzung und Dokumentation eingesetzt. Die KI half beim Analysieren, Formulieren und Programmieren. Ein plausibler Vorschlag war dabei noch kein bestandener Flugtest.

Entwicklung und Tests finden in meiner Freizeit statt. Zwischen Beruf, Familie und Kindern hat das echte Leben allerdings gelegentlich die höhere Steuerungspriorität. Deshalb brauchen manche Versuche und Verbesserungen etwas länger.

## Wie die Belege zu lesen sind

**Quellcodebefund** beschreibt den dokumentierten Build. **Technische Prüfung** beschreibt einen bestimmten Vergleich oder Prüfstand. **Praxisbericht** beschreibt einen beobachteten Flug. **Konzept** bezeichnet eine Idee, deren Umsetzung oder allgemeine Erprobung noch aussteht. Diese Ebenen werden im Dokument ausdrücklich auseinandergehalten.

Quellen: [S1: README.md](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/docs/TECHNICAL-EVIDENCE.md) · [S2: docs/ALPHA38-FLIGHT-BASELINE.md](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/docs/TECHNICAL-EVIDENCE.md) · [S3: docs/ALPHA52-TECHNIK.md](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/docs/TECHNICAL-EVIDENCE.md) · [S4: Alpha-52-Release](https://github.com/styxstar/AFC-Preview/releases/tag/v2.0.0-alpha.52-preview.1)

Historische und persönliche Grundlage: H1–H3 im Quellenkapitel.

# 02  Architektur und die Gründe hinter den Routinen

Der Supervisor verwaltet Programme und Zustände. Die Flugcomputer führen die Navigation aus. Der zentrale Eingabe-Broker entscheidet, wer im jeweiligen Moment Tasten- und Mausbefehle senden darf. FC-A und FC-B verwenden dasselbe veröffentlichte Navigationsprogramm in getrennten Prozessen und Verzeichnissen; ihre Zustände und lokalen Daten sind getrennt.

**Steuerungsautorität** bedeutet die tatsächliche Berechtigung zur Eingabe. Ein Prozess kann laufen, bereit sein und seine Oberfläche anzeigen, ohne das Schiff zu steuern. Vor einer neuen Freigabe müssen zuvor gehaltene Tasten freigegeben sein. Die warme Übergabe wartet auf einen geeigneten bestätigten Checkpoint; die kalte Übergabe entzieht die bisherige Autorität sofort.

Der **Datenbus** überträgt Zustands-, Oberflächen-, Konfigurations- und Übergabenachrichten zwischen den Prozessen. Namen wie mission.json oder ready.json bezeichnen im verwalteten Betrieb auch Nachrichtenthemen im Speicher; sie sind nicht pauschal als ständig neu geschriebene Steuerdateien zu verstehen. Der Bus und der Eingabe-Broker haben unterschiedliche Aufgaben.

Quellen: [S5: AFCAlphaSupervisor.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/AFCAlphaSupervisor.py) · [S6: AFC2Control.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/AFC2Control.py)

| Beobachtung / Bedarf | Ergänzung | Zweck und tatsächliche Wirkung |
| --- | --- | --- |
| Das Schiff kommt trotz Weiterflug nicht zum nächsten Sprung. | Watchdog | Überwacht passende Flugzustände und eine eigene Frist. Darf unter seinen Status- und Zielprüfungen eine einmalige FSD-Anforderung auslösen; aktive Steuerfunktion. |
| Die Richtung ist optisch nicht zuverlässig bestimmbar. | Lighthouse | Sucht systematisch nach einer brauchbaren Referenz und übernimmt diesen optischen Rettungsweg exklusiv. Bildgedächtnis und Suchbewegungen sind Teil seiner aktiven Funktion. |
| Bilderfassung oder ein geeigneter Recovery-Versuch fällt aus. | Auto Recovery | Beendet den fehlgeschlagenen Ablauf kontrolliert und setzt bei gültigem Kontext mit begrenzten Versuchen auf demselben Routenworker neu an. |
| Ein Sprung wurde begonnen, die Ankunft ist aber noch nicht bestätigt. | Arrival Recovery | Wartet erst nach dem terminalen Fehler und ursprünglichem Cleanup zusätzlich auf eine passende sichere Ankunft. Die Wartephase sendet keine Flugbefehle. |
| Mehrere Computer und optionale Dienste müssen zusammenarbeiten. | Supervisor, Datenbus und Autoritätsverwaltung | Trennen Prozessbetrieb, Bereitschaft, Auftrag und Eingabefreigabe. Ein Dienstfehler darf die Navigations-FCs nicht automatisch mit beenden. |
| Ein Log erklärt nicht, was tatsächlich im Bild erkennbar war. | Zusätzliche Messungen und Referenzbilder | Liefern Material für spätere Analyse und Optimierungen. Ihre Speicherung allein ändert den Flugablauf nicht. |

Quellen: [S7: EDAPEarlyFSD.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/EDAPEarlyFSD.py) · [S8: EDAPLighthouseSearch.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/EDAPLighthouseSearch.py) · [S9: EDAPAFC.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/EDAPAFC.py) · [S10: AFC2ArrivalRecovery.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/AFC2ArrivalRecovery.py) · [S3: docs/ALPHA52-TECHNIK.md](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/docs/TECHNICAL-EVIDENCE.md)

## Der Code lässt sich vom Auftrag zur Einzelentscheidung lesen

Ein sinnvoller Einstieg beginnt beim Supervisor und beim Routenauftrag, führt dann zu Ausrichtung und FSD-Besitz und erst danach zu einzelnen Rettungs- oder Bildroutinen. Andernfalls kann eine Hilfsfunktion wie ein zweiter unabhängiger Pilot wirken, obwohl sie nur innerhalb eines bereits kontrollierten Aufrufs arbeitet.

| Leseschritt | Einstieg | Frage |
| --- | --- | --- |
| 1 | README.md; docs/ALPHA38-FLIGHT-BASELINE.md | Woher kommt die Anwendung, welche Fluggrundlage wurde bewusst erhalten? |
| 2 | AFCAlphaSupervisor.py; AFC2Control.py: InputGate / DataBus | Welche Prozesse laufen, wer darf steuern und wie werden Zustände übertragen? |
| 3 | ED_AP.py: engine_loop, fsd_assist, _afc_route_leg, _afc_post_arrival | Wie wird ein Routenauftrag ausgeführt und beendet? |
| 4 | EDAPEarlyFSD.py: try_start, request_normal, watch_observe, watch_tick, finish | Wer besitzt den FSD-Versuch, welche Freigaben und Bestätigungen sind nötig? |
| 5 | EDAPLighthouseSearch.py; EDAPAFC.py: AutoRecovery; AFC2ArrivalRecovery.py | Welcher konkrete Fehler führt zu welcher begrenzten Wiederherstellung? |
| 6 | EDAPAHC.py; EDAPStarReference.py; AFCRollShadow.py; EDAPAdaptiveVision.py | Was wird gesammelt, was nur bewertet und was beeinflusst tatsächlich die Steuerung? |
| 7 | AFC2ConfigView.py; docs/AFC-settings-schema.json; test_afc51_flight.py; test_afc52_flight.py | Wie wirken die sichtbaren Optionen, und welche Teile decken die Schutzprüfungen ab? |

# 03  Flugablauf: der normale Routenzyklus

```mermaid
flowchart TD
    %% Repeated end fields, if present, denote the same outcome.
    start("`Start vorbereiten`"):::start
    target{"`Sprungziel?`"}:::decision
    flight("`Ausrichten → springen
Zusatzpfade: Tafel 2/3`"):::normal
    transfer{"`Bestätigte Ankunft
+ Übergabe bereit?`"}:::decision
    post("`Honk · Sternpassage
Tanken bei Bedarf · Position`"):::normal
    low{"`Treibstoff
zu niedrig?`"}:::decision
    stop("`Route beenden`"):::failure
    dest{"`Ziel im
System?`"}:::decision
    sc("`SC Assist`"):::normal
    done("`Abgeschlossen`"):::success
    handover("`Anderer FC übernimmt`"):::normal
    start --> target
    target -->|"ja"| flight
    target -->|"nein"| dest
    flight --> transfer
    transfer -->|"ja"| handover
    transfer -->|"nein"| post
    post --> low
    low -->|"ja"| stop
    low -->|"nein"| target
    dest -->|"ja"| sc
    dest -->|"nein"| done
    classDef normal fill:#EAF3FF,stroke:#648CC4,color:#183B61,stroke-width:1.5px;
    classDef decision fill:#FFF5D9,stroke:#C5A65A,color:#654E1D,stroke-width:1.5px;
    classDef start fill:#DDF1EC,stroke:#518D80,color:#164F45,stroke-width:1.5px;
    classDef success fill:#E4F4ED,stroke:#5B9B7D,color:#245840,stroke-width:1.5px;
    classDef failure fill:#FDECEC,stroke:#C77575,color:#713A3A,stroke-width:1.5px;
    classDef optional fill:#F2EAFE,stroke:#9B7DC3,color:#593A7D,stroke-width:1.5px;
    classDef intervention fill:#EAEFFD,stroke:#7B8FC6,color:#344F87,stroke-width:1.5px;
    linkStyle default stroke:#63768D,stroke-width:1.5px;
```

[Diagramm als SVG öffnen](diagrams/flight_01_normal.svg)

**Tafel 1: Normaler FSD-Routenflug.** Der Einstieg berücksichtigt den vorhandenen Flugzustand. Ein Routenabschnitt richtet das Ziel aus, führt den Sprung aus und wertet die Ankunft aus. Eine angeforderte warme Übergabe wird an der vorgesehenen bestätigten Grenze behandelt. Danach folgen Honk, Sternpassage, Tankentscheidung und Positionierung für den nächsten Abschnitt.

Der Honk läuft in einem Nebenworker. Die Darstellung fasst interne Einzelprüfungen zusammen; Tankbedarf allein reicht für Tanken nicht aus, auch Scoop und geeigneter Stern müssen passen. Ein fehlendes nächstes Sprungziel kann den Routenabschluss oder den Anschluss des Supercruise Assist bedeuten. Im vorgeführten Basisbetrieb findet keine VSS-Übergabe statt.

Quellen: [S11: ED_AP.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/ED_AP.py) · [S7: EDAPEarlyFSD.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/EDAPEarlyFSD.py) · [S12: AFC2SurveyFlight.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/AFC2SurveyFlight.py)

# 04  Eingriffe innerhalb eines Sprungversuchs

```mermaid
flowchart TD
    %% Repeated end fields, if present, denote the same outcome.
    start("`Laufender Sprungversuch`"):::start
    due{"`Watchdog scharf
+ Frist um?`"}:::decision
    guard{"`FSD frei +
Status/Ziel gültig?`"}:::decision
    request("`Einmal FSD anfordern
Bestätigung abwarten`"):::intervention
    transition{"`Sprungübergang?`"}:::decision
    light{"`Lighthouse aktiv
oder zulässig?`"}:::decision
    recovery("`Geprüfte
Neuausrichtung`"):::intervention
    lighthouse("`Exklusive Bildsuche
Begrenzte Einzelversuche`"):::intervention
    regular("`Regulärer Flug
oder Warten`"):::normal
    hold("`Keine neue FSD-Taste
Pause / Fehler`"):::normal
    arrival("`Ankunft prüfen
Rückkehr / Fehler`"):::success
    start --> due
    due -->|"nein"| regular
    due -->|"ja"| guard
    guard -->|"nein"| hold
    guard -->|"ja"| request
    request -->|"bestätigt"| transition
    transition -->|"ja"| arrival
    transition -->|"nein"| light
    light -->|"nein"| recovery
    light -->|"ja"| lighthouse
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

[Diagramm als SVG öffnen](diagrams/flight_02_watchdog_lighthouse.svg)

**Tafel 2: Bedingte Watchdog- und Lighthouse-Eingriffe.** Der Watchdog kann nur nach Scharfschaltung und erfüllten Kontextprüfungen seinen vorgesehenen FSD-Versuch anfordern. Eine bestehende Ladung wird übernommen; ein erneuter Tastendruck darf sie nicht blind wieder abschalten. Lighthouse benötigt die dafür bestätigte erzwungene Ladung, seine Freigaben und den passenden optischen Stillstand.

Lighthouse stellt den bisherigen Watchdog bei Übernahme zurück. Der optionale Recovery-Timeout begrenzt die aktive Lighthouse-Suche nicht. Eine erfolgreiche Freigabe oder ein sichtbarer Sprungübergang ist noch keine bestätigte Ankunft. Begrenzte Nachkorrekturen und die genaueren Guards stehen im Code und im Optionen-Katalog.

Quellen: [S7: EDAPEarlyFSD.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/EDAPEarlyFSD.py) · [S8: EDAPLighthouseSearch.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/EDAPLighthouseSearch.py)

# 05  Fehler, Wiederaufnahme und optionale Dienste

```mermaid
flowchart TD
    %% Repeated end fields, if present, denote the same outcome.
    start("`Technischer Fehler`"):::start
    choose{"`Welcher Pfad
ist zulässig?`"}:::decision
    stop_none("`Route bleibt
beendet`"):::failure
    auto("`Auto Recovery
Capture-Fehler /
RecoveryTimeout`"):::intervention
    a("`Begrenzt neu starten
Kontext prüfen`"):::intervention
    resume_a("`FSD Route Assist
fortsetzen`"):::success
    stop_a("`Route bleibt
beendet`"):::failure
    arrival("`Arrival Recovery
Exakter Fehler,
Ankunftskandidat`"):::intervention
    b("`Passiv warten
Ankunft verifizieren`"):::intervention
    resume_b("`FSD Route Assist
fortsetzen`"):::success
    stop_b("`Route bleibt
beendet`"):::failure
    srs("`SRS · experimentell
StarDrop + aktiviert
Dienst bereit`"):::optional
    c("`Exklusiv übergeben
Rückgabe prüfen`"):::optional
    resume_c("`FSD Route Assist
fortsetzen`"):::success
    stop_c("`Route bleibt
beendet`"):::failure
    start --> choose
    choose -->|"keiner"| stop_none
    choose --> auto
    auto --> a
    a -->|"gelungen"| resume_a
    a -->|"sonst"| stop_a
    resume_a ~~~ stop_a
    choose --> arrival
    arrival --> b
    b -->|"verifiziert"| resume_b
    b -->|"sonst"| stop_b
    resume_b ~~~ stop_b
    choose -.-> srs
    srs -.-> c
    c -.->|"verifiziert"| resume_c
    c -.->|"sonst"| stop_c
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

[Diagramm als SVG öffnen](diagrams/flight_03_recovery.svg)

**Tafel 3: Fehlerabhängige Wiederherstellung.** Die Routinen sind keine feste Rettungsleiter. Auto Recovery behandelt geeignete RecoveryTimeout-/Capture-Fehler. Arrival Recovery setzt nach dem ursprünglichen Cleanup nur an drei genau benannten terminalen Übergangsfehlern an: normaler Flug, Watchdog oder Lighthouse mit begonnenem Übergang ohne bestätigte Ankunft. SRS benötigt einen bestätigten StarDrop, Opt-in, frischen bereiten Dienst und gültigen Kontext. Wiederholte Endfelder bezeichnen denselben Zustand; sie sind zur besseren Lesbarkeit je Pfad dargestellt.

Arrival Recovery beobachtet während seiner Wartephase passiv. Erst nach erneut geprüfter Ankunft wird der bestehende Routenauftrag fortgesetzt. SRS bleibt experimentell und ist im gezeigten Basisbetrieb aus. Ohne passende Freigaben bleibt der Flug beendet; ein vorhandener Modulname ist keine automatische Erlaubnis zur Steuerübernahme.

Quellen: [S11: ED_AP.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/ED_AP.py) · [S9: EDAPAFC.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/EDAPAFC.py) · [S10: AFC2ArrivalRecovery.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/AFC2ArrivalRecovery.py) · [S13: AFC2SRS.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/AFC2SRS.py)

# 06  Warum Messdaten und Bilder gesammelt werden

Die zusätzlichen Messungen sollen **spätere Auswertungen und gezielte Optimierungen ermöglichen**. Ein Textlog „Ziel nicht gefunden“ lässt viele Ursachen offen. Ein zugehöriges Referenzbild kann zeigen, ob das Ziel verdeckt war, der Ausschnitt nicht passte, der Hintergrund zu hell war oder mehrere Bildmerkmale ähnlich aussahen. Messwerte und Zeitbezüge helfen, diese Beobachtung dem richtigen Flugabschnitt zuzuordnen.

Der wissenschaftliche Gedanke liegt in der Arbeitsweise: beobachten, Bedingungen festhalten, eine Erklärung entwickeln, gezielt ändern und das Ergebnis erneut prüfen. Anregungen aus Astronomie und Bildverarbeitung führten unter anderem zu Mehrbildvergleichen, Kontrastbetrachtungen und der Untersuchung von Sternhelligkeit. Das beschreibt einen methodischen Anspruch, keine wissenschaftlich validierte Gesamtsteuerung.

## Wahrnehmung, Archivierung und Lernen erfüllen verschiedene Aufgaben

Die Kompass-/Zielerkennung und die aktive Lighthouse-Suche liefern Informationen für die laufende Steuerung. Eine Vorschau macht solche Informationen sichtbar. Ein Bildarchiv speichert Material für spätere Untersuchungen. Eine adaptive Steuerkurve oder die ausdrücklich experimentelle Adaptive Vision kann dagegen tatsächlich künftige Steuerentscheidungen beeinflussen.

Deshalb gilt: **Messdaten sammeln ist nicht automatisch Lernen, und Lernen ist nicht immer nur eine passive Aufzeichnung.** Die zusätzliche Speicherung lässt sich bei den folgenden Sammlungen gezielt abschalten; die zur Navigation benötigte Bilderkennung bleibt eine eigene Funktion.

| Sammlung / Schalter | Wozu die Daten dienen | Default und Speicherverhalten |
| --- | --- | --- |
| Learn star brightness / star_learning | Kompakte Helligkeitshistogramme nach Beobachtungskontext für spätere Schwellen- und Fehleranalyse. Keine automatische Schwellenänderung. | Ein. Anhängende Messdateien; ein begrenzter interner Puffer ist kein belegtes Gesamtlimit auf der Festplatte. |
| Star reference capture / star_reference | WGC-Ankunftsreferenzen und Kontrast-/Flächenmessungen; Auswertung in Hyperraum-Leerlauf. Sternklasse sowie verfügbare Temperatur-/Radiusdaten dienen diagnostischen Vergleichen. | Aus. Bis 2.000 Messzeilen und 128 JPGs; ältere eigene Referenzbilder werden rotiert. |
| AHC reference collection / ahc_collect | Passive Kompass- und Zielreferenzen mit Metadaten; unbestätigte Muster werden nicht allein durch Sammeln zu einem trainierten Modell. | Ein. Default 128 MiB; bei erreichtem Limit stoppt die Sammlung, bisherige Bilder bleiben erhalten. |
| Enable training photos / photo_enabled | WGC-Bilder während Abflug/Ladung für spätere Auswertung und Trainingsvorbereitung. Flugerkennung bleibt durch den Speicherschalter unverändert. | Aus. Separate Bild- und MiB-Grenzen; 0 bedeutet unbegrenzt. Am Limit stoppt die Sammlung, alte Dateien werden nicht gelöscht. |
| Save Lighthouse diagnostic images / lighthouse_images | Gespeicherte Original-, Kandidaten- und Filterbilder erklären die aktive Suche im Nachhinein. | Ein. Abschaltbar unabhängig von Enable Lighthouse. Hier wird kein nicht belegtes allgemeines Festplattenlimit behauptet. |

Quellen: [S14: docs/AFC-settings-schema.json](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/docs/AFC-settings-schema.json) · [S15: EDAPAHC.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/EDAPAHC.py) · [S16: EDAPStarReference.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/EDAPStarReference.py) · [S17: EDAPDeparturePhotos.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/EDAPDeparturePhotos.py) · [S8: EDAPLighthouseSearch.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/EDAPLighthouseSearch.py) · [S7: EDAPEarlyFSD.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/EDAPEarlyFSD.py)

## Was der Astronomiebezug konkret bedeutet

Die AFC-Diagnoseroutine **StarReference** kann untersuchen, wie Bildhelligkeit und zusammenhängende helle Flächen mit Sternklasse und weiteren verfügbaren Sternparametern zusammenpassen. Das hilft bei der Frage, ob ein beobachteter Effekt eher zum Stern, zur Darstellung oder zur Erkennung gehört. Der dafür verwendete zentrale Bildausschnitt ist eine unkalibrierte Näherung; eine verifizierte Sternsegmentierung oder ein physikalisches Messinstrument folgt daraus nicht.

Das **AFC/Lighthouse Vision Lab** ist ein im AFC enthaltenes Diagnosewerkzeug. Es vergleicht unterschiedliche Aufbereitungen derselben Spielaufnahme und hilft damit, Probleme der Bilderkennung zu untersuchen.

Das **VSS Vision Lab** ist eine separate kleine Test- und Forschungsumgebung für Experimente mit Bilderkennung. Es gehört nicht zum AFC und wird mit diesem Preview weder mitgeliefert noch installiert. Der ähnliche Name bezeichnet hier ein eigenständiges Forschungswerkzeug.

Die passive Roll-Beobachtung **Roll Shadow** (AFCRollShadow.py) bewertet vorhandene Drehbewegungen und mögliche Kalibrierkorrekturen, sendet selbst keine Flugbefehle und übernimmt Vorschläge nicht automatisch. Die aktive Kurvenanpassung und Adaptive Vision werden deshalb getrennt beschrieben.

## Abschalten und Ressourcen

Die Sammelschalter sind im Entwicklerbereich aufgeführt. Das Abschalten einer Sammlung verhindert künftige zusätzliche Aufzeichnungen nach Übernahme der Einstellung; es löscht nicht pauschal ihre bisherigen Daten. Vorschau, Web-Livebilder und Speicherung haben eigene Schalter. „Vorschau aus“ bedeutet daher nicht „Bilderkennung aus“.

Passiv bedeutet hier: keine eigenen Flugbefehle durch die Sammlung. Verarbeitung und Speicherung benötigen trotzdem Rechenzeit und Speicher. Begrenzte Sammlungen und abschaltbare Zusatzaufzeichnung helfen, den Umfang passend zum Testziel zu wählen. Im Katalog sind die Build-Defaults dokumentiert; die tatsächlichen Laptopwerte müssen aus dessen Konfiguration bestimmt werden.

Quellen: [S18: EDAPVisionLab.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/EDAPVisionLab.py) · [S19: AFCRollShadow.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/AFCRollShadow.py) · [S20: EDAPAdaptiveVision.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/EDAPAdaptiveVision.py) · [S21: EDAPLiveVision.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/EDAPLiveVision.py)

# 07  Menükonzept und tägliche Bedienung

Die Oberfläche wuchs mit mehreren Flugcomputern, gemeinsamen Einstellungen, Zusatzdiensten und Diagnosefunktionen. Die Überarbeitung bündelt deshalb drei Aufgaben: **Betrieb im Main-Bereich**, **Beobachtung in Mission Timer und Data Bus** sowie **Einrichtung in Configuration**. Selten benötigte Sammel- und Entwicklungsoptionen sind gesondert zugänglich.

Die ursprünglichen FC-Seiten Settings, Debug/Test und Calibration wurden zentral als Live-Seiten eingeordnet. Sie sind im Code weiterhin vorhanden. Die operative FC-Ansicht bleibt dadurch übersichtlicher; schema-beschriebene Einstellungen können zusätzlich ohne laufenden FC angezeigt und bearbeitet werden. Eine ausgegraute Aktion kann einen unpassenden Zustand oder fehlende Bereitschaft anzeigen.

## Statusbegriffe

| Begriff | Bedeutung in dieser Oberfläche |
| --- | --- |
| **ACTIVE** | Dieser FC besitzt die aktive Rolle/Eingabeautorität. Das bedeutet nicht automatisch, dass gerade ein FSD-Routenflug läuft. Ein aktiver FC kann im Missionsmodus **IDLE** sein. |
| **STANDBY / READY** | Prozess vorhanden und als Ziel vorbereitet; kein gleichzeitiger zweiter steuernder FC. Warm handover benötigt frische Bereitschaft des kompatiblen Ziels. |
| **OFFLINE / gestoppt** | Der Modulprozess läuft nicht. Das ist die Voraussetzung für Einstellungen mit `apply=offline`. Nur einen Flugauftrag zu stoppen reicht hierfür nicht. |

Im Sub Mode werden **Installiert**, **Prozess**, **Bereit**, **Aktiviert** und **Steuerung** getrennt angezeigt. Ein installiertes oder gestartetes SRS besitzt dadurch noch keine Steuerungsberechtigung. Für die erste Vorstellung bleiben SRS und VSS ausgeschaltet. Ihre sichtbaren Anschlüsse erklären die Erweiterbarkeit.

## Main: Modulprozesse

| Exakte UI-Bezeichnung | Tatsächliche Wirkung | Grenzen / Abgrenzung |
| --- | --- | --- |
| **Start FC-A**, **Start FC-B**, entsprechend **Start SRS** | Startet den Prozess des gewählten Moduls. Der erste Navigations-FC erhält die aktive Rolle; bei vorhandener aktiver Instanz startet ein weiterer Navigations-FC als vorbereiteter Standby. SRS startet in Bereitschaft. | Start ist kein ausdrücklicher Start des FSD-Routenassistenten. Laufende Übergabe, Update, bereits laufender Prozess oder unterbrochene Aktualisierung können den Start sperren. |
| **Shutdown FC-A / FC-B / SRS** | Fordert geordnetes Beenden an. Bei Standby wird ein Shutdown-Signal gesendet; beim aktiven FC wird der Befehl `stop-worker` an den FC weitergegeben. | Ein aktiver Navigations-FC darf auf diesem Weg nicht beendet werden, solange ein anderer Navigations-Standby vorhanden ist: erst übertragen oder den Standby beenden. SRS/VSS in Bereitschaft werden dabei anders behandelt als weitere Navigation-FCs. |
| **Force shutdown …** | Beim Navigations-FC bzw. SRS wird die kontrollierte Prozessbeendigung erzwungen; aktive Eingabeautorität wird entzogen. | Verliert möglicherweise noch ungespeicherte Sitzungsdaten; löst **keine automatische Übernahme** durch den anderen FC aus. Lokaler Bestätigungsdialog; im Web mit Bestätigungsmarkierung. VSS besitzt einen besonderen Pfad zum Sichern der Sitzung, deshalb nicht pauschal als sofortiger `kill` aller Modularten beschreiben. |
| **Autostart** auf Dienstseiten | Speichert die Startpräferenz des entsprechenden Dienstes. | Nur lokal bedienbar. Startbereitschaft des Dienstes ist nicht gleich Aktivierung eines Flug-Sub-Modes. |
| **Shutdown active FC** | Dieselbe geordnete Shutdown-Funktion für den derzeit aktiven FC. | Von **Stop all assists** zu unterscheiden: Hier wird der FC-Prozess beendet. |

## Main: Übergaben

| Exakte UI-Bezeichnung | Tatsächliche Wirkung |
| --- | --- |
| **Target FC** | Wählt ein mit aktueller Mission und Übergabevertrag kompatibles Ziel. Auswahl allein überträgt nichts. |
| **Warm handover** | Fordert eine Übergabe am bestätigten Modul-Checkpoint an. Der bisherige FC fliegt bis dahin weiter. Das Ziel muss als READY registriert sein; dessen Bereitschaft darf nicht älter als fünf Sekunden sein. Erst nach Validierung wird exklusive Eingabeautorität übertragen. Der bisherige FC wird geparkt. |
| **Cold handover** | Entzieht dem bisherigen FC sofort die Autorität und beendet dessen Prozess. Danach wird die Übernahme durch ein kompatibles Ziel vorbereitet. In einem frisch verifizierten sicheren Cockpitzustand kann der Supervisor einen Nullschubbefehl auslösen. Dies ist ein Eingriff in den Flug, keine harmlose Ansichtsfunktion. |
| **Cancel pending warm handover** | Bricht eine noch nicht übertragene warme Übergabe ab. Die Computer bleiben dabei grundsätzlich weiter in Betrieb. Nach bereits entzogener/übertragener Autorität ist diese Rücknahme nicht beliebig möglich. |
| **Modulauftrag stoppen** | Kontextabhängige Bezeichnung derselben Abbruchfläche bei SRS-/VSS-Auftrag oder offenem Rückgabefall. Dann wird der Modulauftrag gestoppt. |
| **Rücknahme prüfen** | Erscheint bei einem gehaltenen/offenen Rückgabefall. Fordert eine erneute Prüfung zur Rückgabe an den ursprünglichen FC an. Nur lokal bedienbar. Die Schaltfläche erteilt selbst noch keine Flugfreigabe. |

## Main: Befehle des aktiven Moduls

| UI | Befehl | Zweck |
| --- | --- | --- |
| **Start / Stop FSD Route Assist** | `fsd.route.toggle` | Startet oder stoppt den FSD-Routenassistenten im aktiven Navigations-FC. |
| **Stop all assists** | `flight.stop` | Sendet den Stopp der Assistenzfunktionen an das aktive Modul. Prozess-Shutdown ist eine andere Aktion. Bei einem beteiligten VSS-Auftrag wird der gemeinsame Abbruchpfad verwendet. |
| **Reset flight statistics** | `flight.stats.reset` | Setzt Flugstatistiken über den aktiven FC zurück. Dies ist eine Datenänderung, keine reine Anzeige. |

Der Bereich Supervisor / handover log lässt sich nach Reihenfolge, Schweregrad und Suchtext filtern; Auto Scroll folgt neuen Einträgen. Diese Filter ändern die Anzeige, nicht die bereits erfolgten Flugentscheidungen.

## Mission Timer und Flugstatistik

Diese Seite zeigt Daten aus vorhandenen Veröffentlichungen des FC. Der Timer ist ein Beobachtungsinstrument. Eine veränderte Anzeige oder statistische Auswertung optimiert nicht selbst den Flug.

| Anzeige / Option | Bedeutung |
| --- | --- |
| **CURRENT SYSTEM** / **LAST CONFIRMED SYSTEM**, **NEXT SYSTEM**, **STAR CLASS** | Verifizierte bzw. zuletzt bestätigte Navigationsdaten. Veraltete/in Transit befindliche Daten werden als solche dargestellt, statt eine aktuelle Position zu behaupten. |
| **SESSION ACTIVE TIME**, **TIME IN SYSTEM**, **FSD IN**, **FSD STATUS** | Zeit- und FSD-Zustandsanzeigen aus dem bestehenden FC-Snapshot. |
| **MIN TIME (SESSION)**, **AVG TIME (SESSION)**, **MAX TIME (SESSION)** | Gemessene Sprungintervalle der Sitzung. |
| Sprungbalken | Letzte Sprünge, mit Details beim Überfahren; Tanken, Watchdog/Lighthouse/Failsafe können gekennzeichnet sein. |
| **ETA TO DESTINATION**, Routenfortschritt | Geschätzte verbleibende Zeit und Zahl der Sprünge. Fehlende Route wird als **Route unavailable** dargestellt. Die ETA ist eine Schätzung, kein Erfolgsversprechen. |
| **WATCHDOG STATISTICS – CURRENT SESSION** | Starts, Expired, Completed, Failed. |
| **LIGHTHOUSE STATISTICS – CURRENT SESSION** | Activations, Recovered, Failed, In progress; zusätzlich Erfolgsquote, durchschnittliche/maximale Dauer und Unterbrechungen, soweit gemessen. |
| **AUTO RECOVERY** / **ARRIVAL RECOVERY** | Gesonderte Zustands-/Ergebnisanzeigen dieser Mechanismen. Keine SRS-Erfolgsmeldungen. |
| **Flight statistics** | Wechselt zur Historie mit Sprungintervallen, Ausrichtungsdauer nach Sternumflug und Yaw/Pitch-Pulsen. Tabelle: Arrival, Duration, Refuel, Net flight, WD, LH, FS, From, To. |
| **Reset statistics** | Fragt ausdrücklich nach dem Löschen sämtlicher Lifetime- und Sitzungs-Flugstatistiken. Lerndaten bleiben laut Dialog davon getrennt. Anschließend wird der Resetbefehl an den aktiven FC gesendet. |

## Data Bus

Die Busansicht macht Verbindungen, Nachrichtenverkehr und Zustandspublikationen sichtbar. Sie hilft bei der Frage, ob ein Modul noch aktuelle Daten liefert und ob eine angezeigte Information veraltet ist. Ein empfangenes READY-Signal ersetzt die übrigen Prüfungen einer Steuerungsübergabe nicht.

Quellen: [S5: AFCAlphaSupervisor.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/AFCAlphaSupervisor.py) · [S22: AFC2NativeUI.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/AFC2NativeUI.py) · [S23: AFC2TimerView.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/AFC2TimerView.py) · [S24: AFC2Mission.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/AFC2Mission.py) · [S25: AFC2Observation.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/AFC2Observation.py) · [S6: AFC2Control.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/AFC2Control.py) · [S26: AFC2SubMode.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/AFC2SubMode.py)

# 08  Konfiguration, Module und Anzeige

## Configuration Management

Diese Seite steuert, welche kompatiblen Einstellungen zwischen Navigations-FCs geteilt werden. Gemeinsame Optionen, persönliche Schiffskalibrierung, Laufzeitzustand und komplette Installation sind unterschiedliche Datenbereiche.

| Exakte UI-Bezeichnung | Wirkung |
| --- | --- |
| **Mode: Shared** | Gemeinsam kompatible, als gemeinsam nutzbar deklarierte Idle-Einstellungen der Navigation-FCs werden zentral geteilt. Nicht sämtliche Dateien/Parameter werden identisch gemacht. |
| **Mode: Independent** | Keine gemeinsam angewendeten Optionen; lokale FC-Werte bleiben maßgeblich. Automatische Übertragung von Lerndaten beim Handover wird in diesem Modus nicht freigegeben, auch wenn die Checkbox zuvor gesetzt war. |
| **Mode: Hybrid** | Nur die angekreuzten kompatiblen Einstellungsgruppen werden geteilt. |
| **Source FC** | Quelle, aus der beim Anwenden des Modus die gemeinsam zu nutzenden Werte übernommen werden. Nicht automatisch der aktive FC. |
| Gruppen-Checkboxen | Bestimmen im Hybrid-Modus die gemeinsamen Gruppen. |
| **Transfer compatible learning data on handover** | Erlaubt kompatible Lerndatenübertragung am Übergabepunkt. Dies ist weder ein allgemeines Dateisynchronisieren noch das Starten eines Trainings. Im Transfer wird zusätzlich gleiche Modulart und nicht-Independent geprüft. |
| **Apply configuration mode (all FCs stopped)** | Speichert/übernimmt Modus, Gruppen, Quelle und Lerntransferpräferenz. Alle Worker müssen gestoppt sein, Übergaben und Updates beendet. |
| **Profile / defaults scope** | Bestimmt, ob die folgende Profil-/Defaultoperation Shared oder einen bestimmten FC betrifft. |
| **Copy source → target** | Kopiert kompatible lokale Optionen vom Quell- zum Ziel-FC. Bereits Shared verwaltete Optionen werden davon ausgenommen. |
| **Restore defaults (scope)** | Stellt die im jeweiligen Schema definierten Defaults im gewählten Scope her. |
| **Profile**, **Save profile**, **Load profile** | Speichert bzw. lädt kompatible Einstellungswerte als benanntes Profil in `configuration-profiles`. Keine vollständige Installation, kein Flugzustands-Backup. Auch Speichern des Profils wird hier durch die Offline-Sperre geschützt. |
| **Compare settings** | Vergleicht unterstützte wirksame Werte von Quelle und Ziel; reine Anzeige. |

## Einstellungen eines bestimmten FC

Unter dem jeweiligen FC stehen die schema-beschriebenen Gruppen sowie Live Settings, Live Debug/Test, Live Calibration und FC Updates. Die Live-Seiten benötigen den laufenden zugehörigen FC. Reload lädt gespeicherte Werte in die betreffende Ansicht; Save settings speichert die gezeigte Gruppe gemäß ihrem Übernahmevertrag.

Kalibrierungs- und Einstellungstransfers prüfen Quell-/Zielmodul und passende Verträge. Kalibrierungen bleiben FC-spezifisch. Das Kopieren von Einstellungen ist kein Ersatz für die Prüfung, ob eine Kalibrierung zum eigenen Schiff und zur eigenen Darstellung passt.

Quellen: [S27: AFC2Config.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/AFC2Config.py) · [S28: AFC2ConfigView.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/AFC2ConfigView.py) · [S5: AFCAlphaSupervisor.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/AFCAlphaSupervisor.py)

## Flight Computer Modules

Modulverwaltung verändert die Zusammenstellung der Installation. Für Hinzufügen, Unload, Reload oder Löschen müssen die dafür vorgesehenen Wartungsbedingungen erfüllt sein: alle FC-Prozesse gestoppt, keine aktive Autorität, keine offene Übergabe und kein Update. Ein lediglich untätiger FC im Zustand IDLE ist weiterhin ein laufender Prozess.

| Exakte UI-Bezeichnung | Wirkung / Bedingung |
| --- | --- |
| **Update** in einer Modulzeile | Öffnet die individuelle Updateseite dieses Moduls. Führt noch kein Update aus. |
| **Protected** bei A/B | Die Basis-FCs A und B lassen sich hier nicht unloaden/löschen. Diese Kennzeichnung meint die Modulverwaltung, nicht automatisch Quellcode-Unveränderlichkeit jeder Flugfunktion. |
| **Unload** | Nimmt ein Zusatzmodul aus der aktiven Registry und Oberfläche heraus. Programmdateien, Einstellungen und Logs bleiben erhalten; Slot-ID bleibt reserviert. Bestätigung vorgesehen. |
| **Reload** | Registriert ein zuvor unloadetes Modul erneut mit seinen erhaltenen Daten. Startet dessen Prozess nicht automatisch durch diesen Callback. |
| **Delete…** | Entfernt ein bereits unloadetes Zusatzmodul dauerhaft einschließlich lokaler Einstellungen, Kalibrierung und Logs. Nur lokal, mit ausdrücklicher Bestätigung. |
| **Add navigation FC** | Bezieht das zur Supervisorversion gehörende Navigationspaket und fügt eine weitere unabhängige Navigation-FC-Instanz hinzu. |
| **Add module ZIP** | Installiert ein lokal gewähltes, geprüftes Modularchiv; der Dialog weist auf ausführbaren Python-Code hin. Nur lokal. |
| **SRS installieren** / **VSS installieren** | Bezieht das offizielle, als passend geprüfte Servicepaket. Nur lokal. Bereits registrierte oder unloadete Dienste werden nicht doppelt angelegt. |

Quellen: [S5: AFCAlphaSupervisor.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/AFCAlphaSupervisor.py)

## Logging

**Log destination (all modules)** richtet einen zusätzlichen zentralen Diagnose-Spiegel ein. Browse wählt den Zielordner, Apply speichert ihn, Local only schaltet den zusätzlichen Spiegel aus. Die lokalen Logs bleiben die Ausgangsbasis. Das Ziel ist nach Host und AFC-2.0 gegliedert; die Einstellung liegt in afc2-log-settings.json. Hintergrundkopien werden ungefähr alle zehn Sekunden versucht. Bei einem ausgefallenen Ziel wird das Problem gemeldet und der Spiegel gestoppt.

**Export Star Learning Data** und **Export Complete Learning Data** erzeugen lokale ZIP-Exporte der dafür katalogisierten Dateien. Sie sind keine Lösch- oder Trainingsfunktion und senden die Daten nicht automatisch an ChatGPT oder den Entwickler. Die nativen Exportknöpfe verwenden einen Speicherdialog, sind im Web nicht bedienbar und lehnen in diesem Pfad Summen über 512 MiB ab.

Quellen: [S5: AFCAlphaSupervisor.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/AFCAlphaSupervisor.py) · [S29: AFC2Logs.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/AFC2Logs.py)

## On-Screen Display

Das zusätzliche kompakte OSD zeigt vorhandene UI-Daten. Es ist von klassischem EDAP-Overlay und FSD-Aktivierungsring zu unterscheiden. Es fordert selbst keine neue Bildschirmaufnahme an. Die Freigabe berücksichtigt den Ausschluss des OSD aus den WGC-Aufnahmen; bei nicht bestätigtem Ausschluss bzw. Capture-Konflikten bleibt es verborgen.

| UI | Default | Wirkung |
| --- | --- | --- |
| **Enable extended OSD** | aus | Aktiviert das zusätzliche OSD unter den Darstellungs-/Capture-Voraussetzungen. |
| **Classic EDAP status (optional)** | aus | Nimmt den klassischen EDAP-Status in die zusätzliche Anzeige auf. |
| **Mission statistics and route progress** | an | Missions-/Routenblock zeigen. |
| **Rescue statistics** | an | Rettungsstatistikblock zeigen. |
| **Last 10 jumps** | an | Letzte zehn Sprünge anzeigen. |
| **Active rescue countdown / state** | an | Aktiven Rettungs-Countdown/-Zustand anzeigen. |
| **Show dark background** | an | Dunklen Hintergrund zeichnen. |
| **X offset (game client px)** | 50 | Horizontaler Versatz im Spielfenster, 0–8.000 px. |
| **Y offset (game client px)** | 90 | Vertikaler Versatz, 0–8.000 px. |
| **Font size (px)** | 12 | 9–24 px. |
| **Opacity (%)** | 85 | 20–100 %. |
| **Reload** | – | Gespeicherte Werte in die Formularfelder laden. |
| **Save OSD settings** | – | Schreibt `afc2-osd.json`; ein kompatibler aktiver FC liest diese reine Anzeigepräferenz. Kein allgemeiner FC-Stopp erforderlich. |

Quellen: [S30: AFC2OSD.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/AFC2OSD.py)

## Arrival Recovery

**Enable Arrival Recovery** und **Save Arrival Recovery settings** speichern afc2-arrival-recovery.json. Fehlt die Datei, ist die Funktion standardmäßig aktiviert; eine ungültige Datei gilt nicht als Freigabe. Dieser Speichern-Callback fordert keinen vollständigen FC-Stopp. Ein bereits wartender Pfad prüft die Aktivierung weiter.

Der Schalter betrifft das zusätzliche passive Nachwartefenster nach den vorgesehenen terminalen Ankunftsfehlern. Er startet keine optische Suche und aktiviert kein SRS. Die Dauer ist unter Developer Options einstellbar. Abschalten erhält den ursprünglichen terminalen Stopp.

Quellen: [S10: AFC2ArrivalRecovery.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/AFC2ArrivalRecovery.py)

## Web Interface

**Enable Web**, das Portfeld und **Apply Web** steuern den lokalen Supervisor-Webserver. Der Portbereich ist 1024–65535, Default 8765. Apply Web ist lokal bedienbar und startet den Server gegebenenfalls mit der neuen Einstellung neu. Die Werte liegen in afc2-web-settings.json. Die Implementierung ist für private/vertraute lokale Adresskontexte ausgelegt.

Die Browseroberfläche stellt dieselben vorhandenen Bedienelemente dar. Freigegebene Steuerungsbuttons können echte Aktionen auslösen. **Live images** ist ein separates Bildabonnement dieser Webansicht; ausgeschaltet werden damit weder die Flugerkennung noch sämtliche Diagnose-Sammlungen. **Interface scale** skaliert die Browserdarstellung, **Reset** setzt deren Skalierung zurück. Lokal vorbehaltene Aktionen bleiben entsprechend gekennzeichnet.

Quellen: [S31: AFC2Web.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/AFC2Web.py) · [S5: AFCAlphaSupervisor.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/AFCAlphaSupervisor.py)

## Updates

| UI | Wirkung / Voraussetzungen |
| --- | --- |
| **Check for Updates**, Schnellknopf **⟳** | Sucht nach einem passenden Angebot; lädt noch keine neue laufende Flugroutine. Ein Angebot benötigt Tag, Änderungstext, SHA256 und Commitangabe. |
| **Install Update**, Schnellknopf **↓** | Lädt/verifiziert das angebotene Gesamtupdate und startet nach Freigabe den Updater; AFC wird neu gestartet. Vor Installation müssen alle FCs und Dienste beendet und Wartungs-/Übergabevorgänge abgeschlossen sein. Ein bereits fertiger Download wird bei fehlender Freigabe behalten. |
| **Install local ZIP** | Öffnet lokal ein geprüftes AFC-Updatearchiv. Nur lokal bedienbar. Dieselben Installationssperren gelten. |
| **Vorversion** | Stellt den vorhandenen gesicherten Programmstand einschließlich Modulzuordnung wieder her und startet AFC neu. Nur lokal; benötigt vorhandene Rückwegsicherung. Kein universelles Zurücksetzen aller Nutzerdaten behaupten. |

Davon getrennt sind die individuellen Seiten **FC Updates / SRS · Updates / VSS · Updates**. Updates suchen prüft das Angebot, Update installieren aktualisiert das einzelne Modul, Local ZIP öffnet ein lokales Modularchiv und Vorige Modulversion wiederherstellen nutzt dessen vorhandene Rückwegsicherung. Grundsätzlich muss dafür das betroffene Modul gestoppt sein; offene Übergaben, Reservierungen oder unterbrochene Updates können zusätzlich sperren. Local ZIP ist lokal vorbehalten.

Quellen: [S5: AFCAlphaSupervisor.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/AFCAlphaSupervisor.py) · [S28: AFC2ConfigView.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/AFC2ConfigView.py) · [S32: EDAPUpdater.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/EDAPUpdater.py)

# 09  Developer Options: Sammlung und Eingriff unterscheiden

**Configuration → Developer Options → Developer Options…** öffnet ein zusätzliches, nicht modales Fenster. Close schließt dieses Fenster. Die FC-Tabs bieten ausgewählte fortgeschrittene Einstellungen; daneben stehen die hostweite Recovery-Policy und die Legacy-Kalibriertransfer-Freigabe.

Der Bereich enthält **21 tatsächliche Einstellungen**: zwölf FC-Schemafelder, sieben Zeitwerte und zwei weitere Checkboxen. Die zwölf FC-Felder sind Bestandteil des vollständigen 38er-Katalogs im nächsten Kapitel; sie werden dort mit Default, Bereich und genauer Wirkung erläutert.

| Gruppe | Sichtbare FC-Optionen | Einordnung |
| --- | --- | --- |
| Lighthouse | Enable Lighthouse; Save Lighthouse diagnostic images | Aktive optische Rettung und separat schaltbare Bildspeicherung. |
| Recovery & Failsafe | Enable recovery timeout; Auto Recovery after timeout; Auto Recovery attempts (0 = off) | Aktive Wiederherstellungsbedingungen und Versuchslimit. |
| Star Learning | Learn star brightness; Star reference capture | Passive Mess-/Referenzsammlungen für spätere Analyse. |
| Vision & Recognition | AHC reference collection; AHC limit (MiB) | Passive HUD-Referenzen mit Speichergrenze. |
| Training photos | Enable training photos; Maximum photos (0 = unlimited); Storage limit (0 = unlimited) | Passive zusätzliche WGC-Aufzeichnung mit zwei unabhängigen Grenzen. |

Reload und Save settings gelten für die angezeigte Gruppe. Neun dieser FC-Felder sind Idle-/Shared-fähig, drei Training-photo-Felder sind lokal und erfordern im zentralen Vertrag den gestoppten FC. Das Öffnen des Fensters schaltet die Funktionen nicht automatisch ein.

Einzelne interne Filter-IDs sind im Alpha-52-Schema noch nicht als Option definiert. Daraus entstehen keine zusätzlichen sichtbaren Funktionen. Live Debug/Test ist ein anderer Menüzweig; Diagnoseüberschriften allein sagen nichts darüber aus, ob dort vorhandene Testaktionen Eingaben auslösen können.

Quellen: [S28: AFC2ConfigView.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/AFC2ConfigView.py) · [S14: docs/AFC-settings-schema.json](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/docs/AFC-settings-schema.json)

## Legacy-Auflösungskalibrierung übertragen

**Enable legacy resolution calibration transfer** ist standardmäßig aus und speichert seine Präferenz in afc2-display-settings.json. Der Schalter gibt die sonst gesperrte Übertragung der alten Gruppe Resolution / template scales frei. Er überträgt selbst keine Werte, verändert keine Spielauflösung und startet keine Kalibrierung.

Der eigentliche Transfer benötigt weiterhin gestoppten Quell-/Ziel-FC, abgeschlossene Übergaben/Updates und passende Verträge. Die alte Auflösungsdatei wird als Kompatibilitätsbestand geführt.

## Recovery & Abort Handling: hostweite Grenzen

Diese Einstellungen liegen gemeinsam in afc2-recovery-policy.json. Sie gelten für die Installation und kompatible Module, unabhängig vom Shared-/Independent-Modus der FC-Optionen. **Save settings** ist gesperrt, solange ein Worker läuft oder eine Übergabe bzw. ein Update offen ist. **Reload** lädt die Datei. **Original defaults** füllt zunächst nur die Felder; gespeichert wird mit Save settings. Die Übernahme erfolgt gemäß Dialog beim nächsten Workerstart.

### Arrival Recovery wait (s) / `arrival_wait`

**Default:** 120 s · **Bereich:** 60–300 s

Zusätzliches passives Beobachtungsfenster nach dem terminalen Ankunfts-Timeout. Keine aktive Steuerung innerhalb der Wartefunktion.

### Arrival: previous controller stop (s) / `arrival_worker_wait`

**Default:** 3 s · **Bereich:** 3–30 s

So lange darf der Arrival-Pfad auf das Ende vorheriger Controllerthreads warten. Sind sie danach noch aktiv, Abbruch statt paralleler Fortsetzung.

### Watchdog: WGC unavailable (s) / `watchdog_capture_wait`

**Default:** 12 s · **Bereich:** 12–60 s

Tolerierte vorübergehende WGC-Nichtverfügbarkeit während laufender Watchdog-Beobachtung. Der Watchdog pausiert in diesem Zustand; nach Überschreitung Fehler. Kein Erlauben blinder Steuerung.

### Forced FSD: status unavailable (s) / `forced_status_wait`

**Default:** 20 s · **Bereich:** 20–120 s

Wartebudget auf fehlenden Status während erzwungener FSD-Ladung. Wird der Status nicht wieder verfügbar, beendet der Pfad diesen Vorgang mit Fehler.

### Auto Recovery: previous controller stop (s) / `auto_worker_wait`

**Default:** 8 s · **Bereich:** 8–30 s

Join-/Wartebudget je vorherigem untergeordneten Worker bei Wiederanlaufvorbereitung. Noch lebende Worker verhindern den gleichzeitigen Neustart.

### SRS: guard retry (s) / `srs_guard_retry`

**Default:** 0,6 s · **Bereich:** 0,6–5,0 s, 0,1-s-Schritte

Kurzer erneuter Status-/Kontextprüfungsversuch vor einer bewachten SRS-Aktion; nur ohne gehaltene Eingaben, mit eigener Autorität und unverändertem Kontext. Kann keinen gültigen Guard durch eine Wartezeit ersetzen.

### SRS: invalid observation (s) / `srs_invalid_wait`

**Default:** 2 s · **Bereich:** 2–15 s

SRS gibt bei ungültiger Beobachtung Eingaben frei, nimmt die Escape-Freigabe zurück und toleriert die Lücke bis zu diesem Budget; dann Fehler.

### Arrival Recovery: wait for temporarily missing/unreadable data instead of aborting / `retry_transient_arrival`

**Default:** aus · **Bereich:** an/aus

Nur im bereits bestehenden passiven Arrival-Warten: vorübergehend fehlende Identität/Systemdaten, fehlende Ankunftsadresse, unbekannter Treibstoff oder passende Lese-/JSON-Fehler dürfen erneut beobachtet werden. Bestätigte Gefahr, geändertes Schiff/Commander, Route, fremdes System oder Bedienerstopp bleiben Abbruchgründe. Kein Senden von Flugbefehlen bei fehlender Evidenz.

Quellen: [S33: AFC2RecoveryPolicy.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/AFC2RecoveryPolicy.py) · [S10: AFC2ArrivalRecovery.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/AFC2ArrivalRecovery.py) · [S7: EDAPEarlyFSD.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/EDAPEarlyFSD.py) · [S11: ED_AP.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/ED_AP.py) · [S28: AFC2ConfigView.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/AFC2ConfigView.py) · [S34: modules/star-recovery/StarRecoveryCore.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/modules/star-recovery/StarRecoveryCore.py)

Längere Wartebudgets ersetzen keine gültige Zustandsprüfung. Zugleich können andere Developer-Schalter den aktiven Rettungsumfang verändern, etwa Enable Lighthouse oder ein Auto-Recovery-Limit von null. Der gesamte Entwicklerbereich darf deshalb nicht als rein passive Diagnose bezeichnet werden.

# 10  Vollständiger AFC-Optionen-Katalog

Dieser Katalog umfasst **alle 38 Optionen des Alpha-52-Navigationsschemas**. Die englischen Beschriftungen entsprechen der Oberfläche; die Erläuterung beschreibt den tatsächlich geprüften Aufrufpfad.

**Defaults sind Build-Vorgaben, keine ausgelesenen Laptopwerte.** Bestehende individuelle Einstellungen können abweichen. Die Angaben zum Zeitpunkt beziehen sich auf die zentrale Configuration: **Idle** bedeutet Übernahme in einem geeigneten untätigen Zustand; gespeicherte Änderungen können zunächst ausstehen. **Offline** bedeutet, dass der ausgewählte FC-Prozess gestoppt sein muss und die Einstellung beim Start übernommen wird. Ein gestoppter Assist reicht dafür nicht.

27 Optionen sind als Idle-/Shared-fähig deklariert, elf als Offline/lokal. Shared gilt nur zwischen kompatiblen Navigations-FCs; Hybrid teilt die gewählten kompatiblen Gruppen. SRS-/VSS-Service-Schemas und persönliche Kalibrierungen gehören nicht pauschal dazu. Ältere lokale Diagnosebedienungen haben teilweise eigene Übernahmepfade; der zentrale Vertrag darf nicht auf jede interne Setterfunktion übertragen werden.

Quellen: [S14: docs/AFC-settings-schema.json](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/docs/AFC-settings-schema.json) · [S27: AFC2Config.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/AFC2Config.py) · [S28: AFC2ConfigView.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/AFC2ConfigView.py)

## Watchdog

### Enable Watchdog

**Default:** Ein · **Werte:** Ein / Aus · **Übernahme:** Idle · Shared-fähig

**Ort:** Configuration → Flight Computer → Watchdog

**ID:** `watchdog_enabled` · **Datei/Schlüssel:** `configs/afc_options.json` → `watchdog_enabled`

Aktiviert die zusätzliche Überwachung, wenn der Navigationsablauf nach der Sternpassage nicht zum nächsten Sprung kommt. Nach bestätigter Vorwärtsausrichtung bzw. einem geeigneten Start-/Stillstandspfad kann der Watchdog einmalig eine FSD-Ladung anfordern. Er prüft dabei weiterhin den Spielzustand und das ausgewählte Ziel.

Aktive Zuverlässigkeitsfunktion. Kein allgemeiner Hintergrund-Neustart und keine SRS-Sternrettung. Bei Ablauf kann die optische Freigabe umgangen werden; deshalb ist das mehr als eine reine Warnmeldung.

Quellen: [S7: EDAPEarlyFSD.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/EDAPEarlyFSD.py)

### Watchdog delay (seconds)

**Default:** 30 · **Werte:** 30–300 s; Schritt 15 · **Übernahme:** Idle · Shared-fähig

**Ort:** Configuration → Flight Computer → Watchdog

**ID:** `watchdog_seconds` · **Datei/Schlüssel:** `configs/afc_options.json` → `watchdog_seconds`

Wartezeit des bereits scharfgeschalteten Watchdogs bis zu seinem einmaligen FSD-Versuch. Der Zähler beginnt nicht pauschal beim Programmstart oder unmittelbar bei jeder Ankunft. Bestimmte Zustände pausieren oder verwerfen ihn; fehlende optische Einzelsamples verlängern einen laufenden Zähler nicht.

Von separaten Fortschritts-, Capture- und Recovery-Zeitgrenzen unterscheiden. Der Code rundet auf 15-Sekunden-Schritte und begrenzt auf 30–300 Sekunden.

Quellen: [S7: EDAPEarlyFSD.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/EDAPEarlyFSD.py) · [S9: EDAPAFC.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/EDAPAFC.py)

## Recovery & Failsafe

### Enable recovery timeout

**Default:** Aus · **Werte:** Ein / Aus · **Übernahme:** Idle · Shared-fähig

**Ort:** Configuration → Developer Options → FC → Recovery & Failsafe

**ID:** `recovery_timeout_enabled` · **Datei/Schlüssel:** `configs/afc_options.json` → `recovery_timeout_enabled`

Schaltet die optionale Zeitgrenze für die vom Watchdog erzwungene, noch nicht abgeschlossene FSD-Ladung ein. Ohne diesen Schalter gilt diese konkrete Zeitgrenze nicht. Andere Prüfungen auf Spielzustand, Datenaktualität oder fehlgeschlagene Übergänge bleiben bestehen.

Developer-Option. Schema-/Programmdefault ist AUS. Sobald Lighthouse die optische Rettung übernommen hat, ist dieser Timer ausgesetzt; er ist keine Gesamtlaufzeitgrenze für Lighthouse.

Quellen: [S7: EDAPEarlyFSD.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/EDAPEarlyFSD.py)

### Recovery timeout (seconds)

**Default:** 120 · **Werte:** 1–86400 s; Schritt 1 · **Übernahme:** Idle · Shared-fähig

**Ort:** Configuration → Flight Computer → Recovery & Failsafe

**ID:** `recovery_timeout_seconds` · **Datei/Schlüssel:** `configs/afc_options.json` → `recovery_timeout_seconds`

Legt die Dauer der optionalen Recovery-Zeitgrenze fest, gemessen ab Beginn des erzwungenen FSD-Ladeversuchs. Der Wert wirkt nur bei eingeschaltetem Enable recovery timeout und solange kein Sprung bestätigt bzw. Lighthouse aktiv ist.

Zentrale Schema-Grenze: 1–86.400 Sekunden. Die direkte ältere AFC-Setterfunktion prüft nur mindestens 1 Sekunde; für diese Dokumentation gilt der engere zentrale UI-Vertrag.

Quellen: [S7: EDAPEarlyFSD.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/EDAPEarlyFSD.py) · [S9: EDAPAFC.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/EDAPAFC.py)

### Auto Recovery after timeout

**Default:** Ein · **Werte:** Ein / Aus · **Übernahme:** Idle · Shared-fähig

**Ort:** Configuration → Developer Options → FC → Recovery & Failsafe

**ID:** `recovery_timeout_auto` · **Datei/Schlüssel:** `configs/afc_options.json` → `recovery_timeout_auto`

Erlaubt nach einem geeigneten abgelaufenen Recovery-Timer die Übergabe an Auto Recovery. Zuvor muss eine bestätigte FSD-Ladung kontrolliert beendet und der Leerlauf nachgewiesen werden. Ist die Option aus oder das Versuchslimit null, endet dieser Pfad mit einem Fehler statt mit einem automatischen Neustartversuch.

Developer-Option. Keine Erlaubnis, eine unbekannte FSD-Ladung blind umzuschalten. Wirkt nur zusammen mit aktiviertem Recovery-Timer und einem positiven Auto-Recovery-Limit.

Quellen: [S7: EDAPEarlyFSD.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/EDAPEarlyFSD.py)

### Warning / compass realignment

**Default:** Ein · **Werte:** Ein / Aus · **Übernahme:** Idle · Shared-fähig

**Ort:** Configuration → Flight Computer → Recovery & Failsafe

**ID:** `warning_rescue` · **Datei/Schlüssel:** `configs/afc_options.json` → `warning_rescue`

Erlaubt die Ausrichtungsrettung anhand bestätigtem Warndreieck oder geeigneten Kompasssignalen während einer übernommenen FSD-Ladung. Dazu gehören die begrenzten Nachkorrekturen und die Freigabe weiterführender optischer Such-/Lighthouse-Pfade.

Aktive Steuerwirkung. Der Schalter betrifft beide Rettungssignale; er steuert nicht nur die Anzeige eines Warnsymbols. AUS blockiert auch die entsprechende Lighthouse-Freigabe, selbst wenn Enable Lighthouse an ist.

Quellen: [S7: EDAPEarlyFSD.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/EDAPEarlyFSD.py)

### Enable SRS

**Default:** Aus · **Werte:** Ein / Aus · **Übernahme:** Idle · Shared-fähig

**Ort:** FC → Sub Mode

**ID:** `star_emergency` · **Datei/Schlüssel:** `configs/afc_options.json` → `star_emergency`

Speichert, ob ein bestätigter Sternnotfall an das integrierte, separat verwaltete SRS-Modul delegiert werden darf, sobald es verfügbar und bereit ist. Die Anfrage wird erst am Fehlerende des normalen Flugablaufs erzeugt; laufende Nebenworker müssen beendet sein, bevor eine Steuerübergabe möglich ist.

EXPERIMENTELL. Für die Erstvorstellung AUS. Der historische Schlüssel star_emergency ist weiterhin vorhanden, aber dieser Schalter startet keine alte interne Sternfluchtroutine. Installiert, Prozess läuft, bereit, aktiviert und tatsächliche Steuerung sind verschiedene Zustände. Erfolgreicher Nutzertest bisher nur mit der Caspian Explorer berichtet.

Quellen: [S13: AFC2SRS.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/AFC2SRS.py) · [S26: AFC2SubMode.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/AFC2SubMode.py)

### Auto Recovery attempts (0 = off)

**Default:** 3 · **Werte:** 0–10; Schritt 1 · **Übernahme:** Idle · Shared-fähig

**Ort:** Configuration → Developer Options → FC → Recovery & Failsafe

**ID:** `auto_recovery_limit` · **Datei/Schlüssel:** `configs/afc_options.json` → `auto_recovery_limit`

Begrenzt automatische Wiederanlaufversuche nach dafür vorgesehenen Capture-Ausfällen oder einem berechtigten Recovery-Timeout. Null schaltet diese automatischen Versuche aus. Im Failsafe-Flug werden vorübergehend feste Schiffssteuerwerte verwendet; nach bestätigter Ankunft wird der Normalzustand wiederhergestellt.

Developer-Option. Kein unbegrenztes Wiederholen beliebiger Fehler. Gelernte Kurven werden in diesem Pfad nicht überschrieben; die vorherige Konfiguration bleibt erhalten. Auto Recovery ist unabhängig vom experimentellen SRS.

Quellen: [S9: EDAPAFC.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/EDAPAFC.py) · [S11: ED_AP.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/ED_AP.py)

## FSD & Navigation

### VSS – Automatische Systemerkundung

**Default:** Aus · **Werte:** Ein / Aus · **Übernahme:** Idle · Shared-fähig

**Ort:** FC → Sub Mode

**ID:** `vss_enabled` · **Datei/Schlüssel:** `configs/afc_options.json` → `vss_enabled`

Vorbereiteter Anschluss für das Forschungsprojekt zur automatischen Systemerkundung. Der Schalter speichert die Präferenz für eine mögliche spätere Übergabe an ein geeignetes bereites Modul; er installiert das Modul nicht und erteilt allein keine Steuerungsfreigabe.

FORSCHUNG / PLATZHALTER. Noch nicht für die Weitergabe freigegeben und nicht Teil des Vorführumfangs. Offene Arbeiten betreffen zuverlässige Wahrnehmung, das Wiederfinden von Quellen und eine zielgerichtete vollständige Untersuchung. Interne Forschungsansätze werden hier nicht vorgestellt. Im Basisbetrieb bleibt die Option AUS.

Quellen: [S12: AFC2SurveyFlight.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/AFC2SurveyFlight.py) · [S26: AFC2SubMode.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/AFC2SubMode.py)

### Smooth steering

**Default:** Aus · **Werte:** Ein / Aus · **Übernahme:** Idle · Shared-fähig

**Ort:** Configuration → Flight Computer → FSD & Navigation

**ID:** `smooth` · **Datei/Schlüssel:** `configs/afc_options.json` → `smooth`

Verwendet für die effektive Steuerkurve eine geglättete Fassung der bestehenden Drehgeschwindigkeitskurve. Bestätigte Lernwerte erhalten dabei höhere Gewichte. Die gespeicherte Rohkurve wird durch diesen Berechnungsschritt nicht ersetzt.

Beeinflusst die berechneten Steuerimpulse. Im Failsafe-Modus und bei deaktiviertem AFC wird die Glättung umgangen.

Quellen: [S9: EDAPAFC.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/EDAPAFC.py)

### Early FSD

**Default:** Ein · **Werte:** Ein / Aus · **Übernahme:** Idle · Shared-fähig

**Ort:** Configuration → Flight Computer → FSD & Navigation

**ID:** `early_fsd` · **Datei/Schlüssel:** `configs/afc_options.json` → `early_fsd`

Erlaubt die FSD-Ladeanforderung bereits innerhalb des geprüften Aktivierungswinkels, während die Feinausrichtung weiterlaufen kann. Voraussetzung sind unter anderem bestätigte Sternpassage, gültiger Kurs, geeigneter Spielzustand und ein erfülltes Tank-/Scoop-Gate.

AUS deaktiviert den vorgezogenen Ladepfad, nicht den gesamten normalen FSD Route Assist und nicht automatisch den Watchdog. Eine Helligkeitswarnung allein verhindert in diesem Pfad die Ladung nicht.

Quellen: [S7: EDAPEarlyFSD.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/EDAPEarlyFSD.py)

### Activation radius (degrees)

**Default:** 10 · **Werte:** 1–10 deg; Schritt 0,5 · **Übernahme:** Idle · Shared-fähig

**Ort:** Configuration → Flight Computer → FSD & Navigation

**ID:** `activation_angle` · **Datei/Schlüssel:** `configs/afc_options.json` → `activation_angle`

Winkeltoleranz um das erkannte Routenziel für Early FSD; innerhalb dieses Radius kann bei erfüllten übrigen Prüfungen die Ladung beginnen. Derselbe Winkel bestimmt die geometrische Größe des eingeblendeten Aktivierungsrings.

Eine Winkelgrenze, kein Pixelradius und kein allgemeiner Sicherheitsabstand zum Stern. Größer bedeutet eine frühere Freigabe bei stärkerer Restabweichung; die anderen Prüfungen bleiben nötig.

Quellen: [S7: EDAPEarlyFSD.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/EDAPEarlyFSD.py)

### Show activation ring

**Default:** Ein · **Werte:** Ein / Aus · **Übernahme:** Idle · Shared-fähig

**Ort:** Configuration → Flight Computer → FSD & Navigation

**ID:** `fsd_overlay` · **Datei/Schlüssel:** `configs/afc_options.json` → `fsd_overlay`

Zeigt den farbigen Aktivierungsring im Flug-Overlay, sofern FSD Route Assist und AFC aktiv sind und eine aktuelle, glaubwürdige Zielgeometrie vorliegt.

Anzeigeoption. Das Ausblenden des Rings schaltet Early FSD oder die zugrunde liegende Erkennung nicht aus.

Quellen: [S7: EDAPEarlyFSD.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/EDAPEarlyFSD.py)

## Lighthouse

### Enable Lighthouse

**Default:** Ein · **Werte:** Ein / Aus · **Übernahme:** Idle · Shared-fähig

**Ort:** Configuration → Developer Options → FC → Lighthouse

**ID:** `lighthouse_enabled` · **Datei/Schlüssel:** `configs/afc_options.json` → `lighthouse_enabled`

Erlaubt Lighthouse als letzte optische Rettungsschicht, wenn die normale Ausrichtung und der bestätigte Watchdog-Ladeversuch den Sprung nicht zum Abschluss bringen. Lighthouse übernimmt exklusiv im bestehenden Routenworker; es ersetzt dort den vorherigen optischen Suchpfad.

Developer-Option, Default EIN. AUS entfernt diese Rettungsschicht. Voraussetzung ist auch Warning / compass realignment. Lighthouse ist aktive optische Navigation, nicht die experimentelle separate SRS-Sternrettung; es verwendet weiterhin Spielzustands- und Eingabefreigaben.

Quellen: [S7: EDAPEarlyFSD.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/EDAPEarlyFSD.py)

### Save Lighthouse diagnostic images

**Default:** Ein · **Werte:** Ein / Aus · **Übernahme:** Idle · Shared-fähig

**Ort:** Configuration → Developer Options → FC → Lighthouse

**ID:** `lighthouse_images` · **Datei/Schlüssel:** `configs/afc_options.json` → `lighthouse_images`

Speichert während einer Lighthouse-Rettung Diagnosebilder des Originals, des erkannten Kandidaten und des aktiven Filters. Der Bildschreiber wird erst bei tatsächlichem Bedarf erzeugt.

Developer-/Diagnoseoption. Die Bilddateien dienen der nachträglichen Fehleranalyse. Das Abschalten dieses Speicherns schaltet die Lighthouse-Rettung nicht ab. Schema-/Programmdefault ist EIN; ein ausdrücklich gespeicherter Nutzerwert bleibt erhalten.

Quellen: [S8: EDAPLighthouseSearch.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/EDAPLighthouseSearch.py)

### Warning search radius (%)

**Default:** 14 · **Werte:** 6–24 %; Schritt 1 · **Übernahme:** Idle · Shared-fähig

**Ort:** Configuration → Flight Computer → Lighthouse

**ID:** `warning_radius` · **Datei/Schlüssel:** `configs/afc_options.json` → `warning_radius`

Vergrößert oder verkleinert den Suchausschnitt für das Warn-Dreieck um die normierte Bildschirmposition x=0,50 / y=0,355. Eine kürzlich gefundene Position wird zunächst in einem kleineren Bereich gesucht; bei Bedarf folgt der gesamte konfigurierte Ausschnitt.

Trotz Kategorie Lighthouse ist dies der prozentuale Suchradius der Warnsymbolerkennung. Er verändert nicht das optische Kamerasichtfeld (FOV) oder den Early-FSD-Aktivierungswinkel.

Quellen: [S7: EDAPEarlyFSD.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/EDAPEarlyFSD.py)

## Vision & Recognition

### Pixel brightness threshold

**Default:** 125 · **Werte:** 0–255; Schritt 1 · **Übernahme:** Idle · Shared-fähig

**Ort:** Configuration → Flight Computer → Vision & Recognition

**ID:** `star_threshold` · **Datei/Schlüssel:** `configs/afc_options.json` → `star_threshold`

Manueller Grauwertgrenzwert, oberhalb dessen Bildpixel für die AFC-Helligkeitsmessung als hell gezählt werden. Ein höherer Wert zählt weniger Pixel als hell. Wirksam ist er, wenn Use default star thresholds ausgeschaltet ist.

Das Ändern dieses Werts schaltet die Verwendung des EDAP-Standardgrenzwerts automatisch aus, sofern nicht gleichzeitig ausdrücklich ein anderer Wert für den Standard-Schalter gesetzt wird. Keine Sternklassifikation und keine selbstlernende FSD-Freigabe.

Quellen: [S7: EDAPEarlyFSD.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/EDAPEarlyFSD.py) · [S9: EDAPAFC.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/EDAPAFC.py) · [S27: AFC2Config.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/AFC2Config.py)

### Bright area warning (%)

**Default:** 5 · **Werte:** 1–100 %; Schritt 0,1 · **Übernahme:** Idle · Shared-fähig

**Ort:** Configuration → Flight Computer → Vision & Recognition

**ID:** `star_area` · **Datei/Schlüssel:** `configs/afc_options.json` → `star_area`

Grenze für den Anteil heller Pixel im ausgewerteten Sternbereich. Early FSD protokolliert eine Überschreitung lediglich als Warnung. In optischen Rettungs-/Suchpfaden wird dieselbe Grenze zusätzlich für die Beurteilung einer ausreichend freien Richtung bzw. die Vortriebsfreigabe verwendet.

Doppelte Bedeutung ausdrücklich unterscheiden: beim normalen Early-FSD-Start beratender Messwert, bei optischer Recovery Teil der Bewegungsfreigabe. Die Prozentzahl ist ein Bildflächenanteil, kein astronomischer Sterndurchmesser.

Quellen: [S7: EDAPEarlyFSD.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/EDAPEarlyFSD.py) · [S8: EDAPLighthouseSearch.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/EDAPLighthouseSearch.py)

### Use default star thresholds

**Default:** Ein · **Werte:** Ein / Aus · **Übernahme:** Idle · Shared-fähig

**Ort:** Configuration → Flight Computer → Vision & Recognition

**ID:** `star_default_threshold` · **Datei/Schlüssel:** `configs/afc_options.json` → `star_default_threshold`

Verwendet den aktuell im EDAP-Sternbereich gesetzten Helligkeitsgrenzwert statt des manuellen AFC-Werts. Der bestehende Flugcode setzt für nicht tankbare Sterne bzw. ohne Fuel Scoop 25, ansonsten den konfigurierten SunBrightThreshold (im Failsafe 125).

Die häufig gezeigte Kurzangabe 125 / 25 beschreibt die üblichen Standardwerte. Der normale helle Grenzwert kann durch die ursprüngliche SunBrightThreshold-Konfiguration abweichen; daher nicht pauschal als unveränderlich 125 dokumentieren.

Quellen: [S7: EDAPEarlyFSD.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/EDAPEarlyFSD.py) · [S11: ED_AP.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/ED_AP.py)

### Adaptive Vision

**Default:** Aus · **Werte:** Ein / Aus · **Übernahme:** Idle · Shared-fähig

**Ort:** Configuration → Flight Computer → Vision & Recognition

**ID:** `adaptive_vision` · **Datei/Schlüssel:** `configs/afc_options.json` → `adaptive_vision`

Aktiviert begrenzte Anpassungen der Vertrauensschwellen für Steuerentscheidungen aus Kompass- und Zielerkennung. Unabhängig bestätigte stabile oder passende Bewegungsbeobachtungen können die Schwellen innerhalb fester Untergrenzen verändern; dies kann zusätzliche Steuerkorrekturen zulassen.

EXPERIMENTELLE Steuerfunktion, Default AUS. Keine bloße Bildsammlung. Sie verändert weder die ursprünglichen Winkelwerte noch direkt die FSD-Zonen-/Freigabeklassifikation; bei Failsafe wird sie deaktiviert.

Quellen: [S20: EDAPAdaptiveVision.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/EDAPAdaptiveVision.py)

### AHC reference collection

**Default:** Ein · **Werte:** Ein / Aus · **Übernahme:** Idle · Shared-fähig

**Ort:** Configuration → Developer Options → FC → Vision & Recognition

**ID:** `ahc_collect` · **Datei/Schlüssel:** `configs/afc_options.json` → `ahc_collect`

Sammelt passive HUD-Referenzen aus bereits für die Erkennung verwendeten Kompass-/Zielbildern einschließlich Erkennungsboxen, Bildschirmgeometrie, Schiff, FOV, Flugphase und Zeit. Die Ablage läuft begrenzt über eine Hintergrund-Warteschlange.

Developer-/Diagnoseoption. Kein erneutes Modelltraining, keine Kalibrierungsübernahme und keine eigenen Flugbefehle. Kandidaten werden ausdrücklich als unverified gespeichert. Die Sammlung ist unabhängig davon, ob die native Vorschau sichtbar ist.

Quellen: [S21: EDAPLiveVision.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/EDAPLiveVision.py) · [S15: EDAPAHC.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/EDAPAHC.py)

### AHC limit (MiB)

**Default:** 128 · **Werte:** 32 / 64 / 128 / 256 MiB · **Übernahme:** Idle · Shared-fähig

**Ort:** Configuration → Developer Options → FC → Vision & Recognition

**ID:** `ahc_limit_mb` · **Datei/Schlüssel:** `configs/afc_options.json` → `ahc_limit_mb`

Obergrenze für das gesamte AHC-Archiv aus PNGs und JSON-Metadaten. Vor dem Schreiben prüft der Sammler, ob das nächste Paar noch in das Budget passt; andernfalls sammelt er nicht weiter.

Developer-/Diagnoseoption. Einheit MiB (1.048.576 Bytes), trotz historischem Schlüssel *_mb. Das Erreichen oder Herabsetzen des Limits löscht bestehende AHC-Bilder nicht. Zusätzlich gelten begrenzte Stichproben je Bild-/Schiff-/Positionsgruppe.

Quellen: [S15: EDAPAHC.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/EDAPAHC.py)

### Enable preview

**Default:** Ein · **Werte:** Ein / Aus · **Übernahme:** Idle · Shared-fähig

**Ort:** Configuration → Flight Computer → Vision & Recognition

**ID:** `preview_enabled` · **Datei/Schlüssel:** `configs/afc_options.json` → `preview_enabled`

Schaltet die native AFC-Erkennungsvorschau ein oder aus. Bei AUS werden die Vorschaukacheln ausgeblendet bzw. geleert; die eigentliche Flugerkennung läuft weiter.

Anzeige-/Lastoption. AHC-Sammlung und die separat freigegebenen Web-Livebilder haben eigene Schalter und können weiterhin aktiv sein. Nicht mit Capture method oder vollständigem Abschalten der Bilderfassung verwechseln.

Quellen: [S21: EDAPLiveVision.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/EDAPLiveVision.py)

### Preview size (%)

**Default:** 50 · **Werte:** 25 / 50 / 75 / 100 % · **Übernahme:** Idle · Shared-fähig

**Ort:** Configuration → Flight Computer → Vision & Recognition

**ID:** `preview_percent` · **Datei/Schlüssel:** `configs/afc_options.json` → `preview_percent`

Begrenzt die Darstellungsgröße der nativen Vorschau auf den gewählten Anteil der Eingabebildgröße. Zusätzlich wird das Bild an die verfügbare Vorschaukachel angepasst.

Anzeigeoption. Die Skalierung erfolgt erst beim Rendern der Vorschau; sie ändert nicht die Erkennungskoordinaten, Bildschirmkalibrierung oder Größe der Modell-Eingaberegion.

Quellen: [S21: EDAPLiveVision.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/EDAPLiveVision.py)

### Preview FPS

**Default:** 2,5 · **Werte:** 1 / 2,5 / 5 Hz · **Übernahme:** Idle · Shared-fähig

**Ort:** Configuration → Flight Computer → Vision & Recognition

**ID:** `preview_fps` · **Datei/Schlüssel:** `configs/afc_options.json` → `preview_fps`

Gewünschte obere Aktualisierungsrate der Erkennungsvorschau. Standard verwendet diesen Wert; Manual und Adaptive können ihn über ihr zusätzliches Vorschau-Budget weiter reduzieren. Failsafe begrenzt die Vorschau auf 1 Hz.

Keine zugesicherte erreichte FPS und keine Capture-Bildrate. Vorschauen verwenden vorhandene Erkennungsergebnisse. Web-Livebilder besitzen außerdem eine eigene Freigabe.

Quellen: [S35: EDAPPerformance.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/EDAPPerformance.py) · [S21: EDAPLiveVision.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/EDAPLiveVision.py)

## Star Learning

### Learn star brightness

**Default:** Ein · **Werte:** Ein / Aus · **Übernahme:** Idle · Shared-fähig

**Ort:** Configuration → Developer Options → FC → Star Learning

**ID:** `star_learning` · **Datei/Schlüssel:** `configs/afc_options.json` → `star_learning`

Schreibt kompakte Helligkeitshistogramme mit Sternklasse, System, Winkel, Kraftstoffstand und damaliger Entscheidung in afc_star_samples.jsonl. Die Aufzeichnung ist auf höchstens einen Eintrag je zwei Sekunden begrenzt; im Failsafe wird sie übersprungen.

Developer-/Beobachtungsoption. Das Wort Learn bezeichnet hier Datensammlung für spätere Analyse. Es gibt in diesem Pfad keine automatische Anpassung der Helligkeits- oder FSD-Schwellen. Kein Bildarchiv-Schalter.

Quellen: [S7: EDAPEarlyFSD.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/EDAPEarlyFSD.py)

### Star reference capture

**Default:** Aus · **Werte:** Ein / Aus · **Übernahme:** Idle · Shared-fähig

**Ort:** Configuration → Developer Options → FC → Star Learning

**ID:** `star_reference` · **Datei/Schlüssel:** `configs/afc_options.json` → `star_reference`

Übernimmt geeignete vorhandene WGC-Bilder kurz nach bestätigter Ankunft. Merkmale wie Helligkeit und zusammenhängende helle Flächen werden während des nächsten bestätigten Hyperraums ausgewertet und mit Stern-/Scanmetadaten abgelegt.

Developer-/Beobachtungsoption, Default AUS. Keine Flugbefehle und keine gelernten FSD-Grenzwerte. Es bleiben höchstens 2.000 Messzeilen und 128 Referenz-JPGs; ältere Referenzbilder werden rotiert. Das unterscheidet diese Sammlung von AHC und Departure Photos.

Quellen: [S16: EDAPStarReference.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/EDAPStarReference.py) · [S36: EDAPLearningTab.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/EDAPLearningTab.py)

## Performance

### Performance mode

**Default:** Adaptive · **Werte:** Standard / Manual / Adaptive · **Übernahme:** Offline · FC-lokal

**Ort:** Configuration → Flight Computer → Performance

**ID:** `performance_mode` · **Datei/Schlüssel:** `configs/afc_performance.json` → `mode`

Standard lässt gewöhnliche Erkennungsaufrufe ohne zusätzliche Hz-Grenze laufen. Manual verwendet die manuellen Erkennungs-/Vorschaugrenzen. Adaptive beginnt konservativ und passt optionale Vorschauarbeit sowie die gewöhnliche Erkennungsrate begrenzt an gemessene CPU-Last und GUI-Verzögerungen an.

Laststeuerung, kein zusätzlicher Flugmodus. Kritische FSD-/Recovery-Prüfungen werden durch die gewöhnliche Ratenbegrenzung nicht verzögert. Adaptive kann bei Ausrichtungsfehlern vorübergehend auf Standard fallen. Hardwareabhängige Werte bleiben lokal.

Quellen: [S35: EDAPPerformance.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/EDAPPerformance.py)

### Recognition cap

**Default:** 5 · **Werte:** 2–10 Hz; Schritt 0,5 · **Übernahme:** Offline · FC-lokal

**Ort:** Configuration → Flight Computer → Performance

**ID:** `manual_hz` · **Datei/Schlüssel:** `configs/afc_performance.json` → `manual_hz`

Maximale Aufrufrate gewöhnlicher gepaarter Kompass-/Zielerkennung im Modus Manual. Zwischen zwei nichtkritischen Aufrufen kann dazu eine kurze Wartezeit eingefügt werden.

Kein Mindestdurchsatz und keine Capture-FPS. Kritische Prüfungen umgehen diese Wartebegrenzung; Standard verwendet keine zusätzliche Paar-Hz-Grenze, Adaptive verwendet sein eigenes Budget.

Quellen: [S35: EDAPPerformance.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/EDAPPerformance.py)

### Preview cap

**Default:** 2,5 · **Werte:** 1–5 Hz; Schritt 0,5 · **Übernahme:** Offline · FC-lokal

**Ort:** Configuration → Flight Computer → Performance

**ID:** `manual_preview` · **Datei/Schlüssel:** `configs/afc_performance.json` → `manual_preview`

Zusätzliche obere Vorschaugrenze für den Modus Manual. Effektiv gilt der kleinere Wert aus Preview FPS und dieser Manual-Grenze.

Betrifft die Darstellung, nicht die eigentliche FSD-Sicherheitsprüfung. Nur für Manual relevant; Adaptive hat ein eigenes dynamisches Vorschau-Budget.

Quellen: [S35: EDAPPerformance.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/EDAPPerformance.py)

### Skip unused OCR

**Default:** Ein · **Werte:** Ein / Aus · **Übernahme:** Offline · FC-lokal

**Ort:** Configuration → Flight Computer → Performance

**ID:** `manual_skip_ocr` · **Datei/Schlüssel:** `configs/afc_performance.json` → `manual_skip_ocr`

Unterdrückt im Modus Manual während FSD Route Assist den dort ungenutzten Radar-/SC-Disengage-OCR-Aufruf. Adaptive und Failsafe überspringen diesen Aufruf ohnehin.

Kein globales Abschalten von OCR. Die getrennte SCO-Status-/Hitze-/Treibstoffüberwachung und SC Assist bleiben laut Code von diesem konkreten Überspringen unberührt.

Quellen: [S35: EDAPPerformance.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/EDAPPerformance.py) · [S21: EDAPLiveVision.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/EDAPLiveVision.py)

### Automatic Standard fallback

**Default:** Ein · **Werte:** Ein / Aus · **Übernahme:** Offline · FC-lokal

**Ort:** Configuration → Flight Computer → Performance

**ID:** `fallback_enabled` · **Datei/Schlüssel:** `configs/afc_performance.json` → `fallback_enabled`

Erlaubt Adaptive Performance, nach der konfigurierten Anzahl fehlgeschlagener Ausrichtungen auf Standard zurückzufallen. Beim zweiten solchen Rückfall wird die automatische Rückkehr gesperrt, bis der Zustand ausdrücklich zurückgesetzt wird.

Betrifft den Performance-Modus, nicht SRS, Watchdog oder einen automatischen Wechsel des Capture-Backends. Ein Moduswechsel bzw. Resume Adaptive / clear fallback setzt den Rückfallzustand zurück.

Quellen: [S35: EDAPPerformance.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/EDAPPerformance.py) · [S21: EDAPLiveVision.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/EDAPLiveVision.py)

### Failed alignments

**Default:** 2 · **Werte:** 1–5; Schritt 1 · **Übernahme:** Offline · FC-lokal

**Ort:** Configuration → Flight Computer → Performance

**ID:** `fallback_failures` · **Datei/Schlüssel:** `configs/afc_performance.json` → `fallback_failures`

Anzahl gemeldeter fehlgeschlagener Ausrichtungen, nach der Adaptive bei aktivierter Rückfallfunktion zu Standard wechselt. Eine bestätigte Ankunft setzt den Fehlerzähler zurück.

Nur zusammen mit Performance mode = Adaptive und Automatic Standard fallback relevant. Zählt Ausrichtungsfehler, nicht verlorene Frames oder beliebige Log-Fehler.

Quellen: [S35: EDAPPerformance.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/EDAPPerformance.py)

### Stable jumps

**Default:** 3 · **Werte:** 1–10; Schritt 1 · **Übernahme:** Offline · FC-lokal

**Ort:** Configuration → Flight Computer → Performance

**ID:** `fallback_jumps` · **Datei/Schlüssel:** `configs/afc_performance.json` → `fallback_jumps`

Anzahl aufeinanderfolgender bestätigter stabiler Sprünge, die nach einem noch nicht gesperrten Performance-Rückfall die Rückkehr zu Adaptive erlauben. Stabil bedeutet hier ohne gemeldeten Ausrichtungsfehler, Watchdog-Einsatz oder aktiven Failsafe.

Ein zweiter Rückfall verriegelt die automatische Rückkehr; dann bewirkt auch das Erreichen dieser Zahl keinen selbsttätigen Wechsel. Kein allgemeiner Nachweis der Flugzuverlässigkeit.

Quellen: [S35: EDAPPerformance.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/EDAPPerformance.py)

## Capture

### Capture method

**Default:** WGC · **Werte:** MSS / WGC · **Übernahme:** Offline · FC-lokal

**Ort:** Configuration → Flight Computer → Capture

**ID:** `capture_method` · **Datei/Schlüssel:** `configs/afc_capture.json` → `method`

Wählt die Quelle der Bildschirmdaten: MSS erfasst den Monitorbereich, WGC das kalibrierte Elite-Dangerous-Fenster. WGC prüft unter anderem Sichtbarkeit, Fenstergeometrie und Aktualität der gelieferten Frames.

Schema- und aktueller Programmdefault: WGC. Die Wahl ist rechner-/FC-spezifisch. Reine Vorschauoptionen ersetzen diese Quelle nicht. Ein nicht verfügbares WGC wird als Fehler geführt; keine Zusage eines stillen allgemeinen Backend-Wechsels.

Quellen: [S37: EDAPCapture.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/EDAPCapture.py)

## Training photos

### Enable training photos

**Default:** Aus · **Werte:** Ein / Aus · **Übernahme:** Offline · FC-lokal

**Ort:** Configuration → Developer Options → FC → Training photos

**ID:** `photo_enabled` · **Datei/Schlüssel:** `configs/afc_departure_photos.json` → `enabled`

Speichert passive Trainingsfotos samt Metadaten während geeigneter FSD-Abflug-/Ladephasen aus bereits vorhandenen frischen WGC-Frames. Es werden anfangs höchstens alle zwei Sekunden, später alle zehn Sekunden und maximal 60 Bilder je Ladephase angeboten.

Developer-/Datensammlungsoption, Default AUS. Nur WGC; benötigt FSD Route Assist und passende Spielsituation. Keine automatische Schulung der Erkennung und keine Änderung der Flugsteuerung durch das Speichern.

Quellen: [S17: EDAPDeparturePhotos.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/EDAPDeparturePhotos.py)

### Maximum photos (0 = unlimited)

**Default:** 0 · **Werte:** 0–1000000000; Schritt 1 · **Übernahme:** Offline · FC-lokal

**Ort:** Configuration → Developer Options → FC → Training photos

**ID:** `photo_limit_images` · **Datei/Schlüssel:** `configs/afc_departure_photos.json` → `limit_images`

Begrenzt die insgesamt gespeicherte Anzahl von Departure-Trainingsbildern. Bei Erreichen der Grenze stoppt die weitere Sammlung; null bedeutet keine globale Anzahlgrenze.

Developer-/Datensammlungsoption. Bereits vorhandene Originale bleiben erhalten. Auch bei null gelten weiterhin die zeitlichen und die 60-Bilder-je-Ladephase-Grenzen.

Quellen: [S17: EDAPDeparturePhotos.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/EDAPDeparturePhotos.py)

### Storage limit (0 = unlimited)

**Default:** 0 · **Werte:** 0–1000000000 MiB; Schritt 1 · **Übernahme:** Offline · FC-lokal

**Ort:** Configuration → Developer Options → FC → Training photos

**ID:** `photo_limit_mib` · **Datei/Schlüssel:** `configs/afc_departure_photos.json` → `limit_bytes`

Begrenzt den Speicherbedarf der Departure-Trainingsfotos einschließlich PNG-/JSON-Dateien. Die UI-Eingabe in MiB wird für die Datei afc_departure_photos.json in Bytes umgerechnet; dort heißt der Schlüssel limit_bytes.

Developer-/Datensammlungsoption. Null bedeutet keine globale Speichergrenze. Das Limit stoppt neue Aufnahmen, es löscht weder ältere Bilder noch Metadaten.

Quellen: [S17: EDAPDeparturePhotos.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/EDAPDeparturePhotos.py)

# 11  Die klassischen FC-Seiten und ihre Optionen

Die ursprünglichen Main-/Live-Settings-Bedienungen bleiben Teil der Anwendung. Die folgenden 52 kompakten Zuordnungen beschreiben Kopfzeile, Flug-/Schiffsbedienung und die relevanten klassischen Einstellungen. Sie gehören nicht zum 38er-AFC-Schema; dessen Idle-/Offline-/Shared-Vertrag gilt hier nicht pauschal.

Die genaue Herkunft eines heute vorhandenen einzelnen Feldes ist in gemeinsam weiterbearbeiteten Dateien nicht allein am Namen erkennbar. Dieses Kapitel beschreibt seine aktuelle Wirkung; die Herkunftsmatrix in Kapitel 1 ordnet die Funktionsbereiche ein.

## Gemeinsame FC-Kopfzeile

| Bedienelement | Wirkung und Einordnung |
| --- | --- |
| **Load All Settings** | Lädt in dieser Implementierung die gespeicherten Schiffskonfigurationen neu. Der breite Buttonname ist weiter gefasst als sein aktueller Handler: load_settings ruft ausschließlich load_ship_configs auf. |
| **Save All Settings** | Übernimmt die Formularwerte und speichert AP-Konfiguration, Schiffskurven und OCR-/Regionskalibrierung. |
| **Online HELP** | Öffnet abhängig vom gewählten klassischen Reiter dessen externe Hilfeseite. Die verlinkte Hilfe stammt aus dem ursprünglichen EDAPGui-Projekt und muss nicht alle AFC-Ergänzungen erklären. |

Quellen: [S38: EDAPGui.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/EDAPGui.py)

## Main · MODE

| Bedienelement | Wirkung und Einordnung |
| --- | --- |
| **FSD Route Assist** | Startet oder stoppt den FSD-Routenflug über die im Spiel gesetzten Sprungziele einschließlich der bestehenden Ankunfts-/Tank-/Sternvermeidungsabläufe. |
| **Supercruise Assist** | Startet oder stoppt die vorhandene Zielverfolgung im Supercruise; der Stationspfad kann bis zum Andocken führen. Eine eigene Assistenzfunktion; der Nachweis langer FSD-Flüge bestätigt nicht automatisch jede Stations-/Autodock-Situation. |
| **Waypoint Assist** | Startet oder stoppt den vorhandenen Wegpunktmodus für benannte Systeme und geplottete Routen aus der Wegpunktkonfiguration. |
| **Robigo Assist** | Startet oder stoppt die eigene vorhandene Robigo-Routine. Als übernommener Spezialmodus vorhanden; keine neue Funktionsprüfung durch die Cobra-Routenflüge behaupten. |
| **AFK Combat Assist** | Aktiviert oder deaktiviert den vorhandenen AFK-Kampfmodus; konkurrierende Assistenzmodi werden in der Bedienoberfläche gesperrt. Außerhalb des beschriebenen FSD-Langstreckentests. |
| **DSS Assist** | Löst in der vorhandenen Routine beim Erreichen eines neuen Systems im Supercruise den Discovery-Honk aus. Der historische Name DSS bezeichnet hier keinen automatischen Detailed-Surface-Scanner und keine Oberflächenkartierung. |

Quellen: [S38: EDAPGui.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/EDAPGui.py) · [S11: ED_AP.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/ED_AP.py)

## Main · SHIP

| Bedienelement | Wirkung und Einordnung |
| --- | --- |
| **SunPitchUp +/- Time:** | Zusätzliche Stern-Ausweichbewegung in Sekunden: ein positiver Wert verlängert Pitch-up; ein negativer Wert führt beim Scooping anschließend entsprechend lange Pitch-down aus. |
| **Enable Auto-tune RPY** | Setzt die Option für die bestehende automatische Abstimmung der Roll-/Pitch-/Yaw-Reaktionswerte. Die Laufzeitvariable wird über process_config_settings übernommen und bei entsprechenden Manövern verwendet. Kann Steuer-/Lernverhalten verändern; nicht mit passiver Referenzsammlung oder RollShadow gleichsetzen. |
| **0% Throttle** | Sendet den jeweiligen Schubbefehl für 0 Prozent an die Flugsteuerung. |
| **50% Throttle** | Sendet den jeweiligen Schubbefehl für 50 Prozent an die Flugsteuerung. |
| **100% Throttle** | Sendet den jeweiligen Schubbefehl für 100 Prozent an die Flugsteuerung. |
| **Align to Target** | Ruft die aktive Kompassausrichtung auf das gewählte Ziel auf; das Schiff kann sich dabei drehen. |
| **Throttle:** | Wählt das Geschwindigkeitsprofil für die nachfolgenden Kurveneditoren, z. B. SCSpeed50. Die Auswahl allein sendet keinen Schubbefehl. Dafür existieren die gesonderten 0/50/100%-Tasten. |
| **Edit Roll Curve** | Öffnet die jeweilige Drehgeschwindigkeitskurve des ausgewählten Schiffs-/Geschwindigkeitsprofils. Bestätigte Änderungen werden in das Profil übernommen und müssen anschließend gespeichert werden. |
| **Edit Pitch Curve** | Öffnet die jeweilige Drehgeschwindigkeitskurve des ausgewählten Schiffs-/Geschwindigkeitsprofils. Bestätigte Änderungen werden in das Profil übernommen und müssen anschließend gespeichert werden. |
| **Edit Yaw Curve** | Öffnet die jeweilige Drehgeschwindigkeitskurve des ausgewählten Schiffs-/Geschwindigkeitsprofils. Bestätigte Änderungen werden in das Profil übernommen und müssen anschließend gespeichert werden. |

Quellen: [S38: EDAPGui.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/EDAPGui.py) · [S11: ED_AP.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/ED_AP.py)

## Live Settings · AUTOPILOT

| Bedienelement | Wirkung und Einordnung |
| --- | --- |
| **Sun Bright Threshold** | Grauwertgrenze der ursprünglichen Sternhelligkeitserkennung. Bei tankbaren Sternen mit Scoop setzt der normale Flugpfad den Sternbereich auf diesen Wert; bei den anderen Fällen gilt die separate niedrige Schwelle. Vom manuellen AFC-Feld star_threshold unterscheiden; beide sind über Use default star thresholds miteinander verknüpft. |
| **Nav Align Tries** | Anzahl der Versuche in der ursprünglichen Kompass-Ausrichtungsroutine. |
| **Jump Tries** | Versuchsgrenze des ursprünglichen Sprung-/FSD-Anforderungsablaufs. Keine identische Bedeutung wie Watchdog-Verzögerung oder Auto Recovery attempts. |
| **Docking Retries** | Wie oft nach der ersten Andockanfrage erneut eine Genehmigung angefragt werden kann; bei Distanzproblemen enthält der vorhandene Ablauf auch eine kurze Annäherung. |
| **Wait For Autodock** | Wartezeit nach erteilter Andockgenehmigung, in der der Spiel-Autodock den Stationsstatus erreichen soll. |
| **Enable Randomness** | Fügt an festgelegten Stellen des bestehenden Sternpassage-/FSS-Ablaufs zufällige Zusatzpausen von 0 bis 3 Sekunden ein. Keine zusätzliche Zuverlässigkeitsprüfung und kein garantierter Schutz vor irgendeiner Erkennung. |
| **Automatic logout** | Führt im gezeigten FSD-Abschlusszweig nach erreichtem Routenziel ohne weiteres Ziel einen Logout aus; zuvor wird der Schub auf null gesetzt und gewartet. Vom Mission Timer und einem Beenden des AFC-Prozesses unterscheiden. |

Quellen: [S38: EDAPGui.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/EDAPGui.py) · [S11: ED_AP.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/ED_AP.py)

## Live Settings · BUTTONS

| Bedienelement | Wirkung und Einordnung |
| --- | --- |
| **D-Scanner (Honk) Button: Primary / Secondary** | Legt fest, ob der Discovery-Honk PrimaryFire oder SecondaryFire gedrückt hält; die passende Feuergruppe muss im Spiel zugeordnet sein. |
| **Enable Hotkeys (toggle after hotkey change)** | Registriert oder entfernt die globalen Tastenkürzel zum Starten der Assists und zum Stoppen aller Assists. Nach Änderungen an den Tastenfeldern neu umschalten. |
| **Start FSD** | Tastenkürzel zum Starten des FSD Route Assist. Wirksam bei registrierten/aktivierten Hotkeys; dies sind keine Elite-Tastenbindungsdateien. |
| **Start SC** | Tastenkürzel zum Starten des Supercruise Assist. Wirksam bei registrierten/aktivierten Hotkeys; dies sind keine Elite-Tastenbindungsdateien. |
| **Start Robigo** | Tastenkürzel zum Starten des Robigo Assist. Wirksam bei registrierten/aktivierten Hotkeys; dies sind keine Elite-Tastenbindungsdateien. |
| **Stop All** | Tastenkürzel zum Stoppen aller Assists; beendet nicht automatisch das Programm. Wirksam bei registrierten/aktivierten Hotkeys; dies sind keine Elite-Tastenbindungsdateien. |

Quellen: [S38: EDAPGui.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/EDAPGui.py) · [S11: ED_AP.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/ED_AP.py)

## Live Settings · FUEL

| Bedienelement | Wirkung und Einordnung |
| --- | --- |
| **Refuel Threshold** | Unterhalb dieses Tankstands versucht die vorhandene Route an geeignetem Stern und mit vorhandenem Fuel Scoop zu tanken. Bei ausreichendem Füllstand wird das Tanken übersprungen. |
| **Scoop Timeout** | Zeitgrenze bis zum ersten bestätigten Scoop sowie gegen ausbleibenden Treibstofffortschritt. Während des Tankens setzt ein tatsächlicher Füllstandsanstieg den Fortschrittszähler zurück. Die alte Kurzbeschreibung „Zeit bis voller Tank“ wäre hier zu grob: ein kontinuierlich fortschreitender Tankvorgang darf länger dauern. ScoopProgress verwendet mindestens 5 Sekunden. |
| **Fuel Threshold Abort** | Bricht den FSD-Assist nach einem Routenabschnitt ab, wenn der gemeldete Tankstand unter dieser Grenze liegt. Der Tippfehler Threashold ist Teil des bestehenden Konfigurationsschlüssels. |

Quellen: [S38: EDAPGui.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/EDAPGui.py) · [S11: ED_AP.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/ED_AP.py) · [S39: EDAPRefuel.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/EDAPRefuel.py)

## Live Settings · OVERLAY

| Bedienelement | Wirkung und Einordnung |
| --- | --- |
| **Enable** | Schaltet das ursprüngliche FC-Textoverlay; beim Ausschalten wird es geleert. Eigenständige Alt-Overlayoption; nicht mit dem zentralen Supervisor On-Screen Display oder Show activation ring gleichsetzen. Im Setter steht noch ein TODO zur vollständig unmittelbaren Übernahme. |
| **X Offset** | Horizontale Startposition des ursprünglichen FC-Textoverlays. |
| **Y Offset** | Vertikale Startposition des ursprünglichen FC-Textoverlays. |
| **Font Size** | Schriftgröße des ursprünglichen FC-Textoverlays. |

Quellen: [S38: EDAPGui.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/EDAPGui.py) · [S11: ED_AP.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/ED_AP.py)

## Live Settings · KEYS

| Bedienelement | Wirkung und Einordnung |
| --- | --- |
| **Activate Elite for each key** | Aktiviert die vorhandene Option, vor Tasteneingaben bzw. Eingabegruppen das Elite-Fenster in den Vordergrund zu holen. Keine Aufhebung der zusätzlichen Eingabehoheit des Supervisors. |
| **Modifier Key Delay** | Pause vor/nach der Kombination mit einer Modifier-Taste, damit diese erkannt wird. |
| **Default Hold Time** | Standarddauer eines Tastendrucks, soweit der konkrete Aufruf keine eigene Dauer vorgibt. |
| **Repeat Key Delay** | Pause zwischen wiederholten Tastendrücken. |

Quellen: [S38: EDAPGui.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/EDAPGui.py) · [S11: ED_AP.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/ED_AP.py)

## Live Settings · VOICE

| Bedienelement | Wirkung und Einordnung |
| --- | --- |
| **Enable** | Schaltet die vorhandene Sprachausgabe ein oder aus. Anzeige-/Ausgabeverhalten; ersetzt keine Statusprüfung im Flug. |

Quellen: [S38: EDAPGui.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/EDAPGui.py) · [S11: ED_AP.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/ED_AP.py)

## Live Settings · ELW SCANNER

| Bedienelement | Wirkung und Einordnung |
| --- | --- |
| **Enable** | Öffnet im vorhandenen Routenablauf FSS, prüft das Signalband auf Hinweise im Bereich erdähnlicher, Wasser- oder Ammoniakwelten und meldet entsprechende Treffer. Dabei entsteht auch ein Diagnosebild. Aktiver älterer Scanner, nicht VSS und keine vollständige Systemkartierung. Der VSS-Verfügbarkeitscheck schließt diesen gleichzeitig aktivierten Scanner ausdrücklich aus: AFC2SurveyFlight.py:221–226. |

Quellen: [S38: EDAPGui.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/EDAPGui.py) · [S11: ED_AP.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/ED_AP.py)

## Live Settings · AFK Combat

| Bedienelement | Wirkung und Einordnung |
| --- | --- |
| **Command SLF to Attack At Will** | Setzt die vorhandene AFK-Combat-Option für den SLF-Befehl Attack At Will. Die Zuordnung zur Option ist geprüft; die interne Kampf-/SLF-Routine wurde für diese FSD-Dokumentation nicht gesondert funktional geprüft. |

Quellen: [S38: EDAPGui.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/EDAPGui.py)

## Live Debug/Test

| Bedienelement | Wirkung und Einordnung |
| --- | --- |
| **Enable CV View** | Schaltet die ältere Computer-Vision-Diagnoseansicht über den vorhandenen CV-View-Pfad. Von der AFC Live Vision und dem separaten Web-Schalter Live images unterscheiden. |
| **Debug + Info + Errors / Info + Errors / Errors only (default)** | Wählt die Protokollstufe Debug, Info oder Error. Der UI-Text „default“ ist kein Beweis des tatsächlich geladenen Defaults: load_config setzt LogDEBUG und LogINFO zunächst True; eine bestehende AP.json kann abweichen. |
| **Debug Overlay** | Schaltet zusätzliche Debug-Anzeigen über dem Spiel ein oder aus. |
| **Debug OCR - Writes OCR output to 'ocr-output' folder** | Aktiviert die zusätzliche OCR-Diagnoseausgabe. Von Star Learning, AHC und Departure Photos getrennt. |
| **Debug Images - Writes debug images to 'debug-output' folder** | Aktiviert die bestehenden Debug-Bildausgaben. Einzelne Spezialroutinen können zusätzlich eigene Bildablagen besitzen; dieser Schalter ist kein universeller Schalter für alle Bilddateien. |
| **Single Waypoint Assist · System / Station** | Startet oder stoppt einen einzelnen Wegpunktauftrag zu einem System, einer Station oder beidem; System und Station sind die zugehörigen Zieleingaben. Aktive Navigation trotz Einordnung unter Debug/Test. |

Quellen: [S38: EDAPGui.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/EDAPGui.py) · [S11: ED_AP.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/ED_AP.py)

## Weitere FC-Reiter

### Main

FC-A / FC-B → Main

Start/Stop der angebotenen Assistenzmodi, Flug-/Loganzeige sowie ursprüngliche Schiffsbedienung. Throttle-Tasten und Align to Target können reale Spieleingaben auslösen. SunPitchUp-Zeit, Auto-tune RPY und Kurveneditoren betreffen die Schiffssteuerung; dies ist keine rein passive Übersichtsseite.

Quellen: [S38: EDAPGui.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/EDAPGui.py)

### Sub Mode

FC-A / FC-B → Sub Mode

Opt-in für SRS und VSS. Angezeigt werden getrennt: Installiert, Prozess, Bereit, Aktiviert und Steuerung. Ein installierter/offline Dienst ist nicht aktiv; ein aktiviertes Häkchen besitzt noch keine Eingabefreigabe. Die Änderungen gelten für die nächste geeignete Übergabe. Für die Erstvorstellung bleiben beide Häkchen AUS.

Quellen: [S26: AFC2SubMode.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/AFC2SubMode.py)

### Settings / Live Settings

Configuration → gewünschter FC → Live Settings

Die ursprüngliche Settings-Seite des laufenden FC bleibt als Live-Ansicht erreichbar. Sie enthält die ursprünglichen Autopilot-/Spiel-/Anwendungsparameter und ist von den 38 schema-beschriebenen AFC-Ergänzungsoptionen zu unterscheiden. Die zentrale Configuration kann die schema-beschriebenen Werte auch bei gestopptem FC bearbeiten.

Quellen: [S38: EDAPGui.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/EDAPGui.py) · [S5: AFCAlphaSupervisor.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/AFCAlphaSupervisor.py)

### Debug/Test / Live Debug/Test

Configuration → gewünschter FC → Live Debug/Test

Protokollstufen, Open Log File, Debug Overlay, OCR-Dateiausgabe und Debug-Images-Ausgabe. Zusätzlich enthält diese Seite den Single Waypoint Assist: Der ist eine aktive Assistenzfunktion und nicht allein eine Diagnose. Diagnosebilder in debug-output sind von AHC, Star References, Departure Photos und Lighthouse-Bildern getrennte Sammlungen.

Quellen: [S38: EDAPGui.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/EDAPGui.py) · [S5: AFCAlphaSupervisor.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/AFCAlphaSupervisor.py)

### Calibration / Live Calibration

Configuration → gewünschter FC → Live Calibration

Anpassen der Bildregionen und Unterregionen, Speichern oder Zurücksetzen der Kalibrierung, Target Calibration und Lighthouse-Sichtbereiche. Damit wird festgelegt, welche Bildbereiche die vorhandene Erkennung auswertet. Nicht mit der Drehgeschwindigkeitskalibrierung unter AFC Learning gleichsetzen.

Quellen: [S40: EDAPCalibration.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/EDAPCalibration.py) · [S5: AFCAlphaSupervisor.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/AFCAlphaSupervisor.py)

### AFC Learning

FC-A / FC-B → AFC Learning

Beaufsichtigte initiale Steuerkalibrierung je Profil und Achse: Check reference prüft die Referenz; Calibrate vermisst die Achse; Apply übernimmt gezielt die jeweilige lokale Kurve mit Sicherung der vorherigen Kurve; Abort bricht ab. Die Throttle-Tasten steuern das Schiff. Darunter ist die passive Star-reference-Sammlung samt Messstatus eingebunden.

Quellen: [S36: EDAPLearningTab.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/EDAPLearningTab.py)

### Updates / FC Updates

FC-Tab Updates; verwaltete Updates unter Configuration → gewünschter FC → FC Updates

Lokaler Update-Reiter mit installiertem/vorherigem Stand, Update-Suche und Release-Notizen. Unter dem Alpha-Supervisor verweist er ausdrücklich auf dessen Slot-Updates; die lokale Installations-/Rollback-Ausführung wird im verwalteten Modus als aktiv/gesperrt behandelt. Updates daher über die zentrale FC-Verwaltung erklären.

Quellen: [S32: EDAPUpdater.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/EDAPUpdater.py) · [S5: AFCAlphaSupervisor.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/AFCAlphaSupervisor.py)

### Waypoints / Colonization / TCE

Weitere FC-Reiter

Die ursprünglichen Seiten für Wegpunktbearbeitung, Colonization-Planung und TCE-Integration bleiben als eigene Reiter vorhanden. Ihre bloße Sichtbarkeit ist kein Nachweis, dass sie in der Cobra-Laptop-Erprobung geprüft wurden; diese Dokumentation behauptet dafür keine neue Validierung.

Quellen: [S38: EDAPGui.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/EDAPGui.py)

### AFC-Diagnoseansichten

AFC Live Vision / vorhandene Diagnoseanzeige

FSD, Performance, Stats, Health, AHC und Logs gruppieren Zustandsanzeige und Diagnose. Performance-Einstellungen und das Zurücksetzen von Lernwerten wirken aktiv. Die Health-Seite unterscheidet zwei Arten von Recovery-Tests:

| Health-Bedienung | Wirkung |
| --- | --- |
| **Run offline simulation** | Simuliert das ausgewählte Szenario (capture, persistent, timeout oder alignment), ohne Spielbefehle und ohne echte Flugstatistiken zu verändern. |
| **Arm one-shot live test** | Stellt nach ausdrücklicher Bestätigung einen einzelnen simulierten Capture-Fehler für die nächste geprüfte sichere Ablaufgrenze scharf. Danach arbeiten die echte Recovery und die echten Zähler; der Assist kann stoppen. Die Scharfschaltung verfällt nach fünf Minuten. |
| **Cancel armed test** | Nimmt die noch ausstehende Scharfschaltung zurück. |

Der Live-Test ist nur bei aktivem FSD Route Assist, Auto Recovery größer null und ohne aktiven Failsafe verfügbar. Die Bestätigung fordert dazu auf, an der Steuerung zu bleiben. Diese Testknöpfe gehören zur Health-Diagnoseansicht, nicht zu den zwölf FC-Feldern unter Developer Options.

Quellen: [S21: EDAPLiveVision.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/EDAPLiveVision.py)

# 12  Flugschutz, Nachweise und Grenzen

## Was „geschützter Flugkern“ bedeutet

Nach beobachteten Regressionen wurde mit Alpha 38 die bewährte Alpha-27-Normalfluglogik wieder zum Bezugspunkt gemacht. Spätere Ergänzungen sollten außerhalb dieses bestehenden Ablaufs bzw. an ausdrücklich definierten Endpunkten ansetzen. Automatische Quell- und Ablaufvergleiche machen unerwünschte Änderungen sichtbar.

Geschützt bedeutet dabei nicht, dass eine Änderung technisch unmöglich wäre. Es bedeutet, dass definierte Dateien und Verhaltensausschnitte gezielt verglichen werden. Persönliche Einstellungen, Spielzustände und nicht erfasste Codepfade bleiben eigene Einflussgrößen.

| Prüfung | Befund | Aussagegrenze |
| --- | --- | --- |
| ED_AP.py: Alpha 27 → Alpha 52 | 97 von 101 Funktions-/Methodendefinitionen im AST-Vergleich unverändert. In der Klasse EDAutopilot selbst: 92 von 96 Methoden unverändert. | AST-Identität betrifft den Codeaufbau; Kommentare und Zeilenpositionen sind dafür unerheblich. Keine Aussage über die gesamte Anwendung oder individuelle Konfiguration. |
| Geschützte Dateien: Alpha 51 → Alpha 52 | 24 benannte geschützte Dateien mit identischen Git-Blobs. | Definierter Dateiumfang, keine Behauptung, sämtliche Dateien des Releases seien gleich geblieben. |
| Ausgewählte Ablaufvergleiche | Acht simulierte Abläufe je Rolle FC-A und FC-B mit gleichen Vergleichsspuren; unter anderem normale/bereits bestehende Ladung, fehlende Ladung, Timeout, Abbruch, Watchdog und Lighthouse-Ausschnitt. | Kontrollierter Prüfstand mit ersetzten Spiel-/Status-/Eingabeschnittstellen; kein realer Langzeitflug und keine vollständige Abdeckung aller Fehlerfolgen. |
| Alpha-52-Releaseprüfung | Der zugehörige Windows-GitHub-Lauf wurde erfolgreich abgeschlossen; veröffentlichte Technik- und Abnahmeberichte beschreiben weitere Prozess-, Handover- und Updateprüfungen. | Simulierte Spielzustände und Testempfänger sind von tatsächlicher Elite-Praxis zu unterscheiden. Die Berichte nennen ihre konkreten Grenzen. |

Die vier geänderten Definitionen in ED_AP.py sind zuordenbar: engine_loop ergänzt die terminalen Arrival-/SRS-Wege; set_fsd_assist berücksichtigt deren Stopps; _afc_prepare_recovery nutzt eine begrenzt einstellbare Worker-Wartezeit mit ursprünglichem Default; _get_compass_target_offset_original enthält die passive Roll-Beobachtung.

Die normalen Funktionen sun_avoid, mnvr_to_target, jump, refuel, fsd_assist, _afc_route_leg und _afc_post_arrival blieben in diesem Vergleich unverändert. Der Vergleich bezieht sich auf die dokumentierten Quellen. Die Versionsanzeige auf einem Windows-Rechner allein beweist keine vollständige Dateigleichheit seiner Installation.

Quellen: [S2: docs/ALPHA38-FLIGHT-BASELINE.md](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/docs/TECHNICAL-EVIDENCE.md) · [S11: ED_AP.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/ED_AP.py) · [S41: test_afc51_flight.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/test_afc51_flight.py) · [S42: test_afc52_flight.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/test_afc52_flight.py) · [S3: docs/ALPHA52-TECHNIK.md](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/docs/TECHNICAL-EVIDENCE.md) · [S43: docs/ALPHA52-ABNAHME.md](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/docs/TECHNICAL-EVIDENCE.md) · [S44: Windows-Prüflauf Alpha 52](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/docs/TECHNICAL-EVIDENCE.md)

## Was bereits funktioniert und was offen bleibt

| Bereich | Belastbare Einordnung |
| --- | --- |
| Normaler Reiseflug | Lange historische Cobra-Flüge und weitere Plattformtests liegen vor. Der aktuelle Alpha-52-Laptopflug wird gesondert ausgewertet. |
| Watchdog / Lighthouse | In konkreten historischen Flügen sind erfolgreiche Einsätze dokumentiert. Eine gemessene Erfolgsquote gilt für den jeweiligen Flug, nicht für alle denkbaren Situationen. |
| Supervisor, Übergaben, Updates | Funktional im Code und in benannten technischen Prüfungen belegt; einzelne historische Übergaben wurden auch im Nutzerbetrieb bestätigt. |
| Mess-/Diagnosesammlungen | Als Aufzeichnung und Analysegrundlage vorhanden. Daraus folgt keine automatisch verbesserte Erkennung oder allgemeine Qualitätszusage. |
| SRS | Angebunden und optional. EXPERIMENTELL; nach aktuellem Nutzerbericht erfolgreich nur mit der Caspian Explorer getestet. |
| VSS | Forschungsprojekt und sichtbarer Platzhalter; für diese Weitergabe noch nicht freigegeben. |
| Neues Vorführpaket | Die feste Zusammenstellung und ihre Erststartprüfung sind ein eigener Arbeitsschritt. Ein vorhandenes Updatepaket ist nicht automatisch ein geprüftes Neuinstallationspaket. |

Grundlage: H1–H3 sowie die oben verlinkten technischen Quellen.

# 13  Entwicklungsgeschichte und praktische Erprobung

Die Chronik wurde aus damaligen Gesprächen, Auswertungen und Konzeptunterlagen rekonstruiert; sie ist kein vollständiges Commit-Protokoll. Die alte interne Sternrettung erscheint nur als historischer Vorläufer.

| Zeitraum 2026 | Entwicklung | Anlass / Einordnung |
| --- | --- | --- |
| Oktober: Vorgeschichte | Passive visuelle Beobachtung von HUD, Eingaben, Journal und Status. | Flugbeobachtungen nachvollziehbar sichern. Diese früheren Observer-/EAP-Versuche sind eigenständige Vorarbeiten. |
| 27. November | Erste AFC-Ergänzungen, zunächst adaptive Giersteuerung; anschließend Watchdog und sichtbare Zeitbezüge. | Schiffreaktion besser verstehen und fehlenden Fortschritt erkennen. |
| 28.–30. November | Experimentelle Wiederherstellungsversuche, Auto Recovery und variierbare Suchmanöver; daraus die Lighthouse-Idee. | Nach Ausfällen oder fehlender visueller Referenz wieder Orientierung gewinnen. |
| 2. Dezember | Passives Lighthouse Vision Lab, inspiriert von astronomischer Bildauswertung; dokumentierter Handheld-Flug. | Schwierige Bilder vergleichen und Praxis auf einem weiteren Gerät sammeln. |
| 3.–4. Dezember | AFC 2.0 mit Supervisor, getrennten FC-A/B und kontrollierter Übergabe. | Programme, Zustände und Eingabeberechtigung eindeutig organisieren. Eine harte B→A-Übergabe wurde vom Nutzer bestätigt. |
| Ab Anfang Dezember | Datenbus, gemeinsame/getrennte Einstellungen, Webzugriff, portable Pfade und Modulverwaltung. | Bedienung über mehrere Rechner und Erweiterungen strukturieren; gemeinsame Zustände zuverlässig austauschen. |
| 13.–16. Dezember | Lange Cobra-Mk-V-Flüge auf dem Laptop mit wiederholten Diagnoseeinsendungen. | Langzeitverhalten und konkrete Rettungseinsätze anhand echter Flugverläufe beurteilen. |
| Mitte Dezember | Weiterarbeit an Menüs, Kalibrierung, farbigen/filterbaren Logs und gespeicherten Helligkeitsmessungen. | Wachsenden Umfang bedienbar machen und Ursachen gezielt untersuchen. |
| 20. Dezember | Alpha 38 kehrt zur Alpha-27-Normalfluglogik zurück; neuere Bedienung bleibt erhalten. Alpha 39 ergänzt das OSD. | Bewährtes Flugverhalten schützen und neue Eingriffe geordnet begrenzen. |
| Ab 21. Dezember | Arrival Recovery und separates Sternrettungsmodul, später SRS genannt. | Abgegrenzte Wiederherstellung am Fehlerende. Der frühe interne Sternrettungsansatz wurde im Verlauf abgelöst. |
| Ende Dezember | Weitere Arbeit an optionalen Modulanschlüssen, Kommunikationsunterbrechungen und Wiederaufnahme. | Navigationsprozesse und Aufträge bei Störungen kontrolliert erhalten. VSS bleibt ein gesondertes Forschungsprojekt. |
| 31. Dezember | Dokumentation und feste Vorstellung des normalen Laptopstands. | Die Ergänzungen fachlich erklären und Erfahrungsaustausch mit dem ursprünglichen Entwickler ermöglichen. |

## Cobra Mk V: der wichtigste Langzeitbezug

Auf dem Laptop flog ein neuer Commander auf einem zusätzlichen Account; die Flüge wurden regelmäßig durch Logs und Diagnosepakete dokumentiert. Nach dem eigenen Praxisbericht erreichte dieser Commander auf den langen Erkundungsreisen den Erkunderrang Elite. Daraus folgt keine allein von der Sprungzahl abhängige Rangmechanik.

| Flug / Stand | Damals dokumentiertes Ergebnis | Grenze / Rettungseinsätze |
| --- | --- | --- |
| 13.–14.12. · Alpha 27 / FC 0.1.57 | 673 bestätigte Sprünge, Route abgeschlossen, 18 h 1 min; etwa 17.000 Lj laut damaligem Bericht. | 0 FC-Neustarts; 5/5 Lighthouse-Einsätze erfolgreich. Zusammenhängender Referenzflug. |
| 14.12. · Alpha 27 · Ziel Colonia | 479 erfolgreiche Sprünge, 13 h 43 min aktive Flugzeit; etwa 7.407 Lj protokolliert. | 169 Sprünge vor Abbruch, 310 nach Wiederaufnahme; 29/29 Lighthouse-Einsätze erfolgreich. Kein unterbrechungsfreier Gesamtlauf. |
| 15.–16.12. · Alpha 31 / FC 0.1.61 | 264 bestätigte Ankünfte insgesamt, davon 220 nach manuellem Eingriff; anschließend fast sechs Stunden ohne weiteren Abbruch. | Zuvor Sternzwischenfall mit Eingriff; 7/7 Lighthouse-Einsätze erfolgreich. Zeigt erfolgreiche Abschnitte und eine konkrete Grenze. |

Die beiden Alpha-27-Reisen ergeben 1.152 erfolgreiche Sprünge; das ist keine Gesamtzählung aller Tests. Der Colonia-Zwischenbericht wird nicht doppelt gezählt. Grundlage sind die damaligen Auswertungen; die wiedergefundenen Roharchive wurden hier nicht erneut vollständig ausgezählt.

## Desktop-PC und Handheld

Desktop-Flüge mit der Caspian Explorer sind von den Cobra-/Zweitaccount-Flügen auf dem Laptop zu unterscheiden. Für den **MSI Claw** wurde am 2. Dezember ein Zwischenstand von **95 der 212 geplanten Sprünge nach 2:31:45 aktiver Flugzeit** dokumentiert, mit vier erfolgreichen Watchdog-Eingriffen und einer Auto Recovery in der Anzeige.

Die zuvor ausgewerteten sieben Claw-Sprünge gehören zu diesen 95. Der Zwischenstand belegt keinen Abschluss der 212-Sprung-Route. Schiff und Commander sind diesem Handheld-Flug in den ausgewerteten Passagen nicht eindeutig zuzuordnen.

## Ausblick ohne Reifeversprechen

Weitere Ideen sind umfassendere automatische Schiffskalibrierung, flüssigere experimentelle Sternpassage (Adaptive Star Passage) und reproduzierbarere Messdatenauswertung. Ihre Reifegrade unterscheiden sich; für den vorgestellten normalen Reiseflug sind diese Fähigkeiten nicht zugesagt.

VSS bleibt Forschungsplatzhalter: Zuverlässige Wahrnehmung, Wiederfinden von Quellen und gezielte vollständige Untersuchung sind offen. Interne Ansätze und Versuchsgeschichte gehören nicht zu dieser Vorstellung.

Quellen: [S2: docs/ALPHA38-FLIGHT-BASELINE.md](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/docs/TECHNICAL-EVIDENCE.md) · [S1: README.md](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/docs/TECHNICAL-EVIDENCE.md)

Grundlage: H1–H3. Daraus folgt keine allgemeine Freigabe aller Schiff-/Gerätekombinationen.

# 14  Referenzpaket und erster Einstieg

## Festgelegter öffentlicher Vorführstand

Zum Vorstellen genügt die [Repository-Startseite](https://github.com/styxstar/AFC-Preview). Handbücher und Kurzstarts stehen unter [Dokumentation](https://github.com/styxstar/AFC-Preview/tree/main/docs) direkt lesbar auf GitHub und als separate PDFs bereit. **Zum Lesen ist keine Installation nötig.** Der feste Programmbezug ist **v2.0.0-alpha.52-preview.1**; die weitere Entwicklung bleibt getrennt. Das Repository sichert den veröffentlichten Programmstand, keine persönlichen Einstellungen, Flugprotokolle, Lernbestände oder internen Forschungsdaten.

| Bestandteil | Festgehaltener Umfang |
| --- | --- |
| Supervisor | AFC 2.0.0-alpha.52. |
| Navigation | FC-A und FC-B, jeweils 0.1.81. |
| SRS | Separater Download 0.1.21; optional und deutlich EXPERIMENTELL. Im normalen Vorführflug ausgeschaltet. |
| VSS | Forschungsplatzhalter. Kein VSS-Laufzeitmodul, keine Forschungsdokumente oder Lernbestände im Vorführpaket. Vorhandene AFC-Anschlüsse bleiben im Quellcode. |
| Einstellungen | Neue eigene Installation mit den Vorgaben des Programms. Keine Übernahme persönlicher Laptop-Konfigurationen. Tasten, Bild und Schiff müssen zur jeweiligen Umgebung passen. |
| Dokumentation | DE-/EN-Handbücher und vierseitige Kurzstarts separat unter docs: online lesbar und als PDF. Sie werden nicht mit dem Programm installiert. |

**Programm-Download:** AFC-Preview-2.0.0-alpha.52-Windows-x64.zip oder das separat angebotene Setup-EXE unter **Releases**. Das ZIP enthält die Erstinstallationsdateien, Navigations-Payload sowie Lizenz- und Herkunftshinweise, keine Handbücher oder Kurzstarts. Eine bereits eingerichtete Python-Umgebung ist nicht enthalten. Der Erststart benötigt Python 3.11 x64 mit Tkinter und Internet für Abhängigkeiten; fehlendes Python kann über winget bezogen werden.

**Optionaler Zusatz:** AFC-SRS-0.1.21-EXPERIMENTAL.zip samt zugehöriger .sha256-Datei. SRS wird getrennt über den lokalen Modulimport aufgenommen. Das Basispaket installiert oder aktiviert es nicht automatisch. Der erfolgreiche SRS-Praxiseindruck bezieht sich bisher auf die getestete Caspian; daraus folgt keine allgemeine Freigabe für andere Schiffe.

Die Lieferung leitet sich vom ursprünglichen Alpha-52-Commit **ba2bb2f298a2bd688b9cc589dae2be6eff8d814f** ab. Alle 141 Programmdateien der Navigations-Payload sind bytegleich übernommen; die vier Modell-Dateien bleiben erhalten. Öffentliche Hinweise ersetzen interne Entwicklungsdokumente. Paketmetadaten und Archivprüfsummen unterscheiden sich deshalb vom ursprünglichen Gesamtupdate. **PREVIEW-PROVENANCE.json** führt Herkunft und Prüfsummen auf.

Die Screenshots und die Angaben zum Praxistest identifizieren den sichtbaren Laptop-Versionsstand. Die Vorführpakete sind daraus kein Abbild aller Dateien oder Einstellungen des Laptops. Eine neu gestartete Cobra-Mk-V-Reise gilt bei Redaktionsschluss noch nicht als abgeschlossener Test dieses öffentlichen Pakets.

Quellen: [S4: Öffentlicher Preview-Release](https://github.com/styxstar/AFC-Preview/releases/tag/v2.0.0-alpha.52-preview.1) · [Paketumfang](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/docs/PREVIEW-SCOPE.md) · [Dateiherkunft](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/PREVIEW-PROVENANCE.json).

## Erstinstallation und erster kurzer Flug

1. Das Windows-x64-Installations-ZIP von der Release-Seite laden und in einen neuen, leeren lokalen Ordner entpacken. Eine bestehende Installation wird nicht überlagert. Der automatisch erzeugte GitHub-Quellcode-Download ist nicht die vorbereitete Erstinstallationshülle.
2. Laufende AFC-Prozesse vor der Einrichtung regulär beenden. Im neuen Ordner **Start-AFC-2.0-Alpha.bat** öffnen und **Initialize AFC here → Y** bestätigen. Die Initialisierung bereitet FC-A und FC-B vor; sie startet keinen autonomen Flug.
3. Der [deutschen Kurzstartanleitung auf GitHub](https://github.com/styxstar/AFC-Preview/blob/main/docs/quickstart-de.md) folgen. Im Spiel Schiff, Route, benötigte Tastenzuordnungen und Bild-/Schiffskalibrierung prüfen. Kalibrierungs- und Live-Testaktionen können tatsächlich Eingaben an das Spiel senden. Meldungen zu fehlenden Zuordnungen oder Referenzen zuerst klären.
4. Den gewünschten Navigations-FC starten. **ACTIVE** bedeutet Eingabeberechtigung; der eigentliche Flugauftrag kann noch **IDLE** sein. Unter **Sub Mode** bleiben SRS und VSS für den Referenzflug ausgeschaltet.
5. Den **FSD Route Assist** bewusst für eine kurze vorbereitete Route starten und den ersten Flug beobachten. Das Paket ist nicht aufgrund eines erfolgreichen Flugs auf einem anderen Rechner bereits für diese Umgebung kalibriert.
6. **Stop all assists** beziehungsweise der Assist-Schalter beendet den Auftrag. **Shutdown** beendet den FC-Prozess. Versionsstand und Auffälligkeiten mit lokalen Logs oder Diagnoseexport sichern; ein Export wird nicht automatisch an andere Personen gesendet.

## Öffentliche Vorschau und spätere Updates

Für Download und lokalen Betrieb dieses Pakets ist kein Zugang zum privaten Entwicklungsrepository erforderlich. Die ursprünglichen Update-, Moduldownload- und gegebenenfalls Programmreparatur-Schaltflächen verweisen jedoch weiterhin dorthin. Ein öffentlicher automatischer Preview-Updatekanal wurde nicht eingerichtet. Der dokumentierte öffentliche Weg ist ein ausdrücklich bereitgestelltes neues Paket in einer eigenen Installation. Die Laufzeitreparatur und eine Reparatur beschädigter Programmdateien sind unterschiedliche Vorgänge; die Kurzstartanleitung erklärt die Grenze.

Der jeweilige Release benennt die tatsächlich angebotenen Dateien, Prüfsummen und den technischen Prüfstand. Paketprüfung und eine Windows-Installationsprüfung ersetzen keinen Flugtest im Spiel. Persönliche Flugergebnisse werden als eigene Praxisbefunde ergänzt.

# 15  Quellen, Begriffe und Dokumentationsgrenzen

Die anklickbaren Code-Links verweisen auf den festen öffentlichen Preview-Tag. Die übernommenen Programmdateien entsprechen dem angegebenen Alpha-52-Quellstand bytegenau. S1, S2, S3, S43, S44 und S45 beziehen sich auf frühere interne Dokumente oder Prüfläufe; ihre Links führen zu einer ausdrücklich gekennzeichneten öffentlichen Evidenzzusammenfassung. Diese Zusammenfassung ist kein vollständiges Originalarchiv und kein Ersatz für persönliche Laufzeitdaten. Die veröffentlichten historischen Testdateien benötigen für einen vollständigen Nachlauf gegebenenfalls die dort genannten alten Git-Baselines.

**Öffentliches Repository:** styxstar/AFC-Preview

**Öffentlicher Release:** v2.0.0-alpha.52-preview.1

**Ursprünglicher Programm-Commit:** ba2bb2f298a2bd688b9cc589dae2be6eff8d814f

## Technische Quellen

| ID | Festgehaltene Quelle |
| --- | --- |
| S1 | [README.md](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/docs/TECHNICAL-EVIDENCE.md) |
| S2 | [docs/ALPHA38-FLIGHT-BASELINE.md](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/docs/TECHNICAL-EVIDENCE.md) |
| S3 | [docs/ALPHA52-TECHNIK.md](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/docs/TECHNICAL-EVIDENCE.md) |
| S4 | [Alpha-52-Release](https://github.com/styxstar/AFC-Preview/releases/tag/v2.0.0-alpha.52-preview.1) |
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
| S44 | [Windows-Prüflauf Alpha 52](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/docs/TECHNICAL-EVIDENCE.md) |
| S45 | [build_afc52.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/docs/TECHNICAL-EVIDENCE.md) |
| S46 | [AFC2Upgrade.py](https://github.com/styxstar/AFC-Preview/blob/v2.0.0-alpha.52-preview.1/AFC2Upgrade.py) |

## Historische und persönliche Quellen

**H1 – Projektbesprechung vom 31.12.2026.** Motivation Zuverlässigkeit, eigener Programmierhintergrund, KI-Unterstützung, Beruf/Familie/Kinder, zweiter Commander und Explorer-Elite-Rang, bisherige erfolgreiche SRS-Erfahrung mit der Caspian sowie Umfang und Ziel der Vorstellung.

**H2 – AFC-Entwicklungsgeschichte-und-Ideenstand-2026-12-31.md, Arbeitsfassung 4.** Rekonstruktion aus gespeicherten Gesprächsexporten, damaligen Diagnoseauswertungen und Konzeptunterlagen. Die Langflugzahlen stammen aus diesen früheren Auswertungen. Private Archivlinks und persönliche Flugprotokolle sind hier nicht eingebettet.

**H3 – Gezeigte Laptop-Oberfläche und aktuelle Nutzerbestätigung.** Die Screenshots vom 31.12.2026 belegen die sichtbaren Versions- und Modulzustände der jeweiligen Momentaufnahme. Der neu gestartete Cobra-Mk-V-Flug ohne SRS/VSS wurde im Projektgespräch bestätigt. Ein abgeschlossenes Ergebnis dieses Flugs ist bei Redaktionsschluss noch nicht enthalten.

## Begriffe

| Begriff | Bedeutung in diesem Dokument |
| --- | --- |
| AFC | Auf EDAPGui aufbauende Anwendung mit erweiterten Navigationsfunktionen. |
| Supervisor | Verwaltet Module, Zustände, Einstellungen und kontrollierte Übergaben. |
| FC | Flight Computer, hier eine getrennte Navigationsinstanz wie FC-A oder FC-B. |
| FSD | Frame Shift Drive; in diesen Routenabschnitten der System-Sprung. |
| WGC / MSS | Windows Graphics Capture bzw. die alternative Bildschirmaufnahme. Das Erfassen ist von Vorschau und Speicherung zu unterscheiden. |
| AHC | Bezeichnung der vorhandenen Sammlung von HUD-/Kompass-/Zielreferenzen; kein durch das Sammeln automatisch trainiertes Modell. |
| Idle / Offline | Untätiger Auftrag bzw. gestoppter Modulprozess; unterschiedliche Zustände. |
| Shared / Independent / Hybrid | Modi für kompatible gemeinsam verwendbare FC-Einstellungen. |
| SRS | Star Recovery System: integriert, separat verwaltet, optional und experimentell. |
| VSS | Forschungsprojekt zur Systemerkundung; hier nur vorbereiteter Anschluss / Platzhalter. |
| AFC/Lighthouse Vision Lab | Im AFC enthaltenes Diagnosewerkzeug zum Vergleich der Bildaufbereitung. |
| VSS Vision Lab | Separate Test-/Forschungsumgebung für Bilderkennung; kein AFC-Bestandteil und nicht mitgeliefert. |

## Umfang und Grenze

Fassung 1.0 (31.12.2026), KI-unterstützt: AFC-Ergänzungen, drei Ablaufbilder, Supervisor-Bedienung, 38 Navigations-Schemaoptionen, Entwickleroptionen und 52 klassische FC-Bedienelemente. Übernommene Spezialaufgaben sind teilweise erklärt; interne VSS-Forschung ist ausgeschlossen. Neue Praxisbefunde, Paketprüfungen und Programmänderungen folgen als Nachtrag.
