from contextlib import closing
from datetime import datetime, timezone
import sqlite3

import pandas as pd
import streamlit as st

st.set_page_config(page_title="Monitoreo térmico", layout="wide")
st.title("Monitoreo térmico")
st.caption("HM por SSH, PC por NVIDIA y sensores simulados · refresco cada 2 s")


@st.fragment(run_every="2s")
def render():
    try:
        with closing(sqlite3.connect("file:/datos/telemetria.db?mode=ro", uri=True)) as db:
            readings = {source: db.execute(
                "SELECT temperatura_c,cpu_pct,fecha_utc FROM eventos WHERE origen=? ORDER BY fecha_utc DESC LIMIT 1",
                (source,)).fetchone() for source in ("hm_ssh", "pc_gpu")}
            counts = db.execute("SELECT origen,COUNT(*),COALESCE(SUM(alerta),0) FROM eventos GROUP BY origen").fetchall()
            series = pd.read_sql_query("""SELECT fecha_utc, sensor, temperatura_c FROM (
              SELECT * FROM eventos ORDER BY fecha_utc DESC LIMIT 2000) ORDER BY fecha_utc""", db)
            alerts = pd.read_sql_query("SELECT fecha_utc,sensor,origen,temperatura_c FROM eventos WHERE alerta=1 ORDER BY fecha_utc DESC LIMIT 10", db)
    except sqlite3.OperationalError:
        st.info("Esperando que el consumidor inicie la base de datos.")
        return
    hm, pc, b, c = st.columns(4)
    for column, title, source in [(hm, "HM · temperatura CPU", "hm_ssh"),
                                   (pc, "Mi PC · temperatura GPU", "pc_gpu")]:
        last = readings[source]
        if last:
            age = (datetime.now(timezone.utc) - datetime.fromisoformat(last[2])).total_seconds()
            column.metric(title, f"{last[0]:.1f} °C",
                          "Lectura vencida" if age > 15 else f"Uso CPU {last[1]:.1f} %", delta_color="off")
            column.caption(last[2][:19].replace("T", " ") + " UTC")
        else:
            column.metric(title, "Sin lecturas")
    b.metric("Eventos únicos", sum(row[1] for row in counts))
    c.metric("Alertas desde 85 °C", sum(row[2] for row in counts))
    st.caption(" · ".join(f"{source}: {count} eventos" for source, count, _ in counts))
    if not series.empty:
        series["fecha_utc"] = pd.to_datetime(series["fecha_utc"], format="ISO8601", utc=True)
        st.line_chart(series, x="fecha_utc", y="temperatura_c", color="sensor", height=300)
    st.subheader("Alertas recientes")
    st.dataframe(alerts, hide_index=True)


render()
