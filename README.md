<div align="center">

# Urlaubsplanung

**Selbst gehostete Urlaubs- und Einsatzplanung für Abteilungen – Teamkalender, Genehmigungen, Dienste und ein lückenloses Protokoll.**

[![CI](https://github.com/mcjmb6kfg8-ai/urlaubsplanung/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/mcjmb6kfg8-ai/urlaubsplanung/actions/workflows/ci.yml)
[![Secret-Scan](https://github.com/mcjmb6kfg8-ai/urlaubsplanung/actions/workflows/secret-scan.yml/badge.svg?branch=main)](https://github.com/mcjmb6kfg8-ai/urlaubsplanung/actions/workflows/secret-scan.yml)
[![Release](https://img.shields.io/github/v/release/mcjmb6kfg8-ai/urlaubsplanung?label=release)](https://github.com/mcjmb6kfg8-ai/urlaubsplanung/releases/latest)
![Python](https://img.shields.io/badge/Python-3.9%E2%80%933.13-3776AB?logo=python&logoColor=white)
![SQLite](https://img.shields.io/badge/Datenbank-SQLite-003B57?logo=sqlite)
[![Lizenz: MIT](https://img.shields.io/badge/Lizenz-MIT-blue)](LICENSE)
[![Live-Demo](https://img.shields.io/badge/Live--Demo-im_Browser_testen-c4121a)](https://mcjmb6kfg8-ai.github.io/urlaubsplanung/)

**[▶️ Live-Demo](https://mcjmb6kfg8-ai.github.io/urlaubsplanung/)** · **[⬇️ Download](https://github.com/mcjmb6kfg8-ai/urlaubsplanung/releases/latest)** · **[🚀 Schnellstart](#schnellstart)** · **[🖥️ Windows Server](docs/installation-windows-server.md)** · **[📝 Changelog](CHANGELOG.md)**

<img src="docs/images/kalender.png" alt="Teamkalender mit Urlaub, Rufbereitschaft, Projektterminen und Anwesenheitszeile" width="900">

</div>

> [!WARNING]
> **Projekt in Entwicklung – Nutzung auf eigene Verantwortung, keine Gewähr.**
> Die Software wird kostenlos und ohne geschäftliche Absichten bereitgestellt. Es gibt keine Zusage, dass sie fehlerfrei, sicher oder für einen bestimmten Zweck geeignet ist, und keinen Anspruch auf Support oder Updates. Wer sie produktiv einsetzt, ist als Betreiber für Prüfung, sicheren Betrieb, Datensicherung und Datenschutz selbst verantwortlich. Sicherheitslücken bitte wie in [SECURITY.md](SECURITY.md) beschrieben melden.

---

## Live-Demo

**[Demo öffnen](https://mcjmb6kfg8-ai.github.io/urlaubsplanung/)** – ohne Installation und ohne Anmeldung ausprobieren.

Die Demo ist die echte Anwendung: Das Python-Backend aus `src/` läuft per [Pyodide](https://pyodide.org) (WebAssembly) direkt im Browser, mit Demo-Team und Beispieldaten. Über die Leiste oben wechselst du zwischen **Teamleitung**, **Mitarbeiter** und **Administration**. Jeder Besucher hat seine eigene Kopie; es werden keine Daten an einen Server gesendet, Neuladen setzt alles zurück. Nicht verfügbar sind nur serverseitige Dinge wie AD-Anmeldung und Sicherungen.

---

## Funktionen

- **Teamkalender**: eine Zeile pro Person, 1–3 Monate, Wochenenden und Feiertage markiert, Ferien- und Projekttermine als Band darüber. Zeitraum mit der Maus ziehen = neuer Eintrag.
- **Eintragsarten**: Urlaub geplant/genehmigt, Nicht verfügbar, Berufsschule, Schulung, Zeitausgleich, Betriebsdienst, Rufbereitschaft, Wochenendeinsatz, Fusion – beliebig erweiterbar, je Art mit eigener Zählweise und Rechten.
- **Genehmigungen**: Urlaubsanträge mit Hinweis, wer sonst fehlt und ob die **Mindestbesetzung** hält.
- **Übersicht**: Urlaubskonto (nur Teamleitung), Dienste je Art, **Wochenenddienste pro Wochenende** mit Warnung ab dem 5. Wochenende im Quartal (einstellbar). CSV-Export.
- **Protokoll**: jede Änderung mit Benutzer, Zeit, IP und Vorher/Nachher – per Datenbank-Trigger gegen Ändern und Löschen geschützt.
- **Kalender**: Import von ICS/CSV (z. B. Schulferien), gesetzliche Feiertage aller Bundesländer, eigene Kalender mit manuellen Terminen.
- **Anmeldung**: lokale Konten und Active Directory (LDAPS), optional Windows-SSO über IIS; Rollen aus AD-Gruppen.
- **Betrieb**: eine SQLite-Datei, Sicherung im laufenden Betrieb, Install-/Update-/Uninstall-Skripte für Windows Server.

<details>
<summary><b>Weitere Screenshots</b></summary>

**3-Monatsansicht**
<img src="docs/images/kalender-3-monate.png" alt="Kalender über drei Monate" width="900">

**Offene Anträge**
<img src="docs/images/antraege.png" alt="Anträge mit Besetzungsprüfung" width="900">

**Übersicht mit Wochenenddiensten je Quartal**
<img src="docs/images/uebersicht.png" alt="Jahresübersicht" width="900">

</details>

---

## Schnellstart

Voraussetzung: **Python 3.9 oder neuer**.

**macOS / Linux**
```bash
git clone https://github.com/mcjmb6kfg8-ai/urlaubsplanung.git
cd urlaubsplanung
sh start.sh --demo
```

**Windows (zum Ausprobieren)**
```powershell
git clone https://github.com/mcjmb6kfg8-ai/urlaubsplanung.git
cd urlaubsplanung
powershell -ExecutionPolicy Bypass -File .\start.ps1 -Demo
```

Dann **http://localhost:8080** öffnen.

- Erste Anmeldung: Benutzer `admin`, das Startpasswort steht in der Konsole und in `data/admin-startpasswort.txt` (muss beim ersten Login geändert werden).
- `--demo` / `-Demo` legt ein Beispielteam an (`demo.becker` = Teamleitung, `demo.weber` = Mitarbeiter, Passwort `Demo-2026!`). Für echten Betrieb weglassen.

Ohne Git: das ZIP der [neuesten Version](https://github.com/mcjmb6kfg8-ai/urlaubsplanung/releases/latest) herunterladen und entpacken.

## Installation auf Windows Server

Empfohlener Aufbau: **IIS** (HTTPS, optional Windows-SSO) als Reverse Proxy vor der App, die als Aufgabe beim Systemstart unter einem gMSA läuft.

```powershell
# im entpackten Release-Ordner, als Administrator
.\deploy\Install-Urlaubsplanung.ps1 -ServiceAccount 'FIRMA\gmsa_urlaub$' `
    -WheelPath ..\Urlaubsplanung-0.1.0-wheels-win_amd64-py313.zip `
    -BackupPath E:\Backup\Urlaubsplanung `
    -IisHostName urlaub.firma.local -CertificateThumbprint <THUMBPRINT> -EnableSso
```

| Skript | Zweck |
|---|---|
| `deploy/Install-Urlaubsplanung.ps1` | Erstinstallation inkl. Python-Umgebung, Rechten, Aufgabe, Sicherung, IIS |
| `deploy/Update-Urlaubsplanung.ps1` | Neue Version einspielen – mit Datenbanksicherung und automatischem Rollback |
| `deploy/Uninstall-Urlaubsplanung.ps1` | Entfernen; Daten bleiben ohne `-RemoveData` erhalten |

Alle Parameter: `Get-Help .\deploy\Install-Urlaubsplanung.ps1 -Detailed`.
Anforderungen, manuelle Schritte und Hintergründe: **[docs/installation-windows-server.md](docs/installation-windows-server.md)**.

Für Server ohne Internetzugang liegt jedem Release ein ZIP mit allen Python-Paketen bei (`…-wheels-win_amd64-py313.zip`).

## Rollen

| | Mitarbeiter/in | Teamleitung | Administration |
|---|:-:|:-:|:-:|
| Kalender aller sehen | ✓ | ✓ | ✓ |
| Eigene Einträge, Urlaub beantragen | ✓ | ✓ | ✓ |
| Einträge für andere, Dienste planen | – | ✓ | ✓ |
| Urlaub genehmigen/ablehnen | – | ✓ | ✓ |
| Urlaubszahlen in der Übersicht | – | ✓ | ✓ |
| Termine in eigenen Kalendern | – | ✓ | ✓ |
| Protokoll | eigene Vorgänge | alles | alles |
| Benutzer, Eintragsarten, Kalender, Einstellungen | – | – | ✓ |

## Konfiguration

`config.ini` (wird beim ersten Start aus [`config.example.ini`](config.example.ini) erzeugt):

| Abschnitt | Wichtige Schlüssel |
|---|---|
| `[app]` | `host`, `port`, `secure_cookies` (bei HTTPS), `behind_proxy` (hinter IIS) |
| `[ldap]` | `enabled`, `server` (LDAPS), `upn_suffix`, `base_dn`, `admin_group`, `teamleiter_group`, `required_group` |
| `[sso]` | `enabled`, `header` – nur hinter IIS mit Windows-Authentifizierung |

In der Oberfläche (*Verwaltung → Einstellungen*): Titel, Mindestbesetzung, Grenze für Wochenenddienste pro Quartal, Bundesland.

## Daten & Sicherung

Alles Veränderliche liegt in `data/` (Datenbank, Sitzungsschlüssel) und `config.ini` – beides steht in der `.gitignore`.

```bash
python src/app.py --backup /pfad/zum/ordner --keep 30   # konsistente Kopie, auch im laufenden Betrieb
```

## Entwicklung

```bash
python -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt -r requirements-dev.txt
python -m pytest            # Tests
python src/app.py --demo    # Entwicklungsserver mit Demo-Daten
```

Aufbau:

```
src/            Anwendung (Flask, SQLite) – app.py, Logik, Templates, static/
tests/          pytest-Suite (API-Szenarien und Logik)
deploy/         PowerShell-Skripte und web.config für Windows Server
docs/           Installationsanleitung, Screenshots
demo/           Live-Demo: Pyodide-Start, Build-Skript, Smoke-Test
.github/        CI, Secret-Scan, CodeQL, Releases, Dependabot
```

Beiträge sind willkommen – siehe [CONTRIBUTING.md](CONTRIBUTING.md). Releases: [RELEASING.md](RELEASING.md).

## Sicherheit

Sicherheitslücken bitte **nicht** als Issue, sondern vertraulich melden – siehe [SECURITY.md](SECURITY.md).

Die Anwendung verarbeitet personenbezogene Abwesenheitsdaten und protokolliert Änderungen mit Benutzer und IP. Vor dem produktiven Einsatz sollten Datenschutz und ggf. Personal- bzw. Betriebsrat einbezogen werden.

## Lizenz

[MIT](LICENSE)
