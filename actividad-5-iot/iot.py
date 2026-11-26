import argparse
import json
import math
import random
import sqlite3
import subprocess
import time
import uuid
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path

from confluent_kafka import Consumer, Producer

TOPIC = "telemetria.termica.v1"
GROUP = "termico-a5-v1"
DB = "/datos/telemetria.db"
REMOTE = """
import json, time
from pathlib import Path

def ticks():
    values = list(map(int, Path('/proc/stat').read_text().splitlines()[0].split()[1:9]))
    return sum(values), values[3] + values[4]

first_total, first_idle = ticks()
time.sleep(.25)
total, idle = ticks()
zones = [p for p in Path('/sys/class/thermal').glob('thermal_zone*')
         if (p / 'type').read_text().strip() == 'x86_pkg_temp']
temperature = int((zones[0] / 'temp').read_text()) / 1000
print(json.dumps({'temperatura_c': temperature,
                  'cpu_pct': round(100 * (1 - (idle-first_idle)/(total-first_total)), 2),
                  'fecha_hm_utc': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())}))
"""
SCHEMA = """
CREATE TABLE IF NOT EXISTS eventos(
  id TEXT PRIMARY KEY, corrida TEXT, sensor TEXT, origen TEXT,
  fecha_utc TEXT, fecha_hm_utc TEXT, procesado_utc TEXT,
  temperatura_c REAL, cpu_pct REAL, alerta INTEGER, latencia_ms REAL);
CREATE INDEX IF NOT EXISTS eventos_corrida ON eventos(corrida);
CREATE TABLE IF NOT EXISTS entregas(
  orden INTEGER PRIMARY KEY, id TEXT, corrida TEXT, particion INTEGER, offset INTEGER,
  procesa_utc TEXT, estado TEXT, error TEXT);
CREATE INDEX IF NOT EXISTS entregas_corrida ON entregas(corrida);
"""


def utc():
    return datetime.now(timezone.utc).isoformat()


def log(out, data):
    out.write(json.dumps(data, ensure_ascii=False) + "\n")
    out.flush()


def sample(target):
    result = subprocess.run(
        ["ssh", "-T", "-o", "BatchMode=yes", "-o", "ConnectTimeout=4",
         "-o", "StrictHostKeyChecking=yes", "-o", "ForwardAgent=no", target, "python3 -"],
        input=REMOTE.encode(), capture_output=True, check=True, timeout=5)
    return json.loads(result.stdout)


def sample_pc():
    import ctypes
    from ctypes import wintypes

    get_system_times = ctypes.WinDLL("kernel32", use_last_error=True).GetSystemTimes
    get_system_times.argtypes = [ctypes.POINTER(wintypes.FILETIME)] * 3
    get_system_times.restype = wintypes.BOOL

    def ticks():
        values = [wintypes.FILETIME() for _ in range(3)]
        if not get_system_times(*(ctypes.byref(value) for value in values)):
            raise ctypes.WinError(ctypes.get_last_error())
        return [value.dwHighDateTime << 32 | value.dwLowDateTime for value in values]

    start = ticks()
    result = subprocess.run(
        ["nvidia-smi", "-i", "0", "--query-gpu=temperature.gpu", "--format=csv,noheader,nounits"],
        capture_output=True, text=True, check=True, timeout=4)
    time.sleep(.25)
    finish = ticks()
    idle, kernel, user = [b-a for a,b in zip(start, finish)]
    return {"temperatura_c": float(result.stdout.strip()),
            "cpu_pct": round(100 * (1 - idle / (kernel + user)), 2)}


def event(run, sensor, index, origin, values):
    return {"id": f"{run}:{sensor}:{index}", "corrida": run, "sensor": sensor,
            "origen": origin, "fecha_utc": utc(), **values}


def valid(data):
    for field in ("id", "corrida", "sensor", "origen", "fecha_utc"):
        if not isinstance(data.get(field), str) or not data[field] or len(data[field]) > 160:
            raise ValueError(f"Campo inválido: {field}")
    if data["origen"] not in {"hm_ssh", "pc_gpu", "simulado"}:
        raise ValueError("Origen desconocido")
    timestamp = datetime.fromisoformat(data["fecha_utc"])
    if timestamp.utcoffset() != timezone.utc.utcoffset(None):
        raise ValueError("Fecha debe estar en UTC")
    for field, low, high in (("temperatura_c", -30, 130), ("cpu_pct", 0, 100)):
        value = data.get(field)
        if type(value) not in (int, float) or not math.isfinite(value) or not low <= value <= high:
            raise ValueError(f"Medición fuera del rango de {field}")
    return timestamp


