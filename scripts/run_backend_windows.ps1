param(
    [ValidateSet("mysql", "eodhd")]
    [string]$Source = "mysql",
    [int]$MaxSymbols = 25,
    [string]$Symbols = "",
    [string]$StartDate = "2024-01-01",
    [string]$EndDate = ""
)

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent (Split-Path -Parent $MyInvocation.MyCommand.Path)
Set-Location $Root
$Python = Join-Path $Root ".venv\Scripts\python.exe"
if (-not (Test-Path $Python)) {
    throw "Virtual environment missing. Run .\install_windows.ps1 first."
}

$Args = @("run_backend_backtest.py", "--source", $Source, "--max-symbols", "$MaxSymbols", "--start-date", $StartDate)
if ($EndDate) { $Args += @("--end-date", $EndDate) }
if ($Symbols) { $Args += @("--symbols", $Symbols) }
& $Python @Args
