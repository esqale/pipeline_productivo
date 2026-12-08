"""Corre run.py como el jueves pero con N semillas, sin tocar config.py.

Sirve para medir cuánto cuesta cada semilla de más antes de cambiar
config.SEMILLAS. Correrlo en una COPIA del proyecto: procesa el mes de verdad.

    uv run tools/medir_tiempo.py 202006 10
"""
import runpy
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
sys.path.insert(0, str(RAIZ / "tools"))
from src import config                       # noqa: E402
from lab_recetas import SEMILLAS             # noqa: E402

mes, n = sys.argv[1], int(sys.argv[2])
config.SEMILLAS = SEMILLAS[:n]
sys.argv = ["run.py", mes]
runpy.run_path(str(RAIZ / "run.py"), run_name="__main__")
