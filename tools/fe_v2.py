"""FE del experimento: la receta de produccion mas lo que los ajenos midieron que funciona.

No toca `src/fe.py` a proposito. Faltan dos dias para la entrega y el FE de
produccion esta medido de punta a punta; si el experimento gana se copian los
bloques, y si pierde no queda nada a medio enchufar.

Los cuatro agregados, con su fuente y su pronostico:

1. `tc_*` -- Visa + Master combinadas, con `delta1` y `ratiolag1` (los "cambios
   relativos"). Features historicos (Abregu / Henseler / Rodriguez): por
   separado 0,6 M cada uno, juntos 2,2 M; hay ~1 M de interaccion que no esta
   en las partes. Se les niega la historia larga por la misma razon que a
   `Visa_` y `Master_`: son la foto del ultimo resumen y se corren con el dia
   de cierre de la tarjeta.

2. `*_rkmes` -- el percentil del cliente dentro de SU mes, conservando el signo
   y el cero. Es la mitad que nos falta de la "historia curada" (+4,1 M para
   ellos): ya comparamos al cliente con su propio pasado (`ratiolag1`,
   `ratioavg3`, `ratiomax3`) y no con los otros clientes del mes.
   **Ojo: esto ya lo probamos y perdio.** En la competencia,
   `ACTUAL_MAS_RANKS_MENSUALES` dio -2,1 M de media y gano 3 de 10. Entra al
   experimento porque aquel montaje era otro (325 variables, no 1.280), pero
   es el agregado con peor pronostico de los cuatro.

3. `tend4` -- la pendiente sobre cuatro meses en lugar de tres. Tendencia de 4
   meses: +2,2 M en septiembre y +4,6 M en octubre, con todas las semillas a
   favor; la mejora mas consistente de sus 39 experimentos. Se agrega la
   pendiente y **no** el lag3: los lags de 3 a 5 meses no mejoran, porque los
   meses 1 y 2 ya concentran entre el 69 y el 90% del valor de la historia.

4. `RESTAR_MODA` sobre la familia `Finiciomora`. Este no viene de los ajenos:
   es un pendiente nuestro (`hallazgos.md` §8). Son fechas crudas que se corren
   con el calendario y tiran PSI de 12,1 todos los meses, o sea que ensucian
   las alertas que si importan. Es el unico "lo arreglamos" de la tanda, y
   encaja con el dato ajeno de que lo que driftea de verdad son los dias del
   ultimo cierre y el uso de la app, no la inflacion.
"""
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from src.fe import (CLAVE, NO_MAGNITUD, SUFIJOS_HISTORIA, mes_idx,  # noqa: E402
                    percentil_cero_fijo, _ventana)

# Las fechas crudas que hay que llevar a "cuantos dias contra la moda del mes".
# Las dos primeras ya estaban en produccion; la familia Finiciomora es el arreglo.
RESTAR_MODA_V2 = ["Visa_fultimo_cierre", "Master_fultimo_cierre",
                  "Visa_Finiciomora", "Master_Finiciomora"]

# A las combinadas se les da el mismo trato que a sus partes: nada de ventana de
# 3 ni de lag2, solo el nivel y como cambio contra el mes pasado.
SUF_TC = ("_delta1", "_ratiolag1")


def es_magnitud(c):
    """Como `src.fe.es_magnitud`, pero entendiendo el prefijo `tc_`.

    Sin esto, `tc_mpagospesos` no se reconoce como monto —su nombre empieza con
    "t"— y se queda sin la ventana, o sea sin `ratiolag1`, que es justo la mitad
    del agregado: el hallazgo ajeno es "combinadas **y** cambios relativos".
    """
    nombre = c.split("_", 1)[1] if c.startswith(("Visa_", "Master_", "tc_")) else c
    return nombre[:1] in ("m", "c") and c not in NO_MAGNITUD


def _pendiente(vals):
    """Pendiente por cuadrados minimos sobre los valores dados, del mas viejo al mas nuevo.

    Es `src.fe._tendencia` generalizada a cualquier cantidad de puntos, con los
    que haya: un cliente con dos meses de historia tiene pendiente, uno con uno
    no. Devuelve (pendiente, promedio).
    """
    y = np.stack(vals, axis=1).astype("float64")
    t = np.arange(1.0, y.shape[1] + 1.0)
    ok = ~np.isnan(y)
    n = ok.sum(1)
    y0 = np.where(ok, y, 0.0)
    sx, sy = (ok * t).sum(1), y0.sum(1)
    sxy, sxx = (y0 * t).sum(1), (ok * t * t).sum(1)
    with np.errstate(divide="ignore", invalid="ignore"):
        pend = (n * sxy - sx * sy) / (n * sxx - sx * sx)
        prom = sy / n
    pend[n < 2] = np.nan
    prom[n < 2] = np.nan
    return pend, prom


def pares_tarjeta(cols):
    """Los sufijos que existen en Visa_ y en Master_ a la vez, y son magnitud.

    Solo tiene sentido sumar lo que mide lo mismo en las dos tarjetas. Un
    sufijo que esta en una sola no se combina: no hay nada con que sumarlo.
    """
    visa = {c[5:] for c in cols if c.startswith("Visa_")}
    mast = {c[7:] for c in cols if c.startswith("Master_")}
    return sorted(s for s in visa & mast if es_magnitud(f"Visa_{s}"))


def historia_prohibida(c):
    """Columnas derivadas que NO entran.

    `Visa_`/`Master_` y sus combinadas `tc_` son la foto del ultimo resumen y
    dependen de que dia cierra la tarjeta, que se corre con el calendario.
    Entran el nivel y el cambio contra el mes pasado; la ventana de 3 y el lag2
    de esas familias serian ruido con cara de historia.
    """
    if c.startswith(("Visa_", "Master_")):
        return c.endswith(SUFIJOS_HISTORIA)
    if c.startswith("tc_"):
        return c.endswith(tuple(s for s in SUFIJOS_HISTORIA if s not in SUF_TC))
    return False


