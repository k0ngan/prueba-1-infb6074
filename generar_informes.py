import csv
import json
import re
from datetime import datetime
from pathlib import Path
from statistics import mean, stdev

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from reportlab.lib import colors
from reportlab.graphics.shapes import Drawing, Line, Polygon, Rect, String
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import Image, PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

ROOT = Path(__file__).resolve().parent
A3 = ROOT / "actividad-3-big-data/evidencias"
A5 = ROOT / "actividad-5-iot/evidencias"
OUT = ROOT / "informes"
OUT.mkdir(parents=True, exist_ok=True)
INK = colors.HexColor("#113843")
LIGHT = colors.HexColor("#eaf4f5")
STYLES = getSampleStyleSheet()
STYLES["Normal"].fontSize = 10.8
STYLES["Normal"].leading = 15.4
STYLES["Heading2"].textColor = INK
STYLES["Title"].textColor = INK


def jsonfile(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def jsonlines(path):
    return [json.loads(line) for line in path.read_text(encoding="utf-8-sig").splitlines() if line]


def csvfile(path):
    with path.open(encoding="utf-8-sig") as file:
        return list(csv.DictReader(file))


def iso(s):
    return datetime.fromisoformat(s.replace("Z", "+00:00"))


def fmt(x, places=2):
    return f"{float(x):.{places}f}".replace(".", ",")


def peaks(samples):
    return (max(float(item["CPUPerc"].rstrip("%")) for item in samples),
            max(float(match[1]) * {"GiB":1024,"MiB":1,"KiB":1/1024,"B":1/1048576}[match[2]]
                for item in samples if (match := re.match(r"([0-9.]+)([A-Za-z]+)", item["MemUsage"]))))


class Report:
    def __init__(self, code, title, subtitle, folder):
        self.story = []
        self.title = title
        self.code = code
        self.folder = folder
        self.p("INFRAESTRUCTURA PARA CIENCIA DE DATOS", "Heading2")
        self.story.append(Spacer(1, 40))
        self.p(title, "Title")
        self.p(subtitle, "Heading3")
        self.story.append(Spacer(1, 35))
        self.p("Universidad Tecnológica Metropolitana · INFB6074 · Sección 491")
        self.p("Prueba 1 · Segundo semestre 2026")
        self.p("Francisco Alejandro Pinto Abraham")
        self.page()

    def p(self, text, style="Normal"):
        self.story.extend([Paragraph(text, STYLES[style]), Spacer(1, 8)])

    def h(self, text):
        self.p(text, "Heading2")

    def page(self):
        self.story.append(PageBreak())

    def table(self, rows, widths):
        table = Table(rows, colWidths=widths, hAlign="LEFT")
        table.setStyle(TableStyle([("BACKGROUND",(0,0),(-1,0),INK),
            ("TEXTCOLOR",(0,0),(-1,0),colors.white), ("FONTNAME",(0,0),(-1,0),"Helvetica-Bold"),
            ("ROWBACKGROUNDS",(0,1),(-1,-1),[LIGHT,colors.white]), ("FONTSIZE",(0,0),(-1,-1),9),
            ("TOPPADDING",(0,0),(-1,-1),6), ("BOTTOMPADDING",(0,0),(-1,-1),6)]))
        self.story.extend([table, Spacer(1, 11)])

    def plot(self, name, height):
        self.story.extend([Image(str(self.folder / name), width=450, height=height), Spacer(1, 6)])

    def build(self):
        def footer(canvas, doc):
            canvas.setFillColor(INK)
            canvas.setFont("Helvetica", 8.5)
            canvas.drawString(58, 42, f"UTEM · INFB6074 · {self.code}")
            canvas.drawRightString(538, 42, str(doc.page))
        SimpleDocTemplate(str(OUT / f"INFB6074-{self.code}.pdf"), title=self.title,
                          leftMargin=58, rightMargin=58, topMargin=46, bottomMargin=57
                          ).build(self.story, onFirstPage=footer, onLaterPages=footer)


def bar_graph(folder, file, labels, values, ylabel):
    fig, ax = plt.subplots(figsize=(7.5, 3.4), layout="constrained")
    ax.bar(labels, [mean(v) for v in values], yerr=[stdev(v) for v in values], color="#287489", capsize=5)
    for i, points in enumerate(values):
        ax.scatter([i]*len(points), points, color="#153846", s=24, zorder=3)
    ax.set_ylabel(ylabel)
    ax.set_ylim(bottom=0)
    ax.grid(axis="y", alpha=.22)
    ax.set_axisbelow(True)
    fig.savefig(folder / file, dpi=170)
    plt.close(fig)


def a3():
    rows = csvfile(A3 / "mediciones.csv")
    objects = {r["objeto"]: r for r in jsonfile(A3 / "objetos.json")}
    resources = jsonlines(A3 / "recursos.jsonl")
    assert len(rows) == 9 and (A3 / "consultas.txt").stat().st_size
    sizes = [10000, 100000, 1000000]
    groups = [[r for r in rows if int(r["filas"]) == n] for n in sizes]
    times = [[float(r["total_s"]) for r in g] for g in groups]
    bar_graph(A3, "tiempos.png", ["10 mil","100 mil","1 millón"], times, "Tiempo desde MinIO a PostgreSQL (s)")
    report = Report("Actividad-3-Big-Data", "Infraestructura Big Data", "Análisis histórico de incidentes térmicos", A3)
    report.h("1. Problema y diseño")
    report.p("Un centro de cómputo ficticio debe decidir qué equipos inspeccionar y cuándo ocurren los eventos térmicos. Operación consulta picos, medias y alertas por hora y zona. Mantenimiento consulta un ranking por sensor. El prototipo conserva y reprocesa datos originales sintéticos de una flota proyectada de 500 equipos.")
    size = objects["lote-1000000.csv"]["bytes"]
    estimate = size / 1e6 * 8640000
    report.p(f"Con una muestra cada 5 s se proyectan 8.640.000 filas diarias. El CSV mayor midió {fmt(size/1e6)} MB decimales, unos {fmt(size/1e6,1)} bytes por fila. A igual representación se proyectan {fmt(estimate/1e9)} GB/día y {fmt(365*estimate/1e9,0)} GB/año antes de réplicas. Esta carga motiva separar el histórico de los índices y agregados consultados.")
    report.table([["Origen","Interfaz","Destino y responsabilidad"],
                  ["Generador","PUT CSV","MinIO · conserva originales y metadatos"],
                  ["MinIO","S3A","Spark local · valida, deduplica y agrega"],
                  ["Spark","JDBC","PostgreSQL · persiste resultados por corrida"],
                  ["PostgreSQL","SQL","Operación · consulta térmica y ranking"]],[97,67,286])
    report.p("La solución debe persistir los originales y servir dos consultas de negocio. La semilla 42 permite regenerar los volúmenes y el almacenamiento separado aísla la lectura de las consultas. Los seis campos incluyen ID, sensor, zona, fecha UTC, °C y porcentaje de CPU.")
    report.h("2. Implementación y verificación")
    report.p("Spark 3.5.8 ejecutó local[2] y JVM de 1 GiB. S3A 3.3.4 y AWS SDK 1.12.262 leyeron los objetos por red. JDBC 42.7.9 escribió resúmenes por zona y hora y rankings por dispositivo en PostgreSQL 16. Se inyectaron temperaturas nulas, valores fuera de rango y duplicados exactos. La muestra fue de 6 filas con 3 válidas distintas y 1 alerta. Ambas tablas de PostgreSQL conservaron los conteos esperados en la muestra y en las nueve corridas.")
    report.page()
    report.h("3. Experimento")
    report.p("Se cronometró la lectura materializada, la limpieza y la agregación con escritura en tres volúmenes y tres repeticiones. Se hicieron una corrida de verificación y una de calentamiento por separado. El orden se alternó con semillas fijas. Para cada corrida se liberaron los DataFrames antes de iniciar la siguiente. La caché del sistema operativo siguió su comportamiento habitual.")
    table = [["Filas","MB","Corridas (s)","Media ± DE (s)","Filas/s media"]]
    for n, g, t in zip(sizes, groups, times):
        assert len(g) == 3
        table.append([f"{n:,}".replace(",", "."), fmt(objects[f"lote-{n}.csv"]["bytes"]/1e6),
                      " / ".join(fmt(x) for x in t), f"{fmt(mean(t))} ± {fmt(stdev(t))}",
                      fmt(mean(float(r["filas_s"]) for r in g),0)])
    report.table(table,[67,56,125,103,99])
    report.plot("tiempos.png",204)
    cpu, ram = peaks([r["docker"] for r in resources if any(iso(r["inicio"]) <= iso(c["fin_utc"]) and iso(r["fin"]) >= iso(c["inicio_utc"]) for c in rows)])
    stages = {label:mean(float(r[key]) for r in groups[-1]) for label,key in (
              ("lectura S3A","lectura_s"),("limpieza","limpieza_s"),("agregación y JDBC","agregacion_escritura_s"))}
    dominant = max(stages, key=stages.get)
    report.p(f"En el lote mayor dominó {dominant}, con {fmt(stages[dominant])} s de media. Los picos muestreados del contenedor Spark fueron {fmt(cpu,1)} % de CPU y {fmt(ram,0)} MiB de RAM. El CSV y los intervalos UTC permiten repetir el análisis por corrida.")
    report.p("Para una carga diez veces mayor, partir los originales por fecha y zona, convertir a Parquet y medir lectura paralela eliminaría parte del coste de CSV. La arquitectura objetivo separaría ejecutores Spark y ajustaría el número de escrituras JDBC para no saturar PostgreSQL. El prototipo local mide el flujo integrado en un equipo.")
    report.p("Evidencias en actividad-3-big-data/evidencias. Fuentes: <link href='https://spark.apache.org/docs/3.5.8/cloud-integration.html'>Spark S3A</link>, <link href='https://spark.apache.org/docs/3.5.8/sql-data-sources-jdbc.html'>Spark JDBC</link> y <link href='https://github.com/minio/minio/releases/tag/RELEASE.2025-10-15T17-29-55Z'>MinIO comunitario</link>.")
    report.build()


def a5():
    rows = csvfile(A5 / "mediciones.csv")
    real = jsonlines(A5 / "pc-hm-productor.jsonl")
    panel = jsonfile(A5 / "panel-pc-hm.json")
    failure = jsonfile(A5 / "recuperacion-consumidor.json")
    attempts = jsonlines(A5 / "recuperacion-productor.jsonl")
    readings = {origin: [r["temperatura_c"] for r in real if r["estado"]=="intento" and r["origen"]==origin]
                for origin in ("hm_ssh", "pc_gpu")}
    assert len(rows) == 5 and all(float(r["cobertura_pct"])==100 for r in rows)
    assert all(len(values) >= 2 for values in readings.values()) and panel["primera"] != panel["segunda"]
    real_processed = jsonfile(A5 / "pc-hm-consumidor.json")
    assert {item["id"] for item in real_processed["eventos"]} == {
        item["id"] for item in real if item["estado"] == "confirmado"}
    stamps = [(iso(r["utc"]),1,r["id"]) for r in attempts if r["estado"]=="confirmado"]
    stamps += [(iso(r["procesado_utc"]),-1,r["id"]) for r in failure["eventos"]]
    stamps.sort()
    baseline = stamps[0][0]
    pending = set()
    processed = set()
    points = []
    for stamp, direction, event_id in stamps:
        if direction < 0:
            processed.add(event_id)
            pending.discard(event_id)
        elif event_id not in processed:
            pending.add(event_id)
        points.append(((stamp-baseline).total_seconds(), len(pending)))
    fig, ax = plt.subplots(figsize=(7.5,3.4),layout="constrained")
    xs, ys = zip(*points)
    ax.step(xs,ys,where="post",color="#287489")
    phases=failure["fases"]
    down=(iso(phases["detenido"])-baseline).total_seconds()
    up=(iso(phases["reinicio"])-baseline).total_seconds()
    ax.axvspan(down,up,color="#daa15c",alpha=.3,label="Consumidor detenido")
    ax.set(xlabel="Segundos desde primera confirmación",ylabel="Confirmados pendientes por ID")
    ax.legend(loc="upper right")
    ax.grid(alpha=.2)
    fig.savefig(A5 / "recuperacion.png",dpi=170)
    plt.close(fig)
    bar_graph(A5,"tasas.png",["5 eventos/s","20 eventos/s"],
              [[float(r["p95_ms"]) for r in rows[:4] if int(r["tasa_objetivo"])==t] for t in (5,20)],
              "p95 por corrida (ms)")
    report=Report("Actividad-5-IoT","Arquitectura reactiva e IoT","Temperaturas de HM y Mi PC, Kafka y recuperación",A5)
    report.h("1. Diseño y contrato")
    report.p("Operación necesita observar temperatura y CPU de un equipo remoto, marcar lecturas vencidas y registrar alertas. El recolector usa OpenSSH para leer x86_pkg_temp y /proc/stat en HM. En Mi PC obtiene la temperatura de la RTX 3070 mediante NVIDIA SMI y el uso de CPU con la API de Windows. Cada fuente informa cada 5 s. Se guardan UTC de recepción y, en HM, UTC remota. El panel marca por separado las lecturas de más de 15 s como vencidas.")
    report.table([["Origen","Canal","Destino"],
                  ["HM / Mi PC / 3 simuladores","SSH / NVIDIA / Python","Productor, clave por sensor"],
                  ["Productor","Kafka / JSON","Broker KRaft, 3 particiones, 7 días"],
                  ["Kafka","Grupo estable","Consumidor, SQLite antes de confirmar"],
                  ["SQLite WAL","Lectura cada 2 s","Streamlit, series, conteos y alertas"]],[165,105,180])
    report.p("El esquema incluye ID, corrida, origen, sensor, UTC, temperatura en °C y CPU en porcentaje. Los sensores simulados emiten entre 45 y 75 °C y entre 15 y 70 % de CPU en intervalos normales. La regla didáctica registra alerta desde 85 °C. Los duplicados se registran y escriben una sola vez en la tabla de eventos. Los inválidos se auditan y su offset se confirma después.")
    report.h("2. Verificación funcional")
    for label, origin in (("HM · paquete de CPU", "hm_ssh"), ("Mi PC · GPU", "pc_gpu")):
        values = readings[origin]
        report.p(f"{label} registró {len(values)} lecturas entre {fmt(min(values),1)} y {fmt(max(values),1)} °C.")
    report.p("Las capturas panel-pc-hm-1.png y panel-pc-hm-2.png muestran dos actualizaciones de ambas fuentes. El diagnóstico con datos simulados distinguió 61 °C normales, 85 °C con alerta y 999 °C con rechazo. Una copia quedó registrada como duplicado.")
    report.p("El listener de Windows escucha en loopback. El proyecto Compose unificado conserva Kafka y SQLite en volúmenes Docker y asigna una red interna a la práctica.")
    report.page()
    report.h("3. Experimento y comparación")
    report.p("Se mantuvieron tres sensores, tres particiones y una semilla fija. Se usaron dos repeticiones de 60 s por tasa. La latencia abarca adquisición simulada y procesamiento. La tasa efectiva se calcula con confirmaciones del productor. El rendimiento usa procesados únicos y considera el drenaje. Los datos reales de HM se demostraron en una corrida separada.")
    report.table([["Corrida","Ev./s","Conf.","Únicos","Dup.","Pend.","Mediana/p95 ms","Alertas"], *[
        [r["caso"],fmt(r["tasa_efectiva"]),r["confirmados"],r["procesados_unicos"],r["duplicados"],
         r["pendientes"],f"{fmt(r['mediana_ms'],1)} / {fmt(r['p95_ms'],1)}",r["alertas"]] for r in rows]],
        [80,50,43,45,35,42,105,50])
    report.plot("tasas.png",204)
    low = [float(row["p95_ms"]) for row in rows[:4] if int(row["tasa_objetivo"]) == 5]
    high = [float(row["p95_ms"]) for row in rows[:4] if int(row["tasa_objetivo"]) == 20]
    report.p(f"El p95 promedio de las repeticiones fue {fmt(mean(low))} ms a 5 eventos/s y {fmt(mean(high))} ms a 20 eventos/s. Las dos repeticiones por tasa describen el prototipo en este equipo. Se conservaron como piloto las dos corridas que coincidieron con la construcción de imágenes.")
    report.p("Cada punto es el p95 de una repetición. Las barras verticales representan una desviación estándar muestral. Los datos completos, errores, recursos, confirmaciones, offsets y comparación de IDs están en actividad-5-iot/evidencias.")
    stats = jsonlines(A5/"recursos.jsonl")
    repeated = A5/"recursos-repeticion.jsonl"
    if repeated.exists():
        stats += jsonlines(repeated)
    stats = [item for item in stats if any(
        iso(item["inicio"]) <= iso(row["fin_utc"]) and iso(item["fin"]) >= iso(row["inicio_utc"]) for row in rows)]
    peaks_by_service = []
    for service in ("kafka","consumidor","panel"):
        items = [s for r in stats for s in r["docker"] if s["Name"].endswith(f"-{service}-1")]
        if items:
            cpu,mem=peaks(items)
            peaks_by_service.append(f"{service}: {fmt(cpu,1)} % CPU, {fmt(mem,0)} MiB")
    report.p("Picos Docker observados · " + " · ".join(peaks_by_service) + ".")
    report.page()
    report.h("4. Interrupción y recuperación")
    stop = (iso(phases["reinicio"]) - iso(phases["detenido"])).total_seconds()
    r=rows[-1]
    report.p(f"El consumidor quedó detenido durante {fmt(stop,1)} s mientras el productor y el broker siguieron activos. Al ordenar su reinicio había {r['pendientes_al_reinicio']} IDs confirmados pendientes. Recuperar ese conjunto tomó {fmt(r['recuperacion_s'])} s. La cobertura final fue {fmt(r['cobertura_pct'],0)} % con {r['pendientes']} pendientes y {r['duplicados']} entregas duplicadas en la corrida.")
    report.plot("recuperacion.png",204)
    report.p("La curva compara confirmaciones del productor con IDs procesados y usa marcas UTC. El lag final de Kafka se registró por partición con la herramienta del grupo. El retraso de una pausa eleva el p95 de esa corrida. Mantener el mismo grupo permitió reanudar desde offsets persistentes. Tras un fallo entre SQLite y el commit, un nuevo procesamiento queda visible como duplicado y conserva un solo resultado por ID.")
    report.p("El experimento cubre interrupción del consumidor en un broker único. Para una instalación real se evaluaría replicación, grupos de consumidores paralelos, alertas por pérdida de comunicación y control de acceso.")
    report.p("Fuentes: <link href='https://kafka.apache.org/42/getting-started/docker/'>Apache Kafka</link>, <link href='https://docs.confluent.io/kafka-clients/python/current/overview.html'>Cliente Python</link> y <link href='https://docs.streamlit.io/develop/api-reference/execution-flow/st.fragment'>Streamlit</link>.")
    report.build()


def a4():
    import fitz

    target = OUT / "INFB6074-Actividad-4-IA-local.pdf"
    evidence = ROOT / "actividad-4-ia-local/evidencias"
    assert len(csvfile(evidence / "mediciones.csv")) == 9
    assert len(jsonfile(evidence / "interfaz.json")) == 3
    assert [row["http"] for row in jsonfile(evidence / "autenticacion.json")] == [200,200,401,401]
    restart = jsonfile(evidence / "persistencia.json")
    assert restart["consulta"]["http"] == 200
    assert all(restart["antes"][key] and restart["antes"][key] == restart["despues"][key]
               for key in ("volumen_modelos", "volumen_webui", "sha256_manifiesto_local"))
    body = target.read_bytes()
    with fitz.open(stream=body, filetype="pdf") as original:
        if "Francisco Alejandro Pinto Abraham" in original[0].get_text():
            return
        import io
        cover = io.BytesIO()
        report = Report("Actividad 4", "Docker e IA local como servicio",
                        "Ollama, Open WebUI y verificación por API", evidence)
        SimpleDocTemplate(cover, leftMargin=58, rightMargin=58, topMargin=46,
                          bottomMargin=57).build(report.story[:-1])
        with fitz.open(stream=cover.getvalue(), filetype="pdf") as result:
            result.insert_pdf(original)
            result.set_metadata(original.metadata)
            temporary = target.with_suffix(".tmp.pdf")
            result.save(str(temporary))
        temporary.replace(target)



def proposal_flow():
    width, height = 450, 134
    figure = Drawing(width, height)

    def node(x, y, label):
        figure.add(Rect(x, y, 100, 27, rx=4, ry=4, fillColor=LIGHT, strokeColor=INK, strokeWidth=.6))
        figure.add(String(x+50, y+10, label, textAnchor="middle", fontName="Helvetica-Bold", fontSize=8.5, fillColor=INK))

    def arrow(x1, y1, x2, y2):
        figure.add(Line(x1, y1, x2, y2, strokeColor=INK, strokeWidth=.8))
        if x1 == x2:
            triangle = [x2, y2, x2-2.5, y2+4, x2+2.5, y2+4]
        else:
            triangle = [x2, y2, x2-4, y2-2.5, x2-4, y2+2.5]
        figure.add(Polygon(triangle, fillColor=INK, strokeColor=INK, strokeWidth=.3))

    for x, label in zip((0, 116, 232, 348), ("HM, PC y simulador", "Kafka", "Consumidor + SQLite", "Streamlit")):
        node(x, 93, label)
    for x in (100,216,332):
        arrow(x, 107, x+16, 107)
    figure.add(String(0, 70, "Exportación diaria por fecha", fontSize=8.5, fillColor=INK))
    for x, label in zip((0, 116, 232), ("MinIO / Parquet", "Spark", "PostgreSQL")):
        node(x, 8, label)
    for x in (100,216):
        arrow(x, 22, x+16, 22)
    figure.add(Line(282, 93, 282, 58, strokeColor=INK, strokeWidth=.8))
    figure.add(Line(282, 58, 50, 58, strokeColor=INK, strokeWidth=.8))
    arrow(50, 58, 50, 35)
    return figure



def proposal():
    r = Report("Anteproyecto", "Monitoreo térmico con histórico operativo", "Anteproyecto semestral de ingeniería", ROOT)
    r.h("1. Problema, usuarios y alcance")
    r.p("En una sala de cómputo, operación necesita detectar temperaturas elevadas durante el turno y mantenimiento necesita identificar qué equipos acumulan incidentes. El proyecto propone un servicio interno que una lecturas recientes y análisis horario. En prácticas previas se midió un anfitrión autorizado por SSH y se desarrollaron flujos simulados y por lotes. La integración de ambos flujos es trabajo del anteproyecto.")
    r.p("El objetivo general es diseñar y validar el flujo de telemetría desde dispositivos hasta alertas y resúmenes históricos. Se versionará el evento y su calidad, se medirán las actualizaciones y la recuperación y se verificará que los resúmenes coincidan con una referencia.")
    r.p("El alcance inicial cubre un anfitrión autorizado y dispositivos simulados, dos variables y una regla de alerta registrable. La operación usará un tablero local y mantenimiento usará resúmenes por turno. Los umbrales seguirán siendo parámetros de evaluación.")
    r.h("2. Arquitectura preliminar")
    r.story.append(proposal_flow())
    r.table([["Tramo","Interfaz","Responsabilidad"],
             ["Dispositivos -> productor","SSH y simulador","Normalizar origen, valor, UTC e ID"],
             ["Productor -> Kafka","Topic versionado","Retener eventos y permitir recuperación"],
             ["Kafka -> consumidor","Offsets","Validar, persistir y emitir alerta"],
             ["Consumidor -> tablero","Lectura SQLite","Mostrar estado y vigencia"],
             ["Exportador -> MinIO","Parquet por fecha","Conservar históricos inmutables"],
             ["Spark -> PostgreSQL","S3A y JDBC","Preparar consulta horaria de incidentes"]],[166,104,180])
    r.p("SQLite es viable con un consumidor para el prototipo. PostgreSQL podría asumir también la salida continua con más concurrencia. Kafka aporta posiciones y retención. Un intercambio directo HTTP simplificaría la captura, pero exigiría implementar cola durable, reintentos y posiciones de lectura.")
    r.page()
    r.h("3. Metodología y validación")
    r.p("Primero se fija el contrato JSON y se crean conjuntos normal, anómalo e inválido con respuesta esperada. Después se implementa la captura y la ruta reactiva. Se agrega la exportación diaria por fecha y se verifica su idempotencia con el mismo conjunto de IDs. Spark procesa archivos originales por fecha y comprueba agregados con una consulta de referencia. Los experimentos fijan duración, tasas, número de particiones y semillas.")
    r.table([["Indicador","Método","Meta preliminar"],
             ["Latencia p95","Adquisición a persistencia, rango próximo","<= 1 s a 20 eventos/s"],
             ["Cobertura tras interrupción","IDs confirmados frente a únicos",">= 99,9 % en 90 s"],
             ["Consistencia histórica","Alertas SQL frente a evento fuente","100 % en muestra conocida"]],[128,181,141])
    r.p("La interrupción controlada detendrá el consumidor 25 s. Se conservarán offsets y archivos históricos. A los 90 s se comparan IDs y se comprueba que los duplicados no multipliquen alertas. La meta de latencia corresponde al régimen estable. El p95 de la falla se informa por separado.")
    r.h("4. Resultados esperados y factibilidad")
    r.p("Se espera entregar un panel de estado, un historial consultable, un protocolo de evidencia y un paquete reproducible. Operación podrá reconocer incidentes y lecturas vencidas. Mantenimiento podrá priorizar inspecciones según frecuencia y máximo observado.")
    r.p("Recursos previstos: Windows con Docker Desktop, 7,7 GiB asignados a Linux y un anfitrión de medición autorizado. Se alternarán cargas pesadas. SSH autentica con credenciales locales. El material de entrega conservará identificadores de sensores autorizados y prescindirá de IP y secretos. Kafka y Spark se distribuyen con Apache 2.0, MinIO comunitario con AGPL y PostgreSQL con su licencia propia.")
    r.p("Riesgos: caída de SSH, desfase UTC, crecimiento del histórico y recuperación parcial. Mitigaciones: estado vencido, registrar UTC remota y recepción, retención definida y verificación por ID antes de declarar recuperado.")
    r.page()
    r.h("5. Plan de trabajo")
    gantt=[["Trabajo","Responsable","1","2","3","4","5","6"],
           ["Contrato y datos","Integración","X","","","","",""],
           ["Captura y productor","Integración","","X","","","",""],
           ["Alertas y tablero","Streaming","","X","X","","",""],
           ["Histórico por lotes","Datos","","","X","X","",""],
           ["Experimentos","Validación","","","","","X",""],
           ["Informe y demostración","Equipo","","","","","X","X"]]
    r.table(gantt,[145,109,32,32,32,32,32,32])
    r.p("Semanas relativas a la aprobación. Hito 1: contrato y referencia de datos. Hito 2: evento de extremo a extremo y alerta observable. Hito 3: captura histórica con verificación SQL. Hito 4: resultados reproducibles, informe y demostración. La ruta crítica pasa por el contrato, la persistencia y la validación.")
    r.h("6. Fuentes técnicas")
    r.p("<link href='https://kafka.apache.org/42/getting-started/docker/'>Apache Kafka 4.2</link> · <link href='https://spark.apache.org/docs/3.5.8/cloud-integration.html'>Apache Spark y almacenamiento de objetos</link> · <link href='https://docs.streamlit.io/develop/api-reference/execution-flow/st.fragment'>Streamlit</link> · <link href='https://www.postgresql.org/docs/16/'>PostgreSQL 16</link>.")
    r.p("Uso de IA: apoyo para diseño, implementación, documentación y verificación. Los resultados reportados como observados provienen de ejecuciones registradas. Las metas del anteproyecto se validarán con el protocolo propuesto.")
    r.build()


if __name__ == "__main__":
    import sys
    selected = {"a3": a3, "a4": a4, "a5": a5, "anteproyecto": proposal}
    for name in sys.argv[1:] or selected:
        selected[name]()
