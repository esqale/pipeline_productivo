import duckdb
import lightgbm as lgb
import numpy as np
import pandas as pd

COL_PERIODO = "foto_mes"
COL_CLIENTE = "numero_de_cliente"

# Ajustá estos montos si tu cátedra usa otros valores exactos
GANANCIA_ACIERTO = 273000.0
COSTO_ENVIO = 7000.0

def main():
    con = duckdb.connect("db/pipeline.duckdb")
    booster = lgb.Booster(model_file="modelos/modelo_e1.txt")
    features = booster.feature_name()

    query = f"""
    WITH meses_disp AS (
        SELECT DISTINCT CAST({COL_PERIODO} AS VARCHAR) AS mes FROM historia
    ),
    base AS (
        SELECT
            *,
            CAST({COL_PERIODO} AS VARCHAR) AS _mes,
            CAST(strftime(strptime(CAST({COL_PERIODO} AS VARCHAR) || '01', '%Y%m%d') + INTERVAL 1 MONTH, '%Y%m') AS VARCHAR) AS _m1,
            CAST(strftime(strptime(CAST({COL_PERIODO} AS VARCHAR) || '01', '%Y%m%d') + INTERVAL 2 MONTH, '%Y%m') AS VARCHAR) AS _m2
        FROM historia
        WHERE CAST({COL_PERIODO} AS VARCHAR) BETWEEN '201901' AND '201910'
    ),
    pres AS (
        SELECT DISTINCT {COL_CLIENTE}, CAST({COL_PERIODO} AS VARCHAR) AS _p FROM historia
    ),
    etiquetado AS (
        SELECT
            b.*,
            CASE WHEN m1.mes IS NOT NULL AND m2.mes IS NOT NULL THEN 1 ELSE 0 END AS _ok_ventana,
            CASE WHEN p1._p IS NOT NULL THEN 1 ELSE 0 END AS _en_m1,
            CASE WHEN p2._p IS NOT NULL THEN 1 ELSE 0 END AS _en_m2
        FROM base b
        LEFT JOIN meses_disp m1 ON b._m1 = m1.mes
        LEFT JOIN meses_disp m2 ON b._m2 = m2.mes
        LEFT JOIN pres p1 ON b.{COL_CLIENTE} = p1.{COL_CLIENTE} AND b._m1 = p1._p
        LEFT JOIN pres p2 ON b.{COL_CLIENTE} = p2.{COL_CLIENTE} AND b._m2 = p2._p
    )
    SELECT *
    FROM etiquetado
    WHERE _ok_ventana = 1 AND _en_m1 = 1
    """

    df = con.execute(query).df()
    df["es_baja2"] = (df["_en_m2"] == 0).astype(int)

    X_eval = pd.DataFrame(index=df.index)
    for c in features:
        if c not in df.columns:
            X_eval[c] = np.nan
        elif pd.api.types.is_numeric_dtype(df[c]) or pd.api.types.is_bool_dtype(df[c]):
            X_eval[c] = pd.to_numeric(df[c], errors="coerce")
        else:
            X_eval[c] = df[c].astype(str).astype("category").cat.codes.replace(-1, np.nan)

    df["score"] = booster.predict(X_eval.to_numpy(dtype=np.float64))

    cortes = list(range(1000, 10500, 500))
    resumen = []
    for k in cortes:
        ganancias_mes = []
        for _, g in df.groupby("_mes"):
            top_g = g.sort_values("score", ascending=False).head(k)
            aciertos = int(top_g["es_baja2"].sum())
            no_aciertos = len(top_g) - aciertos
            gan = aciertos * GANANCIA_ACIERTO - no_aciertos * COSTO_ENVIO
            ganancias_mes.append(gan)
        resumen.append({
            "envios": k,
            "ganancia_media_2019": float(np.mean(ganancias_mes)),
            "ganancia_mediana_2019": float(np.median(ganancias_mes)),
        })

    res_df = pd.DataFrame(resumen)
    mejor = res_df.loc[res_df["ganancia_media_2019"].idxmax()]
    print(res_df.to_string(index=False))
    print(f"\nMáxima ganancia media en 2019: {mejor['ganancia_media_2019']:,.0f} con {int(mejor['envios'])} envíos.")

if __name__ == "__main__":
    main()
