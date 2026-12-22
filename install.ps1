[CmdletBinding()]
param(
  [Parameter(Mandatory=$true)]
  [ValidateSet('probe','skill','chat','folder','wide','pause','resume','status','stop')][string]$Mode,
  [string[]]$Roots=@(),
  [switch]$Reactivate,
  [switch]$ChangeScope
)
$ErrorActionPreference = 'Stop'
$Mode = $Mode.ToLowerInvariant()
$isWin = [Environment]::OSVersion.Platform -eq 'Win32NT'
if (!$isWin) {
  if ($Mode -eq 'probe') {
    [ordered]@{windows=$false;python=$false;pythonw=$false;scheduler='unavailable';skill='unknown';location='none';task='unknown'} | ConvertTo-Json -Compress
    return
  }
  throw 'Windows required.'
}
if ($Mode -notin 'folder','wide' -and $Roots.Count) {throw 'No folders allowed for this mode.'}
if ($Mode -eq 'folder' -and $Roots.Count -ne 1) {throw 'Select exactly one personal folder.'}
$taskName = 'Shangban-Local-v1'
$source = Join-Path $PSScriptRoot 'skills\shangban'
$default = Join-Path $env:USERPROFILE '.agents\skills\shangban'
$legacy = Join-Path $env:USERPROFILE '.codex\skills\shangban'
$preferred = if ($env:CODEX_HOME) { Join-Path $env:CODEX_HOME 'skills\shangban' } else {$default}
$candidates = @($preferred,$default,$legacy | Sort-Object -Unique)
$installed = @($candidates | Where-Object {Test-Path -LiteralPath $_})
$target = if ($installed.Count -eq 1) {$installed[0]} else {$preferred}
$engine = Join-Path $target 'scripts\engine.py'
$taskArgs = '-B -X utf8 "' + $engine + '" watch'
$location = if ($installed.Count -gt 1) {'multiple'} elseif (!$installed.Count) {'none'} elseif ($target -eq $default) {'agents'} else {'codex'}

function Get-ShangbanSkillState {
  if ($installed.Count -gt 1) {return 'multiple'}
  if (!$installed.Count) {return 'absent'}
  foreach ($file in Get-ChildItem -LiteralPath $source -Recurse -File) {
    $dst = Join-Path $target $file.FullName.Substring($source.Length+1)
    if (!(Test-Path -LiteralPath $dst -PathType Leaf) -or (Get-FileHash -LiteralPath $dst).Hash -ne (Get-FileHash -LiteralPath $file.FullName).Hash) {return 'different'}
  }
  return 'same'
}
function Install-ShangbanFiles {
  if ($skillState -eq 'same') {return}
  if ($skillState -ne 'absent') {throw 'Existing skill differs or multiple copies exist. Review before replacing.'}
  $base = Split-Path -Parent $target
  New-Item -ItemType Directory -Force -Path $base | Out-Null
  $stage = Join-Path $base ('.shangban-' + [guid]::NewGuid().ToString('N'))
  Copy-Item -LiteralPath $source -Destination $stage -Recurse
  [IO.Directory]::Move($stage,$target)
}
if ($Mode -eq 'skill') {
  $skillState = Get-ShangbanSkillState
  Install-ShangbanFiles
  [ordered]@{skill='same';installed=($skillState -eq 'absent');backgroundChanged=$false} | ConvertTo-Json -Compress
  return
}

