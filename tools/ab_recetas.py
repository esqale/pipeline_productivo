"""A/B de recetas: la de produccion contra la que suma lo que los ajenos midieron.

Esquema: el walk-forward de 2019 de siempre (`tools/lab2019.py`), cinco meses
de evaluacion, entrenando [M-5, M-4, M-3]. No se toca 2020: la consigna lo
reserva para la corrida en vivo, y la etiqueta de 201911 ya necesita 202001.

Las recetas
-----------
  base        exactamente produccion: 1.280 variables, BAJA+2 contra el resto
              sin pesos, corte deducido en 2,5%.
  v2          el mismo modelo con el FE de `tools/fe_v2.py`: Visa+Master
              combinadas, percentil mensual, tendencia de 4 meses y la familia
              Finiciomora contra la moda del mes.
  v2_b1w*     v2 y ademas BAJA+1 entrando como positivo con peso. Es el
              hallazgo con mas respaldo de la tanda ajena (dos grupos
              independientes, +8 M el salto mas grande) y el que mas nos
              incomoda, porque rompe la probabilidad honesta de la que depende
              el corte deducido.

Como se mide, que es la mitad del experimento
---------------------------------------------
Cada receta se reporta de tres formas, porque mezclarlas es como se cree en
mejoras que no existen (la leccion del grupo de Ensambles: una variante que
elige mandar mas clientes "gana" 6,7 M, y a igual cantidad de envios empata):

  corte propio   cada receta corta donde su propia regla dice. Es lo que
                 pasaria en produccion, y mezcla dos efectos.
  igual envios   todas mandan exactamente la cantidad que mando `base` ese
                 mes. Aisla "ordena mejor" de "manda mas".
  k optimo       el techo de esa receta con el k perfecto del mes. Dice si lo
                 que falla es el orden o el lugar del corte.

Y se reporta el desvio entre semillas individuales, porque es la vara: una
mejora mas chica que ese desvio no es una mejora. Los ajenos midieron 3,41 M
solo por cambiar la semilla; no vamos a declarar ganador a nadie por menos.

    uv run tools/ab_recetas.py                 # todas
    uv run tools/ab_recetas.py --solo base,v2  # algunas
"""
import json
import os
import sys
import time
from pathlib import Path

import lightgbm as lgb
import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import lab2019 as lab  # noqa: E402

VIEJO = "/home/ds/datasets/features_201901_202006.parquet"
NUEVO = "/home/ds/datasets/features_v2_201901_202006.parquet"
CACHE = "/home/ds/modelo/ab_recetas"
SALIDA = "/home/ds/pipeline_productivo/ab_recetas"

# Las cinco primeras son las de produccion, y van primero a proposito: asi el
# ensamble de 5 de este experimento es, fila por fila, el de produccion.
SEMILLAS = (800011, 800029, 800053, 800077, 800101,
            800113, 800131, 800159, 800173, 800189,
            800201, 800221, 800239, 800251, 800267,
            800281, 800303, 800317, 800339, 800357)

RECETAS = {
    "base":     dict(feats=VIEJO, peso_baja1=None, n_sem=20),
    "v2":       dict(feats=NUEVO, peso_baja1=None, n_sem=20),
    "v2_b1w02": dict(feats=NUEVO, peso_baja1=0.2, n_sem=5),
    # 20 semillas y no 5: con 5 el +25,3 M quedaba medido contra UN grupo de
    # base, que resulto ser el peor de cuatro. Ver tools/confirmar_baja1.py.
    "v2_b1w05": dict(feats=NUEVO, peso_baja1=0.5, n_sem=20),
}

CORTES_ENSAMBLE = (1, 5, 10, 20)


