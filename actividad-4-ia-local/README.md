# Actividad 4 de INFB6074 · IA local como servicio

El laboratorio ejecuta Huihui Qwen3.5 4B abliterated Q4_K_M con Ollama 0.40.18 y NVIDIA. Los pesos quedan en el volumen Docker `modelos` y la cuenta y los chats en `webui`. El modelo ocupa 2.707.514.688 bytes en su GGUF y usa licencia Apache 2.0.

## Arranque en Windows con Docker Desktop

1. Copia `.env.example` a `.env` si aún no existe. Define una contraseña para el administrador local y un `WEBUI_SECRET_KEY` aleatorio. El cliente obtiene la clave API mediante la cuenta local si `WEBUI_API_KEY` está vacía.
2. Ejecuta `docker compose up -d --wait --wait-timeout 240`.
3. Ejecuta `docker compose exec ollama ollama pull sachasayan/interimlabs-huihui-qwen3.5-4b-abliterated:q4_k_m`.
4. Ejecuta `docker compose --progress plain build cliente`.
5. Abre http://127.0.0.1:3000, entra con la cuenta de `.env` y selecciona el modelo local.

## Verificación

- Autenticación: `docker compose run --rm -T cliente autenticacion`.
- Consulta directa: `docker compose run --rm -T cliente consulta --url-base http://ollama:11434/v1`.
- Consulta protegida: `docker compose run --rm -T cliente consulta --prompt "Explica qué hace un volumen Docker"`. El cliente admite `--modelo`, `--credencial-env`, `--sin-clave` y `--timeout` en segundos.
- Medición desde PowerShell: `powershell -ExecutionPolicy Bypass -File .\medir.ps1`. Se hace un calentamiento y luego nueve solicitudes secuenciales con temperatura 0, semilla 42, contexto de 8.192, máximo de 128 tokens y razonamiento desactivado. La velocidad de extremo a extremo divide los tokens de salida por la latencia HTTP completa. Las muestras de recursos tienen su propio intervalo UTC.
- Persistencia: `docker compose up -d --force-recreate --wait --wait-timeout 240`. Comprueba que `docker compose exec ollama ollama list` conserva el identificador y que el historial sigue en la interfaz.
- El cliente calcula los tiempos con un reloj monotónico. Los porcentajes de CPU y la memoria de los contenedores provienen de Docker. La VRAM de `nvidia-smi` corresponde a toda la GPU, incluidos los procesos ajenos al laboratorio.

## Arquitectura

```mermaid
flowchart LR
  B[Navegador] -->|127.0.0.1:3000| W[Open WebUI :8080]
  C[Cliente Python] -->|Bearer /api/v1| W
  C -->|/v1 interno| O[Ollama :11434]
  W -->|Red privada de Compose| O
  W --> D[(Volumen webui)]
  O --> M[(Volumen modelos)]
  O --> G[RTX 3070]
```

La descarga inicial requiere Internet. La inferencia usa los pesos locales y la red del proyecto. El registro publica el digest del manifiesto `227beb2311269622d35c9f79f70e9bf83e62aa6724ab953c2e4cedeeb8c44357` y el de los pesos `423f10b6ec2d99c3378143d7cd3b80eb4887b3ed92103103ac59173b404f4f7c`.

- [Ficha y procedencia del modelo](https://ollama.com/sachasayan/interimlabs-huihui-qwen3.5-4b-abliterated:q4_k_m)
- [Ollama en Docker](https://docs.ollama.com/docker)
- [API de Open WebUI](https://docs.openwebui.com/reference/api-endpoints/)

## Resultados entregados

Los CSV, muestras de recursos, capturas, gráfico y pruebas HTTP están en [evidencias](evidencias/). Para regenerar el gráfico y el informe con las evidencias actuales, instala ReportLab y Matplotlib en el Python del anfitrión y ejecuta `python informe.py`. Para repetir la comprobación del modelo y los volúmenes, ejecuta `powershell -ExecutionPolicy Bypass -File .\verificar-persistencia.ps1` y vuelve a abrir los chats desde la interfaz.
