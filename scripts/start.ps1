Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

$RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$EnvFile = Join-Path $RepoRoot ".env"
$EnvLocalFile = Join-Path $RepoRoot ".env.local"
$WebDir = Join-Path $RepoRoot "prompt_local"
$ApiPidFile = Join-Path $RepoRoot ".api.pid"
$WebPidFile = Join-Path $RepoRoot ".web.pid"
$WidgetPidFile = Join-Path $RepoRoot ".widget.pid"
$FreeLlmPidFile = Join-Path $RepoRoot ".freellmapi.pid"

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

function Test-PortListening([int]$Port) {
    $conn = Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue
    return $null -ne $conn
}

function Wait-HttpHealth([string]$Url, [int]$TimeoutSeconds = 25) {
    $deadline = (Get-Date).AddSeconds($TimeoutSeconds)
    while ((Get-Date) -lt $deadline) {
        try {
            $resp = Invoke-WebRequest -Uri $Url -UseBasicParsing -TimeoutSec 2
            if ($resp.StatusCode -eq 200) {
                $payload = $resp.Content | ConvertFrom-Json -ErrorAction Stop
                if ($payload.service) {
                    return $true
                }
            }
        } catch {
            Start-Sleep -Milliseconds 500
        }
    }
    return $false
}

function Write-PidFile([string]$Path, [int]$ProcessId) {
    Set-Content -Path $Path -Value $ProcessId -Encoding ASCII
}

function Test-RepoProcess([string]$CommandLine, [string]$Marker) {
    if ([string]::IsNullOrWhiteSpace($CommandLine)) { return $false }
    return $CommandLine.IndexOf($RepoRoot, [StringComparison]::OrdinalIgnoreCase) -ge 0 -and
           $CommandLine.IndexOf($Marker, [StringComparison]::OrdinalIgnoreCase) -ge 0
}

$envMap = Read-DotEnv $EnvFile
$localMap = Read-DotEnv $EnvLocalFile
foreach ($key in $localMap.Keys) { $envMap[$key] = $localMap[$key] }

$apiPort = Get-ValidPort $envMap["API_PORT"] 8000
$webPort = Get-ValidPort $envMap["WEB_PORT"] 3005

$env:API_PORT = "$apiPort"
$env:WEB_PORT = "$webPort"
$env:ENHANCER_API_URL = "http://127.0.0.1:$apiPort/api/enhance"
$env:ENHANCER_API_BASE_URL = "http://127.0.0.1:$apiPort"
if ($envMap.ContainsKey("ENHANCER_API_TOKEN") -and $envMap["ENHANCER_API_TOKEN"]) {
    $env:ENHANCER_API_TOKEN = $envMap["ENHANCER_API_TOKEN"]
}

$pythonExe = if (Get-Command py -ErrorAction SilentlyContinue) { "py" } elseif (Get-Command python -ErrorAction SilentlyContinue) { "python" } else { $null }
if (-not $pythonExe) {
    throw "Python not found on PATH. Install Python 3.11+ and re-run."
}
$pythonwExe = if (Get-Command pyw -ErrorAction SilentlyContinue) { "pyw" } elseif (Get-Command pythonw -ErrorAction SilentlyContinue) { "pythonw" } else { $pythonExe }
if (-not (Get-Command node -ErrorAction SilentlyContinue)) {
    throw "Node.js not found on PATH. Install Node.js 22+ and re-run."
}

Write-Host "Starting Prompt Enhancer..."

# Optional FreeLLMAPI router: opt-in only, never inherits the API token.
$startFreeLlm = ($env:START_FREELLMAPI -eq "1") -or ($envMap["START_FREELLMAPI"] -eq "1")
if ($startFreeLlm) {
    $freeLlmPath = if ($envMap.ContainsKey("FREELLMAPI_PATH") -and $envMap["FREELLMAPI_PATH"]) { $envMap["FREELLMAPI_PATH"] } elseif ($env:FREELLMAPI_PATH) { $env:FREELLMAPI_PATH } else { Join-Path $RepoRoot "..\freellmapi" }
    if (Test-Path (Join-Path $freeLlmPath "server\dist\index.js")) {
        if (-not (Test-PortListening 3001)) {
            Write-Host "Starting optional FreeLLMAPI router on port 3001..."
            $childEnv = @{ ENHANCER_API_TOKEN = "" }
            try {
                $freeProc = Start-Process -FilePath "node" -ArgumentList @("server/dist/index.js") -WorkingDirectory $freeLlmPath -WindowStyle Minimized -Environment $childEnv -PassThru
                Set-Content -Path $FreeLlmPidFile -Value $freeProc.Id -Encoding ASCII
            } catch {
                Write-Warning "Could not clear ENHANCER_API_TOKEN for FreeLLMAPI; not launching it. Set START_FREELLMAPI=0 and start it manually."
                exit 1
            }
        }
    } else {
        Write-Warning "START_FREELLMAPI=1 but no freellmapi server was found at $freeLlmPath; skipping."
    }
}

