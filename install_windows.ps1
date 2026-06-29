param(
    [switch]$BootstrapDatabase,
    [switch]$RequireRedis,
    [string]$Python = "python",
    [string]$MysqlExe = "mysql"
)

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $Root

function Write-Step($Message) {
    Write-Host ""
    Write-Host "==> $Message" -ForegroundColor Cyan
}

function Require-Command($Command, $Hint) {
    $cmd = Get-Command $Command -ErrorAction SilentlyContinue
    if (-not $cmd) {
        throw "$Command was not found. $Hint"
    }
    return $cmd.Source
}

Write-Step "Checking Python"
$PythonPath = Require-Command $Python "Install Python 3.10+ and ensure it is on PATH."
& $PythonPath -c "import sys; raise SystemExit(0 if sys.version_info >= (3,10) else 1)"
if ($LASTEXITCODE -ne 0) {
    throw "Python 3.10+ is required."
}

Write-Step "Creating virtual environment"
if (-not (Test-Path ".venv")) {
    & $PythonPath -m venv .venv
}
$VenvPython = Join-Path $Root ".venv\Scripts\python.exe"
if (-not (Test-Path $VenvPython)) {
    throw "Virtual environment python not found at $VenvPython"
}

Write-Step "Installing Python dependencies"
& $VenvPython -m pip install --upgrade pip
& $VenvPython -m pip install -r requirements.txt

Write-Step "Preparing .env"
if (-not (Test-Path ".env")) {
    Copy-Item ".env.example" ".env"
    Write-Host "Created .env from .env.example. Edit DB_PASSWORD before MySQL-backed runs." -ForegroundColor Yellow
}

if ($BootstrapDatabase) {
    Write-Step "Bootstrapping MariaDB schema"
    $MysqlPath = Require-Command $MysqlExe "Install MariaDB/MySQL client tools or pass -MysqlExe with the full path."
    & powershell -ExecutionPolicy Bypass -File "scripts\init_database_windows.ps1" -MysqlExe $MysqlPath
}

Write-Step "Verifying installation"
$verifyArgs = @("scripts\verify_install.py")
if ($BootstrapDatabase) { $verifyArgs += "--require-db" }
if ($RequireRedis) { $verifyArgs += "--require-redis" }
& $VenvPython @verifyArgs

Write-Step "Installation complete"
Write-Host "Run UI:       .\scripts\run_app_windows.ps1"
Write-Host "Run backend:  .\scripts\run_backend_windows.ps1 -Source mysql -MaxSymbols 25"
