param([Parameter(Mandatory=$true)][string]$VivadoBin)
$ErrorActionPreference = 'Stop'
$taskRoot = Split-Path -Parent $PSScriptRoot
$taskRtl = Join-Path $taskRoot 'Vivado/project_5/rtl'
$taskBuild = Join-Path $taskRoot 'build/rtl'
$taskScenes = Join-Path $taskRoot 'build/test_results'
if (!(Test-Path -LiteralPath "$taskScenes/game_play.hex")) { throw 'Run tests/run_host.py first to generate scene inputs.' }
New-Item -ItemType Directory -Path $taskBuild -Force | Out-Null
Copy-Item "$taskScenes/game_*.hex", "$taskScenes/player_*.hex" -Destination $taskBuild
Push-Location $taskBuild
try {
    & "$VivadoBin/xvlog.bat" -sv "$taskRtl/musicbox_font.v" "$taskRtl/musicbox_hdmi_regs.v" "$taskRtl/musicbox_hdmi_renderer.v" "$taskRoot/sim/tb_hdmi_regs.sv" "$taskRoot/sim/tb_renderer.sv"
    if ($LASTEXITCODE -ne 0) { throw "RTL compiler did not complete (exit $LASTEXITCODE). Check the Vivado runtime installation and xvlog log before rerunning." }
    foreach ($taskTest in @(@('tb_hdmi_regs','HDMI REGS PASS'), @('tb_renderer','HDMI RENDERER PASS'))) {
        $taskTop = $taskTest[0]
        & "$VivadoBin/xelab.bat" $taskTop -s $taskTop
        if ($LASTEXITCODE -ne 0) { throw "Elaboration failed: $taskTop" }
        & "$VivadoBin/xsim.bat" $taskTop -tclbatch "$taskRoot/sim/run_sim.tcl" -log "$taskTop.log"
        if ($LASTEXITCODE -ne 0 -or !(Select-String -LiteralPath "$taskTop.log" -SimpleMatch $taskTest[1] -Quiet)) { throw "RTL test failed: $taskTop" }
    }
} finally { Pop-Location }
Write-Output 'RTL REGRESSIONS PASS'
