# Installation auf Windows Server

```
Browser ──HTTPS 443──▶ IIS (Zertifikat, optional Windows-Authentifizierung)
                         │  URL Rewrite + ARR (Reverse Proxy)
                         ▼
                       Python/Waitress auf 127.0.0.1:8080  (Aufgabe beim Systemstart, gMSA)
                         ▼
                       <Installationsordner>\data\urlaubsplaner.db  (SQLite)
```

## Anforderungen

| Bereich | Anforderung |
|---|---|
| Betriebssystem | Windows Server 2019, 2022 oder 2025; Windows PowerShell 5.1 |
| Ressourcen | 2 vCPU, 2–4 GB RAM, 1 GB Plattenplatz |
| Python | 3.12 oder 3.13 (x64), **für alle Benutzer** installiert (z. B. `C:\Program Files\Python313`) |
| Python-Pakete | flask, waitress, ldap3 – ohne Internet: `Urlaubsplanung-<Version>-wheels-win_amd64-py313.zip` aus dem Release |
| IIS (optional, empfohlen) | Rollen *Web-Server*, *Windows-Authentifizierung* (nur für SSO); **URL Rewrite 2.1** und **Application Request Routing 3.0** |
| Zertifikat/DNS | Serverzertifikat der internen CA in `Cert:\LocalMachine\My`, DNS-Eintrag z. B. `urlaub.firma.local` |
| Dienstkonto | gMSA (`FIRMA\gmsa_urlaub$`, Recht *Anmelden als Batchauftrag*) oder ein eingebautes Konto wie `NT AUTHORITY\NETWORK SERVICE` |
| Netz | eingehend nur 443; für AD-Login mit Passwort LDAPS (636) zum Domain Controller |

## Installation mit Skript

1. Python installieren:
   ```powershell
   .\python-3.13.x-amd64.exe /quiet InstallAllUsers=1 PrependPath=0 Include_test=0 TargetDir="C:\Program Files\Python313"
   ```
2. Release-ZIP und Wheels-ZIP herunterladen, Prüfsummen mit `Get-FileHash` gegen `…SHA256SUMS.txt` vergleichen, ZIP entpacken.
3. PowerShell **als Administrator** im entpackten Ordner:
   ```powershell
   .\deploy\Install-Urlaubsplanung.ps1 `
       -InstallPath D:\Apps\Urlaubsplanung `
       -ServiceAccount 'FIRMA\gmsa_urlaub$' `
       -WheelPath ..\Urlaubsplanung-0.1.0-wheels-win_amd64-py313.zip `
       -BackupPath E:\Backup\Urlaubsplanung `
       -IisHostName urlaub.firma.local -CertificateThumbprint <THUMBPRINT> -EnableSso
   ```
   Mit `-WhatIf` lässt sich vorher prüfen, was passieren würde.

Das Skript
- prüft Adminrechte, Python-Version, Port, Zertifikat und Dienstkonto,
- kopiert die Programmdateien, legt `.venv` an und installiert die Pakete (offline mit `-WheelPath`),
- erzeugt `config.ini` (`host = 127.0.0.1`, mit IIS zusätzlich `behind_proxy` und `secure_cookies`, mit SSO `[sso]`),
- legt Datenbank und `admin`-Konto an und zeigt das Startpasswort,
- gibt dem Dienstkonto Lesen auf den Programmordner und Ändern auf `data\`,
- registriert die Aufgabe **Urlaubsplanung** (beim Systemstart, Neustart bei Absturz) und prüft, ob die App antwortet,
- optional: Aufgabe **Urlaubsplanung-Sicherung** (täglich 02:15, `-BackupKeep` Sicherungen),
- optional: IIS-Site mit HTTPS-Bindung, Proxy-Regel aus `deploy/web.config`, Windows-Authentifizierung.

AD-Anmeldung per Passwort wird danach in `config.ini`, Abschnitt `[ldap]`, eingetragen (siehe README) und die Aufgabe neu gestartet:
```powershell
Stop-ScheduledTask Urlaubsplanung; Start-ScheduledTask Urlaubsplanung
```

## Update

```powershell
# im entpackten Ordner der NEUEN Version, als Administrator
.\deploy\Update-Urlaubsplanung.ps1 -InstallPath D:\Apps\Urlaubsplanung -WheelPath ..\Urlaubsplanung-<Version>-wheels-win_amd64-py313.zip
```

Ablauf: Datenbank nach `data\vor-update\` sichern → bisherigen Stand nach `.previous\` → Aufgabe stoppen → Dateien und Pakete aktualisieren → Aufgabe starten → Funktionsprüfung. Antwortet die neue Version nicht, wird automatisch zurückgerollt. `data\` und `config.ini` werden nie überschrieben.

## Deinstallation

```powershell
.\deploy\Uninstall-Urlaubsplanung.ps1 -InstallPath D:\Apps\Urlaubsplanung -RemoveIisSite
```

Ohne `-RemoveData` bleiben `data\` und `config.ini` erhalten. Mit `-RemoveData` wird vorher eine letzte Sicherung neben den Installationsordner geschrieben.

## Manuelle Einrichtung (ohne Skript)

<details>
<summary>Schritte im Einzelnen</summary>

```powershell
$App = 'D:\Apps\Urlaubsplanung'
$Svc = 'FIRMA\gmsa_urlaub$'

