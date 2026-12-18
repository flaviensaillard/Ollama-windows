[CmdletBinding()]
param(
    [Parameter(Position = 0)]
    [string]$Root
)

# Read-only inventory of file extensions and sizes.
# Does not open file contents, modify files, or write an inventory to disk.
# Output intentionally excludes paths and filenames.

if ([string]::IsNullOrWhiteSpace($Root)) {
    $Root = Read-Host "Enter the local root folder to inspect"
}

if (-not (Test-Path -LiteralPath $Root -PathType Container)) {
    Write-Error "The supplied root is not an accessible folder. No files were scanned."
    exit 2
}

$resolvedRoot = Resolve-Path -LiteralPath $Root -ErrorAction Stop
if ($resolvedRoot.Provider.Name -ne "FileSystem") {
    Write-Error "Only a local or network filesystem folder can be scanned."
    exit 2
}

$counts = @{}
$bytesByExtension = @{}
$totalFiles = 0
$totalBytes = [long]0
$Error.Clear()

Get-ChildItem -LiteralPath $resolvedRoot.Path -File -Recurse -ErrorAction SilentlyContinue |
    ForEach-Object {
        $extension = [System.IO.Path]::GetExtension($_.Name).ToLowerInvariant()
        if ([string]::IsNullOrWhiteSpace($extension)) {
            $extension = "[no extension]"
        }

        if (-not $counts.ContainsKey($extension)) {
            $counts[$extension] = 0
            $bytesByExtension[$extension] = [long]0
        }

        $counts[$extension] = [int]$counts[$extension] + 1
        $bytesByExtension[$extension] = [long]$bytesByExtension[$extension] + [long]$_.Length
        $totalFiles++
        $totalBytes += [long]$_.Length
    }

$scanErrors = $Error.Count

Write-Output "Inventaire local en lecture seule termine."
Write-Output "Aucun contenu ouvert ; aucun fichier modifie ; aucun rapport enregistre."
Write-Output ("Fichiers comptes : {0} ; taille totale : {1:N2} Gio" -f $totalFiles, ($totalBytes / 1GB))
Write-Output ("Entrees inaccessibles : {0} (chemins non affiches)" -f $scanErrors)
Write-Output ""

$rows = foreach ($extension in $counts.Keys) {
    [pscustomobject]@{
        Extension = $extension
        Files = [int]$counts[$extension]
        Size_GiB = [math]::Round(([long]$bytesByExtension[$extension] / 1GB), 3)
    }
}

if ($rows) {
    $rows | Sort-Object -Property Files -Descending | Format-Table -AutoSize
} else {
    Write-Output "No files found below the selected root."
}
