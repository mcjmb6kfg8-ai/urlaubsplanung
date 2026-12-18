<#
.DESCRIPTION
    Installiert die Urlaubsplanung auf einem Windows Server:
      - Programmdateien nach -InstallPath, virtuelle Python-Umgebung, Pakete (online oder offline)
      - config.ini aus der Vorlage, Rechte für das Dienstkonto
      - Datenbank und Admin-Konto anlegen (Startpasswort wird angezeigt)
      - Aufgabe in der Aufgabenplanung, die die App beim Systemstart startet und bei Absturz neu startet
      - optional: tägliche Sicherung und IIS-Site als HTTPS-Reverse-Proxy (inkl. Windows-SSO)

    Für ein bestehendes System stattdessen Update-Urlaubsplanung.ps1 verwenden.

.PARAMETER InstallPath
    Zielordner. Standard: C:\Apps\Urlaubsplanung

.PARAMETER SourcePath
    Ordner mit den Programmdateien (entpacktes Release-ZIP). Standard: der Ordner über deploy\.

.PARAMETER PythonPath
    Pfad zu python.exe (ab 3.9). Ohne Angabe wird unter "C:\Program Files\Python3*" gesucht.

.PARAMETER WheelPath
    Offline-Pakete: Ordner oder ZIP (Release-Datei Urlaubsplanung-<Version>-wheels-win_amd64-py313.zip).
    Ohne Angabe lädt pip die Pakete aus dem Internet.

.PARAMETER ServiceAccount
    Konto, unter dem die App läuft: gMSA (DOMAIN\name$, empfohlen) oder ein eingebautes Dienstkonto.
    Standard: NT AUTHORITY\NETWORK SERVICE

.PARAMETER Port
    Lokaler Port der App (nur auf 127.0.0.1 erreichbar). Standard: 8080

.PARAMETER TaskName
    Name der Aufgabe in der Aufgabenplanung. Standard: Urlaubsplanung

.PARAMETER BackupPath
    Ordner für die tägliche Sicherung (02:15 Uhr). Ohne Angabe wird keine Sicherungsaufgabe angelegt.

.PARAMETER BackupKeep
    Anzahl aufbewahrter Sicherungen. Standard: 30

.PARAMETER IisHostName
    Hostname für die IIS-Site, z. B. urlaub.firma.local. Erfordert URL Rewrite und ARR.

.PARAMETER CertificateThumbprint
    Thumbprint des Serverzertifikats in Cert:\LocalMachine\My (Pflicht mit -IisHostName).

.PARAMETER EnableSso
    Windows-Anmeldung über IIS aktivieren (Windows-Authentifizierung an, anonym aus).

.EXAMPLE
    .\Install-Urlaubsplanung.ps1 -ServiceAccount 'FIRMA\gmsa_urlaub$' -WheelPath D:\Install\Urlaubsplanung-0.1.0-wheels-win_amd64-py313.zip

