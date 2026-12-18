<#
.DESCRIPTION
    Gemeinsame Hilfsfunktionen für Install-, Update- und Uninstall-Urlaubsplanung.ps1.
    Wird per Dot-Sourcing geladen und nicht direkt ausgeführt.
#>

# Ordner und Dateien, die beim Kopieren nie überschrieben oder gelöscht werden
$script:ProtectedDirs  = @('data', '.venv', '.previous', '.git', '.github', 'tests', 'wheels', 'iis')
$script:ProtectedFiles = @('config.ini')

function Write-Step {
    param([Parameter(Mandatory)][string]$Message)
    Write-Host ''
    Write-Host "==> $Message" -ForegroundColor Cyan
}

function Assert-Administrator {
    $principal = New-Object Security.Principal.WindowsPrincipal([Security.Principal.WindowsIdentity]::GetCurrent())
    if (-not $principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
        throw 'Dieses Skript muss in einer PowerShell mit Administratorrechten ausgeführt werden.'
    }
}

function Invoke-Native {
    <# Führt ein externes Programm aus und wirft bei Exitcode <> 0. stderr (z. B. pip-Warnungen) bricht nicht ab. #>
    param(
        [Parameter(Mandatory)][string]$FilePath,
        [string[]]$ArgumentList = @(),
        [string]$WorkingDirectory = (Get-Location).Path,
        [int[]]$SuccessCodes = @(0)
    )
    $previous = $ErrorActionPreference
    $ErrorActionPreference = 'Continue'
    Push-Location $WorkingDirectory
    try {
        & $FilePath @ArgumentList
        $code = $LASTEXITCODE
    }
    finally {
        Pop-Location
        $ErrorActionPreference = $previous
    }
    if ($SuccessCodes -notcontains $code) {
        throw "'$FilePath $($ArgumentList -join ' ')' ist mit Exitcode $code fehlgeschlagen."
    }
}

function Find-Python {
    <# Liefert den Pfad zu python.exe (mindestens 3.9). #>
    param([string]$PythonPath)
    $candidates = @()
    if ($PythonPath) {
        $candidates += $PythonPath
    }
    else {
        $candidates += Get-ChildItem -Path "$env:ProgramFiles\Python3*\python.exe" -ErrorAction SilentlyContinue |
            ForEach-Object { $_.FullName }
        $cmd = Get-Command python.exe -ErrorAction SilentlyContinue
        if ($cmd -and $cmd.Source -notlike '*WindowsApps*') { $candidates += $cmd.Source }
    }

    $found = @()
    $previous = $ErrorActionPreference
    $ErrorActionPreference = 'Continue'
    try {
        foreach ($candidate in $candidates) {
            if (-not $candidate -or -not (Test-Path $candidate)) { continue }
            $version = & $candidate -c "import sys; print('%d.%d' % sys.version_info[:2])"
            if ($LASTEXITCODE -eq 0 -and $version -and [version]$version -ge [version]'3.9') {
                $found += [pscustomobject]@{ Path = $candidate; Version = [version]$version }
            }
        }
    }
    finally {
        $ErrorActionPreference = $previous
    }
    if ($found) {
        # höchste Version gewinnt (Python313 vor Python39)
        return $found | Sort-Object Version -Descending | Select-Object -First 1
    }
    throw 'Kein Python ab Version 3.9 gefunden. Python für alle Benutzer installieren (z. B. nach "C:\Program Files\Python313") oder -PythonPath angeben.'
}

function Copy-AppFiles {
    <# Spiegelt die Programmdateien. data\, .venv\ und config.ini im Ziel bleiben unangetastet. #>
    param(
        [Parameter(Mandatory)][string]$Source,
        [Parameter(Mandatory)][string]$Destination
    )
    # /MIR spiegelt; per /XD und /XF ausgeschlossene Ordner/Dateien werden im Ziel weder überschrieben noch gelöscht
    $arguments = @($Source, $Destination, '/MIR', '/NFL', '/NDL', '/NJH', '/NJS', '/NP', '/R:2', '/W:2') +
                 @('/XD') + $script:ProtectedDirs + @('/XF') + $script:ProtectedFiles
    # Robocopy: Exitcodes 0–7 bedeuten Erfolg
    Invoke-Native -FilePath 'robocopy.exe' -ArgumentList $arguments -SuccessCodes (0..7)
}

function Install-Requirements {
    param(
        [Parameter(Mandatory)][string]$InstallPath,
        [string]$WheelPath
    )
    $venvPython = Join-Path $InstallPath '.venv\Scripts\python.exe'
    $requirements = Join-Path $InstallPath 'requirements.txt'
    if ($WheelPath) {
        $wheelDir = $WheelPath
        if ($WheelPath -like '*.zip') {
            $wheelDir = Join-Path $env:TEMP ('urlaubsplanung-wheels-' + [guid]::NewGuid().ToString('N'))
            Expand-Archive -Path $WheelPath -DestinationPath $wheelDir -Force
        }
        Invoke-Native -FilePath $venvPython -ArgumentList @('-m', 'pip', 'install', '--no-index', '--find-links', $wheelDir,
                                                            '-r', $requirements, '--disable-pip-version-check')
    }
    else {
        Invoke-Native -FilePath $venvPython -ArgumentList @('-m', 'pip', 'install', '-r', $requirements,
                                                            '--disable-pip-version-check')
    }
}