# Programm & Pakete
& 'C:\Program Files\Python313\python.exe' -m venv "$App\.venv"
& "$App\.venv\Scripts\python.exe" -m pip install --no-index --find-links .\wheels -r "$App\requirements.txt"
Copy-Item "$App\config.example.ini" "$App\config.ini"   # host, port, behind_proxy, secure_cookies anpassen
& "$App\.venv\Scripts\python.exe" "$App\src\app.py" --init

# Rechte
icacls $App /grant "${Svc}:(OI)(CI)RX" /T
icacls "$App\data" /grant "${Svc}:(OI)(CI)M" /T

# Aufgabe
$action    = New-ScheduledTaskAction -Execute "$App\.venv\Scripts\python.exe" -Argument 'src\app.py' -WorkingDirectory $App
$trigger   = New-ScheduledTaskTrigger -AtStartup
$settings  = New-ScheduledTaskSettingsSet -ExecutionTimeLimit ([TimeSpan]::Zero) -RestartCount 999 -RestartInterval (New-TimeSpan -Minutes 1)
$principal = New-ScheduledTaskPrincipal -UserId $Svc -LogonType Password
Register-ScheduledTask -TaskName Urlaubsplanung -Action $action -Trigger $trigger -Settings $settings -Principal $principal

# IIS
Set-WebConfigurationProperty -PSPath 'MACHINE/WEBROOT/APPHOST' -Filter 'system.webServer/proxy' -Name enabled -Value $true
Set-WebConfigurationProperty -PSPath 'MACHINE/WEBROOT/APPHOST' -Filter 'system.webServer/proxy' -Name includePortInXForwardedFor -Value $false
foreach ($v in 'HTTP_X_FORWARDED_PROTO', 'HTTP_X_REMOTE_USER') {
    Add-WebConfigurationProperty -PSPath 'MACHINE/WEBROOT/APPHOST' -Filter 'system.webServer/rewrite/allowedServerVariables' -Name '.' -Value @{ name = $v }
}
New-Item -ItemType Directory "$App\iis" | Out-Null
Copy-Item "$App\deploy\web.config" "$App\iis\web.config"
New-Website -Name Urlaubsplanung -PhysicalPath "$App\iis" -Port 443 -Ssl -HostHeader urlaub.firma.local -SslFlags 1
(Get-WebBinding -Name Urlaubsplanung -Protocol https).AddSslCertificate('<THUMBPRINT>', 'My')
```

</details>

## Sicherheitshinweise

- Die App lauscht nur auf `127.0.0.1`. Port 8080 darf **nicht** von außen erreichbar sein, sonst ließe sich der SSO-Header fälschen. Die IIS-Regel überschreibt einen vom Browser mitgeschickten Header gleichen Namens.
- `data\` enthält Datenbank und `secret.key` – nur Administratoren und das Dienstkonto dürfen darauf zugreifen.
- `config.ini` und `data\secret.key` einmalig mitsichern; die Datenbank sichert die Sicherungsaufgabe.
