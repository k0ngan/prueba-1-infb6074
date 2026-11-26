"""Arma los informes de la Prueba 1 de INFB6074 a partir de las evidencias.

El guion no escribe ninguna cifra a mano: lee los CSV, JSON y JSONL que dejaron
las corridas, calcula lo que el informe afirma y lo deja en
informes/fuente/datos/*.tex como macros de LaTeX. Después compila los cuatro
documentos con pdflatex y deja los PDF en informes/.

Si una evidencia falta o no cuadra con lo que el informe va a afirmar, el guion
falla con un assert antes de compilar. Es a propósito: prefiero que no salga el
PDF a que salga con un número que nadie midió.

    py -3.12 construir_informes.py            # todo
    py -3.12 construir_informes.py a3 a5      # sólo esos
    py -3.12 construir_informes.py --solo-datos
"""

import csv
import json
import re
import shutil
import subprocess
import sys
from datetime import datetime
from pathlib import Path
from statistics import mean, stdev

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

RAIZ = Path(__file__).resolve().parent
FUENTE = RAIZ / "informes/fuente"
DATOS = FUENTE / "datos"
FIGURAS = FUENTE / "figuras"
SALIDA = RAIZ / "informes"
A3 = RAIZ / "actividad-3-big-data/evidencias"
A4 = RAIZ / "actividad-4-ia-local/evidencias"
A5 = RAIZ / "actividad-5-iot/evidencias"

AZUL = "#124E68"      # azul petróleo del logo UTEM
VERDE = "#1F7943"     # verde del logo UTEM
SUAVE = "#EAF2F5"
GRIS = "#5B6B75"


# --------------------------------------------------------------- lectura ---

