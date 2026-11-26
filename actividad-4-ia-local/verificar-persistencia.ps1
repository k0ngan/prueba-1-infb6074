param([switch]$Unificado)

$ErrorActionPreference = 'Stop'
Set-Location $PSScriptRoot
$composeFlags = @()
if ($Unificado) {
    $composeFlags = @('-f', (Join-Path $PSScriptRoot '../compose.yaml'))
}
$OutputEncoding = [Console]::OutputEncoding = [Text.UTF8Encoding]::new($false)

function Obtener-Estado {
    $ollama = docker compose @composeFlags ps -q ollama
    $web = docker compose @composeFlags ps -q open-webui
    $manifiesto = '/root/.ollama/models/manifests/registry.ollama.ai/sachasayan/interimlabs-huihui-qwen3.5-4b-abliterated/q4_k_m'
    $hash = docker compose @composeFlags exec -T ollama sha256sum $manifiesto
    if ($LASTEXITCODE -ne 0) { throw 'No se encontró el manifiesto del modelo' }
    $modelo = docker inspect $ollama --format '{{json .Mounts}}' | ConvertFrom-Json
    $datos = docker inspect $web --format '{{json .Mounts}}' | ConvertFrom-Json
    $volumenModelo = $modelo | Where-Object { $_.Destination -eq '/root/.ollama' -and $_.Type -eq 'volume' }
    $volumenDatos = $datos | Where-Object { $_.Destination -eq '/app/backend/data' -and $_.Type -eq 'volume' }
    if (-not $volumenModelo.Name -or -not $volumenDatos.Name) { throw 'Faltan volúmenes Docker con nombre' }
    @{
        ollama = $ollama
        webui = $web
        sha256_manifiesto_local = ($hash -split '\s+')[0]
        volumen_modelos = $volumenModelo.Name
        volumen_webui = $volumenDatos.Name
        modelo = (docker compose @composeFlags exec -T ollama ollama list | Select-Object -Skip 1)
    }
}

$antes = Obtener-Estado
docker compose @composeFlags up -d --force-recreate --wait --wait-timeout 240 ollama open-webui
if ($LASTEXITCODE -ne 0) { throw 'No se pudieron recrear los servicios' }
$despues = Obtener-Estado
if ($antes.ollama -eq $despues.ollama -or $antes.webui -eq $despues.webui -or
    $antes.sha256_manifiesto_local -ne $despues.sha256_manifiesto_local -or
    $antes.volumen_modelos -ne $despues.volumen_modelos -or $antes.volumen_webui -ne $despues.volumen_webui) {
    throw 'El estado de persistencia no coincide'
}
$consulta = docker compose @composeFlags run --rm --no-deps -T cliente consulta --timeout 240
if ($LASTEXITCODE -ne 0) { throw 'El modelo no respondió tras la recreación' }
@{ antes=$antes; despues=$despues; consulta=($consulta | ConvertFrom-Json) } |
    ConvertTo-Json -Depth 5 | Set-Content -LiteralPath 'evidencias/persistencia.json' -Encoding utf8
