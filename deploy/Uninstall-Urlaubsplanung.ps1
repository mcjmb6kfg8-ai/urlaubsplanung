<#
.DESCRIPTION
    Entfernt die Urlaubsplanung: Aufgaben in der Aufgabenplanung, optional die IIS-Site und die
    Programmdateien. Der Ordner data\ (Datenbank, Protokoll, Schlüssel) und config.ini bleiben
    erhalten, außer -RemoveData wird angegeben.

.PARAMETER InstallPath
    Installationsordner. Standard: C:\Apps\Urlaubsplanung

.PARAMETER TaskName
    Name der Aufgabe in der Aufgabenplanung. Standard: Urlaubsplanung

.PARAMETER RemoveIisSite
    Auch die IIS-Site "Urlaubsplanung" entfernen.

.PARAMETER RemoveData
    Auch Datenbank, Protokoll, Schlüssel und config.ini löschen. Nicht rückgängig zu machen –
    vorher wird eine Sicherung in den Ordner über dem Installationsordner geschrieben.

.EXAMPLE
    .\Uninstall-Urlaubsplanung.ps1 -RemoveIisSite
#>
[CmdletBinding(SupportsShouldProcess, ConfirmImpact = 'High')]
param(
    [string]$InstallPath = 'C:\Apps\Urlaubsplanung',
    [string]$TaskName = 'Urlaubsplanung',
    [switch]$RemoveIisSite,
    [switch]$RemoveData
)

$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot 'Common.ps1')

Assert-Administrator
if (-not (Test-Path $InstallPath)) { throw "Installationsordner '$InstallPath' nicht gefunden." }
$InstallPath = (Resolve-Path $InstallPath).Path
if ($PSScriptRoot.StartsWith($InstallPath, [StringComparison]::OrdinalIgnoreCase)) {
    throw 'Bitte das Skript aus einem Ordner außerhalb der Installation starten (z. B. aus dem entpackten Release).'
}

$what = if ($RemoveData) { 'Urlaubsplanung inklusive ALLER DATEN entfernen' } else { 'Urlaubsplanung entfernen (data\ und config.ini bleiben erhalten)' }
if (-not $PSCmdlet.ShouldProcess($InstallPath, $what)) { return }

Write-Step 'Aufgaben entfernen'
foreach ($name in $TaskName, "$TaskName-Sicherung") {
    if (Get-ScheduledTask -TaskName $name -ErrorAction SilentlyContinue) {
        Stop-ScheduledTask -TaskName $name -ErrorAction SilentlyContinue
        Unregister-ScheduledTask -TaskName $name -Confirm:$false
        Write-Host "Entfernt: $name"
    }
}
Start-Sleep -Seconds 3

if ($RemoveIisSite) {
    Write-Step 'IIS-Site entfernen'
    Import-Module WebAdministration
    if (Get-Website -Name 'Urlaubsplanung') {
        Remove-Website -Name 'Urlaubsplanung'
        Write-Host 'Entfernt: IIS-Site Urlaubsplanung'
    }
}

if ($RemoveData) {
    Write-Step 'Letzte Sicherung vor dem Löschen'
    $venvPython = Join-Path $InstallPath '.venv\Scripts\python.exe'
    $target = Join-Path (Split-Path -Parent $InstallPath) ("urlaubsplanung-letzte-sicherung-{0:yyyyMMdd-HHmmss}.db" -f (Get-Date))
    if (Test-Path $venvPython) {
        Invoke-Native -FilePath $venvPython -WorkingDirectory $InstallPath -ArgumentList @('src\app.py', '--backup', $target)
    }
    else {
        $target = Join-Path (Split-Path -Parent $InstallPath) ("urlaubsplanung-data-{0:yyyyMMdd-HHmmss}" -f (Get-Date))
        Copy-Item -Path (Join-Path $InstallPath 'data') -Destination $target -Recurse
    }
    Write-Step "Installationsordner vollständig löschen"
    Remove-Item -Path $InstallPath -Recurse -Force
    Write-Host "Gelöscht: $InstallPath  (Sicherung: $target)"
}
else {
    Write-Step 'Programmdateien löschen'
    Get-ChildItem -Path $InstallPath -Force |
        Where-Object { @('data', 'config.ini') -notcontains $_.Name } |
        Remove-Item -Recurse -Force
    Write-Host "Erhalten: $(Join-Path $InstallPath 'data') und config.ini"
}
Write-Step 'Fertig'
