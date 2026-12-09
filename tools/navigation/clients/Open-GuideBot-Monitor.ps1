<#
.SYNOPSIS
Open GuideBot navigation monitoring through SSH alias unitree. Does not start main.py.
.EXAMPLE
.\Open-GuideBot-Monitor.ps1
.EXAMPLE
.\Open-GuideBot-Monitor.ps1 -Repository GuideBot-live-A-7933f83
#>
[CmdletBinding()]
param(
    [string]$SshHost = 'unitree',
    [string]$Repository = 'GuideBot-UniTree',
    [ValidateRange(0,65535)][int]$RemotePort = 0,
    [ValidateRange(0,65535)][int]$LocalPort = 0
)
$ErrorActionPreference = 'Stop'
if ($SshHost -notmatch '^[a-zA-Z0-9][a-zA-Z0-9._@-]*$') { throw 'Invalid SSH alias.' }
function Quote-Shell([string]$Value) {
    $escape = "'" + '"' + "'" + '"' + "'"
    return "'" + $Value.Replace("'", $escape) + "'"
}
function Test-LocalPort([int]$Number) {
    $client = New-Object System.Net.Sockets.TcpClient
    try {
        $attempt = $client.BeginConnect('127.0.0.1', $Number, $null, $null)
        if (-not $attempt.AsyncWaitHandle.WaitOne(300)) { return $false }
        $client.EndConnect($attempt)
        return $true
    } catch { return $false } finally { $client.Close() }
}
$bootstrap = @'
set -eu
repo="$1"
case "$repo" in '~/'*) repo="$HOME/${repo#\~/}";; /*) ;; *) repo="$HOME/$repo";; esac
cd -- "$repo"
py=""
for candidate in "$HOME/.conda/envs/GuideBot/bin/python" "$HOME/miniconda3/envs/GuideBot/bin/python" "$HOME/anaconda3/envs/GuideBot/bin/python" /opt/conda/envs/GuideBot/bin/python; do
  if [ -x "$candidate" ]; then py="$candidate"; break; fi
done
if [ -z "$py" ]; then echo 'GuideBot Python environment not found.' >&2; exit 2; fi
exec "$py" tools/navigation/prepare_monitor.py --port "$2" --connection-info
'@
$remoteCommand = 'bash -s -- ' + (Quote-Shell $Repository) + ' ' + (Quote-Shell ([string]$RemotePort))
Write-Host 'Connecting to robot and preparing navigation monitoring (no motion)...'
# Password authentication remains supported; ssh reads its prompt from the console.
$previousErrorPreference = $ErrorActionPreference
try {
    # Windows PowerShell 5 may classify informational SSH stderr as an error.
    $ErrorActionPreference = 'Continue'
    $response = ($bootstrap.Replace("`r", '') + "`n") | & ssh -T $SshHost $remoteCommand
    $prepareExit = $LASTEXITCODE
} finally { $ErrorActionPreference = $previousErrorPreference }
if ($prepareExit -ne 0) { throw 'Robot monitor preparation failed. See the message above.' }
$portLine = @($response | Where-Object { $_ -match '^GUIDEBOT_PORT=\d+$' }) | Select-Object -Last 1
$urlLine = @($response | Where-Object { $_ -like 'GUIDEBOT_URL=*' }) | Select-Object -Last 1
if (-not $portLine -or -not $urlLine) { throw 'Robot did not return connection information.' }
$actualPort = [int]$portLine.Substring('GUIDEBOT_PORT='.Length)
$privateUrl = $urlLine.Substring('GUIDEBOT_URL='.Length).Trim()
$prefix = 'http://127.0.0.1:' + $actualPort + '/'
if (-not $privateUrl.StartsWith($prefix)) { throw 'Invalid local monitor URL.' }
$stateRoot = Join-Path ([Environment]::GetFolderPath('LocalApplicationData')) 'GuideBotMonitor'
New-Item -ItemType Directory -Force -Path $stateRoot | Out-Null
$recordFile = Join-Path $stateRoot ($SshHost + '-' + $actualPort + '.json')
$reuse = $false
if (Test-Path $recordFile) {
    try {
        $record = Get-Content -Raw $recordFile | ConvertFrom-Json
        $existing = Get-Process -Id $record.ProcessId -ErrorAction Stop
        if ($existing.ProcessName -eq 'ssh' -and
            $existing.StartTime.ToUniversalTime().Ticks.ToString() -eq [string]$record.StartTicks -and
            ($LocalPort -eq 0 -or $LocalPort -eq [int]$record.LocalPort) -and
            (Test-LocalPort ([int]$record.LocalPort))) {
            $LocalPort = [int]$record.LocalPort
            $reuse = $true
        }
    } catch { $reuse = $false }
}
if (-not $reuse) {
    if ($LocalPort -eq 0) {
        $LocalPort = $actualPort
        while ($LocalPort -lt 65535 -and (Test-LocalPort $LocalPort)) { $LocalPort++ }
    } elseif (Test-LocalPort $LocalPort) {
        throw 'Requested local port is already occupied. Omit -LocalPort for automatic selection.'
    }
    $tunnelArguments = @('-N', '-T', '-o', 'ExitOnForwardFailure=yes', '-o', 'ServerAliveInterval=30',
                         '-o', 'ServerAliveCountMax=3', '-L', ('127.0.0.1:' + $LocalPort + ':127.0.0.1:' + $actualPort), $SshHost)
    Write-Host 'Opening an SSH tunnel window. Enter the SSH password there if requested; keep that window open/minimized.'
    $tunnel = Start-Process -FilePath 'ssh.exe' -ArgumentList $tunnelArguments -PassThru -WindowStyle Normal
    $deadline = [DateTime]::UtcNow.AddSeconds(90)
    while (-not (Test-LocalPort $LocalPort)) {
        $tunnel.Refresh()
        if ($tunnel.HasExited) { throw 'SSH tunnel exited; check its window.' }
        if ([DateTime]::UtcNow -gt $deadline) {
            Stop-Process -Id $tunnel.Id -ErrorAction SilentlyContinue
            throw 'SSH tunnel authentication/startup timed out.'
        }
        Start-Sleep -Milliseconds 300
    }
    @{ ProcessId=$tunnel.Id; StartTicks=$tunnel.StartTime.ToUniversalTime().Ticks.ToString(); LocalPort=$LocalPort } |
        ConvertTo-Json | Set-Content -Encoding UTF8 $recordFile
}
$browserUrl = 'http://127.0.0.1:' + $LocalPort + '/' + $privateUrl.Substring($prefix.Length)
Start-Process $browserUrl
Write-Host 'Monitor opened. In your VS Code robot terminal, run:'
Write-Host '  conda activate GuideBot'
Write-Host '  python main.py'
Write-Host 'No initial point was set and no robot motion was started.'
