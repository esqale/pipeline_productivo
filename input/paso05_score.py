from pathlib import Path
import duckdb
import lightgbm as lgb
import numpy as np
import pandas as pd

COL_PERIODO = "foto_mes"
COL_CLIENTE = "numero_de_cliente"

def ejecutar_score(
    con: duckdb.DuckDBPyConnection,
    df_mes: pd.DataFrame,
    periodo: str,
    ruta_modelo: str = "modelos/modelo_e1.txt",
    estrategia: str = "E1_estatico",
    top_k_envios: int = 4500,
    es_campeona: bool = True,
    carpeta_output: str = "output",
) -> pd.DataFrame:
    booster = lgb.Booster(model_file=ruta_modelo)
    features = booster.feature_name()

    X_eval = pd.DataFrame(index=df_mes.index)
    for c in features:
        if c not in df_mes.columns:
            X_eval[c] = np.nan
        elif pd.api.types.is_numeric_dtype(df_mes[c]) or pd.api.types.is_bool_dtype(df_mes[c]):
            X_eval[c] = pd.to_numeric(df_mes[c], errors="coerce")
        else:
            X_eval[c] = df_mes[c].astype(str).astype("category").cat.codes.replace(-1, np.nan)

    probs = booster.predict(X_eval.to_numpy(dtype=np.float64))

    df_scores = pd.DataFrame({
        "periodo": str(periodo),
        "numero_de_cliente": df_mes[COL_CLIENTE].astype("int64"),
        "estrategia": estrategia,
        "probabilidad": probs.astype("float64"),
    })
    df_scores = df_scores.sort_values("probabilidad", ascending=False).reset_index(drop=True)
    df_scores["enviar"] = False
    if top_k_envios > 0:
        df_scores.loc[: min(top_k_envios, len(df_scores)) - 1, "enviar"] = True

    # Reemplazar scores previos del mismo período y estrategia si se reintenta
    con.execute(
        "DELETE FROM scores WHERE periodo = ? AND estrategia = ?",
        [str(periodo), estrategia],
    )
    con.register("df_scores_tmp", df_scores)
    con.execute(
        """
        INSERT INTO scores (periodo, numero_de_cliente, estrategia, probabilidad, enviar)
        SELECT periodo, numero_de_cliente, estrategia, probabilidad, enviar
        FROM df_scores_tmp
        """
    )
    con.unregister("df_scores_tmp")

    if es_campeona:
        out_dir = Path(carpeta_output)
        out_dir.mkdir(parents=True, exist_ok=True)
        out_file = out_dir / f"churn_{periodo}.csv"
        clientes_enviar = df_scores.loc[df_scores["enviar"], ["numero_de_cliente"]]
        clientes_enviar.to_csv(out_file, index=False)
        print(f"[{periodo}] Campeona ({estrategia}): {len(clientes_enviar):,} envíos -> {out_file}")

    return df_scores