def produce(args):
    rng = random.Random(args.semilla)
    client = Producer({"bootstrap.servers": args.broker, "enable.idempotence": True,
                       "message.timeout.ms": 10000})
    args.salida.parent.mkdir(parents=True, exist_ok=True)
    with args.salida.open("w", encoding="utf-8") as out:
        def send(data):
            if args.accion != "diagnostico":
                valid(data)
            log(out, {"estado": "intento", "utc": utc(), **data})

            def delivery(error, message):
                log(out, {"estado": "error" if error else "confirmado", "utc": utc(),
                          "id": data["id"], "particion": message.partition(),
                          "offset": message.offset(), "error": str(error) if error else None})

            try:
                client.produce(TOPIC, key=data["sensor"], value=json.dumps(data), on_delivery=delivery)
                client.poll(0)
            except (BufferError, RuntimeError) as exc:
                log(out, {"estado": "error", "utc": utc(), "id": data["id"], "error": str(exc)})

        if args.accion == "diagnostico":
            normal = event(args.corrida, "sim-1", 0, "simulado", {"temperatura_c": 61, "cpu_pct": 30})
            send(normal)
            send(event(args.corrida, "sim-2", 1, "simulado", {"temperatura_c": 85, "cpu_pct": 72}))
            send(event(args.corrida, "sim-3", 2, "simulado", {"temperatura_c": 999, "cpu_pct": 20}))
            send(normal)
        else:
            start = time.monotonic()
            sources = []
            if args.accion in {"hm", "real"}:
                sources.append(("hm-paquete", "hm_ssh", lambda: sample(args.ssh)))
            if args.accion in {"pc", "real"}:
                sources.append(("pc-gpu", "pc_gpu", sample_pc))
            step = 5 if sources else 1 / args.tasa
            index = 0
            while not args.duracion or index * step < args.duracion:
                time.sleep(max(0, start + index * step - time.monotonic()))
                if sources:
                    for sensor, origin, read in sources:
                        try:
                            send(event(args.corrida, sensor, index, origin, read()))
                        except (OSError, subprocess.SubprocessError, ValueError, ZeroDivisionError) as exc:
                            log(out, {"estado": "sensor_error", "sensor": sensor, "origen": origin,
                                      "utc": utc(), "error": type(exc).__name__})
                else:
                    sensor = f"sim-{index % args.sensores + 1}"
                    values = {"temperatura_c": 91 if index % 53 == 52 else round(rng.uniform(45, 75), 2),
                              "cpu_pct": round(rng.uniform(15, 70), 2)}
                    send(event(args.corrida, sensor, index, "simulado", values))
                index += 1
            if args.duracion:
                time.sleep(max(0, start + args.duracion - time.monotonic()))
        if client.flush(12):
            raise RuntimeError("El productor terminó con mensajes sin confirmación")


def consume(args):
    client = Consumer({"bootstrap.servers": args.broker, "group.id": GROUP,
                       "auto.offset.reset": "earliest", "enable.auto.commit": False})
    client.subscribe([TOPIC])
    with closing(sqlite3.connect(DB, timeout=10)) as db:
        db.execute("PRAGMA journal_mode=WAL")
        db.executescript(SCHEMA)
        try:
            while True:
                message = client.poll(1)
                if message is None:
                    continue
                if message.error():
                    raise RuntimeError(message.error())
                now = datetime.now(timezone.utc)
                data = {}
                error = None
                with db:
                    try:
                        data = json.loads(message.value())
                        if not isinstance(data, dict):
                            data = {}
                            raise ValueError("El JSON debe ser un objeto")
                        timestamp = valid(data)
                    except (ValueError, TypeError) as exc:
                        status = "rechazado"
                        error = str(exc)
                    else:
                        cursor = db.execute("INSERT OR IGNORE INTO eventos VALUES (?,?,?,?,?,?,?,?,?,?,?)", (
                            data["id"], data["corrida"], data["sensor"], data["origen"], data["fecha_utc"],
                            data.get("fecha_hm_utc"), now.isoformat(), data["temperatura_c"], data["cpu_pct"],
                            int(data["temperatura_c"] >= 85), (now - timestamp).total_seconds() * 1000))
                        status = "procesado" if cursor.rowcount else "duplicado"
                    db.execute("INSERT INTO entregas(id,corrida,particion,offset,procesa_utc,estado,error) VALUES (?,?,?,?,?,?,?)",
                               (str(data.get("id", "")), str(data.get("corrida", "")), message.partition(),
                                message.offset(), now.isoformat(), status, error))
                client.commit(message=message, asynchronous=False)
        finally:
            client.close()


def export(args):
    with closing(sqlite3.connect(DB)) as db:
        db.row_factory = sqlite3.Row
        print(json.dumps({table: [dict(row) for row in db.execute(
            f"SELECT * FROM {table} WHERE corrida = ?", (args.corrida,))]
            for table in ("eventos", "entregas")}, ensure_ascii=False))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("accion", choices=("hm", "pc", "real", "simular", "diagnostico", "consumir", "exportar"))
    ap.add_argument("--broker", default="kafka:9092")
    ap.add_argument("--corrida", default=str(uuid.uuid4())[:12])
    ap.add_argument("--ssh", default="fp@hm")
    ap.add_argument("--duracion", type=int, default=60)
    ap.add_argument("--tasa", type=float, default=5)
    ap.add_argument("--sensores", type=int, default=3)
    ap.add_argument("--semilla", type=int, default=42)
    ap.add_argument("--salida", type=Path, default=Path("/evidencias/eventos.jsonl"))
    args = ap.parse_args()
    if args.tasa <= 0 or args.sensores < 1 or args.duracion < 0:
        ap.error("Tasa y sensores positivos. Duración cero habilita ejecución continua.")
    {"consumir": consume, "exportar": export}.get(args.accion, produce)(args)


if __name__ == "__main__":
    main()
