param([switch]$TestMode, [switch]$BackendOnly,
    [ValidateRange(1024, 65535)][int]$BankPort = 8001,
    [ValidateRange(1024, 65535)][int]$GatewayPort = 8010,
    [ValidateRange(1024, 65535)][int]$OperatorPort = 8002,
    [ValidateRange(5, 300)][int]$ReadySeconds = 60)
$ErrorActionPreference = 'Stop'
Set-Location $PSScriptRoot
# The browser server port is fixed: the operator accepts only this origin and Vite uses strictPort.
$FrontendPort = 5173
$python = Join-Path $PSScriptRoot '.venv\Scripts\python.exe'
$frontend = Join-Path $PSScriptRoot 'frontend'
$logs = Join-Path $PSScriptRoot '.tmp\demo-logs'

function Get-PortListener([int]$Port) {
    Get-NetTCPConnection -State Listen -LocalPort $Port -ErrorAction SilentlyContinue
}

# A listener is ours only if its parent chain reaches the process this launcher started.
function Test-StartedByUs([int]$ProcessId, [int]$RootId) {
    $current = $ProcessId
    foreach ($level in 1..8) {
        if ($current -eq $RootId) { return $true }
        $info = Get-CimInstance Win32_Process -Filter "ProcessId=$current"
        if (-not $info) { return $false }
        $parent = Get-CimInstance Win32_Process -Filter "ProcessId=$($info.ParentProcessId)"
        # A parent created after its child is a reused process ID, not the real parent.
        if (-not $parent -or $parent.CreationDate -gt $info.CreationDate) { return $false }
        $current = [int]$parent.ProcessId
    }
    return $false
}

# Returns the status and body of one GET, or $null when nothing answers.
function Get-HttpAnswer([string]$Url) {
    $response = $null
    try {
        $request = [System.Net.HttpWebRequest]::Create($Url)
        $request.Proxy = $null
        $request.Timeout = 5000
        $request.AllowAutoRedirect = $false
        try { $response = $request.GetResponse() }
        catch {
            $failure = $_.Exception
            while ($failure -and -not ($failure -is [System.Net.WebException])) { $failure = $failure.InnerException }
            if ($failure) { $response = $failure.Response }
        }
        if (-not $response) { return $null }
        $reader = New-Object System.IO.StreamReader($response.GetResponseStream())
        return @{ Status = [int]$response.StatusCode; Body = $reader.ReadToEnd() }
    }
    catch { return $null }
    finally { if ($response) { $response.Close() } }
}

function Get-DescendantProcess([int]$RootId) {
    $all = @(Get-CimInstance Win32_Process)
    $root = $all | Where-Object { $_.ProcessId -eq $RootId }
    if (-not $root) { return }
    $queue = @($root)
    while ($queue.Count -gt 0) {
        $node = $queue[0]
        $queue = @($queue | Select-Object -Skip 1)
        foreach ($child in @($all | Where-Object { $_.ParentProcessId -eq $node.ProcessId -and $_.CreationDate -ge $node.CreationDate })) {
            $queue += $child
            $child
        }
    }
}

# True only while the same process (same ID and creation time) is still running.
function Test-SameProcess($Snapshot) {
    $now = Get-CimInstance Win32_Process -Filter "ProcessId=$($Snapshot.ProcessId)"
    return [bool]($now -and $now.CreationDate -eq $Snapshot.CreationDate)
}

# Stops one tree this launcher started: a normal request first, then force after rechecking identity.
function Stop-StartedService($Entry) {
    $ErrorActionPreference = 'Continue'
    $process = $Entry.Process
    $process.Refresh()
    if ($process.HasExited) { return }
    $children = @(Get-DescendantProcess $process.Id)
    & taskkill.exe /PID $process.Id /T *> $null
    if (-not $process.WaitForExit(3000)) {
        # The held process handle keeps this ID from being reused; the start time is a second check.
        $current = Get-Process -Id $process.Id -ErrorAction SilentlyContinue
        if ($current -and $current.StartTime -eq $process.StartTime) {
            & taskkill.exe /PID $process.Id /T /F *> $null
            [void]$process.WaitForExit(10000)
        }
    }
    foreach ($child in $children) {
        if (Test-SameProcess $child) { & taskkill.exe /PID $child.ProcessId /T /F *> $null }
    }
}

