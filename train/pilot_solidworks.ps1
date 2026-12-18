[CmdletBinding()]
param(
    [Parameter(Position = 0)]
    [string]$DrawingPath
)

# SolidWorks 2023 drawing-reference pilot.
# Reads ONE drawing through an already-running SolidWorks instance.
# It opens the drawing silently and read-only, never opens the referenced model,
# never saves, and closes only a document this script itself opened.
# The local JSON stores only path hashes, extension, view indices, scale and
# existence flags. It does not store document names, paths, dimensions or notes.

$ErrorActionPreference = "Stop"

function Get-PathId([string]$PathValue) {
    $normal = [System.IO.Path]::GetFullPath($PathValue).ToLowerInvariant()
    $sha = [System.Security.Cryptography.SHA256]::Create()
    try {
        $bytes = [System.Text.Encoding]::UTF8.GetBytes($normal)
        $digest = $sha.ComputeHash($bytes)
        return ([System.BitConverter]::ToString($digest).Replace("-", "").Substring(0, 16))
    } finally {
        $sha.Dispose()
    }
}

function Find-OpenDocumentByPath($Application, [string]$TargetPath) {
    # GetDocuments is more reliable through PowerShell's COM late binding than
    # GetOpenDocumentByName on some SolidWorks/Windows combinations.
    $target = [System.IO.Path]::GetFullPath($TargetPath)
    $documents = @($Application.GetDocuments())
    foreach ($openDocument in $documents) {
        if ($null -eq $openDocument) { continue }
        $openPath = ""
        try { $openPath = [string]$openDocument.GetPathName() } catch { continue }
        if ([string]::IsNullOrWhiteSpace($openPath)) { continue }
        try { $openPath = [System.IO.Path]::GetFullPath($openPath) } catch { continue }
        if ([string]::Equals($openPath, $target, [System.StringComparison]::OrdinalIgnoreCase)) {
            return $openDocument
        }
    }
    return $null
}

if ([string]::IsNullOrWhiteSpace($DrawingPath)) {
    $DrawingPath = Read-Host "Enter the full path or basename of ONE .slddrw file"
}
$DrawingPath = $DrawingPath.Trim().Trim('"')

if (-not [string]::IsNullOrWhiteSpace($DrawingPath) -and
    [System.IO.Path]::GetExtension($DrawingPath) -eq "") {
    # Explorer often hides known extensions; accept the typed basename.
    $withDrawingExtension = $DrawingPath + ".slddrw"
    if (Test-Path -LiteralPath $withDrawingExtension -PathType Leaf) {
        $DrawingPath = $withDrawingExtension
    }
}

if ([string]::IsNullOrWhiteSpace($DrawingPath) -or
    [System.IO.Path]::GetExtension($DrawingPath).ToLowerInvariant() -ne ".slddrw" -or
    -not (Test-Path -LiteralPath $DrawingPath -PathType Leaf)) {
    Write-Error "File not found. Enter one .slddrw path or its basename without the hidden extension. Nothing was opened."
    exit 2
}
$DrawingPath = [System.IO.Path]::GetFullPath($DrawingPath)

# Attach only to an already running SolidWorks. Do not create a hidden instance.
try {
    $swApp = [System.Runtime.InteropServices.Marshal]::GetActiveObject("SldWorks.Application")
} catch {
    Write-Error "Could not attach to a running SolidWorks instance. Start SolidWorks 2023 and retry."
    exit 3
}

# Refuse an already-open target: it could contain unsaved user edits.
try {
    $existing = Find-OpenDocumentByPath $swApp $DrawingPath
} catch {
    $comDetail = $_.Exception.Message
    Write-Error ("Could not enumerate SolidWorks documents safely ({0}). Nothing was opened." -f $comDetail)
    exit 4
}
if ($null -ne $existing) {
    Write-Error "The selected drawing is already open. Close it without saving (if unchanged), then retry."
    exit 5
}

$previousDoc = $null
$previousTitle = ""
try { $previousDoc = $swApp.ActiveDoc } catch {}
if ($null -ne $previousDoc) {
    try { $previousTitle = [string]$previousDoc.GetTitle() } catch {}
}

$doc = $null
$openedByScript = $false
$openAttempted = $false
$failure = $null
$errors = 0
$warnings = 0