# 1. FastAPI engine
if (-not (Test-PortListening $apiPort)) {
    Write-Host "Starting FastAPI Engine on http://127.0.0.1:$apiPort ..."
    $apiProc = Start-Process -FilePath $pythonExe -ArgumentList @("-m", "uvicorn", "--app-dir", $RepoRoot, "server:app", "--host", "127.0.0.1", "--port", "$apiPort") -WorkingDirectory $RepoRoot -WindowStyle Minimized -PassThru
    Write-PidFile $ApiPidFile $apiProc.Id
    if (-not (Wait-HttpHealth "http://127.0.0.1:$apiPort/api/health" 25)) {
        throw "FastAPI Engine did not become healthy on /api/health within 25s."
    }
} else {
    Write-Host "FastAPI Engine already listening on port $apiPort."
}

# 2. Next.js web workbench (prefer production build if present, bound to 127.0.0.1)
if (-not (Test-PortListening $webPort)) {
    $hasBuild = Test-Path (Join-Path $WebDir ".next\BUILD_ID")
    $nextMode = if ($hasBuild) { "start" } else { "dev" }
    Write-Host "Starting Next.js Web UI ($nextMode) on http://127.0.0.1:$webPort ..."
    $nextArgs = @(Join-Path $WebDir "node_modules\next\dist\bin\next", $nextMode, "-H", "127.0.0.1", "-p", "$webPort")
    if (-not (Test-Path (Join-Path $WebDir $nextArgs[0]))) {
        throw "prompt_local dependencies missing. Run: cd prompt_local && npm install"
    }
    $webProc = Start-Process -FilePath "node" -ArgumentList $nextArgs -WorkingDirectory $WebDir -WindowStyle Minimized -PassThru
    Write-PidFile $WebPidFile $webProc.Id
    if (-not (Wait-HttpHealth "http://127.0.0.1:$webPort/api/health" 25)) {
        throw "Web UI did not become healthy on /api/health within 25s."
    }
} else {
    Write-Host "Web UI already listening on port $webPort."
}

# 3. Floating desktop widget (single-instance check via .widget.pid)
$widgetRunning = $false
if (Test-Path $WidgetPidFile) {
    $existingPid = 0
    $rawPid = (Get-Content -Path $WidgetPidFile -ErrorAction SilentlyContinue | Select-Object -First 1)
    if ($rawPid -and [int]::TryParse($rawPid.Trim(), [ref]$existingPid)) {
        $proc = Get-CimInstance Win32_Process -Filter "ProcessId = $existingPid" -ErrorAction SilentlyContinue
        if ($proc -and (Test-RepoProcess ([string]$proc.CommandLine) "widget.py")) {
            $widgetRunning = $true
        }
    }
}
if (-not $widgetRunning) {
    Write-Host "Launching floating desktop widget..."
    $widgetPath = Join-Path $RepoRoot "widget.py"
    $widgetProc = Start-Process -FilePath $pythonwExe -ArgumentList @('"' + $widgetPath + '"') -WorkingDirectory $RepoRoot -PassThru
    Write-PidFile $WidgetPidFile $widgetProc.Id
} else {
    Write-Host "Floating desktop widget is already running."
}

Write-Host ""
Write-Host "[OK] Prompt Enhancer is running!"
Write-Host "   - FastAPI Engine: http://127.0.0.1:$apiPort"
Write-Host "   - Web Interface:  http://127.0.0.1:$webPort"
Write-Host "   - Desktop Hotkey: Ctrl+Shift+E"
Write-Host ""
Write-Host "Use STOP ENHANCER.bat (or right-click the floating pill) to shut down."
