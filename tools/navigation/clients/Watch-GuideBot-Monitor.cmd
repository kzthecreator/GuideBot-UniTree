@echo off
setlocal
set "GUIDEBOT_WATCH_HOST=kwx@100.101.36.77"
set "GUIDEBOT_WATCH_FORWARD=127.0.0.1:16080:127.0.0.1:6080"
set "GUIDEBOT_WATCH_URL=http://127.0.0.1:16080/vnc.html?autoconnect=1&resize=scale&view_only=1"
powershell.exe -NoProfile -Command ^
    "$ErrorActionPreference = 'Stop';" ^
    "if ([Net.NetworkInformation.IPGlobalProperties]::GetIPGlobalProperties().GetActiveTcpListeners().Port -contains 16080) { throw 'Port 16080 is already in use. Close the previous GuideBot SSH window and retry.' };" ^
    "Write-Host 'Enter your SSH password in the new window if prompted. Keep that window open while watching.';" ^
    "$ssh = Start-Process -FilePath ssh.exe -ArgumentList @('-N','-T','-o','ExitOnForwardFailure=yes','-L',$env:GUIDEBOT_WATCH_FORWARD,$env:GUIDEBOT_WATCH_HOST) -PassThru;" ^
    "try {" ^
    "    $deadline = [DateTime]::UtcNow.AddSeconds(90);" ^
    "    while ([DateTime]::UtcNow -lt $deadline) {" ^
    "        if ($ssh.HasExited) { throw 'SSH tunnel exited. Check the robot connection.' };" ^
    "        try { $page = Invoke-WebRequest -UseBasicParsing -Uri $env:GUIDEBOT_WATCH_URL -TimeoutSec 2 } catch { $page = $null };" ^
    "        if ($page -and $page.StatusCode -eq 200 -and $page.Content -match 'noVNC' -and -not $ssh.HasExited) {" ^
    "            Start-Process $env:GUIDEBOT_WATCH_URL;" ^
    "            exit 0;" ^
    "        };" ^
    "        Start-Sleep -Milliseconds 500;" ^
    "    };" ^
    "    throw 'Monitor unavailable. Check SSH authentication and whether fk is running the browser monitor.';" ^
    "} catch { if (-not $ssh.HasExited) { Stop-Process -InputObject $ssh -ErrorAction SilentlyContinue }; throw }"
if errorlevel 1 pause
