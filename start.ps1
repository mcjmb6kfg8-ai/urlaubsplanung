<#
.DESCRIPTION
    Startet die Urlaubsplanung lokal (zum Ausprobieren oder für die Entwicklung).
    Für den Betrieb auf einem Windows Server: deploy\Install-Urlaubsplanung.ps1
    Legt beim ersten Aufruf eine virtuelle Python-Umgebung (.venv) an und installiert die Abhängigkeiten.

.PARAMETER Demo
    Legt zusätzlich ein Demo-Team mit Beispieleinträgen an (nur einmal nötig).

.PARAMETER ResetAdmin
    Erzeugt ein neues Startpasswort für das Konto 'admin'.

.PARAMETER Port
    Abweichender Port (Standard 8080 bzw. Wert aus config.ini).

.EXAMPLE
    .\start.ps1 -Demo
#>
[CmdletBinding()]
param(
    [switch]$Demo,
    [switch]$ResetAdmin,
    [int]$Port
)

$ErrorActionPreference = 'Stop'
Set-Location -Path $PSScriptRoot

# Python finden (py-Launcher bevorzugt)
$python = $null
foreach ($candidate in @('py', 'python', 'python3')) {
    if (Get-Command $candidate -ErrorAction SilentlyContinue) { $python = $candidate; break }
}
if (-not $python) {
    Write-Host 'Python 3.10+ wurde nicht gefunden. Bitte von https://www.python.org installieren (Haken bei "Add python.exe to PATH").' -ForegroundColor Red
    exit 1
}

$venvPython = Join-Path $PSScriptRoot '.venv\Scripts\python.exe'
if (-not (Test-Path $venvPython)) {
    Write-Host 'Erstelle virtuelle Umgebung (.venv) ...' -ForegroundColor Cyan
    if ($python -eq 'py') { & py -3 -m venv .venv } else { & $python -m venv .venv }
    Write-Host 'Installiere Abhängigkeiten ...' -ForegroundColor Cyan
    & $venvPython -m pip install --upgrade pip --quiet
    & $venvPython -m pip install -r requirements.txt --quiet
}

if (-not (Test-Path (Join-Path $PSScriptRoot 'config.ini'))) {
    Copy-Item 'config.example.ini' 'config.ini'
    Write-Host 'config.ini aus Vorlage erstellt.' -ForegroundColor Cyan
}

$appArgs = @('src\app.py')
if ($Demo) { $appArgs += '--demo' }
if ($ResetAdmin) { $appArgs += '--reset-admin' }
if ($Port) { $appArgs += @('--port', $Port) }

$env:PYTHONUNBUFFERED = '1'
$url = "http://localhost:$(if ($Port) { $Port } else { 8080 })"
Start-Job -ScriptBlock { param($u) Start-Sleep -Seconds 3; Start-Process $u } -ArgumentList $url | Out-Null
& $venvPython @appArgs
