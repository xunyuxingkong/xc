# Run from the repository on Windows after installing desktop requirements and PyInstaller.
$ErrorActionPreference = 'Stop'
Push-Location (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '..'))
try {
    python -m PyInstaller --name xc --onedir --noconfirm --paths . --distpath data/release/dist --workpath data/release/work --specpath data/release scripts/desktop_entry.py
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
} finally {
    Pop-Location
}
