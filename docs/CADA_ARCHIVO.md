# Qué hay en cada archivo

Los 44 archivos del proyecto, uno por uno, agrupados por el nodo del DAG al que
pertenecen. Para el mapa visual: [dag_interactivo.html](dag_interactivo.html).
Para el porqué de cada decisión: [COMO_FUNCIONA.md](COMO_FUNCIONA.md).

Cada archivo lleva su rol:

| rol | qué significa |
|---|---|
| **corre** | se ejecuta en producción, cuando llega un mes nuevo |
| **experimento** | midió una alternativa y decidió algo. No corre |
| **test** | verifica que el paso haga lo que dice |
| **construcción** | armó algo una vez y quedó guardado |
| **operación** | sirve para mirar, deshacer o medir |

---

## Transversales — 8 archivos

### `run.py` · 111 líneas · **corre**
El orquestador. Tiene una lista `PASOS` con siete pares *(nombre, función)* y los
llama en orden, pasándoles un objeto `Contexto` con el período y las rutas.

Lo que hay que mirar: guarda `habia_historia` **antes** del bucle, para que si un
paso corta, se borre sólo el parquet que escribió esta corrida y no el que ya
estaba. Y distingue dos finales: un `ErrorBloqueante` sale con **código 1** y el
mensaje tal cual; cualquier otra excepción sale con **código 2**, el traceback
completo y las instrucciones de recuperación. El csv se mueve a `backup/` sólo si
la corrida terminó entera.

### `src/config.py` · 113 líneas · **corre**
Todos los parámetros en un solo lugar: rutas, semillas, rondas, ventana de
entrenamiento, umbrales de los vetos, margen de campeón–retador.

Lo que hay que mirar: `UMBRAL` **no es un número escrito a mano**, es una cuenta
—`27.500 / 1.100.000`— así que si cambiaran los costos, el corte se recalcula solo.
Y `menos(periodo, k)` resta meses convirtiendo yyyymm a un contador corrido,
porque restarle 1 a `202001` no da `201912`.

### `src/__init__.py` · **corre**
Vacío. Hace que `src/` sea un paquete importable. No hace nada más.

### `tools/bateria_pruebas.py` · 86 líneas · test
Corre `run.py` **de verdad**, caso por caso, sobre una **copia** del proyecto. Por
cada uno verifica cuatro cosas: el código de salida, que el mensaje diga lo que
tiene que decir, que si cortó el mes **no** haya quedado en la historia, y las
alertas que tenía que levantar.

Lo que hay que mirar: lo tercero no es un capricho. Si un mes que cortó queda en la
historia, el reintento choca con *"ya fue procesado"* y te deja trabado justo
cuando estás apurado.

### `tools/romper_archivo.py` · 105 líneas · test
Fabrica los meses de prueba a partir de uno real: le cambia el `foto_mes` y lo
rompe de una forma conocida. Cada caso declara qué tiene que hacer el pipeline con
él. `--lista` muestra los casos disponibles.

### `tools/reiniciar.py` · 140 líneas · operación
Deshace la corrida de un mes: borra el parquet y el csv de salida, devuelve el csv
de `backup/` a `input/`, y borra las filas de ese período en `scores`, `calidad`,
`corridas`, `alertas`, `tiempos` y `entrada`, más la ganancia que esa corrida cerró
(la de dos meses antes).

Lo que hay que mirar: **no toca los meses sembrados de 2019.** Esos no son corridas,
son el pasado que la empresa ya tenía. Existe porque deshacer esto a mano, apurado
y con alguien mirando, es la mejor forma de borrar lo que no había que borrar.

### `tools/estado.sh` · operación
Qué está haciendo la VM, para mirar al volver sin tener que acordarse de nada.

### `tools/correr_de_noche.sh` · operación
Deja la VM trabajando sola. Resuelve que un proceso lanzado por ssh se muere
cuando se cae la conexión.

---

## Nodo 01 · Ingesta — 4 archivos

### `src/paso01_ingesta.py` · 105 líneas · **corre**
Valida y convierte: que el período tenga formato yyyymm, que el csv exista, que el
mes **no** esté ya procesado, y que esté el mes anterior en la historia. Después lo
lee y lo escribe como parquet.