.EXAMPLE
    .\Install-Urlaubsplanung.ps1 -ServiceAccount 'FIRMA\gmsa_urlaub$' -BackupPath E:\Backup\Urlaubsplanung `
        -IisHostName urlaub.firma.local -CertificateThumbprint 0123ABCD... -EnableSso
#>
[CmdletBinding(SupportsShouldProcess)]
param(
    [string]$InstallPath = 'C:\Apps\Urlaubsplanung',
    [string]$SourcePath = (Split-Path -Parent $PSScriptRoot),
    [string]$PythonPath,
    [string]$WheelPath,
    [string]$ServiceAccount = 'NT AUTHORITY\NETWORK SERVICE',
    [ValidateRange(1024, 65535)][int]$Port = 8080,
    [string]$TaskName = 'Urlaubsplanung',
    [string]$BackupPath,
    [ValidateRange(1, 3650)][int]$BackupKeep = 30,
    [string]$IisHostName,
    [string]$CertificateThumbprint,
    [switch]$EnableSso
)

$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot 'Common.ps1')

# ---------------------------------------------------------------------------- Vorprüfung
Write-Step 'Vorprüfung'
Assert-Administrator
$SourcePath = (Resolve-Path $SourcePath).Path
if (-not (Test-Path (Join-Path $SourcePath 'src\app.py'))) {
    throw "In '$SourcePath' wurde src\app.py nicht gefunden. -SourcePath auf den entpackten Release-Ordner setzen."
}
if (Test-Path (Join-Path $InstallPath 'src\app.py')) {
    throw "In '$InstallPath' ist die Urlaubsplanung bereits installiert. Für eine neue Version Update-Urlaubsplanung.ps1 verwenden."
}
if ($IisHostName -and -not $CertificateThumbprint) { throw '-IisHostName erfordert -CertificateThumbprint.' }
if ($EnableSso -and -not $IisHostName) { throw '-EnableSso funktioniert nur zusammen mit der IIS-Site (-IisHostName).' }
if ($CertificateThumbprint -and -not (Test-Path "Cert:\LocalMachine\My\$CertificateThumbprint")) {
    throw "Zertifikat $CertificateThumbprint nicht in Cert:\LocalMachine\My gefunden."
}
if (Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue) {
    throw "Port $Port ist bereits belegt. Mit -Port einen freien Port wählen."
}
if ($WheelPath -and -not (Test-Path $WheelPath)) { throw "Offline-Pakete '$WheelPath' nicht gefunden." }
$principal = New-TaskPrincipalFor -Account $ServiceAccount
$python = Find-Python -PythonPath $PythonPath
Write-Host "Python $($python.Version): $($python.Path)"
Write-Host "Version der Urlaubsplanung: $(Get-AppVersion -InstallPath $SourcePath)"

if (-not $PSCmdlet.ShouldProcess($InstallPath, 'Urlaubsplanung installieren')) { return }

# ---------------------------------------------------------------------------- Dateien & Python
Write-Step "Programmdateien nach $InstallPath kopieren"
New-Item -ItemType Directory -Path $InstallPath -Force | Out-Null
Copy-AppFiles -Source $SourcePath -Destination $InstallPath

Write-Step 'Virtuelle Python-Umgebung und Pakete'
Invoke-Native -FilePath $python.Path -ArgumentList @('-m', 'venv', (Join-Path $InstallPath '.venv'))
Install-Requirements -InstallPath $InstallPath -WheelPath $WheelPath
$venvPython = Join-Path $InstallPath '.venv\Scripts\python.exe'

# ---------------------------------------------------------------------------- Konfiguration
Write-Step 'config.ini'
$config = Join-Path $InstallPath 'config.ini'
Copy-Item (Join-Path $InstallPath 'config.example.ini') $config
Set-IniValue -Path $config -Section 'app' -Key 'host' -Value '127.0.0.1'
Set-IniValue -Path $config -Section 'app' -Key 'port' -Value "$Port"
if ($IisHostName) {
    Set-IniValue -Path $config -Section 'app' -Key 'behind_proxy' -Value 'true'
    Set-IniValue -Path $config -Section 'app' -Key 'secure_cookies' -Value 'true'
}
if ($EnableSso) {
    Set-IniValue -Path $config -Section 'sso' -Key 'enabled' -Value 'true'
    Set-IniValue -Path $config -Section 'sso' -Key 'header' -Value 'X-Remote-User'
}
Write-Host "Angelegt: $config  (AD-Anmeldung im Abschnitt [ldap] bei Bedarf nachtragen)"

# ---------------------------------------------------------------------------- Datenbank & Rechte
Write-Step 'Datenbank und Admin-Konto anlegen'
Invoke-Native -FilePath $venvPython -ArgumentList @('src\app.py', '--init') -WorkingDirectory $InstallPath
$pwFile = Join-Path $InstallPath 'data\admin-startpasswort.txt'

Write-Step "Rechte für $ServiceAccount"
Grant-FolderAccess -Path $InstallPath -Account $ServiceAccount -Right RX
Grant-FolderAccess -Path (Join-Path $InstallPath 'data') -Account $ServiceAccount -Right M

# ---------------------------------------------------------------------------- Aufgabe beim Systemstart
Write-Step "Aufgabe '$TaskName' registrieren"
$action = New-ScheduledTaskAction -Execute $venvPython -Argument 'src\app.py' -WorkingDirectory $InstallPath
$trigger = New-ScheduledTaskTrigger -AtStartup
$settings = New-ScheduledTaskSettingsSet -ExecutionTimeLimit ([TimeSpan]::Zero) -RestartCount 999 `
    -RestartInterval (New-TimeSpan -Minutes 1) -StartWhenAvailable -MultipleInstances IgnoreNew
