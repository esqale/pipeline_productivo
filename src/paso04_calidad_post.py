"""Paso 04 · Calidad sobre las variables construidas.

El paso 02 mira el archivo tal como llego. Este mira lo que el modelo
realmente va a comer, que no es lo mismo: una columna puede llegar entera y
aun asi producir variables rotas (un lag que quedo todo en NA, una razon que
exploto).

Se concentra en las variables que de verdad pesan, no en las 1.280: toma las
mas importantes del modelo estatico guardado y les mide dos cosas contra el
mes anterior.

  PSI        cuanto se corrio la distribucion. Umbrales de uso corriente:
             0,10 = se movio algo, 0,25 = se movio mucho.
  missings   cuanto se vacio la variable.

Corta la corrida solo si MAS DE LA MITAD de las variables top quedo
completamente vacia: ahi el archivo esta roto y la recomendacion no es
confiable. Unas pocas vacias solo avisan: LightGBM puntua igual con vacios, y
pasa de verdad cuando la columna origen llega apagada varios meses seguidos
(en 202006 ctarjeta_visa_transacciones vale 0 para todos, y dos meses despues
su razon contra el promedio de 3 meses es 0/0 para todos). Cortar ahi dejaba
el mes sin recomendacion (DECISIONES 30). El drift, por grande que sea, avisa
pero no frena: en 2020 el mundo se movio de verdad y frenar hubiera sido el
error (docs/hallazgos.md §1).

Owner: (completar)
"""
import json
import logging

import duckdb
import numpy as np
import pandas as pd

from . import config

log = logging.getLogger("pipeline")

TOP = 30
PSI_AVISO, PSI_FUERTE = 0.10, 0.25
MAX_VACIAS = 0.5          # corta si se vacia mas de esta fraccion de las variables top

# Fechas del resumen de tarjeta que entran CRUDAS al modelo. No son magnitudes:
# son un dia del calendario, asi que de un mes al siguiente la distribucion
# entera se corre unos 30 lugares y el PSI estalla sin que haya pasado nada
# (12,1 y 7,6 en 202004; Visa_Finiciomora en rojo todos los meses del ensayo).
# Una alerta que suena siempre acostumbra a no mirar las alertas.
#
# El arreglo va aca y no en el feature engineering: el sintoma es una alerta
# que miente, no un modelo que anda mal. El modelo queda identico.
FECHAS_CRUDAS = ("Finiciomora", "Fvencimiento", "fechaalta", "fultimo_cierre")


def es_fecha_cruda(c: str) -> bool:
    return any(k in c for k in FECHAS_CRUDAS)


def contra_la_moda(x: np.ndarray) -> np.ndarray:
    """Resta la fecha del cliente tipico del mes: deja 'cuantos dias contra el resto'.

    Lo que importa vigilar no es si el calendario avanzo --avanza siempre-- sino
    si la FORMA de la distribucion cambio. Restar la moda saca el corrimiento
    comun y deja eso. Si el mes llega roto de verdad, el cambio de forma sigue
    apareciendo (en 202006 el PSI de Visa_Finiciomora sube de 2,61 a 4,07).
    """
    finitos = x[np.isfinite(x)]
    if finitos.size == 0:
        return x
    valores, cuentas = np.unique(finitos, return_counts=True)
    return x - valores[np.argmax(cuentas)]


def psi(ref: np.ndarray, hoy: np.ndarray, cortes: int = 10) -> float:
    """Population Stability Index entre dos meses, con los cortes del mes de referencia."""
    ref = ref[np.isfinite(ref)]
    hoy = hoy[np.isfinite(hoy)]
    if len(ref) < 100 or len(hoy) < 100:
        return float("nan")
    bordes = np.unique(np.quantile(ref, np.linspace(0, 1, cortes + 1)))
    if len(bordes) < 3:
        return 0.0                      # variable casi constante: no hay distribucion que correr
    bordes[0], bordes[-1] = -np.inf, np.inf
    a = np.histogram(ref, bins=bordes)[0] / len(ref)
    b = np.histogram(hoy, bins=bordes)[0] / len(hoy)
    eps = 1e-6
    a, b = np.clip(a, eps, None), np.clip(b, eps, None)
    return float(np.sum((b - a) * np.log(b / a)))


