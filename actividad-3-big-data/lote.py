import argparse
import json
import os
import random
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path

from pyspark.sql import SparkSession, functions as f

SUFFIX = str(uuid.uuid4())[:8]
SCHEMA = "id string, sensor string, zona string, fecha_utc timestamp, temperatura_c double, cpu_pct double"


def utc():
    return datetime.now(timezone.utc).isoformat()


def process(spark, source, run, repeat):
    started = utc()
    begin = time.perf_counter()
    raw = spark.read.schema(SCHEMA).option("header", True).csv(f"s3a://telemetria/{source}").persist()
    total = raw.count()
    read_time = time.perf_counter()
    valid = raw.where((f.col("id").isNotNull()) & (f.col("sensor").isNotNull()) &
                      (f.col("zona").isNotNull()) & (f.col("fecha_utc").isNotNull()) &
                      f.col("temperatura_c").between(-30, 130) & f.col("cpu_pct").between(0, 100)).persist()
    valid_count = valid.count()
    clean = valid.dropDuplicates(["id"]).withColumn("alerta", (f.col("temperatura_c") >= 85).cast("int")).persist()
    kept = clean.count()
    clean_time = time.perf_counter()
    hourly = clean.withColumn("hora_utc", f.date_trunc("hour", "fecha_utc")).groupBy("zona", "hora_utc").agg(
        f.count("*").alias("registros"), f.avg("temperatura_c").alias("temp_media"),
        f.max("temperatura_c").alias("temp_maxima"), f.sum("alerta").alias("alertas"))
    ranking = clean.groupBy("sensor", "zona").agg(f.count("*").alias("registros"),
        f.sum("alerta").alias("alertas"), f.max("temperatura_c").alias("temp_maxima"))
    options = {"url": "jdbc:postgresql://postgres:5432/termico", "user": os.environ["POSTGRES_USER"],
               "password": os.environ["POSTGRES_PASSWORD"], "driver": "org.postgresql.Driver"}
    for table, frame in (("resumen_horario", hourly), ("ranking_sensores", ranking)):
        frame.withColumn("corrida", f.lit(run)).coalesce(1).write.format("jdbc").options(
            **options, dbtable=table).mode("append").save()
    end = time.perf_counter()
    for frame in (clean, valid, raw):
        frame.unpersist()
    return {"corrida": run, "objeto": source, "repeticion": repeat, "filas": total,
            "validas": kept, "invalidas": total-valid_count, "duplicados": valid_count-kept,
            "inicio_utc": started, "fin_utc": utc(), "lectura_s": read_time-begin,
            "limpieza_s": clean_time-read_time, "agregacion_escritura_s": end-clean_time,
            "total_s": end-begin, "filas_s": total/(end-begin)}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--filas", nargs="+", type=int, default=[10000, 100000, 1000000])
    parser.add_argument("--repeticiones", type=int, default=3)
    args = parser.parse_args()
    spark = (SparkSession.builder.appName("INFB6074 telemetría histórica")
             .config("spark.ui.enabled", "false").config("spark.sql.session.timeZone", "UTC")
             .config("spark.sql.shuffle.partitions", "4").getOrCreate())
    spark.sparkContext.setLogLevel("WARN")
    conf = spark.sparkContext._jsc.hadoopConfiguration()
    for key, value in {"endpoint": "http://minio:9000", "path.style.access": "true",
                       "connection.ssl.enabled": "false", "access.key": os.environ["MINIO_ROOT_USER"],
                       "secret.key": os.environ["MINIO_ROOT_PASSWORD"],
                       "aws.credentials.provider": "org.apache.hadoop.fs.s3a.SimpleAWSCredentialsProvider"}.items():
        conf.set("fs.s3a." + key, value)
    try:
        output = Path("/evidencias")
        fixture = process(spark, "muestra.csv", f"muestra-{SUFFIX}", 0)
        assert (fixture["filas"], fixture["validas"], fixture["invalidas"], fixture["duplicados"]) == (6, 3, 2, 1)
        print("CORRIDA", json.dumps(fixture), flush=True)
        warmup = process(spark, f"lote-{args.filas[0]}.csv", f"calentamiento-{SUFFIX}", 0)
        (output / "muestra-y-calentamiento.json").write_text(json.dumps([fixture, warmup], indent=2), encoding="utf-8")
        with (output / "mediciones.jsonl").open("w", encoding="utf-8") as out:
            for repeat in range(1, args.repeticiones + 1):
                volumes = list(args.filas)
                random.Random(repeat).shuffle(volumes)
                for size in volumes:
                    data = process(spark, f"lote-{size}.csv", f"n{size}-r{repeat}-{SUFFIX}", repeat)
                    print("CORRIDA", json.dumps(data), flush=True)
                    out.write(json.dumps(data) + "\n")
                    out.flush()
    finally:
        spark.stop()


if __name__ == "__main__":
    main()
