import argparse
import csv
import json
import math
import subprocess
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from statistics import median
from uuid import uuid4

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "evidencias"
PREFIX = ["docker", "compose"]
TOPIC = "telemetria.termica.v1"


def utc():
    return datetime.now(timezone.utc).isoformat()


def compose(*args):
    return subprocess.run(PREFIX + list(args), cwd=ROOT, capture_output=True,
                          encoding="utf-8", errors="replace", check=True).stdout


def export(run):
    return json.loads(compose("exec", "-T", "consumidor", "python", "iot.py", "exportar", "--corrida", run))


def logs(path):
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def sample_resources(stop, path, containers):
    with path.open("w", encoding="utf-8") as out:
        while not stop.is_set():
            start = utc()
            result = subprocess.run(["docker", "stats", "--no-stream", "--format", "{{json .}}",
                *containers],
                capture_output=True, encoding="utf-8", timeout=12)
            out.write(json.dumps({"inicio": start, "fin": utc(),
                                  "docker": [json.loads(line) for line in result.stdout.splitlines()],
                                  "error": result.stderr.strip()}) + "\n")
            out.flush()
            stop.wait(1)


def duration(a, b):
    return (datetime.fromisoformat(b) - datetime.fromisoformat(a)).total_seconds()


def run_case(label, rate, seconds, failure=False, diagnostic=False):
    run = f"{label}-{uuid4().hex[:8]}"
    path = OUT / f"{label}-productor.jsonl"
    path.unlink(missing_ok=True)
    with (OUT / f"{label}-ejecucion.log").open("w", encoding="utf-8") as out:
        proc = subprocess.Popen(PREFIX + ["run", "--rm", "--no-deps", "-T", "productor",
            "diagnostico" if diagnostic else "simular", "--tasa", str(rate), "--duracion", str(seconds),
            "--corrida", run, "--salida", f"/evidencias/{path.name}"], cwd=ROOT, stdout=out, stderr=out)
        phases = {}
        try:
            if failure:
                deadline = time.monotonic() + 25
                while not path.exists() or path.stat().st_size == 0:
                    if proc.poll() is not None or time.monotonic() > deadline:
                        raise RuntimeError("El productor de la recuperación no inició")
                    time.sleep(.25)
                time.sleep(20)
                assert proc.poll() is None
                phases["antes"] = utc()
                compose("stop", "-t", "3", "consumidor")
                phases["detenido"] = utc()
                wait_until = time.monotonic() + 25
                time.sleep(max(0, wait_until - time.monotonic()))
                phases["reinicio"] = utc()
                compose("start", "consumidor")
                assert proc.poll() is None
            if proc.wait(timeout=seconds+30):
                raise RuntimeError(f"Falló el productor {label}")
        finally:
            if failure:
                compose("start", "consumidor")
    prod = logs(path)
    confirmed = {row["id"] for row in prod if row["estado"] == "confirmado"}
    deadline = time.monotonic() + 90
    while True:
        result = export(run)
        if (diagnostic and len(result["entregas"]) >= 4) or (
            confirmed <= {row["id"] for row in result["eventos"]}) or time.monotonic() >= deadline:
            break
        time.sleep(.5)
    consumed = {row["id"] for row in result["eventos"]}
    deliveries = result["entregas"]
    result.update({"corrida": run, "confirmados": sorted(confirmed), "pendientes": sorted(confirmed-consumed),
                   "no_confirmados": sorted(consumed-confirmed), "fases": phases})
    (OUT / f"{label}-consumidor.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    if diagnostic:
        assert sorted(row["estado"] for row in deliveries) == ["duplicado","procesado","procesado","rechazado"]
        assert sorted((row["temperatura_c"], row["alerta"]) for row in result["eventos"]) == [(61,0),(85,1)]
        return
    latencies = sorted(row["latencia_ms"] for row in result["eventos"] if row["id"] in confirmed)
    assert latencies and min(latencies) >= 0, "Verificar sincronía y cobertura de la corrida"
    acks = [row for row in prod if row["estado"] == "confirmado"]
    attempts = [row for row in prod if row["estado"] == "intento"]
    elapsed = max(seconds, duration(attempts[0]["utc"], acks[-1]["utc"]))
    summary = {"caso":label, "corrida":run, "tasa_objetivo":rate, "duracion_s":seconds, "sensores":3, "particiones":3,
               "intentados":len(attempts), "confirmados":len(confirmed), "procesados_totales":sum(r["estado"] != "rechazado" for r in deliveries),
               "procesados_unicos":len(consumed), "alertas":sum(row["alerta"] for row in result["eventos"]),
               "duplicados":sum(row["estado"] == "duplicado" for row in deliveries),
               "errores":sum(row["estado"] == "error" for row in prod)+sum(row["estado"] == "rechazado" for row in deliveries),
               "pendientes":len(confirmed-consumed), "cobertura_pct":100*len(confirmed & consumed)/len(confirmed),
               "tasa_efectiva":len(confirmed)/elapsed,
               "rendimiento_ev_s":len(consumed)/max(seconds, duration(attempts[0]["utc"], max(row["procesado_utc"] for row in result["eventos"]))),
               "mediana_ms":median(latencies), "p95_ms":latencies[math.ceil(.95*len(latencies))-1],
               "recuperacion_s":None, "pendientes_al_reinicio":None,
               "inicio_utc":attempts[0]["utc"], "fin_utc":max(row["procesado_utc"] for row in result["eventos"])}
    if failure:
        cutoff = phases["reinicio"]
        frozen = {row["id"] for row in acks if row["utc"] < cutoff}
        arrivals = {row["id"]:row["procesado_utc"] for row in result["eventos"]}
        backlog = {i for i in frozen if arrivals.get(i, cutoff) >= cutoff}
        summary["pendientes_al_reinicio"] = len(backlog)
        if backlog and backlog <= arrivals.keys():
            summary["recuperacion_s"] = duration(cutoff, max(arrivals[i] for i in backlog))
    print(json.dumps(summary), flush=True)
    return summary


def main():
    cases = [("t05-r1",5,60), ("t20-r1",20,60), ("t05-r2",5,60),
             ("t20-r2",20,60), ("recuperacion",20,75)]
    parser = argparse.ArgumentParser()
    parser.add_argument("--casos", nargs="+", choices=[item[0] for item in cases])
    parser.add_argument("--unificado", action="store_true")
    args = parser.parse_args()
    if args.unificado:
        PREFIX.extend(["-f", str(ROOT.parent / "compose.yaml")])
    OUT.mkdir(exist_ok=True)
    compose("up", "-d", "--wait", "kafka", "consumidor", "panel")
    (OUT / "topic.txt").write_text(compose("exec","-T","kafka","/opt/kafka/bin/kafka-topics.sh","--bootstrap-server","kafka:9092","--describe","--topic",TOPIC), encoding="utf-8")
    containers = compose("ps", "-q", "kafka", "consumidor", "panel").split()
    summary_path = OUT / "mediciones.csv"
    results = {}
    if args.casos:
        with summary_path.open(encoding="utf-8") as source:
            results = {r["caso"]:r for r in csv.DictReader(source)}
    else:
        run_case("diagnostico", 5, 0, diagnostic=True)
    stop = threading.Event()
    resources_name = "recursos-repeticion.jsonl" if args.casos else "recursos.jsonl"
    sampler = threading.Thread(target=sample_resources, args=(stop, OUT / resources_name, containers), daemon=True)
    sampler.start()
    try:
        for label, rate, seconds in cases:
            if args.casos and label not in args.casos:
                continue
            row = run_case(label, rate, seconds, failure=label=="recuperacion")
            results[label] = row
            temporary = summary_path.with_suffix(".tmp")
            with temporary.open("w", encoding="utf-8", newline="") as out:
                writer = csv.DictWriter(out, fieldnames=row)
                writer.writeheader()
                writer.writerows(results[name] for name, _, _ in cases if name in results)
            temporary.replace(summary_path)
            assert row["pendientes"] == 0 and row["errores"] == 0 and row["cobertura_pct"] == 100
            if label == "recuperacion":
                assert row["pendientes_al_reinicio"] > 0 and 0 <= row["recuperacion_s"] <= 90
    finally:
        stop.set()
        sampler.join()
    (OUT / "offsets-final.txt").write_text(compose("exec","-T","kafka","/opt/kafka/bin/kafka-consumer-groups.sh","--bootstrap-server","kafka:9092","--describe","--group","termico-a5-v1"), encoding="utf-8")


if __name__ == "__main__":
    main()
