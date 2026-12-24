# Registers the weekly ranking as a Windows task. Run again to update it.
# Remove it with: Unregister-ScheduledTask -TaskName "NBA Awards Weekly Ranking"
#
# Starts Sundays at 9:00 and retries every 2 hours until the evening. Once a
# ranking is published and on GitHub, later runs change nothing. If the PC was off, it runs
# when the PC is next on.

$root = Split-Path -Parent $PSScriptRoot
$log = Join-Path $root "data\logs\weekly.log"
New-Item -ItemType Directory -Force (Split-Path -Parent $log) | Out-Null

$action = New-ScheduledTaskAction -Execute (Join-Path $root ".venv\Scripts\pythonw.exe") `
    -Argument "-m awards_tracker.cli --log `"$log`" weekly --push" -WorkingDirectory $root
$trigger = New-ScheduledTaskTrigger -Weekly -DaysOfWeek Sunday -At 9am
$trigger.Repetition = (New-ScheduledTaskTrigger -Once -At 9am `
    -RepetitionInterval (New-TimeSpan -Hours 2) -RepetitionDuration (New-TimeSpan -Hours 10)).Repetition
$settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -RunOnlyIfNetworkAvailable `
    -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -ExecutionTimeLimit (New-TimeSpan -Minutes 30)

Register-ScheduledTask -TaskName "NBA Awards Weekly Ranking" -Action $action -Trigger $trigger `
    -Settings $settings -Description "Refreshes NBA stats and sends the MVP, DPOY and ROY rankings to the website." -Force |
    Select-Object TaskName, State
