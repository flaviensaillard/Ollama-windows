#requires -Version 5.1
<#
.SYNOPSIS
    Verifie l'installation d'Ollama et l'accessibilite de l'API locale.

.EXAMPLE
    powershell -ExecutionPolicy Bypass -File .\scripts\Verify-Ollama.ps1
#>
[CmdletBinding()]
param()

$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'

function Write-Step {
    param([string]$Message)
    Write-Host ""
    Write-Host "==> $Message" -ForegroundColor Cyan
}

function Write-Ok {
    param([string]$Message)
    Write-Host "   [ok] $Message" -ForegroundColor Green
}

function Write-Warn {
    param([string]$Message)
    Write-Host "   [attention] $Message" -ForegroundColor Yellow
}

function Write-Err {
    param([string]$Message)
    Write-Host "   [erreur] $Message" -ForegroundColor Red
}

$command = Get-Command ollama.exe -ErrorAction SilentlyContinue
if (-not $command) {
    Write-Err "Commande 'ollama' introuvable. Ouvrez un nouveau terminal, ou ajoutez %LOCALAPPDATA%\Programs\Ollama au PATH."
    exit 1
}

Write-Step "Version"
try {
    $version = (& $command.Source --version 2>&1 | Select-Object -First 1)
    Write-Ok ([string]$version)
} catch {
    Write-Warn "Impossible de lire la version."
}

Write-Step "Service et API"
try {
    $tags = Invoke-RestMethod -Uri 'http://127.0.0.1:11434/api/tags' -TimeoutSec 5 -ErrorAction Stop
    Write-Ok "API joignable sur http://127.0.0.1:11434"
    $count = @($tags.models).Count
    Write-Host "   $($count) modele(s) installe(s)."
    foreach ($model in @($tags.models)) {
        $name = $model.name
        $size = $model.size
        try { $sizeText = "{0:0.0} Go" -f ($size / 1e9) } catch { $sizeText = [string]$size }
        Write-Host "   - $name ($sizeText)"
    }
} catch {
    Write-Warn "L'API ne repond pas. Lancez Ollama depuis l'icone de zone de notification ou lancez 'ollama serve'."
}

Write-Step "Processus en cours"
try {
    $processes = Get-Process -Name 'ollama' -ErrorAction SilentlyContinue
    if ($processes) {
        Write-Host ("   PID(s) : {0}" -f (($processes | ForEach-Object { $_.Id }) -join ', '))
    } else {
        Write-Warn "Aucun processus ollama.exe visible (le service peut utiliser un autre nom)."
    }
} catch {
    Write-Warn "Impossible de lister les processus."
}

Write-Host ""
Write-Host "Verification terminee." -ForegroundColor White
