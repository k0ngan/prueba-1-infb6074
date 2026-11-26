param([switch]$Sensores)

$ErrorActionPreference = 'Stop'
Set-Location $PSScriptRoot

function Invoke-Docker {
    & docker @args
    if ($LASTEXITCODE -ne 0) { throw "Docker terminó con código $LASTEXITCODE" }
}

function New-LocalEnv($Path, $Lines) {
    if (!(Test-Path -LiteralPath $Path)) {
        [IO.File]::WriteAllLines((Join-Path $PSScriptRoot $Path), $Lines)
    }
}

New-LocalEnv './actividad-3-big-data/.env' @(
    'MINIO_ROOT_USER=termico',
    ('MINIO_ROOT_PASSWORD=' + [guid]::NewGuid().ToString('N')),
    'POSTGRES_DB=termico',
    'POSTGRES_USER=termico',
    ('POSTGRES_PASSWORD=' + [guid]::NewGuid().ToString('N'))
)
New-LocalEnv './actividad-4-ia-local/.env' @(
    'WEBUI_ADMIN_EMAIL=operador@actividad4.local',
    ('WEBUI_ADMIN_PASSWORD=' + [guid]::NewGuid().ToString('N') + 'Aa9!'),
    ('WEBUI_SECRET_KEY=' + [guid]::NewGuid().ToString('N') + [guid]::NewGuid().ToString('N'))
)

Invoke-Docker compose config --quiet
$volumes = @('infb6074-a3_objetos','infb6074-a3_sql','infb6074-actividad4_modelos',
             'infb6074-actividad4_webui','infb6074-a5_kafka','infb6074-a5_datos')
$current = @(Invoke-Docker volume ls --format '{{.Name}}')
foreach ($volume in $volumes) {
    if ($current -notcontains $volume) { Invoke-Docker volume create $volume | Out-Null }
}
Invoke-Docker compose --profile manual --profile cliente build
$previous = [ordered]@{}
$individual = @('./actividad-3-big-data/compose.yaml','./actividad-4-ia-local/compose.yaml',
                './actividad-5-iot/compose.yaml')
try {
    foreach ($file in $individual) {
        $running = @(Invoke-Docker compose -f $file ps --services --filter status=running)
        if ($running.Count -gt 0) {
            $previous[$file] = $running
            Invoke-Docker compose -f $file stop
        }
    }
    Invoke-Docker compose up -d --wait --wait-timeout 180 kafka
    Invoke-Docker compose exec -T kafka /opt/kafka/bin/kafka-topics.sh --bootstrap-server kafka:9092 --create --if-not-exists --topic telemetria.termica.v1 --partitions 3 --replication-factor 1
    Invoke-Docker compose up -d --wait --wait-timeout 240
    $model = 'sachasayan/interimlabs-huihui-qwen3.5-4b-abliterated:q4_k_m'
    if (!(Invoke-Docker compose exec -T ollama ollama list | Select-String -SimpleMatch $model)) {
        Invoke-Docker compose exec -T ollama ollama pull $model
    }
    Invoke-Docker compose ps
} catch {
    if ($previous.Count -gt 0) {
        & docker compose stop
        foreach ($entry in $previous.GetEnumerator()) {
            $services = $entry.Value
            & docker compose -f $entry.Key start @services
        }
    }
    throw
}

if ($Sensores) {
    Push-Location ./actividad-5-iot
    try {
        if (!(Test-Path -LiteralPath '.venv/Scripts/python.exe')) {
            & py -3.12 -m venv .venv
            if ($LASTEXITCODE -ne 0) { throw 'No se pudo preparar Python 3.12' }
        }
        & ./.venv/Scripts/python.exe -m pip show confluent-kafka | Out-Null
        if ($LASTEXITCODE -ne 0) {
            & ./.venv/Scripts/python.exe -m pip install confluent-kafka==2.13.2
            if ($LASTEXITCODE -ne 0) { throw 'No se pudo instalar el cliente Kafka' }
        }
        & ./.venv/Scripts/python.exe iot.py real --broker 127.0.0.1:19092 --duracion 0 --salida .venv/pc-hm-en-vivo.jsonl
        if ($LASTEXITCODE -ne 0) { throw 'Terminó el recolector de temperaturas' }
    } finally {
        Pop-Location
    }
}