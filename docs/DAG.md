# DAG del pipeline

Un mes = una corrida de `run.py <yyyymm>`. Los pasos corren en orden; si uno lanza un error bloqueante, la corrida se corta, queda registrada y el archivo **no** se mueve a `backup/` (se puede corregir y volver a correr).

```mermaid
flowchart TD
    A[input/yyyymm.csv] --> P1[01 · Ingesta<br/>valida período, mes anterior, no reprocesar<br/>csv → parquet]
    P1 --> P2[02 · Calidad pre<br/>columnas, tipos, duplicados, missings, rangos]
    P2 --> P3[03 · FE<br/>lags + deltas relativos sobre la historia]
    P3 --> P4[04 · Calidad post<br/>PSI y missings en variables top]
    P4 --> P5[05 · Score<br/>E1..En, campeón decide]
    P5 --> O[output/churn_yyyymm.csv]
    P5 --> P6[06 · Target con retraso<br/>completa ganancia realizada de M-2]
    P6 --> P7[07 · Dashboard<br/>regenera reporte.html]
    P7 --> D[dashboards/reporte.html]
    P7 --> B[mueve el csv a backup/]

    P1 -. bloqueante .-> X[Corte con mensaje claro]
    P2 -. bloqueante .-> X
    P4 -. bloqueante .-> X

    P2 & P4 --> DB[(db/pipeline.duckdb)]
    DB <--> P5 & P6 & P7
```

La base la tocan **cinco** de los siete pasos. El 02 y el 04 sólo escriben
(borran las filas de ese mes y las vuelven a insertar, por eso un mes se puede
reprocesar sin duplicar). El 05, el 06 y el 07 además **leen**: el 05 consulta la
historia de ganancia para elegir campeona, el 06 lee los scores que guardó el 05 y
el 07 lee todo para armar el reporte.

El 01 y el 03 no la tocan. El `duckdb.connect()` del 01 es **en memoria**, sólo para
parsear el csv, y decide si el mes ya se procesó mirando los archivos en disco
(`backup/` e `historia/`), no una tabla. El 03 entra historia y sale una tabla en
memoria, sin guardar nada.

## Pasos y owners

| Paso | Archivo | Entrada | Salida | Owner |
|---|---|---|---|---|
| 01 Ingesta | `src/paso01_ingesta.py` | `input/<yyyymm>.csv` | `datos/historia/<yyyymm>.parquet` | |
| 02 Calidad pre | `src/paso02_calidad_pre.py` | parquet del mes | tabla `calidad`, `alertas` | |
| 03 FE | `src/paso03_fe.py` | historia | features del mes | |
| 04 Calidad post | `src/paso04_calidad_post.py` | features | tabla `calidad`, `alertas` | |
| 05 Score | `src/paso05_score.py` | features + `modelos/` | `output/churn_<yyyymm>.csv`, tabla `scores` | |
| 06 Target con retraso | `src/paso06_target_lag.py` | historia M-2, M-1, M | tabla `ganancia` | |
| 07 Dashboard | `src/paso07_dashboard.py` | DuckDB | `dashboards/reporte.html` | |
| Orquestador | `run.py` | período | logs, tiempos, backup | |
