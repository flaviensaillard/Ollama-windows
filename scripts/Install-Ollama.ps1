#requires -Version 5.1
<#
.SYNOPSIS
    Installe Ollama sur Windows de manière reproductible, sans supprimer les modèles.

.DESCRIPTION
    Ce script :
      * détecte une installation existante et affiche sa version ;
      * installe via winget (recommandé) ou via l'installateur officiel OllamaSetup.exe ;
      * vérifie la signature Authenticode de l'exécutable téléchargé (sauf -SkipSignatureCheck) ;
      * ajoute le dossier d'installation au PATH de la session courante ;
      * vérifie que l'API locale répond sur http://127.0.0.1:11434 ;
      * optionnellement, définit OLLAMA_MODELS (emplacement des modèles) ;
      * optionnellement, télécharge un modèle.

    Les modèles déjà téléchargés ne sont jamais supprimés.

.PARAMETER InstallMethod
    auto (défaut), winget ou msi. En auto, winget est utilisé s'il est disponible,
    sinon l'installateur officiel.

.PARAMETER InstallDir
    Dossier d'installation (installateur officiel uniquement). Exemple : D:\Ollama

.PARAMETER ModelsDir
    Dossier de stockage des modèles. La variable utilisateur OLLAMA_MODELS est
    alors créée/mise à jour. À éviter si des modèles existent déjà ailleurs :
    ils ne seront pas déplacés automatiquement.

.PARAMETER Model
    Nom d'un modèle à télécharger après l'installation (ex. qwen3.5:9b).

.PARAMETER Interactive
    Affiche l'interface de l'installateur au lieu de l'installation silencieuse.

.PARAMETER SkipSignatureCheck
    Ne vérifie pas la signature Authenticode de l'installateur téléchargé.

.PARAMETER Plan
    Affiche la détection et le plan d'installation, sans modifier le système.

.EXAMPLE
    powershell -ExecutionPolicy Bypass -File .\scripts\Install-Ollama.ps1

.EXAMPLE
    powershell -ExecutionPolicy Bypass -File .\scripts\Install-Ollama.ps1 -ModelsDir D:\OllamaModels -Model qwen3.5:9b

.NOTES
    Ollama n'a pas besoin d'un compte ni d'une connexion Internet permanente après
    le téléchargement du modèle. L'API reste en écoute sur localhost par défaut ;
    ne l'exposez pas à Internet sans authentification et un pare-feu explicite.
#>
[CmdletBinding()]
param(
    [ValidateSet('auto', 'winget', 'msi')]
    [string]$InstallMethod = 'auto',

    [string]$InstallDir = '',

    [string]$ModelsDir = '',

    [string]$Model = '',

    [switch]$Interactive,

    [switch]$SkipSignatureCheck,

    [switch]$Plan
)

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

function Get-OllamaInstall {
    $result = [ordered]@{
        Installed       = $false
        Version         = $null
        Path            = $null
        UninstallString = $null
        RegistryKey     = $null
    }

    $command = Get-Command ollama.exe -ErrorAction SilentlyContinue
    if ($command) {
        $result.Path = $command.Source
        try {
            $versionLine = (& $command.Source --version 2>$null | Select-Object -First 1)
            if ($versionLine) { $result.Version = ($versionLine | Out-String).Trim() }
        } catch {
            # La version sera peut-être lisible via le registre.
        }
    }

    $uninstallKeys = @(
        'HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\*',
        'HKLM:\Software\Microsoft\Windows\CurrentVersion\Uninstall\*',
        'HKLM:\Software\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall\*'
    )

    foreach ($key in $uninstallKeys) {
        if (-not (Test-Path $key)) { continue }
        $properties = Get-ItemProperty -Path $key -ErrorAction SilentlyContinue
        foreach ($property in $properties) {
            if ($property.DisplayName -like 'Ollama*') {
                $result.Installed = $true
                $result.UninstallString = $property.UninstallString
                $result.RegistryKey = $key
                if (-not $result.Version -and $property.DisplayVersion) {
                    $result.Version = [string]$property.DisplayVersion
                }
            }
        }
    }

    return [pscustomobject]$result
}

function Test-OllamaSignature {
    param([string]$Path)

    try {
        $signature = Get-AuthenticodeSignature -FilePath $Path
        if ($signature.Status -ne 'Valid') { return $false }
        $subject = $signature.SignerCertificate.Subject
        if (-not $subject) { return $false }
        return [bool]($subject -match '(^|, )O=Ollama Inc\.(,|$)')
    } catch {
        return $false
    }
}

