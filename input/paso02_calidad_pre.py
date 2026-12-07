from pathlib import Path
import duckdb
import pandas as pd

COLUMNAS_CLAVE = {"numero_de_cliente", "foto_mes"}

def ejecutar_calidad_pre(
    con: duckdb.DuckDBPyConnection,
    df_mes: pd.DataFrame,
    periodo: str,
    mes_anterior_esperado: str | None = None,
    col_periodo: str = "foto_mes",
    col_cliente: str = "numero_de_cliente",
) -> pd.DataFrame:
    df = df_mes.copy()

    # 1. Evitar reprocesar un mes ya marcado como ok
    ya_ok = con.execute(
        "SELECT 1 FROM meses_procesados WHERE periodo = ? AND estado = 'ok'",
        [periodo],
    ).fetchone()
    if ya_ok:
        msg = f"El período {periodo} ya fue procesado con estado 'ok'."
        con.execute("INSERT INTO alertas (periodo, nivel, mensaje) VALUES (?, 'bloqueante', ?)", [periodo, msg])
        raise RuntimeError(msg)

    # 2. Verificar presencia del mes anterior en historia
    if mes_anterior_esperado is not None:
        existe_prev = con.execute(
            f"SELECT COUNT(*) FROM historia WHERE CAST({col_periodo} AS VARCHAR) = ?",
            [mes_anterior_esperado],
        ).fetchone()[0]
        if existe_prev == 0:
            msg = f"Falta el mes anterior ({mes_anterior_esperado}) en historia para procesar {periodo}."
            con.execute("INSERT INTO alertas (periodo, nivel, mensaje) VALUES (?, 'bloqueante', ?)", [periodo, msg])
            raise RuntimeError(msg)

    # 3. Columnas clave
    faltan_clave = COLUMNAS_CLAVE - set(df.columns)
    if faltan_clave:
        msg = f"Faltan columnas clave en {periodo}: {sorted(faltan_clave)}"
        con.execute("INSERT INTO alertas (periodo, nivel, mensaje) VALUES (?, 'bloqueante', ?)", [periodo, msg])
        raise ValueError(msg)

    # 4. Nulos en ID y duplicados
    if col_cliente in df.columns:
        nulos_id = int(df[col_cliente].isna().sum())
        if nulos_id > 0:
            con.execute(
                "INSERT INTO calidad VALUES (?, 'pre', 'nulos_id', ?, ?, 0, 'warning')",
                [periodo, col_cliente, float(nulos_id)],
            )
            con.execute(
                "INSERT INTO alertas (periodo, nivel, mensaje) VALUES (?, 'warning', ?)",
                [periodo, f"{nulos_id} filas con {col_cliente} nulo en {periodo}; se eliminan."],
            )
            df = df[df[col_cliente].notna()].copy()

        antes_dup = len(df)
        df = df.drop_duplicates(subset=[col_cliente], keep="first").copy()
        dups = antes_dup - len(df)
        if dups > 0:
            con.execute(
                "INSERT INTO calidad VALUES (?, 'pre', 'duplicados_cliente', ?, ?, 0, 'warning')",
                [periodo, col_cliente, float(dups)],
            )
            con.execute(
                "INSERT INTO alertas (periodo, nivel, mensaje) VALUES (?, 'warning', ?)",
                [periodo, f"{dups} duplicados de {col_cliente} eliminados en {periodo}."],
            )

    # 5. Missings generales
    if len(df) > 0:
        pct_missing_global = float(df.isna().mean().mean() * 100.0)
        con.execute(
            "INSERT INTO calidad VALUES (?, 'pre', 'pct_missing_global', NULL, ?, 50.0, 'ok')",
            [periodo, pct_missing_global],
        )

    return df
