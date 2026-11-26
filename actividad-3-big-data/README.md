# Actividad 3 · Infraestructura Big Data

**Caso.** Un centro de cómputo ficticio revisa incidentes térmicos por zona y prioriza equipos para inspección. El laboratorio usa CSV sintéticos reproducibles. La organización proyectada supone 500 equipos que informan cada 5 s, equivalentes a 8.640.000 filas al día. El volumen físico se estima a partir de los bytes por fila observados en el lote mayor.

- Funcionales: conservar objetos originales y consultar resúmenes por hora y rankings por equipo.
- No funcionales: poder regenerar los datos con una semilla fija y separar la lectura original del sistema de consulta.
- Campos: ID, sensor, zona, UTC, temperatura en °C y uso de CPU en porcentaje. Se inyectan duplicados exactos, temperaturas nulas y valores fuera de rango. Se valida por campo antes de deduplicar por ID.

```mermaid
flowchart LR
    G[Generador Python] -->|PUT CSV| M[(MinIO original)]
    M -->|Lectura s3a| S[Spark local: limpieza y agregación]
    S -->|JDBC| P[(PostgreSQL)]
    P -->|SQL| U[Operación y defensa]
```

## Ejecutar

1. Copia `.env.example` a `.env` y define dos contraseñas locales. Los servicios quedan en una red propia de Compose.
2. Ejecuta `docker compose --profile manual build` y `docker compose up -d --wait minio postgres`.
3. Ejecuta `py -3.12 experimentar.py`. El script genera los objetos, procesa la muestra conocida, calienta Spark, toma nueve mediciones y consulta PostgreSQL.
4. Revisa `evidencias/objetos.json`, `consistencia.txt`, `consultas.txt`, `mediciones.csv` y el gráfico.
5. Detén los servicios con `docker compose stop`. Los volúmenes contienen objetos originales y resultados SQL.

MinIO se compila de `RELEASE.2025-10-15T17-29-55Z` (commit `9e49d5e7a648f00e26f2246f4dc28e6b07f8c84a`) porque la distribución comunitaria es fuente. Spark 3.5.8 local usa dos hilos, JVM de 1 GiB, Hadoop S3A 3.3.4, AWS SDK 1.12.262 y JDBC 42.7.9. PostgreSQL 16 se fija por digest. El calentamiento y la muestra quedan separados del cronometraje. El orden por repetición cambia con semilla fija y se libera el caché de DataFrames al terminar cada corrida. La caché del sistema operativo queda bajo condiciones normales de reutilización.

## Defensa

1. Explicar por qué se conservan los datos originales en objetos y se consultan agregados en PostgreSQL.
2. Mostrar un objeto registrado, su lectura mediante `s3a://` y ambas consultas persistidas.
3. Explicar la muestra de 6 filas: 3 válidas distintas, 2 inválidas, 1 duplicada y 1 alerta.
4. Mostrar las nueve mediciones y discutir qué etapa domina. Separar escalamiento vertical de una futura distribución Spark, particionamiento de objetos y consultas materializadas.

- [MinIO comunitario](https://github.com/minio/minio/releases/tag/RELEASE.2025-10-15T17-29-55Z)
- [Spark y servicios de almacenamiento](https://spark.apache.org/docs/3.5.8/cloud-integration.html)
- [Spark JDBC](https://spark.apache.org/docs/3.5.8/sql-data-sources-jdbc.html)