Lo que hay que mirar: lee todo como texto (`all_varchar=true`) y recién después
castea con `TRY_CAST`. Un `TRY_CAST` que falla deja nulo en vez de reventar, así un
valor raro en una fila no te voltea la lectura del archivo entero. Y lo de "no
reprocesar" lo decide mirando **archivos en disco**, no una tabla: su
`duckdb.connect()` es en memoria y nunca abre la base del pipeline.

### `tests/test_ingesta.py` · test
17 verificaciones: mes equivocado, columnas de más, tipos raros, archivo que falta.

### `tools/armar_panel.py` · 71 líneas · construcción
Hizo una vez lo que el paso 01 hace cada mes, y además **derivó `clase_ternaria`**
con dos `LEFT JOIN` a M+1 y M+2. Lee hasta 202008 y escribe hasta 202006: los dos
meses de más son testigos para poder etiquetar junio.

Lo que hay que mirar: al final compara su resultado contra `datos_2019.parquet`, el
archivo que ya traía la clase, y verifica que `BAJA+1` y `BAJA+2` coincidan mes por
mes. Los doce de 2019 coinciden exactamente.

### `tools/sembrar_historia.py` · 112 líneas · construcción
Prepara la VM. Llena `datos/historia/` con 201901..201912 —el pasado que el
pipeline consulta pero no procesa— y escribe los `input/<mes>.csv` de los meses que
sí se van a procesar, con el mismo formato en que llegan: coma, con encabezado, sin
clase.

---

## Nodo 02 · Calidad pre — 3 archivos

### `src/paso02_calidad_pre.py` · 202 líneas · **corre**
Mira el mes recién ingestado y pregunta si tiene la forma esperada: columnas clave
presentes, todas las filas del mes que dice, sin clientes repetidos, missings y
rangos dentro de lo razonable.

Lo que hay que mirar: `apagadas()` detecta una columna que **dejó de venir**
comparando su proporción de nulos contra el mes anterior (99,9% hoy contra 99%
ayer). Una columna que se apaga no rompe nada: simplemente el modelo deja de verla,
en silencio.

### `tests/test_calidad_pre.py` · test
Cada chequeo contra un caso sano y uno roto.

### `tests/test_apagadas.py` · test
La detección de columnas apagadas, que es la más fácil de ajustar de más o de menos.

---

## Nodo 03 · Feature engineering — 6 archivos

### `src/paso03_fe.py` · **corre**
Junta los nueve meses de historia que hacen falta y se los pasa a la librería.

### `src/fe.py` · 164 líneas · **corre**
La librería de variables. Arma una **grilla completa cliente × mes** y recién ahí
hace el `shift`, para que el "mes anterior" sea el mes anterior del calendario y no
la fila anterior del archivo. De cada columna saca lags, deltas, ratios, ventanas de
tres meses y tendencia: ~1.280 variables desde 154 columnas.

Lo que hay que mirar: `columnas_modelo()` excluye `clase_ternaria`,
`numero_de_cliente`, `mes_idx` y `foto_mes`. El modelo **no sabe qué mes es** ni a
quién está mirando.

### `tools/armar_features.py` · 37 líneas · construcción
Pasa el panel entero por la librería y deja el parquet que usan todos los
experimentos. Mide tiempo y pico de memoria, y pasa todo a `float32` (la mitad de
RAM; un árbol no necesita más precisión).

Lo que hay que mirar: al final imprime **qué porcentaje de filas tiene el `lag1`
vacío, mes por mes**. 100% en el primer mes es correcto; un mes del medio con 40%
significa que algo se rompió.

### `tools/prueba_lags.py` · 27 líneas · test
Cinco filas hechas a mano, donde a un cliente le falta un mes. Verifica con
`assert` que su `lag1` sea `NaN` y no el valor de dos meses atrás, que el cliente
completo sí tenga su lag, y que diciembre → enero funcione.

