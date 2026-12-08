# Windows PowerShell 5.1 compatible. Dot-sourcing defines functions only.
function Test-WorkbenchPort {
    # Bind rather than connect: also detects listeners bound to other local interfaces.
    $listener = [System.Net.Sockets.TcpListener]::new([System.Net.IPAddress]::Any, 8765)
    try {
        $listener.Server.ExclusiveAddressUse = $true
        $listener.Start()
        return $false
    } catch {
        return $true
    } finally {
        $listener.Stop()
    }
}

function Test-WorkbenchReady {
    try {
        $response = Invoke-WebRequest -Uri 'http://127.0.0.1:8765/api/bootstrap' -UseBasicParsing -TimeoutSec 2 -ErrorAction Stop
        if ($response.StatusCode -ne 200) { return $false }
        $data = $response.Content | ConvertFrom-Json -ErrorAction Stop
        if ($null -eq $data.schema_version -or $null -eq $data.summary) { return $false }
        foreach ($name in @('knowledge', 'scenarios', 'cases', 'runs', 'notes', 'models')) {
            if ($null -eq $data.PSObject.Properties[$name] -or $data.$name -isnot [Array]) { return $false }
        }
        $page = Invoke-WebRequest -Uri 'http://127.0.0.1:8765/' -UseBasicParsing -TimeoutSec 2 -ErrorAction Stop
        return ($page.StatusCode -eq 200 -and $page.Content.Contains('LEARNING WORKSPACE') -and ($page.Content.Contains('src="/app.js"') -or $page.Content.Contains('src="/learning.js"') -or $page.Content.Contains('src="/study.js"')))
    } catch {
        return $false
    }
}

function Get-WorkbenchPassword {
    $value = [Environment]::GetEnvironmentVariable('MYSQL_PASSWORD', 'User')
    if ([string]::IsNullOrEmpty($value)) {
        $value = [Environment]::GetEnvironmentVariable('MYSQL_PASSWORD', 'Process')
    }
    return $value
}

function Open-WorkbenchBrowser {
    Start-Process -FilePath 'http://127.0.0.1:8765/' -ErrorAction Stop | Out-Null
}

function Invoke-WorkbenchLauncher {
    param(
        [string]$Root = (Split-Path -Parent $PSScriptRoot),
        [ValidateRange(0, 300)][int]$ReadyTimeoutSeconds = 30
    )
    $child = $null
    $previousEnvironment = @{}
    try {
        $Root = [System.IO.Path]::GetFullPath($Root)
        if (Test-WorkbenchPort) {
            if (!(Test-WorkbenchReady)) {
                Write-Host 'Port 8765 is busy and does not identify as this workbench. Close the conflicting app manually or check its health.'
                return 1
            }
            try { Open-WorkbenchBrowser } catch {
                Write-Host 'Workbench is running at http://127.0.0.1:8765/ but the browser could not open. Open that address manually.'
                return 1
            }
            Write-Host 'Opened existing workbench. Its server and MySQL were left running.'
            return 0
        }
        $python = Join-Path $Root '.venv\Scripts\python.exe'
        if (!(Test-Path -LiteralPath $python -PathType Leaf)) {
            Write-Host 'Missing .venv\Scripts\python.exe. Create the virtual environment and install the documented dependencies first.'
            return 1
        }
        $password = Get-WorkbenchPassword
        if ([string]::IsNullOrEmpty($password)) {
            Write-Host 'MYSQL_PASSWORD is missing. Configure it in your Windows User environment (or current Process environment), then retry.'
            return 1
        }
        try {
            $service = Get-Service -Name 'MySQL80' -ErrorAction Stop
            if ($service.Status -eq 'Stopped') {
                # Request startup without Start-Service's potentially unbounded pending loop.
                $service.Start()
                $service.WaitForStatus([System.ServiceProcess.ServiceControllerStatus]::Running, [TimeSpan]::FromSeconds(15))
            } elseif ($service.Status -eq 'StartPending') {
                $service.WaitForStatus([System.ServiceProcess.ServiceControllerStatus]::Running, [TimeSpan]::FromSeconds(15))
            } elseif ($service.Status -ne 'Running') {
                throw 'Service not available'
            }
        } catch {
            Write-Host 'MySQL80 is unavailable or could not start within 15 seconds. Start it manually in Windows Services with appropriate permissions, then retry. No elevation was requested.'
            return 1
        }
        $configuration = @{
            MYSQL_HOST = '127.0.0.1'
            MYSQL_PORT = '3306'
            MYSQL_USER = 'root'
            MYSQL_DATABASE = 'ai_test_revelution'
            MYSQL_PASSWORD = $password
        }
        foreach ($key in $configuration.Keys) {
            $previousEnvironment[$key] = [Environment]::GetEnvironmentVariable($key, 'Process')
            [Environment]::SetEnvironmentVariable($key, $configuration[$key], 'Process')
        }
        # No redirection: server logs and Ctrl+C share this console. Only this child is waited on.
        $child = Start-Process -FilePath $python -ArgumentList @('-u', '-m', 'back.app.api.server', '--port', '8765') -WorkingDirectory $Root -NoNewWindow -PassThru -ErrorAction Stop
        $deadline = [DateTime]::UtcNow.AddSeconds($ReadyTimeoutSeconds)
        $ready = $false
        while ([DateTime]::UtcNow -lt $deadline) {
            if ($child.HasExited) {
                Write-Host ('Backend exited before readiness (exit code {0}). Review its console logs.' -f $child.ExitCode)
                return 1
            }
            if (Test-WorkbenchReady) { $ready = $true; break }
            Start-Sleep -Milliseconds 250
        }
        if (!$ready -or $child.HasExited) {
            if ($child.HasExited) {
                Write-Host ('Backend exited before readiness (exit code {0}). Review its console logs.' -f $child.ExitCode)
            } else {
                Write-Host ('Readiness timed out. Backend PID {0} may still be running in this console. Inspect logs; use Ctrl+C or close this console to stop your launch before retrying. No process was killed.' -f $child.Id)
            }
            return 1
        }
        $result = 0
        try { Open-WorkbenchBrowser } catch {
            Write-Host 'Browser could not open. Open http://127.0.0.1:8765/ manually; this console will keep waiting for the backend.'
            $result = 1
        }
        Write-Host 'Workbench: http://127.0.0.1:8765/ . Keep this console open; Ctrl+C or closing it stops your launch. MySQL remains running.'
        $child.WaitForExit()
        if ($child.ExitCode -ne 0) {
            Write-Host ('Backend exited with code {0}. Review the console logs.' -f $child.ExitCode)
            return 1
        }
        return $result
    } catch {
        # Do not print exception text: OS/process errors can include sensitive context.
        Write-Host 'Launcher failed. Check the virtual environment, MySQL80, and console logs; then retry.'
        if ($null -ne $child -and !$child.HasExited) {
            Write-Host ('Backend PID {0} may still be running. Use this console to stop your launch manually before retrying.' -f $child.Id)
        }
        return 1
    } finally {
        foreach ($key in $previousEnvironment.Keys) {
            [Environment]::SetEnvironmentVariable($key, $previousEnvironment[$key], 'Process')
        }
    }
}

if ($MyInvocation.InvocationName -ne '.') {
    exit (Invoke-WorkbenchLauncher)
}
