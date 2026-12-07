from pathlib import Path
import duckdb

DB_PATH = Path("db/pipeline.duckdb")
PARQUET_GLOB = "datos/historia/*.parquet"

DDL = f"""
CREATE OR REPLACE VIEW historia AS
SELECT * FROM read_parquet('{PARQUET_GLOB}', union_by_name=True);

CREATE TABLE IF NOT EXISTS meses_procesados (
    periodo VARCHAR PRIMARY KEY,
    procesado_en TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    estado VARCHAR NOT NULL,
    tiempo_total_seg DOUBLE,
    hash_archivo VARCHAR
);

CREATE TABLE IF NOT EXISTS externos (
    periodo VARCHAR NOT NULL,
    clave VARCHAR NOT NULL,
    valor DOUBLE,
    PRIMARY KEY (periodo, clave)
);

CREATE TABLE IF NOT EXISTS scores (
    periodo VARCHAR NOT NULL,
    numero_de_cliente BIGINT NOT NULL,
    estrategia VARCHAR NOT NULL,
    probabilidad DOUBLE NOT NULL,
    enviar BOOLEAN NOT NULL
);

CREATE TABLE IF NOT EXISTS ganancia (
    periodo VARCHAR NOT NULL,
    estrategia VARCHAR NOT NULL,
    ganancia_esperada DOUBLE,
    ganancia_realizada DOUBLE,
    estado_realizada VARCHAR DEFAULT 'pendiente'
);

CREATE TABLE IF NOT EXISTS calidad (
    periodo VARCHAR NOT NULL,
    etapa VARCHAR NOT NULL,
    chequeo VARCHAR NOT NULL,
    variable VARCHAR,
    valor DOUBLE,
    umbral DOUBLE,
    resultado VARCHAR NOT NULL
);

CREATE TABLE IF NOT EXISTS alertas (
    periodo VARCHAR NOT NULL,
    nivel VARCHAR NOT NULL,
    mensaje VARCHAR NOT NULL,
    creado_en TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS tiempos (
    periodo VARCHAR NOT NULL,
    paso VARCHAR NOT NULL,
    segundos DOUBLE NOT NULL
);
"""

def main():
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect(str(DB_PATH))
    con.execute(DDL)

    n_historia = con.execute("SELECT COUNT(*) FROM historia").fetchone()[0]
    meses_vista = [r[0] for r in con.execute("SELECT DISTINCT CAST(foto_mes AS VARCHAR) FROM historia ORDER BY 1").fetchall()]
    tablas = [r[0] for r in con.execute("SHOW TABLES").fetchall()]

    print("DB creada en:", DB_PATH)
    print("Tablas/vistas:", tablas)
    print(f"Filas en vista historia: {n_historia:,} ({len(meses_vista)} meses: {meses_vista[0]}..{meses_vista[-1]})")

if __name__ == "__main__":
    main()
