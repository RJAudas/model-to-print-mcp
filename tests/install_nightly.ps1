<#
Install the local, per-user engineering check. Re-run after updating checks.py.
The task runs without elevation and never opens a console or changes a checkout.
#>
param([datetime]$At = '02:00')
$ErrorActionPreference = 'Stop'
$name = 'Model to Print - Nightly engineering checks'
$state = Join-Path $env:LOCALAPPDATA 'model-to-print-mcp\checks'
$config = Get-Content -LiteralPath (Join-Path $state 'settings.json') -Raw | ConvertFrom-Json
if (!$config.remote -or !$config.plates) {
    throw 'Configure the trusted main remote and saved plates in settings.json first.'
}
$python = & py -3.12 -c 'import sys; print(sys.executable)'
if ($LASTEXITCODE -ne 0) { throw 'Python 3.12 is required.' }
$pythonw = Join-Path (Split-Path $python -Parent) 'pythonw.exe'
if (!(Test-Path -LiteralPath $pythonw -PathType Leaf)) { throw "Missing $pythonw" }

# Install a stable copy so switching branches cannot change the scheduled program.
$script = Join-Path $state 'scheduled.py'
$arguments = '-I "' + $script + '" nightly'
$existing = Get-ScheduledTask -TaskName $name -TaskPath '\' -ErrorAction SilentlyContinue
if ($existing -and ($existing.Actions.Count -ne 1 -or $existing.Actions[0].Arguments -ne $arguments)) {
    throw "A different task already uses $name."
}
if ($existing.State -eq 'Running') { throw 'Wait for the nightly check to finish.' }
Copy-Item -LiteralPath (Join-Path $PSScriptRoot 'checks.py') -Destination $script
$action = New-ScheduledTaskAction -Execute $pythonw -Argument $arguments -WorkingDirectory $state
$trigger = New-ScheduledTaskTrigger -Daily -At $At
$user = [Security.Principal.WindowsIdentity]::GetCurrent().Name
$principal = New-ScheduledTaskPrincipal -UserId $user -LogonType Interactive -RunLevel Limited
$settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -MultipleInstances IgnoreNew -ExecutionTimeLimit (New-TimeSpan -Hours 2)
Register-ScheduledTask -TaskName $name -TaskPath '\' -Action $action -Trigger $trigger -Principal $principal -Settings $settings -Force
