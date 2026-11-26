# Prueba 1 de INFB6074 · Francisco Alejandro Pinto Abraham

El caso de monitoreo térmico une los ejercicios de infraestructura. Las tres actividades se levantan en un solo proyecto Compose, con redes internas por práctica y volúmenes persistentes compartidos con las configuraciones individuales.

## Arranque unificado

Desde esta carpeta ejecuta `powershell -ExecutionPolicy Bypass -File .\iniciar.ps1`. Ese comando crea la configuración local si falta, conserva los volúmenes existentes, construye las imágenes, prepara Kafka y arranca todos los servicios. `docker compose ps` lista el proyecto `infb6074-prueba1`. Agrega `-Sensores` para mantener la captura de ambas temperaturas en esa terminal. Ctrl+C detiene la captura y `docker compose stop` detiene el proyecto.

- [Panel con temperaturas de HM y Mi PC](http://127.0.0.1:8501)
- [Open WebUI](http://127.0.0.1:3000)
- Desde `actividad-5-iot` inicia ambas mediciones con `.\.venv\Scripts\python.exe iot.py real --broker 127.0.0.1:19092 --duracion 0 --salida evidencias/pc-hm-en-vivo.jsonl`. El arranque con `-Sensores` también prepara el entorno local.
- Para repetir las corridas con este proyecto agrega `--unificado` a los scripts Python de A3 y A5. Para los scripts PowerShell de A4 usa `-Unificado`. Para la autenticación de A4 usa `docker compose run --rm -T cliente autenticacion` desde esta carpeta.

| Producto | Código, comandos y datos |
| --- | --- |
| Actividad 3 · Big Data | [MinIO, Spark y PostgreSQL](actividad-3-big-data/README.md) |
| Actividad 4 · IA local | [Ollama, Open WebUI y cliente](actividad-4-ia-local/README.md) |
| Actividad 5 · IoT | [HM, Mi PC, Kafka, consumidor y Streamlit](actividad-5-iot/README.md) |
| Anteproyecto | [Propuesta e hitos](informes/INFB6074-Anteproyecto.pdf) |

Los [informes para entrega](informes/) usan resultados medidos en las prácticas. El anteproyecto presenta una propuesta de integración y sus metas futuras. Ejecuta los experimentos de carga por separado para evitar competencia entre prácticas.

### Regenerar los informes

Los cuatro PDF se arman con `py -3.12 construir_informes.py`, que necesita Matplotlib, Pillow y una instalación de LaTeX con `pdflatex` en el `PATH`. El guion lee las evidencias de cada actividad, calcula lo que el informe afirma, lo deja como macros en `informes/fuente/datos/` y recién entonces compila. **Ninguna cifra de los informes está escrita a mano**: si una evidencia falta o no cuadra con lo que el texto va a afirmar, el guion falla con un `assert` antes de generar el PDF.

Las fuentes LaTeX están en [`informes/fuente/`](informes/fuente/). `utem.sty` define la identidad visual: los colores salen del logo institucional del propio enunciado (azul petróleo `#124E68` y verde `#1F7943`), muestreados del JPEG incrustado en `Prueba_N1_INFB6074.pdf`. Para rehacer sólo uno, pásale la clave: `py -3.12 construir_informes.py a5`. Con `--solo-datos` recalcula las cifras y las figuras sin compilar.

## Revisión contra la rúbrica

| Criterio | Evidencia verificable |
| --- | --- |
| A3 · Diseño | README con supuestos, volumen previsto, requisitos, diagrama y responsabilidades. |
| A3 · Implementación | `objetos.json` identifica objetos y tamaños. `consistencia.txt` verifica la muestra y nueve corridas en ambas tablas. `consultas.txt` registra dos consultas de negocio. |
| A3 · Experimentación | `mediciones.csv`, `recursos.jsonl`, `tiempos.png` y el informe documentan tres volúmenes, tres repeticiones y análisis de escalabilidad. |
| A3 · Reproducibilidad y defensa | Dockerfiles, Compose, scripts y guion de defensa en el README. |
| A4 · Diseño y funcionamiento | README, inventario, construcción de imagen, red y volúmenes. `interfaz.json` muestra tres consultas y `autenticacion.json` registra HTTP 200, 200, 401 y 401. |
| A4 · Experimentación y persistencia | Nueve muestras en `mediciones.csv`, recursos, gráfico e informe. `persistencia.json` compara los contenedores y volúmenes y registra HTTP 200 tras recrearlos. |
| A4 · Reproducibilidad | Compose, Dockerfile, cliente, dependencias y plantilla de configuración. |
| A5 · Diseño | README con diagrama, contrato, origen real y simulado, retención, listeners, grupo y política de offsets. |
| A5 · Implementación | `diagnostico-consumidor.json` y `hm-consumidor.json` trazan alerta, rechazo, procesamiento y temperatura real. Capturas `panel-pc-hm-1.png`, `panel-pc-hm-2.png` y `panel-pc-hm-vencido.png`. Los JSON `pc-hm-*.json*` permiten rastrear ambas lecturas. |
| A5 · Experimentación | Cuatro corridas de 60 s y una de recuperación en `mediciones.csv`. Los JSON por corrida y el contraste por ID reproducen cobertura y duplicados. `tasas.png`, `recuperacion.png` y `offsets-final.txt` documentan la prueba de falla. |
| A5 · Reproducibilidad | Compose, versiones, contrato y comandos de arranque, experimentación y detención. |
| Anteproyecto | Informe con problema, objetivos, arquitectura, métricas, validación, factibilidad y Gantt. |

Las evidencias completas están en el directorio de cada práctica. La pauta asigna pesos de consolidación de 30 %, 25 %, 30 % y 15 % a A3, A4, A5 y anteproyecto. La meta de nota es 6,6. La conversión del puntaje y la evaluación de la defensa dependen del docente.

## Uso de fuentes y herramientas

La pauta de la prueba y la documentación oficial enlazada en los README sustentan las decisiones. Se usó IA como apoyo para diseño, código, pruebas y redacción. Las salidas de Kafka, SSH, Spark, PostgreSQL y Ollama corresponden a ejecuciones del laboratorio. La prueba oral sigue el guion de la Actividad 3 y se apoya en su evidencia local.

[Configuración modular de Docker Compose](https://docs.docker.com/reference/compose-file/include/)
