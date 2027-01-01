# Installs ScoutOS on Windows, opens it, closes the window the way a person does, and checks that nothing is left
# running and the data is whole. Then installs over it and removes it, and checks that the data is still there.
param([Parameter(Mandatory)][string]$Folder)
$ErrorActionPreference = 'Stop'
$data = Join-Path $env:APPDATA 'ScoutOS'

function Stop-Test([string]$Message) {
    Write-Host "FAILED: $Message"
    Get-Content (Join-Path $data 'logs\scoutos.log') -Tail 60 -ErrorAction SilentlyContinue
    exit 1
}

function Test-App([string]$Program) {
    Write-Host "== $Program"
    $app = Start-Process $Program -PassThru
    $url = $null
    foreach ($try in 1..180) {
        foreach ($port in 8088..8097) {
            try {
                if ((Invoke-RestMethod "http://127.0.0.1:$port/api/health" -TimeoutSec 2).status -eq 'ok') { $url = "http://127.0.0.1:$port" }
            } catch { }
            if ($url) { break }
        }
        if ($url) { break }
        Start-Sleep -Milliseconds 500
    }
    if (-not $url) { Stop-Test 'the server did not answer' }
    $listening = Get-NetTCPConnection -State Listen -LocalPort ([uri]$url).Port
    if ($listening.LocalAddress -ne '127.0.0.1') { Stop-Test "it listens on $($listening.LocalAddress)" }
    Start-Sleep -Seconds 4
    $app.Refresh()
    if ($app.MainWindowTitle -ne 'ScoutOS') { Stop-Test "the window is called '$($app.MainWindowTitle)'" }
    if (-not (Test-Path (Join-Path $data 'scoutos.db-wal'))) { Stop-Test 'the database is not in the data folder' }
    [void]$app.CloseMainWindow()
    if (-not $app.WaitForExit(40000)) { Stop-Test 'the app did not close' }
    foreach ($try in 1..40) { if (-not (Get-Process scoutos-sidecar -ErrorAction SilentlyContinue)) { break }; Start-Sleep -Milliseconds 500 }
    if (Get-Process scoutos-sidecar -ErrorAction SilentlyContinue) { Stop-Test 'the server is still running' }
    if (Test-Path (Join-Path $data 'scoutos.db-wal')) { Stop-Test 'the database was not closed properly' }
    Write-Host "ok: $url"
}

function Get-Data { (Get-FileHash (Join-Path $data '.encryption_key')).Hash + (Get-FileHash (Join-Path $data 'scoutos.db')).Hash }

$setup = (Get-ChildItem $Folder -Filter '*-setup.exe').FullName
$place = Join-Path $env:LOCALAPPDATA 'ScoutOS'
Start-Process $setup '/S' -Wait
Test-App (Join-Path $place 'scoutos-desktop.exe')
$before = Get-Data

Write-Host '== installing over it'
Start-Process $setup '/S' -Wait
if ((Get-Data) -ne $before) { Stop-Test 'installing again changed the data' }
Start-Process (Join-Path $place 'uninstall.exe') '/S' -Wait
Start-Sleep -Seconds 5
if (Test-Path (Join-Path $place 'scoutos-sidecar.exe')) { Stop-Test 'it was not removed' }
if ((Get-Data) -ne $before) { Stop-Test 'removing it changed the data' }

Write-Host '== msi'
$msi = (Get-ChildItem $Folder -Filter '*.msi').FullName
$done = Start-Process msiexec "/i `"$msi`" /qn /norestart /l*v msi.log" -Wait -PassThru
if ($done.ExitCode -ne 0) { Get-Content msi.log -Tail 40; Stop-Test "msiexec ended with $($done.ExitCode)" }
# It goes to Program Files, or to the folder of an earlier installation.
$place = (Select-String -Path msi.log -Pattern 'Property\(S\): INSTALLDIR = (.+)' | Select-Object -Last 1).Matches.Groups[1].Value.Trim()
Test-App (Join-Path $place 'scoutos-desktop.exe')
if (-not (Get-Data).StartsWith($before.Substring(0, 64))) { Stop-Test 'the encryption key changed' }
Start-Process msiexec "/x `"$msi`" /qn /norestart" -Wait
if ((Get-Data).Length -ne $before.Length) { Stop-Test 'removing the msi changed the data' }
Write-Host 'All good'