if (-not (Test-Path -LiteralPath $python)) { throw 'Create the Python 3.13 virtual environment and install requirements.txt first.' }
$vite = Join-Path $frontend 'node_modules\vite\bin\vite.js'
if (-not $BackendOnly) {
    if (-not (Test-Path -LiteralPath $vite)) { throw 'Frontend dependencies are missing. Run npm ci in the frontend folder first, or use -BackendOnly.' }
    $node = (Get-Command node.exe).Source
}
# Check every port before creating credentials or starting anything. There is no fallback port.
$ports = @($BankPort, $GatewayPort, $OperatorPort)
if (-not $BackendOnly) { $ports += $FrontendPort }
if (@($ports | Sort-Object -Unique).Count -ne $ports.Count) { throw 'Each service needs its own port.' }
foreach ($port in $ports) {
    if (Get-PortListener $port) { throw "Port $port is already in use. Nothing was started." }
}

& $python -m scripts.generate_operator_keys
if ($LASTEXITCODE -ne 0) { throw 'Operator credential preparation failed.' }
$env:AEGISGATE_DEMO_MODE = '1'
$env:AEGISGATE_TEST_MODE = $(if ($TestMode) { '1' } else { '0' })
$env:AEGIS_BACKEND_PUBLIC_KEY_FILE = 'secrets/backend-public.key'
$env:AEGIS_GATEWAY_PRIVATE_KEY_FILE = 'secrets/gateway-private.key'
$env:AEGIS_HARNESS_SECRET_FILE = 'secrets/harness-secret.key'
$env:AEGIS_NONCE_DATABASE = 'secrets/nonces.sqlite3'
$env:AEGIS_BACKEND_URL = "http://127.0.0.1:$BankPort"
$env:AEGIS_GATEWAY_URL = "http://127.0.0.1:$GatewayPort"
$env:AEGIS_OPERATOR_URL = "http://127.0.0.1:$OperatorPort"
$env:AEGIS_STRICT_BACKEND = '1'
$env:AEGIS_BISCUIT_PUBLIC_KEY_FILE = 'secrets/biscuit-public.key'
$env:AEGIS_AUDIT_PRIVATE_KEY_FILE = 'secrets/audit-private.key'
$env:AEGIS_APPROVER_KEYS_FILE = 'secrets/approver-keys.json'
$env:AEGIS_GATEWAY_STATE_DATABASE = 'secrets/gateway.sqlite3'
$env:AEGIS_APPROVAL_DATABASE = 'secrets/approvals.sqlite3'
$env:AEGIS_AUDIT_DATABASE = 'secrets/audit.sqlite3'
$env:AEGIS_OPERATOR_STATE_DIRECTORY = 'secrets/operator-state'
$env:AEGIS_OPERATOR_SECRETS = 'secrets'
$env:AEGIS_FRONTEND_ORIGIN = "http://127.0.0.1:$FrontendPort"
$env:LAYER_CANONICAL = '1'
$env:LAYER_BISCUIT = '1'
$env:LAYER_CEDAR = '1'
$env:LAYER_TAINT_APPROVAL = '1'
$env:LAYER_AUDIT = '1'

