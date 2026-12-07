import os
import sys
from pathlib import Path
import duckdb

MESES = [
    "201901", "201902", "201903", "201904", "201905", "201906",
    "201907", "201908", "201909", "201910", "201911", "201912",
    "202001", "202002", "202003", "202004", "202005", "202006",
]

def main():
    if len(sys.argv) < 3:
        print("Uso: uv run python scripts/materializar_historia.py <ruta_origen_archivo_o_carpeta> <col_periodo>")
        sys.exit(1)

    origen = sys.argv[1]
    col_periodo = sys.argv[2]
    salida_dir = Path("datos/historia")
    salida_dir.mkdir(parents=True, exist_ok=True)

    con = duckdb.connect()

    if os.path.isdir(origen):
        fuente_sql = f"read_csv_auto('{origen}/*.csv*', union_by_name=True)"
    elif origen.endswith(".parquet"):
        fuente_sql = f"read_parquet('{origen}')"
    else:
        fuente_sql = f"read_csv_auto('{origen}')"

    cols = [r[0] for r in con.execute(f"DESCRIBE SELECT * FROM {fuente_sql} LIMIT 1").fetchall()]
    if col_periodo not in cols:
        print(f"ERROR: la columna '{col_periodo}' no está en el origen. Columnas disponibles: {cols[:15]}")
        sys.exit(1)

    for mes in MESES:
        out_file = salida_dir / f"{mes}.parquet"
        query = f"""
        COPY (
            SELECT *
            FROM {fuente_sql}
            WHERE CAST({col_periodo} AS VARCHAR) = '{mes}'
        ) TO '{out_file}' (FORMAT PARQUET, COMPRESSION ZSTD);
        """
        con.execute(query)
        n_filas = con.execute(f"SELECT COUNT(*) FROM read_parquet('{out_file}')").fetchone()[0]
        size_mb = out_file.stat().st_size / (1024 * 1024)
        print(f"{mes}: {n_filas:,} filas -> {out_file} ({size_mb:.2f} MB)")

if __name__ == "__main__":
    main()
