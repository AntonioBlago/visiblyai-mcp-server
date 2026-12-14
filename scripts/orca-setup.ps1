# Setup fuer neue Orca-Worktrees (Aufruf ueber orca.yaml, Arbeitsordner = neuer Worktree).
# Orca setzt ORCA_ROOT_PATH (Haupt-Checkout) und ORCA_WORKTREE_PATH (neuer Worktree).
# Das Skript ist idempotent: ein zweiter Lauf ueberspringt Vorhandenes.
# -DryRun zeigt nur an, was passieren wuerde (keine Kopien, keine Installation).
# Es legt bewusst KEINE Junctions oder Symlinks auf den Haupt-Checkout an: Orca loescht Worktrees
# beim Archivieren, ein Loeschvorgang durch eine Junction wuerde Dateien im Haupt-Checkout treffen.
param([switch]$DryRun)

$ErrorActionPreference = 'Stop'

# --- Konfiguration dieses Repos ---------------------------------------------------------------
# Env-Kandidaten (relativ). Kopiert wird nur, was im Haupt-Checkout existiert, im Worktree fehlt
# und von git als ignoriert bestaetigt wird.
$EnvKandidaten = @('.env', '.env.local', 'backend/.env', 'backend/.env.local', 'frontend/.env', 'frontend/.env.local')
# Python-Umgebung: Ordner der .venv (relativ) und pip-Schritte (je Eintrag eine Zeichenkette mit den Argumenten nach "pip install").
$VenvOrdner = '.venv'
$PipSchritte = @(
    '-e . pytest'
)
# Node-Ordner (relativ, '.' = Wurzel); installiert wird nur mit package-lock.json.
$NodeOrdner = @()
# -----------------------------------------------------------------------------------------------

function Write-Info([string]$Text) { Write-Host "[orca-setup] $Text" }

function Assert-Exit([string]$Was) {
    if ($LASTEXITCODE -ne 0) {
        Write-Host "[orca-setup] FEHLER: $Was (Exit-Code $LASTEXITCODE)"
        exit 1
    }
}

$Worktree = $env:ORCA_WORKTREE_PATH
if (-not $Worktree) {
    $Worktree = (Get-Location).Path
    Write-Info "ORCA_WORKTREE_PATH nicht gesetzt, nehme den aktuellen Ordner: $Worktree"
}
$Root = $env:ORCA_ROOT_PATH
if (-not $Root) {
    Write-Info 'ORCA_ROOT_PATH nicht gesetzt: Env-Dateien werden nicht kopiert.'
}
if ($DryRun) { Write-Info 'Trockenlauf: es wird nichts veraendert.' }
Set-Location -LiteralPath $Worktree

# 1. Env-Dateien (nur ignorierte, nur fehlende, nie Inhalte ausgeben)
if ($Root -and ((Resolve-Path -LiteralPath $Root).Path -ne (Resolve-Path -LiteralPath $Worktree).Path)) {
    foreach ($rel in $EnvKandidaten) {
        $quelle = Join-Path $Root $rel
        $ziel = Join-Path $Worktree $rel
        if (-not (Test-Path -LiteralPath $quelle -PathType Leaf)) { continue }
        if (Test-Path -LiteralPath $ziel) { Write-Info "Env vorhanden, uebersprungen: $rel"; continue }
        & git -C $Worktree check-ignore -q -- $rel
        if ($LASTEXITCODE -ne 0) {
            Write-Info "Env nicht von git ignoriert, NICHT kopiert: $rel"
            continue
        }
        if ($DryRun) { Write-Info "Trockenlauf: wuerde kopieren: $rel"; continue }
        New-Item -ItemType Directory -Force -Path (Split-Path -Parent $ziel) | Out-Null
        Copy-Item -LiteralPath $quelle -Destination $ziel
        Write-Info "Env kopiert: $rel"
    }
}

# 2. Python
if ($PipSchritte.Count -gt 0) {
    $venv = Join-Path $Worktree $VenvOrdner
    $venvPython = Join-Path $venv 'Scripts\python.exe'
    $uv = Get-Command uv -ErrorAction SilentlyContinue
    if (Test-Path -LiteralPath $venvPython) {
        Write-Info "venv vorhanden: $VenvOrdner"
    } elseif ($DryRun) {
        Write-Info "Trockenlauf: wuerde venv anlegen: $VenvOrdner"
    } elseif ($uv) {
        Write-Info "Lege venv mit uv an: $VenvOrdner"
        & uv venv --python 3.12 $venv
        Assert-Exit 'uv venv'
    } else {
        Write-Info "Lege venv mit py -3.12 an: $VenvOrdner"
        & py -3.12 -m venv $venv
        Assert-Exit 'py -3.12 -m venv'
    }
    foreach ($schritt in $PipSchritte) {
        $pipArgs = @($schritt -split ' ')
        if ($DryRun) { Write-Info ('Trockenlauf: wuerde installieren: pip install ' + ($pipArgs -join ' ')); continue }
        Write-Info ('Installiere: pip install ' + ($pipArgs -join ' '))
        if ($uv) {
            & uv pip install --python $venvPython @pipArgs
        } else {
            & $venvPython -m pip install --disable-pip-version-check @pipArgs
        }
        Assert-Exit ('pip install ' + ($pipArgs -join ' '))
    }
}

# 3. Node
foreach ($ordner in $NodeOrdner) {
    $dir = Join-Path $Worktree $ordner
    if (-not (Test-Path -LiteralPath (Join-Path $dir 'package-lock.json'))) {
        Write-Info "Kein package-lock.json in ${ordner}, uebersprungen."
        continue
    }
    if (Test-Path -LiteralPath (Join-Path $dir 'node_modules')) {
        Write-Info "node_modules vorhanden in ${ordner}, uebersprungen."
        continue
    }
    if ($DryRun) { Write-Info "Trockenlauf: wuerde npm ci ausfuehren in ${ordner}"; continue }
    Write-Info "npm ci in ${ordner}"
    Push-Location -LiteralPath $dir
    try {
        & npm ci --no-audit --no-fund
        Assert-Exit "npm ci in ${ordner}"
    } finally {
        Pop-Location
    }
}

Write-Info 'Fertig.'
exit 0
