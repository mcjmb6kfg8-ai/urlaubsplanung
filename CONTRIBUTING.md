# Mitmachen

Danke für das Interesse! Fehlerberichte, Ideen und Pull Requests sind willkommen.

## Fehler und Ideen

Über die [Issue-Vorlagen](https://github.com/mcjmb6kfg8-ai/urlaubsplanung/issues/new/choose). Sicherheitslücken bitte vertraulich melden, siehe [SECURITY.md](SECURITY.md).

## Entwicklungsumgebung

```bash
python -m venv .venv
. .venv/bin/activate            # Windows: .venv\Scripts\Activate.ps1
pip install -r requirements.txt -r requirements-dev.txt
python src/app.py --demo        # http://localhost:8080
python -m pytest                # alle Tests
```

## Live-Demo lokal bauen

```bash
npm pack pyodide@314.0.8 && tar -xzf pyodide-314.0.8.tgz
python demo/build.py --pyodide package --out _site
node demo/smoke-test.mjs _site
python -m http.server -d _site 8000     # http://localhost:8000
```

## Pull Requests

- Von `main` abzweigen, ein Thema pro Pull Request.
- Jede Verhaltensänderung braucht passende Tests in `tests/`.
- Der Code muss mit **Python 3.9** laufen (Python von macOS) – die CI prüft 3.9 und 3.13.
- Oberflächentexte sind Deutsch; im Code bitte keine typografischen Anführungszeichen in PowerShell-Strings.
- PowerShell-Skripte müssen unter **Windows PowerShell 5.1** laufen (UTF-8 mit BOM, CRLF – regelt `.gitattributes`).
- **Keine echten Daten:** keine Personennamen, Passwörter, Servernamen oder AD-Gruppen in Code, Tests, Screenshots oder Issues.
- Änderungen unter *[Unreleased]* in [CHANGELOG.md](CHANGELOG.md) eintragen.

## Aufbau

| Datei | Inhalt |
|---|---|
| `src/app.py` | Flask-App: Routen, Rechte, Protokollierung, Kommandozeile |
| `src/db.py` | Schema, Grunddaten, Protokoll-Funktion |
| `src/logic.py` | Tageszählung, Besetzung, Wochenenden, Statistik |
| `src/kalender.py` | ICS/CSV-Import, Feiertagsberechnung |
| `src/auth.py` | Passwörter, AD (LDAP), Sperre nach Fehlversuchen |
| `src/static/app.js` | Oberfläche (ohne Framework) |
| `deploy/` | Installations-, Update- und Deinstallationsskripte |
| `demo/` | Live-Demo: `demo_boot.py` (Start im Browser), `demo.js` (Umleitung der API-Aufrufe), `build.py` |