function Install-ViaWinget {
    param([switch]$Silent)

    Write-Step "Installation via winget (package Ollama.Ollama)"
    $arguments = @(
        'install',
        '--id', 'Ollama.Ollama',
        '-e',
        '--source', 'winget',
        '--accept-package-agreements',
        '--accept-source-agreements'
    )
    if ($Silent) { $arguments += '--silent' }

    $process = Start-Process -FilePath 'winget.exe' -ArgumentList $arguments -Wait -PassThru
    if ($process.ExitCode -ne 0) {
        throw "winget a échoué avec le code $($process.ExitCode)."
    }
}

function Install-ViaOfficialInstaller {
    param(
        [string]$InstallDir,
        [switch]$Silent,
        [switch]$SkipSignatureCheck
    )

    $url = 'https://ollama.com/download/OllamaSetup.exe'
    $temporaryFile = Join-Path $env:TEMP (
        "OllamaSetup-{0}.exe" -f (Get-Date -Format 'yyyyMMddHHmmss')
    )

    Write-Step "Téléchargement de l'installateur officiel"
    try {
        Invoke-WebRequest -Uri $url -OutFile $temporaryFile -UseBasicParsing -TimeoutSec 900

        if (-not $SkipSignatureCheck) {
            if (-not (Test-OllamaSignature -Path $temporaryFile)) {
                throw ("La signature numerique de OllamaSetup.exe n'est pas valide. "
                       "Ne continuez pas avec un fichier inconnu ; telechargez "
                       "l'installateur manuellement sur https://ollama.com/download.")
            }
            Write-Ok "Signature Authenticode de OllamaSetup.exe verifiee"
        }

        $installerArguments = @()
        if ($Silent) {
            $installerArguments += '/VERYSILENT', '/SUPPRESSMSGBOXES', '/NORESTART', '/SP-'
        }
        if ($InstallDir) {
            $installerArguments += ('/DIR="{0}"' -f $InstallDir)
        }

        Write-Step "Execution de l'installateur"
        $process = Start-Process -FilePath $temporaryFile -ArgumentList $installerArguments -Wait -PassThru
        if ($process.ExitCode -ne 0) {
            throw "L'installateur a echoue avec le code $($process.ExitCode)."
        }
    } finally {
        Remove-Item -LiteralPath $temporaryFile -Force -ErrorAction SilentlyContinue
    }
}