Lo que hay que mirar: es el bug atrapado en una jaula. `groupby.shift(1)` toma la
fila anterior, y la fila anterior no es el mes anterior. El resultado no rompe
nada: entrena contento con un número que parece bien.

### `tools/canaritos.py` · 137 líneas · experimento
Agrega 60 columnas de **ruido puro** y entrena normal. El modelo les da algo de
importancia, porque con suficientes cortes cualquier columna sirve para memorizar.
Esa importancia es la vara: una variable que no le gana al mejor canarito no aporta
señal, aporta ruido con mejor nombre.

Lo que hay que mirar: no se corre una vez. Tres ventanas × tres semillas, y una
variable se queda si ganó en la mayoría de las nueve. *"Una variable que gana en una
sola corrida ganó por azar, que es exactamente lo que estamos filtrando."*
Resultado: sólo ~28 de 1.280 le ganan al ruido.

### `tools/escalera_variables.py` · 124 líneas · experimento
Toma el ranking de los canaritos y prueba quedarse con las primeras N, para varios
N. De cada escalón mide **plata y tiempo**.

Lo que hay que mirar: *"no busca el máximo, busca el codo"* — el escalón más barato
que todavía no pierde plata. Respuesta: recortar a las 28 cuesta 4,9% de ganancia,
así que no se recorta. `feature_fraction=0,5` ya hace esa regularización sola.

---

## Nodo 04 · Calidad post — 2 archivos

### `src/paso04_calidad_post.py` · 169 líneas · **corre**
Con las variables ya construidas, mide si se parecen a las de los meses con que el
modelo aprendió. Calcula el **PSI** sobre las 30 variables más importantes, usando
los deciles del mes de referencia: avisa en 0,10 y corta en 0,25.

Lo que hay que mirar: las columnas de fecha se centran contra la moda del mes antes
de medirlas. Si no, una fecha "corre" todos los meses por definición y el PSI
gritaría siempre.

### `tests/test_calidad_post.py` · test
El cálculo del PSI y los dos umbrales.

---

## Nodo 05 · Score — 15 archivos

### `src/paso05_score.py` · 414 líneas · **corre**
El más grande que corre. Entrena las estrategias, promedia 10 semillas, desinfla las
probabilidades, corta en 2,5% y decide qué estrategia manda.

Lo que hay que mirar, en orden: el **sorteo** del undersampling se hace con un hash
del contenido (cliente + mes + semilla), no con la posición de la fila, así que el
mismo cliente cae del mismo lado aunque el archivo venga ordenado distinto. El
**desinflado** deshace analíticamente el undersampling en odds. Y `elegir_campeon()`
aplica primero los vetos de salud y después el margen del 5%.

### `tests/test_campeon.py` · test
25 verificaciones de la regla de campeona: cada veto, el margen, los empates, el
caso sin historia suficiente. Es el test más largo porque es la regla que más fácil
se rompe sin que se note.

### `tools/lab2019.py` · 317 líneas · experimento
**El banco de pruebas que comparten todos los experimentos de abajo.** El
walk-forward, la ganancia, el techo, el AUC, el sorteo, el desinflado, un candado
para que dos experimentos no se peleen por los núcleos, y `verificar()`, que corta
si alguien pide un mes que no corresponde.

Lo que hay que mirar, porque no es obvio: la etiqueta de 201911 necesita 202001 y la
de 201912 necesita 202002. **Las dos están contaminadas aunque el mes sea de 2019**,
y el parquet las trae calculadas igual. El último mes con etiqueta legítima es
201910.

### `tools/entrenar_ab.py` · 136 líneas · experimento
Dos modelos que se diferencian **sólo** en los meses con que aprenden: A entrena
201907-201909 (nunca vio la pandemia), B entrena 202001-202003 (la vio). Los dos se
miden con la ganancia real de meses que ninguno vio.

Lo que hay que mirar: guarda la predicción de cada semilla apenas termina, así si la
VM se apaga, al relanzar sigue por la que falta.

### `tools/ventana_corrida.py` · 132 líneas · experimento
Lo mismo mes a mes: A siempre el mismo modelo, B reentrenado con `[M-5, M-4, M-3]`.