Register-ScheduledTask -TaskName $TaskName -Action $action -Trigger $trigger -Settings $settings -Principal $principal `
    -Description 'Urlaubsplanung (Python/Waitress auf 127.0.0.1)' -Force | Out-Null
Start-ScheduledTask -TaskName $TaskName
if (-not (Wait-AppHealthy -Port $Port)) {
    throw "Die App antwortet nicht auf http://127.0.0.1:$Port. Status der Aufgabe '$TaskName' und Ereignisanzeige prüfen."
}
Write-Host "Läuft: http://127.0.0.1:$Port" -ForegroundColor Green

# ---------------------------------------------------------------------------- Sicherung
if ($BackupPath) {
    Write-Step "Tägliche Sicherung nach $BackupPath"
    New-Item -ItemType Directory -Path $BackupPath -Force | Out-Null
    Grant-FolderAccess -Path $BackupPath -Account $ServiceAccount -Right M
    $backupAction = New-ScheduledTaskAction -Execute $venvPython -WorkingDirectory $InstallPath `
        -Argument "src\app.py --backup `"$BackupPath`" --keep $BackupKeep"
    $backupTrigger = New-ScheduledTaskTrigger -Daily -At '02:15'
    Register-ScheduledTask -TaskName "$TaskName-Sicherung" -Action $backupAction -Trigger $backupTrigger `
        -Principal (New-TaskPrincipalFor -Account $ServiceAccount) -Description 'Tägliche Sicherung der Urlaubsplanung' -Force | Out-Null
    Start-ScheduledTask -TaskName "$TaskName-Sicherung"
    Write-Host "Aufgabe '$TaskName-Sicherung' angelegt (täglich 02:15, $BackupKeep Sicherungen), erste Sicherung gestartet."
}

# ---------------------------------------------------------------------------- IIS
if ($IisHostName) {
    Write-Step "IIS-Site für https://$IisHostName"
    Import-Module WebAdministration
    $modules = (Get-WebGlobalModule).Name
    if ($modules -notcontains 'RewriteModule' -or $modules -notcontains 'ApplicationRequestRouting') {
        throw 'URL Rewrite 2.1 und Application Request Routing 3.0 müssen installiert sein (Downloads von Microsoft).'
    }
    $psPath = 'MACHINE/WEBROOT/APPHOST'
    Set-WebConfigurationProperty -PSPath $psPath -Filter 'system.webServer/proxy' -Name 'enabled' -Value $true
    Set-WebConfigurationProperty -PSPath $psPath -Filter 'system.webServer/proxy' -Name 'includePortInXForwardedFor' -Value $false
    $allowed = (Get-WebConfiguration -PSPath $psPath -Filter 'system.webServer/rewrite/allowedServerVariables/add').name
    foreach ($variable in 'HTTP_X_FORWARDED_PROTO', 'HTTP_X_REMOTE_USER') {
        if ($allowed -notcontains $variable) {
            Add-WebConfigurationProperty -PSPath $psPath -Filter 'system.webServer/rewrite/allowedServerVariables' -Name '.' -Value @{ name = $variable }
        }
    }

    $sitePath = Join-Path $InstallPath 'iis'
    New-Item -ItemType Directory -Path $sitePath -Force | Out-Null
    $webConfig = [System.IO.File]::ReadAllText((Join-Path $InstallPath 'deploy\web.config'))
    $webConfig = $webConfig.Replace('http://127.0.0.1:8080/', "http://127.0.0.1:$Port/")
    [System.IO.File]::WriteAllText((Join-Path $sitePath 'web.config'), $webConfig, (New-Object System.Text.UTF8Encoding($false)))

    $siteName = 'Urlaubsplanung'
    if (Get-Website -Name $siteName) { throw "Eine IIS-Site '$siteName' existiert bereits." }
    New-Website -Name $siteName -PhysicalPath $sitePath -Port 443 -Ssl -HostHeader $IisHostName -SslFlags 1 | Out-Null
    (Get-WebBinding -Name $siteName -Protocol https).AddSslCertificate($CertificateThumbprint, 'My')

    if ($EnableSso) {
        Set-WebConfigurationProperty -PSPath $psPath -Location $siteName -Filter 'system.webServer/security/authentication/windowsAuthentication' -Name 'enabled' -Value $true
        Set-WebConfigurationProperty -PSPath $psPath -Location $siteName -Filter 'system.webServer/security/authentication/anonymousAuthentication' -Name 'enabled' -Value $false
        Write-Host 'Windows-Authentifizierung aktiv. Benutzer müssen in der App mit gleichem Anmeldenamen angelegt sein.'
    }
    Write-Host "IIS-Site '$siteName' angelegt: https://$IisHostName" -ForegroundColor Green
}

# ---------------------------------------------------------------------------- Abschluss
Write-Step 'Fertig'
if (Test-Path $pwFile) {
    Write-Host 'Erste Anmeldung:' -ForegroundColor Yellow
    Get-Content $pwFile | Select-Object -First 2 | ForEach-Object { Write-Host "  $_" -ForegroundColor Yellow }
    Write-Host "  (steht auch in $pwFile – wird nach dem Passwortwechsel gelöscht)"
}
if ($IisHostName) { Write-Host "Aufruf: https://$IisHostName" } else { Write-Host "Aufruf (nur auf diesem Server): http://127.0.0.1:$Port" }
