"""Laboratorio 2019: semillas, rondas y BAJA+1 con peso, sobre la receta de producción.

Usa el código de producción tal cual (src/fe.py, el sorteo y el desinflado de
paso05, config.PARAMS_LGB), así que la receta `base` es exactamente la que
corre el pipeline. Lee la historia 2019 de `datos/historia/` en modo lectura.

Walk-forward de siempre: se puntúan 201906..201910 y cada mes entrena con
[M-5, M-4, M-3]. 2020 no se toca.

Recetas
  base    BAJA+2 contra el resto. Se entrena con RONDAS_MAX árboles y se guarda
          la predicción cada 100: los primeros 500 árboles de un modelo de
          1000 son idénticos a un modelo de 500 (sin early stopping), así que
          un solo entrenamiento da toda la curva de rondas.
  b1w02   BAJA+1 también positivo, con peso 0,2.
  b1w05   BAJA+1 también positivo, con peso 0,5.

Cada predicción se guarda por semilla en CACHE, así una corrida cortada sigue
donde quedó y la evaluación se puede correr mientras entrena.

    uv run tools/lab_recetas.py entrenar       # en la VM, horas
    uv run tools/lab_recetas.py evaluar        # en cualquier momento
"""
import os
import sys
import time
from pathlib import Path

import lightgbm as lgb
import numpy as np
import pandas as pd

