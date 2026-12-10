# Cómo funciona el pipeline, de cero

Esta es la explicación larga, para **entender** y poder contestar preguntas. No es un
resumen: va paso por paso, con cada métrica explicada (qué mide, cómo se calcula, qué
valor vimos y qué significa ese valor) y con el **por qué** de cada decisión, incluido
qué otra cosa se probó y por cuánto perdió.

Si lo que necesitás es *correr* el pipeline el día de la entrega, esto no es el
documento: es [EN_CLASE.md](EN_CLASE.md). Si querés la tabla resumida de experimentos,
es [estrategias_probadas.md](estrategias_probadas.md). Si querés el número exacto de un
experimento, está en [hallazgos.md](hallazgos.md). Acá está el hilo que une todo eso.

---

## Índice

1. [El negocio: de dónde sale cada número de plata](#1-el-negocio)
2. [El dato: por qué todo llega con dos meses de retraso](#2-el-dato)
3. [Las métricas, una por una](#3-las-métricas)
4. [El recorrido de un mes: los siete pasos](#4-el-recorrido-de-un-mes)
5. [Cómo se entrena el modelo](#5-cómo-se-entrena-el-modelo)
6. [El corte: a quién se le manda](#6-el-corte)
7. [Las dos estrategias y cómo se elige la campeona](#7-las-dos-estrategias)
8. [Todo lo que probamos y no entró](#8-lo-que-probamos-y-no-entró)
9. [Las validaciones](#9-las-validaciones)
10. [La operación: el reloj, la VM, los errores](#10-la-operación)
11. [Preguntas que te pueden hacer, con la respuesta corta](#11-preguntas-con-respuesta-corta)
12. [Lo que no sabemos](#12-lo-que-no-sabemos)
13. [Los 44 archivos, en el orden en que se hicieron](#13-los-44-archivos)

---

<a name="1-el-negocio"></a>
## 1. El negocio: de dónde sale cada número de plata

### Qué nos piden

El banco nos pasa, todos los meses, una foto de su cartera: una fila por cliente, unas
150 columnas con lo que ese cliente tiene y hace (saldos, consumos, tarjetas, sueldo,
antigüedad). Nos pregunta **a quién le manda un estímulo de retención** —una llamada,
una oferta— para que no se vaya.

No nos pregunta "quién se va a ir". Nos pregunta a quién gastarle plata. Son dos
preguntas distintas y la diferencia es todo el trabajo.

### La plata

| | monto |
|---|---|
| Un cliente que se iba, lo estimulamos y lo retenemos | **+ $1.072.500** |
| Un cliente que no se iba y lo estimulamos igual | **− $27.500** |
| Un cliente que se iba y no lo estimulamos | $0 (plata que dejamos sobre la mesa) |

Están en [`src/config.py`](../src/config.py) como `GANANCIA_ACIERTO` y
`COSTO_ESTIMULO`, en un solo lugar, sin números sueltos en el medio del código.

> **Ojo con esto, es un cambio contra la competencia 1.** Ahí eran 780.000 y 20.000.
> Si alguien compara ganancias con la competencia anterior, toda la plata de ahora es
> un 37,5% más alta por el cambio de premio, no porque el modelo sea mejor.

### El umbral del 2,5%: el número más importante del pipeline

Estimular a un cliente es una apuesta. Si la probabilidad de que se vaya es `p`:

```
ganancia esperada de estimularlo  =  p × 1.072.500  −  (1 − p) × 27.500
```

Eso vale cero cuando:

```
p × 1.072.500 = (1 − p) × 27.500
p = 27.500 / (1.072.500 + 27.500) = 27.500 / 1.100.000 = 0,025
```

**Si `p` > 2,5%, estimular paga. Si `p` < 2,5%, estimular pierde plata.** Esa es toda la
regla de corte del pipeline, y está en una línea:

```python
UMBRAL = COSTO_ESTIMULO / (GANANCIA_ACIERTO + COSTO_ESTIMULO)   # 0,025
```

Lo importante, y la pregunta que más probablemente te hagan: **ese número no sale de
los datos.** No se tuneó, no se buscó, no se validó contra nada. Sale de la aritmética
del negocio. Es el "punto de equilibrio" o "corte deducido", y en la sección 6 está por
qué eso es una ventaja y no una limitación.

La contracara: el umbral sólo sirve si la probabilidad que le damos es **honesta**, o
sea si cuando el modelo dice 3% de verdad se va el 3% de esos clientes. De ahí sale la
mitad de las decisiones del pipeline (el desinflado, el objetivo sin pesos, la decisión
de no calibrar, el veto por probabilidad media).

---

<a name="2-el-dato"></a>
## 2. El dato: por qué todo llega con dos meses de retraso

### La clase no viene en el archivo. Se deduce.

El csv de cada mes **no** trae una columna que diga si el cliente se fue. De hecho, si
la trajera, el pipeline corta la corrida a propósito (paso 02): sería mirar la
respuesta.

La clase se deduce de la **presencia**: si un cliente está en un mes y en los siguientes
ya no está, se fue. La cátedra define tres clases:

| clase | significa |
|---|---|
| `CONTINUA` | sigue estando |
| `BAJA+1` | está este mes, el que viene ya no está |
| `BAJA+2` | está este mes, está el que viene, y al siguiente ya no está |

**La que paga es `BAJA+2` y sólo ésa.** El motivo es operativo: el estímulo tarda en
hacer efecto. A un cliente que ya se va el mes que viene (`BAJA+1`) llamarlo hoy no
sirve, la decisión ya está tomada. El que todavía está a dos meses de irse es el que se
puede recuperar.

En el código, eso es esta función ([`paso05_score.py`](../src/paso05_score.py)):

```python
def baja2(feats, meses):
    """True donde el cliente es BAJA+2: esta en m, esta en m+1, no esta en m+2."""
```

y literalmente se calcula comparando tres listas de `numero_de_cliente`: los del mes
`m`, los de `m+1` y los de `m+2`.

### La consecuencia: el retraso de dos meses

Si para saber la clase del mes `m` hace falta la foto de `m+2`, entonces:

- Parado en el mes **M** (el que acabamos de recibir), el mes más nuevo del que
  **conocemos la clase** es **M−2**: para etiquetarlo hacían falta M−1 y M, y los dos
  están.
- Y el mes más nuevo con el que el pipeline **entrena** es **M−3**, que es uno menos.
  **Ojo acá, porque es la pregunta fina:** M−2 ya tiene etiqueta, así que *técnicamente*
  se podría entrenar con él. No se hace por dos razones. La primera: la etiqueta de M−2
  depende del archivo **que acaba de llegar**, y si ese archivo viniera incompleto, todo
  cliente que falte en él parecería una baja y entrenaríamos sobre una mentira. La de
  M−3 se cerró el mes pasado, con un archivo que ya vimos entero. La segunda, que es la
  que decidió: **lo medimos y pierde**. Entrenar con `[M−4, M−3, M−2]` da −25 M en 2019
  y −14 M en 2020 (§8.5).

De ahí salen tres cosas que si no entendés esto parecen arbitrarias:

1. **La ventana de entrenamiento es `[M−5, M−4, M−3]`** (`config.VENTANA_TRAIN =
   (5, 4, 3)`): los tres meses etiquetados más nuevos. No es "los tres meses
   anteriores", es "los tres más nuevos que ya tienen respuesta".
2. **El paso 06 no evalúa el mes que acabás de correr, evalúa M−2.** La ganancia real
   de lo que entregamos hoy aparece en el reporte dos meses después.
3. **201911 y 201912 están prohibidos como meses de entrenamiento**, aunque sean 2019:
   la etiqueta de 201911 necesita 202001 y la de 201912 necesita 202002, que son meses
   reservados. El último mes legítimo de 2019 es **201910**. Esto está forzado en
   código: `verificar()` en [`tools/lab2019.py`](../tools/lab2019.py) corta cualquier
   experimento que los pida. Es fácil equivocarse sin darse cuenta, porque el parquet
   de features los trae calculados igual.

### Cuánta historia hace falta para procesar un mes

El feature engineering usa lags de 1 y 2 meses y ventanas de 3 meses. El mes más viejo
que se entrena es **M−5**, y para calcularle el lag2 y la ventana de 3 hay que leer dos
meses más atrás: hasta **M−7**. La ventana de lectura configurada son **9 meses**
(`MESES_HISTORIA_FE = 9`, o sea M hasta M−8), así que lee **un mes de más**. Es
inofensivo —cuesta unos segundos de lectura y nada más— y está anotado en el repo; si
alguien pregunta, la respuesta es "necesita 8 y lee 9".

Y por eso **el orden de los meses no es opcional**: para procesar 202008 tiene que estar
202007 en la historia. El pipeline lo verifica en el paso 01 y corta con un mensaje
claro si falta.

---

<a name="3-las-métricas"></a>
## 3. Las métricas, una por una

Esta sección es la que más conviene tener masticada: casi toda pregunta difícil es "¿y
eso cómo lo mediste?".

### 3.1 Ganancia

**Qué mide.** La plata, directamente. Es la métrica que decide todo en este proyecto.

**Cómo se calcula** ([`paso06_target_lag.py`](../src/paso06_target_lag.py)):

```
ganancia = 1.072.500 × aciertos − 27.500 × estímulos errados
```

donde *acierto* es un cliente al que le mandamos el estímulo y era `BAJA+2` de verdad.
No se estima: se cuenta, con las tres fotos en la mano, dos meses después.

**Qué valores vimos.** En 202001, el primer mes cerrado de verdad: E1 ganó
**$246.510.000** y E2 **$249.507.500**, con 521 `BAJA+2` reales en la cartera. En el
banco de pruebas de 2019 (cinco meses sumados) la configuración actual da unos
**1.285 millones**.

**Qué significa.** Un acierto vale 39 estímulos errados (1.072.500 / 27.500). O sea: el
modelo puede equivocarse 38 veces por cada acierto y todavía estar ganando plata. Eso
explica por qué el umbral es tan bajo (2,5%) y por qué mandar de más no es tan grave
como parece... hasta que es mucho de más.

**El error clásico que evitamos.** Comparar ganancias de **dos meses distintos** no
dice nada: cada mes tiene su propia cantidad de bajas. Todas nuestras comparaciones son
dentro del mismo mes o sumando los mismos meses para las dos estrategias.

### 3.2 Techo y "% del techo"

**Qué mide.** El techo es **lo máximo que se podía ganar con ese orden de clientes**, o
sea cortando en el mejor lugar posible mirando la respuesta. Es un número que sólo se
puede calcular después, haciendo trampa a propósito.

**Cómo se calcula.** Se ordenan los clientes por probabilidad de mayor a menor, se van
sumando (+1.072.500 si era `BAJA+2`, −27.500 si no) y se toma el máximo de esa suma
acumulada:

```python
techo = float(np.max(np.cumsum(np.where(paga[orden], GANANCIA_ACIERTO, -COSTO_ESTIMULO))))
```

**Para qué sirve.** Para separar dos culpas distintas:

- **Ordenar mal**: el modelo no distingue quién se va. Eso baja el techo.
- **Cortar mal**: el modelo ordena bien pero mandamos a demasiados o a muy pocos. Eso
  deja la ganancia lejos del techo.

Sin esta separación no se puede saber qué arreglar. Fue lo que nos dejó ver que el corte
era la parte frágil del pipeline, no el modelo (`hallazgos.md` §3).

**Qué valores vimos.** El corte deducido saca entre **97% y 99,3%** del techo de su
propio modelo. En 202001, las dos estrategias al **96%**.

**Qué significa un 98%.** Que de toda la plata que ese modelo podía generar, el corte
automático agarra el 98%, y el 2% que falta es lo máximo que podría ganar alguien que
eligiera el corte perfecto sabiendo el futuro. Ese 2% es el tamaño real del premio por
mejorar el corte: chico. Por eso dejamos de trabajar en el corte.

### 3.3 AUC

**Qué mide.** Sólo el **orden**. Es la probabilidad de que, si agarrás un cliente que se
fue y uno que se quedó al azar, el modelo le haya dado más probabilidad al que se fue.
No mira el corte, no mira la calibración: sólo si el ranking está bien armado.

**Cómo se calcula** (en [`paso06_target_lag.py`](../src/paso06_target_lag.py), por
rangos de Mann-Whitney, sin `sklearn` porque no es dependencia del proyecto):

```
AUC = (suma de los rangos de los positivos − n₁(n₁+1)/2) / (n₁ × n₀)
```

Un detalle que no es cosmético: **los empates llevan rango promedio**. La mayoría de los
clientes tiene probabilidad casi cero, y si no se promedian los empates el AUC sale
inflado.

**Escala.** 0,5 = azar. 1,0 = perfecto. En este problema andamos en **0,90–0,92**.

**Qué significa 0,91.** Que si tomás al azar un cliente que se fue y uno que se quedó, el
91% de las veces el modelo le puso más probabilidad al que se fue. Suena buenísimo, y lo
es, pero…

**Por qué el AUC NO decide nada acá.** Esto es importante y es contraintuitivo:

- El AUC mejora con 200 árboles y la **ganancia** mejora con 500. Si hubiéramos elegido
  por AUC, habríamos elegido mal (§17.2).
- Los modelos de Optuna tenían mejor AUC y **menos** ganancia (§13).
- El experimento de `BAJA+1` sube el AUC en todos los grupos de semillas y **pierde
  plata** al corte propio.

El motivo es simple: el AUC resume **todo** el ranking, y a nosotros nos importan sólo
los primeros ~4.000 clientes de 160.000, más la calibración justo alrededor del 2,5%. Un
modelo puede ordenar mejor el medio de la tabla (y subir el AUC) sin cambiar nada donde
se decide la plata. Usamos el AUC como **diagnóstico** —"¿empeoró el orden o empeoró el
corte?"— nunca como criterio de decisión.

### 3.4 PSI (Population Stability Index)

**Qué mide.** Cuánto se **corrió la distribución** de una variable entre el mes anterior
y este. Es el detector de drift: avisa que el dato de entrada cambió, **sin necesidad de
etiquetas**. Es lo único que puede sonar el mismo día.

**Cómo se calcula** ([`paso04_calidad_post.py`](../src/paso04_calidad_post.py)):

1. Se parte el mes de referencia en 10 deciles (los cortes salen **del mes de
   referencia**, no del nuevo).
2. Se mira qué fracción de cada mes cae en cada bin: `a` el viejo, `b` el nuevo.
3. `PSI = Σ (b − a) × ln(b / a)`

**Escala, que es la de uso corriente en la industria:**

| valor | lectura |
|---|---|
| < 0,10 | estable, no pasó nada |
| 0,10 – 0,25 | se movió algo, mirar |
| > 0,25 | se movió mucho |

**Qué valores vimos.** En los meses tranquilos de 2020 el **PSI mediano** de las 30
variables vigiladas era **0,008**. En 202006 (el mes del quiebre, pandemia + archivo con
columnas apagadas) saltó a **0,081**, con **14 variables por encima de 0,25** y algunas
en 12. Un PSI de 12 no es un error de cálculo: pasa cuando la columna vale 0 para el
100% de los clientes.

**Un detalle fino que está en el código y conviene saber explicar.** Hay variables que
son **fechas crudas** (`Visa_Finiciomora`, `fultimo_cierre`, `Fvencimiento`,
`fechaalta`). Son un día del calendario, así que de un mes al siguiente la distribución
entera se corre ~30 lugares y el PSI estalla **sin que haya pasado nada**. Antes
tiraban alerta roja todos los meses, y una alerta que suena siempre enseña a no mirar
las alertas. La solución: antes de medirles el PSI se les resta la **moda del mes**
(el día del cliente típico), así se saca el corrimiento común y queda sólo el cambio de
forma. Verificado con datos reales: en 202003→202004 el PSI de esas variables baja de
12,13 a 1,69 y de 7,63 a 0,36 (el ruido se fue), y en 202005→202006 **sube** de 2,61 a
4,07 (el mes roto de verdad sigue apareciendo, que es lo que queremos).

Y está hecho en el paso 04 y **no** en el feature engineering a propósito: el síntoma
era una alerta que miente, no un modelo que anda mal. El modelo queda idéntico.

### 3.5 Tasa de envío y probabilidad media

Son las dos métricas de **salud** del modelo, y las usa el veto de la regla
campeón–retador (sección 7).

- **Tasa de envío** = qué fracción de la cartera estamos estimulando. En operación
  normal E1 manda ~2,5–3% (unos 4.000–4.800 clientes de ~160.000).
- **Probabilidad media** = el promedio de la probabilidad que el modelo le pone a toda
  la cartera. Normal: bastante por debajo del 2,5% (en el orden del 1%), porque la
  enorme mayoría de los clientes no se va.

**Qué significa que la probabilidad media pase el 2,5%.** Que el modelo está diciendo
que **conviene estimular al cliente promedio**. Eso no es un mes raro: es un modelo
roto. Por eso el límite absoluto del veto no es un número inventado, es el mismo
`UMBRAL`.

**El caso real que justifica todo esto**: medimos un modelo que pasó de mandar **4.800
clientes a mandar 39.386** (§4). Esa señal se ve el mismo día. La ganancia, que diría lo
mismo, tarda dos meses.

### 3.6 Desvío entre semillas (la "vara")

**Qué mide.** Cuánta de la diferencia entre dos corridas es simplemente **suerte**.

**Cómo se mide.** Se arman grupos de semillas que **no comparten ninguna** (grupos
disjuntos), se corre exactamente la misma receta en cada uno y se mira cuánto se
separan los resultados.

**Qué valores vimos.** Con 5 semillas, cuatro grupos disjuntos de la misma receta dan un
desvío de **7,2 M** y hasta **20 M** entre el mejor y el peor grupo. Con 10 semillas, el
desvío cae a **2,1 M**.

**Qué significa, y por qué es la métrica más importante de todas.** Que **cualquier
mejora menor a esos ~7 M, medida con un solo grupo de 5 semillas, es indistinguible de
la suerte.** Es la vara contra la que hay que leer todos los demás números: si un
experimento "gana 5 M" y la vara es 7 M, el experimento no ganó nada, ganó la lotería de
semillas. Esto nos hizo descartar varias mejoras que parecían reales, y es la razón por
la que subimos a 10 semillas.

### 3.7 k óptimo

**Qué mide.** Cuántos clientes **habría** que haber mandado ese mes para ganar el
máximo. Es el corte perfecto, calculable sólo después.

**Qué valores vimos.** Entre **3.010 y 5.148** en cinco meses consecutivos de 2019.

**Qué significa.** Que el k óptimo **se mueve mucho**, casi un 70% entre el mínimo y el
máximo. Por eso copiar el k del mes pasado (tunear un top-k) es copiar un número que ya
cambió, y por eso el umbral deducido le gana (sección 6).

---

<a name="4-el-recorrido-de-un-mes"></a>
## 4. El recorrido de un mes: los siete pasos

Un mes = una corrida de `uv run run.py 202007`. El orquestador
([`run.py`](../run.py)) corre siete pasos en orden, mide cuánto tarda cada uno y escribe
un log en `logs/202007.log`.

La arquitectura es deliberadamente simple: **un archivo por paso**, todos con la misma
forma (`run(ctx)`), y un objeto `Contexto` que se va pasando de paso en paso con el
período, las alertas, los tiempos y las features. Se lee de punta a punta y se puede
reemplazar un paso sin tocar los otros.

Hay **dos clases de problema**, y la diferencia no es cosmética:

| | qué pasa | cuándo se usa |
|---|---|---|
| **`ErrorBloqueante`** | corta la corrida, el csv **no** se mueve a `backup/` | sólo si es imposible producir una recomendación correcta |
| **Alerta** | queda en el log y en el reporte, la corrida sigue | todo lo demás |

El criterio: **cortar es caro** (el mes queda sin recomendación) y **una alerta que
nadie mira es inútil**. Así que corta sólo lo que hace falsa la salida.

### Paso 01 · Ingesta ([`paso01_ingesta.py`](../src/paso01_ingesta.py))

**Qué hace.** Lee `input/<yyyymm>.csv` y lo guarda como parquet en `datos/historia/`.

**Corta si:** el período no tiene formato `yyyymm`; no existe el archivo; **el mes ya
fue procesado** (la consigna dice que cada archivo se procesa una sola vez, y el
chequeo es que esté en `backup/` o ya en la historia); falta el mes anterior en la
historia; el csv no se puede leer como csv separado por comas; `numero_de_cliente` o
`foto_mes` traen algo que no es un número entero.

**La decisión interesante: los tipos NO se adivinan.** Lo normal sería
`read_csv_auto`, que mira el archivo y decide el tipo de cada columna. El problema: si
la cátedra mete `abc` en una columna de montos, esa columna **entera** pasa a texto y el
feature engineering se cae seis minutos después con un error incomprensible. Acá los
tipos están fijos: los dos ids a `BIGINT`, **todo lo demás a `DOUBLE`**, con `TRY_CAST`.

`TRY_CAST` es la clave: lo que no se puede convertir queda **vacío** en vez de hacer
fallar todo. Entonces un valor roto cuesta sólo ese valor, la corrida sigue, y una
alerta dice qué columna y cuántos valores (con un ejemplo). El mes nuevo queda con
exactamente los mismos tipos que la historia de 2019.

`""`, `NA`, `NULL`, `null` y `None` cuentan como **vacíos legítimos**, no como valores
rotos: no generan alerta.

Las columnas de clase pasan **sin tocar**, a propósito, para que el paso 02 las vea y
corte.

### Paso 02 · Calidad sobre el crudo ([`paso02_calidad_pre.py`](../src/paso02_calidad_pre.py))

**Qué hace.** Revisa el archivo **antes** de gastar minutos construyendo variables. La
idea: si el archivo está roto, conviene enterarse en el segundo 2 y no en el minuto 6.

Esto es, en la práctica, **el EDA convertido en código que corre todos los meses**. El
EDA a mano se hace una vez y se olvida; esto se ejecuta solo, cada mes, y avisa.

**Corta si:**

| chequeo | por qué corta |
|---|---|
| el archivo no tiene filas | no hay nada que recomendar |
| falta `numero_de_cliente` o `foto_mes` | todo el pipeline las usa por nombre |
| **viene una columna de clase** | el input no puede traer la respuesta |
| el `foto_mes` de adentro no es el mes del nombre del archivo | el FE lo armaría igual y fallaría 35 s después |
| hay `numero_de_cliente` repetido | no se puede entregar dos recomendaciones para el mismo cliente |
| faltan columnas que sí estaban el mes pasado | el modelo las espera |

El **orden** de estos chequeos importa y salió de probarlo: el chequeo de columnas clave
está **antes** que el de duplicados, porque un csv con punto y coma como separador lo lee
duckdb como **una sola columna**, y entonces el chequeo de duplicados salía por un
`AttributeError` pelado en vez de decir "falta `numero_de_cliente`". Hoy el mensaje
dice cuántas columnas vio y cuál es la primera, que es la pista de que el separador está
mal.

**Sólo avisa si:**

| chequeo | umbral | por qué no corta |
|---|---|---|
| columnas nuevas | cualquiera | el modelo las ignora |
| la cantidad de clientes cambió mucho | ±15% (`SALTO_FILAS`) | puede ser real |
| una columna se vació de golpe | +20 puntos de vacíos (`SALTO_MISSING`) | LightGBM puntúa igual con vacíos |
| **columnas apagadas** | un solo valor cubre al 99,9% hoy y cubría ≤99% el mes pasado | ídem |
| infinitos | cualquiera | ídem |

**Las "columnas apagadas" son un hallazgo propio y vale la pena contarlo.** Son columnas
que llegan con el **mismo valor** (típicamente 0) para casi todos los clientes. No son
nulos, así que el chequeo de vacíos **no las ve**. Las encontramos mirando el archivo de
entrada en el reporte: **47 columnas en 202006**, 14 en 201910, 6 en 202002. Eso explicó
el PSI de 12 en `mcuentas_saldo`, que no era un bug de cálculo: la columna valía 0 para
el 100% de los clientes.

Las dos condiciones importan: hay columnas que son casi todo cero **siempre** (productos
que casi nadie tiene) y de esas no hay nada que avisar. La alerta salta sólo si **antes
variaba y ahora no**.

Y van todas en **una sola alerta**, con las que alimentan variables importantes del
modelo primero: en 202006 eran decenas, y una línea por columna no la lee nadie.

### Paso 03 · Feature engineering ([`paso03_fe.py`](../src/paso03_fe.py) + [`src/fe.py`](../src/fe.py))

**Qué hace.** Arma el panel de **9 meses** y construye las variables: **154 columnas de
entrada → ~1.280 variables**.

Las features **no ven la clase**, nunca. La clase se deriva aparte, en el paso 05.

**Las variables que se construyen**, familia por familia:

| familia | qué es | para qué |
|---|---|---|
| `_lag1`, `_lag2` | el valor del mes anterior y de dos meses atrás | nivel pasado |
| `_delta1`, `_delta2` | la diferencia contra esos meses | cuánto cambió, en pesos |
| `_ratiolag1` | el valor dividido el del mes pasado | cuánto cambió, en proporción |
| `_avg3`, `_min3`, `_max3` | promedio, mínimo y máximo de los últimos 3 meses | el nivel habitual del cliente |
| `_ratioavg3`, `_ratiomax3` | el valor contra su propio promedio / máximo | "¿está por debajo de lo suyo?" |
| `_tend3` | la **pendiente** por cuadrados mínimos de los últimos 3 valores | si viene cayendo o subiendo |

La idea de fondo: **un cliente que se va no se reconoce por su nivel, se reconoce por su
caída relativa a sí mismo.** Un saldo de $50.000 no dice nada; un saldo de $50.000 en
alguien que tenía $500.000 hace dos meses, sí. Por eso casi todas las variables son
razones y diferencias contra el propio pasado del cliente, no valores absolutos.

**El bug de lags que encontramos y que vale la pena saber contar.** Lo normal es
`groupby(cliente).shift(1)`, que toma la **fila anterior** de ese cliente. Si al cliente
le falta un mes (porque no estaba en la cartera), esa fila anterior es la de **dos** meses
atrás, y el `lag1` trae un valor que no corresponde — **sin avisar**. Con el panel de
2019 completo casi no se nota; con meses rotos, se nota en todos lados.

La solución es barata: antes del `shift` se completa la **grilla (cliente × mes)** con
filas vacías. Sobre una grilla completa, la fila anterior **es** el mes anterior. Después
se tiran las filas de relleno. El código está en `fe.construir`:

```python
grilla = pd.MultiIndex.from_product([clientes, meses], ...)
g = df.set_index([...])[base].reindex(grilla)
```

**Qué NO entra, y por qué** (esto es tan importante como lo que entra):

- **`foto_mes` queda afuera del modelo**, a propósito. Es el número del mes: si entra, el
  modelo aprende *el mes* en vez de aprender *al cliente*. Ya se nos colό una vez en un
  experimento, así que está excluido explícitamente en `fe.columnas_modelo`.
- **Las variables `Visa_*` y `Master_*` no reciben historia** (`historia_de_resumen`).
  Son la foto del último resumen de la tarjeta y dependen de **qué día cierra**, que se
  corre con el calendario. Entran crudas, sin lags ni ventanas: su "historia" sería ruido
  con cara de información.
- **Las fechas de cierre se centran contra la moda del mes** (`RESTAR_MODA`), por la misma
  razón: lo que importa no es el día del calendario, es cuántos días está el cliente
  contra el resto.

Hay además una función `percentil_cero_fijo` (el lugar del cliente dentro de su mes,
conservando el signo y el cero), que **existe pero no se usa en producción**: la probamos
dos veces, en dos montajes distintos, y perdió las dos. Queda en el código porque la usan
los experimentos.

### Paso 04 · Calidad sobre lo construido ([`paso04_calidad_post.py`](../src/paso04_calidad_post.py))

**Qué hace.** El paso 02 mira el archivo **tal como llegó**; éste mira **lo que el modelo
va a comer**, que no es lo mismo. Una columna puede llegar entera y producir igual
variables rotas: un lag que quedó todo en NA, una razón que explotó, un `0/0`.

**Sobre qué mide.** No sobre las 1.280 variables: sobre las **30 más importantes** según
la importancia por ganancia del modelo E2 guardado (`TOP = 30`). Vigilar 1.280 cosas es
no vigilar ninguna.

**Qué mide.** Dos cosas contra el mes anterior: **PSI** (§3.4) y **fracción de vacíos**.

**Corta sólo si** más de la **mitad** de esas 30 variables quedó **completamente vacía**
(`MAX_VACIAS = 0.5`). Ahí el archivo está roto de verdad y la recomendación no sería
confiable.

**Por qué no corta con unas pocas vacías**, que es una decisión que costó encontrar: lo
descubrió la batería de pruebas. En un 202008 fabricado a partir de 202006,
`ctarjeta_visa_transacciones_ratioavg3` y `_ratiomax3` quedaron vacías **para todos los
clientes**, porque la columna origen vale 0 para el 100% desde 202006 y la razón contra
el promedio de 3 meses da `0/0`. Con el chequeo estricto, **202008 se cortaba y quedaba
sin recomendación**. Y LightGBM puntúa perfectamente con vacíos — el modelo ya convivía
con 14 columnas apagadas en 201910.

**El drift NUNCA corta.** Por grande que sea el PSI, sólo avisa. Esta es una de las
decisiones más importantes del pipeline y tiene evidencia dura detrás: en 2020 el mundo
se movió de verdad, y si el pipeline se cortara por drift **se habría cortado en 202006,
justo el mes en que más falta hacía mandar algo**. El monitoreo sirve para decir *no te
confíes de este mes*, no para decidir por nosotros.

Y una cosa que conviene saber decir, porque es la mejor defensa del paso 04: **detectó el
quiebre de 202006 el mismo día, sin ver una sola etiqueta** (PSI mediano de 0,008 a
0,081, catorce variables sobre 0,25). Con las etiquetas en la mano, ese quiebre se
encontró meses después.

### Paso 05 · Score ([`paso05_score.py`](../src/paso05_score.py))

El corazón. Entrena, puntúa con las dos estrategias, elige quién manda y escribe la
salida. Tiene su propia sección completa: **secciones 5, 6 y 7**.

Lo que deja:

- `output/churn_<mes>.csv` con `numero_de_cliente`, `probabilidad`, `enviar`,
  `estrategia`. **Una sola fila por cliente y una sola recomendación**, que es lo que
  pide la consigna.
- En la base: las probabilidades y los envíos de **todas** las estrategias, no sólo de
  la campeona. Eso es lo que después permite saber si el retador lo hubiera hecho mejor.

### Paso 06 · Target con retraso ([`paso06_target_lag.py`](../src/paso06_target_lag.py))

**Qué hace.** Cierra la ganancia **real** del mes **M−2** (sección 2). No mira el mes que
se acaba de procesar: mira dos atrás, busca a quién habíamos recomendado estimular, y
cuenta.

**Qué guarda, por estrategia:** enviados, aciertos, ganancia, **techo**, total de
`BAJA+2` reales y **AUC**.

**Para todas las estrategias, no sólo la que mandó.** Esa es la única forma de saber si
el retador lo hubiera hecho mejor, que es de lo que se alimenta la regla
campeón–retador.

Si la que mandó no fue la mejor, levanta una alerta que lo dice con el monto de
diferencia. No es un reproche: es la señal que puede cambiar al campeón dos meses
después.

### Paso 07 · Dashboard ([`paso07_dashboard.py`](../src/paso07_dashboard.py))

**Qué hace.** Regenera `dashboards/reporte.html`, que es **acumulativo**: se actualiza
con cada mes y nunca borra lo anterior.

Está organizado **por preguntas** (las de negocio y las de data scientist), con selector
de mes, y muestra el estado de cada mes: *historia*, *cerrado* (ya sabemos cuánto
ganamos) o *pendiente hasta M+2*. Guarda por mes las alertas, los tiempos de cada paso,
la configuración con la que se corrió y un **análisis del archivo de entrada** (que es
donde aparecieron las columnas apagadas).

Es un html suelto, **sin dependencias**: los datos van embebidos como JSON y los
gráficos son SVG hechos a mano. Se abre con doble clic en cualquier máquina.

2019 entra sólo como dato y cartera, **sin ganancia ni curvas**: no pasó por el pipeline,
y puntuarlo ahora daría números optimistas que no son comparables con los meses reales.

---

<a name="5-cómo-se-entrena-el-modelo"></a>
## 5. Cómo se entrena el modelo

### 5.1 El algoritmo y el objetivo

**LightGBM**, clasificación binaria. El objetivo es **`BAJA+2` contra todo el resto**,
**sin pesos**:

```python
PARAMS_LGB = dict(objective="binary", learning_rate=0.027, num_leaves=31,
                  min_data_in_leaf=200, feature_fraction=0.5, max_bin=255,
                  verbosity=-1, num_threads=8)
```

**Por qué binario y no las tres clases.** Porque la plata sólo la paga `BAJA+2`.
Predecir bien `BAJA+1` no sirve para nada: a esa gente no le vamos a mandar nada.

**Por qué sin pesos** (o sea, por qué `BAJA+1` no entra como positivo con peso): porque
el umbral deducido necesita una probabilidad **honesta**, y meter `BAJA+1` como positivo
infla la probabilidad y rompe el significado del 2,5%. Lo medimos en serio y está en la
sección 8.

**Por qué estos hiperparámetros.** Son los del notebook de la competencia 1. Corrimos
Optuna con 100 trials y métrica de ganancia para reemplazarlos y **ganó el default** —
sección 8.

Lo único que vale la pena entender de los parámetros: **`feature_fraction = 0,5`**
significa que cada árbol ve sólo la mitad de las variables, elegida al azar. Eso ya es
una poda de variables, hecha por el algoritmo, distinta en cada árbol. Es el motivo de
fondo por el que **podar variables a mano no sirve** (sección 8).

### 5.2 Undersampling: tirar negativos para que entre en el reloj

**El problema.** `BAJA+2` es ~0,3% de la cartera. Entrenar con los ~160.000 clientes ×
3 meses es lento y la enorme mayoría de las filas son negativos que se parecen entre sí.

**Qué hacemos.** Se quedan **todos** los positivos y sólo el **20%** de los negativos
(`RETENCION = 0.2`).

**Cómo se eligen esos negativos.** Acá hay una decisión fina que ya nos salvó una vez. El
sorteo **no** puede depender de la posición de la fila: tiene que salir del **contenido**
(cliente, mes, semilla). El código es un hash:

```python
def sorteo(cli, mes_i, semilla):
    """Un numero en [0,1) por (cliente, mes, semilla), sin mirar las otras filas."""
```

**Por qué.** Si dependiera de la posición, dos corridas que cargaron distintos meses
elegirían **distintos** negativos y dejarían de ser comparables. Nos pasó, y lo cazó un
control que comparaba dos formas de correr lo mismo (`hallazgos.md` §3). Con el hash,
rehacer un mes da un resultado **idéntico byte a byte**, y eso lo verificamos.

**El problema que crea el undersampling, y cómo se arregla.** Si tiramos el 80% de los
negativos, el modelo ve un mundo donde las bajas son 5 veces más frecuentes de lo real,
y **sus probabilidades salen infladas ~5 veces**. Si comparás esa probabilidad inflada
contra el 2,5%, **mandás 39.386 clientes en vez de 4.800**.

El arreglo es una línea de álgebra, no un modelo:

```python
def desinflar(p, s=RETENCION):
    odds = s * p / (1.0 - p)
    return odds / (1.0 + odds)
```

En palabras: se pasa la probabilidad a **odds** (`p/(1−p)`), se multiplica por la
fracción de negativos que sobrevivió (`0,2`) y se vuelve a probabilidad. Eso deshace
exactamente la distorsión que introdujo el muestreo.

**Por qué esto y no una calibración aprendida** (isotónica, Platt): porque esto es una
división, no tiene parámetros y **no se puede desajustar**. Probamos las calibraciones
aprendidas y están en la sección 8.

### 5.3 El ensamble de semillas

**Qué es.** No se entrena un modelo: se entrenan **10**, iguales en todo salvo la
semilla, y se **promedian las probabilidades**.

```python
SEMILLAS = (800011, 800029, 800053, 800077, 800101,
            800113, 800131, 800159, 800173, 800189)
```

**Por qué promediar.** Un árbol de decisión es inestable: con otra semilla, los mismos
datos dan un modelo distinto. Promediar varios modelos del **mismo** tipo baja la
**varianza** (la parte del error que es suerte) sin agregar sesgo. Es la jugada más
segura que existe en modelado: el signo del efecto no puede ser negativo.

**Por qué 10 y no 5.** Medido con grupos **disjuntos** de semillas (§3.6): con 5 el
desvío entre grupos es **7,2 M** y hay **20 M** entre el mejor y el peor; con 10 el
desvío cae a **2,1 M** y la media sube **7,6 M**.

**Por qué no 20 o 30.** Porque no mejoran la ganancia y sí el reloj: 10 semillas cuestan
**370 s** por mes y 20 cuestan **693 s**, contra un límite de 900 s y un margen propio
de 720 s (el 80%). Pagar 323 s por cero ganancia, con el tutor mirando, no.

**El detalle honesto de los 10:** lo que compran las semillas no es tanto *más plata*
como *menos lotería*. El desvío que baja de 7,2 a 2,1 M es el producto principal; los
7,6 M de media son del tamaño del ruido que acabamos de medir, así que no los cantamos
como ganancia segura.

### 5.4 Cuántos árboles

**500 rondas** (`RONDAS = 500`), medido en la curva de ganancia de 2019:

| rondas | ganancia |
|---|---|
| 500 | **1.285,0 M** |
| 600 | 1.283,8 M |
| 1.000 | 1.257,0 M |

Es un pico suave: 500 y 600 están empatados, y a 1.000 ya se pierde.

**El detalle que explica la mitad de este documento:** el **AUC** tiene su máximo en
**200** árboles, no en 500. Si hubiéramos elegido por AUC, habríamos elegido 200 y
perdido plata. Lo que paga no es el orden global, es el orden **y la calibración**
alrededor del 2,5%.

No usamos *early stopping*: no hay un conjunto de validación separado dentro de cada
corrida, el número de rondas se fijó una vez midiendo plata sobre el walk-forward
completo. Es una decisión consciente: un *early stopping* por AUC nos habría llevado al
lugar equivocado, y uno por ganancia necesitaría un mes de validación que no tenemos de
sobra.

### 5.5 Cuántas variables: todas

**Se entrena con las ~1.280 variables. No se recorta nada.** Y eso es a pesar de que
sólo **28** le ganan al ruido puro.

Cómo lo medimos (`tools/canaritos.py`): se agregan **60 columnas de ruido aleatorio**
—los *canaritos*— y se entrena normal. El modelo les da algo de importancia, porque con
suficientes cortes cualquier columna sirve para memorizar. Esa importancia es la vara: una
variable de verdad que no le gana al mejor canarito no está aportando señal. Y no se
corre una vez: **3 ventanas × 3 semillas = 9 corridas**, y una variable se queda sólo si
ganó en la mayoría. Resultado: **28 de 1.280**.

Y sin embargo no recortamos, porque **lo único que decide es la plata**:

| variables | resultado |
|---|---|
| 1.280 (completo) | referencia |
| 600, 300, 150, 80, 40 | ningún escalón queda dentro del 1% del completo |
| 28 (las que ganan a los canaritos) | **−4,9%** de ganancia, a cambio de correr **10,7× más rápido** |

**Cómo se explica esta aparente contradicción.** Que 1.252 variables pierdan contra el
ruido **una por una** no dice nada sobre lo que aportan **juntas**. Cada una sola es casi
ruido; de a cientos, el modelo saca señal de las combinaciones. Y `feature_fraction = 0,5`
ya está haciendo esa regularización sola, árbol por árbol. Podarlas a mano le saca
opciones al modelo a cambio de nada.

El cálculo final es de negocio: 4,9% de 1.285 M son ~63 M, y el beneficio sería correr en
30 s en vez de 370 s cuando el límite es 900 s. **No necesitamos la velocidad y sí
necesitamos la plata.**

### 5.6 El entrenamiento, en seis líneas de código

Todo lo anterior junto es esto:

```python
def _entrenar(feats, meses_train, cols, semillas):
    y = baja2(feats, meses_train)                      # la clase, deducida de la presencia
    es_train = feats.foto_mes.isin(meses_train)        # sólo [M-5, M-4, M-3]
    for s in semillas:                                 # 10 semillas
        keep = es_train & (y | (sorteo(cli, mes_i, s) < RETENCION))   # todos los sí, 20% de los no
        modelos.append(lgb.train({**PARAMS_LGB, "seed": s}, ..., num_boost_round=RONDAS))
```

y la predicción:

```python
def _predecir(modelos, X):
    return desinflar(np.mean([m.predict(X) for m in modelos], axis=0))
```

Se promedia **y después** se desinfla. Son equivalentes en el orden pero no en el valor,
y lo que se compara contra el 2,5% tiene que ser la probabilidad desinflada.

---

<a name="6-el-corte"></a>
## 6. El corte: a quién se le manda

Ya está dicho de dónde sale el 2,5% (sección 1). Lo que falta es por qué eso es mejor que
la alternativa obvia.

### Las dos formas de cortar

| | cómo | de dónde sale el número |
|---|---|---|
| **Corte deducido** (el nuestro) | mandar a todos los que tengan `P(BAJA+2) > 2,5%` | de la consigna: 27.500 / 1.100.000 |
| **Top-k tuneado** | mandar a los k mejores, con k elegido en el mes anterior | de los datos del mes pasado |

### Qué midió el experimento

En el walk-forward de 2019, el corte deducido **le gana al top-k tuneado en los dos
esquemas que probamos** (+0,1% y +1,7%) y saca **97,9% y 99,3% del techo** de su propio
modelo.

**Por qué gana algo tan simple.** Porque el k óptimo se mueve mucho: **3.010 a 5.148** en
cinco meses (§3.7). Copiar el k del mes pasado es copiar un número que **ya cambió**. El
umbral, en cambio, se adapta solo: si este mes hay más clientes en riesgo, pasan más el
2,5% y se manda a más; si hay menos, se manda a menos. El umbral es fijo, la **cantidad**
es automática.

**Y aguanta cambios de modelo.** El mismo corte saca entre 97,0% y 99,3% del techo con
modelos de 40 a 1.280 variables. O sea que la regla no está sintonizada con un modelo
particular: es robusta a que el modelo cambie bastante.

**La ventaja que no aparece en la tabla:** no hay nada que tunear, así que **no hay nada
que se pueda desajustar en producción**. Un k elegido en octubre de 2019 es un número que
envejece sin avisar. El 2,5% no envejece: mientras el premio y el costo sean esos, es
correcto por aritmética.

### Dónde NO alcanza, dicho honestamente

En 202002 la tasa de baja **se cayó un 60% de verdad**. El corte deducido no puede hacer
nada con eso: el modelo venía calibrado para un mundo con más bajas, y el umbral correcto
sigue siendo 2,5% pero las probabilidades ya no miden lo mismo. Es el límite conocido de
este diseño y está medido (`hallazgos.md` §14.3). Probamos **corregir la probabilidad por
la tasa de baja reciente** para arreglarlo y perdió en los dos años (sección 8).

---

<a name="7-las-dos-estrategias"></a>
## 7. Las dos estrategias y cómo se elige la campeona

La consigna pide **al menos dos estrategias** pero **una sola recomendación por
cliente**. O sea: hay que correr varias y después decidir quién manda.

### 7.1 Las dos

| | `E1_reentrena` | `E2_estatico` |
|---|---|---|
| cuándo se entrena | **todos los meses** | **una sola vez**, y queda congelada |
| con qué meses | `[M−5, M−4, M−3]` | 201907, 201908, 201909 |
| cómo corta | `P(BAJA+2) > 2,5%` | **top-k fijo**, k elegido en 201910 |
| cuántos manda | lo que dé el umbral (~4.000–4.800) | **siempre los mismos ~4.300** |
| rol | campeona por defecto | **retadora** |

**Por qué estas dos y no dos modelos distintos.** Porque se diferencian en **una sola
cosa**: reentrenar o no. Eso las hace comparables, y la comparación contesta una pregunta
de negocio concreta: *¿vale la pena el costo de reentrenar todos los meses?* Si fueran dos
modelos con distintas variables, distintos parámetros y distinto corte, al final del año
no sabríamos a qué atribuir la diferencia.

**E2 no está ahí para ganar.** Está para dos cosas: medir cuánto vale reentrenar, y
**romperse a la vista**. Sabemos que sus probabilidades se van a pudrir con el tiempo, y
cuando eso pase lo vamos a poder mostrar en el reporte, con número.

**Detalle operativo de E2 que conviene saber.** E2 se entrena la primera vez que corre el
pipeline y se guarda en `modelos/e2_estatico/` (los 10 boosters + un `meta.json` con las
semillas, el `k` congelado y las columnas). El pipeline **no puede** reentrenarlo solo
más adelante: la ventana de 9 meses de un mes de 2020 ya no alcanza a ver 201907–201909.
Si cambia la configuración (semillas, rondas), hay que reentrenarlo a mano con
`tools/entrenar_e2.py`, que **guarda el anterior** en otra carpeta en vez de pisarlo. Eso
es necesario para que E1 y E2 sigan siendo comparables: si E1 ensambla 10 semillas y E2
ensambla 5, parte de la ventaja de E1 es del ensamble y no de la estrategia.

### 7.2 La regla: dos preguntas, y el orden importa

Está en `elegir_campeon()` y es **al revés de lo intuitivo**:

```
1. ¿Quién está SANO?         (y recién después)
2. ¿Quién ganó más plata?
```

#### Pregunta 1: el veto por salud

Una estrategia vetada **no puede ser campeona gane lo que gane**. Se mira por **dos
lados**, porque cada uno ve una falla que el otro no puede ver:

| ojo | condición | veta o avisa |
|---|---|---|
| **cuántos manda** | más del **12%** de la cartera (`VETO_TASA_ABSOLUTA`) | veta |
| | o **2 veces** lo que ella misma venía mandando (`VETO_FACTOR`) | veta |
| **con qué probabilidad lo dice** | probabilidad media por encima del **2,5%** (`VETO_PROB_ABSOLUTA = UMBRAL`) | veta |
| | o **2 veces** su propia historia | veta |
| | o **menos de la mitad** de su propia historia (`AVISO_PROB_BAJA`) | **sólo avisa** |

**Por qué los dos ojos.** Porque `E2_estatico` manda un **top-k congelado**: su tasa de
envío es ~2,9% todos los meses **por construcción**, así que **no existe un mes en el que
la tasa pueda vetarla**. Y sí se descalibró: en 202006 su probabilidad media fue **4
veces** su propia historia. El segundo ojo es el único que la puede ver.

**Por qué la asimetría** (subir veta, bajar sólo avisa). Dos motivos:

1. **Mandar de más cuesta plata** ($27.500 por estímulo errado); mandar de menos sólo
   deja plata sobre la mesa. El castigo no es simétrico, la regla tampoco.
2. En 202002 la tasa de baja **se cayó un 60% de verdad**. Un modelo bien calibrado
   **tiene** que bajar su probabilidad ahí. Vetarlo sería castigarlo por tener razón. Y
   sin las etiquetas no se puede distinguir "mes con menos bajas" de "modelo apagándose"
   — las etiquetas llegan dos meses después. Entonces se avisa y se espera.

**Contra qué se compara "su propia historia".** Contra la **mediana** de sus meses
anteriores, no el promedio: así un mes roto no corre la referencia contra la que se mide
el siguiente.

#### Pregunta 2: la ganancia, con margen

Entre las sanas, para destronar a la campeona actual hace falta:

- **5% más de ganancia** acumulada (`MARGEN_CAMPEON`), no empatar;
- sobre al menos **2 meses cerrados** (`MESES_PARA_CAMBIAR_CAMPEON`);
- comparando sobre los meses que **todas** tienen cerrados (una estrategia que se sumó
  después no compite con una suma de menos meses: espera afuera hasta juntar historia).

**Por qué un margen y no "gana el mejor".** Porque en 202001 la diferencia entre las dos
estrategias fue de **1,2%**. Eso es ruido. Con dos modelos empatados dentro del ruido, la
respuesta correcta **no es elegir uno, es no moverse**.

#### Por qué el orden es ése

La señal de salud llega **el mismo día**; la ganancia tarda **dos meses**. Si se decide
primero por plata, se corona a un modelo roto y recién dos meses después se descubre.

Y tenemos el caso concreto: **con la regla al revés, E2 habría sido coronada en 202005
por esos 1,2%, justo el mes antes de derrumbarse.**

### 7.3 La regla, ejercitada de verdad

No es teoría. En el ensayo de los seis meses de 2020 encadenados se activaron las tres
ramas, y lo mejor que le pasó fue esto:

- En **202005 y 202006** la regla se **negó a destronar** a E1, porque E2 le ganaba por
  +2,0% y +2,8%, debajo del margen de 5%.
- **Al mes siguiente ganó E1**, y la ventaja acumulada de E2 cayó a +1,2%.

O sea: **la ventaja era ruido y el margen lo filtró**. Es el mejor argumento a favor de
la regla que tenemos, porque es una predicción que se cumplió.

Además existe `tools/repasar_campeon.py`, que **rejuega la regla sobre los meses ya
corridos sin reentrenar nada**. Sirve para contestar "¿si cambiamos la regla, cambia
alguna decisión que ya tomamos?". Cuando agregamos el segundo ojo del veto: **ninguna de
las seis decisiones cambió**, y el veto nuevo se disparó exactamente donde habíamos
previsto que haría falta.

### 7.4 Qué pasa si la campeona queda vetada

Entra el **campeón por defecto** (E1), que es el que tiene más evidencia detrás. Si E1
también está vetado, entra la sana que **más ganó** en los meses cerrados comunes. Si
están **todas** vetadas, sigue la incumbente: alguien tiene que mandar el archivo, y es
mejor que sea la que venía mandando que ninguna.

(Antes el reemplazo se elegía por **orden alfabético** entre las sanas, que es un criterio
que no significa nada. Se arregló.)

---

<a name="8-lo-que-probamos-y-no-entró"></a>
## 8. Todo lo que probamos y no entró

Esta sección es, probablemente, la más valiosa para una defensa oral: **cualquiera puede
decir qué hizo; poder decir qué descartaste y por cuánto es otra cosa.**

Todo se midió **en plata**, sobre el walk-forward de 2019 (201906–201910, entrenando con
`[M−5, M−4, M−3]`), salvo donde diga otra cosa.

### 8.1 Optuna: 100 trials para confirmar que el default ya estaba bien

**Qué se probó.** Búsqueda de hiperparámetros con Optuna, **con métrica de ganancia**
(no AUC), 100 trials, 2 semillas en la búsqueda y 5 en la confirmación. Corrió 6 h 51 min
(69 trials completos, 31 podados).

**Qué pareció.** El mejor trial ganaba **+0,97%** sobre el default, y los tres finalistas
le ganaban.

**Qué era.** Tres de los cinco meses son los meses **sobre los que Optuna optimizó**.
Separados:

| | ventaja del mejor trial |
|---|---|
| meses que Optuna usó para buscar | **+2,22%** |
| meses que Optuna **nunca vio** | **−0,79%** |

Era **ruido de ajuste** (overfitting de la búsqueda). Los otros dos finalistas empataban
en los meses nuevos.

**El detalle que lo explica.** El default convierte mejor su propio techo (**98,81%**
contra 97,87%) y manda **712 estímulos menos**. Los modelos de Optuna **ordenan mejor
pero calibran peor en la zona del corte** — exactamente el problema del AUC, otra vez.

**Qué quedó como método** (y esto es lo que hay que saber contestar si preguntan "¿y por
qué no usaron Optuna?"): el veredicto de cualquier búsqueda se toma sobre meses que la
búsqueda **no** usó, con 1% de margen, y **se reportan las dos columnas separadas**. Con
cinco meses usables no alcanza para que búsqueda y confirmación sean disjuntas, así que al
menos la grieta queda a la vista en vez de promediada.

### 8.2 Calibración aprendida: no

**Qué se probó.** Isotónica fija, isotónica mensual y Platt, encima del desinflado.

**Resultado.** En 2019: isotónica **fija +0,1%** (ruido), **mensual −1,4%**. En 2020 la
isotónica mensual fue **la peor de 7 variantes** (31% del techo).

**Por qué no entró**, aun cuando la fija "no empeora": es **un engranaje más** que en el
mejor caso aporta una diferencia indistinguible del ruido y en el peor te hunde, mientras
que el desinflado analítico es **una división** y no se puede desajustar. En un pipeline
que tiene que correr solo todos los meses, eso decide.

> Nota de honestidad intelectual que está en nuestros docs: la primera versión de esta
> conclusión decía *"la calibración empeora todo"*, medido sólo en 2020. Rehecho dentro de
> 2019, el veredicto es mucho más suave (+0,1% / −1,4%). La decisión no cambió, el motivo
> sí. Eso está escrito tal cual en `DECISIONES.md` 13.

### 8.3 Recortar variables: no

Ya está en §5.5. Resumen: ningún escalón (40, 80, 150, 300, 600) queda dentro del 1% del
completo, y recortar a las 28 que ganan a los canaritos cuesta **4,9%** de la ganancia a
cambio de correr 10,7× más rápido. No necesitamos la velocidad.

### 8.4 `BAJA+1` como positivo: no para esta entrega

**Qué se probó.** Meter `BAJA+1` como positivo **con peso** (0,2 y 0,5), siguiendo que la
clase que paga sigue siendo sólo `BAJA+2`.

**Cómo se midió.** Con **cuatro pares de grupos de 5 semillas** que no comparten
ninguna, para que la lotería de semillas (§3.6) no se haga pasar por mejora. Y de **dos
formas**, porque la variante manda mucha más gente y comparar sin fijar eso miente:

- **corte propio:** el modelo con `BAJA+1` decide *a quién* y *cuántos*, con su 2,5%;
- **con la cantidad de la base:** el modelo base decide *cuántos* y el de `BAJA+1` decide
  *a quiénes*.

| | corte propio | con la cantidad de la base |
|---|---|---|
| peso 0,5 | **−28,4 M** — pierden los 4 pares; manda 32.800 en vez de 20.900 | +16,8 M (desvío 15,0) |
| peso 0,2 | +5,4 M — 2 pares ganan, 2 empatan o pierden | **+17,3 M** — ganan los 4 pares (desvío 8,4) |

**Por qué pierde al corte propio.** Porque con `BAJA+1` adentro la probabilidad **ya no
es `P(BAJA+2)` honesta**, y el umbral del 2,5% deja de significar lo que significa. No es
que el corte esté corrido y haya que recalibrarlo: **la regla de corte deducida deja de
existir**.

**Y los +17,3 M tampoco son una comparación justa**, que es el detalle que más vale la
pena saber contar: esa variante usa **diez** entrenamientos (cinco de la base para decidir
cuántos, cinco con `BAJA+1` para ordenar) y la base usaba cinco. Contra la base con 10
semillas, que cuesta lo mismo:

| | entrenamientos | ganancia |
|---|---|---|
| base, 10 semillas | 10 | 1.285,0 M |
| 5 base + 5 `BAJA+1` peso 0,2 | 10 | **1.293,4 M** |

**+8,4 M en cinco meses: +0,7%, unos 1,7 M por mes.** Está por encima del ruido de los
grupos de 10 (2 M), pero es chico, viene de un solo año, y cobrarlo obliga a **elegir el k
a mano** — justo la pieza que sacamos del pipeline, y justo lo que a otro grupo lo llevó
de ganar 16 de 20 meses a ganar 4 de 20 al cambiar el mes de validación.

**Veredicto.** No entra. Cambiar la pieza mejor medida que tenemos por una que hay que
elegir a dedo, a dos días de una entrega en vivo, no se hace. Queda como próxima prueba.

> **Una segunda medición independiente** (en la rama `hallazgos-y-experimentos`, no en
> `main`) repitió el peso 0,5 con 20 semillas por receta y los mismos cuatro grupos
> disjuntos, y **da lo mismo**: al corte propio pierde en **4 de 4** grupos, media
> **−26,7 M** (3,3 veces el error estándar); a igual cantidad de envíos la media es
> **+15,9 M** con un grupo en contra, o sea **no concluyente**. Lo único que sube en los
> cuatro grupos sin excepción es el **AUC** (0,9096–0,9099 → 0,9132–0,9139). La lectura
> honesta: **ordena mejor y eso está firme; cuánta plata es eso, no.** Dos experimentos
> distintos llegando al mismo lugar es lo más parecido a una confirmación que tenemos.

### 8.5 Entrenar con el mes más nuevo (`M−2`): no

**Qué se probó.** `[M−4, M−3, M−2]` en vez de `[M−5, M−4, M−3]`. Suena obvio: usar el dato
más fresco.

**Resultado.** **−25 M en 2019** (en los dos grupos de semillas) y **−14 M en 2020**.

**Por qué.** En 2020 el mes más fresco era **202002**, el mes en que la baja cayó un 60%,
y el modelo **aprendió esa caída como si fuera a seguir**. El dato más fresco es también
el más anómalo cuando pasa algo raro, y pesa un tercio de la ventana.

### 8.6 Corregir la probabilidad por la tasa de baja reciente: no

**Qué se probó.** Mover las probabilidades según la tasa de baja del último mes conocido,
para adaptarse a meses como 202002.

**Resultado.** **−11 M en 2019** y **−38 M en 2020**. **Sobrerreacciona a un mes.**

Es el intento de arreglar el límite conocido del corte deducido (§6), y falló. El límite
sigue ahí, documentado, sin parche.

### 8.7 Promediar E1 y E2 como tercera estrategia: no

**Qué se probó.** `E3 = (P_E1 + P_E2) / 2`, cortando al 2,5%. Sólo medible en 2020, porque
E2 está entrenada con meses de 2019.

**Resultado.** Ordena mejor (mejor AUC los cuatro meses) y **+12 M** sobre E1. Pero
mandando **lo mismo** que E1, la ventaja es **+9,9 M (+1,7%)**: debajo del margen del 5%.
Y en 202006 **la propia regla lo vetó**, porque hereda la descalibración de E2.

**Veredicto.** No entra. Nunca fue campeona en el ensayo, y agrega una estrategia más al
reporte, al paso 05 y a la regla a cambio de una ventaja que el margen filtra.

### 8.8 El percentil mensual: probado dos veces, perdió dos veces

**Qué es.** El lugar del cliente **dentro de su mes** (su percentil), en vez de su valor
absoluto. Es atractivo porque haría comparable un mes de pandemia con uno normal.

**Resultado.** En la competencia 1 dio **−2,1 M** de media y ganó 3 de 10 semillas. Lo
volvimos a probar en un montaje distinto (1.362 variables en vez de 325) y volvió a
perder. La función (`percentil_cero_fijo`) está en el código, sin usar.

### 8.9 Lo que NO probamos, y hay que saber decirlo

- **Ventanas de entrenamiento más largas que 3 meses.** Ni para E1 ni para E2. Si se
  prueba, tiene que ser **para las dos a la vez**: hoy se diferencian sólo en reentrenar o
  no, y eso es lo que hace interpretable compararlas.
- **Otros algoritmos** (XGBoost, redes, stacking de modelos distintos). Decisión de
  alcance: el proyecto es un pipeline productivo, no una búsqueda del mejor modelo
  posible.

---

<a name="9-las-validaciones"></a>
## 9. Las validaciones

Hay **cuatro capas** distintas, y conviene no confundirlas porque responden a preguntas
diferentes.

### 9.1 Las que corren en cada mes, sobre el dato

Son las de los pasos 01, 02 y 04, que ya están detalladas en la sección 4. El resumen:

**Cortan**: mes ya procesado · falta el mes anterior · archivo vacío ·
faltan las columnas clave · viene la clase · `foto_mes` ≠ nombre del archivo · clientes
duplicados · faltan columnas que había · más de la mitad de las variables top vacías.

**Avisan**: valores no numéricos · columnas nuevas · salto de clientes
>15% · columnas que se vaciaron >20 puntos · **columnas apagadas** · infinitos · **PSI
> 0,25** · variables top vacías · vetos y avisos de salud del modelo.

### 9.2 Los tests unitarios (corren en segundos, sin datos ni entrenamiento)

| archivo | qué verifica |
|---|---|
| `tests/test_campeon.py` | **25 verificaciones** de la regla campeón–retador, con salidas sintéticas: cada rama del veto, el margen, el reemplazo, los meses mínimos |
| `tests/test_ingesta.py` | **17 verificaciones**: tipos fijos, `TRY_CAST`, nulos legítimos, qué corta y qué avisa |
| `tests/test_calidad_pre.py` | los cortes del paso 02, incluidas las **9 nuevas** del separador, las columnas clave y el mes equivocado |
| `tests/test_calidad_post.py` | el corte por variables vacías y el umbral de la mitad |
| `tests/test_apagadas.py` | la detección de columnas apagadas (las dos condiciones) |
| `tests/test_auc.py` | el AUC propio contra casos de respuesta conocida, incluidos los **empates** |

Que la regla de campeón tenga 25 tests y no 3 es a propósito: es la única parte del
pipeline que **toma una decisión de negocio sola**, sin que nadie la mire.

### 9.3 La batería de punta a punta, con meses rotos a propósito

`tools/bateria_pruebas.py` fabrica meses rotos a partir de un mes real
(`tools/romper_archivo.py`) y corre **`run.py` de verdad** sobre una **copia** del
proyecto. **12 casos**:

| caso | qué simula | esperado |
|---|---|---|
| `vacio` | archivo sin filas | corta |
| `punto_y_coma` | separador equivocado | corta, diciendo "separado por comas" |
| `falta_columna` | falta una columna que había | corta, nombrándola |
| `duplicados` | cliente repetido | corta |
| `con_clase` | el input trae la clase | corta |
| `mes_equivocado` | el nombre no coincide con `foto_mes` | corta |
| `id_texto` | `numero_de_cliente` con texto | corta |
| `salteado` | procesar 202009 sin 202008 | corta, diciendo "Falta 202008" |
| `sucio` | texto en columnas numéricas, columnas nuevas, infinitos | **pasa**, con 4 alertas |
| `reproceso` | correr dos veces el mismo mes | corta, "ya fue procesado" |
| `reintento` | deshacer con `reiniciar.py` y volver a correr | pasa |
| `siguiente` | el mes siguiente cierra la ganancia de M−2 | pasa, y lo dice |

Y verifica cuatro cosas por caso: el **código de salida** (0 / 1 / 2), que el **mensaje
diga lo que tiene que decir**, que si cortó **el mes NO haya quedado en la historia** (si
queda, el reintento choca con "ya fue procesado"), y que si pasó **levante las alertas
correctas**.

El caso `sucio` es el más importante conceptualmente: verifica que un archivo feo **no
corte**. Es fácil escribir validaciones que cortan con todo; lo difícil es que corten sólo
con lo que corresponde.

### 9.4 El ensayo general: los seis meses de 2020 corridos como el día de la entrega

La validación más fuerte que tenemos. Se corrieron **202001 a 202006** encadenados, uno
atrás del otro, exactamente como el día de la entrega, con la base acumulándose y la regla
de campeón decidiendo sola cada mes.

Qué salió de ahí:

- **Los tiempos entran** con margen (§10).
- **La regla de campeón se ejercitó de verdad** y acertó en su predicción (§7.3).
- **El monitoreo detectó el quiebre de 202006 sin ver una etiqueta.**
- **Se encontraron dos agujeros del veto** (E2 nunca vetable por tasa; el veto no miraba
  mandar de menos), que se arreglaron y se volvieron a verificar.
- Se encontró que paso 04 **cortaba de más** y dejaba 202008 sin recomendación (§4).

Ninguna de esas cinco cosas se encontró razonando: todas salieron de **correrlo**.

### 9.5 Disciplina de medición (el método, no el código)

Cuatro reglas que nos impusimos y que explican por qué nuestros números son creíbles:

1. **2020 estaba reservado.** Las estrategias se definieron con 2019 y nada más. Los
   experimentos viejos que habían usado 2020 se **rehicieron** dentro de 2019, y las
   conclusiones quedaron marcadas una por una según si sobrevivían (dos se suavizaron,
   una se fortaleció).
2. **201911 y 201912 excluidos** aunque sean 2019, porque su etiqueta necesita 2020. Lo
   fuerza `verificar()`, no la memoria de nadie.
3. **Comparar siempre a igual cantidad de envíos**, o declarar que no. Una estrategia que
   manda 1,6 veces más gente no se puede comparar de frente con una que manda menos.
4. **La vara es el ruido entre semillas** (§3.6). Toda mejora menor al desvío entre grupos
   disjuntos se reporta como "no concluyente", no como mejora.

Y un control que vale la pena mencionar porque **encontró un bug real**: dos formas
distintas de correr lo mismo tienen que dar lo mismo. No daban, y así descubrimos que el
sorteo del undersampling dependía de la posición de la fila (§5.2).

---

<a name="10-la-operación"></a>
## 10. La operación: el reloj, la VM, los errores

### 10.1 El reloj

El límite de la cátedra es **15 minutos (900 s) por mes**. Nos fijamos un margen propio
de **720 s** (el 80%).

| situación | segundos |
|---|---|
| un mes con 5 semillas | 214 |
| **un mes con 10 semillas (lo que corre hoy)** | **370** |
| un mes con 20 semillas | 693 (demasiado cerca del límite) |
| **con la VM recién prendida e `apt` instalando** | **448** |
| con la máquina quieta | 202,9 |

**Todo el costo está en el paso 05**, que es donde entrenan los LightGBM: 406 s contra
165 s en el caso de `apt`. Los otros seis pasos suman 37,7 s y no se mueven.

**El hallazgo de la VM, que es puro oficio y no modelado:** al arrancar, Ubuntu se pone a
instalar actualizaciones (`unattended-upgrades`) y eso **compite** con el pipeline. Mismo
mes, mismos datos, mismo código: **448 s contra 202,9 s, 2,2 veces**. Y las dos corridas
dieron un `churn_202006.csv` **idéntico byte a byte**: `apt` cuesta reloj, no resultados.

**No se desactiva**, porque son parches de seguridad de una máquina que no es nuestra. Se
arregla **prendiendo la VM diez minutos antes** y chequeando que esté quieta.

### 10.2 Los tres códigos de salida

| código | significa | qué hacer |
|---|---|---|
| **0** | el mes salió completo | el csv se movió a `backup/` |
| **1** | una **validación** cortó la corrida | el mensaje dice qué dato está mal: se corrige y se vuelve a correr |
| **2** | un error **no previsto** (bug nuestro o dato que nunca vimos) | queda la traza completa **y las instrucciones** |

**Por qué el 2 existe aparte.** Antes, cualquier excepción que no fuera `ErrorBloqueante`
salía como un traceback pelado: correcto e **inútil** para quien está de guardia con
quince minutos de reloj. Ahora el log dice que el csv sigue en `input/`, **qué comando
deshace** lo que el paso dejó a medias (`tools/reiniciar.py`), y qué hacer si no hay
tiempo de arreglarlo (el mes anterior ya tiene su salida, y el reporte explica con qué
estrategia salió).

Esto sale directo del pedido de la consigna de "industrializar sin depender de una sola
persona": si el único que puede leer el error es el que escribió el código, no está
industrializado.

### 10.3 Deshacer un mes

`tools/reiniciar.py` deshace una corrida: saca el parquet de la historia, devuelve el csv
de `backup/` a `input/`, borra la salida y **borra las filas de ese período en la base**.

Por defecto **sólo dice** lo que haría; hace falta `--si` para que lo haga. Y se niega a
tocar los meses **sembrados** como historia (2019), que no son corridas.

Dos detalles que salieron de usarlo:

- Borra la ganancia que **esa corrida cerró** (la de M−2), no la de M. Si no, al rehacer
  202006 quedaba viva la ganancia de 202004 y la regla de campeón veía **4 meses cerrados
  en vez de 3**: un dato que en ese momento no existía. Rejugar un mes tiene que dar lo
  mismo que la primera vez.
- Si una validación corta la corrida, **`run.py` saca solo el parquet que esa misma
  corrida escribió**. Antes quedaba, y al reintentar el paso 01 contestaba "ya fue
  procesado" mientras el mensaje decía "corregí y reintentá". Sólo lo borra si no existía
  al arrancar, así que nunca toca un mes ya procesado.

### 10.4 El tablero

`tools/tablero.py` es una **cáscara** sobre `run.py`: arrastrás el csv, apretás un botón,
ves el log en vivo y tenés el link al reporte. Por dentro hace
`subprocess.Popen([sys.executable, "run.py", mes])` — **la misma corrida, los mismos logs,
la misma base**.

Tres cosas que lo definen:

- **No es un camino alternativo.** Si el tablero se cae, se corre a mano y no se pierde
  nada. Si fuera al revés —el tablero anda y `run.py` no— ahí sí habría un problema.
- Está escrito **sólo con la biblioteca estándar**: a tres días de la entrega no se
  agregan dependencias.
- Escucha en **127.0.0.1**, así que para verlo hace falta un túnel SSH y no queda expuesto.
  Un candado (`threading.Lock`) impide dos corridas simultáneas.

Existe porque la consigna pide industrializar sin depender de una sola persona, y la línea
de comandos deja afuera a quien no la tenga en los dedos.

---

<a name="11-preguntas-con-respuesta-corta"></a>
## 11. Preguntas que te pueden hacer, con la respuesta corta

**¿Por qué entrenan con `[M−5, M−4, M−3]` y no con los tres meses anteriores?**
Porque la clase se deduce de la presencia dos meses después, así que el mes más nuevo con
etiqueta es M−2 y el más nuevo **entrenable** es M−3. Probamos usar M−2 y pierde 25 M en
2019 y 14 M en 2020: en 2020 el mes más fresco era el anómalo y el modelo lo copió.

**¿De dónde sale el 2,5%?**
De la consigna: 27.500 / (1.072.500 + 27.500). Es el punto donde estimular deja de pagar.
No se tuneó con datos. Y le gana al top-k tuneado porque el k óptimo se mueve entre 3.010
y 5.148 de un mes a otro.

**¿Por qué no usan el AUC para decidir?**
Porque el AUC resume todo el ranking y a nosotros nos importan los primeros ~4.000 de
160.000, más la calibración en el 2,5%. Tres veces el AUC nos habría llevado a la decisión
equivocada: 200 árboles en vez de 500, los modelos de Optuna, y `BAJA+1`.

**¿Por qué 10 semillas?**
Porque con 5, cuatro grupos disjuntos de la **misma** receta se separan 7,2 M de desvío y
20 M entre el mejor y el peor: cualquier mejora menor a eso era indistinguible de la
suerte. Con 10 el desvío baja a 2,1 M. Más de 10 no mejora y sí cuesta reloj.

**¿Por qué no recortan variables si sólo 28 le ganan al ruido?**
Porque lo medimos en plata: recortar a 28 cuesta 4,9% de la ganancia. Que una variable
pierda contra el ruido **sola** no dice nada de lo que aporta **junto a las otras 1.279**,
y `feature_fraction = 0,5` ya hace esa poda sola en cada árbol.

**¿Corrieron Optuna?**
Sí, 100 trials con métrica de ganancia, 6 h 51 min. Ganó el default: la ventaja era +2,22%
en los meses que Optuna usó y **−0,79%** en los que nunca vio.

**¿Cómo manejan el drift?**
Se mide (PSI sobre las 30 variables más importantes, contra el mes anterior) y **se
avisa**, nunca se corta. Si cortáramos por drift, en 2020 nos habríamos cortado en 202006,
el mes en que más falta hacía mandar algo. El drift decide que no te confíes del mes, no
decide por nosotros.

**¿Cómo eligen entre las dos estrategias?**
Primero salud, después plata. Una estrategia que manda a más del 12% de la cartera, o al
doble de lo suyo, o con probabilidad media arriba del 2,5%, queda vetada **gane lo que
gane**. Entre las sanas, para destronar hace falta ganar por 5% sobre 2 meses cerrados.
Empatar no destrona.

**¿Y si las dos quedan vetadas?**
Sigue la que venía mandando. Alguien tiene que entregar el archivo.

**¿Cómo saben que la ganancia que reportan es real?**
Porque no se estima: se cuenta dos meses después, con las tres fotos, en el paso 06, para
todas las estrategias y no sólo la que mandó. Lo que se reporta el mismo día es ganancia
**esperada** y está marcada como tal.

**¿Qué pasa si el archivo del mes viene roto?**
Depende de cómo. Hay 7 condiciones que cortan (y el mensaje dice cuál, y el mes no queda a
medias) y 7 que avisan y siguen. Está probado con 12 casos rotos a propósito corriendo
`run.py` de verdad.

**¿Cuánto tarda?**
370 s por mes con la máquina quieta, contra un límite de 900. Todo el tiempo está en el
paso 05, que es donde se entrenan los 10 modelos de E1 (los 10 de E2 ya están
guardados y sólo se usan para puntuar).

**¿Qué es lo más frágil del pipeline?**
La calibración frente a un cambio de régimen. En 202002 la tasa de baja cayó 60% de verdad
y el corte deducido no puede hacer nada con eso; probamos corregir por tasa reciente y
pierde en los dos años. Está documentado sin parche, y el veto por probabilidad media es
lo que al menos lo **detecta**.

---

<a name="12-lo-que-no-sabemos"></a>
## 12. Lo que no sabemos

Decir esto es parte de entender el pipeline, no una debilidad del trabajo.

1. **Cinco meses de evaluación son pocos.** El walk-forward limpio de 2019 tiene
   201906–201910, nada más. Es el precio de no tocar 2020. Con cinco meses, una diferencia
   de 1-2% no se puede distinguir del ruido, y por eso casi todos nuestros veredictos son
   "no concluyente" en vez de "pierde".
2. **No sabemos cómo se comporta frente a otro 2020.** Sabemos que reentrenar es un seguro
   y que el monitoreo avisa el mismo día. No sabemos cuánto alcanza eso.
3. **La ventaja de reentrenar (+2,3%) es chica y de un solo año.** Rehecho dentro de 2019,
   el modelo congelado a 7 meses de antigüedad saca 98,9% de su techo y pierde sólo 2,2%.
   O sea: el acantilado que creíamos que existía no existe en un año tranquilo. Reentrenar
   se justifica como **seguro contra lo imprevisible**, no como mantenimiento necesario.
4. **`BAJA+1` ordena mejor y no lo podemos cobrar.** El AUC sube de forma consistente en
   todos los grupos de semillas. Hay señal ahí. Lo que no tenemos es una regla de corte
   para cobrarla que no sea elegir el k a mano.
5. **El `k` de E2 está congelado desde 201910.** Es a propósito (es la retadora, está para
   envejecer a la vista), pero significa que su comparación contra E1 se vuelve menos
   informativa a medida que pasan los meses.

---

<a name="13-los-44-archivos"></a>
## 13. Los 44 archivos, en el orden en que se hicieron

Las secciones anteriores cuentan **qué** se decidió. Ésta cuenta **con qué script se
decidió cada cosa**, en el orden en que se construyó el proyecto de cero. Sirve para
contestar "¿y esto cómo lo midieron?" apuntando a un archivo.

Para qué hay **adentro** de cada archivo, uno por uno:
[CADA_ARCHIVO.md](CADA_ARCHIVO.md). Para el mapa visual:
[dag_interactivo.html](dag_interactivo.html).

### Fase 0 — lo que nos dan

Un csv por mes de la cátedra: 154 columnas, una fila por cliente, sin clase. Nada
nuestro todavía.

### Fase 1 — armar el dataset (4 archivos)

| archivo | qué hace |
|---|---|
| `tools/armar_panel.py` | apila los meses crudos y **deriva `clase_ternaria`** de la presencia del cliente. Acá nace la respuesta, que no venía en ningún archivo |
| `src/fe.py` | la **librería** de variables: lags por calendario, ventanas de 3, tendencia, percentiles. No se corre sola; la llaman los demás |
| `tools/armar_features.py` | pasa el panel por `fe.py` y deja el parquet de ~1.280 variables. Mide tiempo y memoria |
| `tools/prueba_lags.py` | el chequeo que encontró **el bug de lags** (la fila anterior no es el mes anterior) |

### Fase 2 — el banco de pruebas (1 archivo, el más importante de todos)

`tools/lab2019.py` es el **piso común** de todos los experimentos que vienen: el
walk-forward 201906-201910, la ganancia, el techo, el AUC, el sorteo del undersampling,
el desinflado, un candado para que dos experimentos no se peleen por los 8 núcleos de la
VM, y `verificar()`, que **corta** si alguien pide 201911 o 201912.

Que todos los experimentos usen el mismo banco es lo que los hace comparables entre sí.
Sin esto, cada medición sería contra una vara distinta y ninguna conclusión se podría
apilar sobre otra.

### Fase 3 — las preguntas de modelado, una por una (11 scripts, 10 preguntas)

Cada script contesta **una** pregunta, y el orden cuenta una historia:

| # | pregunta | script | respuesta |
|---|---|---|---|
| 1 | ¿reentrenar cada mes o congelar? | `entrenar_ab.py`, `ventana_corrida.py` | reentrenar, +2,3% |
| 2 | ¿el corte se tunea o se deduce? | `corte_probabilidad.py` | deducido, 2,5% |
| 3 | ¿hace falta calibrar además? | `calibrar.py` | no |
| 4 | *(los tres de arriba, rehechos sin tocar 2020)* | `experimentos2019.py` | dos conclusiones se suavizaron, una se fortaleció |
| 5 | ¿cuántas variables sirven de verdad? | `canaritos.py` | sólo 28 de 1.280 le ganan al ruido |
| 6 | ¿y entonces conviene recortar? | `escalera_variables.py` | **no**: recortar a 28 cuesta 4,9% |
| 7 | ¿los hiperparámetros se pueden mejorar? | `optuna2019.py` | no, gana el default |
| 8 | ¿cuántas semillas, cuántos árboles, `BAJA+1`? | `lab_recetas.py` | 10 semillas, 500 rondas, sin `BAJA+1` |
| 9 | ¿entrenar con el mes más nuevo? ¿corregir por tasa de baja? | `lab_ventana.py` | las dos pierden |
| 10 | ¿variantes sobre 2020, sin reentrenar? | `evaluar_2020.py` | el promedio E1+E2 no alcanza el margen |

**La historia que cuenta ese orden:** los experimentos 1, 2 y 3 se hicieron primero
sobre meses de **2020**. Después caímos en que la consigna reserva 2020 para la corrida
en vivo, y el 4 los **rehizo** dentro de 2019, conclusión por conclusión. Dos cambiaron
de intensidad al rehacerlas (la de reentrenar y la de calibrar) y una salió más fuerte
(la del corte deducido). Eso es lo que hace creíble todo el resto: cuando una medición
nuestra no sobrevivió, está escrito que no sobrevivió.

### Fase 4 — congelar y dejarlo andando (2 archivos)

| archivo | qué hace |
|---|---|
| `tools/entrenar_e2.py` | entrena E2 una sola vez (201907-201909) y lo deja en `modelos/`. **Guarda el anterior en vez de pisarlo** |
| `tools/sembrar_historia.py` | prepara la VM: convierte el crudo de la cátedra en la historia de 2019 que el pipeline necesita para arrancar |

### Fase 5 — probar que no se rompe (9 archivos)

| archivo | qué prueba |
|---|---|
| `tests/` (6 archivos) | 25 verificaciones de la regla de campeón, 17 de la ingesta, más calidad pre, calidad post, columnas apagadas y AUC |
| `tools/romper_archivo.py` | **fabrica** meses rotos a propósito a partir de un mes real |
| `tools/bateria_pruebas.py` | corre `run.py` de verdad sobre 12 de esos meses y verifica código de salida, mensaje y estado |
| `tools/repasar_campeon.py` | rejuega la regla de campeón sobre los meses ya corridos, **sin reentrenar**: contesta "¿este cambio altera alguna decisión que ya tomamos?" |

### Fase 6 — operación y medición (7 archivos)

`tools/medir_tiempo.py` (cuánto cuesta cada semilla de más, sin tocar `config.py`),
`tools/tablero.py` (la cáscara con un botón sobre `run.py`), `tools/reiniciar.py`
(deshacer un mes), `tools/estado.sh` (qué está haciendo la VM),
`tools/correr_de_noche.sh` (dejarla trabajando sola sin depender de que haya alguien
conectado), `tools/backfill_auc.py` y `tools/backfill_reporte.py` (completar datos de
meses que se cerraron antes de que esas columnas existieran).

### Fase 7 — el pipeline mensual (10 archivos)

`run.py` + `src/config.py` + los siete pasos. Es la sección 4 de este documento, y es
**lo único de todo esto que corre en producción**, cuando llega un mes nuevo a puntuar.

### El conteo

| fase | scripts |
|---|---|
| construir el dataset | 4 |
| banco de pruebas | 1 |
| las diez preguntas de modelado | 11 |
| congelar | 2 |
| probar | 9 |
| operar | 7 |
| el pipeline mensual | 10 |
| **total** | **44** |

Contado contra el repositorio: `run.py` (1) + `src/` (10 archivos `.py`) + `tests/` (6)
+ `tools/` (27). El archivo 45 es `src/reporte_plantilla.html`, la plantilla del
reporte, que no es código.

Más 4 en la rama `hallazgos-y-experimentos` (`ab_recetas.py`, `fe_v2.py`,
`armar_features_v2.py`, `confirmar_baja1.py`), que no están en `main`.

Y la frase que lo resume: **de 44 archivos, 10 corren en producción. Los otros 34
existen para poder justificar esos 10.**

---

## Apéndice: el mapa del repositorio

```
run.py                     orquestador: los 7 pasos en orden, tiempos y log
src/config.py              TODOS los parámetros, en un solo lugar
src/fe.py                  las variables (lags por calendario, ventanas, tendencia)
src/paso01_ingesta.py      csv → parquet, tipos fijos con TRY_CAST
src/paso02_calidad_pre.py  el archivo crudo: qué corta y qué avisa
src/paso03_fe.py           arma el panel de 9 meses y llama a fe.py
src/paso04_calidad_post.py PSI y vacíos sobre las 30 variables top
src/paso05_score.py        entrena, puntúa, elige campeona, escribe la salida
src/paso06_target_lag.py   cierra la ganancia REAL de M−2
src/paso07_dashboard.py    regenera el reporte acumulativo
tests/                     6 archivos, corren en segundos sin datos
tools/lab2019.py           el banco de pruebas que respeta 2019
tools/bateria_pruebas.py   12 casos rotos a propósito, de punta a punta
tools/reiniciar.py         deshacer un mes
tools/entrenar_e2.py       reentrenar la retadora sin pisar la anterior
tools/tablero.py           la cáscara con un botón sobre run.py
docs/                      consigna, decisiones, hallazgos, esta explicación
```

**Dónde buscar cada cosa:**

| pregunta | archivo |
|---|---|
| un parámetro, un umbral, un número | [`src/config.py`](../src/config.py) |
| por qué tomamos una decisión | [DECISIONES.md](DECISIONES.md) (35 entradas, con fecha) |
| el número exacto de un experimento | [hallazgos.md](hallazgos.md) |
| la tabla resumida de qué entró y qué no | [estrategias_probadas.md](estrategias_probadas.md) |
| cómo correrlo el día de la entrega | [EN_CLASE.md](EN_CLASE.md) |
| entradas, salidas y owner de cada paso | [DAG.md](DAG.md) |
