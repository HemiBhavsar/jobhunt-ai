# Optional: Register a Windows Task Scheduler job to trigger the backend pipeline
# every 2 hours between 08:00 and 18:00 daily (backend must be running).
$TaskName = "JobHuntAI-2Hour-Trigger"
$Action = New-ScheduledTaskAction -Execute "powershell.exe" -Argument "-NoProfile -WindowStyle Hidden -Command `"try { Invoke-RestMethod -Method Post -Uri 'http://localhost:8000/api/pipeline/run' -ContentType 'application/json' -Body '{\"max_jobs\":10}' } catch {}`""
$Trigger = New-ScheduledTaskTrigger -Daily -At 8:00AM
$Trigger.Repetition = (New-ScheduledTaskTrigger -Once -At 8:00AM -RepetitionInterval (New-TimeSpan -Hours 2) -RepetitionDuration (New-TimeSpan -Hours 10)).Repetition
$Settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries

Register-ScheduledTask -TaskName $TaskName -Action $Action -Trigger $Trigger -Settings $Settings -Force | Out-Null
Write-Host "Registered Windows Task Scheduler task '$TaskName' (every 2h from 08:00 to 18:00)." -ForegroundColor Green
