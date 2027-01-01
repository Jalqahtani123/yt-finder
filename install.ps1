# Installs ScoutOS with Docker Desktop and starts it. Safe to run again: your data and settings are never changed.
# If Windows refuses to run it: powershell -ExecutionPolicy Bypass -File .\install.ps1
$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot

function Stop-Install([string]$Message) {
    Write-Host "`nScoutOS was not started. $Message" -ForegroundColor Red
    exit 1
}

# A value from the environment, or from .env, or the default. The same order Docker Compose uses.
function Get-Setting([string]$Name, [string]$Default = '') {
    $value = [Environment]::GetEnvironmentVariable($Name)
    if (-not $value -and (Test-Path -LiteralPath .env)) {
        $line = Get-Content -LiteralPath .env | Where-Object { $_ -match "^\s*$Name=" } | Select-Object -Last 1
        if ($line) { $value = (($line -split '=', 2)[1] -replace '\s#.*$', '').Trim().Trim('"', "'") }
    }
    if ($value) { $value } else { $Default }
}

# True if the command worked. Windows PowerShell would treat progress text from Docker as an error.
function Test-Docker([string[]]$Arguments) {
    $ErrorActionPreference = 'Continue'
    & docker @Arguments *> $null
    $LASTEXITCODE -eq 0
}

if (-not (Get-Command docker -ErrorAction SilentlyContinue)) {
    Stop-Install 'Docker is not installed. Get Docker Desktop at https://docs.docker.com/desktop/setup/install/windows-install/'
}
if (-not (Test-Docker 'compose', 'version')) { Stop-Install 'Docker Compose is missing. Update Docker Desktop.' }
if (-not (Test-Docker 'info')) { Stop-Install 'Docker is not running. Start Docker Desktop and try again.' }

$data = Get-Setting 'SCOUTOS_DATA' './data'
$port = Get-Setting 'SCOUTOS_PORT' '8088'
$image = Get-Setting 'SCOUTOS_IMAGE'
# A plain name is a Docker volume, which Docker creates.
if ($data -match '[\\/]') { New-Item -ItemType Directory -Force -Path $data | Out-Null }

$ErrorActionPreference = 'Continue'
if ($image) {
    Write-Host "Getting $image"
    docker compose pull
    if ($LASTEXITCODE -ne 0) { Stop-Install 'The image could not be downloaded.' }
    docker compose up -d
} else {
    Write-Host 'Building ScoutOS. The first time takes a few minutes'
    docker compose up -d --build
}
if ($LASTEXITCODE -ne 0) { Stop-Install 'Docker shows the reason above.' }

Write-Host 'Waiting for ScoutOS to be ready'
$ask = "import urllib.request as r; r.urlopen('http://127.0.0.1:8088/api/health', timeout=4)"
$ready = $false
foreach ($try in 1..120) {
    if (Test-Docker 'compose', 'exec', '-T', 'scoutos', 'python', '-c', $ask) { $ready = $true; break }
    Start-Sleep -Seconds 2
}
if (-not $ready) {
    docker compose logs --tail 30 scoutos
    Stop-Install 'It did not answer in time. The last lines of its log are above.'
}

Write-Host "`nScoutOS is running: http://localhost:$port`n" -ForegroundColor Green
if (-not (Get-Setting 'ENCRYPTION_KEY')) {
    Write-Host "Keep a copy of $data/.encryption_key somewhere safe. Without it, saved API keys and"
    Write-Host 'passwords cannot be read again, not even from a backup.'
}
Write-Host 'To update later, run .\update.ps1'
exit 0
