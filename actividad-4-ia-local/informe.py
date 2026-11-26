import csv
import json
from datetime import datetime
import re
from pathlib import Path
from statistics import mean, stdev

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from reportlab.lib import colors
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import Image, PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

ROOT = Path(__file__).resolve().parent
E = ROOT / "evidencias"
OUTPUT = ROOT.parent / "output" / "pdf" / "INFB6074-Actividad-4-IA-local.pdf"

def read(name):
    return json.loads((E / name).read_text(encoding="utf-8-sig"))

rows = list(csv.DictReader((E / "mediciones.csv").open(encoding="utf-8")))
auth = read("autenticacion.json")
ui = read("interfaz.json")
persist = read("interfaz-persistencia.json")
inventory = read("inventario.json")
samples = [json.loads(line) for line in (E / "recursos.jsonl").read_text(encoding="utf-8-sig").splitlines() if line]
assert len(rows) == 9 and all(r["http"] == "200" for r in rows)
assert len(auth) == 4 and all(r["coincide"] for r in auth)
assert len(ui) == 3 and len(persist["chats"]) == 3
restart = read("persistencia.json")
assert restart["consulta"]["http"] == 200
for volume in ("volumen_modelos", "volumen_webui"):
    assert restart["antes"][volume] and restart["antes"][volume] == restart["despues"][volume]

def utc(stamp):
    return datetime.fromisoformat(re.sub(r"(\.\d{6})\d+", r"\1", stamp).replace("Z", "+00:00"))

start = utc(rows[0]["inicio_utc"])
end = utc(rows[-1]["fin_utc"])
samples = [sample for sample in samples
           if utc(sample["inicio_utc"]) <= end and utc(sample["fin_utc"]) >= start]

groups = {name: [float(row["latencia_s"]) for row in rows if row["prompt_id"] == name]
          for name in ("explicacion", "resumen", "json")}
labels = ["Explicación", "Resumen", "JSON"]
means = [mean(g) for g in groups.values()]
deviations = [stdev(g) for g in groups.values()]
fig, ax = plt.subplots(figsize=(7.1, 3.15), layout="constrained")
ax.bar(labels, means, yerr=deviations, capsize=5, color="#246c86")
for i, values in enumerate(groups.values()):
    ax.scatter([i] * len(values), values, color="#14394b", s=18, zorder=3)
ax.set(ylabel="Latencia HTTP (s)", ylim=(0, None))
ax.grid(axis="y", alpha=.2)
ax.set_axisbelow(True)
fig.savefig(E / "latencia.png", dpi=180)
plt.close(fig)

def mib(text):
    value, unit = re.match(r"([\d.]+)\s*(\w+)", text).groups()
    return float(value) * {"GiB":1024,"MiB":1,"KiB":1/1024,"B":1/1048576}[unit]

resource_rows = []
for service in ("ollama", "open-webui"):
    stats = [c for sample in samples for c in sample["contenedores"] if c["Name"].endswith(f"-{service}-1")]
    resource_rows.append([service, f'{max(float(c["CPUPerc"].rstrip("%")) for c in stats):.1f} %',
                          f'{max(mib(c["MemUsage"]) for c in stats):.0f} MiB'])
max_vram = max(int(sample["vram_mib"]) for sample in samples)

style = getSampleStyleSheet()
style["Normal"].fontSize = 10.5
style["Normal"].leading = 15
style["Title"].textColor = colors.HexColor("#14394b")
story = []

def p(text, kind="Normal"):
    story.append(Paragraph(text, style[kind]))
    story.append(Spacer(1, 8))

def table(data, widths):
    t = Table(data, colWidths=widths, hAlign="LEFT")
    t.setStyle(TableStyle([
        ("BACKGROUND", (0,0), (-1,0), colors.HexColor("#14394b")),
        ("TEXTCOLOR", (0,0), (-1,0), colors.white),
        ("FONTNAME", (0,0), (-1,0), "Helvetica-Bold"),
        ("ROWBACKGROUNDS", (0,1), (-1,-1), [colors.HexColor("#ebf3f5"), colors.white]),
        ("BOTTOMPADDING", (0,0), (-1,-1), 7),
        ("TOPPADDING", (0,0), (-1,-1), 7),
    ]))
    story.extend([t, Spacer(1, 12)])

p("INFB6074 · Actividad 4", "Title")
p("Inferencia local de Ollama en Docker", "Heading2")
p("Implementación y pruebas · UTEM · Segundo semestre 2026")
p("1. Objetivo y entorno", "Heading2")
p("Se desplegó un servicio local de generación de texto para consultar conceptos de infraestructura desde un navegador y un cliente Python. Los dos accesos usaron los mismos pesos y el mismo proceso de inferencia.")
cpu = inventory["cpu"]
os_data = inventory["windows"]
docker_ram, docker_cpu, docker_arch = inventory["docker_recursos"].split()
p(f'{os_data["Caption"]} {os_data["Version"]}, {os_data["OSArchitecture"]}. {cpu["Name"]}, {cpu["NumberOfCores"]} núcleos y {cpu["NumberOfLogicalProcessors"]} hilos. RAM visible de Windows {os_data["TotalVisibleMemorySize"]/1048576:.1f} GiB y disponible {os_data["FreePhysicalMemory"]/1048576:.1f} GiB al inventariar. Disco C disponible {inventory["disco_c_libre_bytes"]/2**30:.1f} GiB. Docker Linux {docker_arch} tenía {int(docker_ram)/2**30:.1f} GiB y {docker_cpu} CPU lógicas. GPU NVIDIA RTX 3070 de 8 GiB. Docker Engine {inventory["docker"]} y {inventory["compose"]}.')
p("2. Selección y arquitectura", "Heading2")
p("Huihui Qwen3.5 4B abliterated, 4,21 mil millones de parámetros, cuantización Q4_K_M, GGUF de 2,71 GB y licencia Apache 2.0. Se acotó el contexto efectivo a 8.192 tokens para ajustar los pesos y el caché a la GPU. Ollama identificó el manifiesto con el prefijo 227beb231126.")
table([["Origen", "Destino", "Ruta"], ["Navegador", "Open WebUI", "127.0.0.1:3000 → 8080"],
       ["Cliente Python", "Open WebUI", "API /api/v1 y clave Bearer"],
       ["Cliente Python", "Ollama", "API /v1 interna, puerto 11434"],
       ["Open WebUI", "Ollama", "DNS de Compose, puerto 11434"],
       ["Ollama / Open WebUI","Volúmenes Docker","modelos / webui"]], [115,115,245])
