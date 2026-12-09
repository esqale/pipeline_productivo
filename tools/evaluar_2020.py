"""Variantes sobre las probabilidades ya guardadas de un ensayo de 2020, sin reentrenar.

Lee `scores` de una base del pipeline y la presencia de clientes de la historia, y
mide en los meses ya cerrados (hasta M-2 del último mes de la historia):

  E1, E2              lo que mandaron de verdad (debe dar igual que `ganancia`)
  promedio            (E1 + E2) / 2, cortando en 2,5%
  promedio a k de E1  mismo promedio, mandando la misma cantidad que E1: mide sólo
                      si ordena mejor, sin mezclar el efecto del corte
  E1 corregida        la probabilidad de E1 movida por la tasa de BAJA+2 de M-2
                      contra la de sus meses de entrenamiento (en odds)

    uv run tools/evaluar_2020.py db/pipeline.duckdb 4,3,2
"""
import sys
from pathlib import Path

import duckdb
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from src import config                                        # noqa: E402
from src.paso05_score import _clientes                        # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parent))
from lab_ventana import corregir                              # noqa: E402


def tasa_baja2(mes):
    """Fraccion de clientes de `mes` que son BAJA+2, mirando solo la presencia."""
    a, b, c = _clientes(mes), _clientes(config.menos(mes, -1)), _clientes(config.menos(mes, -2))
    return len((a & b) - c) / len(a)


def ganancia(paga, enviar):
    ac = int((paga & enviar).sum())
    return config.GANANCIA_ACIERTO * ac - config.COSTO_ESTIMULO * (int(enviar.sum()) - ac)


def main():
    db, ventana = sys.argv[1], tuple(int(x) for x in sys.argv[2].split(","))
    con = duckdb.connect(db, read_only=True)
    ultimo = max(int(p.stem) for p in config.HISTORIA.glob("*.parquet"))
    meses = [m for (m,) in con.sql("SELECT DISTINCT periodo FROM scores ORDER BY 1").fetchall()
             if config.menos(m, -2) <= ultimo]
    filas, tot = [], {}
    for m in meses:
        df = con.sql(f"SELECT estrategia, numero_de_cliente, probabilidad, enviar FROM scores "
                     f"WHERE periodo = {m}").df()
        e1 = df[df.estrategia == "E1_reentrena"].set_index("numero_de_cliente")
        e2 = df[df.estrategia == "E2_estatico"].set_index("numero_de_cliente").loc[e1.index]
        en1, en2 = _clientes(config.menos(m, -1)), _clientes(config.menos(m, -2))
        cli = e1.index.to_numpy()
        paga = np.isin(cli, list(en1)) & ~np.isin(cli, list(en2))
        p1, p2 = e1.probabilidad.to_numpy(), e2.probabilidad.to_numpy()
        prom = (p1 + p2) / 2
        k1 = int(e1.enviar.sum())
        a_k = np.zeros(len(prom), bool)
        a_k[np.argsort(-prom, kind="stable")[:k1]] = True
        r_train = np.mean([tasa_baja2(config.menos(m, k)) for k in ventana])
        p1c = corregir(p1, r_train, tasa_baja2(config.menos(m, 2)))
        v = {"E1": (e1.enviar.to_numpy() == 1), "E2": (e2.enviar.to_numpy() == 1),
             "promedio": prom > config.UMBRAL, "promedio a k de E1": a_k,
             "E1 corregida": p1c > config.UMBRAL}
        fila = {k: (ganancia(paga, e), int(e.sum())) for k, e in v.items()}
        filas.append((m, fila))
        for k, (g, _) in fila.items():
            tot[k] = tot.get(k, 0) + g

    M = lambda x: f"{x / 1e6:7.1f} M"                                  # noqa: E731
    print(f"{db}  (ventana de E1 {ventana})")
    print(f"{'':22}" + "".join(f"{m:>20}" for m, _ in filas) + f"{'TOTAL':>12}")
    for k in tot:
        print(f"{k:22}" + "".join(f"{M(f[k][0])} {f[k][1]:5d}   " for _, f in filas) + f"{M(tot[k])}")


if __name__ == "__main__":
    main()
