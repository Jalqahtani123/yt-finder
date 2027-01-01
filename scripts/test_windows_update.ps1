# Builds an installer signed with a key made for this test, installs it, and lets the running app update itself from this
# computer. Checks that the app comes back by itself with the same data. Run from the repository's root.
$ErrorActionPreference = 'Stop'
$data = Join-Path $env:APPDATA 'ScoutOS'
$work = New-Item -ItemType Directory -Force (Join-Path $env:RUNNER_TEMP 'update')

function Stop-Test([string]$Message) {
    Write-Host "FAILED: $Message"
    Get-Content (Join-Path $data 'logs\scoutos.log') -Tail 40 -ErrorAction SilentlyContinue
    exit 1
}

function Get-Health {
    try { (Invoke-RestMethod http://127.0.0.1:8088/api/health -TimeoutSec 2).status } catch { 'down' }
}

function Wait-Until([scriptblock]$Ready, [int]$Seconds, [string]$Otherwise) {
    $end = (Get-Date).AddSeconds($Seconds)
    while (-not (& $Ready)) {
        if ((Get-Date) -gt $end) { Stop-Test $Otherwise }
        Start-Sleep -Milliseconds 300
    }
}

Push-Location desktop
npx tauri signer generate --ci -f -p test -w "$work\key" | Out-Null
$updater = @{
    pubkey = (Get-Content "$work\key.pub" -Raw).Trim(); endpoints = @('http://127.0.0.1:8777/latest.json')
    dangerousInsecureTransportProtocol = $true
}
@{ bundle = @{ createUpdaterArtifacts = $true }; plugins = @{ updater = $updater } } | ConvertTo-Json -Depth 5 | Set-Content "$work\config.json"
$env:TAURI_SIGNING_PRIVATE_KEY = (Get-Content "$work\key" -Raw).Trim()
$env:TAURI_SIGNING_PRIVATE_KEY_PASSWORD = 'test'
npx tauri build --bundles nsis --config "$work\config.json"
if ($LASTEXITCODE -ne 0) { Stop-Test 'the build failed' }
Pop-Location

$web = New-Item -ItemType Directory -Force "$work\web"
$setup = Get-ChildItem desktop\src-tauri\target\release\bundle\nsis -Filter '*-setup.exe'
# The newer version is the same installer, signed under a higher number. The app accepts only the number it was signed for.
Copy-Item $setup.FullName "$web\setup.exe"
Push-Location desktop
npx tauri signer sign --app-version 99.0.0 "$web\setup.exe" | Out-Null
if ($LASTEXITCODE -ne 0) { Stop-Test 'signing failed' }
Pop-Location
$entry = @{ url = 'http://127.0.0.1:8777/setup.exe'; signature = (Get-Content "$web\setup.exe.sig" -Raw).Trim() }
@{ version = '99.0.0'; platforms = @{ 'windows-x86_64' = $entry } } | ConvertTo-Json -Depth 5 | Set-Content "$web\latest.json"
$server = Start-Process python "-m http.server 8777 --bind 127.0.0.1 --directory `"$web`"" -PassThru -WindowStyle Hidden

if (Test-Path $data) { Stop-Test "$data already exists, and this test would change it" }
Start-Process $setup.FullName '/S' -Wait
$app = Start-Process (Join-Path $env:LOCALAPPDATA 'ScoutOS\scoutos-desktop.exe') -PassThru
Wait-Until { (Get-Health) -eq 'ok' } 90 'the server did not answer'

$body = @{ username = 'owner'; password = 'correct-horse-battery' } | ConvertTo-Json
Invoke-RestMethod http://127.0.0.1:8088/api/auth/setup -Method Post -Body $body -ContentType application/json -SessionVariable me | Out-Null
Invoke-RestMethod http://127.0.0.1:8088/api/onboarding/demo -Method Post -Body '{}' -ContentType application/json -WebSession $me | Out-Null
Set-Content (Join-Path $data '.env') '# mine'
$key = Get-Content (Join-Path $data '.encryption_key')

Write-Host '== updating'
Invoke-RestMethod http://127.0.0.1:8088/api/updates/install -Method Post -WebSession $me | Out-Null
$shown = ''
Wait-Until {
    try { $now = (Invoke-RestMethod http://127.0.0.1:8088/api/updates -WebSession $me -TimeoutSec 2).progress | ConvertTo-Json -Compress } catch { $now = 'stopped' }
    if ($now -ne $script:shown) { Write-Host (Get-Date -Format HH:mm:ss.f) $now; $script:shown = $now }
    if ($now -match '"(failed|current)"') { Stop-Test 'the update was not installed' }
    $app.Refresh(); $app.HasExited
} 90 'the old app did not close'
Wait-Until { (Get-Health) -eq 'ok' } 120 'the app did not come back'
$new = @(Get-Process scoutos-desktop)
if ($new.Count -ne 1 -or $new[0].Id -eq $app.Id) { Stop-Test "there are $($new.Count) windows" }
$spaces = Invoke-RestMethod http://127.0.0.1:8088/api/workspaces -WebSession $me
if (@($spaces.items).Count -ne 1) { Stop-Test 'the workspace is gone' }
if ((Get-Content (Join-Path $data '.encryption_key')) -ne $key) { Stop-Test 'the encryption key changed' }
if ((Get-Content (Join-Path $data '.env')) -ne '# mine') { Stop-Test 'the settings changed' }
if (-not (Get-ChildItem (Join-Path $data 'backups') -Filter '*.db')) { Stop-Test 'no backup was made' }

[void]$new[0].CloseMainWindow()
Wait-Until { -not (Get-Process scoutos-desktop, scoutos-sidecar -ErrorAction SilentlyContinue) } 60 'it did not close'
if (Test-Path (Join-Path $data 'scoutos.db-wal')) { Stop-Test 'the database was not closed properly' }
Stop-Process $server.Id
Write-Host 'All good'