Lo que hay que mirar: en 201912 los dos esquemas **coinciden por construcción**, y
eso se usa como control. Si no dieran igual ahí, habría un error en el código y no
una diferencia entre esquemas.

### `tools/corte_probabilidad.py` · 191 líneas · experimento
El corte no se tunea, se deduce: `2,5%` sale del punto de equilibrio económico.
Compara el umbral deducido contra un top-k tuneado.

Lo que hay que mirar: para poder usar el umbral, la probabilidad tiene que ser
honesta, y la del experimento anterior no lo era por dos razones —el objetivo
mezclaba BAJA+1, que no paga nada, y el undersampling infla las probabilidades—.
Acá el objetivo es BAJA+2 contra todo lo demás y la probabilidad se desinfla antes
de comparar.

### `tools/calibrar.py` · 209 líneas · experimento
Si recalibrar un modelo viejo alcanza, el pipeline podría reentrenar poco y
recalibrar siempre: es mucho más barato. Cinco variantes, todas cortando en 2,5%.

Lo que hay que mirar: la pregunta está planteada como económica, no estadística.
Respuesta: no alcanza. Sobre el modelo estático las probabilidades se pudren tanto
—promete 5,4% donde la realidad es 1,3%— que manda 39.386 clientes en vez de 4.800.

### `tools/experimentos2019.py` · 227 líneas · experimento
Los tres experimentos de arriba, **rehechos sin tocar 2020**. Conclusión por
conclusión, dice cuál sobrevive.

Lo que hay que mirar: *"un experimento que no se puede repetir limpio no es
evidencia, es una anécdota con números."* Los tres van en un solo archivo porque
comparten los modelos y entrenar es el 95% del costo.

### `tools/optuna2019.py` · 253 líneas · experimento
100 trials sobre el walk-forward. La métrica es **la ganancia en pesos**, no el AUC:
optimizar AUC sería optimizar el orden de toda la cartera cuando nos importa sólo la
punta, y un modelo puede mejorar el AUC y hacer menos plata.

Lo que hay que mirar: **búsqueda barata, confirmación cara.** La búsqueda usa tres
meses y dos semillas; los mejores trials se vuelven a medir con cinco meses y cinco
semillas. Es la diferencia entre "este trial pinta bien" y "este trial es mejor".
Resultado: gana el default.

### `tools/lab_recetas.py` · 239 líneas · experimento
Semillas, rondas y BAJA+1 con peso, **usando el código de producción tal cual**, así
que la receta `base` es exactamente la que corre el pipeline.

Lo que hay que mirar, que es un truco lindo: entrena una vez con el máximo de
árboles y guarda la predicción cada 100. Los primeros 500 árboles de un modelo de
1.000 son idénticos a un modelo de 500, así que **un solo entrenamiento da toda la
curva de rondas**. Resultado: 10 semillas, 500 rondas, sin BAJA+1.

### `tools/lab_ventana.py` · 114 líneas · experimento
Dos preguntas sobre el mismo walk-forward: ¿entrenar con `[M-4, M-3, M-2]` en vez de
`[M-5, M-4, M-3]`? y ¿corregir la probabilidad por la tasa de baja del último mes
conocido? Las dos pierden.

Lo que hay que mirar: la ventana vieja ya estaba en el cache, así que acá se entrena
**sólo la nueva**, con las mismas 10 semillas, para comparar de a pares. Comparar de
a pares con la misma semilla saca del medio la suerte.

### `tools/evaluar_2020.py` · 78 líneas · experimento
Variantes sobre las probabilidades **ya guardadas**, sin reentrenar nada: el
promedio de las dos estrategias, el mismo promedio mandando la misma cantidad que
E1, y E1 corregida por tasa.

Lo que hay que mirar: lo de "mandando la misma cantidad" mide **sólo si ordena
mejor**, sin mezclar el efecto del corte. Dos preguntas distintas que se ven igual si
no las separás.

### `tools/entrenar_e2.py` · 65 líneas · construcción
Reentrena el retador E2 con la configuración actual. Existe porque el pipeline no lo
puede reentrenar solo: la ventana del FE de un mes de 2020 ya no alcanza a
201907-201909.

