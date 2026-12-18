# Release erstellen

Releases baut GitHub Actions automatisch, sobald ein Versions-Tag gepusht wird.

1. **Version festlegen** nach [Semantic Versioning](https://semver.org/lang/de/): `MAJOR.MINOR.PATCH`.
   Einzige Quelle ist `src/version.py`.
2. **CHANGELOG.md** aktualisieren: Einträge aus *[Unreleased]* unter eine neue Überschrift
   `## [x.y.z] - JJJJ-MM-TT` verschieben und die Links am Dateiende ergänzen.
3. **Lokal prüfen:** `python -m pytest`
4. **Committen und taggen:**
   ```bash
   git commit -am "Release x.y.z"
   git tag vx.y.z
   git push origin main vx.y.z
   ```
5. Der Workflow **Release** führt die Tests aus, prüft, dass Tag und `src/version.py` übereinstimmen, und
   veröffentlicht das Release mit:

   | Datei | Inhalt |
   |---|---|
   | `Urlaubsplanung-x.y.z.zip` | Programm, Skripte, Doku (ohne Tests und GitHub-Dateien) |
   | `Urlaubsplanung-x.y.z-wheels-win_amd64-py313.zip` | Python-Pakete für Server ohne Internet |
   | `Urlaubsplanung-x.y.z.SHA256SUMS.txt` | Prüfsummen beider ZIPs |

   Die Release-Notizen stammen aus dem passenden Abschnitt im CHANGELOG.

Prüfen nach dem Download (Windows):
```powershell
Get-FileHash .\Urlaubsplanung-x.y.z.zip -Algorithm SHA256   # mit SHA256SUMS vergleichen
```
