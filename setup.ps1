[CmdletBinding()]
param([switch]$Offline, [switch]$VerifyOnly)

$ErrorActionPreference = 'Stop'
Push-Location $PSScriptRoot
try {
    function Invoke-EezeeTool([string]$Program, [string[]]$Arguments) {
        & $Program @Arguments
        if ($LASTEXITCODE -ne 0) { throw "$Program failed with exit code $LASTEXITCODE" }
    }

    $python = Join-Path $PSScriptRoot '.venv\Scripts\python.exe'
    if ($VerifyOnly -and -not (Test-Path -LiteralPath $python)) {
        throw 'Python environment missing. Run setup.ps1 first.'
    }
    $interpreter = if (Test-Path -LiteralPath $python) { $python } else { 'python' }
    & $interpreter -B -c 'import sys; sys.exit(sys.version_info < (3,12))'
    if ($LASTEXITCODE -ne 0) { throw 'Python 3.12 or newer is required.' }
    if (-not $VerifyOnly) {
        if (-not (Test-Path -LiteralPath $python)) {
            Invoke-EezeeTool 'python' @('-m', 'venv', '.venv')
        }
        $install = @('-m', 'pip', 'install', '--disable-pip-version-check', '-r', 'requirements/requirements.lock')
        $packages = @('--dir', 'frontend', 'install', '--ignore-scripts', '--frozen-lockfile')
        if ($Offline) {
            $install += @('--no-index', '--find-links', 'runtime\wheels')
            $packages += '--offline'
        }
        Invoke-EezeeTool $python $install
        Invoke-EezeeTool 'pnpm' $packages
        Invoke-EezeeTool 'pnpm' @('--dir', 'frontend', 'run', 'build')
    }

    Invoke-EezeeTool $python @('-B', '-m', 'pip', 'check')
    Invoke-EezeeTool $python @('-B', '-m', 'unittest', 'discover', '-s', 'tests', '-v')
    Invoke-EezeeTool $python @('-B', 'run.py', '--check')
} finally {
    Pop-Location
}