# Readiness is a real HTTP answer with the expected status and content, not just an open socket.
$services = @(
    @{ Name = 'bank'; Port = $BankPort; File = $python; Folder = $PSScriptRoot; Factory = 'backend.app:from_env'
       # The bank refuses every unsigned request, health included. A refusal is the ready answer.
       Checks = @(@{ Url = "http://127.0.0.1:$BankPort/health"; Status = 403; Contains = '"Forbidden"' }) },
    @{ Name = 'gateway'; Port = $GatewayPort; File = $python; Folder = $PSScriptRoot; Factory = 'gateway.app:from_env'
       # This health answer comes from the bank through a signed request.
       Checks = @(@{ Url = "http://127.0.0.1:$GatewayPort/health"; Status = 200; Contains = '"status":"ok"' }) },
    @{ Name = 'operator'; Port = $OperatorPort; File = $python; Folder = $PSScriptRoot; Factory = 'operator_api.app:from_env'
       Checks = @(@{ Url = "http://127.0.0.1:$OperatorPort/operator-api/auth/csrf"; Status = 200; Contains = '"csrf_token"' }) }
)
if (-not $BackendOnly) {
    $services += @{ Name = 'frontend'; Port = $FrontendPort; File = $node; Folder = $frontend
        Checks = @(
            @{ Url = "http://127.0.0.1:$FrontendPort/"; Status = 200; Contains = 'id="root"' },
            @{ Url = "http://127.0.0.1:$FrontendPort/operator-api/auth/csrf"; Status = 200; Contains = '"csrf_token"' }) }
}

$started = @()
New-Item -ItemType Directory -Path $logs -Force | Out-Null
try {
    foreach ($service in $services) {
        if (Get-PortListener $service.Port) { throw "Port $($service.Port) is already in use." }
        if ($service.Factory) {
            $arguments = @('-m', 'uvicorn', $service.Factory, '--factory', '--host', '127.0.0.1', '--port', $service.Port, '--workers', '1')
        }
        else {
            # Vite runs directly under node, so the process we stop is the process that listens.
            $arguments = @(('"{0}"' -f $vite), '--host', '127.0.0.1', '--port', $service.Port, '--strictPort')
        }
        $process = Start-Process -FilePath $service.File -ArgumentList $arguments -WorkingDirectory $service.Folder -WindowStyle Hidden -PassThru -RedirectStandardOutput (Join-Path $logs "$($service.Name).stdout.log") -RedirectStandardError (Join-Path $logs "$($service.Name).stderr.log")
        $null = $process.Handle
        $started += @{ Name = $service.Name; Port = $service.Port; Process = $process }
        $deadline = (Get-Date).AddSeconds($ReadySeconds)
        $ready = $false
        while (-not $ready) {
            $process.Refresh()
            if ($process.HasExited) { throw "$($service.Name) exited; inspect .tmp/demo-logs." }
            $listeners = @(Get-PortListener $service.Port)
            if ($listeners.Count -gt 0) {
                $answers = @(foreach ($check in $service.Checks) {
                    $answer = Get-HttpAnswer $check.Url
                    [bool]($answer -and $answer.Status -eq $check.Status -and $answer.Body.Contains($check.Contains))
                })
                $ready = $answers -notcontains $false
            }
            if (-not $ready) {
                if ((Get-Date) -ge $deadline) { throw "$($service.Name) was not ready within $ReadySeconds seconds; inspect .tmp/demo-logs." }
                Start-Sleep -Milliseconds 300
            }
        }
        foreach ($listener in $listeners) {
            if (-not (Test-StartedByUs ([int]$listener.OwningProcess) $process.Id)) {
                throw "Port $($service.Port) is served by process $($listener.OwningProcess), which this launcher did not start."
            }
        }
        Write-Host "Ready: $($service.Name) port=$($service.Port) started=$($process.Id) listener=$((@($listeners.OwningProcess) | Sort-Object -Unique) -join ',')"
    }
    if (-not $BackendOnly) { Write-Host "Open http://127.0.0.1:$FrontendPort/" }
    Write-Host "Operator API: http://127.0.0.1:$OperatorPort/operator-api/ (human login details: secrets/operator-login.local.json)"
    Write-Host 'Loopback bank access still requires signed gateway envelopes. Press Enter to stop these services.'
    Read-Host | Out-Null
}
finally {
    for ($index = $started.Count - 1; $index -ge 0; $index--) { Stop-StartedService $started[$index] }
    foreach ($entry in $started) {
        $left = @(Get-PortListener $entry.Port)
        if ($left.Count -gt 0) { Write-Warning "Port $($entry.Port) still has a listener: process $($left[0].OwningProcess)." }
        else { Write-Host "Stopped: $($entry.Name) port=$($entry.Port) is free." }
    }
}
