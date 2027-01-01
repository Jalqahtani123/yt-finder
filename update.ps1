# Updates ScoutOS. Only the program changes: the data folder, .env, plugins and the encryption key are left alone.
# If Windows refuses to run it: powershell -ExecutionPolicy Bypass -File .\update.ps1
$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot

function Stop-Update([string]$Message) {
    Write-Host "`nNothing was updated. $Message" -ForegroundColor Red
    exit 1
}

$image = $env:SCOUTOS_IMAGE
if (-not $image -and (Test-Path -LiteralPath .env)) {
    $line = Get-Content -LiteralPath .env | Where-Object { $_ -match '^\s*SCOUTOS_IMAGE=' } | Select-Object -Last 1
    if ($line) { $image = ($line -split '=', 2)[1].Trim().Trim('"', "'") }
}
if (-not (Get-Command docker -ErrorAction SilentlyContinue)) { Stop-Update 'Docker is not installed.' }

# From here on the exit code says whether a command worked. Progress text is not an error.
$ErrorActionPreference = 'Continue'
docker info *> $null
if ($LASTEXITCODE -ne 0) { Stop-Update 'Docker is not running. Start Docker Desktop and try again.' }

if ($image) {
    docker compose pull
    if ($LASTEXITCODE -ne 0) { Stop-Update 'The new image could not be downloaded.' }
} else {
    if (-not (Get-Command git -ErrorAction SilentlyContinue)) { Stop-Update 'Git is not installed.' }
    git rev-parse --abbrev-ref '@{u}' *> $null
    if ($LASTEXITCODE -ne 0) { Stop-Update 'This folder does not follow a branch on GitHub. Try: git checkout main' }
    Write-Host 'Getting the newest version'
    git fetch --quiet
    if ($LASTEXITCODE -ne 0) { Stop-Update 'GitHub could not be reached.' }
    # Like git pull --ff-only, but also refuses to replace files that Git ignores, such as .env or anything in data.
    git -c merge.autoStash=false merge --ff-only --no-overwrite-ignore '@{u}'
    if ($LASTEXITCODE -ne 0) {
        Stop-Update 'You have changed files that the update also changes. Your files are as they were. Save your changes elsewhere, or see them with: git status'
    }
    docker compose build --pull
    if ($LASTEXITCODE -ne 0) { Stop-Update 'The new version could not be built. The old one is still running.' }
}

if (docker compose ps --quiet --status running scoutos 2> $null) {
    Write-Host 'Backing up the database'
    docker compose exec -T scoutos /entrypoint.sh python -m scoutos.cli backup
    if ($LASTEXITCODE -ne 0) { Stop-Update 'The backup failed, so the old version keeps running. Is the disk full?' }
}
& (Join-Path $PSScriptRoot 'install.ps1')
exit $LASTEXITCODE
