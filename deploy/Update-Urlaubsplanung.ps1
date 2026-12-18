<#
.DESCRIPTION
    Aktualisiert eine bestehende Installation der Urlaubsplanung:
      1. Sicherung der Datenbank nach data\vor-update\ (die letzten 5 bleiben erhalten)
      2. aktuelle Programmdateien nach .previous\ sichern
      3. Aufgabe stoppen, neue Programmdateien kopieren, Pakete aktualisieren, Aufgabe starten
      4. Funktionsprüfung – schlägt sie fehl, wird automatisch auf den vorherigen Stand zurückgerollt

    data\ (Datenbank, Schlüssel) und config.ini werden nie überschrieben.

.PARAMETER InstallPath
    Installationsordner. Standard: C:\Apps\Urlaubsplanung

.PARAMETER SourcePath
    Ordner mit der neuen Version (entpacktes Release-ZIP). Standard: der Ordner über deploy\.

.PARAMETER WheelPath
    Offline-Pakete der neuen Version (Ordner oder ZIP). Ohne Angabe lädt pip aus dem Internet.

.PARAMETER TaskName
    Name der Aufgabe in der Aufgabenplanung. Standard: Urlaubsplanung

.EXAMPLE
    D:\Install\urlaubsplanung-0.2.0\deploy\Update-Urlaubsplanung.ps1 -WheelPath D:\Install\Urlaubsplanung-0.2.0-wheels-win_amd64-py313.zip
#>
[CmdletBinding(SupportsShouldProcess)]
param(
    [string]$InstallPath = 'C:\Apps\Urlaubsplanung',
    [string]$SourcePath = (Split-Path -Parent $PSScriptRoot),
    [string]$WheelPath,
    [string]$TaskName = 'Urlaubsplanung'
)

$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot 'Common.ps1')

Write-Step 'Vorprüfung'
Assert-Administrator
$SourcePath = (Resolve-Path $SourcePath).Path
$InstallPath = (Resolve-Path $InstallPath).Path
if ($SourcePath -eq $InstallPath) {
    throw 'Das Update-Skript bitte aus dem entpackten Ordner der NEUEN Version starten, nicht aus dem Installationsordner.'
}
foreach ($required in (Join-Path $SourcePath 'src\app.py'), (Join-Path $InstallPath 'src\app.py'), (Join-Path $InstallPath 'data')) {
    if (-not (Test-Path $required)) { throw "Nicht gefunden: $required" }
}
if (-not (Get-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue)) { throw "Aufgabe '$TaskName' nicht gefunden." }
if ($WheelPath -and -not (Test-Path $WheelPath)) { throw "Offline-Pakete '$WheelPath' nicht gefunden." }

$config = Join-Path $InstallPath 'config.ini'
$port = Get-IniValue -Path $config -Section 'app' -Key 'port'
if (-not $port) { $port = 8080 }
$oldVersion = Get-AppVersion -InstallPath $InstallPath
$newVersion = Get-AppVersion -InstallPath $SourcePath
Write-Host "Update $oldVersion -> $newVersion  (Port $port)"
$venvPython = Join-Path $InstallPath '.venv\Scripts\python.exe'

if (-not $PSCmdlet.ShouldProcess($InstallPath, "Urlaubsplanung von $oldVersion auf $newVersion aktualisieren")) { return }

Write-Step 'Datenbank sichern'
Invoke-Native -FilePath $venvPython -WorkingDirectory $InstallPath `
    -ArgumentList @('src\app.py', '--backup', (Join-Path $InstallPath 'data\vor-update'), '--keep', '5')

Write-Step 'Bisherigen Stand nach .previous sichern'
$previous = Join-Path $InstallPath '.previous'
New-Item -ItemType Directory -Path $previous -Force | Out-Null
Copy-AppFiles -Source $InstallPath -Destination $previous

Write-Step "Aufgabe '$TaskName' stoppen"
Stop-ScheduledTask -TaskName $TaskName
Start-Sleep -Seconds 3

$rolledBack = $false
try {
    Write-Step 'Neue Programmdateien kopieren'
    Copy-AppFiles -Source $SourcePath -Destination $InstallPath

    Write-Step 'Pakete aktualisieren'
    Install-Requirements -InstallPath $InstallPath -WheelPath $WheelPath

    Write-Step "Aufgabe '$TaskName' starten"
    Start-ScheduledTask -TaskName $TaskName
    if (-not (Wait-AppHealthy -Port ([int]$port))) {
        throw "Die neue Version antwortet nicht auf http://127.0.0.1:$port."
    }
}
catch {
    Write-Warning "Update fehlgeschlagen: $($_.Exception.Message)"
    Write-Step 'Rollback auf den vorherigen Stand'
    Stop-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue
    Start-Sleep -Seconds 3
    Copy-AppFiles -Source $previous -Destination $InstallPath
    try { Install-Requirements -InstallPath $InstallPath } catch { Write-Warning "Pakete konnten nicht zurückgesetzt werden: $($_.Exception.Message)" }
    Start-ScheduledTask -TaskName $TaskName
    $rolledBack = $true
    if (Wait-AppHealthy -Port ([int]$port)) {
        Write-Host "Vorherige Version $oldVersion läuft wieder." -ForegroundColor Yellow
    }
    else {
        Write-Warning "Auch die vorherige Version startet nicht. Sicherung der Datenbank liegt in $(Join-Path $InstallPath 'data\vor-update')."
    }
}

if ($rolledBack) {
    Write-Host 'Update nicht durchgeführt – siehe Meldungen oben.' -ForegroundColor Red
    exit 1
}
Write-Step 'Fertig'
Write-Host "Urlaubsplanung $newVersion läuft auf http://127.0.0.1:$port" -ForegroundColor Green
