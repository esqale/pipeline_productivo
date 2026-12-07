import json
from pathlib import Path
import duckdb
import lightgbm as lgb
import numpy as np
import pandas as pd

COL_PERIODO = "foto_mes"
COL_CLIENTE = "numero_de_cliente"
CLASES_POSITIVAS_TRAIN = {"BAJA+2", "BAJA+3"}

def slog(s: pd.Series) -> pd.Series:
    x = pd.to_numeric(s, errors="coerce")
    return np.sign(x) * np.log1p(np.abs(x))

def main():
    Path("modelos").mkdir(parents=True, exist_ok=True)
    con = duckdb.connect("db/pipeline.duckdb")

    query_e1 = f"""
    WITH meses_disponibles AS (
        SELECT DISTINCT CAST({COL_PERIODO} AS VARCHAR) AS mes
        FROM historia
    ),
    base AS (
        SELECT
            *,
            CAST({COL_PERIODO} AS VARCHAR) AS _mes_str,
            CAST(strftime(strptime(CAST({COL_PERIODO} AS VARCHAR) || '01', '%Y%m%d') + INTERVAL 1 MONTH, '%Y%m') AS VARCHAR) AS _mes_m1,
            CAST(strftime(strptime(CAST({COL_PERIODO} AS VARCHAR) || '01', '%Y%m%d') + INTERVAL 2 MONTH, '%Y%m') AS VARCHAR) AS _mes_m2,
            CAST(strftime(strptime(CAST({COL_PERIODO} AS VARCHAR) || '01', '%Y%m%d') + INTERVAL 3 MONTH, '%Y%m') AS VARCHAR) AS _mes_m3
        FROM historia
        WHERE CAST({COL_PERIODO} AS VARCHAR) <= '201910'
    ),
    presencia AS (
        SELECT DISTINCT
            {COL_CLIENTE},
            CAST({COL_PERIODO} AS VARCHAR) AS _mes_presente
        FROM historia
    ),
    con_presencia AS (
        SELECT
            b.*,
            CASE WHEN m1.mes IS NOT NULL THEN 1 ELSE 0 END AS _existe_mes_m1,
            CASE WHEN m2.mes IS NOT NULL THEN 1 ELSE 0 END AS _existe_mes_m2,
            CASE WHEN m3.mes IS NOT NULL THEN 1 ELSE 0 END AS _existe_mes_m3,
            CASE WHEN p1._mes_presente IS NOT NULL THEN 1 ELSE 0 END AS _en_m1,
            CASE WHEN p2._mes_presente IS NOT NULL THEN 1 ELSE 0 END AS _en_m2,
            CASE WHEN p3._mes_presente IS NOT NULL THEN 1 ELSE 0 END AS _en_m3
        FROM base b
        LEFT JOIN meses_disponibles m1 ON b._mes_m1 = m1.mes
        LEFT JOIN meses_disponibles m2 ON b._mes_m2 = m2.mes
        LEFT JOIN meses_disponibles m3 ON b._mes_m3 = m3.mes
        LEFT JOIN presencia p1
            ON b.{COL_CLIENTE} = p1.{COL_CLIENTE} AND b._mes_m1 = p1._mes_presente
        LEFT JOIN presencia p2
            ON b.{COL_CLIENTE} = p2.{COL_CLIENTE} AND b._mes_m2 = p2._mes_presente
        LEFT JOIN presencia p3
            ON b.{COL_CLIENTE} = p3.{COL_CLIENTE} AND b._mes_m3 = p3._mes_presente
    )
    SELECT
        *,
        CASE
            WHEN _existe_mes_m1 = 1 AND _en_m1 = 0 THEN 'BAJA+1'
            WHEN _existe_mes_m1 = 1 AND _en_m1 = 1 AND _existe_mes_m2 = 1 AND _en_m2 = 0 THEN 'BAJA+2'
            WHEN _existe_mes_m1 = 1 AND _en_m1 = 1 AND _existe_mes_m2 = 1 AND _en_m2 = 1 AND _existe_mes_m3 = 1 AND _en_m3 = 0 THEN 'BAJA+3'
            WHEN _existe_mes_m1 = 1 AND _en_m1 = 1 AND _existe_mes_m2 = 1 AND _en_m2 = 1 AND _existe_mes_m3 = 1 AND _en_m3 = 1 THEN 'CONTINUA'
            ELSE NULL
        END AS clase_multiclase
    FROM con_presencia
    """

    df_e1 = con.execute(query_e1).df()
    print("Distribución de clases hasta 201910:")
    print(df_e1["clase_multiclase"].value_counts(dropna=False))

    df_e1 = df_e1[df_e1["clase_multiclase"].notna()].copy()

    cols_aux = {
        "_mes_str", "_mes_m1", "_mes_m2", "_mes_m3",
        "_existe_mes_m1", "_existe_mes_m2", "_existe_mes_m3",
        "_en_m1", "_en_m2", "_en_m3", "clase_multiclase",
    }
    cols_excluir = {COL_PERIODO, COL_CLIENTE} | cols_aux

    y_e1 = df_e1["clase_multiclase"].isin(CLASES_POSITIVAS_TRAIN).astype(int)
    features_base = [c for c in df_e1.columns if c not in cols_excluir]

    for c in features_base:
        if not pd.api.types.is_numeric_dtype(df_e1[c]) and not pd.api.types.is_bool_dtype(df_e1[c]):
            df_e1[c] = df_e1[c].astype("category")

    print(
        f"Filas E1: {len(df_e1):,} | Positivos ({sorted(CLASES_POSITIVAS_TRAIN)}): "
        f"{int(y_e1.sum()):,} ({y_e1.mean()*100:.2f}%)"
    )

    params_lgb = {
        "objective": "binary",
        "metric": "auc",
        "boosting_type": "gbdt",
        "learning_rate": 0.03,
        "num_leaves": 31,
        "min_child_samples": 200,
        "subsample": 0.8,
        "colsample_bytree": 0.8,
        "n_estimators": 300,
        "n_jobs": -1,
        "random_state": 42,
        "verbose": -1,
    }

    modelo_e1 = lgb.LGBMClassifier(**params_lgb)
    modelo_e1.fit(df_e1[features_base], y_e1)
    modelo_e1.booster_.save_model("modelos/modelo_e1.txt")

    imp_e1 = pd.DataFrame({
        "feature": features_base,
        "gain": modelo_e1.booster_.feature_importance(importance_type="gain"),
        "split": modelo_e1.booster_.feature_importance(importance_type="split"),
    }).sort_values("gain", ascending=False)
    imp_e1.to_csv("modelos/importancia_e1.csv", index=False)

    meta_e1 = {
        "estrategia": "E1_estatico",
        "hasta_periodo": "201910",
        "clases_positivas_train": sorted(CLASES_POSITIVAS_TRAIN),
        "n_filas": int(len(df_e1)),
        "n_features": int(len(features_base)),
        "top_20_features": imp_e1.head(20)["feature"].tolist(),
        "params": params_lgb,
    }
    Path("modelos/metadata_e1.json").write_text(json.dumps(meta_e1, indent=2))
    print("E1 guardado en modelos/modelo_e1.txt | Top 5:", meta_e1["top_20_features"][:5])

    num_cols = [c for c in features_base if pd.api.types.is_numeric_dtype(df_e1[c])][:40]
    df_e1_sorted = df_e1[[COL_CLIENTE, COL_PERIODO, "clase_multiclase"] + num_cols].sort_values(
        [COL_CLIENTE, COL_PERIODO]
    ).copy()

    feat_e2_cols = list(num_cols)
    for c in num_cols:
        prev_val = df_e1_sorted.groupby(COL_CLIENTE, observed=False)[c].shift(1)
        delta_col = f"{c}_delta_slog_lag1"
        df_e1_sorted[delta_col] = slog(df_e1_sorted[c]) - slog(prev_val)
        feat_e2_cols.append(delta_col)

    y_e2 = df_e1_sorted["clase_multiclase"].isin(CLASES_POSITIVAS_TRAIN).astype(int)
    modelo_e2 = lgb.LGBMClassifier(**params_lgb)
    modelo_e2.fit(df_e1_sorted[feat_e2_cols], y_e2)
    modelo_e2.booster_.save_model("modelos/modelo_e2.txt")

    meta_e2 = {
        "estrategia": "E2_deltas_relativos",
        "hasta_periodo": "201910",
        "clases_positivas_train": sorted(CLASES_POSITIVAS_TRAIN),
        "n_filas": int(len(df_e1_sorted)),
        "n_features": int(len(feat_e2_cols)),
        "params": params_lgb,
    }
    Path("modelos/metadata_e2.json").write_text(json.dumps(meta_e2, indent=2))
    print("E2 guardado en modelos/modelo_e2.txt")

if __name__ == "__main__":
    main()
