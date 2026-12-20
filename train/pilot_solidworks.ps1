[CmdletBinding()]
param(
    [Parameter(Position = 0)]
    [string]$DrawingPath,
    [switch]$Snapshot
)

# PowerShell is only the launcher. SolidWorks COM is handled by Alice's
# pywin32 sidecar, which already implements the required STA and IDispatch rules.
$ErrorActionPreference = "Stop"
$repoRoot = Split-Path -Parent $PSScriptRoot
$scriptName = if ($Snapshot) { "snapshot_solidworks.py" } else { "pilot_solidworks.py" }
$pythonScript = Join-Path $PSScriptRoot $scriptName
$sidecarRoot = Join-Path $repoRoot "Millwright\sidecar"

if (-not (Test-Path -LiteralPath $pythonScript -PathType Leaf) -or
    -not (Test-Path -LiteralPath (Join-Path $sidecarRoot "sw_agent") -PathType Container)) {
    Write-Error "Le script ou Millwright/sidecar/sw_agent est introuvable. Verifie le clone local Millwright."
    exit 10
}

if ([string]::IsNullOrWhiteSpace($DrawingPath)) {
    if ($Snapshot) {
        $DrawingPath = Read-Host "Chemin complet d'un .slddrw, .sldprt ou .sldasm (ou nom seul si le fichier est dans le dossier courant)"
    } else {
        $DrawingPath = Read-Host "Enter the full path or basename of ONE .slddrw file"
    }
}
$DrawingPath = $DrawingPath.Trim().Trim('"')
if (-not [string]::IsNullOrWhiteSpace($DrawingPath) -and
    [System.IO.Path]::GetExtension($DrawingPath) -eq "") {
    # Explorer may hide extensions. Snapshot mode accepts a basename only when
    # exactly one native SolidWorks extension resolves in the current directory.
    $extensions = if ($Snapshot) { @(".slddrw", ".sldprt", ".sldasm") } else { @(".slddrw") }
    $candidateMatches = @($extensions | ForEach-Object {
        $candidate = $DrawingPath + $_
        if (Test-Path -LiteralPath $candidate -PathType Leaf) { $candidate }
    })
    if ($candidateMatches.Count -eq 1) {
        $DrawingPath = $candidateMatches[0]
    } elseif ($candidateMatches.Count -gt 1) {
        Write-Error "Plusieurs fichiers SolidWorks correspondent a ce nom. Precise l'extension; rien n'a ete ouvert."
        exit 2
    }
}
$documentExtension = [System.IO.Path]::GetExtension($DrawingPath).ToLowerInvariant()
$allowedExtensions = if ($Snapshot) { @(".slddrw", ".sldprt", ".sldasm") } else { @(".slddrw") }
if ([string]::IsNullOrWhiteSpace($DrawingPath) -or
    $documentExtension -notin $allowedExtensions -or
    -not (Test-Path -LiteralPath $DrawingPath -PathType Leaf)) {
    if ($Snapshot) {
        Write-Error "Fichier natif .slddrw, .sldprt ou .sldasm introuvable. Rien n'a ete ouvert."
    } else {
        Write-Error "Fichier .slddrw introuvable. Rien n'a ete ouvert."
    }
    exit 2
}
$DrawingPath = [System.IO.Path]::GetFullPath($DrawingPath)

# Prefer the bundled pywin32 runtime used by Alice; fall back only to Python
# executables that successfully import pywin32. Do not print candidate paths.
$candidates = New-Object System.Collections.ArrayList
$vendorPython = Join-Path $repoRoot "Millwright\vendor\python\python.exe"
if (Test-Path -LiteralPath $vendorPython -PathType Leaf) { [void]$candidates.Add($vendorPython) }

