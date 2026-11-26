import argparse
import csv
import json
import os
import time
from datetime import datetime, timezone
from pathlib import Path

import httpx

DIRECT = "http://ollama:11434/v1"
PROTECTED = "http://open-webui:8080/api/v1"
PROMPTS = {
    "explicacion": "Explica en dos frases qué aísla un contenedor Docker.",
    "resumen": "Resume en dos frases cómo un volumen Docker conserva archivos al recrear un contenedor.",
    "json": 'Devuelve solo un objeto JSON con las claves "servicio" y "puerto" para un servicio Ollama en el puerto 11434.',
}
EVIDENCE = Path("/evidencias")


def bearer(key):
    return {"Authorization": f"Bearer {key}"} if key else {}


def api_key(client):
    if key := os.getenv("WEBUI_API_KEY"):
        return key
    auth = f"{PROTECTED}/auths"
    result = client.post(f"{auth}/signin", json={
        "email": os.environ["WEBUI_ADMIN_EMAIL"],
        "password": os.environ["WEBUI_ADMIN_PASSWORD"],
    })
    result.raise_for_status()
    headers = bearer(result.json()["token"])
    result = client.get(f"{auth}/api_key", headers=headers)
    if result.status_code == 404 or (result.is_success and not result.json().get("api_key")):
        result = client.post(f"{auth}/api_key", headers=headers)
    result.raise_for_status()
    client.cookies.clear()
    return result.json()["api_key"]


def complete(client, base, key, model, prompt):
    payload = {
        "model": model, "messages": [{"role": "user", "content": prompt}],
        "stream": False, "temperature": 0, "max_tokens": 128, "seed": 42,
    }
    if base == PROTECTED:
        payload["options"] = {"think": False, "num_ctx": 8192}
    elif base == DIRECT:
        payload["reasoning_effort"] = "none"
    start_utc = datetime.now(timezone.utc).isoformat()
    start = time.perf_counter()
    result = client.post(f"{base.rstrip('/')}/chat/completions", headers=bearer(key), json=payload)
    elapsed = time.perf_counter() - start
    row = {"inicio_utc": start_utc, "fin_utc": datetime.now(timezone.utc).isoformat(),
           "modelo": model, "http": result.status_code, "latencia_s": round(elapsed, 6)}
    if result.is_success:
        data = result.json()
        row["modelo_respuesta"] = data["model"]
        if data["model"] != model:
            raise ValueError("El servidor respondió con un identificador de modelo distinto")
        row["respuesta"] = (data["choices"][0]["message"]["content"] or "").strip()
        if not row["respuesta"]:
            raise ValueError("La respuesta del modelo está vacía")
        row["tokens_salida"] = (data.get("usage") or {}).get("completion_tokens")
        row["tokens_por_s"] = round(row["tokens_salida"] / elapsed, 3) if row["tokens_salida"] is not None else None
    return row


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("accion", choices=["consulta", "autenticacion", "medir"])
    parser.add_argument("--url-base", default=PROTECTED)
    parser.add_argument("--modelo", default=os.getenv("MODELO"))
    parser.add_argument("--credencial-env", default="WEBUI_API_KEY")
    parser.add_argument("--sin-clave", action="store_true")
    parser.add_argument("--prompt", default=PROMPTS["explicacion"])
    parser.add_argument("--timeout", type=float, default=120)
    args = parser.parse_args()
    with httpx.Client(timeout=args.timeout, trust_env=False) as client:
        if args.accion == "consulta":
            key = None if args.sin_clave else os.getenv(args.credencial_env)
            if not args.sin_clave and not key and args.url_base == PROTECTED:
                key = api_key(client)
            if not args.sin_clave and not key and args.url_base == DIRECT:
                key = "clave-ficticia"
            row = complete(client, args.url_base, key, args.modelo, args.prompt)
            print(json.dumps(row, ensure_ascii=False))
            return 0 if row["http"] == 200 else 1
        key = api_key(client)
        if args.accion == "autenticacion":
            cases = [
                ("ollama_clave_ficticia", DIRECT, "clave-ficticia", {200}),
                ("webui_clave_valida", PROTECTED, key, {200}),
                ("webui_sin_clave", PROTECTED, None, {401, 403}),
                ("webui_clave_invalida", PROTECTED, "sk-invalida", {401, 403}),
            ]
            rows = []
            for case, base, credential, expected in cases:
                row = complete(client, base, credential, args.modelo, args.prompt)
                rows.append(dict(caso=case, ruta=base, coincide=row["http"] in expected, **row))
            output = json.dumps(rows, ensure_ascii=False, indent=2)
            (EVIDENCE / "autenticacion.json").write_text(output, encoding="utf-8")
            print(output)
            return 0 if all(row["coincide"] for row in rows) else 1
        warmup = complete(client, PROTECTED, key, args.modelo, PROMPTS["explicacion"])
        if warmup["http"] != 200:
            raise ValueError(f"Calentamiento fallido (HTTP {warmup['http']})")
        (EVIDENCE / "calentamiento.json").write_text(json.dumps(warmup, ensure_ascii=False, indent=2), encoding="utf-8")
        with (EVIDENCE / "mediciones.csv").open("w", newline="", encoding="utf-8") as handle:
            writer = None
            for run in range(1, 4):
                for name, prompt in PROMPTS.items():
                    row = dict(prompt_id=name, corrida=run, estado="caliente", prompt=prompt,
                               **complete(client, PROTECTED, key, args.modelo, prompt))
                    if row["http"] != 200 or not row.get("tokens_salida"):
                        raise ValueError(f"Medición incompleta para {name}, corrida {run}: HTTP {row['http']}")
                    if writer is None:
                        writer = csv.DictWriter(handle, fieldnames=row.keys())
                        writer.writeheader()
                    writer.writerow(row)
                    handle.flush()
                    print(f"{name} {run}: {row['latencia_s']:.3f} s", flush=True)
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except httpx.HTTPError as exc:
        raise SystemExit(f"Solicitud fallida ({type(exc).__name__}): {exc}")
    except (ValueError, KeyError) as exc:
        raise SystemExit(f"Respuesta o configuración inválida: {exc}")
