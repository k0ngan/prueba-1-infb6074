import argparse
import csv
import json
import os
import random
import tempfile
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import boto3
from botocore.config import Config
from botocore.exceptions import ClientError, EndpointConnectionError

BUCKET = "telemetria"
FIELDS = ("id", "sensor", "zona", "fecha_utc", "temperatura_c", "cpu_pct")


def rows(size, seed):
    rng = random.Random(seed)
    start = datetime(2026, 11, 1, tzinfo=timezone.utc)
    previous = None
    for index in range(size):
        if index and index % 97 == 0:
            yield previous
            continue
        sensor = index % 500
        timestamp = start + timedelta(seconds=5 * (index // 500))
        previous = (f"e{index}", f"s{sensor:03}", f"zona-{sensor % 5}", timestamp.isoformat(),
                    "" if index % 101 == 0 else 999 if index % 107 == 0 else
                    91 if rng.random() < 0.03 else round(rng.uniform(45, 75), 2),
                    round(rng.uniform(15, 70), 2))
        yield previous


def fixture():
    stamp = "2026-11-01T00:00:00+00:00"
    a = ("a", "s0", "norte", stamp, 60, 22)
    return [a, a, ("b", "s0", "norte", stamp, 90, 33),
            ("c", "s1", "sur", stamp, 67, 44), ("d", "s1", "sur", stamp, "", 35),
            ("e", "s0", "norte", stamp, 999, 22)]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--filas", nargs="+", type=int, default=[10000, 100000, 1000000])
    parser.add_argument("--semilla", type=int, default=42)
    args = parser.parse_args()
    if any(n <= 0 for n in args.filas):
        parser.error("Cada volumen debe ser positivo")
    s3 = boto3.client("s3", endpoint_url="http://minio:9000",
                      aws_access_key_id=os.environ["MINIO_ROOT_USER"],
                      aws_secret_access_key=os.environ["MINIO_ROOT_PASSWORD"],
                      region_name="us-east-1", config=Config(connect_timeout=2, read_timeout=10,
                          retries={"max_attempts": 1}, s3={"addressing_style": "path"}))
    for attempt in range(20):
        try:
            s3.head_bucket(Bucket=BUCKET)
            break
        except EndpointConnectionError:
            if attempt == 19:
                raise
            time.sleep(2)
        except ClientError as error:
            if error.response["ResponseMetadata"]["HTTPStatusCode"] != 404:
                raise
            s3.create_bucket(Bucket=BUCKET)
            break
    items = []
    for key, records in [("muestra.csv", fixture()), *[(f"lote-{n}.csv", rows(n, args.semilla)) for n in args.filas]]:
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / key
            with path.open("w", encoding="utf-8", newline="") as file:
                writer = csv.writer(file)
                writer.writerow(FIELDS)
                count = 0
                for row in records:
                    writer.writerow(row)
                    count += 1
            s3.upload_file(str(path), BUCKET, key)
            remote = s3.head_object(Bucket=BUCKET, Key=key)
            assert remote["ContentLength"] == path.stat().st_size
            items.append({"objeto": key, "filas": count, "bytes": remote["ContentLength"],
                          "etag": remote["ETag"], "semilla": args.semilla})
    Path("/evidencias/objetos.json").write_text(json.dumps(items, indent=2), encoding="utf-8")
    print(json.dumps(items))


if __name__ == "__main__":
    main()