# Standard per-user/per-machine Electron install locations (useful even when Alice is closed).
$programRoots = @()
if ($env:LOCALAPPDATA) { $programRoots += (Join-Path $env:LOCALAPPDATA "Programs") }
if ($env:ProgramFiles) { $programRoots += $env:ProgramFiles }
$programFilesX86 = [System.Environment]::GetEnvironmentVariable("ProgramFiles(x86)")
if (-not [string]::IsNullOrWhiteSpace($programFilesX86)) { $programRoots += $programFilesX86 }
foreach ($programRoot in $programRoots) {
    foreach ($appFolder in @("Alice Solidworks assistante", "assistant-solidworks-flavien", "Millwright")) {
        $installedPython = Join-Path $programRoot ($appFolder + "\resources\python\python.exe")
        if (Test-Path -LiteralPath $installedPython -PathType Leaf) { [void]$candidates.Add($installedPython) }
    }
}

# Also inspect uninstall registration: custom install locations may differ from defaults.
$uninstallKeys = @(
    "HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\*",
    "HKLM:\Software\Microsoft\Windows\CurrentVersion\Uninstall\*",
    "HKLM:\Software\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall\*"
)
foreach ($key in $uninstallKeys) {
    try {
        foreach ($entry in (Get-ItemProperty -Path $key -ErrorAction SilentlyContinue)) {
            if ($entry.DisplayName -notmatch "Alice|Solidworks assistante|assistant-solidworks-flavien|Millwright") { continue }
            if (-not [string]::IsNullOrWhiteSpace($entry.InstallLocation)) {
                $installedPython = Join-Path $entry.InstallLocation "resources\python\python.exe"
                if (Test-Path -LiteralPath $installedPython -PathType Leaf) { [void]$candidates.Add($installedPython) }
            }
            if (-not [string]::IsNullOrWhiteSpace($entry.DisplayIcon)) {
                $iconMatch = [regex]::Match([string]$entry.DisplayIcon, '^\s*"?([^",]+\.exe)')
                if ($iconMatch.Success) {
                    $appDir = Split-Path -Parent $iconMatch.Groups[1].Value
                    $installedPython = Join-Path $appDir "resources\python\python.exe"
                    if (Test-Path -LiteralPath $installedPython -PathType Leaf) { [void]$candidates.Add($installedPython) }
                }
            }
        }
    } catch {
        # Registry discovery is optional; continue with process/PATH candidates.
    }
}

try {
    $processes = Get-CimInstance Win32_Process -ErrorAction SilentlyContinue
    foreach ($process in $processes) {
        if ([string]::IsNullOrWhiteSpace($process.ExecutablePath)) { continue }
        if ($process.Name -match "^(Alice|Millwright).*\.exe$") {
            $appDir = Split-Path -Parent $process.ExecutablePath
            $bundledPython = Join-Path $appDir "resources\python\python.exe"
            if (Test-Path -LiteralPath $bundledPython -PathType Leaf) { [void]$candidates.Add($bundledPython) }
        } elseif ($process.Name -ieq "python.exe" -and $process.CommandLine -match "sidecar") {
            if (Test-Path -LiteralPath $process.ExecutablePath -PathType Leaf) { [void]$candidates.Add($process.ExecutablePath) }
        }
    }
} catch {
    # Process discovery is optional; try the local/system candidates below.
}

$systemPython = Get-Command python.exe -CommandType Application -ErrorAction SilentlyContinue
if ($null -ne $systemPython -and $systemPython.Source -notmatch "WindowsApps") {
    [void]$candidates.Add($systemPython.Source)
}

$pythonPath = ""
foreach ($candidate in ($candidates | Select-Object -Unique)) {
    if (-not (Test-Path -LiteralPath $candidate -PathType Leaf)) { continue }
    try {
        $null = & $candidate -c "import pythoncom, win32com.client" 2>&1
        if ($LASTEXITCODE -eq 0) {
            $pythonPath = $candidate
            break
        }
    } catch {
        # This interpreter does not include pywin32; try the next one.
    }
}

if ([string]::IsNullOrWhiteSpace($pythonPath)) {
    Write-Error "Aucun interpreteur Python avec pywin32 trouve. Lance Alice et SolidWorks, puis reessaie. Aucun dessin n'a ete ouvert."
    exit 11
}

& $pythonPath $pythonScript $DrawingPath
$pilotExitCode = $LASTEXITCODE
if ($pilotExitCode -ne 0) { exit $pilotExitCode }
