import numpy as np
import pandas as pd
import duckdb

def slog(series: pd.Series) -> pd.Series:
    x = pd.to_numeric(series, errors="coerce")
    return np.sign(x) * np.log1p(np.abs(x))

def construir_features(
    con: duckdb.DuckDBPyConnection,
    df_mes: pd.DataFrame,
    periodo: str,
    vars_numericas: list[str],
    lags: list[int] = [1, 2, 3],
    col_cliente: str = "numero_de_cliente",
    col_periodo: str = "foto_mes",
) -> pd.DataFrame:
    df = df_mes.copy()
    df[col_periodo] = df[col_periodo].astype(str)

    max_lag = max(lags) if lags else 0
    if max_lag > 0:
        meses_hist = [
            r[0]
            for r in con.execute(
                f"""
                SELECT DISTINCT CAST({col_periodo} AS VARCHAR) AS p
                FROM historia
                WHERE CAST({col_periodo} AS VARCHAR) < ?
                ORDER BY p DESC
                LIMIT ?
                """,
                [periodo, max_lag],
            ).fetchall()
        ]
    else:
        meses_hist = []

    vars_validas = [v for v in vars_numericas if v in df.columns]
    if meses_hist and vars_validas:
        placeholders = ",".join(["?"] * len(meses_hist))
        cols_sql = ", ".join([col_cliente, f"CAST({col_periodo} AS VARCHAR) AS _p"] + vars_validas)
        df_hist = con.execute(
            f"SELECT {cols_sql} FROM historia WHERE CAST({col_periodo} AS VARCHAR) IN ({placeholders})",
            meses_hist,
        ).df()

        meses_ord = sorted(meses_hist, reverse=True)
        mapa_lag = {m: idx + 1 for idx, m in enumerate(meses_ord)}
        df_hist["_lag"] = df_hist["_p"].map(mapa_lag)
        df_hist = df_hist[df_hist["_lag"].notna()].copy()
        df_hist["_lag"] = df_hist["_lag"].astype(int)

        for lag in lags:
            sub = df_hist[df_hist["_lag"] == lag].drop(columns=["_p", "_lag"])
            rename_map = {v: f"{v}_lag{lag}" for v in vars_validas}
            sub = sub.rename(columns=rename_map)
            df = df.merge(sub, on=col_cliente, how="left")

            for v in vars_validas:
                col_lag = f"{v}_lag{lag}"
                if col_lag in df.columns:
                    df[f"{v}_delta_slog_lag{lag}"] = slog(df[v]) - slog(df[col_lag])

    return df
