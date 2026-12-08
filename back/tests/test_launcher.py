"""Launcher contracts run in isolated Windows PowerShell processes, without DB writes."""
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
POWERSHELL = shutil.which('powershell.exe')
SCRIPT = ROOT / 'scripts' / 'start-workbench.ps1'


@unittest.skipUnless(POWERSHELL, 'Windows PowerShell required')
class LauncherTests(unittest.TestCase):
    def run_ps(self, body, *, setup=True):
        self.assertTrue(SCRIPT.is_file(), 'PowerShell launcher must exist')
        with tempfile.TemporaryDirectory(prefix='launcher path with spaces ') as folder:
            root = Path(folder)
            if setup:
                python = root / '.venv' / 'Scripts' / 'python.exe'
                python.parent.mkdir(parents=True)
                python.touch()
            prelude = r'''
$ErrorActionPreference = 'Stop'
. $args[0]
$root = $args[1]
$script:events = [System.Collections.Generic.List[string]]::new()
function Test-WorkbenchPort { return $false }
function Get-WorkbenchPassword { return 'isolated-test-value' }
function Get-Service { [pscustomobject]@{ Status = 'Running' } }
function Start-Service { $script:events.Add('service') }
function Test-WorkbenchReady { return $true }
function Start-Process {
    param($FilePath, $ArgumentList, $WorkingDirectory, [switch]$NoNewWindow, [switch]$PassThru, $ErrorAction)
    if ($FilePath -eq 'http://127.0.0.1:8765/') { $script:events.Add('browser'); return }
    if ($FilePath -ne (Join-Path $root '.venv\Scripts\python.exe')) { throw 'wrong Python path' }
    if ($WorkingDirectory -ne $root -or !$NoNewWindow -or !$PassThru) { throw 'wrong process options' }
    if (($ArgumentList -join ' ') -ne '-u -m back.app.api.server --port 8765') { throw 'wrong server arguments' }
    if ($env:MYSQL_HOST -ne '127.0.0.1' -or $env:MYSQL_DATABASE -ne 'ai_test_revelution') { throw 'wrong database config' }
    $script:events.Add('child')
    $p = [pscustomobject]@{ HasExited = $false; ExitCode = 0; Id = 12345 }
    $p | Add-Member ScriptMethod WaitForExit { $script:events.Add('wait'); $this.HasExited = $true }
    return $p
}
function Start-Sleep { param($Milliseconds) }
'''
            ps = root / 'test harness.ps1'
            ps.write_text(prelude + '\n' + body, encoding='utf-8-sig')
            result = subprocess.run([POWERSHELL, '-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', str(ps), str(SCRIPT), str(root)], capture_output=True, text=True, timeout=30)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            return result.stdout

    def test_batch_anchors_root_preserves_error_and_pauses(self):
        batch = ROOT / 'start.bat'
        self.assertTrue(batch.is_file(), 'double-click entry must exist')
        text = batch.read_text().lower()
        self.assertIn('cd /d "%~dp0"', text)
        self.assertIn('-noprofile -executionpolicy bypass -file "%~dp0scripts\\start-workbench.ps1"', text)
        self.assertIn('set "launcher_exit=%errorlevel%"', text)
        self.assertIn('pause', text)
        self.assertIn('exit /b %launcher_exit%', text)

    def test_missing_python_fails_without_external_actions(self):
        self.run_ps("if ((Invoke-WorkbenchLauncher -Root $root) -ne 1 -or $events.Count) { throw 'missing Python accepted' }", setup=False)

    def test_missing_password_fails_without_child(self):
        self.run_ps("function Get-WorkbenchPassword { return $null }; if ((Invoke-WorkbenchLauncher -Root $root) -ne 1 -or $events.Count) { throw 'missing password accepted' }")

    def test_existing_service_opens_without_python_credentials_or_service_changes(self):
        self.run_ps("function Test-WorkbenchPort { return $true }; function Get-WorkbenchPassword { throw 'credential read' }; function Get-Service { throw 'service read' }; if ((Invoke-WorkbenchLauncher -Root $root) -ne 0 -or ($events -join ',') -ne 'browser') { throw 'existing instance mishandled' }", setup=False)

    def test_foreign_port_is_refused(self):
        self.run_ps("function Test-WorkbenchPort { return $true }; function Test-WorkbenchReady { return $false }; if ((Invoke-WorkbenchLauncher -Root $root) -ne 1 -or $events.Count) { throw 'foreign listener accepted' }")

    def test_mysql_start_failure_is_handled_without_leaking_error(self):
        output = self.run_ps("function Get-Service { $s = [pscustomobject]@{ Status = 'Stopped' }; $s | Add-Member ScriptMethod Start { throw 'private-diagnostic-token' }; return $s }; if ((Invoke-WorkbenchLauncher -Root $root) -ne 1 -or $events.Count) { throw 'service failure ignored' }")
        self.assertNotIn('private-diagnostic-token', output)

    def test_startup_success_in_space_path_waits_for_child(self):
        self.run_ps("if ((Invoke-WorkbenchLauncher -Root $root) -ne 0 -or ($events -join ',') -ne 'child,browser,wait') { throw 'startup order failed' }")

    def test_mysql_stopped_service_is_started_and_waited(self):
        self.run_ps("function Start-Service { throw 'synchronous cmdlet must not run' }; function Get-Service { $s = [pscustomobject]@{ Status = 'Stopped' }; $s | Add-Member ScriptMethod Start { $script:events.Add('service') }; $s | Add-Member ScriptMethod WaitForStatus { param($status, $timeout) if ($timeout.TotalSeconds -ne 15) { throw 'wrong timeout' }; $script:events.Add('service-wait') }; return $s }; if ((Invoke-WorkbenchLauncher -Root $root) -ne 0 -or ($events -join ',') -ne 'service,service-wait,child,browser,wait') { throw 'service start order failed' }")

    def test_mysql_start_pending_uses_bounded_wait_without_new_request(self):
        self.run_ps("function Get-Service { $s = [pscustomobject]@{ Status = 'StartPending' }; $s | Add-Member ScriptMethod Start { throw 'duplicate start request' }; $s | Add-Member ScriptMethod WaitForStatus { param($status, $timeout) if ($timeout.TotalSeconds -ne 15) { throw 'wrong timeout' }; $script:events.Add('service-wait') }; return $s }; if ((Invoke-WorkbenchLauncher -Root $root) -ne 0 -or ($events -join ',') -ne 'service-wait,child,browser,wait') { throw 'pending state mishandled' }")

    def test_mysql_wait_timeout_has_no_child_or_browser(self):
        output = self.run_ps("function Get-Service { $s = [pscustomobject]@{ Status = 'StartPending' }; $s | Add-Member ScriptMethod WaitForStatus { param($status, $timeout) throw 'private-timeout-diagnostic' }; return $s }; if ((Invoke-WorkbenchLauncher -Root $root) -ne 1 -or $events.Count) { throw 'service timeout ignored' }")
        self.assertNotIn('private-timeout-diagnostic', output)

    def test_early_child_exit_never_opens_browser(self):
        self.run_ps("function Start-Process { [pscustomobject]@{ HasExited = $true; ExitCode = 7; Id = 12345 } }; if ((Invoke-WorkbenchLauncher -Root $root) -ne 1 -or $events.Count) { throw 'early exit ignored' }")

    def test_readiness_timeout_is_finite_and_retains_owned_child(self):
        output = self.run_ps("function Test-WorkbenchReady { return $false }; if ((Invoke-WorkbenchLauncher -Root $root -ReadyTimeoutSeconds 0) -ne 1 -or ($events -join ',') -ne 'child') { throw 'timeout mishandled' }")
        self.assertIn('12345', output)

    def test_browser_failure_keeps_waiting_for_owned_child(self):
        self.run_ps("function Open-WorkbenchBrowser { throw 'browser failure' }; if ((Invoke-WorkbenchLauncher -Root $root) -ne 1 -or ($events -join ',') -ne 'child,wait') { throw 'browser failure abandoned child' }")

    def test_readiness_checks_contract_and_static_marker(self):
        self.run_ps(r'''
# Restore real readiness function after the prelude's general-purpose override.
. $args[0]
function Invoke-WebRequest {
 param($Uri, $TimeoutSec, [switch]$UseBasicParsing, $ErrorAction)
 if ($TimeoutSec -gt 2) { throw 'unbounded HTTP probe' }
 if ($Uri -like '*/api/bootstrap') { return [pscustomobject]@{ StatusCode=200; Content=$script:bootstrap } }
 return [pscustomobject]@{ StatusCode=200; Content=$script:html }
}
$script:bootstrap = '{"schema_version":1,"knowledge":[],"scenarios":[],"cases":[],"runs":[],"notes":[],"models":[],"summary":{}}'
$script:html = '<script src="/app.js" defer></script><span>LEARNING WORKSPACE</span>'
if (!(Test-WorkbenchReady)) { throw 'valid service rejected' }
$script:html = '<script src="/learning.js" defer></script><span>LEARNING WORKSPACE</span>'
if (!(Test-WorkbenchReady)) { throw 'valid learning service rejected' }
$script:html = '<script src="/study.js" defer></script><span>LEARNING WORKSPACE</span>'
if (!(Test-WorkbenchReady)) { throw 'valid study service rejected' }
$script:html = '<script src="/study.js" defer></script>'
if (Test-WorkbenchReady) { throw 'unmarked study page accepted' }
$script:html = '<script src="/learning.js" defer></script>'
if (Test-WorkbenchReady) { throw 'unmarked learning page accepted' }
$script:html = '<html>foreign</html>'
if (Test-WorkbenchReady) { throw 'foreign static accepted' }
$script:html = '<script src="/app.js" defer></script><span>LEARNING WORKSPACE</span>'
$script:bootstrap = '{"schema_version":1}'
if (Test-WorkbenchReady) { throw 'partial bootstrap accepted' }
''')

    def test_process_start_error_restores_process_environment(self):
        output = self.run_ps(r'''
$env:MYSQL_HOST = 'original-host'
$env:MYSQL_PASSWORD = 'original-process-value'
function Start-Process { throw 'private-process-diagnostic' }
if ((Invoke-WorkbenchLauncher -Root $root) -ne 1) { throw 'process error ignored' }
if ($env:MYSQL_HOST -ne 'original-host' -or $env:MYSQL_PASSWORD -ne 'original-process-value') { throw 'environment not restored' }
''')
        self.assertNotIn('private-process-diagnostic', output)

    def test_default_root_is_launcher_parent_not_current_directory(self):
        self.run_ps(r'''
function Test-Path {
 param($LiteralPath, $PathType)
 $script:observedPath = $LiteralPath
 return $false
}
$script:expectedRoot = Split-Path (Split-Path $args[0] -Parent) -Parent
Set-Location -LiteralPath $root
if ((Invoke-WorkbenchLauncher) -ne 1) { throw 'missing python ignored' }
if ($script:observedPath -ne (Join-Path $script:expectedRoot '.venv\Scripts\python.exe')) { throw 'root not anchored' }
''')

    def test_password_user_priority_and_process_fallback(self):
        self.run_ps(r'''
. $args[0]
$env:MYSQL_PASSWORD = 'isolated-process-value'
$userValue = [Environment]::GetEnvironmentVariable('MYSQL_PASSWORD', 'User')
$expected = if ([string]::IsNullOrEmpty($userValue)) { $env:MYSQL_PASSWORD } else { $userValue }
if ((Get-WorkbenchPassword) -cne $expected) { throw 'credential priority mismatch' }
''')

    def test_readiness_http_error_fails_closed(self):
        self.run_ps(r'''
. $args[0]
function Invoke-WebRequest { throw 'HTTP unavailable' }
if (Test-WorkbenchReady) { throw 'HTTP failure accepted' }
''')

    def test_ast_parses_without_errors_and_dot_source_has_no_actions(self):
        self.run_ps(r'''
$tokens = $null; $errors = $null
[void][System.Management.Automation.Language.Parser]::ParseFile($args[0], [ref]$tokens, [ref]$errors)
if ($errors.Count) { throw ($errors | Out-String) }
if ($events.Count) { throw 'dot-source caused actions' }
''')


if __name__ == '__main__':
    unittest.main()