Lo que hay que mirar: **guarda el modelo anterior** en una carpeta con nombre
`<semillas>sem_<rondas>r` en vez de pisarlo. Y por defecto sólo dice qué haría;
hace falta `--si` para que lo haga.

### `tools/repasar_campeon.py` · 111 líneas · operación
Rejuega la regla de campeona sobre los meses ya corridos, sin reentrenar: las
probabilidades están guardadas, así que se le puede volver a preguntar a la regla
con exactamente lo que vio.

Lo que hay que mirar, que es lo más fino del repo: para rejugar el mes M arma una
copia de la base con **sólo lo que existía cuando ese mes corrió de verdad** —scores
anteriores a M, ganancia hasta M-3, corridas anteriores a M—. *"Si se le da la base
completa, el mes M ve ganancias del futuro y la respuesta no significa nada."*

### `tools/medir_tiempo.py` · 21 líneas · operación
Corre `run.py` con N semillas **sin tocar `config.py`**, para medir cuánto cuesta
cada semilla de más antes de cambiar nada. 20 semillas dieron 693 s, demasiado cerca
del límite.

---

## Nodo 06 · Target con retraso — 3 archivos

### `src/paso06_target_lag.py` · 136 líneas · **corre**
Cierra el mes M-2: ahora que llegaron los dos meses siguientes, se puede saber quién
se fue. Deriva la clase por presencia y liquida la ganancia real.

Lo que hay que mirar: guarda enviados, aciertos, ganancia, techo, total de BAJA+2 y
AUC de **todas** las estrategias, no sólo de la que mandó. Sin eso no se podría
saber si la que no mandó lo habría hecho mejor, que es justamente de lo que vive
campeón–retador.

### `tests/test_auc.py` · test
El AUC por rangos de Mann-Whitney, con los empates promediados. Existe porque el
AUC está implementado a mano: sklearn no es dependencia del proyecto.

### `tools/backfill_auc.py` · 87 líneas · operación
Calcula el AUC de los meses que se cerraron antes de que la columna existiera, desde
los scores que ya están en la base. No toca ninguna otra columna. Por defecto sólo
dice lo que haría; `--si` para que lo haga.

---

## Nodo 07 · Dashboard — 3 archivos

### `src/paso07_dashboard.py` · 274 líneas · **corre**
Lee todo lo que hay en la base y regenera `dashboards/reporte.html`: ganancia por
mes, alertas, tiempos, análisis del archivo de entrada y la configuración con que se
corrió cada mes.

### `tools/backfill_reporte.py` · 59 líneas · operación
Reconstruye alertas y tiempos desde los logs y la entrada desde la historia, para
los meses que corrieron antes de que el reporte existiera. No reentrena ni puntúa.

### `tools/tablero.py` · 935 líneas · operación
**El archivo más largo del proyecto.** Una cáscara web alrededor de `run.py`: hace
exactamente lo mismo que copiar el csv a `input/` y correr `run.py <mes>`, y nada
más.

Lo que hay que mirar: *"no tiene lógica de modelado adentro: si mañana cambia un
paso, el tablero no se entera"*. El camino soportado sigue siendo la línea de
comandos; si el tablero falla, se corre a mano y no se pierde nada. Escucha sólo en
`127.0.0.1`, así que no queda expuesto: para verlo hay que abrir un túnel ssh.

---

## Tres patrones que se repiten

**Lo peligroso se ensaya en seco.** `backfill_auc.py`, `entrenar_e2.py` y
`romper_archivo.py` por defecto **sólo dicen qué harían**. Hace falta `--si` para que
toquen algo.

**Lo que se mide, se mide contra la misma vara.** Todos los experimentos del nodo 05
pasan por `lab2019.py`. Si cada uno se armara su propio walk-forward, sus resultados
no se podrían comparar entre sí.

**Lo que se guarda, no se pisa.** `entrenar_e2.py` archiva el modelo anterior,
`reiniciar.py` devuelve el csv a `input/` en vez de borrarlo, y `paso05` guarda los
scores de todas las estrategias y no sólo de la que mandó.
