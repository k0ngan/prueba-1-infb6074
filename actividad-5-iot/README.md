# Actividad 5 · Arquitectura reactiva e IoT

Operación necesita detectar incidentes térmicos y saber cuándo una medición está vencida. El anfitrión HM aporta la temperatura real del paquete de CPU y el porcentaje de CPU ocupado, medido con dos lecturas de /proc/stat. Mi PC aporta la temperatura de la RTX 3070 mediante NVIDIA SMI y uso CPU de Windows mediante GetSystemTimes. Los tres dispositivos simulados generan temperatura (45 a 75 °C en estado normal) y CPU (15 a 70 %), con anomalías deterministas de 91 °C. El umbral de 85 °C es una regla didáctica de alerta. El panel registra alertas y salud del dato.

```mermaid
flowchart LR
  H[HM: x86_pkg_temp y CPU] -->|SSH solo lectura cada 5 s| R[Recolector Python Windows]
  PC[Mi PC Windows: GPU y uso CPU] -->|NVIDIA SMI y GetSystemTimes cada 5 s| R
  S[Simulador Python] -->|JSON con clave de sensor| K[(Kafka KRaft)]
  R -->|ACK y offsets| K
  K -->|Mismo grupo y offsets tras reinicio| C[Consumidor: valida y marca alerta]
  C -->|Transacción antes del commit Kafka| D[(SQLite WAL)]
  D -->|Consulta cada 2 s| P[Streamlit]
  K --> E[Métricas y offsets]
  D --> E
```

## Arranque

1. Ejecuta `docker compose --profile manual build` y `docker compose up -d --wait kafka`.
2. Crea el topic con `docker compose exec -T kafka /opt/kafka/bin/kafka-topics.sh --bootstrap-server kafka:9092 --create --if-not-exists --topic telemetria.termica.v1 --partitions 3 --replication-factor 1`.
3. Ejecuta `docker compose up -d consumidor panel` y abre http://127.0.0.1:8501.
4. Con Python 3.12 en Windows crea un entorno virtual, instala `confluent-kafka==2.13.2` y ejecuta en ese entorno `python iot.py real --broker 127.0.0.1:19092 --ssh fp@hm --duracion 0 --salida evidencias/pc-hm-en-vivo.jsonl`. Ctrl+C detiene el recolector. SSH necesita autenticación local y la identidad del servidor validada previamente.
5. Ejecuta `py -3.12 experimentar.py` con el recolector detenido para repetir la comparación de las tasas con carga controlada. Lanza el diagnóstico, cuatro corridas de 60 s, una de recuperación y toma muestras de recursos. Ejecuta `docker compose stop` para detener los servicios conservando los datos.

## Contrato y métricas

Cada JSON incluye `id`, `corrida`, `sensor`, `origen`, `fecha_utc`, `temperatura_c` y `cpu_pct`. En HM incluye `fecha_hm_utc`. La fecha UTC principal se asigna al recibir la lectura por SSH. Se valida formato, origen y rangos. Cada lectura real se marca vencida pasados 15 s. Si falla un sensor se registra el error por origen y se espera hasta el siguiente intervalo de muestreo.

El broker Apache Kafka 4.2.0 tiene listeners interno `kafka:9092`, del host `127.0.0.1:19092` y del controlador `kafka:9093`. Retiene eventos siete días y usa un volumen propio. Su único broker tiene replicación 1. El grupo `termico-a5-v1` persiste SQLite antes de confirmar cada offset. Un reenvío tras una interrupción se registra en entregas, y el ID único evita repetir la alerta y el dato visibles. Los JSON inválidos se registran con motivo; su offset se confirma tras guardar el rechazo.

La latencia de las corridas controladas mide desde adquisición simulada a procesamiento. El p95 usa rango más próximo. La tasa efectiva usa confirmaciones del productor durante la generación y el rendimiento usa únicos procesados durante generación y drenaje. Cobertura compara conjuntos de IDs. El atraso por IDs durante la interrupción y el lag Kafka por partición son mediciones distintas. El consumidor se detiene tras 20 s de producción, permanece parado durante 25 s y vuelve con el mismo grupo. El plazo de drenaje es de 90 s tras el fin de generación. El tiempo de recuperación se mide para los IDs que ya estaban confirmados y pendientes al ordenar el reinicio. Las muestras Docker son observaciones de la ventana experimental.

- [Docker Kafka](https://kafka.apache.org/42/getting-started/docker/)
- [Cliente Python](https://docs.confluent.io/kafka-clients/python/current/overview.html)
- [Refresco periódico](https://docs.streamlit.io/develop/api-reference/execution-flow/st.fragment)


Las corridas iniciales que coincidieron con la construcción de imágenes quedan en evidencias/piloto. El comando py -3.12 experimentar.py --casos t05-r1 t20-r1 vuelve a medir esas dos corridas y conserva las demás.
