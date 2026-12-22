# Entry point for players on Windows: top.ps1 identify|doctor|prepare|run (tools/top.py; `top.ps1 --help`).
# Uses the Python bundled in runtime\python of a release archive, else a Python 3.11 or newer on the PATH.
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$py = $env:TOP_PYTHON
$pyArgs = @()
if (-not $py) {
    $bundled = Join-Path $root "runtime\python\python.exe"
    if (Test-Path $bundled) { $py = $bundled }
}
if (-not $py) {
    foreach ($c in @("py", "python3", "python")) {
        $cmd = Get-Command $c -ErrorAction SilentlyContinue
        if (-not $cmd) { continue }
        $pa = @()
        if ($c -eq "py") { $pa = @("-3") }
        & $cmd.Source @pa -c "import sys; sys.exit(sys.version_info < (3, 11))" 2>$null
        if ($LASTEXITCODE -eq 0) { $py = $cmd.Source; $pyArgs = $pa; break }
    }
}
if (-not $py) {
    [Console]::Error.WriteLine("top: Python 3.11 or newer is needed (https://www.python.org/downloads/)")
    exit 1
}
& $py @pyArgs (Join-Path $root "tools\top.py") @args
exit $LASTEXITCODE
