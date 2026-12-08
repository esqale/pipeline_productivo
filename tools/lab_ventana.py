"""Laboratorio 2019: entrenar con M-2 y corregir la probabilidad por la tasa de baja.

Dos preguntas sobre el mismo walk-forward de tools/lab_recetas.py (201906-201910,
receta base, 500 árboles, corte de 2,5%):

  1. Ventana. [M-4, M-3, M-2] contra [M-5, M-4, M-3]. M-2 ya tiene etiqueta el día
     que se procesa M, y hoy no se usa.
  2. Corrección por tasa. El modelo aprende la tasa de BAJA+2 de sus meses de
     entrenamiento. Si la del último mes conocido (M-2) es distinta, se mueven
     las probabilidades en esa proporción (en odds, igual que el desinflado).

La ventana vieja ya está en el cache de lab_recetas (base_<mes>_<semilla>.npy);
acá se entrena sólo la nueva, con las mismas 10 semillas, para comparar de a pares.

    LAB_CACHE=~/lab/cache uv run tools/lab_ventana.py entrenar
    LAB_CACHE=~/lab/cache uv run tools/lab_ventana.py evaluar
"""
import json
import sys
import time
from pathlib import Path

import lightgbm as lgb
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from src import config                                        # noqa: E402
from src.paso05_score import desinflar, sorteo                # noqa: E402
import lab_recetas as lr                                      # noqa: E402

NUEVA = (4, 3, 2)
SEMILLAS = lr.SEMILLAS[:10]
TASAS = lr.CACHE / "tasas.json"


def ruta(mes, s):
    return lr.CACHE / f"v432_{mes}_{s}.npy"


def entrenar():
    feats, clase, cols = lr.armar()
    tasas = {int(m): float((clase[(feats.foto_mes == m).to_numpy()] == "BAJA+2").mean())
             for m in sorted(feats.foto_mes.unique())}
    TASAS.write_text(json.dumps(tasas, indent=1))
    cli, mes_i = feats.numero_de_cliente.to_numpy(), feats.mes_idx.to_numpy()
    y = clase == "BAJA+2"
    t0 = time.time()
    for mes in lr.MESES_SCORE:
        train = [config.menos(mes, k) for k in NUEVA]
        es_train = feats.foto_mes.isin(train).to_numpy()
        x_score = feats.loc[(feats.foto_mes == mes).to_numpy(), cols]
        for s in SEMILLAS:
            if ruta(mes, s).exists():
                continue
            keep = es_train & (y | (sorteo(cli, mes_i, s) < config.RETENCION))
            m = lgb.train({**config.PARAMS_LGB, "seed": int(s)},
                          lgb.Dataset(feats.loc[keep, cols], label=y[keep].astype(int)),
                          num_boost_round=config.RONDAS)
            np.save(ruta(mes, s), m.predict(x_score).astype("float32")[None, :])
            print(f"[v432 {mes}] semilla {s} lista, {(time.time() - t0) / 60:.0f} min", flush=True)


def cargar(ventana, mes, sem):
    if ventana == NUEVA:
        return np.mean([np.load(ruta(mes, s))[0] for s in sem], axis=0)
    return lr.cargar("base", mes, sem)


def corregir(p, r_train, r_ref):
    """Mueve la probabilidad en la proporción entre la tasa reciente y la aprendida, en odds."""
    p = np.clip(p, 1e-12, 1 - 1e-12)
    f = (r_ref / (1 - r_ref)) / (r_train / (1 - r_train))
    o = f * p / (1 - p)
    return o / (1 + o)


def evaluar():
    tasas = {int(k): v for k, v in json.loads(TASAS.read_text()).items()}
    paga = {m: np.load(lr.CACHE / f"clase_{m}.npy") == "BAJA+2" for m in lr.MESES_SCORE}
    M = lambda x: f"{x / 1e6:8.1f} M"                                  # noqa: E731

    def mes(ventana, m, sem, corrige):
        p = desinflar(cargar(ventana, m, sem))
        if corrige:
            r_train = np.mean([tasas[config.menos(m, k)] for k in ventana])
            p = corregir(p, r_train, tasas[config.menos(m, 2)])
        e = p > config.UMBRAL
        return lr.ganancia(paga[m], e), int(e.sum())

    variantes = [("[M-5,M-4,M-3]  (hoy)", (5, 4, 3), False),
                 ("[M-4,M-3,M-2]", NUEVA, False),
                 ("[M-5,M-4,M-3] + corrección", (5, 4, 3), True),
                 ("[M-4,M-3,M-2] + corrección", NUEVA, True)]

    print("Tasa de BAJA+2 por mes:", {m: f"{100 * t:.3f}%" for m, t in tasas.items() if m <= 201910})
    print(f"\n1) 10 semillas, corte 2,5%, por mes (ganancia | envíos)")
    print(f"{'':30}" + "".join(f"{m:>22}" for m in lr.MESES_SCORE) + f"{'TOTAL':>12}")
    for nombre, v, c in variantes:
        r = [mes(v, m, SEMILLAS, c) for m in lr.MESES_SCORE]
        print(f"{nombre:30}" + "".join(f"{M(g)} {n:6d}     " for g, n in r) + f"{M(sum(g for g, _ in r))}")

    print("\n2) De a pares, dos grupos de 5 semillas (mismas semillas en las dos ventanas)")
    base = None
    for nombre, v, c in variantes:
        tot = [sum(mes(v, m, g, c)[0] for m in lr.MESES_SCORE) for g in (SEMILLAS[:5], SEMILLAS[5:])]
        if base is None:
            base = tot
        dif = [a - b for a, b in zip(tot, base)]
        print(f"{nombre:30} {M(tot[0])} {M(tot[1])}   diferencia contra hoy: {M(dif[0])} {M(dif[1])}")


if __name__ == "__main__":
    {"entrenar": entrenar, "evaluar": evaluar}[sys.argv[1]]()