def construir(df, ranks_mensuales=(), combinar_tc=True, tend4=True,
              restar_moda=RESTAR_MODA_V2, percentil=(), rotas=None, verbose=True):
    """Igual que `src.fe.construir` mas los cuatro agregados. Una fila por fila de entrada."""
    rotas = rotas or {}
    df = df.copy()
    df["mes_idx"] = mes_idx(df["foto_mes"].to_numpy())

    for col, meses in rotas.items():                      # roto en un mes -> NA en ese mes
        if col in df.columns:
            df[col] = df[col].where(~df.foto_mes.isin(meses))

    for col in percentil:
        if col in df.columns:
            df[col] = percentil_cero_fijo(df[col], df.foto_mes)

    # --- AGREGADO 1: Visa + Master combinadas, antes de los lags para que
    #     hereden toda la maquinaria (y despues se les recorta la historia larga).
    #     fill_value=0 a proposito: un NA en una tarjeta casi siempre quiere
    #     decir "no la tiene", asi que la suma es el valor de la otra. Queda NA
    #     solo si faltan las dos, que es la unica vez que no sabemos nada.
    n_tc = 0
    if combinar_tc:
        for s in pares_tarjeta(df.columns):
            df[f"tc_{s}"] = df[f"Visa_{s}"].add(df[f"Master_{s}"], fill_value=0)
            n_tc += 1
        if verbose:
            print("   %d combinadas tc_*" % n_tc, flush=True)

    for col in restar_moda:
        if col in df.columns:
            moda = df.groupby("foto_mes")[col].transform(
                lambda v: v.mode().iloc[0] if len(v.mode()) else np.nan)
            df[col] = df[col] - moda

    base = [c for c in df.columns if c not in CLAVE]

    # --- lags por mes calendario: grilla completa, shift, y se tiran los rellenos
    df = df.sort_values(["numero_de_cliente", "mes_idx"], kind="stable").reset_index(drop=True)
    clientes = df["numero_de_cliente"].unique()
    meses = np.arange(df["mes_idx"].min(), df["mes_idx"].max() + 1)
    grilla = pd.MultiIndex.from_product([clientes, meses], names=["numero_de_cliente", "mes_idx"])
    g = df.set_index(["numero_de_cliente", "mes_idx"])[base].reindex(grilla)
    if verbose:
        print("   grilla completa: %d filas (el panel tiene %d)" % (len(g), len(df)), flush=True)

    nuevas = {}
    por_cliente = g.groupby(level="numero_de_cliente", sort=False)
    reales = pd.MultiIndex.from_arrays([df.numero_de_cliente, df.mes_idx])
    lags = {}
    # El lag3 se calcula solo si hace falta para tend4, y NO se publica como
    # variable: se usa y se descarta. Los lags de 3 a 5 meses no mejoran.
    for k in ((1, 2, 3) if tend4 else (1, 2)):
        lag = por_cliente.shift(k).reindex(reales)
        lags[k] = lag
        if k == 3:
            continue
        for c in base:
            nuevas[f"{c}_lag{k}"] = lag[c].to_numpy("float32")
            nuevas[f"{c}_delta{k}"] = (df[c].to_numpy("float32") - lag[c].to_numpy("float32"))
    del g, por_cliente

    # --- ventana de 3 y tendencia, sobre el valor y sus lags
    for c in base:
        x = df[c].to_numpy("float64")
        l1, l2 = lags[1][c].to_numpy("float64"), lags[2][c].to_numpy("float64")
        if es_magnitud(c):
            for k, v in _ventana(x, l1, l2).items():
                nuevas[f"{c}_{k}"] = v.astype("float32")
        if not c.startswith(("Visa_", "Master_", "tc_")):
            # --- AGREGADO 3: la pendiente sobre cuatro puntos en vez de tres.
            if tend4:
                l3 = lags[3][c].to_numpy("float64")
                pend, prom = _pendiente([l3, l2, l1, x])
                nuevas[f"{c}_tend4"] = pend.astype("float32")
            else:
                pend, prom = _pendiente([l2, l1, x])
                nuevas[f"{c}_tend3"] = pend.astype("float32")
            if f"{c}_avg3" not in nuevas:
                nuevas[f"{c}_avg3p"] = prom.astype("float32")
    del lags

    nuevas = {k: v for k, v in nuevas.items() if not historia_prohibida(k)}

    # --- AGREGADO 2: el lugar del cliente entre los otros clientes de SU mes.
    #     Van al final y sin lags: lo que aportan es la comparacion transversal,
    #     y la longitudinal ya la cubren ratiolag1 / ratioavg3 / ratiomax3.
    n_rk = 0
    for c in ranks_mensuales:
        if c in df.columns:
            nuevas[f"{c}_rkmes"] = percentil_cero_fijo(df[c], df.foto_mes).to_numpy("float32")
            n_rk += 1
    if verbose and n_rk:
        print("   %d percentiles mensuales *_rkmes" % n_rk, flush=True)

    out = pd.concat([df, pd.DataFrame(nuevas, index=df.index)], axis=1)
    if verbose:
        print("   %d columnas de entrada -> %d de salida" % (len(df.columns), len(out.columns)),
              flush=True)
    return out


def columnas_modelo(feats):
    fuera = ("clase_ternaria", "numero_de_cliente", "mes_idx", "foto_mes")
    return [c for c in feats.columns if c not in fuera]
