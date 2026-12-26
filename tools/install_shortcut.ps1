# Adds a Start menu shortcut that starts the unlocker without a UAC prompt, through a scheduled task that runs with
# administrator rights. Windows asks for permission once, to create the task. -Remove deletes both.
param([switch]$Remove)

$ErrorActionPreference = 'Stop'
$taskName = 'Genshin FPS Unlocker'
$project = Split-Path $PSScriptRoot
$conhost = "$env:SystemRoot\System32\conhost.exe"
$link = Join-Path ([Environment]::GetFolderPath('Programs')) 'Genshin Impact (FPS unlock).lnk'

function Invoke-Elevated([string]$Script) {
    $encoded = [Convert]::ToBase64String([Text.Encoding]::Unicode.GetBytes("`$ErrorActionPreference = 'Stop'`n$Script"))
    $process = Start-Process pwsh -Verb RunAs -WindowStyle Hidden -Wait -PassThru -ArgumentList @(
        '-NoProfile', '-NonInteractive', '-EncodedCommand', $encoded)
    if ($process.ExitCode -ne 0) { throw "The elevated step failed with exit code $($process.ExitCode)." }
}

if ($Remove) {
    Invoke-Elevated "Unregister-ScheduledTask -TaskName '$taskName' -Confirm:`$false"
    if (Test-Path $link) { Remove-Item $link }
    "Removed the task and the shortcut."
    return
}

$python = & python (Join-Path $project 'environment.py')
if ($LASTEXITCODE -ne 0) { throw 'Could not create the virtual environment.' }

# Priority 4 is normal; a task's default of 7 would start the game below normal. The headless console host keeps
# console windows off the desktop.
$user = [Security.Principal.WindowsIdentity]::GetCurrent().Name
$script = Join-Path $project 'fps_unlocker.py'
Invoke-Elevated @"
`$action = New-ScheduledTaskAction -Execute '$conhost' -Argument '--headless "$python" "$script"' -WorkingDirectory '$project'
`$principal = New-ScheduledTaskPrincipal -UserId '$user' -LogonType Interactive -RunLevel Highest
`$settings = New-ScheduledTaskSettingsSet -Priority 4 -ExecutionTimeLimit ([TimeSpan]::Zero) -MultipleInstances Parallel -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries
Register-ScheduledTask -TaskName '$taskName' -Action `$action -Principal `$principal -Settings `$settings -Force
"@

$shortcut = (New-Object -ComObject WScript.Shell).CreateShortcut($link)
$shortcut.TargetPath = $conhost
$shortcut.Arguments = "--headless schtasks.exe /run /tn `"$taskName`""
$shortcut.Description = 'Starts Genshin Impact with the FPS unlocker'
$config = Join-Path $env:LOCALAPPDATA 'coding_bench\fpsunlocker\data\fps_config.json'
if (Test-Path $config) { $shortcut.IconLocation = (Get-Content $config -Raw | ConvertFrom-Json).GamePath + ',0' }
$shortcut.Save()
"Created $link"