RAIZ = Path(os.environ.get("PIPELINE", Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(RAIZ))
from src import config, fe                                    # noqa: E402
from src.paso05_score import desinflar, sorteo                # noqa: E402

CACHE = Path(os.environ.get("LAB_CACHE", Path.home() / "lab" / "cache"))
MESES_SCORE = [201906, 201907, 201908, 201909, 201910]
MESES_PANEL = [201901 + i for i in range(12)]                 # hasta 201912: etiqueta de 201910
RONDAS_MAX = 1000
CORTES = list(range(100, RONDAS_MAX + 1, 100))

SEMILLAS = (800011, 800029, 800053, 800077, 800101,           # las 5 de producción
            800113, 800131, 800159, 800173, 800189,
            800201, 800221, 800239, 800251, 800267,
            800281, 800303, 800317, 800339, 800357,
            800371, 800387, 800399, 800417, 800429,
            800443, 800461, 800471, 800483, 800497)

# La ventana con la que se corrio el laboratorio del 08/12. Fija a proposito: si
# config.VENTANA_TRAIN cambia, el cache viejo tiene que seguir significando lo mismo.
VENTANA = (5, 4, 3)

RECETAS = {"base": None, "b1w02": 0.2, "b1w05": 0.5}

# Por tandas, para tener resultados parciales útiles cuanto antes.
TANDAS = [("base", 0, 10), ("b1w05", 0, 10), ("b1w02", 0, 10),
          ("base", 10, 20), ("b1w05", 10, 20), ("b1w02", 10, 20),
          ("base", 20, 30)]


# ------------------------------------------------------------------ datos
def armar():
    t = time.time()
    partes = [pd.read_parquet(config.HISTORIA / f"{m}.parquet") for m in MESES_PANEL]
    panel = pd.concat(partes, ignore_index=True)
    del partes
    presentes = {m: set(panel.numero_de_cliente[panel.foto_mes == m]) for m in MESES_PANEL}
    feats = fe.construir(panel, verbose=False)
    del panel
    feats = feats[feats.foto_mes <= MESES_SCORE[-1]].reset_index(drop=True)

    clase = np.full(len(feats), "CONTINUA", dtype="U8")
    cli = feats.numero_de_cliente.to_numpy()
    for m in sorted(feats.foto_mes.unique()):
        fila = (feats.foto_mes == m).to_numpy()
        en1 = np.isin(cli, list(presentes[config.menos(m, -1)]))
        en2 = np.isin(cli, list(presentes[config.menos(m, -2)]))
        clase[fila & ~en1] = "BAJA+1"
        clase[fila & en1 & ~en2] = "BAJA+2"
    cols = fe.columnas_modelo(feats)
    print(f"features: {len(feats)} filas x {len(cols)} variables en {time.time()-t:.0f}s", flush=True)
    return feats, clase, cols


def ruta(receta, mes, s):
    return CACHE / f"{receta}_{mes}_{s}.npy"


# ------------------------------------------------------------------ entrenar
def entrenar():
    CACHE.mkdir(parents=True, exist_ok=True)
    feats, clase, cols = armar()
    cli, mes_i = feats.numero_de_cliente.to_numpy(), feats.mes_idx.to_numpy()
    t_total = time.time()
    for receta, a, b in TANDAS:
        w = RECETAS[receta]
        rondas = RONDAS_MAX if receta == "base" else config.RONDAS
        y = np.isin(clase, ["BAJA+1", "BAJA+2"]) if w else (clase == "BAJA+2")
        peso = np.where(clase == "BAJA+1", w, 1.0) if w else None
        for mes in MESES_SCORE:
            train = [config.menos(mes, k) for k in VENTANA]
            es_train = feats.foto_mes.isin(train).to_numpy()
            es_score = (feats.foto_mes == mes).to_numpy()
            np.save(CACHE / f"clase_{mes}.npy", clase[es_score])
            x_score = None
            for s in SEMILLAS[a:b]:
                if ruta(receta, mes, s).exists():
                    continue
                if x_score is None:
                    x_score = feats.loc[es_score, cols]
                t = time.time()
                keep = es_train & (y | (sorteo(cli, mes_i, s) < config.RETENCION))
                m = lgb.train({**config.PARAMS_LGB, "seed": int(s)},
                              lgb.Dataset(feats.loc[keep, cols], label=y[keep].astype(int),
                                          weight=None if peso is None else peso[keep]),
                              num_boost_round=rondas)
                t_tr = time.time() - t
                if receta == "base":
                    # margen crudo por tramos de 100 árboles, acumulado: cuesta lo
                    # mismo que una sola predicción completa
                    tramos = [m.predict(x_score, start_iteration=i, num_iteration=100, raw_score=True)
                              for i in range(0, RONDAS_MAX, 100)]
                    crudo = np.cumsum(tramos, axis=0)
                    p = 1.0 / (1.0 + np.exp(-crudo))
                else:
                    p = m.predict(x_score)[None, :]
                np.save(ruta(receta, mes, s), p.astype("float32"))
                print(f"[{receta} {mes}] semilla {s}: entrena {t_tr:.0f}s, total {time.time()-t:.0f}s "
                      f"({int(keep.sum())} filas)", flush=True)
        print(f"=== tanda {receta} {a+1}-{b} lista, {(time.time()-t_total)/60:.0f} min acumulados", flush=True)


# ------------------------------------------------------------------ evaluar
def ganancia(paga, enviar):
    ac = int((paga & enviar).sum())
    return config.GANANCIA_ACIERTO * ac - config.COSTO_ESTIMULO * (int(enviar.sum()) - ac)


def topk(paga, prob, k):
    orden = np.argsort(-prob, kind="stable")[:k]
    return ganancia(paga[orden], np.ones(len(orden), bool))


def auc(prob, paga):
    r = pd.Series(prob).rank().to_numpy()
    n1, n0 = paga.sum(), (~paga).sum()
    return (r[paga].sum() - n1 * (n1 + 1) / 2) / (n1 * n0)


def cargar(receta, mes, semillas, corte=None):
    """Probabilidad cruda promediada de esas semillas; None si falta alguna."""
    ps = []
    for s in semillas:
        r = ruta(receta, mes, s)
        if not r.exists():
            return None
        a = np.load(r)
        ps.append(a[CORTES.index(corte if corte else config.RONDAS)] if receta == "base" else a[0])
    return np.mean(ps, axis=0)


def grupos(n, hasta):
    return [SEMILLAS[i:i + n] for i in range(0, hasta - n + 1, n)]


def disponibles(receta):
    n = 0
    for s in SEMILLAS:
        if all(ruta(receta, m, s).exists() for m in MESES_SCORE):
            n += 1
        else:
            break
    return n


def evaluar():
    M = lambda x: f"{x/1e6:8.1f} M"                                   # noqa: E731
    clases = {m: np.load(CACHE / f"clase_{m}.npy") for m in MESES_SCORE}
    paga = {m: clases[m] == "BAJA+2" for m in MESES_SCORE}
    hay = {r: disponibles(r) for r in RECETAS}
    print("semillas completas (los 5 meses):", hay)

    def total(receta, sem, corte=None, k_de=None):
        g = gi = env = 0
        for m in MESES_SCORE:
            p = desinflar(cargar(receta, m, sem, corte))
            e = p > config.UMBRAL
            g += ganancia(paga[m], e)
            env += int(e.sum())
            if k_de is not None:
                gi += topk(paga[m], p, k_de[m])
        return g, gi, env

    def k_base(sem):
        return {m: int((desinflar(cargar("base", m, sem)) > config.UMBRAL).sum()) for m in MESES_SCORE}

    print("\n1) SEMILLAS (base, 500 árboles, corte propio 2,5%): grupos que no comparten semillas")
    for n in (5, 10, 15, 20, 30):
        gs = grupos(n, hay["base"])
        if not gs:
            continue
        v = [total("base", g)[0] for g in gs]
        d = f"desvío {M(np.std(v, ddof=1))}" if len(v) > 1 else ""
        print(f"  {n:2d} semillas x {len(v)} grupos: media {M(np.mean(v))}  "
              f"[{M(min(v))} .. {M(max(v))}] {d}")

    print("\n2) RONDAS (base, corte propio 2,5%), media de grupos de 10 semillas")
    gs = grupos(10, hay["base"]) or grupos(5, hay["base"])
    if gs:
        print(f"  ({len(gs)} grupos de {len(gs[0])})")
        for c in CORTES:
            v = [total("base", g, c) for g in gs]
            a = np.mean([auc(desinflar(cargar("base", m, g, c)), paga[m]) for g in gs for m in MESES_SCORE])
            print(f"  {c:5d} árboles: {M(np.mean([x[0] for x in v]))}  envíos {np.mean([x[2] for x in v]):8.0f}"
                  f"  AUC {a:.4f}")

    for r in ("b1w02", "b1w05"):
        n = min(hay[r], hay["base"])
        gs = grupos(5, n)
        if not gs:
            continue
        print(f"\n3) {r} contra base, de a pares de grupos de 5 (mismas semillas)")
        dif_p, dif_i = [], []
        for g in gs:
            kb = k_base(g)
            gb = total("base", g)[0]
            gr, gri, envr = total(r, g, k_de=kb)
            dif_p.append(gr - gb)
            dif_i.append(gri - gb)
            print(f"  semillas {g[0]}..: base {M(gb)} | {r} corte propio {M(gr)} ({M(gr-gb)}), "
                  f"envía {envr} vs {sum(kb.values())} | {r} ordenando con k de base {M(gri)} ({M(gri-gb)})")
        print(f"  diferencia media: corte propio {M(np.mean(dif_p))}, con k de base {M(np.mean(dif_i))}"
              + (f" (desvío {M(np.std(dif_i, ddof=1))})" if len(dif_i) > 1 else ""))


if __name__ == "__main__":
    {"entrenar": entrenar, "evaluar": evaluar}[sys.argv[1]]()
