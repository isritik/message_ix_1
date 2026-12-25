# Runs the SSP1 and SSP3 baselines, then the six carbon-price runs, one after another.
# The SSP2 baseline is already solved. Each step writes logs\<name>.log.
param([string]$Python = "C:\Users\ritika\AppData\Local\anaconda3\envs\message\python.exe")
$envRoot = Split-Path $Python
$env:JAVA_HOME = "$envRoot\Library\lib\jvm"
$env:Path = "$envRoot;$envRoot\Scripts;$envRoot\Library\bin;$env:JAVA_HOME\bin;C:\GAMS\48;$env:Path"
Set-Location $PSScriptRoot
New-Item -ItemType Directory -Force logs | Out-Null
$steps = @(
    @("run_bilateral.py", "SSP1"), @("run_bilateral.py", "SSP3"),
    @("run_policy.py", "SSP2", "1000f"), @("run_policy.py", "SSP2", "600f"),
    @("run_policy.py", "SSP1", "1000f"), @("run_policy.py", "SSP1", "600f"),
    @("run_policy.py", "SSP3", "1000f"), @("run_policy.py", "SSP3", "600f")
)
foreach ($s in $steps) {
    $log = "logs\" + (($s -join "_") -replace "\.py", "") + ".log"
    "$(Get-Date -Format HH:mm) start $($s -join ' ')" | Tee-Object -Append logs\run_all.log
    & $Python -u @s *> $log
    $tail = (Select-String -Path $log -Pattern "objective|Infeasible|Error" | Select-Object -Last 1).Line
    "$(Get-Date -Format HH:mm) done  $($s -join ' ') (exit $LASTEXITCODE): $tail" | Tee-Object -Append logs\run_all.log
}