p("Ollama 0.40.18 ejecutó la inferencia. Open WebUI 0.13.5 se publicó en loopback y la imagen del cliente se construyó con Python 3.13.12 y HTTPX 0.28.1.")

story.append(PageBreak())
p("3. Pruebas funcionales", "Heading2")
p("La interfaz devolvió tres respuestas reales, cada una en una conversación distinta. Se comprobó el modelo enviado en la solicitud del navegador. Las capturas y las respuestas completas están en evidencias/.")
table([["Consulta desde Open WebUI","HTTP"], *[[name,str(u["http"])] for name,u in zip(labels,ui)]],[350,125])
p("La ruta protegida recibió el mismo cuerpo en los tres escenarios. El emisor omitió la cabecera Authorization en el caso sin clave. La ruta interna respondió con una clave ficticia.")
table([["Ruta", "Credencial", "HTTP"],
       *[[route,key,str(a["http"])] for (route,key),a in zip(
          [("Ollama", "Ficticia"),("Open WebUI", "Válida"),("Open WebUI", "Ausente"),("Open WebUI", "Inválida")],auth)]],
       [160,185,130])
p(f'Tras recrear Ollama y Open WebUI, se conservaron ambos volúmenes y el digest del manifiesto. La misma cuenta abrió las tres conversaciones guardadas. La primera consulta tras la recreación respondió en {restart["consulta"]["latencia_s"]:.1f} s sin descargar de nuevo el modelo.')
p("4. Metodología", "Heading2")
p("Se midió el tiempo transcurrido de nueve solicitudes HTTP secuenciales a Open WebUI con perf_counter. Antes se hizo un calentamiento separado. Se alternaron los tres prompts en cada vuelta, con contexto de 8.192 tokens, temperatura 0, semilla 42, límite de 128 tokens y razonamiento desactivado. Se dividió usage.completion_tokens por los segundos transcurridos para calcular tokens/s de extremo a extremo.")
p("Docker registró CPU y RAM por contenedor. En su escala de CPU, 100 % equivale a un núcleo. nvidia-smi registró la VRAM de toda la tarjeta. Las muestras abarcan la ventana de medición y pueden no coincidir con cada solicitud breve. Se registraron sus instantes de inicio y fin en UTC.")

story.append(PageBreak())
p("5. Resultados y límites", "Heading2")
table([["Prompt","Media (s)","DE muestral (s)","Tokens/s promedio"], *[
    [label,f"{means[i]:.3f}",f"{deviations[i]:.3f}",
     f'{mean(float(r["tokens_por_s"]) for r in rows if r["prompt_id"] == name):.1f}']
    for i,(name,label) in enumerate(zip(groups,labels))]], [125,100,115,135])
story.append(Image(str(E / "latencia.png"), width=460,height=204))
p("Puntos: solicitudes individuales. Barras de error: una desviación estándar muestral.")
table([["Servicio","Pico CPU observado","Pico RAM observado"], *resource_rows], [145,165,165])
p(f"Se obtuvieron {len(samples)} muestras de recursos. El pico global de VRAM observado fue {max_vram} MiB. Se verificó en Ollama la ejecución del modelo en GPU. Los datos del equipo incluyen la actividad ajena a esta práctica que comparte la GPU.")
p("El tiempo observado incluye el salto por Open WebUI y la generación. Algunas respuestas mezclaron español y gallego. La prueba comprueba la infraestructura y la entrega de texto, y no certifica su calidad lingüística. Con tres observaciones por prompt, el gráfico describe esta ejecución en caliente. El servidor se configuró para una generación a la vez. Para aumentar concurrencia habría que medir la cola y la VRAM disponible, porque ampliar el contexto o mantener más secuencias simultáneas aumenta el uso de memoria. El ensayo no midió esa capacidad.")
p('<link href="https://ollama.com/sachasayan/interimlabs-huihui-qwen3.5-4b-abliterated:q4_k_m">Ficha del modelo</link> · <link href="https://docs.ollama.com/docker">Ollama en Docker</link> · <link href="https://docs.openwebui.com/reference/api-endpoints/">API de Open WebUI</link>. Datos y comandos en README.md y evidencias/ del laboratorio.')
def footer(canvas,doc):
    canvas.setFont("Helvetica",9)
    canvas.setFillColor(colors.HexColor("#406070"))
    canvas.drawString(60,43,"UTEM · Infraestructura para Ciencia de Datos")
    canvas.drawRightString(550,43,str(doc.page))

OUTPUT.parent.mkdir(parents=True, exist_ok=True)
SimpleDocTemplate(str(OUTPUT), topMargin=47,bottomMargin=60,leftMargin=60,rightMargin=60,
                  title="INFB6074 · Actividad 4 · Inferencia local de Ollama").build(story,onFirstPage=footer,onLaterPages=footer)
print(OUTPUT)
