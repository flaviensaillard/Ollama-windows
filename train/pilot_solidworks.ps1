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

function Invoke-ComMethod {
    param(
        [Parameter(Mandatory = $true)] [object]$Target,
        [Parameter(Mandatory = $true)] [string]$Name,
        [object[]]$Arguments = @(),
        [int[]]$ByRefIndexes = @()
    )

    # Use the .NET IDispatch InvokeMethod binder rather than PowerShell's COM
    # member adapter. SolidWorks 2023 can return TYPE_E_ELEMENTNOTFOUND when
    # that adapter asks its type library to enumerate methods like GetDocuments.
    $flags = [System.Reflection.BindingFlags]::Public -bor
             [System.Reflection.BindingFlags]::Instance -bor
             [System.Reflection.BindingFlags]::InvokeMethod
    $argsCopy = [object[]]$Arguments
    if ($ByRefIndexes.Count -gt 0) {
        $modifier = [System.Reflection.ParameterModifier]::new($argsCopy.Length)
        foreach ($index in $ByRefIndexes) {
            $modifier[$index] = $true
        }
        $modifiers = [System.Reflection.ParameterModifier[]]@($modifier)
        return $Target.GetType().InvokeMember(
            $Name, $flags, $null, $Target, $argsCopy, $modifiers,
            [System.Globalization.CultureInfo]::InvariantCulture, $null
        )
    }
    return $Target.GetType().InvokeMember(
        $Name, $flags, $null, $Target, $argsCopy
    )
}

function Get-ComProperty {
    param(
        [Parameter(Mandatory = $true)] [object]$Target,
        [Parameter(Mandatory = $true)] [string]$Name
    )
    $flags = [System.Reflection.BindingFlags]::Public -bor
             [System.Reflection.BindingFlags]::Instance -bor
             [System.Reflection.BindingFlags]::GetProperty
    return $Target.GetType().InvokeMember(
        $Name, $flags, $null, $Target, [object[]]@()
    )
}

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
    # Refuse to proceed if any open document cannot be inspected: otherwise an
    # unsaved target could be mistaken for a new read-only open.
    $target = [System.IO.Path]::GetFullPath($TargetPath)
    try {
        $documents = @(Invoke-ComMethod -Target $Application -Name "GetDocuments")
    } catch {
        throw ("GetDocuments via IDispatch failed: {0}" -f $_.Exception.Message)
    }
    foreach ($openDocument in $documents) {
        if ($null -eq $openDocument) { continue }
        try {
            $openPath = [string](Invoke-ComMethod -Target $openDocument -Name "GetPathName")
        } catch {
            throw ("GetPathName via IDispatch failed: {0}" -f $_.Exception.Message)
        }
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
try { $previousDoc = Get-ComProperty -Target $swApp -Name "ActiveDoc" } catch {}
if ($null -ne $previousDoc) {
    try { $previousTitle = [string](Invoke-ComMethod -Target $previousDoc -Name "GetTitle") } catch {}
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
    $openArgs = [object[]]@($DrawingPath, 3, 3, "", [int]0, [int]0)
    $doc = Invoke-ComMethod -Target $swApp -Name "OpenDoc6" `
        -Arguments $openArgs -ByRefIndexes ([int[]]@(4, 5))
    $errors = [int]$openArgs[4]
    $warnings = [int]$openArgs[5]
    if ($null -eq $doc) {
        try { $doc = Find-OpenDocumentByPath $swApp $DrawingPath } catch {}
    }
    if ($null -eq $doc) {
        throw "SolidWorks did not return a drawing document."
    }
    $openedByScript = $true

    $isReadOnly = $false
    try { $isReadOnly = [bool](Invoke-ComMethod -Target $doc -Name "IsOpenedReadOnly") } catch {}
    if (-not $isReadOnly) {
        throw "SolidWorks did not confirm read-only mode; no drawing data was inspected."
    }

    $sheetCount = 0
    try { $sheetCount = @(Invoke-ComMethod -Target $doc -Name "GetSheetNames").Count } catch {}

    $views = @()
    $view = $null
    try { $view = Invoke-ComMethod -Target $doc -Name "GetFirstView" } catch {}
    $viewIndex = 0
    while ($null -ne $view -and $viewIndex -lt 200) {
        $modelPath = ""
        $modelExtension = ""
        $modelExists = $false
        $modelId = ""
        $scale = $null

        # Index zero is normally the sheet-format view, not a model view.
        if ($viewIndex -gt 0) {
            try { $modelPath = [string](Invoke-ComMethod -Target $view -Name "GetReferencedModelName") } catch {}
            if (-not [string]::IsNullOrWhiteSpace($modelPath)) {
                if (-not [System.IO.Path]::IsPathRooted($modelPath)) {
                    $modelPath = Join-Path (Split-Path -Parent $DrawingPath) $modelPath
                }
                $modelExtension = [System.IO.Path]::GetExtension($modelPath).ToLowerInvariant()
                $modelId = Get-PathId $modelPath
                $modelExists = Test-Path -LiteralPath $modelPath -PathType Leaf -ErrorAction SilentlyContinue
            }
            try { $scale = [double](Get-ComProperty -Target $view -Name "ScaleDecimal") } catch {}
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
        try { $nextView = Invoke-ComMethod -Target $view -Name "GetNextView" } catch { break }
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
            if ($null -ne $candidate -and [bool](Invoke-ComMethod -Target $candidate -Name "IsOpenedReadOnly")) {
                $doc = $candidate
                $openedByScript = $true
            }
        } catch {}
    }
    if ($openedByScript -and $null -ne $doc) {
        try {
            $title = [string](Invoke-ComMethod -Target $doc -Name "GetTitle")
            Invoke-ComMethod -Target $swApp -Name "CloseDoc" -Arguments ([object[]]@($title)) | Out-Null
        } catch {}
    }
    if (-not [string]::IsNullOrWhiteSpace($previousTitle)) {
        try {
            $activateArgs = [object[]]@($previousTitle, $false, 0, [int]0)
            Invoke-ComMethod -Target $swApp -Name "ActivateDoc3" `
                -Arguments $activateArgs -ByRefIndexes ([int[]]@(3)) | Out-Null
        } catch {}
    }
}

if ($null -ne $failure) {
    Write-Error ("Pilot stopped safely: {0}" -f $failure)
    exit 6
}
