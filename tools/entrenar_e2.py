"""Reentrena E2_estatico con la configuración actual de config.py (semillas, rondas).

E2 se entrena una sola vez y queda en modelos/e2_estatico/. Si cambian
config.SEMILLAS o config.RONDAS, el modelo guardado sigue con los valores
viejos y E1 y E2 dejan de ser comparables. El pipeline no lo puede reentrenar
solo: la ventana del FE de un mes de 2020 ya no llega a 201907-201909.

Guarda el modelo anterior en modelos/e2_estatico_<semillas>sem_<rondas>r (no
lo pisa) y entrena el nuevo exactamente con el código de paso05.

    uv run tools/entrenar_e2.py          # dice qué haría
    uv run tools/entrenar_e2.py --si     # lo hace
"""
import json
import logging
import sys
import time
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from src import config, fe                                  # noqa: E402
from src import paso05_score as p5                          # noqa: E402

logging.basicConfig(level=logging.INFO, format="%(asctime)s | %(message)s", datefmt="%H:%M:%S")


def main() -> int:
    meta = p5.E2_DIR / "meta.json"
    viejo = json.loads(meta.read_text()) if meta.exists() else None
    rondas_viejas = viejo.get("rondas", 500) if viejo else None
    print(f"E2 guardado: {len(viejo['semillas'])} semillas, {rondas_viejas} rondas, k={viejo['k']}"
          if viejo else "E2 guardado: no hay")
    print(f"config.py:   {len(config.SEMILLAS)} semillas, {config.RONDAS} rondas")
    if "--si" not in sys.argv:
        print("\nNo se tocó nada. Para reentrenar: --si")
        return 0

    if viejo:
        destino = config.MODELOS / f"e2_estatico_{len(viejo['semillas'])}sem_{rondas_viejas}r"
        if destino.exists():
            print(f"Ya existe {destino}: movelo o borralo a mano antes.")
            return 1
        p5.E2_DIR.rename(destino)
        print(f"El anterior quedó en {destino}")

    t = time.time()
    meses = sorted(config.menos(p5.E2_VALID, k) for k in range(config.MESES_HISTORIA_FE))
    panel = pd.concat([pd.read_parquet(config.HISTORIA / f"{m}.parquet") for m in meses],
                      ignore_index=True)
    feats = fe.construir(panel, verbose=False)
    del panel
    _, k, cols = p5._cargar_o_entrenar_e2(feats, fe.columnas_modelo(feats))

    info = json.loads(meta.read_text())
    info["rondas"] = config.RONDAS
    meta.write_text(json.dumps(info, indent=1))
    print(f"E2 nuevo: {len(info['semillas'])} semillas, {config.RONDAS} rondas, k={k}, "
          f"en {time.time() - t:.0f}s")
    return 0


if __name__ == "__main__":
    sys.exit(main())
