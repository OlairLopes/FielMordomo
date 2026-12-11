<#
.SYNOPSIS
  Instala (ou remove) a tarefa agendada que inicia o agente facial no logon do Windows.

.EXAMPLE
  powershell -ExecutionPolicy Bypass -File agente_facial\instalar_tarefa.ps1
  powershell -ExecutionPolicy Bypass -File agente_facial\instalar_tarefa.ps1 -SomenteMostrar
  powershell -ExecutionPolicy Bypass -File agente_facial\instalar_tarefa.ps1 -Remover

.NOTES
  - Roda como o usuario atual, ao fazer logon. O computador precisa entrar nesse usuario.
  - Se o agente parar, o Agendador reinicia a cada 1 minuto.
  - Log em agente_facial\agente.log (rotativo).
#>
param(
    [string]$Python = "",
    [string]$NomeTarefa = "FielMordomo - Agente Facial",
    [switch]$SomenteMostrar,
    [switch]$Remover
)

$ErrorActionPreference = "Stop"
$Raiz = Split-Path -Parent $PSScriptRoot
$Config = Join-Path $Raiz "agente_facial\config.json"
$Log = Join-Path $Raiz "agente_facial\agente.log"

if ($Remover) {
    if (Get-ScheduledTask -TaskName $NomeTarefa -ErrorAction SilentlyContinue) {
        Unregister-ScheduledTask -TaskName $NomeTarefa -Confirm:$false
        Write-Host "Tarefa removida: $NomeTarefa"
    } else {
        Write-Host "Tarefa nao encontrada: $NomeTarefa"
    }
    return
}

if (-not $Python) {
    $cmd = Get-Command python -ErrorAction SilentlyContinue
    if (-not $cmd) { throw "Python nao encontrado no PATH. Informe -Python C:\caminho\python.exe" }
    $Python = $cmd.Source
}
if (-not (Test-Path $Config)) {
    throw "Configuracao nao encontrada: $Config (copie config.exemplo.json para config.json e preencha)."
}

$Argumentos = "-m agente_facial --config `"$Config`" --log `"$Log`" executar"

Write-Host "Tarefa:     $NomeTarefa"
Write-Host "Python:     $Python"
Write-Host "Argumentos: $Argumentos"
Write-Host "Pasta:      $Raiz"
if ($SomenteMostrar) { return }

$acao = New-ScheduledTaskAction -Execute $Python -Argument $Argumentos -WorkingDirectory $Raiz
$gatilho = New-ScheduledTaskTrigger -AtLogOn -User $env:USERNAME
$ajustes = New-ScheduledTaskSettingsSet `
    -RestartCount 999 -RestartInterval (New-TimeSpan -Minutes 1) `
    -ExecutionTimeLimit ([TimeSpan]::Zero) `
    -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -StartWhenAvailable
Register-ScheduledTask -TaskName $NomeTarefa -Action $acao -Trigger $gatilho -Settings $ajustes `
    -Description "Reconhecimento facial da entrada (FielMordomo)." -Force | Out-Null
Write-Host "Tarefa instalada. Para iniciar agora: Start-ScheduledTask -TaskName '$NomeTarefa'"
