param(
    [string]$ProjectRoot = (Split-Path $PSScriptRoot -Parent),
    [string]$Python = '',
    [switch]$CheckOnly
)
# VXPortView SRS 수집 예약만 등록한다 (REQ-SYNC-003). VXvue 예약(QA_SRS_Collect)은 건드리지 않는다.
# 같은 작업에 동작을 덧붙이면 실행 제한 시간과 마지막 실행 결과를 함께 써서 VXvue 실패가 가려지므로 따로 둔다.
$ErrorActionPreference = 'Stop'
$TaskName = 'QA_SRS_Collect_VXPortView'
$ProjectRoot = (Resolve-Path -LiteralPath $ProjectRoot).Path
if (-not $Python) { $Python = Join-Path $ProjectRoot '.venv\Scripts\python.exe' }
$script = Join-Path $ProjectRoot 'scripts\collect_srs_spec.py'
foreach ($file in @($Python, $script)) {
    if (-not (Test-Path -LiteralPath $file -PathType Leaf)) { throw "필요한 파일이 없습니다: $file" }
}
& $Python $script --profile vxportview --check
if ($LASTEXITCODE -ne 0) { throw 'VXPortView 수집 설정 확인에 실패했습니다.' }
$collectArgs = '"{0}" --profile vxportview' -f $script
Write-Output "${TaskName}: 평일 04:00, 로그온 5분 뒤 / $collectArgs"
if ($CheckOnly) { Write-Output '계획 확인 완료. 예약은 변경하지 않았습니다.'; exit 0 }
$identity = [Security.Principal.WindowsIdentity]::GetCurrent()
$windowsPrincipal = New-Object Security.Principal.WindowsPrincipal($identity)
if (-not $windowsPrincipal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
    throw 'S4U 예약을 등록하려면 관리자 PowerShell에서 실행해야 합니다.'
}
$old = Get-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue
if ($old) {
    $backup = Join-Path $ProjectRoot ('backups\srs-schedule-' + (Get-Date -Format 'yyyyMMdd-HHmmss'))
    New-Item -ItemType Directory -Path $backup | Out-Null
    Export-ScheduledTask -TaskName $old.TaskName -TaskPath $old.TaskPath |
        Set-Content -LiteralPath (Join-Path $backup ($TaskName + '.xml')) -Encoding Unicode
}
$action = New-ScheduledTaskAction -Execute $Python -Argument $collectArgs -WorkingDirectory $ProjectRoot
$principal = New-ScheduledTaskPrincipal -UserId $identity.Name -LogonType S4U -RunLevel Limited
# 운영 QA Agent가 변경 리포트 메일을 보내는 평일 04:00에 돈다. PC가 꺼져 있었으면 켜진 뒤 가장 빠르게 만회한다(StartWhenAvailable).
# 부팅 직후 만회는 도메인 로그온에 실패할 수 있어 로그온 5분 뒤에도 한 번 돈다. 그날 04:00 이후 완료본이 있으면 다시 수집하지 않는다.
$daily = New-ScheduledTaskTrigger -Weekly -DaysOfWeek Monday,Tuesday,Wednesday,Thursday,Friday -At '04:00'
$logon = New-ScheduledTaskTrigger -AtLogOn -User $identity.Name
$logon.Delay = 'PT5M'
$settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -MultipleInstances Queue -ExecutionTimeLimit (New-TimeSpan -Hours 2) -RestartCount 3 -RestartInterval (New-TimeSpan -Minutes 10)
$settings.Enabled = $true
if ($old) {
    Set-ScheduledTask -TaskName $old.TaskName -TaskPath $old.TaskPath -Action $action -Principal $principal -Trigger @($daily, $logon) -Settings $settings | Out-Null
} else {
    Register-ScheduledTask -TaskName $TaskName -Action $action -Trigger @($daily, $logon) -Settings $settings -Principal $principal | Out-Null
}
Get-ScheduledTask -TaskName $TaskName |
    Select-Object TaskName,State,@{Name='LogonType';Expression={$_.Principal.LogonType}},@{Name='Arguments';Expression={$_.Actions.Arguments}} |
    Format-List
Write-Output "$TaskName 등록 완료."
