import argparse
import csv
import json
import subprocess
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "evidencias"
CONTAINER = "infb6074-a3-medicion"
COMPOSE = ["docker", "compose"]


def utc():
    return datetime.now(timezone.utc).isoformat()


def compose(*args, **kwargs):
    return subprocess.run([*COMPOSE, *args], cwd=ROOT, check=True,
                          encoding="utf-8", **kwargs)


def sql(query):
    return compose("exec", "-T", "postgres", "psql", "-XAt", "-v", "ON_ERROR_STOP=1",
                   "-U", "termico", "-d", "termico", "-c", query, capture_output=True).stdout


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--unificado", action="store_true")
    if parser.parse_args().unificado:
        COMPOSE.extend(["-f", str(ROOT.parent / "compose.yaml")])
    OUT.mkdir(exist_ok=True)
    with (OUT / "generacion.log").open("w", encoding="utf-8") as file:
        compose("run", "--rm", "--no-deps", "-T", "generar", stdout=file, stderr=file)
    with (OUT / "spark.log").open("w", encoding="utf-8") as file, (OUT / "recursos.jsonl").open("w", encoding="utf-8") as resources:
        proc = subprocess.Popen([*COMPOSE, "run", "--rm", "--no-deps", "-T",
                                "--name", CONTAINER, "spark"], cwd=ROOT, stdout=file, stderr=file)
        while proc.poll() is None:
            start = utc()
            stats = subprocess.run(["docker", "stats", "--no-stream", "--format", "{{json .}}",
                                   CONTAINER], capture_output=True, encoding="utf-8", timeout=15)
            if stats.returncode == 0 and stats.stdout.strip():
                resources.write(json.dumps({"inicio": start, "fin": utc(), "docker": json.loads(stats.stdout)})+"\n")
                resources.flush()
            time.sleep(.8)
        if proc.returncode:
            raise RuntimeError("Falló Spark. Revisar evidencias/spark.log.")
    measurements = [json.loads(line) for line in (OUT / "mediciones.jsonl").read_text().splitlines()]
    fixture = json.loads((OUT / "muestra-y-calentamiento.json").read_text())[0]
    counts = sql("SELECT corrida, sum(registros),sum(alertas) FROM resumen_horario GROUP BY corrida ORDER BY corrida;")
    ranking = sql("SELECT corrida, sum(registros),sum(alertas) FROM ranking_sensores GROUP BY corrida ORDER BY corrida;")
    assert counts == ranking
    result = {parts[0]: list(map(int, parts[1:])) for line in counts.splitlines() if (parts := line.split("|"))}
    assert result[fixture["corrida"]] == [3, 1]
    assert len(measurements) == 9
    for row in measurements:
        assert result[row["corrida"]][0] == row["validas"]
        assert row["validas"]+row["invalidas"]+row["duplicados"] == row["filas"]
    (OUT / "consistencia.txt").write_text("corrida|registros_validos|alertas\n"+counts, encoding="utf-8")
    query = (ROOT / "consultas.sql").read_text(encoding="utf-8").replace(
        "(SELECT max(corrida) FROM resumen_horario WHERE corrida LIKE 'n1000000-r3-%')",
        "'" + next(row["corrida"] for row in measurements if row["filas"] == 1000000 and row["repeticion"] == 3) + "'").replace(
        "(SELECT max(corrida) FROM ranking_sensores WHERE corrida LIKE 'n1000000-r3-%')",
        "'" + next(row["corrida"] for row in measurements if row["filas"] == 1000000 and row["repeticion"] == 3) + "'")
    (OUT / "consultas.txt").write_text(sql(query), encoding="utf-8")
    with (OUT / "mediciones.csv").open("w", encoding="utf-8", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=measurements[0].keys())
        writer.writeheader()
        writer.writerows(measurements)


if __name__ == "__main__":
    main()
