# Double-click Launcher Implementation Plan

**Goal:** User-approved Windows double-click launcher for the existing MySQL workbench.
**Architecture:** Root start.bat invokes scripts/start-workbench.ps1 from its own absolute location. PowerShell checks virtualenv, MySQL80, credentials and port; launches existing backend in console and opens browser only after readiness. No DDL, no password literals, no process termination, no automatic elevation. No Git repository: no commits.

## Task 1: launcher and isolated tests
- Create start.bat and scripts/start-workbench.ps1. Batch uses cd /d "%~dp0", powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\start-workbench.ps1", preserves error and pauses on failure.
- PowerShell anchors on $PSScriptRoot parent, uses .venv/Scripts/python.exe, User MYSQL_PASSWORD with Process fallback, explicit MySQL config, MySQL80 service state/start error handling, no output of secrets.
- Existing8765 must respond bootstrap with expected contract and static app marker to identify workbench; otherwise refuse busy port. Open recognized existing workbench without restarting it. Credential absence must not block opening existing valid instance.
- Fresh start uses existing back.app.api.server via child process, inherited console logs, finite readiness timeout, checks child exited, opens browser only after ready, then waits for child exit. Never kills processes, including readiness failures (explain remaining child if any).
- Test in isolated PowerShell harness with mocked service/process/browser/HTTP/port calls and temp root paths: missing Python, missing password, MySQL startup failure, foreign port, existing workbench, startup success, startup failure/timeout, path with spaces. No formal database writes or stopping the current service.
- Observe missing-script/test RED, implement, run tests GREEN; parse PowerShell AST and batch invocation. Test actual existing-service branch without browser popup by injectable harness only.

## Task 2: independent review and docs
- Review source and test outputs, fix important issues; verify no secrets/DDL/kill/elevation. Update README with double-click instructions and Ctrl+C/terminal close stop guidance; explain MySQL remains running and errors need admin/manual start.
