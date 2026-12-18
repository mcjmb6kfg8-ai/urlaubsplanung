# Changelog

Alle nennenswerten Änderungen an der Urlaubsplanung werden hier festgehalten.
Das Format folgt [Keep a Changelog](https://keepachangelog.com/de/1.1.0/), Versionen folgen
[Semantic Versioning](https://semver.org/lang/de/) und werden als `v<major>.<minor>.<patch>` getaggt.

## [Unreleased]

### Hinzugefügt
- Live-Demo auf GitHub Pages: das unveränderte Backend läuft per Pyodide im Browser, Rollenwechsel über eine Demo-Leiste

## [0.1.0] - 2026-12-18

Erste öffentliche Version.

### Hinzugefügt
- Teamkalender mit 1-, 2- oder 3-Monatsansicht, Wochenenden, Feiertagen, Ferien- und Projektbändern sowie Anwesenheitszeile mit Mindestbesetzung
- Eintragen per Ziehen mit der Maus; halbe Tage; Notizen
- Eintragsarten: Urlaub geplant/genehmigt, Nicht verfügbar, Berufsschule, Schulung, Zeitausgleich, Betriebsdienst, Rufbereitschaft, Wochenendeinsatz, Fusion – frei erweiterbar
- Urlaubsanträge mit Genehmigen/Ablehnen inkl. Hinweis auf Besetzung und gleichzeitige Abwesenheiten
- Übersicht je Person und Jahr; Urlaubszahlen nur für Teamleitung und Administration
- Wochenenddienste zählen pro Wochenende; Warnung bei mehr als 4 Wochenenden im Quartal (einstellbar)
- Rollen Mitarbeiter/in, Teamleitung, Administration; lokale Konten und Active-Directory-Anmeldung, optional Windows-SSO über IIS
- Unveränderliches Protokoll aller Änderungen mit Vorher/Nachher-Vergleich
- Kalenderimport (ICS, CSV), Feiertagsberechnung für alle Bundesländer, eigene Kalender mit manuellen Terminen
- CSV-Export, Datenbanksicherung im laufenden Betrieb (`--backup`)
- Installations-, Update- und Deinstallationsskripte für Windows Server

[Unreleased]: https://github.com/mcjmb6kfg8-ai/urlaubsplanung/compare/v0.1.0...HEAD
[0.1.0]: https://github.com/mcjmb6kfg8-ai/urlaubsplanung/releases/tag/v0.1.0
