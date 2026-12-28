Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

$RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$EnvFile = Join-Path $RepoRoot ".env"
$EnvLocalFile = Join-Path $RepoRoot ".env.local"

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

function Read-Pid([string]$Path) {
    if (-not (Test-Path $Path)) { return 0 }
    $raw = (Get-Content -Path $Path -ErrorAction SilentlyContinue | Select-Object -First 1)
    $pid = 0
    if ($raw -and [int]::TryParse($raw.Trim(), [ref]$pid)) { return $pid }
    return 0
}

function Test-RepoProcess([string]$CommandLine, [string]$Marker) {
    if ([string]::IsNullOrWhiteSpace($CommandLine)) { return $false }
    $hasRoot = $CommandLine.IndexOf($RepoRoot, [StringComparison]::OrdinalIgnoreCase) -ge 0
    $hasMarker = $CommandLine.IndexOf($Marker, [StringComparison]::OrdinalIgnoreCase) -ge 0
    return $hasRoot -and $hasMarker
}

function Test-WebProcess([string]$CommandLine) {
    if ([string]::IsNullOrWhiteSpace($CommandLine)) { return $false }
    $hasNext = $CommandLine.IndexOf("next", [StringComparison]::OrdinalIgnoreCase) -ge 0
    $hasRoot = $CommandLine.IndexOf($RepoRoot, [StringComparison]::OrdinalIgnoreCase) -ge 0
    $hasWebDir = $CommandLine.IndexOf("prompt_local", [StringComparison]::OrdinalIgnoreCase) -ge 0
    return $hasNext -and ($hasRoot -or $hasWebDir)
}

function Stop-OwnedProcess([int]$ProcessId, [string]$Reason, [string]$Marker, [switch]$Web) {
    if ($ProcessId -le 0) { return }
    $proc = Get-CimInstance Win32_Process -Filter "ProcessId = $ProcessId" -ErrorAction SilentlyContinue
    if (-not $proc) {
        Remove-Item -Path (Join-Path $RepoRoot $Reason) -Force -ErrorAction SilentlyContinue
        return
    }
    $cmd = [string]$proc.CommandLine
    $owned = $false
    if ($Web) {
        $owned = Test-WebProcess $cmd
    } else {
        $owned = Test-RepoProcess $cmd $Marker
    }
    if (-not $owned) {
        Write-Warning "Skipping PID $ProcessId ($Reason) - command line is not repo-owned."
        return
    }
    $p = Get-Process -Id $ProcessId -ErrorAction SilentlyContinue
    if ($p) {
        try { $null = $p.CloseMainWindow() } catch { }
        if (-not $p.WaitForExit(3000)) {
            $kill = taskkill /T /F /PID $ProcessId 2>&1
            if ($LASTEXITCODE -ne 0) {
                Write-Warning "taskkill failed for PID ${ProcessId}: $kill"
            }
            $null = $p.WaitForExit(1000)
        }
    }
    if (Get-Process -Id $ProcessId -ErrorAction SilentlyContinue) {
        Write-Warning "Could not stop PID $ProcessId ($Reason)."
    } else {
        Write-Host "Stopped PID $ProcessId ($Reason)."
        Remove-Item -Path (Join-Path $RepoRoot $Reason) -Force -ErrorAction SilentlyContinue
    }
}

$envMap = Read-DotEnv $EnvFile
$localMap = Read-DotEnv $EnvLocalFile
foreach ($key in $localMap.Keys) { $envMap[$key] = $localMap[$key] }

$apiPort = Get-ValidPort $envMap["API_PORT"] 8000
$webPort = Get-ValidPort $envMap["WEB_PORT"] 3005

Write-Host "Stopping Prompt Enhancer..."

# Stop only PIDs recorded by start.ps1, after verifying the command line.
Stop-OwnedProcess -ProcessId (Read-Pid (Join-Path $RepoRoot ".widget.pid")) -Reason ".widget.pid" -Marker "widget.py"
Stop-OwnedProcess -ProcessId (Read-Pid (Join-Path $RepoRoot ".api.pid")) -Reason ".api.pid" -Marker "server:app"
Stop-OwnedProcess -ProcessId (Read-Pid (Join-Path $RepoRoot ".web.pid")) -Reason ".web.pid" -Marker "next" -Web
Stop-OwnedProcess -ProcessId (Read-Pid (Join-Path $RepoRoot ".freellmapi.pid")) -Reason ".freellmapi.pid" -Marker "index.js"

# If pid files are missing, fall back to exact port listeners only when the
# command line is clearly repo-owned (never broad taskkill patterns).
foreach ($entry in @(
    @{ Port = $apiPort; Name = "FastAPI Engine"; Marker = "server:app"; Web = $false },
    @{ Port = $webPort; Name = "Web UI"; Marker = "next"; Web = $true }
)) {
    $conns = Get-NetTCPConnection -LocalPort $entry.Port -State Listen -ErrorAction SilentlyContinue
    if (-not $conns) { continue }
    foreach ($procId in (($conns | Select-Object -ExpandProperty OwningProcess -Unique))) {
        $proc = Get-CimInstance Win32_Process -Filter "ProcessId = $procId" -ErrorAction SilentlyContinue
        if (-not $proc) { continue }
        $cmd = [string]$proc.CommandLine
        $owned = $false
        if ($entry.Web) {
            $owned = Test-WebProcess $cmd
        } else {
            $owned = Test-RepoProcess $cmd $entry.Marker
        }
        if ($owned) {
            Stop-OwnedProcess -ProcessId $procId -Reason "listener-$($entry.Port)" -Marker $entry.Marker -Web:$($entry.Web)
        } else {
            Write-Warning "Not stopping PID $procId on port $($entry.Port): command line is not repo-owned."
        }
    }
}

Write-Host ''
Write-Host '[OK] Prompt Enhancer stopped.'
