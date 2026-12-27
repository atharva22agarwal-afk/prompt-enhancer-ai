Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

$RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$EnvFile = Join-Path $RepoRoot ".env"
$EnvLocalFile = Join-Path $RepoRoot ".env.local"
$PidFile = Join-Path $RepoRoot ".pid"

function Read-DotEnv([string]$Path) {
    $map = @{}
    if (-not (Test-Path $Path)) { return $map }
    foreach ($line in Get-Content -Path $Path -Encoding UTF8) {
        if ($line -match '^\s*#' -or $line -notmatch '=') { continue }
        if ($line -match '^\s*([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(.*)\s*$') {
            $val = $matches[2].Trim()
            if (($val.StartsWith('"') -and $val.EndsWith('"')) -or ($val.StartsWith("'") -and $val.EndsWith("'"))) {
                $val = $val.Substring(1, $val.Length - 2)
            }
            $map[$matches[1]] = $val
        }
    }
    return $map
}

function Get-ValidPort([string]$Raw, [int]$Default) {
    $parsed = 0
    if ($Raw -and [int]::TryParse($Raw.Trim(), [ref]$parsed) -and $parsed -ge 1 -and $parsed -le 65535) {
        return $parsed
    }
    return $Default
}

function Stop-OwnedProcess([int]$ProcessId, [string]$Reason) {
    if ($ProcessId -le 0) { return }
    $proc = Get-CimInstance Win32_Process -Filter "ProcessId = $ProcessId" -ErrorAction SilentlyContinue
    if (-not $proc) { return }
    $cmd = [string]$proc.CommandLine
    $isOwned = (
        $cmd -like "*$RepoRoot*" -or
        $cmd -like "*prompt_local*" -or
        ($cmd -like "*uvicorn*" -and $cmd -like "*server:app*") -or
        $cmd -like "*widget.py*"
    )
    if (-not $isOwned) {
        Write-Warning "Skipping PID $ProcessId ($Reason) — command line does not look owned by Prompt Enhancer."
        return
    }
    try {
        $p = Get-Process -Id $ProcessId -ErrorAction SilentlyContinue
        if ($p -and $p.CloseMainWindow()) {
            $null = $p.WaitForExit(3000)
        }
        if (Get-Process -Id $ProcessId -ErrorAction SilentlyContinue) {
            taskkill /T /F /PID $ProcessId | Out-Null
        }
        Write-Host "Stopped PID $ProcessId ($Reason)."
    } catch {
        Write-Warning "Could not stop PID ${ProcessId}: $($_.Exception.Message)"
    }
}

$envMap = Read-DotEnv $EnvFile
$localMap = Read-DotEnv $EnvLocalFile
foreach ($key in $localMap.Keys) { $envMap[$key] = $localMap[$key] }

$apiPort = Get-ValidPort $envMap["API_PORT"] 8000
$webPort = Get-ValidPort $envMap["WEB_PORT"] 3005

Write-Host "Stopping Prompt Enhancer..."

# 1. Stop widget tracked in .pid (verify ownership first)
if (Test-Path $PidFile) {
    $rawPid = (Get-Content -Path $PidFile -ErrorAction SilentlyContinue | Select-Object -First 1)
    $widgetPid = 0
    if ($rawPid -and [int]::TryParse($rawPid.Trim(), [ref]$widgetPid)) {
        Stop-OwnedProcess -ProcessId $widgetPid -Reason "widget"
    }
    Remove-Item -Path $PidFile -Force -ErrorAction SilentlyContinue
}

# 2. Stop repo-owned listeners on configured API and Web ports
foreach ($portInfo in @(@{ Port = $apiPort; Name = "FastAPI Engine" }, @{ Port = $webPort; Name = "Web UI" })) {
    $conns = Get-NetTCPConnection -LocalPort $portInfo.Port -State Listen -ErrorAction SilentlyContinue
    if ($conns) {
        $pids = $conns | Select-Object -ExpandProperty OwningProcess -Unique
        foreach ($procId in $pids) {
            Stop-OwnedProcess -ProcessId $procId -Reason "$($portInfo.Name) :$($portInfo.Port)"
        }
    }
}

Write-Host ""
Write-Host "[OK] Prompt Enhancer stopped."
Start-Sleep -Seconds 1
