# Sicherheitsrichtlinie

Die Urlaubsplanung verarbeitet personenbezogene Abwesenheitsdaten und Zugangsdaten. Hinweise auf Sicherheitslücken sind ausdrücklich willkommen.

## Eine Lücke melden

**Bitte über GitHubs vertrauliche Meldung:** [Sicherheitslücke melden](https://github.com/mcjmb6kfg8-ai/urlaubsplanung/security/advisories/new).

Diese Meldung bleibt privat, bis ein Advisory veröffentlicht wird. Eine vermutete Lücke gehört **nicht** in ein öffentliches Issue, einen Pull Request oder eine Diskussion.

Hilfreich sind:

- betroffene Version (Benutzermenü bzw. `python src/app.py --version`) oder Commit
- Betriebsart: lokal gestartet oder Windows Server hinter IIS, mit oder ohne AD/SSO
- was ein Angreifer erreicht – nicht nur, was sich falsch verhält
- die kürzeste Reproduktion (Request, Konfigurationsausschnitt, Schritte)

Bitte keine echten Personendaten, Passwörter oder internen Servernamen mitschicken.

Das Projekt wird von einer Person betreut. Eine erste Rückmeldung erfolgt in der Regel innerhalb von **7 Tagen**, eine Einschätzung innerhalb von **30 Tagen**. Bestätigte Lücken werden im nächsten Release behoben und im [CHANGELOG](CHANGELOG.md) vermerkt.

## Unterstützte Versionen

| Version | Unterstützt |
|---|---|
| neuestes Release | ja |
| ältere Versionen | nein – bitte zuerst aktualisieren |

## Was in den Rahmen fällt

- Umgehen der Anmeldung oder der Rollen (z. B. Mitarbeitende sehen Urlaubszahlen anderer oder genehmigen Urlaub)
- Verändern oder Löschen von Protokolleinträgen
- Cross-Site-Scripting, CSRF, Injection
- Preisgabe von `data/`-Inhalten, Sitzungsschlüssel oder Passwort-Hashes

## Was nicht in den Rahmen fällt

- Betrieb ohne HTTPS oder mit von außen erreichbarem App-Port entgegen der [Installationsanleitung](docs/installation-windows-server.md)
- Angriffe, die bereits Administratorrechte auf dem Server voraussetzen
- Die öffentlich dokumentierten Demo-Passwörter des `--demo`-Modus