function Set-ModelsDirectory {
    param([string]$Path)

    $expanded = [System.Environment]::ExpandEnvironmentVariables($Path)
    $resolved = [System.IO.Path]::GetFullPath($expanded)
    if (-not (Test-Path -LiteralPath $resolved)) {
        New-Item -ItemType Directory -Path $resolved -Force | Out-Null
    }

    $previous = [Environment]::GetEnvironmentVariable('OLLAMA_MODELS', 'User')
    if ($previous -and ($previous.TrimEnd('\') -ne $resolved.TrimEnd('\'))) {
        Write-Warn ("OLLAMA_MODELS etait deja defini sur '{0}'. Il sera remplacé ; "
                    "les modeles existants ne sont pas deplaces." -f $previous)
    }
    [Environment]::SetEnvironmentVariable('OLLAMA_MODELS', $resolved, 'User')
    Write-Ok "Modeles stockes dans $resolved"
    Write-Warn "Si Ollama est deja en execution, redemarrez-le (icone de zone de notification) pour appliquer ce changement."
}

function Ensure-OllamaOnPath {
    param([string]$InstallDir)

    $directories = @()
    if ($InstallDir) { $directories += $InstallDir }
    $directories += (Join-Path $env:LOCALAPPDATA 'Programs\Ollama')

    foreach ($directory in $directories) {
        $executable = Join-Path $directory 'ollama.exe'
        if (Test-Path -LiteralPath $executable) {
            $pathEntries = $env:PATH -split ';'
            if ($directory -notin $pathEntries) {
                $env:PATH = "$directory;$env:PATH"
            }
            break
        }
    }
}

function Get-OllamaVersion {
    $command = Get-Command ollama.exe -ErrorAction SilentlyContinue
    if (-not $command) { return $null }
    try {
        $line = (& $command.Source --version 2>&1 | Select-Object -First 1)
        if ($line -match '(\d+\.\d+\.\d+)') { return $Matches[1] }
        return ([string]$line).Trim()
    } catch {
        return $null
    }
}

function Wait-OllamaApi {
    param([int]$TimeoutSeconds = 60)

    $deadline = (Get-Date).AddSeconds($TimeoutSeconds)
    do {
        try {
            $response = Invoke-RestMethod -Uri 'http://127.0.0.1:11434/api/tags' -TimeoutSec 3 -ErrorAction Stop
            return $response
        } catch {
            Start-Sleep -Milliseconds 500
        }
    } while ((Get-Date) -lt $deadline)

    return $null
}

# ---------------------------------------------------------------------------
# Déroulement
# ---------------------------------------------------------------------------

Write-Host ""
Write-Host "Ollama - installation Windows" -ForegroundColor White
Write-Host "Ce script installe Ollama, verifie l'API locale et conserve les modeles existants."

$existing = Get-OllamaInstall
if ($existing.Installed) {
    if ($existing.Version) {
        Write-Host ("Installation deja presente : {0}" -f $existing.Version)
    } else {
        Write-Host "Installation deja presente (version inconnue)."
    }
} else {
    Write-Host "Aucune installation detectee."
}

$method = $InstallMethod
if ($method -eq 'auto') {
    $method = if (Get-Command winget.exe -ErrorAction SilentlyContinue) { 'winget' } else { 'msi' }
}

Write-Host ("Methode retenue : {0}" -f $method)
if ($method -eq 'winget' -and $InstallDir) {
    Write-Warn "L'option -InstallDir n'est pas utilisee avec winget ; l'installateur officiel le permet."
}
if ($method -eq 'msi' -and -not $InstallDir) {
    Write-Warn "Dossier par defaut : %LOCALAPPDATA%\Programs\Ollama"
}

if ($Plan) {
    Write-Host ""
    Write-Host "Plan affiche (aucune modification) :"
    Write-Host "  methode : $method"
    if ($ModelsDir) { Write-Host "  OLLAMA_MODELS : $ModelsDir" }
    if ($Model) { Write-Host "  modele a telecharger : $Model" }
    return
}

if ($ModelsDir) {
    Write-Step "Configuration du dossier de modeles"
    Set-ModelsDirectory -Path $ModelsDir
}

$silentInstall = -not $Interactive
if ($method -eq 'winget') {
    try {
        Install-ViaWinget -Silent:$silentInstall
    } catch {
        Write-Warn ("L'installation via winget a echoue ({0}). Essai de l'installateur officiel." -f $_.Exception.Message)
        Install-ViaOfficialInstaller -InstallDir $InstallDir -Silent:$silentInstall -SkipSignatureCheck:$SkipSignatureCheck
    }
} else {
    Install-ViaOfficialInstaller -InstallDir $InstallDir -Silent:$silentInstall -SkipSignatureCheck:$SkipSignatureCheck
}

Ensure-OllamaOnPath -InstallDir $InstallDir
$version = Get-OllamaVersion
if ($version) {
    Write-Ok "Ollama $version installe"
} else {
    Write-Warn "Ollama a ete installe, mais la version n'a pas pu etre relue."
}

Write-Step "Verification du service local"
$tags = Wait-OllamaApi -TimeoutSeconds 60
if ($tags) {
    Write-Ok "API joignable sur http://127.0.0.1:11434"
} else {
    Write-Warn ("L'API ne repond pas encore. Lancez Ollama depuis le menu Demarrer, "
                "puis relancez ce script ou verifiez avec : curl.exe http://127.0.0.1:11434")
}

if ($Model) {
    Write-Step "Telechargement du modele $Model"
    & ollama.exe pull $Model
    if ($LASTEXITCODE -ne 0) {
        throw "Le telechargement du modele $Model a echoue (code $LASTEXITCODE)."
    }
    Write-Ok "Modele $Model installe"
}

Write-Host ""
Write-Host "Installation terminee." -ForegroundColor Green
Write-Host ""
Write-Host "Prochaines etapes :"
Write-Host "  ollama list                 # voir les modeles disponibles"
Write-Host "  ollama pull qwen3.5:9b      # exemple de modele d'agent"
Write-Host "  ollama run qwen3.5:9b       # test rapide en terminal"
Write-Host ""
Write-Host "API locale : http://127.0.0.1:11434"
Write-Host "Ne pas exposer ce port directement a Internet."
