"""E2 con más meses de entrenamiento: ¿gana en 2020 contra E1 y contra el E2 actual?

  E2 actual   entrenado en 201907-201909, k congelado elegido en 201910 (modelos/e2_estatico)
  E2 largo    entrenado en 201903-201909, k congelado elegido en 201910

Todo lo demás igual: semillas, rondas, undersampling e hiperparámetros de config.py,
y el mismo código de entrenamiento de paso05. Arranca en 201903 y no en 201901
porque la historia empieza en 201901 y las variables miran hasta 2 meses atrás:
en 201901 y 201902 los lags quedan vacíos, cosa que en producción nunca pasa.

E1 no se reentrena: se leen sus scores de 2020 de la base del pipeline.

No toca nada del pipeline: lee la historia, la base y el E2 guardado, y escribe
sólo en LAB_CACHE (por defecto ~/lab/e2v).

    uv run tools/lab_e2_ventana.py entrenar
    uv run tools/lab_e2_ventana.py puntuar
    uv run tools/lab_e2_ventana.py evaluar
"""
import json
import os
import sys
import time
from pathlib import Path

import duckdb
import lightgbm as lgb
import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from src import config, fe                                    # noqa: E402
from src import paso05_score as p5                            # noqa: E402

CACHE = Path(os.environ.get("LAB_CACHE", Path.home() / "lab" / "e2v"))
LARGO_DIR = CACHE / "e2_largo"
TRAIN_LARGO = [201903, 201904, 201905, 201906, 201907, 201908, 201909]
MESES = [202001, 202002, 202003, 202004, 202005, 202006]


def _feats(desde, hasta):
    meses, m = [], desde
    while m <= hasta:
        meses.append(m)
        m = config.menos(m, -1)
    panel = pd.concat([pd.read_parquet(config.HISTORIA / f"{x}.parquet") for x in meses],
                      ignore_index=True)
    return fe.construir(panel, verbose=False)


def _cargar(d):
    info = json.loads((d / "meta.json").read_text())
    return [lgb.Booster(model_file=str(d / f"{s}.txt")) for s in info["semillas"]], info


def entrenar():
    if (LARGO_DIR / "meta.json").exists():
        print(f"Ya existe {LARGO_DIR}")
        return
    t = time.time()
    feats = _feats(201901, p5.E2_VALID)
    cols = fe.columnas_modelo(feats)
    print(f"features: {len(feats)} filas, {len(cols)} columnas, {time.time() - t:.0f}s", flush=True)
    modelos = p5._entrenar(feats, TRAIN_LARGO, cols, config.SEMILLAS)
    val = (feats.foto_mes == p5.E2_VALID).to_numpy()
    k = p5._curva_k(p5.baja2(feats, [p5.E2_VALID])[val], p5._predecir(modelos, feats.loc[val, cols]))
    LARGO_DIR.mkdir(parents=True, exist_ok=True)
    for s, m in zip(config.SEMILLAS, modelos):
        m.save_model(str(LARGO_DIR / f"{s}.txt"))
    (LARGO_DIR / "meta.json").write_text(json.dumps(
        {"semillas": list(config.SEMILLAS), "k": k, "cols": cols, "train": TRAIN_LARGO,
         "valid": p5.E2_VALID, "rondas": config.RONDAS}, indent=1))
    print(f"E2 largo entrenado: k={k}, {time.time() - t:.0f}s", flush=True)


def puntuar():
    actual, ia = _cargar(p5.E2_DIR)
    largo, il = _cargar(LARGO_DIR)
    for mes in MESES:
        dest = CACHE / f"scores_{mes}.parquet"
        if dest.exists():
            continue
        t = time.time()
        feats = _feats(config.menos(mes, config.MESES_HISTORIA_FE - 1), mes)
        hoy = (feats.foto_mes == mes).to_numpy()
        pd.DataFrame({"numero_de_cliente": feats.numero_de_cliente.to_numpy()[hoy],
                      "p_actual": p5._predecir(actual, feats.loc[hoy, ia["cols"]]),
                      "p_largo": p5._predecir(largo, feats.loc[hoy, il["cols"]])}).to_parquet(dest)
        print(f"{mes} puntuado en {time.time() - t:.0f}s", flush=True)