function Get-ShangbanTask {
  try { Get-ScheduledTask -TaskPath '\' -TaskName $taskName -ErrorAction Stop }
  catch {
    if ($_.CategoryInfo.Category -ne 'ObjectNotFound' -or $_.Exception -is [System.Management.Automation.CommandNotFoundException]) {throw}
  }
}
$identity = [Security.Principal.WindowsIdentity]::GetCurrent()
$who = $identity.Name
function Test-ShangbanTask($Item) {
  $ownerOK = $Item.Principal.UserId -in @($who,$identity.User.Value)
  # Some local accounts are displayed without a domain. Trust the registered
  # principal's SID in task XML, never a matching short display name alone.
  if (!$ownerOK -and $Item.Principal.UserId -eq ($who -split '\\')[-1] -and
      $Item.TaskName -eq $taskName -and $Item.TaskPath -eq '\') {
    try {
      $definition = [xml](Export-ScheduledTask -TaskName $taskName -TaskPath '\' -ErrorAction Stop)
      $ownerOK = @($definition.Task.Principals.Principal).Count -eq 1 -and
                 $definition.Task.Principals.Principal.UserId -eq $identity.User.Value
    } catch { $ownerOK = $false }
  }
  return ($Item.TaskName -eq $taskName -and $Item.TaskPath -eq '\' -and
    $ownerOK -and
    $Item.Principal.RunLevel -eq 'Limited' -and $Item.Principal.LogonType -eq 'Interactive' -and
    @($Item.Actions).Count -eq 1 -and $Item.Actions.WorkingDirectory -eq (Split-Path -Parent $engine) -and
    $Item.Actions.Arguments -eq $taskArgs -and
    [IO.Path]::GetFileName($Item.Actions.Execute) -eq 'pythonw.exe')
}
function Disable-ShangbanWatcher([bool]$Remove) {
  $current = Get-ShangbanTask
  if (!$current) {return}
  if (!(Test-ShangbanTask $current)) {throw 'Different task already exists. No task changes made.'}
  Disable-ScheduledTask -TaskName $taskName -TaskPath '\' | Out-Null
  Stop-ScheduledTask -TaskName $taskName -TaskPath '\' | Out-Null
  if ($Remove) {Unregister-ScheduledTask -TaskName $taskName -TaskPath '\' -Confirm:$false}
  $remaining = Get-ShangbanTask
  if (($Remove -and $remaining) -or (!$Remove -and $remaining -and $remaining.State -ne 'Disabled')) {throw 'Could not confirm task shutdown.'}
}
$scheduler = 'available'
$task = $null
$taskState = 'absent'
try {
  $task = Get-ShangbanTask
  if ($task) {
    $taskState = if (Test-ShangbanTask $task) {([string]$task.State).ToLowerInvariant()} else {'foreign'}
  }
} catch {
  $scheduler = if ($_.Exception -is [System.Management.Automation.CommandNotFoundException]) {'unavailable'} else {'unknown'}
  $taskState = 'unknown'
}
# Shut down a verified task before any dependency, file or database checks.
if ($Mode -in 'pause','stop' -and $task) {Disable-ShangbanWatcher ($Mode -eq 'stop')}
$skillState = Get-ShangbanSkillState
$python = $null
$pythonw = $null
foreach ($app in Get-Command python.exe -CommandType Application -ErrorAction SilentlyContinue) {
  if ($app.Source -match '\\Microsoft\\WindowsApps\\') {continue}
  try {
    & $app.Source -I -S -B -c 'import sys; sys.exit(0 if sys.version_info>=(3,10) else 1)' 2>$null | Out-Null
    if ($LASTEXITCODE -ne 0) {continue}
    $python = $app.Source
    $candidate = Join-Path (Split-Path -Parent $python) 'pythonw.exe'
    if (Test-Path -LiteralPath $candidate -PathType Leaf) {$pythonw = $candidate; break}
  } catch {continue}
}
$info = [ordered]@{windows=$true;python=[bool]$python;pythonw=[bool]$pythonw;scheduler=$scheduler;skill=$skillState;location=$location;task=$taskState}
if ($Mode -eq 'probe') {$info | ConvertTo-Json -Compress; return}

$OutputEncoding = [Text.UTF8Encoding]::new($false)
function Invoke-ShangbanCommand([string]$Op,[string]$Payload) {
  if (!$python -or !(Test-Path -LiteralPath $engine -PathType Leaf)) {throw 'Python or engine unavailable.'}
  if ($Payload) {$result = $Payload | & $python -B -X utf8 $engine $Op}
  else {$result = & $python -B -X utf8 $engine $Op}
  if ($LASTEXITCODE -ne 0) {throw "Shangban $Op failed."}
  return ($result | ConvertFrom-Json)
}
$hasArchive = Test-Path -LiteralPath (Join-Path $env:LOCALAPPDATA 'Shangban\private.sqlite') -PathType Leaf
if ($Mode -in 'pause','stop') {
  if ($hasArchive) {
    if ($skillState -ne 'same' -or !$python) {throw 'Archive pause unconfirmed. Check the task separately and pause the AI reminder.'}
    # Pause without decoding unrelated records. A damaged lead must not block shutdown.
    try {Invoke-ShangbanCommand pause | Out-Null}
    catch {throw 'Archive pause unconfirmed. Check the task separately and pause the AI reminder.'}
  }
  if ($scheduler -ne 'available') {throw 'Could not verify scheduler shutdown. Check this task separately.'}
  [ordered]@{enabled=$false;task=if ($task -and $Mode -eq 'pause') {'disabled'} else {'absent'}} | ConvertTo-Json -Compress
  return
}
if ($Mode -eq 'status') {
  if (!$hasArchive) {$info.configured=$false; $info.enabled=$false}
  elseif ($skillState -eq 'same' -and $python) {
    $state = Invoke-ShangbanCommand status
    foreach ($prop in $state.PSObject.Properties) {$info[$prop.Name]=$prop.Value}
  } else {$info.error='Archive status unavailable'}
  $info | ConvertTo-Json -Compress -Depth 5
  return
}
if ($skillState -notin 'absent','same') {throw 'Existing skill differs or multiple copies exist. Review before replacing.'}
if ($scheduler -ne 'available') {throw 'Cannot verify scheduler access. Use skill mode for chat only.'}
if (!$python -or !$pythonw) {throw 'Python 3.10+ with pythonw required. Use skill mode for chat only.'}
if ($task -and ($taskState -eq 'foreign' -or $task.Actions.Execute -ne $pythonw)) {throw 'Different task already exists. No changes made.'}
if ($Mode -eq 'wide') {
  $personal = @([Environment]::GetFolderPath('Desktop'),[Environment]::GetFolderPath('MyDocuments'),(Join-Path $env:USERPROFILE 'Downloads')) |
    Where-Object {$_ -match '^[a-z]:[\\/]' -and [IO.DriveInfo]::new($_).DriveType -in 'Fixed','Removable' -and (Test-Path -LiteralPath $_ -PathType Container)} | Select-Object -Unique
  if (!$Roots.Count) {$Roots=@($personal)}
  if (!$Roots.Count -or @($Roots | Where-Object {$_ -notin $personal}).Count) {throw 'Wide mode is limited to local personal folders.'}
}
foreach ($path in $Roots) {
  if ($path -notmatch '^[a-z]:[\\/]' -or $path -match '(^|[\\/])\.\.([\\/]|$)' -or
      [IO.DriveInfo]::new($path).DriveType -notin 'Fixed','Removable' -or
      [IO.Path]::GetFullPath($path).TrimEnd('\') -in @($env:USERPROFILE.TrimEnd('\'),[IO.Path]::GetPathRoot($path).TrimEnd('\')) -or
      !(Test-Path -LiteralPath $path -PathType Container)) {throw 'Select an existing local personal folder.'}
}
if ($Mode -eq 'resume' -and (!$task -or $skillState -ne 'same' -or !$hasArchive)) {throw 'No paused installation to resume. Reinstall with explicit consent.'}
Install-ShangbanFiles
$before = Invoke-ShangbanCommand status
$payload = @{mode=$Mode;roots=@($Roots)} | ConvertTo-Json -Compress
$scopeChanged=$false
if ($Mode -ne 'resume') {
  if (($taskState -eq 'disabled' -or ($before.configured -and (!$before.enabled -or !$task))) -and !$Reactivate) {throw 'Paused. Use resume or explicitly reinstall with -Reactivate.'}
  $scopeChanged=$before.configured -and !(Invoke-ShangbanCommand scope $payload).same
  if ($scopeChanged -and !$ChangeScope) {throw 'Permission change requires explicit consent and -ChangeScope.'}
} elseif (!$before.configured) {throw 'No configuration to resume.'}

function Register-ShangbanWatcher {
  $principal = New-ScheduledTaskPrincipal -UserId $who -LogonType Interactive -RunLevel Limited
  $action = New-ScheduledTaskAction -Execute $pythonw -Argument $taskArgs -WorkingDirectory (Split-Path -Parent $engine)
  $trigger = New-ScheduledTaskTrigger -AtLogOn -User $who
  $settings = New-ScheduledTaskSettingsSet -Disable -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -StartWhenAvailable -MultipleInstances IgnoreNew -ExecutionTimeLimit ([timespan]::Zero) -RestartCount 5 -RestartInterval (New-TimeSpan -Minutes 1)
  Register-ScheduledTask -TaskName $taskName -TaskPath '\' -Action $action -Settings $settings -Trigger $trigger -Principal $principal -Description 'Shangban local intake and daily review. No network access required.' | Out-Null
}
$created=$false
$activated=$false
try {
  if (!$task) {Register-ShangbanWatcher; $created=$true}
  if ($Mode -eq 'resume') {Invoke-ShangbanCommand resume | Out-Null}
  else {Invoke-ShangbanCommand setup $payload | Out-Null}
  $activated=$true
  # Only the watcher scans. A foreground scan would mask a failed launch.
  $current = Get-ShangbanTask
  if (!(Test-ShangbanTask $current) -or $current.Actions.Execute -ne $pythonw) {throw 'Task ownership check failed.'}
  if ($current.State -eq 'Disabled') {Enable-ScheduledTask -TaskName $taskName -TaskPath '\' | Out-Null}
  if ($current.State -ne 'Running') {Start-ScheduledTask -TaskName $taskName -TaskPath '\'}
  for ($attempt=0; $attempt -lt 25; $attempt++) {
    Start-Sleep -Seconds 2
    $current = Get-ShangbanTask
    if (!(Test-ShangbanTask $current) -or $current.State -ne 'Running') {continue}
    $after = Invoke-ShangbanCommand status
    if ($after.enabled -and !$after.error -and $after.scan.time -and $after.scan.time -ne $before.scan.time) {
      $after | Add-Member -NotePropertyName task -NotePropertyValue 'running'
      $after | ConvertTo-Json -Depth 5 -Compress
      return
    }
  }
  throw 'Watcher did not produce a fresh scan. Check scheduler permissions and status.'
} catch {
  if ($created -or $taskState -eq 'disabled' -or ($activated -and (!$before.enabled -or $scopeChanged))) {
    try {Disable-ShangbanWatcher $created} finally {if ($activated) {Invoke-ShangbanCommand pause | Out-Null}}
  }
  throw
}
