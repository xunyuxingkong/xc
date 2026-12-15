# Run on Windows after installing requirements-desktop.txt and PyInstaller 6.12.0.
param(
    [string]$Python = 'python',
    [string]$Output = 'data/release',
    [switch]$Console
)

$ErrorActionPreference = 'Stop'
Push-Location (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '..'))
try {
    $xcMode = if ($Console) { '--console' } else { '--windowed' }
    $katexDirectory = Join-Path (Get-Location).Path 'xc/assets/katex'
    $uiDirectory = Join-Path (Get-Location).Path 'xc/assets/ui'
    $xcArguments = @('-m', 'PyInstaller', '--name', 'xc', '--onedir', $xcMode, '--noconfirm', '--paths', '.',
        '--add-data', "$katexDirectory;xc/assets/katex", '--add-data', "$uiDirectory;xc/assets/ui",
        '--distpath', (Join-Path $Output 'dist'),
        '--workpath', (Join-Path $Output 'work'), '--specpath', $Output, 'scripts/desktop_entry.py')
    & $Python @xcArguments
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
} finally {
    Pop-Location
}