# ---------------------------------------------------------------- metricas
def auc(prob, paga) -> float:
    """AUC por rangos (Mann-Whitney), con empates promediados. Sin sklearn.

    Va al reporte, no a las decisiones: tres grupos distintos midieron que el
    AUC de validacion no predice la ganancia de test (correlacion 0,42). Esta
    para mostrar cuando una receta ordena mejor y gana menos, que es
    exactamente lo que nos paso con Optuna.
    """
    prob, paga = np.asarray(prob, dtype="float64"), np.asarray(paga).astype(bool)
    n1, n0 = int(paga.sum()), int((~paga).sum())
    if n1 == 0 or n0 == 0:
        return float("nan")
    r = pd.Series(prob).rank(method="average").to_numpy()
    return float((r[paga].sum() - n1 * (n1 + 1) / 2) / (n1 * n0))


def ganancia_topk(paga, prob, k) -> float:
    """Ganancia mandando a los k clientes de probabilidad mas alta."""
    orden = np.argsort(-np.asarray(prob), kind="stable")[:int(k)]
    aciertos = int(np.asarray(paga)[orden].sum())
    return float(lab.GANANCIA_ACIERTO * aciertos - lab.COSTO_ESTIMULO * (len(orden) - aciertos))


def k_optimo(paga, prob) -> tuple:
    orden = np.argsort(-np.asarray(prob), kind="stable")
    acum = np.cumsum(np.where(np.asarray(paga)[orden],
                              lab.GANANCIA_ACIERTO, -lab.COSTO_ESTIMULO))
    i = int(np.argmax(acum))
    return i + 1, float(acum[i])


# ---------------------------------------------------------------- entrenamiento
def predicciones(receta, nombre, mes, train, semillas):
    """Prediccion CRUDA de cada semilla para `mes`. Cachea por semilla en disco.

    Cruda y no desinflada: desinflar es una transformacion monotona, asi que no
    cambia el orden ni el k optimo, y guardando el crudo se puede volver a
    desinflar con otra retencion sin reentrenar.
    """
    os.makedirs(CACHE, exist_ok=True)
    df = None
    out, clase = [], None
    for s in semillas:
        ruta = f"{CACHE}/{nombre}_{mes}_{s}.npy"
        if os.path.exists(ruta) and os.path.exists(f"{CACHE}/{nombre}_{mes}_clase.npy"):
            out.append(np.load(ruta))
            continue
        if df is None:
            t = time.time()
            df = pd.read_parquet(receta["feats"],
                                 filters=[("foto_mes", "in", sorted(set(train) | {mes}))])
            cols = [c for c in df.columns if c not in lab.FUERA]
            es_train = df.foto_mes.isin(train).to_numpy()
            es_score = (df.foto_mes == mes).to_numpy()
            cl = df.clase_ternaria.to_numpy()
            np.save(f"{CACHE}/{nombre}_{mes}_clase.npy", cl[es_score].astype("U8"))
            cli, mes_i = df.numero_de_cliente.to_numpy(), df.mes_idx.to_numpy()
            # Con peso, BAJA+1 pasa a ser positivo con etiqueta 1 y peso w; sin
            # peso es un negativo mas, porque no paga nada.
            w = receta["peso_baja1"]
            y = np.isin(cl, ["BAJA+1", "BAJA+2"]) if w else (cl == "BAJA+2")
            peso = np.where(cl == "BAJA+1", w, 1.0) if w else None
            print(f"    [{nombre} {mes}] cargado {len(df)} filas x {len(cols)} cols "
                  f"en {time.time()-t:.0f}s", flush=True)
        t = time.time()
        keep = es_train & (y | (lab.sorteo(cli, mes_i, s) < lab.RETENCION))
        ds = lgb.Dataset(df.loc[keep, cols], label=y[keep].astype(int),
                         weight=None if peso is None else peso[keep])
        m = lgb.train({**lab.PARAMS, "seed": int(s)}, ds, num_boost_round=lab.RONDAS)
        p = m.predict(df.loc[es_score, cols]).astype("float32")
        np.save(ruta, p)
        out.append(p)
        print(f"    [{nombre} {mes}] semilla {s}  {time.time()-t:.0f}s "
              f"({int(keep.sum())} filas, {int(y[keep].sum())} positivos)", flush=True)
    clase = np.load(f"{CACHE}/{nombre}_{mes}_clase.npy")
    return clase, out


