# Synthetic files and a simulated scheduler. Run from a writable scratch directory.
[CmdletBinding()]
param()
$ErrorActionPreference = 'Stop'
$installer = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '..\install.ps1')).Path
$tempRoot = Join-Path $PWD.Path ('install-test-' + [guid]::NewGuid().ToString('N'))
$saved = @{}
foreach ($key in 'USERPROFILE','CODEX_HOME','LOCALAPPDATA','TEMP','TMP','PYTHONNOUSERSITE') {
  $saved[$key] = [Environment]::GetEnvironmentVariable($key,'Process')
}
$apps = @(Microsoft.PowerShell.Core\Get-Command python.exe -CommandType Application -ErrorAction SilentlyContinue)
$fake = @{task=$null; unavailable=$false; offline=$false; denied=$false; ticks=0; calls=0; checks=0}
function Assert-TestResult($Condition,[string]$Text) {
  if (!$Condition) {throw "Test failed: $Text"}
  $fake.checks++
}
function Assert-TestFailure([scriptblock]$Test,[string]$Message) {
  try {& $Test | Out-Null}
  catch {
    if ($_.Exception.Message -notlike "*$Message*") {throw}
    $fake.checks++
    return
  }
  throw "Expected failure: $Message"
}
# Every scheduler entry point is shadowed, including lookups and registration.
function Get-Command {
  param($Name,$CommandType,$ErrorAction)
  if ($Name -ne 'python.exe') {throw 'Unexpected command lookup'}
  if (!$fake.offline) {$apps}
}
function Get-ScheduledTask {
  param($TaskName,$TaskPath,$ErrorAction)
  $fake.calls++
  if ($fake.unavailable) {throw 'Scheduler unavailable'}
  $fake.task
}
function New-ScheduledTaskPrincipal {
  param($UserId,$LogonType,$RunLevel)
  [pscustomobject]@{UserId=$UserId;LogonType=$LogonType;RunLevel=$RunLevel}
}
function New-ScheduledTaskAction {
  param($Execute,$Argument,$WorkingDirectory)
  [pscustomobject]@{Execute=$Execute;Arguments=$Argument;WorkingDirectory=$WorkingDirectory}
}
function New-ScheduledTaskTrigger {param([switch]$AtLogOn,$User) 'mock trigger'}
function New-ScheduledTaskSettingsSet {
  param([switch]$Disable,[switch]$AllowStartIfOnBatteries,[switch]$DontStopIfGoingOnBatteries,[switch]$StartWhenAvailable,$MultipleInstances,$ExecutionTimeLimit,$RestartCount,$RestartInterval)
  if (!$Disable) {throw 'Watcher must be registered disabled'}
  'mock settings'
}
function Register-ScheduledTask {
  param($TaskName,$TaskPath,$Action,$Settings,$Trigger,$Principal,$Description)
  if ($fake.denied) {throw 'Permission denied'}
  if ($fake.task) {throw 'Duplicate registration'}
  if (!$Action.WorkingDirectory.StartsWith($tempRoot + '\')) {throw 'Outside test directory'}
  $fake.task = [pscustomobject]@{TaskName=$TaskName;TaskPath=$TaskPath;Principal=$Principal;Actions=@($Action);State='Disabled'}
}
function Export-ScheduledTask {
  param($TaskName,$TaskPath,$ErrorAction)
  return "<Task><Principals><Principal><UserId>$($fake.sid)</UserId></Principal></Principals></Task>"
}
function Enable-ScheduledTask {param($TaskName,$TaskPath) $fake.task.State='Ready'}
function Start-ScheduledTask {param($TaskName,$TaskPath) $fake.task.State='Running'}
function Disable-ScheduledTask {param($TaskName,$TaskPath) $fake.task.State='Disabled'}
function Stop-ScheduledTask {param($TaskName,$TaskPath) $fake.stopped=$true}
function Unregister-ScheduledTask {param($TaskName,$TaskPath,$Confirm) $fake.task=$null}
function Start-Sleep {
  param($Seconds)
  if (!$fake.frozen -and $fake.task.State -eq 'Running') {
    # Drive one isolated scan as a simulated watcher tick. No background process.
    $fake.ticks++
    $folder = $fake.task.Actions[0].WorkingDirectory
    $exe = Join-Path (Split-Path -Parent $fake.task.Actions[0].Execute) 'python.exe'
    & $exe -B -X utf8 (Join-Path $folder 'engine.py') scan | Out-Null
    if ($LASTEXITCODE -ne 0) {throw 'Test scan failed'}
  }
}
try {
  New-Item -ItemType Directory -Path $tempRoot | Out-Null
  $env:USERPROFILE = Join-Path $tempRoot 'profile'
  $env:LOCALAPPDATA = Join-Path $tempRoot 'local'
  $env:TEMP = $tempRoot
  $env:TMP = $tempRoot
  $env:PYTHONNOUSERSITE = '1'
  $env:CODEX_HOME = $null
  $standard = Join-Path $env:USERPROFILE '.agents\skills\shangban'
  $legacy = Join-Path $env:USERPROFILE '.codex\skills\shangban'
  $folderA = Join-Path $tempRoot 'folder A'
  $folderB = Join-Path $tempRoot 'folder B'
  New-Item -ItemType Directory -Path $folderA,$folderB | Out-Null
  $fake.offline = $true
  $fake.unavailable = $true
  $probe = & $installer -Mode probe | ConvertFrom-Json
  Assert-TestResult ($probe.skill -eq 'absent' -and !$probe.python -and $probe.task -eq 'unknown') 'fresh probe'
  Assert-TestResult (!(Test-Path -LiteralPath $env:USERPROFILE) -and !(Test-Path -LiteralPath $env:LOCALAPPDATA)) 'probe has no writes'
  $calls = $fake.calls
  $first = & $installer -Mode skill | ConvertFrom-Json
  $second = & $installer -Mode skill | ConvertFrom-Json
  Assert-TestResult ($first.installed -and !$second.installed -and $fake.calls -eq $calls) 'skill without scheduler or Python'
  Assert-TestResult ((Test-Path -LiteralPath $standard) -and !(Test-Path -LiteralPath $env:LOCALAPPDATA)) 'default destination, no archive'
  $state = & $installer -Mode status | ConvertFrom-Json
  Assert-TestResult (!$state.configured -and !$state.enabled) 'skill only status'
  New-Item -ItemType Directory -Path (Split-Path -Parent $legacy) | Out-Null
  if (!$standard.StartsWith($tempRoot + '\') -or !$legacy.StartsWith($tempRoot + '\')) {throw 'Outside test directory'}
  Move-Item -LiteralPath $standard -Destination $legacy
  $env:CODEX_HOME = Join-Path $tempRoot 'custom codex'
  $second = & $installer -Mode skill | ConvertFrom-Json
  Assert-TestResult (!$second.installed -and !(Test-Path -LiteralPath $env:CODEX_HOME)) 'legacy copy reused'
  New-Item -ItemType Directory -Path $standard | Out-Null
  $probe = & $installer -Mode probe | ConvertFrom-Json
  Assert-TestResult ($probe.location -eq 'multiple' -and $probe.skill -eq 'multiple') 'multiple copies reported'
  Assert-TestFailure {& $installer -Mode skill} 'multiple copies'
  if (!$standard.StartsWith($tempRoot + '\')) {throw 'Outside test directory'}
  Remove-Item -LiteralPath $standard
  Add-Content -LiteralPath (Join-Path $legacy 'SKILL.md') -Value 'test difference'
  Assert-TestFailure {& $installer -Mode skill} 'Existing skill differs'
  if (!$legacy.StartsWith($tempRoot + '\')) {throw 'Outside test directory'}
  Move-Item -LiteralPath $legacy -Destination (Join-Path $tempRoot 'old')
  $fake.offline=$false
  $fake.unavailable=$false
  $probe = & $installer -Mode probe | ConvertFrom-Json
  Assert-TestResult ($probe.python -and $probe.pythonw -and $probe.task -eq 'absent') 'Python with pythonw required for background tests'
  Assert-TestFailure {& $installer -Mode chat -Roots $folderA} 'No folders'
  Assert-TestFailure {& $installer -Mode folder -Roots $folderA,$folderB} 'exactly one'
  Assert-TestFailure {& $installer -Mode folder -Roots $env:USERPROFILE} 'local personal folder'
  Assert-TestFailure {& $installer -Mode folder -Roots (Join-Path $folderA '..')} 'local personal folder'
  $fake.denied=$true
  Assert-TestFailure {& $installer -Mode chat} 'Permission denied'
  Assert-TestResult (!$fake.task -and !(Test-Path -LiteralPath $env:LOCALAPPDATA)) 'registration denied before collection'
  $fake.denied=$false
  $fake.frozen=$true
  Assert-TestFailure {& $installer -Mode chat} 'fresh scan'
  Assert-TestResult (!$fake.task -and $fake.stopped) 'no heartbeat rolls back new task'
  $fake.frozen=$false
  Assert-TestFailure {& $installer -Mode chat} 'Paused'
  $running = & $installer -Mode chat -Reactivate | ConvertFrom-Json
  Assert-TestResult ($running.task -eq 'running' -and $running.scan.time -and $fake.ticks -gt 0) 'watcher heartbeat'
  $running = & $installer -Mode chat | ConvertFrom-Json
  Assert-TestResult ($running.task -eq 'running' -and $running.roots -eq 0) 'repeat without duplicate registration'
  Assert-TestFailure {& $installer -Mode folder -Roots $folderA} 'ChangeScope'
  $running = & $installer -Mode folder -Roots $folderA -ChangeScope | ConvertFrom-Json
  Assert-TestResult ($running.roots -eq 1) 'consented folder'
  Assert-TestFailure {& $installer -Mode folder -Roots $folderB} 'ChangeScope'
  & $installer -Mode pause | Out-Null
  Assert-TestFailure {& $installer -Mode folder -Roots $folderA} 'Paused'
  $state = & $installer -Mode status | ConvertFrom-Json
  Assert-TestResult (!$state.enabled -and $state.task -eq 'disabled') 'pause survives reinstall'
  $running = & $installer -Mode resume | ConvertFrom-Json
  Assert-TestResult ($running.enabled -and $running.task -eq 'running') 'resume'
  $owner = $fake.task.Principal.UserId
  $id = [Security.Principal.WindowsIdentity]::GetCurrent()
  $fake.task.Principal.UserId = ($id.Name -split '\\')[-1]
  $fake.sid = $id.User.Value
  Assert-TestResult ((& $installer -Mode probe | ConvertFrom-Json).task -eq 'running') 'verified short owner'
  $fake.sid = 'S-1-5-18'
  Assert-TestResult ((& $installer -Mode probe | ConvertFrom-Json).task -eq 'foreign') 'short owner mismatch'
  $fake.task.Principal.UserId = 'not-the-owner'
  Assert-TestFailure {& $installer -Mode stop} 'Different task'
  Assert-TestResult ($fake.task.State -eq 'Running') 'foreign task untouched'
  $fake.task.Principal.UserId = $owner
  $fake.offline=$true
  Assert-TestFailure {& $installer -Mode stop} 'Archive pause unconfirmed'
  Assert-TestResult (!$fake.task) 'schedule removed despite missing Python'
  $fake.offline=$false
  Assert-TestFailure {& $installer -Mode folder -Roots $folderA} 'Paused'
  & $installer -Mode stop | Out-Null
  $state = & $installer -Mode status | ConvertFrom-Json
  Assert-TestResult (!$state.enabled -and $state.task -eq 'absent' -and $state.configured) 'stop retains paused archive'
  & $installer -Mode folder -Roots $folderA -Reactivate | Out-Null
  $archive = Join-Path $env:LOCALAPPDATA 'Shangban\private.sqlite'
  if (!$archive.StartsWith($tempRoot + '\')) {throw 'Outside test directory'}
  [IO.File]::WriteAllText($archive,'intentionally invalid synthetic database')
  $probe = & $installer -Mode probe | ConvertFrom-Json
  Assert-TestResult ($probe.task -eq 'running') 'probe independent of damaged archive'
  Assert-TestFailure {& $installer -Mode pause} 'Archive pause unconfirmed'
  Assert-TestResult ($fake.task.State -eq 'Disabled') 'disable despite damaged archive'
  Assert-TestFailure {& $installer -Mode stop} 'Archive pause unconfirmed'
  Assert-TestResult (!$fake.task) 'remove despite damaged archive'
  "Passed $($fake.checks) checks with synthetic data and simulated tasks."
} finally {
  foreach ($key in $saved.Keys) {[Environment]::SetEnvironmentVariable($key,$saved[$key],'Process')}
  $resolved = (Resolve-Path -LiteralPath $tempRoot).Path
  if ($resolved -eq $tempRoot -and (Split-Path -Parent $resolved) -eq $PWD.Path -and
      (Split-Path -Leaf $resolved) -match '^install-test-[0-9a-f]{32}$' -and
      !((Get-Item -LiteralPath $resolved).Attributes -band [IO.FileAttributes]::ReparsePoint)) {
    Remove-Item -LiteralPath $resolved -Recurse -Force
  }
}
