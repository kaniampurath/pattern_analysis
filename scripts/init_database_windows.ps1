param(
    [string]$MysqlExe = "mysql",
    [string]$RootUser = "root",
    [string]$RootPassword = "",
    [string]$DbName = "",
    [string]$AppUser = "",
    [string]$AppPassword = "",
    [string]$HostName = "localhost",
    [int]$Port = 3307,
    [switch]$SkipUserCreate
)

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent (Split-Path -Parent $MyInvocation.MyCommand.Path)
Set-Location $Root

function Read-EnvFile($Path) {
    $values = @{}
    if (Test-Path $Path) {
        Get-Content $Path | ForEach-Object {
            $line = $_.Trim()
            if ($line -and -not $line.StartsWith("#") -and $line.Contains("=")) {
                $idx = $line.IndexOf("=")
                $key = $line.Substring(0, $idx).Trim()
                $value = $line.Substring($idx + 1).Trim().Trim('"').Trim("'")
                $values[$key] = $value
            }
        }
    }
    return $values
}

function Escape-SqlString($Value) {
    return ($Value -replace "'", "''")
}

$envValues = Read-EnvFile ".env"
if (-not $DbName) { $DbName = $envValues["DB_NAME"]; if (-not $DbName) { $DbName = "myts" } }
if (-not $AppUser) { $AppUser = $envValues["DB_USER"]; if (-not $AppUser) { $AppUser = "tradeuser" } }
if (-not $AppPassword) { $AppPassword = $envValues["DB_PASSWORD"] }
if (-not $Port -and $envValues["DB_PORT"]) { $Port = [int]$envValues["DB_PORT"] }

if (-not (Get-Command $MysqlExe -ErrorAction SilentlyContinue)) {
    throw "mysql client not found. Install MariaDB/MySQL client or pass -MysqlExe."
}

if (-not $SkipUserCreate -and (-not $AppPassword -or $AppPassword -eq "change-me")) {
    throw "Set DB_PASSWORD in .env or pass -AppPassword before creating the application user."
}

$DbNameSafe = $DbName -replace "``", "````"
$AppUserSql = Escape-SqlString $AppUser
$AppPasswordSql = Escape-SqlString $AppPassword

$rootArgs = @("-h", $HostName, "-P", "$Port", "-u", $RootUser)
if ($RootPassword) { $rootArgs += "-p$RootPassword" }

if (-not $SkipUserCreate) {
    $bootstrapSql = @"
CREATE DATABASE IF NOT EXISTS ``$DbNameSafe`` CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
CREATE USER IF NOT EXISTS '$AppUserSql'@'%' IDENTIFIED BY '$AppPasswordSql';
CREATE USER IF NOT EXISTS '$AppUserSql'@'localhost' IDENTIFIED BY '$AppPasswordSql';
GRANT SELECT, INSERT, UPDATE, DELETE, CREATE, ALTER, INDEX, DROP ON ``$DbNameSafe``.* TO '$AppUserSql'@'%';
GRANT SELECT, INSERT, UPDATE, DELETE, CREATE, ALTER, INDEX, DROP ON ``$DbNameSafe``.* TO '$AppUserSql'@'localhost';
FLUSH PRIVILEGES;
"@
    $bootstrapSql | & $MysqlExe @rootArgs
} else {
    "CREATE DATABASE IF NOT EXISTS ``$DbNameSafe`` CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;" | & $MysqlExe @rootArgs
}

& $MysqlExe @rootArgs $DbName --execute="source sql/001_pattern_analysis_schema.sql"
Write-Host "Database bootstrap complete for $DbName."