def correr(nombres):
    lab.verificar(lab.MESES_SCORE, *[v for _, v in lab.esquema()])
    guardado = {}
    for nombre in nombres:
        receta = RECETAS[nombre]
        if not os.path.exists(receta["feats"]):
            raise SystemExit(f"falta el parquet de '{nombre}': {receta['feats']}")
        semillas = SEMILLAS[:receta["n_sem"]]
        print(f"\n=== {nombre}  ({len(semillas)} semillas, "
              f"peso BAJA+1 = {receta['peso_baja1']}) ===", flush=True)
        t0 = time.time()
        for mes, train in lab.esquema():
            clase, ps = predicciones(receta, nombre, mes, train, semillas)
            guardado[(nombre, mes)] = (clase, ps)
        print(f"=== {nombre} listo en {(time.time()-t0)/60:.1f} min ===", flush=True)
    return guardado


# ---------------------------------------------------------------- reporte
def evaluar(guardado, nombres):
    """Arma las filas de detalle. `base` tiene que estar para el 'igual envios'."""
    k_base = {}
    if "base" in nombres:
        for mes, _ in lab.esquema():
            clase, ps = guardado[("base", mes)]
            prob = lab.desinflar(np.mean(ps[:5], axis=0))
            k_base[mes] = int((prob > lab.EQUILIBRIO).sum())

    filas = []
    for nombre in nombres:
        for mes, _ in lab.esquema():
            clase, ps = guardado[(nombre, mes)]
            paga = (clase == "BAJA+2")
            for n in CORTES_ENSAMBLE:
                if n > len(ps):
                    continue
                prob = lab.desinflar(np.mean(ps[:n], axis=0))
                env = prob > lab.EQUILIBRIO
                kopt, gopt = k_optimo(paga, prob)
                filas.append(dict(
                    receta=nombre, mes=mes, semillas=n,
                    enviados=int(env.sum()),
                    aciertos=int((env & paga).sum()),
                    baja2=int(paga.sum()),
                    g_corte_propio=lab.ganancia(clase, env),
                    k_igual=k_base.get(mes),
                    g_igual_envios=(ganancia_topk(paga, prob, k_base[mes])
                                    if mes in k_base else None),
                    k_optimo=kopt, g_k_optimo=gopt,
                    auc=auc(prob, paga)))
            # El desvio entre semillas SUELTAS: la vara con la que se juzga
            # cualquier diferencia entre recetas.
            sueltas = [lab.ganancia(clase, lab.desinflar(p) > lab.EQUILIBRIO) for p in ps]
            filas.append(dict(receta=nombre, mes=mes, semillas=0,
                              g_corte_propio=float(np.mean(sueltas)),
                              desvio_semillas=float(np.std(sueltas, ddof=1)) if len(ps) > 1 else 0.0,
                              g_min_semilla=float(np.min(sueltas)),
                              g_max_semilla=float(np.max(sueltas)),
                              baja2=int(paga.sum())))
    return pd.DataFrame(filas)


