"""Paso 03 · Feature engineering del mes nuevo.

Usa src/fe.py (la misma definición del experimento): columnas crudas + lag1, lag2, delta1, delta2,
calculados contra los meses anteriores que ya están en datos/historia/.
Escribe un parquet por variante en datos/features/<variante>/<yyyymm>.parquet.

Variantes (una por familia de estrategias):
  base       features del baseline
  delta_log  deltas de las columnas monetarias como slog(x_t) - slog(x_t-k) (ganador del experimento)

Owner: (completar)
"""
import logging

import duckdb

from . import config, fe

log = logging.getLogger("pipeline")

VARIANTES = {
    "base": {},
    "delta_log": {"transformacion": "delta_log"},
}


def run(ctx: config.Contexto) -> None:
    if not ctx.archivo_historia.exists():
        raise config.ErrorBloqueante(f"No está {ctx.archivo_historia.name} en la historia: falló la ingesta.")
    con = duckdb.connect()
    for nombre, opciones in VARIANTES.items():
        salida = config.FEATURES / nombre / f"{ctx.periodo}.parquet"
        salida.parent.mkdir(parents=True, exist_ok=True)
        rel = fe.features_mes(con, config.HISTORIA.as_posix(), ctx.periodo, **opciones)
        rel.write_parquet(salida.as_posix())
        filas = con.sql(f"SELECT count(*) FROM read_parquet('{salida.as_posix()}')").fetchall()[0][0]
        log.info("FE %-9s %d filas → %s", nombre, filas, salida.relative_to(config.RAIZ))
