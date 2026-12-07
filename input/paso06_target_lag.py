import duckdb

COL_PERIODO = "foto_mes"
COL_CLIENTE = "numero_de_cliente"

def actualizar_ganancia_realizada(
    con: duckdb.DuckDBPyConnection,
    periodo: str,
    estrategia: str = "E1_estatico",
    ganancia_acierto: float = 273000.0,
    costo_envio: float = 7000.0,
) -> dict:
    # Verificar si existen m+1 y m+2 en historia para calcular BAJA+2 real
    meses_disp = {
        r[0]
        for r in con.execute(
            f"SELECT DISTINCT CAST({COL_PERIODO} AS VARCHAR) FROM historia"
        ).fetchall()
    }
    m1, m2 = con.execute(
        """
        SELECT
            CAST(strftime(strptime(? || '01', '%Y%m%d') + INTERVAL 1 MONTH, '%Y%m') AS VARCHAR),
            CAST(strftime(strptime(? || '01', '%Y%m%d') + INTERVAL 2 MONTH, '%Y%m') AS VARCHAR)
        """,
        [str(periodo), str(periodo)],
    ).fetchone()

    con.execute(
        "DELETE FROM ganancia WHERE periodo = ? AND estrategia = ?",
        [str(periodo), estrategia],
    )

    if m1 not in meses_disp or m2 not in meses_disp:
        con.execute(
            """
            INSERT INTO ganancia (periodo, estrategia, ganancia_esperada, ganancia_realizada, estado_realizada)
            SELECT
                ?,
                ?,
                COALESCE(SUM(CASE WHEN enviar THEN probabilidad * ? - (1.0 - probabilidad) * ? ELSE 0.0 END), 0.0),
                NULL,
                'pendiente'
            FROM scores
            WHERE periodo = ? AND estrategia = ?
            """,
            [str(periodo), estrategia, ganancia_acierto, costo_envio, str(periodo), estrategia],
        )
        return {"periodo": periodo, "estado": "pendiente", "ganancia_realizada": None}

    gan_real = con.execute(
        f"""
        WITH presencia_m1 AS (
            SELECT DISTINCT {COL_CLIENTE}
            FROM historia
            WHERE CAST({COL_PERIODO} AS VARCHAR) = ?
        ),
        presencia_m2 AS (
            SELECT DISTINCT {COL_CLIENTE}
            FROM historia
            WHERE CAST({COL_PERIODO} AS VARCHAR) = ?
        ),
        evaluacion AS (
            SELECT
                s.numero_de_cliente,
                s.enviar,
                CASE
                    WHEN p1.numero_de_cliente IS NOT NULL AND p2.numero_de_cliente IS NULL THEN 1
                    ELSE 0
                END AS es_baja2
            FROM scores s
            LEFT JOIN presencia_m1 p1 ON s.numero_de_cliente = p1.numero_de_cliente
            LEFT JOIN presencia_m2 p2 ON s.numero_de_cliente = p2.numero_de_cliente
            WHERE s.periodo = ? AND s.estrategia = ? AND s.enviar = TRUE
        )
        SELECT
            COALESCE(SUM(CASE WHEN es_baja2 = 1 THEN ? ELSE -? END), 0.0)
        FROM evaluacion
        """,
        [m1, m2, str(periodo), estrategia, ganancia_acierto, costo_envio],
    ).fetchone()[0]

    con.execute(
        """
        INSERT INTO ganancia (periodo, estrategia, ganancia_esperada, ganancia_realizada, estado_realizada)
        SELECT
            ?,
            ?,
            COALESCE(SUM(CASE WHEN enviar THEN probabilidad * ? - (1.0 - probabilidad) * ? ELSE 0.0 END), 0.0),
            ?,
            'calculada'
        FROM scores
        WHERE periodo = ? AND estrategia = ?
        """,
        [str(periodo), estrategia, ganancia_acierto, costo_envio, float(gan_real), str(periodo), estrategia],
    )
    return {"periodo": periodo, "estado": "calculada", "ganancia_realizada": float(gan_real)}
