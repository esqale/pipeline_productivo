"""Prueba el aviso de columnas apagadas de paso02.

Una columna apagada llega con el mismo valor para todos (202006 trajo decenas
en cero). No es un nulo, así que el chequeo de vacíos no la ve. Tiene que:
  - avisar en UNA sola alerta, con las que pesan en el modelo primero
  - no avisar por columnas que siempre fueron casi todo cero
  - no cortar nunca

    python3 tests/test_apagadas.py
"""
import pathlib
import sys
import tempfile

import numpy as np
import pandas as pd

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
from src import config                                   # noqa: E402
from src import paso02_calidad_pre as p2                 # noqa: E402
from src import paso04_calidad_post as p4                # noqa: E402

MES, ANT = 202007, 202006
FILAS = 5000


def mes(periodo, apagar=(), vacia=()):
    rng = np.random.default_rng(periodo)
    d = pd.DataFrame({
        "numero_de_cliente": range(FILAS),
        "foto_mes": periodo,
        "mpayroll": rng.normal(size=FILAS),
        "mcuenta_corriente": rng.normal(size=FILAS),
        "mcuenta_corriente_adicional": rng.normal(size=FILAS),
        "ctrx_quarter": rng.integers(0, 50, FILAS).astype(float),
        # producto que casi nadie tiene: 99,8% en cero todos los meses
        "mplazo_fijo_dolares": np.where(rng.random(FILAS) < 0.002, 1.0, 0.0),
    })
    for c in apagar:
        d[c] = 0.0
    for c in vacia:
        d[c] = np.nan
    return d


def correr(hoy, ayer):
    tmp = pathlib.Path(tempfile.mkdtemp())
    config.HISTORIA, config.DB = tmp, tmp / "test.duckdb"
    ayer.to_parquet(tmp / f"{ANT}.parquet")
    hoy.to_parquet(tmp / f"{MES}.parquet")
    ctx = config.Contexto(periodo=MES)
    try:
        p2.run(ctx)
        return [a for a in ctx.alertas if "apagadas" in a], None
    except config.ErrorBloqueante as e:
        return None, str(e)


def check(nombre, ok, detalle=""):
    print(f"  {'ok  ' if ok else 'FALLA'} {nombre}")
    if not ok and detalle:
        print(f"        {detalle}")
    return ok


def main() -> int:
    guardado = config.HISTORIA, config.DB, p4.variables_top
    # sin modelo guardado: las top son estas (la de 'adicional' no es de 'mcuenta_corriente')
    p4.variables_top = lambda cols=None: ["ctrx_quarter_lag1", "mcuenta_corriente_adicional_delta1",
                                          "mpayroll_avg3"]
    fallas = 0

    print("Mes sano")
    al, err = correr(mes(MES), mes(ANT))
    fallas += not check("no corta", err is None, err)
    fallas += not check("no avisa", al == [], al)

    print("\nColumna que siempre fue casi todo cero")
    al, _ = correr(mes(MES, apagar=["mplazo_fijo_dolares"]), mes(ANT))
    fallas += not check("no avisa (ya estaba así)", al == [], al)

    print("\nTres apagadas: dos importantes y una no")
    al, err = correr(mes(MES, apagar=["mcuenta_corriente", "ctrx_quarter"], vacia=["mpayroll"]), mes(ANT))
    fallas += not check("no corta", err is None, err)
    fallas += not check("una sola alerta", al is not None and len(al) == 1, al)
    texto = al[0] if al else ""
    fallas += not check("cuenta las tres", texto.startswith("3 columnas"), texto)
    fallas += not check("las importantes primero, en orden",
                        "2 alimentan variables importantes del modelo: ['ctrx_quarter', 'mpayroll']" in texto, texto)
    fallas += not check("mcuenta_corriente va en 'otras' (la importante es la 'adicional')",
                        "Otras: ['mcuenta_corriente']" in texto, texto)

    print("\nYa venía apagada el mes pasado")
    al, _ = correr(mes(MES, apagar=["mpayroll"]), mes(ANT, apagar=["mpayroll"]))
    fallas += not check("no vuelve a avisar", al == [], al)

    config.HISTORIA, config.DB, p4.variables_top = guardado
    print("\nTODO OK" if not fallas else f"\n{fallas} FALLAS")
    return 1 if fallas else 0


if __name__ == "__main__":
    sys.exit(main())
