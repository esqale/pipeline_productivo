from datetime import datetime
from pathlib import Path
import duckdb
import pandas as pd

def _tabla_html(df: pd.DataFrame, empty_msg: str = "Sin registros disponibles.") -> str:
    if df.empty:
        return f'<p class="muted">{empty_msg}</p>'
    return df.to_html(index=False, border=0, classes="data-table", na_rep="-")

def generar_dashboard(
    con: duckdb.DuckDBPyConnection,
    ruta_salida: str = "dashboards/reporte.html",
    limite_tiempo_seg: float = 900.0,
) -> Path:
    out_path = Path(ruta_salida)
    out_path.parent.mkdir(parents=True, exist_ok=True)

    tablas_existentes = {
        r[0]
        for r in con.execute(
            "SELECT table_name FROM information_schema.tables WHERE table_schema = 'main'"
        ).fetchall()
    }

    # 1. Meses procesados
    df_meses = (
        con.execute(
            """
            SELECT periodo, estado, ROUND(tiempo_total_seg, 2) AS tiempo_seg, hash_archivo
            FROM meses_procesados
            ORDER BY periodo
            """
        ).df()
        if "meses_procesados" in tablas_existentes
        else pd.DataFrame()
    )

    # 2. Tiempos por paso
    df_tiempos = (
        con.execute(
            """
            SELECT
                paso,
                COUNT(*) AS ejecuciones,
                ROUND(AVG(segundos), 3) AS prom_seg,
                ROUND(MAX(segundos), 3) AS max_seg,
                ROUND(SUM(segundos), 2) AS total_seg
            FROM tiempos
            GROUP BY paso
            ORDER BY paso
            """
        ).df()
        if "tiempos" in tablas_existentes
        else pd.DataFrame()
    )

    # 3. Ganancias esperada vs realizada
    df_ganancia = (
        con.execute(
            """
            SELECT
                periodo,
                estrategia,
                ROUND(ganancia_esperada, 0) AS ganancia_esperada,
                ROUND(ganancia_realizada, 0) AS ganancia_realizada,
                estado_realizada
            FROM ganancia
            ORDER BY periodo, estrategia
            """
        ).df()
        if "ganancia" in tablas_existentes
        else pd.DataFrame()
    )

    # 4. Resumen por estrategia (para seguimiento campeón-retador)
    df_estrategias = (
        con.execute(
            """
            SELECT
                estrategia,
                COUNT(*) AS periodos_evaluados,
                SUM(CASE WHEN estado_realizada = 'calculada' THEN 1 ELSE 0 END) AS periodos_maduros,
                ROUND(SUM(COALESCE(ganancia_realizada, 0)), 0) AS gan_realizada_acum,
                ROUND(AVG(CASE WHEN estado_realizada = 'calculada' THEN ganancia_realizada END), 0) AS gan_realizada_prom
            FROM ganancia
            GROUP BY estrategia
            ORDER BY gan_realizada_acum DESC
            """
        ).df()
        if "ganancia" in tablas_existentes
        else pd.DataFrame()
    )

    # 5. Alertas de calidad (si la tabla existe)
    df_calidad = (
        con.execute("SELECT * FROM calidad ORDER BY 1 DESC LIMIT 50").df()
        if "calidad" in tablas_existentes
        else pd.DataFrame()
    )

    # KPIs principales
    tiempo_total = float(df_meses["tiempo_seg"].sum()) if not df_meses.empty else 0.0
    pct_tiempo = min(100.0, (tiempo_total / limite_tiempo_seg) * 100.0) if limite_tiempo_seg > 0 else 0.0
    n_meses = len(df_meses)

    if not df_estrategias.empty:
        campeona = str(df_estrategias.iloc[0]["estrategia"])
        gan_acum = float(df_estrategias.iloc[0]["gan_realizada_acum"] or 0.0)
    else:
        campeona = "Sin datos"
        gan_acum = 0.0

    # Gráfico de barras CSS de ganancia realizada por período (estrategia campeona)
    barras_html = ""
    if not df_ganancia.empty:
        sub_camp = df_ganancia[df_ganancia["estrategia"] == campeona].copy()
        max_val = sub_camp["ganancia_realizada"].abs().max()
        max_val = float(max_val) if pd.notna(max_val) and max_val > 0 else 1.0
        for _, r in sub_camp.iterrows():
            val = r["ganancia_realizada"]
            estado = r["estado_realizada"]
            if pd.isna(val):
                ancho = 0
                etiqueta = "pendiente (ventana incompleta)"
                clase_bar = "bar-pending"
            else:
                ancho = max(4.0, (abs(float(val)) / max_val) * 100.0)
                etiqueta = f"${float(val):,.0f}"
                clase_bar = "bar-pos" if float(val) >= 0 else "bar-neg"
            barras_html += f"""
            <div class="bar-row">
                <div class="bar-label">{r['periodo']}</div>
                <div class="bar-track">
                    <div class="bar-fill {clase_bar}" style="width: {ancho:.1f}%;"></div>
                </div>
                <div class="bar-value">{etiqueta} <span class="badge">{estado}</span></div>
            </div>
            """

    ahora = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    html = f"""<!DOCTYPE html>
<html lang="es">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width, initial-scale=1" />
<title>Dashboard Pipeline Churn — Reporte Operativo</title>
<style>
  :root {{
    --bg: #0f172a;
    --card: #1e293b;
    --border: #334155;
    --text: #f8fafc;
    --muted: #94a3b8;
    --accent: #38bdf8;
    --ok: #22c55e;
    --warn: #f59e0b;
    --err: #ef4444;
  }}
  * {{ box-sizing: border-box; }}
  body {{
    margin: 0;
    padding: 24px;
    font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
    background: var(--bg);
    color: var(--text);
    line-height: 1.5;
  }}
  .container {{ max-width: 1180px; margin: 0 auto; }}
  header {{
    display: flex;
    justify-content: space-between;
    align-items: baseline;
    border-bottom: 1px solid var(--border);
    padding-bottom: 12px;
    margin-bottom: 24px;
  }}
  h1 {{ margin: 0; font-size: 1.5rem; }}
  h2 {{ margin: 0 0 12px 0; font-size: 1.1rem; color: var(--accent); }}
  .muted {{ color: var(--muted); font-size: 0.9rem; }}
  .kpis {{
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(220px, 1fr));
    gap: 16px;
    margin-bottom: 24px;
  }}
  .kpi-card, .panel {{
    background: var(--card);
    border: 1px solid var(--border);
    border-radius: 10px;
    padding: 16px;
  }}
  .kpi-title {{ font-size: 0.8rem; text-transform: uppercase; color: var(--muted); }}
  .kpi-value {{ font-size: 1.45rem; font-weight: 700; margin-top: 6px; }}
  .grid-2 {{
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(460px, 1fr));
    gap: 16px;
    margin-bottom: 20px;
  }}
  .panel {{ margin-bottom: 20px; overflow-x: auto; }}
  table.data-table {{ width: 100%; border-collapse: collapse; font-size: 0.88rem; }}
  table.data-table th, table.data-table td {{
    text-align: left;
    padding: 8px 10px;
    border-bottom: 1px solid var(--border);
  }}
  table.data-table th {{ color: var(--muted); font-weight: 600; }}
  .bar-row {{ display: flex; align-items: center; gap: 12px; margin-bottom: 10px; }}
  .bar-label {{ width: 70px; font-weight: 600; font-size: 0.9rem; }}
  .bar-track {{ flex: 1; background: #0f172a; height: 18px; border-radius: 6px; overflow: hidden; }}
  .bar-fill {{ height: 100%; border-radius: 6px; }}
  .bar-pos {{ background: var(--ok); }}
  .bar-neg {{ background: var(--err); }}
  .bar-pending {{ background: var(--warn); }}
  .bar-value {{ width: 230px; font-size: 0.85rem; text-align: right; }}
  .badge {{
    display: inline-block;
    padding: 1px 6px;
    border-radius: 4px;
    font-size: 0.75rem;
    background: #334155;
    color: var(--text);
  }}
</style>
</head>
<body>
<div class="container">
  <header>
    <h1>Pipeline Churn — Reporte Operativo (v1)</h1>
    <span class="muted">Generado: {ahora} | Fuente: db/pipeline.duckdb</span>
  </header>

  <section class="kpis">
    <div class="kpi-card">
      <div class="kpi-title">Meses Procesados</div>
      <div class="kpi-value">{n_meses}</div>
    </div>
    <div class="kpi-card">
      <div class="kpi-title">Tiempo Total vs. SLA (15 min)</div>
      <div class="kpi-value">{tiempo_total:.1f}s <span class="muted">({pct_tiempo:.1f}%)</span></div>
    </div>
    <div class="kpi-card">
      <div class="kpi-title">Estrategia Líder</div>
      <div class="kpi-value">{campeona}</div>
    </div>
    <div class="kpi-card">
      <div class="kpi-title">Ganancia Realizada Acumulada</div>
      <div class="kpi-value">${gan_acum:,.0f}</div>
    </div>
  </section>

  <section class="panel">
    <h2>Evolución de Ganancia Realizada ({campeona})</h2>
    {barras_html if barras_html else '<p class="muted">Sin datos de ganancia aún.</p>'}
  </section>

  <div class="grid-2">
    <section class="panel">
      <h2>Ranking de Estrategias (Campeón–Retador)</h2>
      {_tabla_html(df_estrategias, "Sin estrategias registradas.")}
    </section>
    <section class="panel">
      <h2>Rendimiento por Paso</h2>
      {_tabla_html(df_tiempos, "Sin métricas de tiempo registradas.")}
    </section>
  </div>

  <section class="panel">
    <h2>Detalle Mensual de Ganancia (Esperada vs. Realizada)</h2>
    {_tabla_html(df_ganancia, "Sin registros en tabla ganancia.")}
  </section>

  <section class="panel">
    <h2>Historial de Ejecución por Período</h2>
    {_tabla_html(df_meses, "Sin períodos procesados.")}
  </section>

  <section class="panel">
    <h2>Chequeos de Calidad</h2>
    {_tabla_html(df_calidad, "No se encontraron alertas o tabla calidad vacía.")}
  </section>
</div>
</body>
</html>
"""
    out_path.write_text(html, encoding="utf-8")
    print(f"Dashboard generado en {out_path}")
    return out_path

if __name__ == "__main__":
    conexion = duckdb.connect("db/pipeline.duckdb")
    generar_dashboard(conexion)
