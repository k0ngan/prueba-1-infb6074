param([switch]$Unificado)

$ErrorActionPreference = 'Stop'
Set-Location $PSScriptRoot
$composeFlags = @()
if ($Unificado) {
    $composeFlags = @('-f', (Join-Path $PSScriptRoot '../compose.yaml'))
}
[IO.File]::WriteAllText((Join-Path $PSScriptRoot 'evidencias/recursos.jsonl'), '')
$targets = @(docker compose @composeFlags ps -q ollama open-webui)
if ($LASTEXITCODE -ne 0 -or $targets.Count -ne 2) { throw 'Ollama y Open WebUI deben estar activos' }
$job = Start-Job -ArgumentList $PSScriptRoot, ($targets -join ',') -ScriptBlock {
    param($Root, $ContainerIds)
    $targets = $ContainerIds -split ','
    Set-Location $Root
    $path = Join-Path $Root 'evidencias/recursos.jsonl'
    while ($true) {
        $start = [datetime]::UtcNow.ToString('o')
        $containers = @(docker stats --no-stream --format '{{json .}}' @targets | ForEach-Object { $_ | ConvertFrom-Json })
        $vram = nvidia-smi --query-gpu=memory.used --format=csv,noheader,nounits
        [pscustomobject]@{ inicio_utc=$start; fin_utc=[datetime]::UtcNow.ToString('o'); contenedores=$containers; vram_mib=$vram } |
            ConvertTo-Json -Depth 5 -Compress | Add-Content -LiteralPath $path -Encoding UTF8
        Start-Sleep -Milliseconds 250
    }
}
try {
    for ($i = 0; $i -lt 20 -and (Get-Item 'evidencias/recursos.jsonl').Length -eq 0; $i++) {
        Start-Sleep -Milliseconds 500
    }
    if ((Get-Item 'evidencias/recursos.jsonl').Length -eq 0) { throw 'El muestreador de recursos no se inició' }
    docker compose @composeFlags run --rm --no-deps -T cliente medir
    if ($LASTEXITCODE -ne 0) { throw "La medición falló (código $LASTEXITCODE)" }
    Start-Sleep -Seconds 2
} finally {
    Stop-Job $job
    Remove-Job $job -Force
}