try {
    # swDocumentTypes_e.swDocDRAWING = 3
    # swOpenDocOptions_Silent = 1; swOpenDocOptions_ReadOnly = 2; combined = 3.
    $openAttempted = $true
    $doc = $swApp.OpenDoc6($DrawingPath, 3, 3, "", [ref]$errors, [ref]$warnings)
    if ($null -eq $doc) {
        try { $doc = Find-OpenDocumentByPath $swApp $DrawingPath } catch {}
    }
    if ($null -eq $doc) {
        throw "SolidWorks did not return a drawing document."
    }
    $openedByScript = $true

    $isReadOnly = $false
    try { $isReadOnly = [bool]$doc.IsOpenedReadOnly() } catch {}
    if (-not $isReadOnly) {
        throw "SolidWorks did not confirm read-only mode; no drawing data was inspected."
    }

    $sheetCount = 0
    try { $sheetCount = @($doc.GetSheetNames()).Count } catch {}

    $views = @()
    $view = $null
    try { $view = $doc.GetFirstView() } catch {}
    $viewIndex = 0
    while ($null -ne $view -and $viewIndex -lt 200) {
        $modelPath = ""
        $modelExtension = ""
        $modelExists = $false
        $modelId = ""
        $scale = $null

        # Index zero is normally the sheet-format view, not a model view.
        if ($viewIndex -gt 0) {
            try { $modelPath = [string]$view.GetReferencedModelName() } catch {}
            if (-not [string]::IsNullOrWhiteSpace($modelPath)) {
                if (-not [System.IO.Path]::IsPathRooted($modelPath)) {
                    $modelPath = Join-Path (Split-Path -Parent $DrawingPath) $modelPath
                }
                $modelExtension = [System.IO.Path]::GetExtension($modelPath).ToLowerInvariant()
                $modelId = Get-PathId $modelPath
                $modelExists = Test-Path -LiteralPath $modelPath -PathType Leaf -ErrorAction SilentlyContinue
            }
            try { $scale = [double]$view.ScaleDecimal } catch {}
        }

        $views += [pscustomobject]@{
            view_index = $viewIndex
            is_sheet_format_view = ($viewIndex -eq 0)
            model_id = $modelId
            model_extension = $modelExtension
            model_file_exists = [bool]$modelExists
            scale_decimal = $scale
        }

        $nextView = $null
        try { $nextView = $view.GetNextView() } catch { break }
        $view = $nextView
        $viewIndex++
    }

    if ($viewIndex -ge 200) {
        throw "The view-chain safety limit was reached; no report was written."
    }

    $report = [pscustomobject]@{
        schema = "alice-solidworks-reference-pilot-v1"
        drawing_id = Get-PathId $DrawingPath
        drawing_extension = ".slddrw"
        opened_read_only = $isReadOnly
        sheets_reported_by_solidworks = $sheetCount
        view_chain_count = $views.Count
        note = "One GetFirstView/GetNextView chain only; not yet a complete multi-sheet or training export."
        open_errors_code = [int]$errors
        open_warnings_code = [int]$warnings
        views = $views
    }

    $outputDir = Join-Path $env:LOCALAPPDATA "AliceSolidWorksPilot"
    New-Item -ItemType Directory -Path $outputDir -Force | Out-Null
    $stamp = Get-Date -Format "yyyyMMdd-HHmmss"
    $outputPath = Join-Path $outputDir ("reference-pilot-{0}.json" -f $stamp)
    $json = $report | ConvertTo-Json -Depth 8
    $utf8NoBom = [System.Text.UTF8Encoding]::new($false)
    [System.IO.File]::WriteAllText($outputPath, $json, $utf8NoBom)

    $referenceCount = @($views | Where-Object { -not [string]::IsNullOrWhiteSpace($_.model_id) }).Count
    Write-Output "Pilot completed."
    Write-Output ("Opened read-only: {0}; sheets: {1}; view-chain entries: {2}; model references: {3}" -f `
        $isReadOnly, $sheetCount, $views.Count, $referenceCount)
    Write-Output "The JSON is local under %LOCALAPPDATA%\AliceSolidWorksPilot."
    Write-Output "It contains no source paths, document names, dimensions or note text. Do not upload it yet."
} catch {
    $failure = $_.Exception.Message
} finally {
    # If OpenDoc6 threw after opening, close only when this invocation had no
    # target open beforehand and SolidWorks confirms read-only mode.
    if ($openAttempted -and -not $openedByScript) {
        try {
            $candidate = Find-OpenDocumentByPath $swApp $DrawingPath
            if ($null -ne $candidate -and [bool]$candidate.IsOpenedReadOnly()) {
                $doc = $candidate
                $openedByScript = $true
            }
        } catch {}
    }
    if ($openedByScript -and $null -ne $doc) {
        try {
            $title = [string]$doc.GetTitle()
            $swApp.CloseDoc($title)
        } catch {}
    }
    if (-not [string]::IsNullOrWhiteSpace($previousTitle)) {
        try {
            $activateErrors = 0
            $swApp.ActivateDoc3($previousTitle, $false, 0, [ref]$activateErrors) | Out-Null
        } catch {}
    }
}

if ($null -ne $failure) {
    Write-Error ("Pilot stopped safely: {0}" -f $failure)
    exit 6
}