function Set-IniValue {
    <# Setzt einen Wert in einer INI-Datei (legt Abschnitt/Schlüssel bei Bedarf an). #>
    param(
        [Parameter(Mandatory)][string]$Path,
        [Parameter(Mandatory)][string]$Section,
        [Parameter(Mandatory)][string]$Key,
        [Parameter(Mandatory)][AllowEmptyString()][string]$Value
    )
    $lines = [System.Collections.Generic.List[string]]::new()
    if (Test-Path $Path) { [System.IO.File]::ReadAllLines($Path) | ForEach-Object { $lines.Add($_) } }
    $sectionStart = -1
    for ($i = 0; $i -lt $lines.Count; $i++) {
        if ($lines[$i].Trim() -eq "[$Section]") { $sectionStart = $i; break }
    }
    if ($sectionStart -lt 0) {
        $lines.Add('')
        $lines.Add("[$Section]")
        $lines.Add("$Key = $Value")
    }
    else {
        $sectionEnd = $lines.Count
        for ($i = $sectionStart + 1; $i -lt $lines.Count; $i++) {
            if ($lines[$i].Trim() -match '^\[.+\]$') { $sectionEnd = $i; break }
        }
        $found = $false
        for ($i = $sectionStart + 1; $i -lt $sectionEnd; $i++) {
            if ($lines[$i] -match "^\s*$([regex]::Escape($Key))\s*=") { $lines[$i] = "$Key = $Value"; $found = $true; break }
        }
        if (-not $found) { $lines.Insert($sectionEnd, "$Key = $Value") }
    }
    [System.IO.File]::WriteAllLines($Path, $lines, (New-Object System.Text.UTF8Encoding($false)))
}

function Get-IniValue {
    param(
        [Parameter(Mandatory)][string]$Path,
        [Parameter(Mandatory)][string]$Section,
        [Parameter(Mandatory)][string]$Key
    )
    if (-not (Test-Path $Path)) { return $null }
    $inSection = $false
    foreach ($line in [System.IO.File]::ReadAllLines($Path)) {
        $trim = $line.Trim()
        if ($trim -match '^\[(.+)\]$') { $inSection = ($Matches[1] -eq $Section); continue }
        if ($inSection -and $trim -match "^$([regex]::Escape($Key))\s*=\s*(.*)$") { return $Matches[1].Trim() }
    }
    return $null
}

function Grant-FolderAccess {
    param(
        [Parameter(Mandatory)][string]$Path,
        [Parameter(Mandatory)][string]$Account,
        [Parameter(Mandatory)][ValidateSet('RX', 'M')][string]$Right
    )
    Invoke-Native -FilePath 'icacls.exe' -ArgumentList @($Path, '/grant', "${Account}:(OI)(CI)$Right", '/T', '/C', '/Q')
}

function New-TaskPrincipalFor {
    <# Eingebaute Dienstkonten oder gMSA (endet auf $). Normale Benutzerkonten bräuchten ein gespeichertes Passwort. #>
    param([Parameter(Mandatory)][string]$Account)
    $builtIn = @('NT AUTHORITY\NETWORK SERVICE', 'NT AUTHORITY\LOCAL SERVICE', 'NT AUTHORITY\SYSTEM', 'SYSTEM')
    if ($builtIn -contains $Account.ToUpper()) {
        return New-ScheduledTaskPrincipal -UserId $Account -LogonType ServiceAccount -RunLevel Limited
    }
    if ($Account.EndsWith('$')) {
        return New-ScheduledTaskPrincipal -UserId $Account -LogonType Password -RunLevel Limited
    }
    throw "Konto '$Account' wird nicht unterstützt. Bitte ein gMSA (DOMAIN\name$) oder ein eingebautes Dienstkonto angeben, z. B. 'NT AUTHORITY\NETWORK SERVICE'."
}

function Wait-AppHealthy {
    param(
        [Parameter(Mandatory)][int]$Port,
        [int]$TimeoutSeconds = 60
    )
    $deadline = (Get-Date).AddSeconds($TimeoutSeconds)
    while ((Get-Date) -lt $deadline) {
        try {
            $response = Invoke-WebRequest -Uri "http://127.0.0.1:$Port/login" -UseBasicParsing -TimeoutSec 5
            if ($response.StatusCode -eq 200) { return $true }
        }
        catch {
            Start-Sleep -Seconds 2
        }
    }
    return $false
}

function Get-AppVersion {
    param([Parameter(Mandatory)][string]$InstallPath)
    $versionFile = Join-Path $InstallPath 'src\version.py'
    if (-not (Test-Path $versionFile)) { return 'unbekannt' }
    $match = Select-String -Path $versionFile -Pattern '__version__\s*=\s*"([^"]+)"' | Select-Object -First 1
    if ($match) { return $match.Matches[0].Groups[1].Value }
    return 'unbekannt'
}
