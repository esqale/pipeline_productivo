"""Confirma (o desmiente) el +25,3 M de BAJA+1 con peso, con grupos disjuntos.

Por que hace falta
------------------
En `hallazgos.md` §17.3 el +25,3 M a igual envios esta medido con UN grupo de 5
semillas de la receta con peso contra UN grupo de 5 de `base` -- y resulta que
ese grupo de base es el peor de cuatro equivalentes, con 20,8 M de rango entre
grupos. O sea que el efecto puede ser mucho menor de lo que parece, y el numero
que tenemos no alcanza para saberlo.

Como se arregla
---------------
Entrenadas 20 semillas de las dos recetas, se arman cuatro grupos de 5 que no
comparten ninguna, y se compara **grupo contra grupo**: el grupo 1 de la receta
con peso contra el grupo 1 de base, el 2 contra el 2, y asi. Eso da cuatro
diferencias independientes en vez de una, y la dispersion entre ellas dice si
el efecto es real o si era la loteria.

Y cada par se mide dos veces, porque la receta con peso manda 1,6 veces mas
gente y comparar sin fijar eso miente:

  corte propio   cada una corta donde su regla dice. Es lo que pasaria en
                 produccion, y para la receta con peso el umbral del 2,5% ya
                 no significa lo que significa.
  igual envios   las dos mandan la cantidad que mando SU par de base. Aisla
                 "ordena mejor" de "manda mas", que es lo unico que se puede
                 juzgar aca.

    uv run tools/confirmar_baja1.py
"""
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import lab2019 as lab  # noqa: E402
from ab_recetas import CACHE, SEMILLAS, ganancia_topk, auc  # noqa: E402

GRUPOS = [SEMILLAS[i * 5:(i + 1) * 5] for i in range(4)]


def cargar(receta, mes, semillas):
    clase = np.load(f"{CACHE}/{receta}_{mes}_clase.npy")
    ps = [np.load(f"{CACHE}/{receta}_{mes}_{s}.npy") for s in semillas]
    return clase, lab.desinflar(np.mean(ps, axis=0))


def totales(receta, semillas, k_por_mes=None):
    """(ganancia al corte propio, ganancia a los k dados, envios, aciertos, auc)."""
    g_propio = g_igual = env = ac = 0.0
    aucs = []
    for mes, _ in lab.esquema():
        clase, prob = cargar(receta, mes, semillas)
        paga = clase == "BAJA+2"
        e = prob > lab.EQUILIBRIO
        g_propio += lab.ganancia(clase, e)
        env += int(e.sum()); ac += int((e & paga).sum())
        aucs.append(auc(prob, paga))
        if k_por_mes:
            g_igual += ganancia_topk(paga, prob, k_por_mes[mes])
    return g_propio, g_igual, int(env), int(ac), float(np.mean(aucs))


def ks_de(receta, semillas):
    """Cuantos manda esa receta cada mes con su propia regla."""
    k = {}
    for mes, _ in lab.esquema():
        _, prob = cargar(receta, mes, semillas)
        k[mes] = int((prob > lab.EQUILIBRIO).sum())
    return k


def main():
    M = lambda x: f"{x/1e6:,.1f}"                                        # noqa: E731
    # Con signo. Hace falta aparte porque M() ya devuelve texto, y pedirle
    # ">+12" a un string es un ValueError: el signo se decide al formatear el
    # numero, no despues. Eso fue lo que corto la corrida del 8/12.
    S = lambda x: f"{x/1e6:+,.1f}"                                       # noqa: E731
    reta = "v2_b1w05"

    print("=" * 76)
    print("BAJA+1 con peso 0,5 contra base, PAR CONTRA PAR (grupos disjuntos de 5)")
    print("=" * 76)
    print(f"{'grupo':<8} {'base':>12} {'con peso':>12} {'dif propio':>12} "
          f"{'dif igual env':>14} {'envios':>16} {'AUC':>15}")

    difs_propio, difs_igual = [], []
    for i, g in enumerate(GRUPOS, 1):
        kb = ks_de("base", g)
        b_propio, _, b_env, b_ac, b_auc = totales("base", g)
        w_propio, w_igual, w_env, w_ac, w_auc = totales(reta, g, kb)
        d1, d2 = w_propio - b_propio, w_igual - b_propio
        difs_propio.append(d1); difs_igual.append(d2)
        print(f"{i:<8} {M(b_propio):>12} {M(w_propio):>12} {S(d1):>12} {S(d2):>14} "
              f"{f'{b_env} -> {w_env}':>16} {f'{b_auc:.4f}->{w_auc:.4f}':>15}")

    for nombre, d in [("AL CORTE PROPIO", difs_propio), ("A IGUAL ENVIOS", difs_igual)]:
        d = np.array(d)
        media, desvio = d.mean(), d.std(ddof=1)
        # Error estandar de la media de 4 diferencias emparejadas. Con n=4 esto
        # es flojo, pero es lo que hay y es mejor que una sola diferencia.
        ee = desvio / np.sqrt(len(d))
        print(f"\n{nombre}")
        print(f"  las cuatro diferencias : {', '.join(f'{x/1e6:+.1f} M' for x in d)}")
        print(f"  media                  : {media/1e6:+.1f} M")
        print(f"  desvio entre grupos    : {desvio/1e6:.1f} M")
        print(f"  error estandar          : {ee/1e6:.1f} M  -> la media es "
              f"{abs(media)/ee:.1f} veces el error" if ee > 0 else "")
        gana = int((d > 0).sum())
        veredicto = ("CONFIRMADO" if abs(media) > 2 * ee and gana in (0, 4)
                     else "NO CONCLUYENTE")
        print(f"  gana en {gana} de los 4 grupos  ->  {veredicto}")

    print("\n" + "=" * 76)
    print("Recordatorio de por que esto no se adopta aunque de positivo: para")
    print("cobrar la columna 'igual envios' hay que ELEGIR el k, y la unica regla")
    print("de corte que tenemos medida es el umbral deducido, que es justo lo que")
    print("BAJA+1 rompe (columna 'dif propio'). Ver hallazgos.md §17.3.")


if __name__ == "__main__":
    main()
