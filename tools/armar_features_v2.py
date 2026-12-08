"""Arma el parquet de features del experimento (fe_v2) y deja escrito que entro.

Dos fases, porque la segunda necesita el resultado de la primera:

  1. Elegir las 30 variables crudas a las que se les agrega el percentil
     mensual. No se eligen a dedo: se entrena un modelo con la receta de
     produccion, se suma la importancia por ganancia de todas las variables
     derivadas de cada columna cruda, y se toman las 30 primeras. Queda
     escrito en json para que el experimento sea repetible.

  2. Construir el panel completo con fe_v2 y escribirlo.

La fase 1 usa el parquet VIEJO, que ya existe: no hay circularidad, la
importancia sale de la receta actual y lo unico que decide es a quien se le
mide el percentil.

    uv run tools/armar_features_v2.py
"""
import json
import os
import resource
import sys
import time
from pathlib import Path

import lightgbm as lgb
import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import fe_v2  # noqa: E402

PANEL = "/home/ds/datasets/panel_201901_202006.parquet"
VIEJO = "/home/ds/datasets/features_201901_202006.parquet"
OUT = "/home/ds/datasets/features_v2_201901_202006.parquet"
RANKS_JSON = "/home/ds/datasets/ranks_mensuales_v2.json"

N_RANKS = 30
SEMILLA = 800011
RETENCION = 0.2
RONDAS = 500
PARAMS = dict(objective="binary", learning_rate=0.027, num_leaves=31,
              min_data_in_leaf=200, feature_fraction=0.5, max_bin=255,
              verbosity=-1, num_threads=8)
TRAIN_IMPORTANCIA = [201905, 201906, 201907]
FUERA = ("clase_ternaria", "numero_de_cliente", "mes_idx", "foto_mes")


def ram():
    return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1048576


def sorteo(cli, mes_i, semilla):
    """El mismo sorteo que produccion: depende del contenido de la fila, no de su posicion."""
    u64 = np.uint64
    with np.errstate(over="ignore"):
        x = (cli.astype(u64) * u64(0x9E3779B97F4A7C15)
             ^ (mes_i.astype(u64) + u64(0x165667B19E3779F9))
             ^ (u64(int(semilla)) * u64(0xD6E8FEB86659FD93)))
        x ^= x >> u64(33); x *= u64(0xFF51AFD7ED558CCD)
        x ^= x >> u64(33); x *= u64(0xC4CEB9FE1A85EC53)
        x ^= x >> u64(33)
    return (x >> u64(11)).astype(np.float64) / float(1 << 53)


def base_de(nombre, bases):
    """A que columna cruda pertenece una variable derivada. El prefijo mas largo gana.

    Hace falta el mas largo porque hay nombres que son prefijo de otros:
    `mcaja_ahorro` y `mcaja_ahorro_dolares` existen los dos, y sin esta regla
    todas las derivadas de la segunda se le cargarian a la primera.
    """
    if nombre in bases:
        return nombre
    cand = [b for b in bases if nombre.startswith(b + "_")]
    return max(cand, key=len) if cand else None


def elegir_ranks(crudas):
    if os.path.exists(RANKS_JSON):
        d = json.load(open(RANKS_JSON))
        print("fase 1: ya estaba elegida -> %s" % RANKS_JSON, flush=True)
        return d["variables"]

    t = time.time()
    df = pd.read_parquet(VIEJO, filters=[("foto_mes", "in", TRAIN_IMPORTANCIA)])
    cols = [c for c in df.columns if c not in FUERA]
    y = (df.clase_ternaria.to_numpy() == "BAJA+2")
    keep = y | (sorteo(df.numero_de_cliente.to_numpy(), df.mes_idx.to_numpy(), SEMILLA) < RETENCION)
    m = lgb.train({**PARAMS, "seed": SEMILLA},
                  lgb.Dataset(df.loc[keep, cols], label=y[keep].astype(int)),
                  num_boost_round=RONDAS)
    imp = pd.Series(m.feature_importance("gain"), index=cols)
    del df

    bases = set(crudas)
    por_base = {}
    for nombre, v in imp.items():
        b = base_de(nombre, bases)
        if b:
            por_base[b] = por_base.get(b, 0.0) + float(v)
    orden = sorted(por_base, key=por_base.get, reverse=True)

    # Solo magnitudes: el percentil dentro del mes contesta "cuanto tiene este
    # cliente comparado con los demas", y eso no quiere decir nada sobre una
    # bandera ni sobre la edad.
    elegidas = [c for c in orden if fe_v2.es_magnitud(c)][:N_RANKS]

    json.dump({"generado_por": "tools/armar_features_v2.py fase 1",
               "regla": f"top {N_RANKS} columnas crudas por importancia de ganancia sumada "
                        f"sobre sus derivadas, entrenando {TRAIN_IMPORTANCIA} con la receta "
                        f"de produccion y semilla {SEMILLA}; solo magnitudes",
               "variables": elegidas,
               "importancia": {c: round(por_base[c], 1) for c in elegidas}},
              open(RANKS_JSON, "w"), indent=1)
    print("fase 1: %d variables elegidas en %.0fs -> %s" % (len(elegidas), time.time() - t,
                                                            RANKS_JSON), flush=True)
    print("  " + ", ".join(elegidas[:10]) + " ...", flush=True)
    return elegidas


def main():
    t0 = time.time()
    df = pd.read_parquet(PANEL)
    for c in df.columns:
        if c not in ("numero_de_cliente", "foto_mes", "clase_ternaria") and df[c].dtype.kind in "if":
            df[c] = df[c].astype("float32")
    crudas = [c for c in df.columns if c not in ("numero_de_cliente", "foto_mes", "clase_ternaria")]
    print("panel: %d filas x %d columnas | %.0fs | pico %.1f GB"
          % (len(df), df.shape[1], time.time() - t0, ram()), flush=True)

    ranks = elegir_ranks(crudas)

    t1 = time.time()
    feats = fe_v2.construir(df, ranks_mensuales=ranks)
    del df
    print("features v2: %.0fs | pico %.1f GB" % (time.time() - t1, ram()), flush=True)

    t2 = time.time()
    feats.to_parquet(OUT, compression="zstd", index=False)
    print("escrito: %d MB | %.0fs" % (os.path.getsize(OUT) / 1048576, time.time() - t2), flush=True)

    cols = fe_v2.columnas_modelo(feats)
    print("\n%d columnas para el modelo" % len(cols), flush=True)
    for pinta, cuenta in [("tc_", sum(c.startswith("tc_") for c in cols)),
                          ("_rkmes", sum(c.endswith("_rkmes") for c in cols)),
                          ("_tend4", sum(c.endswith("_tend4") for c in cols)),
                          ("_tend3", sum(c.endswith("_tend3") for c in cols))]:
        print("  %-8s %d" % (pinta, cuenta), flush=True)
    print("TOTAL %.1f minutos | pico %.1f GB" % ((time.time() - t0) / 60, ram()), flush=True)


if __name__ == "__main__":
    main()
