"""Prueba la ventana de E1 y su protección contra un archivo incompleto.

E1 entrena con [M-4, M-3, M-2]. La etiqueta de M-2 sale del archivo de M: el
que no aparece en M es BAJA+2 en M-2. Si al archivo de M le faltan clientes,
aparecen bajas falsas, y en ese caso tiene que caer a [M-5, M-4, M-3] y avisar.

    python3 tests/test_ventana.py
"""
import pathlib
import sys
import tempfile

import numpy as np
import pandas as pd

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
from src import config                                   # noqa: E402
from src import paso05_score as p5                       # noqa: E402

M = 202007
MESES = [config.menos(M, k) for k in range(8, -1, -1)]   # 201911 .. 202007
N = 20000


def historia(falta_en_m=0.0, sin=()):
    """Clientes que se van de a poco (0,5% por mes) y entran nuevos."""
    tmp = pathlib.Path(tempfile.mkdtemp())
    rng = np.random.default_rng(7)
    vivos, nuevo = set(range(N)), N
    for m in MESES:
        hoy = vivos
        if m == M and falta_en_m:
            hoy = {c for c in vivos if rng.random() >= falta_en_m}
        if m not in sin:
            pd.DataFrame({"numero_de_cliente": sorted(hoy), "foto_mes": m}).to_parquet(tmp / f"{m}.parquet")
        vivos = {c for c in vivos if rng.random() >= 0.005} | set(range(nuevo, nuevo + 150))
        nuevo += 150
    config.HISTORIA = tmp


def check(nombre, ok, detalle=""):
    print(f"  {'ok  ' if ok else 'FALLA'} {nombre}")
    if not ok and detalle:
        print(f"        {detalle}")
    return ok


def main() -> int:
    guardado = config.HISTORIA
    fallas = 0

    print("Archivo completo")
    historia()
    meses, motivo = p5.ventana_e1(M)
    fallas += not check("entrena con M-4, M-3, M-2", meses == [202003, 202004, 202005], meses)
    fallas += not check("no avisa", motivo is None, motivo)

    print("\nAl archivo de M le falta el 1% de los clientes")
    historia(falta_en_m=0.01)
    meses, motivo = p5.ventana_e1(M)
    fallas += not check("cae a M-5, M-4, M-3", meses == [202002, 202003, 202004], meses)
    fallas += not check("avisa y nombra el mes descartado", motivo is not None and "sin 202005" in motivo, motivo)

    print("\nFalta un mes de la historia para comparar")
    historia(sin=(config.menos(M, 5),))
    meses, motivo = p5.ventana_e1(M)
    fallas += not check("cae a la ventana segura", meses == [202002, 202003, 202004], meses)
    fallas += not check("avisa", motivo is not None and "falta historia" in motivo, motivo)

    config.HISTORIA = guardado
    print("\nTODO OK" if not fallas else f"\n{fallas} FALLAS")
    return 1 if fallas else 0


if __name__ == "__main__":
    sys.exit(main())