def mostrar(d):
    plata = lambda x: f"{x/1e6:,.1f} M"                                  # noqa: E731
    os.makedirs(SALIDA, exist_ok=True)
    d.to_csv(f"{SALIDA}/detalle.csv", index=False)

    print("\n" + "=" * 78)
    print("TOTAL DE LOS 5 MESES, por receta y cantidad de semillas")
    print("=" * 78)
    ens = d[d.semillas > 0]
    tot = ens.groupby(["receta", "semillas"]).agg(
        corte_propio=("g_corte_propio", "sum"), enviados=("enviados", "sum"),
        aciertos=("aciertos", "sum"), igual_envios=("g_igual_envios", "sum"),
        k_optimo=("g_k_optimo", "sum"), auc=("auc", "mean")).reset_index()

    ref = tot[(tot.receta == "base") & (tot.semillas == 5)]
    r_propio = float(ref.corte_propio.iloc[0]) if not ref.empty else None
    r_igual = float(ref.igual_envios.iloc[0]) if not ref.empty else None

    print(f"{'receta':<10} {'sem':>4} {'corte propio':>14} {'vs base':>9} "
          f"{'igual envios':>14} {'vs base':>9} {'k optimo':>14} {'env':>7} {'ac':>5} {'AUC':>7}")
    for r in tot.sort_values(["receta", "semillas"]).itertuples():
        d1 = f"{r.corte_propio/r_propio-1:+.2%}" if r_propio else "—"
        d2 = f"{r.igual_envios/r_igual-1:+.2%}" if r_igual and pd.notna(r.igual_envios) else "—"
        print(f"{r.receta:<10} {r.semillas:>4} {plata(r.corte_propio):>14} {d1:>9} "
              f"{plata(r.igual_envios) if pd.notna(r.igual_envios) else '—':>14} {d2:>9} "
              f"{plata(r.k_optimo):>14} {int(r.enviados):>7} {int(r.aciertos):>5} {r.auc:>7.4f}")

    print("\n" + "=" * 78)
    print("LA VARA: desvio de la ganancia entre semillas sueltas, por mes")
    print("=" * 78)
    s = d[d.semillas == 0]
    for r in s.sort_values(["receta", "mes"]).itertuples():
        print(f"{r.receta:<10} {r.mes}  media {plata(r.g_corte_propio):>12}  "
              f"desvio {plata(r.desvio_semillas):>10}  "
              f"[{plata(r.g_min_semilla)} .. {plata(r.g_max_semilla)}]")
    por_receta = s.groupby("receta").desvio_semillas.mean()
    print("\ndesvio medio entre semillas, por receta:")
    for k, v in por_receta.items():
        print(f"  {k:<10} {plata(v)}")
    print("\nUna diferencia entre recetas mas chica que esto no es una mejora.")

    print("\n" + "=" * 78)
    print("MES A MES, ensamble de 5 semillas (lo que corre produccion hoy)")
    print("=" * 78)
    cinco = d[d.semillas == 5]
    print(f"{'receta':<10} {'mes':>7} {'env':>7} {'ac':>5} {'corte propio':>14} "
          f"{'igual envios':>14} {'k opt':>7} {'AUC':>7}")
    for r in cinco.sort_values(["mes", "receta"]).itertuples():
        print(f"{r.receta:<10} {r.mes:>7} {int(r.enviados):>7} {int(r.aciertos):>5} "
              f"{plata(r.g_corte_propio):>14} "
              f"{plata(r.g_igual_envios) if pd.notna(r.g_igual_envios) else '—':>14} "
              f"{int(r.k_optimo):>7} {r.auc:>7.4f}")

    json.dump({"semillas": list(SEMILLAS), "recetas": {k: {kk: vv for kk, vv in v.items()}
                                                       for k, v in RECETAS.items()},
               "meses_score": lab.MESES_SCORE, "ventana": list(lab.VENTANA)},
              open(f"{SALIDA}/montaje.json", "w"), indent=1)
    print(f"\ndetalle -> {SALIDA}/detalle.csv")


def main():
    nombres = list(RECETAS)
    for a in sys.argv[1:]:
        if a.startswith("--solo"):
            pedidas = a.split("=", 1)[1] if "=" in a else sys.argv[sys.argv.index(a) + 1]
            nombres = [n.strip() for n in pedidas.split(",")]
    faltan = [n for n in nombres if n not in RECETAS]
    if faltan:
        raise SystemExit(f"recetas que no existen: {faltan}. Hay: {list(RECETAS)}")
    if "base" not in nombres:
        print("(sin 'base' no hay comparacion a igual envios)", flush=True)

    lab.tomar_la_vm("ab_recetas.py")
    t0 = time.time()
    guardado = correr(nombres)
    mostrar(evaluar(guardado, nombres))
    print(f"\nTOTAL {(time.time()-t0)/60:.1f} minutos", flush=True)


if __name__ == "__main__":
    main()
