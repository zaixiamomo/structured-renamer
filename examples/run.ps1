# structured-renamer example runner
#
# Usage (from the repo root):
#   powershell -ExecutionPolicy Bypass -File examples/run.ps1
#
# Samples are copied to a temp directory before running, so the files
# under examples/ are never modified. The state directory is also temp.
# Default temp root: %TEMP%\sr-examples (override with -WorkRoot).

param(
    [string]$WorkRoot = (Join-Path $env:TEMP "sr-examples")
)

$ErrorActionPreference = "Stop"
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$env:PYTHONIOENCODING = "utf-8"

$repo = Split-Path -Parent $PSScriptRoot
$sr = Join-Path $repo ".venv\Scripts\sr.exe"
if (-not (Test-Path $sr)) {
    $sr = "sr"
}

if (Test-Path $WorkRoot) {
    Remove-Item $WorkRoot -Recurse -Force
}
New-Item -ItemType Directory -Force $WorkRoot | Out-Null
$env:SR_STATE_DIR = Join-Path $WorkRoot "state"

function Section([string]$Text) {
    Write-Host ""
    Write-Host "==== $Text ====" -ForegroundColor Cyan
}

function Prepare([string]$Name) {
    $target = Join-Path $WorkRoot $Name
    New-Item -ItemType Directory -Force $target | Out-Null
    Copy-Item (Join-Path $PSScriptRoot "$Name\*") $target -Recurse -Force
    return $target
}

function Get-BatchId([string]$Directory, [string]$Rule) {
    $json = (& $sr plan --json --dir $Directory --rule $Rule) -join "`n"
    $code = $LASTEXITCODE
    Write-Host "[plan exit $code]" -ForegroundColor DarkGray
    return ($json | ConvertFrom-Json).id
}

# ---------------------------------------------------------------------------
Section "basic: plan -> apply -> undo -> redo"
$dir = Prepare "basic"
$id = Get-BatchId (Join-Path $dir "files") (Join-Path $dir "rule.yaml")
& $sr show $id
& $sr apply $id
& $sr undo $id
& $sr redo $id
& $sr list --dir (Join-Path $dir "files")

# ---------------------------------------------------------------------------
Section "blocked: fill a human decision"
$dir = Prepare "blocked"
$files = Join-Path $dir "files"
$id = Get-BatchId $files (Join-Path $dir "rule.yaml")
& $sr show $id
& $sr edit --print $id
$sheet = [ordered]@{}
$sheet[(Join-Path $files "A.txt")] = @{ year = "2024" }
($sheet | ConvertTo-Json -Depth 5) | & $sr edit --stdin $id
& $sr apply $id

# ---------------------------------------------------------------------------
Section "specificity: digits branch wins"
$dir = Prepare "specificity"
$id = Get-BatchId (Join-Path $dir "files") (Join-Path $dir "rule.yaml")
& $sr show $id

# ---------------------------------------------------------------------------
Section "conditions: render branches and suffix"
$dir = Prepare "conditions"
$id = Get-BatchId (Join-Path $dir "files") (Join-Path $dir "rule.yaml")
& $sr show $id

# ---------------------------------------------------------------------------
Section "plugin: lookup hit and miss"
$dir = Prepare "plugin"
$id = Get-BatchId (Join-Path $dir "files") (Join-Path $dir "rule.yaml")
& $sr show $id

Section "plugin: field policy turns a miss into a fillable block"
$env:SR_STATE_DIR = Join-Path $WorkRoot "state-fillable"
$id = Get-BatchId (Join-Path $dir "files") (Join-Path $dir "rule-fillable.yaml")
& $sr show $id
& $sr edit --print $id

# ---------------------------------------------------------------------------
Section "unmatched"
$dir = Prepare "unmatched"
$id = Get-BatchId (Join-Path $dir "files") (Join-Path $dir "rule.yaml")
& $sr show $id

# ---------------------------------------------------------------------------
Section "unchanged"
$dir = Prepare "unchanged"
$id = Get-BatchId (Join-Path $dir "files") (Join-Path $dir "rule.yaml")
& $sr show $id

# ---------------------------------------------------------------------------
Section "conflict"
$dir = Prepare "conflict"
$id = Get-BatchId (Join-Path $dir "files") (Join-Path $dir "rule.yaml")
& $sr show $id

Write-Host ""
Write-Host "Done. Temp workspace: $WorkRoot" -ForegroundColor Green
Write-Host "Files under examples/ were not modified."