def jsonfile(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def jsonlines(path):
    return [json.loads(line) for line in path.read_text(encoding="utf-8-sig").splitlines() if line]


def csvfile(path):
    with path.open(encoding="utf-8-sig") as file:
        return list(csv.DictReader(file))


def iso(texto):
    return datetime.fromisoformat(texto.replace("Z", "+00:00"))


def picos(muestras):
    """Pico de CPU en por ciento y de memoria en MiB de una lista de docker stats."""
    unidad = {"GiB": 1024, "MiB": 1, "KiB": 1 / 1024, "B": 1 / 1048576}
    cpu = max(float(m["CPUPerc"].rstrip("%")) for m in muestras)
    ram = max(float(c[1]) * unidad[c[2]]
              for m in muestras
              if (c := re.match(r"([0-9.]+)([A-Za-z]+)", m["MemUsage"])))
    return cpu, ram


# ------------------------------------------------------------- formato -----

def num(x, dec=2):
    """Cifra en convención chilena: miles con punto, decimales con coma."""
    entero, _, resto = f"{float(x):,.{dec}f}".partition(".")
    entero = entero.replace(",", ".")
    return f"{entero},{resto}" if dec else entero


def ent(x):
    return num(x, 0)


def escapar(texto):
    """Deja un texto arbitrario de las evidencias listo para LaTeX."""
    texto = str(texto)
    for malo, bueno in (("\\", r"\textbackslash{}"), ("&", r"\&"), ("%", r"\%"),
                        ("$", r"\$"), ("#", r"\#"), ("_", r"\_"), ("{", r"\{"),
                        ("}", r"\}"), ("~", r"\textasciitilde{}"), ("^", r"\textasciicircum{}")):
        texto = texto.replace(malo, bueno)
    return texto


class Datos:
    """Junta macros y cuerpos de cuadro y los escribe como un .tex."""

    def __init__(self, nombre, prefijo):
        self.nombre = nombre
        self.prefijo = prefijo
        self.lineas = [f"% Generado por construir_informes.py desde las evidencias de {nombre}.",
                       "% No editar a mano: se sobrescribe en cada corrida.", ""]

    def macro(self, clave, valor):
        # Un nombre de macro de LaTeX sólo admite letras. Con un dígito adentro
        # el nombre se parte en dos y el resto se cuela como texto suelto, que
        # es un error confuso de diagnosticar («Missing \begin{document}»).
        assert clave.isalpha(), f"la clave {clave!r} tiene algo que no es letra"
        self.lineas.append(f"\\newcommand{{\\{self.prefijo}{clave}}}{{{valor}}}")
        return valor

    def cuadro(self, clave, filas, alternar=True):
        """Cuerpo de cuadro: filas ya formateadas, con bandas alternas."""
        cuerpo = []
        for i, fila in enumerate(filas):
            banda = "\\rowcolor{utemsuave}" if alternar and i % 2 == 0 else ""
            cuerpo.append(banda + " & ".join(fila) + r"\\")
        texto = "\n".join(cuerpo)
        self.lineas.append(f"\\newcommand{{\\{self.prefijo}{clave}}}{{%\n{texto}\n}}")

    def escribir(self):
        destino = DATOS / f"{self.prefijo}.tex"
        destino.write_text("\n".join(self.lineas) + "\n", encoding="utf-8")
        print(f"  datos/{destino.name}: {sum(1 for l in self.lineas if l.startswith(chr(92)+'newcommand'))} macros")


# ------------------------------------------------------------- figuras -----

def figura_barras(archivo, etiquetas, series, ylabel, puntos=True):
    fig, ax = plt.subplots(figsize=(7.1, 2.75))
    medias = [mean(v) for v in series]
    desv = [stdev(v) if len(v) > 1 else 0 for v in series]
    ax.bar(etiquetas, medias, yerr=desv, color=AZUL, capsize=5, width=0.55,
           error_kw={"ecolor": GRIS, "elinewidth": 1.1})
    if puntos:
        for i, valores in enumerate(series):
            ax.scatter([i] * len(valores), valores, color=VERDE, s=26, zorder=3)
    ax.set_ylabel(ylabel, fontsize=9)
    ax.set_ylim(bottom=0)
    ax.grid(axis="y", alpha=0.22)
    ax.set_axisbelow(True)
    ax.tick_params(labelsize=9)
    for lado in ("top", "right"):
        ax.spines[lado].set_visible(False)
    fig.tight_layout()
    fig.savefig(FIGURAS / archivo, dpi=180)
    plt.close(fig)
    print(f"  figuras/{archivo}")


def figura_etapas(archivo, etiquetas, etapas):
    """Barras apiladas: cuánto pesa cada etapa dentro del total, por volumen."""
    fig, ax = plt.subplots(figsize=(7.1, 2.6))
    abajo = [0.0] * len(etiquetas)
    colores = {"Lectura S3A": AZUL, "Limpieza y deduplicación": VERDE,
               "Agregación y escritura JDBC": "#8FB3C0"}
    for nombre, valores in etapas.items():
        ax.bar(etiquetas, valores, bottom=abajo, label=nombre, width=0.5,
               color=colores.get(nombre, GRIS))
        abajo = [a + b for a, b in zip(abajo, valores)]
    ax.set_ylabel("Segundos (media de 3 repeticiones)", fontsize=9)
    ax.grid(axis="y", alpha=0.22)
    ax.set_axisbelow(True)
    ax.tick_params(labelsize=9)
    ax.legend(fontsize=8, frameon=False, loc="upper left")
    for lado in ("top", "right"):
        ax.spines[lado].set_visible(False)
    fig.tight_layout()
    fig.savefig(FIGURAS / archivo, dpi=180)
    plt.close(fig)
    print(f"  figuras/{archivo}")


def copiar(origen, nombre):
    shutil.copyfile(origen, FIGURAS / nombre)
    print(f"  figuras/{nombre} (copiada de la evidencia)")


def recortar(origen, nombre, barra=0.14, margen=14):
    """Copia una captura dejando sólo la zona con contenido.

    Las capturas vienen a 1440x1000 y a ancho de página quedan ilegibles porque
    buena parte es espacio vacío. Medir el borde vacío sin más no sirve: la barra
    lateral oscura de la aplicación llega hasta abajo y hace que el recuadro
    abarque casi todo. Así que primero se descarta esa franja izquierda y recién
    sobre lo que queda se busca dónde hay tinta. No se retoca ningún píxel: sólo
    se encuadra.
    """
    from PIL import Image, ImageChops
    im = Image.open(origen).convert("RGB")
    corte = int(im.width * barra)
    cuerpo = im.crop((corte, 0, im.width, im.height))
    fondo = Image.new("RGB", cuerpo.size, cuerpo.getpixel((cuerpo.width - 2, 2)))
    tinta = ImageChops.difference(cuerpo, fondo).convert("L").point(lambda v: 255 if v > 18 else 0)
    caja = tinta.getbbox()
    if not caja:
        im.save(FIGURAS / nombre)
        return
    izq, arr, der, aba = caja

    # Entre la conversación y la caja de mensaje del pie queda un vacío largo.
    # Se busca la racha más larga de filas sin tinta y se corta justo donde
    # empieza, de modo que quede la conversación y no el espacio muerto.
    filas = [fila for fila in range(arr, aba)
             if tinta.crop((izq, fila, der, fila + 1)).getbbox()]
    mejor_largo, mejor_inicio, previa = 0, None, None
    for fila in filas:
        if previa is not None and fila - previa > mejor_largo:
            mejor_largo, mejor_inicio = fila - previa, previa
        previa = fila
    if mejor_inicio is not None and mejor_largo > 0.2 * (aba - arr):
        aba = mejor_inicio

    im = im.crop((max(0, corte + izq - margen), max(0, arr - margen),
                  min(im.width, corte + der + margen), min(im.height, aba + margen)))
    im.save(FIGURAS / nombre)
    print(f"  figuras/{nombre} ({im.width}x{im.height}, recortada de la evidencia)")


# ---------------------------------------------------------- actividad 3 ----

def datos_a3():
    filas = csvfile(A3 / "mediciones.csv")
    objetos = {o["objeto"]: o for o in jsonfile(A3 / "objetos.json")}
    recursos = jsonlines(A3 / "recursos.jsonl")
    consultas = (A3 / "consultas.txt").read_text(encoding="utf-8").splitlines()
    consistencia = (A3 / "consistencia.txt").read_text(encoding="utf-8").splitlines()

    assert len(filas) == 9, f"la Actividad 3 declara 3x3 corridas y hay {len(filas)}"
    assert consultas, "consultas.txt está vacío"

    d = Datos("Actividad 3", "atres")
    tamanos = [10000, 100000, 1000000]
    grupos = [[f for f in filas if int(f["filas"]) == n] for n in tamanos]
    tiempos = [[float(f["total_s"]) for f in g] for g in grupos]
    for n, g in zip(tamanos, grupos):
        assert len(g) == 3, f"faltan repeticiones para {n} filas"

    # Carga proyectada a partir de los bytes por fila realmente observados.
    bytes_mayor = objetos["lote-1000000.csv"]["bytes"]
    por_fila = bytes_mayor / 1_000_000
    dia = por_fila * 8_640_000
    d.macro("LoteMayorMB", num(bytes_mayor / 1e6))
    d.macro("BytesPorFila", num(por_fila, 1))
    d.macro("GBDia", num(dia / 1e9))
    d.macro("GBAnio", ent(365 * dia / 1e9))

    # Validación: la misma semilla da los mismos conteos en las tres repeticiones.
    g_mayor = grupos[-1]
    d.macro("Validas", ent(g_mayor[0]["validas"]))
    d.macro("Invalidas", ent(g_mayor[0]["invalidas"]))
    d.macro("Duplicados", ent(g_mayor[0]["duplicados"]))
    assert len({(f["validas"], f["invalidas"], f["duplicados"]) for f in g_mayor}) == 1, \
        "las repeticiones del lote mayor no coinciden en conteos; la semilla no está fija"

    # Etapa dominante del lote mayor.
    etapas = {"Lectura S3A": "lectura_s",
              "Limpieza y deduplicación": "limpieza_s",
              "Agregación y escritura JDBC": "agregacion_escritura_s"}
    medias_etapa = {k: mean(float(f[v]) for f in g_mayor) for k, v in etapas.items()}
    dominante = max(medias_etapa, key=medias_etapa.get)
    d.macro("EtapaDominante", dominante.lower())
    d.macro("EtapaDominanteSeg", num(medias_etapa[dominante]))
    d.macro("EtapaDominantePct", ent(100 * medias_etapa[dominante] / sum(medias_etapa.values())))

    # Recursos del contenedor Spark durante la ventana cronometrada.
    dentro = [r["docker"] for r in recursos
              if any(iso(r["inicio"]) <= iso(f["fin_utc"]) and iso(r["fin"]) >= iso(f["inicio_utc"])
                     for f in filas)]
    cpu, ram = picos(dentro)
    d.macro("PicoCPU", num(cpu, 1))
    d.macro("PicoRAM", ent(ram))
    d.macro("MuestrasRecursos", ent(len(dentro)))

    # Rendimiento: filas/s medias por volumen, para hablar de escalabilidad.
    rend = [mean(float(f["filas_s"]) for f in g) for g in grupos]
    d.macro("FilasSegMenor", ent(rend[0]))
    d.macro("FilasSegMayor", ent(rend[-1]))
    d.macro("FactorRendimiento", num(rend[-1] / rend[0], 1))

    d.cuadro("CuadroCorridas", [
        [ent(n), num(objetos[f"lote-{n}.csv"]["bytes"] / 1e6),
         " / ".join(num(t) for t in ts),
         f"{num(mean(ts))} $\\pm$ {num(stdev(ts))}",
         ent(mean(float(f['filas_s']) for f in g))]
        for n, g, ts in zip(tamanos, grupos, tiempos)])

    d.cuadro("CuadroEtapas", [
        [nombre, num(medias_etapa[nombre]),
         ent(100 * medias_etapa[nombre] / sum(medias_etapa.values()))]
        for nombre in etapas])

    # Las dos consultas de negocio, con sus primeras filas reales.
    horario = [l.split("|") for l in consultas if l.startswith("zona-")][:4]
    ranking = [l.split("|") for l in consultas if l.startswith("s")][:4]
    assert horario and ranking, "consultas.txt no trae las dos consultas esperadas"
    d.cuadro("CuadroHorario", [[escapar(c[0]), escapar(c[1][:16]), ent(c[2]), num(c[3]), ent(c[4])]
                               for c in horario])
    d.cuadro("CuadroRanking", [[escapar(c[0]), escapar(c[1]), ent(c[2]), ent(c[3]), ent(c[4])]
                               for c in ranking])

    # Muestra de correctitud de 6 filas.
    muestra = [l.split("|") for l in consistencia if l.startswith("muestra-")]
    assert muestra, "consistencia.txt no registra la muestra conocida"
    d.macro("MuestraValidas", ent(muestra[0][1]))
    d.macro("MuestraAlertas", ent(muestra[0][2]))
    d.macro("ObjetoMayorETag", escapar(objetos["lote-1000000.csv"]["etag"].strip('"')))
    d.macro("Semilla", ent(objetos["lote-1000000.csv"]["semilla"]))

    figura_barras("a3-tiempos.png", ["10 mil filas", "100 mil filas", "1 millón de filas"],
                  tiempos, "Tiempo de MinIO a PostgreSQL (s)")
    figura_etapas("a3-etapas.png", ["10 mil", "100 mil", "1 millón"],
                  {k: [mean(float(f[v]) for f in g) for g in grupos] for k, v in etapas.items()})
    d.escribir()


# ---------------------------------------------------------- actividad 4 ----

def datos_a4():
    filas = csvfile(A4 / "mediciones.csv")
    inv = jsonfile(A4 / "inventario.json")
    auth = jsonfile(A4 / "autenticacion.json")
    persist = jsonfile(A4 / "persistencia.json")
    interfaz = jsonfile(A4 / "interfaz.json")
    recursos = jsonlines(A4 / "recursos.jsonl")

    assert len(filas) == 9, f"la Actividad 4 exige 9 solicitudes medidas y hay {len(filas)}"
    assert len(interfaz) == 3, "la interfaz debe registrar tres consultas distintas"
    assert [a["http"] for a in auth] == [200, 200, 401, 401], \
        f"la prueba de autenticación no da 200/200/401/401 sino {[a['http'] for a in auth]}"
    assert persist["consulta"]["http"] == 200, "la consulta tras recrear no respondió 200"
    for clave in ("volumen_modelos", "volumen_webui", "sha256_manifiesto_local"):
        assert persist["antes"][clave] == persist["despues"][clave], \
            f"{clave} cambió al recrear los contenedores"

    d = Datos("Actividad 4", "acuatro")

    # Inventario del equipo, tal como lo registró el script.
    d.macro("SO", escapar(f"{inv['windows']['Caption']} {inv['windows']['Version']}"))
    d.macro("CPU", escapar(" ".join(inv["cpu"]["Name"].split())))
    d.macro("Nucleos", ent(inv["cpu"]["NumberOfCores"]))
    d.macro("Hilos", ent(inv["cpu"]["NumberOfLogicalProcessors"]))
    d.macro("RAMTotal", num(inv["windows"]["TotalVisibleMemorySize"] / 1048576))
    d.macro("RAMLibre", num(inv["windows"]["FreePhysicalMemory"] / 1048576))
    docker_ram, docker_cpu, _ = inv["docker_recursos"].split()
    d.macro("DockerRAM", num(int(docker_ram) / 1024**3))
    d.macro("DockerCPU", ent(docker_cpu))
    gpu = [p.strip() for p in inv["gpu"].split(",")]
    d.macro("GPU", escapar(gpu[0]))
    d.macro("GPUDriver", escapar(gpu[1]))
    d.macro("VRAMTotal", escapar(gpu[2]))
    d.macro("VRAMUsada", escapar(gpu[3]))
    d.macro("DiscoLibre", num(inv["disco_c_libre_bytes"] / 1024**3, 1))
    d.macro("Docker", escapar(inv["docker"]))
    d.macro("Compose", escapar(inv["compose"].replace("Docker Compose version ", "")))

    modelo = filas[0]["modelo"]
    d.macro("Modelo", escapar(modelo))
    d.macro("Contexto", "8.192")

    # Latencia y velocidad por prompt, sobre tres repeticiones cada uno.
    ids = ["explicacion", "resumen", "json"]
    nombres = {"explicacion": "Explicación", "resumen": "Resumen", "json": "JSON estructurado"}
    grupos = {i: [f for f in filas if f["prompt_id"] == i] for i in ids}
    for i, g in grupos.items():
        assert len(g) == 3, f"el prompt {i} no tiene tres repeticiones"
        assert all(f["estado"] == "caliente" for f in g), \
            f"el prompt {i} mezcla estado frío y caliente; el calentamiento va aparte"
    lat = {i: [float(f["latencia_s"]) for f in g] for i, g in grupos.items()}
    tps = {i: [float(f["tokens_por_s"]) for f in g] for i, g in grupos.items()}

    d.cuadro("CuadroPrompts", [
        [nombres[i], f"{num(mean(lat[i]), 3)} $\\pm$ {num(stdev(lat[i]), 3)}",
         num(min(lat[i]), 3), num(max(lat[i]), 3),
         num(mean(tps[i]), 1), ent(mean(float(f["tokens_salida"]) for f in grupos[i]))]
        for i in ids])

    d.macro("LatenciaMedia", num(mean([v for g in lat.values() for v in g]), 3))
    d.macro("TokensSegMedia", num(mean([v for g in tps.values() for v in g]), 1))
    d.macro("PromptMasLento", nombres[max(ids, key=lambda i: mean(lat[i]))])
    d.macro("PromptMasRapido", nombres[min(ids, key=lambda i: mean(lat[i]))])

    # Las cuatro pruebas de autenticación contra el mismo endpoint.
    etiqueta = {"ollama_clave_ficticia": ("Ollama, ruta interna", "Ficticia",
                                          "La API local no valida la clave"),
                "webui_clave_valida": ("Open WebUI, ruta protegida", "Válida",
                                       "Clave de API emitida por la cuenta local"),
                "webui_sin_clave": ("Open WebUI, ruta protegida", "Ausente",
                                    "Se omitió la cabecera Authorization"),
                "webui_clave_invalida": ("Open WebUI, ruta protegida", "Inválida",
                                         "Bearer con valor alterado")}
    d.cuadro("CuadroAuth", [
        [escapar(etiqueta[a["caso"]][0]), etiqueta[a["caso"]][1],
         f"\\textbf{{{a['http']}}}", num(a["latencia_s"], 3), etiqueta[a["caso"]][2]]
        for a in auth])

    # Persistencia tras recrear los contenedores.
    d.macro("ContenedorAntes", escapar(persist["antes"]["ollama"][:12]))
    d.macro("ContenedorDespues", escapar(persist["despues"]["ollama"][:12]))
    d.macro("VolumenModelos", escapar(persist["antes"]["volumen_modelos"]))
    d.macro("VolumenWebUI", escapar(persist["antes"]["volumen_webui"]))
    d.macro("DigestManifiesto", escapar(persist["antes"]["sha256_manifiesto_local"][:16]))
    d.macro("LatenciaTrasReinicio", num(persist["consulta"]["latencia_s"], 1))

    # Recursos por servicio durante la ventana de medición.
    por_servicio = {}
    for muestra in recursos:
        for c in muestra["contenedores"]:
            por_servicio.setdefault(c["Name"].split("-")[-2], []).append(c)
    d.cuadro("CuadroRecursos", [
        [escapar(nombre), f"{num(picos(ms)[0], 1)}\\,\\%", f"{ent(picos(ms)[1])} MiB"]
        for nombre, ms in sorted(por_servicio.items())])
    d.macro("MuestrasRecursos", ent(len(recursos)))

    d.cuadro("CuadroInterfaz", [
        [escapar(c["prompt"][:58] + ("…" if len(c["prompt"]) > 58 else "")),
         f"\\textbf{{{c['http']}}}", escapar(c["url"].replace("http://", ""))]
        for c in interfaz])

    figura_barras("a4-latencia.png", [nombres[i] for i in ids],
                  [lat[i] for i in ids], "Latencia HTTP de extremo a extremo (s)")
    for n in (1, 2, 3):
        recortar(A4 / f"interfaz-{n}.png", f"a4-interfaz-{n}.png")
    d.escribir()


# ---------------------------------------------------------- actividad 5 ----

def datos_a5():
    filas = csvfile(A5 / "mediciones.csv")
    real = jsonlines(A5 / "pc-hm-productor.jsonl")
    procesado = jsonfile(A5 / "pc-hm-consumidor.json")
    panel = jsonfile(A5 / "panel-pc-hm.json")
    diag = jsonfile(A5 / "diagnostico-consumidor.json")
    falla = jsonfile(A5 / "recuperacion-consumidor.json")
    intentos = jsonlines(A5 / "recuperacion-productor.jsonl")
    recursos = jsonlines(A5 / "recursos.jsonl")
    topic = (A5 / "topic.txt").read_text(encoding="utf-8").splitlines()[0]

    assert len(filas) == 5, f"se esperan 4 corridas y 1 de recuperación, hay {len(filas)}"
    assert all(float(f["cobertura_pct"]) == 100 for f in filas), "alguna corrida no llegó a 100 % de cobertura"
    assert panel["primera"] != panel["segunda"], "el panel no muestra dos observaciones distintas"
    assert {e["id"] for e in procesado["eventos"]} == {r["id"] for r in real if r["estado"] == "confirmado"}, \
        "los IDs confirmados por Kafka no coinciden con los procesados"

    d = Datos("Actividad 5", "acinco")

    # Contrato del topic, leído del describe real.
    particiones = re.search(r"PartitionCount:\s*(\d+)", topic)
    replicas = re.search(r"ReplicationFactor:\s*(\d+)", topic)
    d.macro("Particiones", particiones.group(1))
    d.macro("Replicacion", replicas.group(1))
    d.macro("Topic", escapar("telemetria.termica.v1"))
    d.macro("Grupo", escapar("termico-a5-v1"))

    normales = [f for f in filas if f["caso"] != "recuperacion"]
    rec = next(f for f in filas if f["caso"] == "recuperacion")

    d.cuadro("CuadroCorridas", [
        [escapar(f["caso"]), ent(f["tasa_objetivo"]), num(float(f["tasa_efectiva"]), 2),
         ent(f["confirmados"]), ent(f["procesados_unicos"]),
         ent(f["duplicados"]), ent(f["pendientes"]),
         f"{num(float(f['mediana_ms']), 1)} / {num(float(f['p95_ms']), 1)}",
         ent(f["alertas"])]
        for f in filas])

    # Comparación entre las dos tasas, promediando sus dos repeticiones. El
    # nombre de la tasa va en letras porque un nombre de macro de LaTeX no
    # admite dígitos: \acincoMedianaCinco funciona y \acincoMediana5 no.
    for tasa, palabra in ((5, "Cinco"), (20, "Veinte")):
        g = [f for f in normales if int(f["tasa_objetivo"]) == tasa]
        assert len(g) == 2, f"la tasa de {tasa} ev./s no tiene dos corridas"
        d.macro(f"PNoventaycinco{palabra}", num(mean(float(f["p95_ms"]) for f in g), 2))
        d.macro(f"Mediana{palabra}", num(mean(float(f["mediana_ms"]) for f in g), 2))
        d.macro(f"Rendimiento{palabra}", num(mean(float(f["rendimiento_ev_s"]) for f in g), 2))
        d.macro(f"PeorPNoventaycinco{palabra}", num(max(float(f["p95_ms"]) for f in g), 1))
        d.macro(f"MejorPNoventaycinco{palabra}", num(min(float(f["p95_ms"]) for f in g), 1))

    d.macro("TotalConfirmados", ent(sum(int(f["confirmados"]) for f in filas)))
    d.macro("TotalDuplicados", ent(sum(int(f["duplicados"]) for f in filas)))
    d.macro("TotalPendientes", ent(sum(int(f["pendientes"]) for f in filas)))
    d.macro("TotalAlertas", ent(sum(int(f["alertas"]) for f in filas)))

    # Prueba de interrupción y recuperación.
    d.macro("PendientesReinicio", ent(rec["pendientes_al_reinicio"]))
    d.macro("RecuperacionSeg", num(float(rec["recuperacion_s"]), 2))
    d.macro("RecuperacionPNoventaycinco", num(float(rec["p95_ms"]) / 1000, 1))
    d.macro("RecuperacionConfirmados", ent(rec["confirmados"]))

    # Lecturas reales de los dos equipos.
    for origen, clave in (("hm_ssh", "HM"), ("pc_gpu", "PC")):
        temps = [r["temperatura_c"] for r in real if r["estado"] == "intento" and r["origen"] == origen]
        assert len(temps) >= 2, f"{origen} aportó menos de dos lecturas reales"
        d.macro(f"Lecturas{clave}", ent(len(temps)))
        d.macro(f"Temp{clave}Min", num(min(temps), 1))
        d.macro(f"Temp{clave}Max", num(max(temps), 1))

    # Dos observaciones del panel separadas en el tiempo. El JSON lo escribió
    # PowerShell con otra codificación, así que el símbolo de grado llegó como
    # basura: queda «65.0 ?C». Se deja sólo el número y se repone la unidad.
    def limpiar(valor):
        numero = re.match(r"\s*(-?[0-9]+(?:[.,][0-9]+)?)", str(valor))
        assert numero, f"no se pudo leer el valor del panel: {valor!r}"
        return num(numero.group(1).replace(",", "."), 1) + "\\,°C"
    d.cuadro("CuadroPanel", [
        ["Primera lectura"] + [limpiar(v) for v in panel["primera"]["valores"]]
        + [escapar(panel["primera"]["marcas"][0])],
        ["Segunda lectura"] + [limpiar(v) for v in panel["segunda"]["valores"]]
        + [escapar(panel["segunda"]["marcas"][0])]])

    # Diagnóstico: normal, anomalía y rechazo.
    alertas = [e for e in diag["eventos"] if e["alerta"]]
    normales_diag = [e for e in diag["eventos"] if not e["alerta"]]
    assert alertas and normales_diag, "el diagnóstico no distingue alerta de evento normal"
    d.macro("DiagAlertaTemp", num(max(e["temperatura_c"] for e in alertas), 1))
    d.macro("DiagNormalTemp", num(normales_diag[0]["temperatura_c"], 1))
    d.macro("DiagAlertas", ent(len(alertas)))
    d.macro("DiagEventos", ent(len(diag["eventos"])))
    d.macro("Umbral", "85")
    d.macro("Vencimiento", "15")

    # Recursos por servicio.
    por_servicio = {}
    for muestra in recursos:
        for c in muestra.get("contenedores", []):
            por_servicio.setdefault(c["Name"].split("-")[-2], []).append(c)
    d.cuadro("CuadroRecursos", [
        [escapar(nombre), f"{num(picos(ms)[0], 1)}\\,\\%", f"{ent(picos(ms)[1])} MiB"]
        for nombre, ms in sorted(por_servicio.items())])

    # Curva de la interrupción: confirmados menos procesados, por ID.
    marcas = [(iso(r["utc"]), 1) for r in intentos if r["estado"] == "confirmado"]
    marcas += [(iso(e["procesado_utc"]), -1) for e in falla["eventos"]]
    marcas.sort()
    base = marcas[0][0]
    atraso, serie = 0, []
    for cuando, delta in marcas:
        atraso += delta
        serie.append(((cuando - base).total_seconds(), atraso))
    fases = falla.get("fases", {})
    figura_atraso("a5-recuperacion.png", serie, fases, base)

    figura_barras("a5-tasas.png", ["5 eventos/s", "20 eventos/s"],
                  [[float(f["p95_ms"]) for f in normales if int(f["tasa_objetivo"]) == t] for t in (5, 20)],
                  "p95 de latencia por corrida (ms)")
    # El panel de Streamlit no tiene barra lateral, así que aquí no hay franja
    # izquierda que descartar: con barra>0 el recorte se comía el título.
    recortar(A5 / "panel-pc-hm-1.png", "a5-panel-1.png", barra=0)
    recortar(A5 / "panel-pc-hm-vencido.png", "a5-panel-vencido.png", barra=0)
    d.escribir()


def figura_atraso(archivo, serie, fases, base):
    fig, ax = plt.subplots(figsize=(7.1, 2.8))
    xs = [p[0] for p in serie]
    ys = [p[1] for p in serie]
    if fases.get("detenido_utc") and fases.get("reiniciado_utc"):
        inicio = (iso(fases["detenido_utc"]) - base).total_seconds()
        fin = (iso(fases["reiniciado_utc"]) - base).total_seconds()
        ax.axvspan(inicio, fin, color=VERDE, alpha=0.14, label="Consumidor detenido")
        ax.legend(fontsize=8, frameon=False, loc="upper left")
    ax.plot(xs, ys, color=AZUL, linewidth=1.6)
    ax.set_ylabel("IDs confirmados sin procesar", fontsize=9)
    ax.set_xlabel("Segundos desde la primera confirmación", fontsize=9)
    ax.grid(alpha=0.22)
    ax.set_axisbelow(True)
    ax.tick_params(labelsize=9)
    for lado in ("top", "right"):
        ax.spines[lado].set_visible(False)
    fig.tight_layout()
    fig.savefig(FIGURAS / archivo, dpi=180)
    plt.close(fig)
    print(f"  figuras/{archivo}")


# ------------------------------------------------------------ compilado ----

DOCUMENTOS = {
    "a3": ("a3", "INFB6074-Actividad-3-Big-Data.pdf"),
    "a4": ("a4", "INFB6074-Actividad-4-IA-local.pdf"),
    "a5": ("a5", "INFB6074-Actividad-5-IoT.pdf"),
    "anteproyecto": ("anteproyecto", "INFB6074-Anteproyecto.pdf"),
}


def compilar(clave):
    fuente, destino = DOCUMENTOS[clave]
    if not (FUENTE / f"{fuente}.tex").exists():
        print(f"  {fuente}.tex todavía no existe, se omite")
        return False
    for vuelta in (1, 2):   # dos pasadas para que cuadren las referencias
        proceso = subprocess.run(
            ["pdflatex", "-interaction=nonstopmode", "-halt-on-error", f"{fuente}.tex"],
            cwd=FUENTE, capture_output=True, encoding="utf-8", errors="replace")
        if proceso.returncode != 0:
            log = (FUENTE / f"{fuente}.log").read_text(encoding="utf-8", errors="replace")
            errores = [l for l in log.splitlines() if l.startswith("! ")]
            print(f"  FALLÓ {fuente}.tex en la pasada {vuelta}:")
            for linea in errores[:6]:
                print(f"    {linea}")
            return False
    shutil.copyfile(FUENTE / f"{fuente}.pdf", SALIDA / destino)
    paginas = len(re.findall(rb"/Type\s*/Page[^s]", (SALIDA / destino).read_bytes()))
    print(f"  {destino}: {paginas} páginas")
    return True


def main():
    argumentos = [a for a in sys.argv[1:] if not a.startswith("--")]
    solo_datos = "--solo-datos" in sys.argv
    objetivos = argumentos or list(DOCUMENTOS)

    for carpeta in (DATOS, FIGURAS, SALIDA):
        carpeta.mkdir(parents=True, exist_ok=True)

    generadores = {"a3": datos_a3, "a4": datos_a4, "a5": datos_a5}
    print("Leyendo evidencias y generando datos:")
    for clave, generar in generadores.items():
        if clave in objetivos:
            print(f" {clave}:")
            generar()

    if solo_datos:
        print("Sólo datos, no se compila.")
        return 0

    print("Compilando:")
    fallos = [c for c in objetivos if not compilar(c)]
    if fallos:
        print(f"Quedaron sin compilar: {', '.join(fallos)}")
        return 1
    print("Listo.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