def variables_top(cols: list = None) -> list:
    """Las mas importantes segun el modelo estatico ya guardado (sin `cols`, todas las top)."""
    meta = config.MODELOS / "e2_estatico" / "meta.json"
    if not meta.exists():
        return []
    import lightgbm as lgb
    info = json.loads(meta.read_text())
    m = lgb.Booster(model_file=str(config.MODELOS / "e2_estatico" / f"{info['semillas'][0]}.txt"))
    imp = pd.Series(m.feature_importance("gain"), index=m.feature_name())
    return [c for c in imp.sort_values(ascending=False).index[:TOP] if cols is None or c in cols]


def run(ctx: config.Contexto) -> None:
    if ctx.feats is None:
        raise config.ErrorBloqueante("paso04 necesita las features de paso03.")

    from . import fe
    cols = fe.columnas_modelo(ctx.feats)
    top = variables_top(cols)
    if not top:
        log.info("Calidad post: todavia no hay modelo guardado, no se puede priorizar variables.")
        ctx.alertas.append("Este mes no se midió el drift (PSI): las variables a vigilar se eligen con el "
                           "modelo de E2, que se entrena recién en esta primera corrida. Desde el mes "
                           "siguiente se mide normalmente.")
        return

    anterior = config.mes_anterior(ctx.periodo)
    hoy = ctx.feats.foto_mes == ctx.periodo
    ayer = ctx.feats.foto_mes == anterior
    if not ayer.any():
        log.info("Calidad post: no hay mes anterior en la ventana, se saltea el PSI.")
        return

    filas, movidas, vacias = [], [], []
    for c in top:
        a = ctx.feats.loc[ayer, c].to_numpy(dtype="float64", na_value=np.nan)
        b = ctx.feats.loc[hoy, c].to_numpy(dtype="float64", na_value=np.nan)
        na = float(np.isnan(b).mean())       # sobre el dato crudo, no sobre el centrado
        if es_fecha_cruda(c):
            a, b = contra_la_moda(a), contra_la_moda(b)
        v = psi(a, b)
        filas.append({"periodo": ctx.periodo, "paso": "04_post", "chequeo": f"psi:{c}",
                      "valor": v, "detalle": f"missing={na:.3f}"})
        if na >= 1.0:
            vacias.append(c)
        elif np.isfinite(v) and v > PSI_FUERTE:
            movidas.append((c, v))

    if len(vacias) > MAX_VACIAS * len(top):
        raise config.ErrorBloqueante(
            f"{len(vacias)} de las {len(top)} variables importantes llegaron completamente vacias "
            f"en {ctx.periodo} (ej: {vacias[:5]}). El archivo parece roto: la recomendacion no "
            f"seria confiable.")
    if vacias:
        ctx.alertas.append(
            f"{len(vacias)} variables importantes quedaron vacias en {ctx.periodo}: {vacias[:8]}. "
            f"El modelo puntua igual, con menos informacion. Suele pasar cuando la columna "
            f"origen llega apagada varios meses seguidos.")

    if movidas:
        # una sola alerta: con el mes roto fueron 8 lineas casi iguales que tapaban al resto
        lista = ", ".join(f"{c} ({v:.2f})" for c, v in sorted(movidas, key=lambda x: -x[1])[:8])
        ctx.alertas.append(f"PSI alto en {len(movidas)} de las {len(top)} variables importantes contra "
                           f"{anterior} (umbral {PSI_FUERTE}): {lista}" + (" ..." if len(movidas) > 8 else "") + ".")

    psis = [f["valor"] for f in filas if np.isfinite(f["valor"])]
    ctx.resumen["psi_mediano"] = float(np.median(psis)) if psis else float("nan")
    ctx.resumen["variables_movidas"] = len(movidas)

    config.DB.parent.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect(str(config.DB))
    con.sql("CREATE TABLE IF NOT EXISTS calidad ("
            "periodo INTEGER, paso VARCHAR, chequeo VARCHAR, valor DOUBLE, detalle VARCHAR)")
    con.sql(f"DELETE FROM calidad WHERE periodo = {ctx.periodo} AND paso = '04_post'")
    df = pd.DataFrame(filas)
    con.sql("INSERT INTO calidad SELECT * FROM df")
    con.close()

    log.info("Calidad post: %d variables top, PSI mediano %.3f, %d por encima de %.2f",
             len(top), ctx.resumen["psi_mediano"], len(movidas), PSI_FUERTE)