def _auc(y, p):
    r = pd.Series(p).rank().to_numpy()
    n1 = y.sum()
    return (r[y].sum() - n1 * (n1 + 1) / 2) / (n1 * (len(y) - n1))


def _top(p, k):
    e = np.zeros(len(p), bool)
    e[np.argsort(-p, kind="stable")[:k]] = True
    return e


def evaluar():
    k_act = json.loads((p5.E2_DIR / "meta.json").read_text())["k"]
    k_lar = json.loads((LARGO_DIR / "meta.json").read_text())["k"]
    con = duckdb.connect(str(config.DB), read_only=True)
    ultimo = max(int(p.stem) for p in config.HISTORIA.glob("*.parquet"))
    M = lambda x: f"{x / 1e6:7.1f} M"                                  # noqa: E731
    gan, filas, control = {}, [], []
    for mes in MESES:
        s = pd.read_parquet(CACHE / f"scores_{mes}.parquet").set_index("numero_de_cliente")
        db = con.execute(f"SELECT estrategia, numero_de_cliente, probabilidad, enviar FROM scores "
                         f"WHERE periodo = {mes}").df()
        e1 = db[db.estrategia == p5.E1].set_index("numero_de_cliente").loc[s.index]
        e2db = db[db.estrategia == p5.E2].set_index("numero_de_cliente").loc[s.index]
        control.append(float(np.abs(e2db.probabilidad.to_numpy() - s.p_actual.to_numpy()).max()))
        v = {"E1": (e1.probabilidad.to_numpy(), e1.enviar.to_numpy() == 1),
             "E2 actual": (s.p_actual.to_numpy(), _top(s.p_actual.to_numpy(), k_act)),
             "E2 largo": (s.p_largo.to_numpy(), _top(s.p_largo.to_numpy(), k_lar))}
        fila = {"mes": mes}
        cerrado = config.menos(mes, -2) <= ultimo
        if cerrado:
            cli = s.index.to_numpy()
            paga = (np.isin(cli, list(p5._clientes(config.menos(mes, -1))))
                    & ~np.isin(cli, list(p5._clientes(config.menos(mes, -2)))))
        for nombre, (p, e) in v.items():
            fila[nombre] = {"prob": float(p.mean()), "env": int(e.sum())}
            if cerrado:
                ac = int((paga & e).sum())
                g = config.GANANCIA_ACIERTO * ac - config.COSTO_ESTIMULO * (int(e.sum()) - ac)
                fila[nombre].update(g=g, auc=_auc(paga, p))
                gan[nombre] = gan.get(nombre, 0) + g
        filas.append(fila)

    print(f"k congelado: E2 actual {k_act}, E2 largo {k_lar}")
    print(f"control: E2 actual recalculado contra la base, diferencia máxima {max(control):.2e}\n")
    nombres = ["E1", "E2 actual", "E2 largo"]
    print("Ganancia (envíos) en los meses cerrados")
    for n in nombres:
        print(f"  {n:10}" + "".join(f"  {f['mes']}: {M(f[n]['g'])} ({f[n]['env']})"
                                    for f in filas if "g" in f[n]) + f"   TOTAL {M(gan[n])}")
    print("\nAUC")
    for n in nombres:
        print(f"  {n:10}" + "".join(f"  {f['mes']}: {f[n]['auc']:.4f}" for f in filas if "auc" in f[n]))
    print("\nProbabilidad media (y veces la mediana de los meses anteriores de 2020)")
    for n in nombres:
        ps = [f[n]["prob"] for f in filas]
        txt = "".join(f"  {f['mes']}: {p:.2%}" + (f" ({p / np.median(ps[:i]):.1f}x)" if i else "")
                      for i, (f, p) in enumerate(zip(filas, ps)))
        print(f"  {n:10}{txt}")


if __name__ == "__main__":
    {"entrenar": entrenar, "puntuar": puntuar, "evaluar": evaluar}[sys.argv[1]]()
