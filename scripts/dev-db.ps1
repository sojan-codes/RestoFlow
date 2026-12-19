<#
.SYNOPSIS
  Runs a PostgreSQL cluster that belongs only to this project.

.DESCRIPTION
  Uses the PostgreSQL binaries already installed on this machine, but keeps its
  own data directory (.local/pgdata), port and passwords. It never touches a
  PostgreSQL Windows service or any database in it.

  The port is the one in backend/.env, or 5433 for a new cluster. If another
  program has taken it, change it there and start again.

  init    Create the cluster, the "rms" role and database, and backend/.env
  start   Start the cluster
  stop    Stop the cluster
  status  Show whether it is running

.EXAMPLE
  powershell -ExecutionPolicy Bypass -File scripts/dev-db.ps1 init
#>
param(
    [Parameter(Mandatory = $true, Position = 0)]
    [ValidateSet('init', 'start', 'stop', 'status')]
    [string]$Command,
    [int]$Port = 0,
    [string]$PgBin = $env:RMS_PG_BIN
)

$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$local = Join-Path $root '.local'
$data = Join-Path $local 'pgdata'
$log = Join-Path $local 'postgres.log'
$envFile = Join-Path $root 'backend\.env'

if (-not $Port) {
    $Port = 5433
    if ((Test-Path $envFile) -and ((Get-Content $envFile -Raw) -match '(?m)^DATABASE_URL=\S+@[^:/\s]+:(\d+)/')) {
        $Port = [int]$Matches[1]
    }
}

if (-not $PgBin) {
    $found = Get-ChildItem 'C:\Program Files\PostgreSQL\*\bin\initdb.exe' -ErrorAction SilentlyContinue |
        Sort-Object { [int]($_.Directory.Parent.Name) } -Descending | Select-Object -First 1
    if (-not $found) { throw 'PostgreSQL binaries not found. Install PostgreSQL or set RMS_PG_BIN to its bin directory.' }
    $PgBin = $found.DirectoryName
}

function Invoke-Pg {
    param([string]$Exe, [string[]]$Arguments)
    & (Join-Path $PgBin $Exe) @Arguments
    if ($LASTEXITCODE -ne 0) { throw "$Exe failed with exit code $LASTEXITCODE" }
}

function New-Secret {
    param([int]$Bytes = 32)
    $buffer = New-Object byte[] $Bytes
    $rng = [System.Security.Cryptography.RandomNumberGenerator]::Create()
    $rng.GetBytes($buffer)
    $rng.Dispose()
    # Hex only, so the value is safe inside a URL, an .env file and SQL quotes.
    return -join ($buffer | ForEach-Object { $_.ToString('x2') })
}

function Test-Running {
    & (Join-Path $PgBin 'pg_ctl.exe') status -D $data | Out-Null
    return $LASTEXITCODE -eq 0
}

function Start-Cluster {
    if (Test-Running) { Write-Output "Already running on 127.0.0.1:$Port"; return }
    # Start-Process keeps the server from holding this script's output handles open.
    $startArgs = "start -w -D `"$data`" -l `"$log`" -o `"-p $Port -c listen_addresses=127.0.0.1`""
    $p = Start-Process -FilePath (Join-Path $PgBin 'pg_ctl.exe') -ArgumentList $startArgs -WindowStyle Hidden -PassThru
    $p.WaitForExit()
    if (-not (Test-Running)) { throw "PostgreSQL did not start. See $log" }
    Write-Output "Running on 127.0.0.1:$Port"
}

switch ($Command) {
    'init' {
        if (Test-Path $data) { throw "$data already exists. Use 'start'." }
        if (Test-Path $envFile) { throw "$envFile already exists. Move it away first so it is not overwritten." }
        New-Item -ItemType Directory -Force $local | Out-Null

        $adminPassword = New-Secret
        $appPassword = New-Secret
        $utf8 = New-Object System.Text.UTF8Encoding($false)
        $pwFile = Join-Path $local 'postgres-superuser.txt'
        [IO.File]::WriteAllText($pwFile, $adminPassword, $utf8)

        Invoke-Pg 'initdb.exe' @('-D', $data, '-U', 'postgres', '-E', 'UTF8', '--locale=C',
            '--auth=scram-sha-256', "--pwfile=$pwFile")
        Start-Cluster

        $env:PGPASSWORD = $adminPassword
        try {
            # Not a superuser and no BYPASSRLS: PostgreSQL ignores row-level security
            # for both, so the app must never connect as such a role. CREATEDB is for tests.
            $sql = "CREATE ROLE rms LOGIN CREATEDB NOSUPERUSER NOBYPASSRLS PASSWORD '$appPassword'"
            Invoke-Pg 'psql.exe' @('-h', '127.0.0.1', '-p', "$Port", '-U', 'postgres', '-v', 'ON_ERROR_STOP=1', '-q', '-c', $sql)
            Invoke-Pg 'createdb.exe' @('-h', '127.0.0.1', '-p', "$Port", '-U', 'postgres', '-O', 'rms', 'rms')
        }
        finally { Remove-Item Env:PGPASSWORD }

        $lines = @(
            '# Local development only. Never commit this file.',
            'DJANGO_SETTINGS_MODULE=config.settings.dev',
            "DJANGO_SECRET_KEY=$(New-Secret 50)",
            "DATABASE_URL=postgres://rms:$appPassword@127.0.0.1:$Port/rms",
            ''
        )
        [IO.File]::WriteAllText($envFile, ($lines -join "`n"), $utf8)
        Write-Output "Created database 'rms' and wrote $envFile"
    }
    'start' {
        if (-not (Test-Path $data)) { throw "No cluster yet. Run 'init' first." }
        Start-Cluster
    }
    'stop' { Invoke-Pg 'pg_ctl.exe' @('stop', '-D', $data, '-m', 'fast') }
    'status' {
        if (Test-Running) { Write-Output "Running on 127.0.0.1:$Port" } else { Write-Output 'Not running' }
    }
}
