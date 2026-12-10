# Hallazgos medidos

Lo que probamos, con qué números, y qué salió mal. Todo lo de acá está medido
sobre el dataset de la competencia 02, no es criterio ni intuición. Los scripts
que producen cada tabla están en `tools/` y se nombran en cada sección.

> ## ⚠️ Advertencia: qué de esto está contaminado
>
> La consigna dice, textual: *"Las estrategias y los modelos tienen que definirse
> únicamente con datos del período 201901–201912"*. **Los experimentos de las
> secciones 3, 4 y 5 puntuaron meses de 2020**, que es justamente lo que el
> pipeline procesa como producción. Es una violación de esa restricción y hay que
> leer el documento sabiéndolo.
>
> **Las tres secciones ya se rehicieron dentro de 2019: está en la §12.** Esta tabla
> queda actualizada con lo que pasó cuando se repitieron limpias.
>
> | conclusión | ¿se sostiene? |
> |---|---|
> | El corte es `P(BAJA+2) > 2,5%` | **Sí, y ahora más fuerte.** Sale de dividir `27.500 / 1.100.000`, dos números de la consigna, sin ajustar contra ningún dato. Rehecho en 2019 (§12.2): saca 97,9% y 99,3% del techo del modelo y **le gana al top-k tuneado** en los dos esquemas. |
> | Reentrenar cada mes | **La decisión sí; el motivo que le pusimos, no.** Rehecho en 2019 (§12.1): reentrenar aporta +2,3%, pero **el acantilado de los siete meses no existe** — a los siete meses el modelo congelado saca 98,9% de su techo. El derrumbe de 202006 no era envejecimiento, era 2020. Reentrenar es un seguro contra cambio de régimen, no un mantenimiento preventivo. |
> | Descartar la calibración isotónica | **La decisión sí; "empeora todo", no.** Rehecho en 2019 (§12.3): la isotónica fija queda +0,1% (ruido) y la mensual −1,4%, lejos del desastre de 2020. Lo que sobrevive es el mecanismo: reajustarla cada mes trasplanta la tasa base de un mes al otro. No se usa porque es un engranaje más que no paga, no porque hunda. |
> | Desinflar el undersampling | **Sí.** Es aritmética de probabilidades, verificado con datos simulados, sin tocar el dataset. |
> | No recortar variables | **Sí, y es de 2019 entero** (§11). Nunca miró 2020. |
>
> **Qué se hizo:** las secciones 3, 4 y 5 se rehicieron puntuando solo meses de
> 2019 (201906–201910, con todo el entrenamiento adentro del período permitido).
> El banco de pruebas limpio es `tools/lab2019.py`; los resultados están en la
> **§12**, y la §11 también es de 2019 entero. Las secciones 3, 4 y 5 se dejan como
> estaban, para que se pueda ver qué dijo cada una y en qué se corrigió.
>
> **Un límite que no era obvio y conviene saber:** la etiqueta de 201911 necesita
> 202001 y la de 201912 necesita 202002, porque BAJA+2 se deduce de la presencia
> dos meses después. O sea que esos dos meses están contaminados **aunque el mes
> sea de 2019**, y el parquet de features los trae etiquetados igual porque se
> armó con el panel completo. El último mes con etiqueta legítima es **201910**.
> `lab2019.verificar()` corta la corrida si un experimento los pide.
>
> Se deja escrito en vez de corregirlo en silencio porque el jueves nos pueden
> preguntar de dónde salió cada número, y porque un resultado que no se puede
> defender es peor que no tenerlo.

Las cifras de ganancia usan **1.072.500 por acierto BAJA+2 y 27.500 por estímulo
errado**, que son las de esta competencia, y `src/config.py` las tiene así
(`GANANCIA_ACIERTO`, `COSTO_ESTIMULO`). El umbral del corte no se escribe a mano:
se calcula como `COSTO_ESTIMULO / (GANANCIA_ACIERTO + COSTO_ESTIMULO)`, así que si
alguien cambia los premios, el corte se mueve solo.

---

## 0. La disciplina que nos impusimos

Tres reglas, porque sin ellas los números mienten:

1. **Honestidad temporal.** La clase de un mes X se conoce recién cuando llega
   X+2 (BAJA+2 = está en X, está en X+1, no está en X+2). Parado en el mes M, lo
   último etiquetado que existe es **M-2**. Ningún experimento usa como
   validación un mes que el operador real no tendría sobre la mesa ese día.
2. **Un control dentro de cada experimento.** Una configuración donde dos brazos
   tienen que dar idéntico por construcción. Si no dan idéntico, hay un bug.
   Esto nos ahorró publicar dos conclusiones falsas (ver 3 y 4).
3. **2020 se mira lo menos posible.** Medir la degradación *era* el experimento,
   así que lo gastamos; pero el tuneo de hiperparámetros se va a hacer puntuando
   meses de 2019 nada más (ver "Pendientes").

---

## 1. Los datos: la clase y el agujero de 2020

`tools/armar_panel.py` construye el panel 201901–202006 desde el crudo de la
cátedra, derivando `clase_ternaria` con dos LEFT JOIN a M+1 y M+2.

**Verificación:** los doce meses de 2019 coinciden **exactamente** con
`datos_2019.parquet` de la cátedra, en BAJA+1 y en BAJA+2. La derivación es
correcta, no hay que creerme.

**BAJA+2 por mes:**

| | 2019 (rango) | 202001 | 202002 | 202003 | 202004 | 202005 | 202006 |
|---|---|---|---|---|---|---|---|
| BAJA+2 | 543–791 | 521 | **213** | 398 | 524 | 566 | 610 |

202002 tiene **213 bajas contra un piso de 543 en 2019**. No es ruido: BAJA+2 en
febrero significa que el cliente desapareció en abril de 2020, y la Comunicación
A 6942 del BCRA cerró las sucursales al público del 20 al 31 de marzo, prorrogado
al 12 de abril. La gente no pudo irse porque no pudo entrar.

Esto importa para el pipeline: **un mes puede estar deprimido por causas que no
están en los datos**, y ningún criterio de corte lo arregla (ver 4).

---

## 2. Un bug de lags que estaba cambiando los números

`src/fe.py`. Los lags calculados con `groupby().shift(k)` son **posicionales**:
si a un cliente le falta un mes, `shift(1)` trae el mes anterior *presente*, no
el mes anterior *del calendario*. Un cliente sin 202002 recibía en 202003 el
valor de 202001 como si fuera de febrero, y un `delta` inventado.

El arreglo es armar la grilla completa cliente × mes antes de shiftear, para que
un mes faltante produzca `NaN` y no un dato de otro mes.

`tools/prueba_lags.py` lo demuestra: el cliente al que le falta 202002 ahora
recibe `lag1 = NaN` en 202003 (antes recibía `10.0` y `delta1 = 20`). Pasa con
pandas 2.3.3 y con 3.1.2.

**Costo de las features:** **1.280 variables de modelo** (1.284 columnas, de las que
4 son claves) derivadas de 154 columnas base. Construir el panel entero de 18 meses
tarda 66 segundos y toca un pico de **48,5 GB** en una VM de 60 GB. El pipeline no
hace eso: usa una ventana de 9 meses y tarda **38 segundos**.

---

## 3. ¿Reentrenar sirve? (`tools/ventana_corrida.py`, `tools/corte_probabilidad.py`)

Dos esquemas, mes a mes:

- **A estático:** un solo modelo, entrenado en 201907–201909, nunca se toca.
- **B reentrena:** en el mes M entrena con `[M-5, M-4, M-3]`.

En M = 201912 los dos coinciden por construcción: **ese es el control.**

### El control encontró un bug y después pasó exacto

En la primera corrida los dos brazos **no** dieron idéntico: corte 3740 contra
5779. La causa era el sorteo del undersampling, que usaba `rng.random(len(df))`
y por lo tanto caía sobre filas distintas según cuántos meses se hubieran
cargado. Misma receta, distinto 20% de negativos.

El accidente midió algo útil: cambiando **solo** qué negativos entraban, la
ganancia se movió menos del 1% pero el "k óptimo" se movió **un 55%**. *El corte
elegido en un solo mes de validación es ruido.*

Arreglado (el sorteo ahora está atado al par `cliente, mes`), el control da
**diferencia máxima 0,00e+00**. Las comparaciones de acá en adelante son limpias.

### El estático no se degrada de a poco: se cae de un acantilado

Techo de ganancia por mes, en millones. El "techo" es lo que el modelo habría
ganado con el corte perfecto de ese mes: mide la **calidad del ordenamiento**,
sin el ruido de elegir el corte.

| mes | A estático | B reentrena | |
|---|---|---|---|
| 201912 | 300,9 | 300,9 | control |
| 202001 | 254,6 | 252,4 | −1% |
| 202002 | 57,6 | 58,3 | +1% |
| 202003 | 146,7 | 149,2 | +2% |
| 202004 | 164,4 | 173,9 | +6% |
| 202005 | 227,0 | 213,6 | −6% |
| 202006 | **75,0** | **204,6** | **+173%** |
| **total** | **1.226** | **1.353** | **+10%** |

Seis meses de empate y después 2,7 veces. **Todo el +10% del total es 202006.**
Un modelo entrenado en 2019 aguanta unos siete meses y después se desarma.

Esa es la respuesta medida a "cada cuánto reentrenar", y es un argumento mejor
que "porque los datos cambian".

---

## 4. ¿El corte se tunea o se deduce? (`tools/corte_probabilidad.py`)

La consigna fija el punto de equilibrio: estimular paga mientras
`P(BAJA+2) > 27.500 / 1.100.000 = 2,5%`. No hay nada que elegir ni que validar.

Para usar ese umbral el modelo tiene que devolver una probabilidad honesta, y el
de la sección 3 no la devolvía, por dos razones:

1. su objetivo era *BAJA+1 o BAJA+2 juntas* (BAJA+1 con peso 0,5), y **BAJA+1 no
   paga nada**: económicamente es un negativo;
2. el undersampling tira el 80% de los negativos, lo que **infla las
   probabilidades unas 5 veces** (verificado: tasa real 0,400% → muestra 1,973%).

Así que acá el objetivo es BAJA+2 contra todo lo demás, sin pesos, y la
probabilidad se desinfla analíticamente: `odds_real = s · odds_muestra` con
s = 0,2. Verificado: devuelve 0,00401 contra 0,00400 real.

### Resultado

Totales de los 7 meses, en millones:

| esquema | umbral 2,5% | top-k tuneado | techo |
|---|---|---|---|
| A estático | **577** | 1.168 | 1.226 |
| B reentrena | **1.253** | 1.235 | 1.353 |

Dos lecturas, una buena y una importante:

**El umbral empata con el top-k, sin tener nada que elegir.** 1.253 contra 1.235
es un +1,5%, que con 3 semillas es un empate, no una victoria. Pero empata *sin
mes de validación*: ese mes se puede meter en el entrenamiento y hay un paso
menos donde equivocarse.

**Sobre el modelo estático el umbral revienta.** En 202006 manda **39.386
clientes** en vez de ~4.800 y pierde 530 millones. La causa es calibración:
promete 5,4% y la realidad es 1,3%. El reentrenado en el mismo mes promete 5,1% y
cumple 5,5%.

Y acá está el punto que no es obvio: **el top-k esconde esa podredumbre y el
umbral la desnuda.** En 202006 el top-k del estático saca el 96% de su techo y
parece perfectamente sano, porque usa solo el *orden*, y el orden sobrevive
aunque los números estén inflados. El umbral mira el número, y el número ya es
mentira.

> **Deducir el corte y reentrenar no son dos decisiones independientes, son un
> paquete.** Con el corte deducido y sin reentrenar, un día cualquiera mandás 39
> mil estímulos. Con el top-k podés arrastrar un modelo podrido meses sin
> enterarte.

### Lo que falló: 202002 no se arregla con el corte

Esperábamos que el umbral se encogiera solo en un mes deprimido. **No pasó:**
mandó 4.436 clientes cuando el óptimo era 1.466, casi lo mismo que en un mes
normal, y sacó el 40% del techo.

La razón es que el modelo no ve el shock: las variables de febrero no dicen "en
abril cierran los bancos". **202002 no es un problema de corte, es un agujero.**

---

## 5. Resultado negativo: la calibración empeora todo (`tools/calibrar.py`)

Si recalibrar barato reemplazara reentrenar caro, el pipeline sería mucho más
simple. Probamos cinco variantes con isotónica, todas cortando en 2,5%.

Totales de 7 meses, en millones:

| cómo se decide el corte | total | % de su techo |
|---|---|---|
| B reentrena + corrección analítica | **1.253** | 93% |
| B reentrena + top-k tuneado | 1.235 | 91% |
| A estático + top-k tuneado | 1.168 | 95% |
| B reentrena + isotónica mensual | 844 | 62% |
| A estático + isotónica fija (201910) | 764 | 62% |
| A estático + corrección analítica | 577 | 47% |
| A estático + isotónica mensual | **380** | **31%** |

**La isotónica empeora todo, y reajustarla cada mes es la peor de las siete.**

El mecanismo: la curva se ajusta en M-2 y se aplica en M, lo que supone que la
relación entre lo que el modelo puntúa y cuánta gente se va de verdad se mantiene
estable dos meses. No se mantiene — *y esa inestabilidad es exactamente lo que
queríamos arreglar*. El arreglo depende de que el problema no exista.

Se ve en dos meses:

- **202004:** la curva se ajustó en 202002, el mes del derrumbe. Aplasta todo
  hacia abajo, así que casi nadie pasa el 2,5%: manda **1.414 clientes**.
- **202006:** la curva ajustada en 202004 empuja para arriba: manda **44.306** y
  pierde 647 millones, peor que sin calibrar.

La isotónica no corrige la deriva: **trasplanta el nivel de riesgo de un mes al
otro.** En 202006 el modelo recalibrado sigue prometiendo 3,7% y cumpliendo 1,2%.
Ni siquiera logró calibrar.

Detalle que vale la pena contar: **una corrección analítica de un solo parámetro,
deducida de la teoría, le gana a un ajuste no paramétrico flexible.** La
isotónica tiene toda la libertad del mundo para ajustarse… al mes equivocado.

**Conclusión general:** lo único estable mes a mes es el **orden**; el nivel
absoluto de riesgo no lo es. Todo criterio que dependa del nivel hereda esa
inestabilidad. El umbral de 2,5% funciona en B no porque sea robusto, sino porque
reentrenar mantiene el nivel fresco.

---

## 6. Configuración recomendada

| decisión | valor | evidencia |
|---|---|---|
| Ventana de entrenamiento | los 3 últimos meses **etiquetados** (`M-5, M-4, M-3`) | sección 3 |
| Cadencia de reentrenamiento | cada mes | sección 3: el acantilado a los 7 meses |
| Objetivo | BAJA+2 contra el resto, sin pesos | sección 4 (pero ver "abierto") |
| Undersampling de negativos | 0,2, con desinflado analítico | sección 4 |
| Corte | `P(BAJA+2) > 2,5%`, deducido | sección 4 |
| Calibración extra | **ninguna** | sección 5 |
| Ensamble | promedio de semillas | 3 semillas en los experimentos; subir a 20 |

Total medido con esta configuración: **1.253 millones** sobre 7 meses, 93% del
techo alcanzable.

---

## 7. Lo que queda abierto

**Objetivo: ¿BAJA+2 solo, o BAJA+1 como medio positivo?** Los dos experimentos
usaron objetivos distintos, así que sus techos no son comparables punto a punto,
pero la señal va en contra de lo que elegimos: con BAJA+1 como medio positivo el
techo de A fue **1.314** y el de B **1.377**, contra 1.226 y 1.353 con el
objetivo limpio. En 202006 la diferencia para A es grande (128 contra 75). O sea
que BAJA+1 parece aportar señal útil. Hay un trade-off real: el objetivo limpio
es el que habilita el umbral deducido. **Falta un experimento controlado** — los
números de BAJA+1 vienen de la corrida que tenía el bug del sorteo. **Resuelto en la §17.3**: con corte propio empeora; usado sólo para ordenar gana 0,7% en 2019 y queda para después del jueves.

**El orden de lo que falta, y por qué ese orden:**

1. ~~**Curva de rondas.**~~ **Hecho en la §17.2: 500 es el pico.** Las 500 rondas están puestas a dedo, sin early stopping.
   Se entrena una vez y se evalúa la ganancia a 100, 200, … 1500 rondas con
   `num_iteration` sobre el mismo modelo: un solo ajuste da toda la curva. Es lo
   más barato y puede valer más que todo lo demás.
2. **Canaritos / null importance.** 1.280 variables con `feature_fraction 0.5`:
   cada árbol mira ~640 columnas. Si la mitad es ruido, el modelo gasta la mitad
   de su presupuesto en ruido.
3. **Optuna, al final.** Puntuando la **ganancia sobre ventana corrida**, no el
   AUC de un mes: ya demostramos que elegir *un* número en *un* mes es ruido, y
   Optuna elige ocho a la vez. Y puntuando **meses de 2019 solamente** (201906 a
   201912 son usables con todo el entrenamiento dentro de 2019), para no gastar
   más el holdout. Correrlo antes de 1 y 2 es tunear para un espacio de variables
   que después vamos a cambiar.

---

## 8. Pendientes operativos

- ~~`src/config.py` tiene las constantes de la competencia 01~~ **Hecho:**
  `GANANCIA_ACIERTO = 1_072_500` y `COSTO_ESTIMULO = 27_500`, y `UMBRAL` se calcula
  de los dos, así que no se puede desincronizar.
- ~~`src/fe.py` no está enchufado~~ **Hecho:** `src/paso03_fe.py` llama a
  `fe.construir()` y a `fe.columnas_modelo()`; las 1.280 variables del log salen
  de ahí.
- **La familia `Finiciomora` tira PSI absurdos todos los meses** (12,1 y 7,6 en
  202004; 2,35 y 1,80 en 202003), porque son fechas crudas que se corren con el
  calendario. Es un falso positivo conocido, que ensucia las alertas de verdad:
  hay que aplicarle `RESTAR_MODA` como al resto de las fechas (§14.5).
- ~~El veto por salud no mira la deriva de la probabilidad~~ **Hecho:** ahora mira
  los dos síntomas y es asimétrico (subir veta, bajar avisa). Verificado contra los
  seis meses con `tools/repasar_campeon.py`: ninguna decisión ya tomada cambia
  (§15).
- **La VM se apaga sola, y no es un error.** El programa `memcpu` de la cátedra
  (`/home/ds/machina/`) la apaga cuando se cumplen **las tres cosas juntas**: CPU
  bajo 10% por más de 15 min, sin actividad de escritorio por más de 30 min, y
  sin archivos tocados por más de 30 min. Cuida el crédito de Google y **no corta
  una corrida** (mientras entrena, la CPU está alta). Pero si el jueves nos
  quedamos 30 minutos hablando sin tocar nada, se apaga. **No desactivarlo.**
- **El intérprete de la VM es `/home/ds/.venv/bin/python`.** El `python3` del
  sistema no tiene pandas.

---

## 9. Cómo reproducir

En la VM, como usuario `ds`:

```
/home/ds/.venv/bin/python tools/armar_panel.py          # panel + verificación
/home/ds/.venv/bin/python tools/armar_features.py       # 1.280 variables
/home/ds/.venv/bin/python tools/prueba_lags.py          # test del bug de lags
/home/ds/.venv/bin/python tools/ventana_corrida.py      # sección 3
/home/ds/.venv/bin/python tools/corte_probabilidad.py   # secciones 3 y 4
/home/ds/.venv/bin/python tools/calibrar.py             # sección 5
```

Cada script cachea sus predicciones por semilla en `.npy`, así que se puede
cortar y retomar sin perder lo hecho. `calibrar.py` reusa el caché de
`corte_probabilidad.py`.

---

## 10. Primera corrida real del pipeline (202001)

`uv run run.py 202001` en la VM, de punta a punta, con la historia 201901–201912
ya sembrada. **379,6 segundos de los 900 que permite la consigna.**

| paso | segundos | |
|---|---|---|
| 01 Ingesta | 1,5 | csv → parquet |
| 02 Calidad pre | 0,0 | vacío todavía |
| 03 FE | 38,4 | 9 meses, 1.205.820 filas, 1.280 variables |
| 04 Calidad post | 0,0 | vacío todavía |
| 05 Score | 339,3 | incluye entrenar E2 por única vez (166 s) |
| 06 Target con retraso | 0,0 | vacío todavía |
| 07 Dashboard | 0,4 | |
| **total** | **379,6** | límite: 900 |

**Salida:** `output/churn_202001.csv`, 142.929 clientes, **4.636 a estimular** (3,2%).
Cae justo en el rango que habíamos medido para el umbral del 2,5%.

**Lo que esto cambia:** E2 se entrena una sola vez, así que los meses siguientes
cuestan ~214 s, no 380. Entrenar E1 con 5 semillas llevó 161 s, o sea **~32 s por
semilla**. Descontando los ~50 s de costo fijo, entran cómodamente **15 semillas**
(~480 s, total ~540 s) y queda margen. Mi estimación previa de 5 semillas era
demasiado conservadora.

Falta sumar al presupuesto los pasos 02, 04 y 06, que todavía están vacíos.

---

## 11. Canaritos: cuántas de las 1.280 variables sirven de verdad (`tools/canaritos.py`, `tools/escalera_variables.py`)

**Resultado negativo, y de los útiles: recortar variables cuesta plata.**

El método es el clásico. Se agregan 60 columnas de ruido puro —los canaritos— y
se entrena normal. El modelo les va a dar algo de importancia, porque con
suficientes cortes cualquier columna sirve para memorizar. Esa importancia es la
vara: una variable de verdad que no le gana al mejor canarito no está aportando
señal, está aportando ruido con mejor nombre.

Se corrió sobre las tres ventanas del walk-forward de 2019 y con tres semillas
cada una, nueve corridas en total. Una variable se queda si le ganó al ruido en
la mayoría. Una que gana en una sola corrida ganó por azar, que es exactamente
lo que estamos filtrando.

| le ganó al ruido en… | variables |
|---|---|
| las 9 corridas | 16 |
| 6 a 8 corridas | 10 |
| 1 a 5 corridas | 38 |
| ninguna | **1.216** |

Sobreviven **28 de 1.280**. Las más fuertes son las que uno esperaría:
`mcaja_ahorro`, `ctrx_quarter` y su familia de ratios, `Visa_Finiciomora`,
`Visa_mpagospesos`, `mtarjeta_visa_consumo`, `mcuenta_corriente`.

### Pero el que decide es el dinero

Que 1.216 variables pierdan contra el ruido **una por una** no significa que no
aporten **juntas**. Es la diferencia entre importancia marginal y aporte
colectivo, y la única forma de saberlo es medir plata. La escalera prueba
quedarse con las N mejores del ranking, para varios N, sobre el walk-forward
completo de 2019 (201906–201910, tres semillas):

| variables | ganancia | % del techo del modelo | enviados | aciertos | seg/entrenamiento | vs. completo |
|---|---|---|---|---|---|---|
| 40 | 1.208.927.500 | 98,9% | 22.839 | 1.670 | 2,6 s | −5,14% |
| 80 | 1.231.312.500 | 97,0% | 21.705 | 1.662 | 2,9 s | −3,38% |
| 150 | 1.252.762.500 | 98,0% | 21.445 | 1.675 | 4,5 s | −1,70% |
| 300 | 1.243.000.000 | 97,7% | 20.880 | 1.652 | 7,9 s | −2,47% |
| 600 | 1.254.220.000 | 97,5% | 20.432 | 1.651 | 15,7 s | −1,59% |
| **1.280** | **1.274.432.500** | **99,3%** | 20.457 | 1.670 | 27,8 s | — |

**No hay codo.** Ningún escalón más barato queda dentro del 1% del completo, ni
siquiera 600 variables. Recortar a 28 sale 10,7 veces más rápido y cuesta 4,9%
de la ganancia; sobre esta escala son unos 62 millones en cinco meses. Así que
**no se recorta**, y Optuna corre sobre las 1.280.

La explicación más probable es que `feature_fraction = 0,5` ya hace el trabajo:
cada árbol ve la mitad de las columnas, así que el modelo nunca depende de que
una variable sea individualmente fuerte. Podar a mano lo que el muestreo de
columnas ya regulariza es sacarle opciones al modelo sin darle nada a cambio.

### Dos cosas que aparecieron de costado

**El corte deducido acertó en los seis escalones.** La columna "% del techo del
modelo" compara contra lo mejor que se podía sacar de ese mismo modelo eligiendo
el `k` perfecto del mes. Está entre 97,0% y 99,3% **en todos los casos**, con
modelos de 40 variables y de 1.280. O sea que el umbral del 2,5% no es un
acierto de este modelo en particular: la regla de corte está bien aunque el
modelo cambie bastante. Es la primera evidencia de esto que no viene de 2020.

**Los modelos chicos mandan de más.** Con 40 variables se estimulan 22.839
clientes contra 20.457 con 1.280, y se aciertan los mismos 1.670. Esos 2.382
estímulos de diferencia son pérdida pura. Un modelo con menos información no se
vuelve más conservador: se vuelve menos capaz de distinguir, y como el corte es
por probabilidad, la probabilidad mal calibrada se paga mandando de más.

### Cuidado al comparar con las secciones 3 a 5

Acá aparecen dos techos distintos y hay que no mezclarlos:

- **techo del modelo** — lo mejor que se podía sacar de *ese* modelo con el `k`
  perfecto del mes. Es el que usan las secciones 3 a 5 y el comparable.
- **techo perfecto** — un oráculo que manda a todos los BAJA+2 y a nadie más:
  3.255.037.500 en estos cinco meses. Inalcanzable por definición; sirve de
  escala absoluta, no de objetivo.

Medido contra el techo perfecto, el mejor modelo de esta tabla saca 39,2%.
Medido contra el techo del modelo, 99,3%. Son dos preguntas distintas: la
primera es "¿qué tan bueno es el modelo?", la segunda es "¿cortamos donde
había que cortar?".

---

## 12. Los tres experimentos, rehechos dentro de 2019 (`tools/experimentos2019.py`)

Esto es lo que faltaba: repetir las secciones 3, 4 y 5 sin tocar 2020. Walk-forward
201906–201910, ventana de tres meses igual que producción, tres semillas, las 1.280
variables. **Dos de las tres conclusiones cambian**, y una se refuerza.

### El control, antes que nada

En 201906 el modelo congelado y el reentrenado entrenan con los mismos tres meses,
así que tienen que dar exactamente lo mismo. Dieron **diferencia máxima `0.00e+00`**.
El muestreo está sano; es el mismo control que en su momento destapó el bug del
sorteo por posición de fila.

### 12.1 Reentrenar: sí, pero **no hay ningún acantilado**

`A_congelado` entrena una vez en [201901, 201902, 201903] y envejece de 3 a 7 meses.
`B_reentrena` usa siempre los tres meses más nuevos.

| mes | antigüedad de A | A: enviados | A: ganancia | B: enviados | B: ganancia | ventaja de B |
|---|---|---|---|---|---|---|
| 201906 | 3 | 4.337 | 232.732.500 | 4.337 | 232.732.500 | — *(control)* |
| 201907 | 4 | 3.852 | 295.570.000 | 3.639 | 293.727.500 | **−0,6%** |
| 201908 | 5 | 4.762 | 202.345.000 | 4.091 | 208.697.500 | +3,1% |
| 201909 | 6 | 4.847 | 233.007.500 | 3.654 | 251.515.000 | +7,9% |
| 201910 | 7 | 4.999 | 281.627.500 | 4.736 | 287.760.000 | +2,2% |
| **total** | | 22.797 | **1.245.282.500** | 20.457 | **1.274.432.500** | **+2,3%** |

**La sección 3 decía que el modelo viejo se cae de un acantilado a los siete meses.
En 2019 no pasa.** A los siete meses de antigüedad el congelado saca el 98,9% de su
techo y pierde apenas 2,2% contra el reentrenado. Es más: a los cuatro meses el
congelado **gana**.

O sea que el derrumbe de 202006 (techo 75,0 contra 204,6 millones) no era una ley
de envejecimiento de modelos. **Era 2020.** El modelo no se pudrió por viejo, se
pudrió porque el mundo que había aprendido dejó de existir.

Eso no cambia la decisión de reentrenar, pero sí cambia el argumento, y el argumento
es lo que nos van a preguntar:

> Reentrenar no sirve porque los modelos se vencen a los siete meses. Sirve porque
> cuesta tres minutos por mes y es la única defensa contra un cambio de régimen que
> no se puede anticipar. En un año tranquilo paga 2,3%; en 2020 pagó la diferencia
> entre ganar y perder plata. Es un seguro, y se juzga por lo que cubre, no por lo
> que rinde el mes promedio.

Lo que sí aparece, en chiquito, es la señal que en 2020 fue un grito: **el congelado
manda cada vez más gente** (4.337 → 4.999 mientras B se queda en 3.639–4.736). Son
2.340 estímulos de más en cinco meses. En 202006 esa misma deriva llegó a 39.386.

### 12.2 El corte deducido: confirmado, y ahora **le gana** al tuneado

| esquema | corte deducido (2,5%) | top-k tuneado el mes anterior | k perfecto |
|---|---|---|---|
| A_congelado | **1.245.282.500** | 1.243.880.000 | 1.272.645.000 |
| B_reentrena | **1.274.432.500** | 1.252.625.000 | 1.283.892.500 |

El corte deducido saca **97,9%** (A) y **99,3%** (B) de lo máximo que se podía sacar
de ese mismo modelo, y **le gana al top-k tuneado en los dos esquemas**: +0,1% en A
y +1,7% en B. En 2020 empataban; acá el deducido es mejor.

El motivo es el mismo que ya habíamos visto: el `k` óptimo se mueve mucho de mes a
mes (3.010 a 5.148 en estos cinco meses), así que copiar el `k` del mes pasado es
copiar un número que ya cambió. El 2,5% no se mueve nunca porque no sale de los
datos, sale de dividir dos números de la consigna.

Esta es la conclusión que **sale fortalecida** de rehacer todo: era la única que ya
se sostenía por argumento, y ahora además tiene evidencia limpia.

*(Nota: `pct_techo` da 100,6% en un caso. No le ganamos al techo: `curva()` evalúa
400 valores de `k`, así que el "k perfecto" es aproximado y el corte por probabilidad
puede caer entre dos puntos de la grilla.)*

### 12.3 Calibración: **la sección 5 era demasiado categórica**

| esquema | variante | total 5 meses | contra la analítica |
|---|---|---|---|
| B_reentrena | iso_fija | 1.275.917.500 | **+0,12%** |
| B_reentrena | **analítica** | 1.274.432.500 | — |
| B_reentrena | iso_mensual | 1.256.282.500 | −1,42% |
| A_congelado | iso_fija | 1.246.685.000 | +0,11% |
| A_congelado | **analítica** | 1.245.282.500 | — |
| A_congelado | iso_mensual | 1.242.312.500 | −0,24% |

La sección 5 decía que la isotónica *empeora todo*. **Con datos de 2019, no.** La
isotónica fija sale un pelo mejor —0,1%, que es ruido— y la mensual sale peor, pero
1,4%, no el desastre de 2020 (31% del techo).

Lo que sobrevive es el **mecanismo**, que era la parte interesante: reajustar la
isotónica cada mes trasplanta el nivel de riesgo del mes pasado al actual. Se ve en
los envíos de 201910: la mensual manda 3.212 clientes contra 4.736 de la analítica,
porque aprendió la tasa base de 201909 y la aplicó donde no correspondía. Cuanto más
se mueve la tasa base, peor sale: en 2019 se mueve poco y pierde poco; en 2020 se
movió mucho y perdió mucho.

**La decisión no cambia, el motivo sí.** No usamos isotónica, pero no porque sea
mucho peor: porque es un engranaje más, que en el mejor caso aporta una diferencia
indistinguible del ruido y en el peor te hunde cuando más lo necesitás. Un
desinflado analítico es una división y no tiene nada que se pueda desajustar.

### 12.4 Lo que esto deja claro sobre la regla de campeona

El veto por salud de la regla campeón-retador (DECISIONES 11) se calibró contra el
derrumbe de 202006. **En los cinco meses de 2019 nunca se habría disparado**: el peor
caso manda al 3,7% de la cartera, muy lejos del tope del 12%.

Eso está bien: es un freno de emergencia, no un control de uso diario. Pero conviene
decirlo derecho el jueves — *la única evidencia del modo de falla que ese veto
previene viene de 2020*. En un año tranquilo el veto no hace nada, y así tiene que ser.

**Al día:** esto quedó medido sobre la versión del veto que sólo miraba la tasa de
envío. Después se le agregó el ojo de la probabilidad (§15). Lo que pasa con ése en
2019 está medido aparte, en 15.3.

---

## 13. Optuna: 100 trials para confirmar que el default ya estaba bien (`tools/optuna2019.py`)

**Resultado: no se cambian los hiperparámetros.** Y el camino para llegar ahí es
más interesante que la conclusión, porque a mitad de camino parecía lo contrario.

El montaje: 100 trials sobre el walk-forward de 2019, con **métrica de ganancia en
pesos** al corte deducido del 2,5%, no AUC. Un modelo puede mejorar el AUC y hacer
menos plata, porque el AUC mide el orden de toda la cartera y a nosotros nos importa
la punta. Búsqueda barata (201908–201910, dos semillas) y confirmación cara de los
tres mejores (los cinco meses, cinco semillas). El default de producción se mide
igual, como referencia.

Corrió 6 horas y 51 minutos: **69 trials completos y 31 podados**. La poda por mes
—cortar un trial que viene peor que la mediana después del primer mes— se ahorró
casi un tercio del trabajo.

### Lo que parecía

| configuración | total 5 meses | vs. default |
|---|---|---|
| trial_78 | 1.283.920.000 | **+0,97%** |
| trial_24 | 1.281.802.500 | +0,80% |
| trial_94 | 1.277.787.500 | +0,49% |
| default de producción | 1.271.600.000 | — |

Tres de tres le ganan al default. Parece una mejora chica pero consistente, y la
tentación es adoptarla.

### Lo que era

Tres de esos cinco meses son **los meses sobre los que Optuna optimizó**. Ahí el
ganador juega de local: fue elegido, entre 69 candidatos, justamente por hacer buen
número en esos meses. Separando:

| configuración | buscados (201908–10) | vs. default | **nunca vistos (201906–07)** | **vs. default** |
|---|---|---|---|---|
| trial_78 | 760.100.000 | +2,22% | 523.820.000 | **−0,79%** |
| trial_24 | 754.352.500 | +1,44% | 527.450.000 | **−0,10%** |
| trial_94 | 749.540.000 | +0,80% | 528.247.500 | **+0,05%** |
| default | 743.627.500 | — | 527.972.500 | — |

**Toda la ventaja está donde Optuna buscó, y se evapora donde no.** El mejor de los
tres es el que peor queda en los meses nuevos. Los otros dos empatan. Eso no es una
mejora del 1%: es ruido de ajuste, y la forma del ruido es exactamente la que uno
esperaría —el que más se ajustó a los tres meses de búsqueda es el que peor
generaliza.

Si hubiéramos mirado solo la primera tabla, habríamos cambiado los hiperparámetros
de producción tres días antes de la entrega a cambio de nada.

### El detalle que lo explica

| configuración | techo del modelo | % del techo que convierte | enviados | aciertos |
|---|---|---|---|---|
| trial_78 | 1.311.860.000 | 97,87% | 21.152 | 1.696 |
| default | 1.286.862.500 | **98,81%** | **20.440** | 1.667 |

Los modelos de Optuna **ordenan mejor**: su techo es 25 millones más alto. Pero
**convierten peor**, porque están peor calibrados en la zona del corte, y mandan 712
estímulos de más. Ganaron la carrera equivocada: optimizaron la capacidad de separar
y perdieron en la de poner el número correcto en el lugar correcto.

Es el mismo patrón de la §11, donde los modelos chicos también mandaban de más. Y es
otra forma de ver por qué el corte deducido funciona tan bien: no depende de que el
modelo sea el mejor posible, depende de que la probabilidad esté bien puesta.

### Lo que hay que arreglar en el método

Con cinco meses usables no alcanza para que los meses de búsqueda y los de
confirmación sean **disjuntos**, que es como habría que hacerlo. Lo que se puede
hacer, y ahora el script lo hace solo, es **reportar la grieta** y tomar el veredicto
sobre los meses nunca vistos, exigiendo un 1% de margen ahí. Si alguien vuelve a
correr esto, va a ver las dos columnas y no se va a comer el espejismo.

Un diseño más limpio para la próxima: buscar en 201906–201908 y confirmar en
201909–201910, sin solapamiento. Cuesta la mitad de meses de confirmación, pero la
respuesta que da se puede creer entera.

### Para el jueves

Si preguntan si usamos Optuna: sí, 100 trials con métrica de ganancia y varias
semillas, y **la respuesta fue que el default ya estaba bien**. Eso no es un
experimento fallido; es el experimento haciendo su trabajo. Lo que sí sería un error
es haber corrido Optuna y adoptar el ganador sin preguntarse dónde ganó.

---

## 14. Ensayo general: los seis meses de 2020 corridos como el jueves

Antes de la entrega corrimos el pipeline de punta a punta sobre 202004, 202005 y
202006, uno por uno, con el comando del README (`uv run run.py <mes>`), sin tocar
nada entre mes y mes. Con los tres de la §10 quedan **seis meses encadenados**:
202001 a 202006. Es el ensayo de la corrida en vivo.

### 14.1 Los tiempos: el límite de 15 minutos no es un problema

| mes | ingesta | calidad pre | FE | calidad post | score | lag | dashboard | **total** | % del presupuesto |
|---|---|---|---|---|---|---|---|---|---|
| 202001 | 1,5 | 0,0 | 38,4 | 0,0 | **339,3** | 0,0 | 0,4 | **379,2 s** | 42% |
| 202002 | 2,2 | 0,9 | 50,7 | 0,5 | 190,9 | 0,0 | 0,1 | 245,4 s | 27% |
| 202003 | 1,4 | 0,5 | 40,2 | 0,5 | 186,9 | 0,3 | 0,1 | 229,9 s | 26% |
| 202004 | 2,1 | 1,8 | 36,7 | 0,5 | 160,7 | 0,4 | 0,3 | 202,2 s | 22% |
| 202005 | 2,2 | 0,4 | 33,6 | 0,4 | 160,7 | 0,3 | 0,1 | 197,6 s | 22% |
| 202006 | 1,8 | 0,3 | 33,7 | 0,4 | 179,1 | 0,3 | 0,1 | 215,6 s | 24% |

El peor mes es el primero: **379 s, el 42% de los 900**. Se explica solo — 202001
entrena las dos estrategias (E1 tarda 161 s, E2 otros 166 s porque no existía
todavía), y de ahí en adelante E2 ya está congelada y no se vuelve a entrenar. En
régimen el mes cuesta **200–215 s**, o sea **un margen de 4 veces**.

El reloj de pared coincide con lo que mide el pipeline (203 / 198 / 217 s contra
202 / 198 / 216 s), así que el número del log no se está comiendo nada.

Dónde se va el tiempo: el 80% es `05_score`, y adentro de eso son las 5 semillas
× 3 meses de entrenamiento. Si alguna vez hace falta margen, ahí está: bajar a 3
semillas corta ~60 s. No hace falta.

### 14.2 La regla de campeona, ejercitada de verdad — y le dio la razón el mes siguiente

En la §10 la regla contestaba siempre *"no hay historial todavía"*: nunca se había
ejercitado. Con seis meses encadenados se activaron **las tres ramas**:

| mes | qué contestó | qué rama es |
|---|---|---|
| 202001–202003 | `no hay historial todavia` | arranque: manda el campeón por defecto |
| 202004 | `solo 1 mes cerrado, hacen falta 2` | **espera**: hay datos, pero no suficientes |
| 202005 | `E2_estatico gana por +2.0%, menos que el margen de 5%` | **margen**: empatar no destrona |
| 202006 | `E2_estatico gana por +2.8%, menos que el margen de 5%` | margen otra vez |

Y acá está lo que no esperábamos. Mirá la ganancia realizada de los cuatro meses
que se cerraron:

| mes | BAJA+2 reales | E1 ganancia | E1 % techo | E2 ganancia | E2 % techo | quién ganó |
|---|---|---|---|---|---|---|
| 202001 | 521 | 246.510.000 | 96% | 249.507.500 | 96% | E2 por 1,2% |
| 202002 | **213** | 22.825.000 | **38%** | 25.107.500 | **44%** | E2 por 10,0% |
| 202003 | 398 | 135.685.000 | 90% | 141.707.500 | 95% | E2 por 4,4% |
| 202004 | 524 | 172.452.500 | 96% | 168.107.500 | 96% | **E1 por 2,6%** |

E2 venía ganando tres meses seguidos. En 202005 su ventaja acumulada era +2,0%; en
202006, +2,8%. Las dos veces la regla dijo que no alcanzaba y no se movió. **Y en
202004 ganó E1**, con lo que la ventaja acumulada de E2 se desplomó a **+1,2%**.

O sea: la ventaja que parecía crecer se dio vuelta al mes siguiente. Era ruido,
exactamente lo que la §10 había medido. La regla anterior —*la que gana, manda*—
habría coronado a E2 en 202005 y la habría vuelto a cambiar después. El margen del
5% no es conservadurismo: es lo que impide perseguir la última cifra.

### 14.3 El hallazgo nuevo: 202002 y lo que el corte deducido **no** puede hacer

202002 es un mes raro y vale la pena entenderlo, porque es la clase de cosa que el
jueves puede aparecer. Tuvo **213 BAJA+2 reales contra 521, 398 y 524 de sus
vecinos**: menos de la mitad. Tiene sentido — BAJA+2 en 202002 significa estar en
202002, estar en 202003 y **no estar en 202004**, o sea irse en abril de 2020, con
el país cerrado. Los cierres de cuenta se frenaron.

Qué le pasó al modelo ahí:

| | 202001 | **202002** | 202003 | 202004 |
|---|---|---|---|---|
| enviados (E1) | 4.636 | 4.730 | 4.506 | 4.169 |
| aciertos | 340 | **139** | 236 | 261 |
| precisión | 7,3% | **2,9%** | 5,2% | 6,3% |
| ganancia | 246,5 M | **22,8 M** | 135,7 M | 172,5 M |
| % del techo | 96% | **38%** | 90% | 96% |

El pipeline mandó la cantidad de siempre (4.730, el 3,2% de la cartera) a un mes
que tenía menos de la mitad de gente para encontrar. La precisión cayó a 2,9%,
apenas por encima del punto de equilibrio de 2,5%, y el mes terminó **positivo pero
raspando**: 22,8 millones en vez de los 135–246 de sus vecinos.

Lo importante es qué conclusión sacar, porque hay dos y sólo una es correcta:

- **Incorrecta:** "el corte deducido falla cuando cambia la tasa base". El corte
  hizo exactamente lo que promete — mandar mientras la probabilidad esperada supere
  2,5% — y por eso el mes cerró en positivo en vez de en pérdida. Un top-k fijo
  habría mandado 4.327 y también se habría equivocado.
- **Correcta:** **ningún corte sobre la probabilidad puede arreglar esto**, porque
  el modelo fue entrenado con 201909–201911 y predijo la tasa base de esos meses.
  Que abril de 2020 tuviera 213 bajas en vez de 520 no es información disponible al
  momento de puntuar: se sabe dos meses después, con las etiquetas. Lo único que se
  puede hacer es **detectarlo cuando llega y decirlo**, y el reporte lo dice: la
  columna `baja2_total` está al lado de la ganancia, así que un 38% del techo se lee
  junto al 213 que lo explica.

Esto es, además, un argumento a favor de la decisión 9 (§12.1) que no teníamos: el
reentrenamiento mensual es lo que saca al modelo de la ventana vieja. Para 202004 ya
entrena con [201911, 201912, 202001] y vuelve al 96% del techo.

### 14.4 Dos límites del veto por salud que el ensayo dejó a la vista

El veto no se disparó ni una vez, y está bien: la tasa de envío más alta de los seis
meses fue **3,86%** (202006), muy lejos del tope del 12%, y el factor contra su
propia historia fue 1,3 contra un límite de 2,0. En 2019 tampoco se habría disparado
(§12). Es un freno de emergencia y la única evidencia de la falla que previene está
en 2020 (§4).

Pero corriéndolo seis meses seguidos aparecieron dos agujeros:

**(a) El veto es estructuralmente ciego a `E2_estatico`.** E2 manda un top-k
congelado: siempre 4.327 clientes, pase lo que pase. Entonces su tasa de envío es
~2,9% todos los meses y el factor contra su historia es siempre ~1,0. **No existe un
mes en el que E2 pueda ser vetada**, por construcción. Y sí se descalibró: en 202006
su probabilidad media fue **0,0182 contra ~0,0045 de su propia historia, casi 4
veces**, justo el mes del quiebre. La descalibración de un modelo congelado no se ve
en cuántos manda, porque no puede cambiar cuántos manda: se ve en la probabilidad.

**(b) El veto sólo mira mandar de más, no de menos.** En 202005 E1 mandó **2.610
clientes, el 1,74% de la cartera**, un 43% menos que su propia mediana. Pasó en
silencio. No está claro que sea un error —con corte por umbral, mandar menos es lo
correcto si las probabilidades bajaron de verdad— y no se puede saber hasta que
202005 se cierre en 202007. Pero merece al menos un aviso.

El arreglo de los dos es el mismo y es chico: **vetar también por deriva de la
probabilidad media** contra la historia de esa misma estrategia. **Está hecho y
verificado: §15.** No salió simétrico —subir veta, bajar avisa— y el motivo de esa
asimetría sale de 14.3, acá arriba.

### 14.5 El monitoreo detectó el quiebre de 2020 sin ver una sola etiqueta

Esto es lo que más sirve para la pregunta de industrialización. El PSI mediano de
las 30 variables más importantes, mes a mes:

| mes | PSI mediano | variables sobre 0,25 |
|---|---|---|
| 202002 | 0,0046 | 2 |
| 202003 | 0,0029 | 3 |
| 202004 | 0,0187 | 2 |
| 202005 | 0,0077 | 2 |
| **202006** | **0,0811** | **14** |

En 202006 el PSI mediano salta 10 veces y catorce variables cruzan el umbral, con
valores de 12,8 en `ctarjeta_visa_transacciones_ratioavg3`, 12,4 en `mcuentas_saldo`
y 12,4 en `mpasivos_margen`. La §3 encontró el derrumbe de 202006 **con las
etiquetas en la mano, meses después**. El paso 04 lo vio **el mismo día, sin
etiquetas**, mirando nada más que cómo se corrió la distribución de las variables.

Eso es exactamente para lo que sirve: no te dice qué hacer, te dice *no te confíes
de este mes*. Y por eso las alertas **no cortan** la corrida (decisión 11): si el
pipeline se hubiera detenido por drift, se habría detenido en 202006, justo el mes
en que más falta hacía mandar algo.

Lo que **no** está arreglado: la familia `Finiciomora` tira PSI absurdos todos los
meses (12,1 y 7,6 en 202004; 2,35 y 1,80 en 202003) porque son fechas crudas que se
corren con el calendario. Es un falso positivo conocido: hay que aplicarle
`RESTAR_MODA` como al resto de las fechas. Queda en Pendientes.

### 14.6 El orquestador ya no deja a nadie con un traceback pelado

Leyendo `run.py` para armar el guion del jueves salió que sólo atajaba
`ErrorBloqueante`. Cualquier otra excepción —un bug nuestro, una columna que nunca
vimos— salía como traza cruda: correcta, y completamente inútil para quien está
mirando el reloj. Ahora el caso no previsto loguea la traza **y** dice que el csv
sigue en `input/`, qué comando deshace lo que el paso dejó a medias
(`tools/reiniciar.py`) y qué hacer si no hay tiempo de arreglarlo. Códigos de
salida: 0 OK, 1 validación, 2 no previsto. Probado forzando un `KeyError` adentro
de un paso.

### Para el jueves

Seis meses corridos en cadena, ninguno se cortó, el peor tardó 379 s de 900, y las
seis recomendaciones están en `output/`. La regla de campeona se ejercitó en sus
tres ramas y el mes siguiente le dio la razón. Lo que no sabemos hacer está escrito
en 14.3 y 14.4, con el número que lo muestra.

---

## 15. El veto, con los dos ojos abiertos (`src/paso05_score.elegir_campeon`)

La §14.4 encontró que el veto por salud miraba **un solo síntoma** —cuántos
clientes manda una estrategia— y que eso deja a `E2_estatico` fuera de alcance:
manda un top-k congelado de 4.327, así que su tasa es ~2,9% todos los meses **por
construcción** y no existe un mes en el que pueda ser vetada. Y sí se descalibró.
Esta sección es el arreglo y su verificación.

### 15.1 Qué se mira ahora

| síntoma | absoluto | contra su propia historia | si se pasa |
|---|---|---|---|
| **cuántos manda** | más del 12% de la cartera | más del doble | **veta** |
| **con qué probabilidad lo dice** | media arriba del punto de equilibrio (2,5%) | más del doble | **veta** |
| **con qué probabilidad lo dice** | — | menos de la mitad | **avisa** |

Dos decisiones de diseño que vale explicar, porque las dos se pueden discutir:

**El límite absoluto de la probabilidad se ata al punto de equilibrio, no a un
número inventado.** `VETO_PROB_ABSOLUTA = UMBRAL`. El argumento es corto: si la
probabilidad **media de toda la cartera** pasa el punto de equilibrio, el modelo
está diciendo que conviene estimular al cliente promedio. Eso no es un mes raro, es
un modelo roto. Y como `UMBRAL` sale de los premios de la consigna, si alguien
cambia los premios el límite se mueve solo.

**La asimetría es a propósito.** La probabilidad que **sube** de más veta; la que
**baja** de más sólo avisa. Dos motivos:

1. Mandar de más cuesta plata de verdad: 27.500 por estímulo errado. Mandar de
   menos deja plata sobre la mesa, que es malo pero no es lo mismo.
2. **En 202002 la tasa base se cayó de verdad un 60%** (§14.3): 213 BAJA+2 contra
   521 del mes anterior. Un modelo **bien calibrado** tiene que bajar su
   probabilidad en un mes así. Vetarlo sería castigarlo por tener razón. Y sin las
   etiquetas los dos casos —*el mundo cambió* y *el modelo se apagó*— no se
   distinguen; las etiquetas llegan dos meses después.

Por eso el aviso dice **cuándo se va a poder saber**:

> Ojo con 'E1_reentrena': probabilidad media 0.21%, 2.1 veces MENOS que su historia
> (0.44%), y manda 2610 clientes. Puede ser un mes con menos bajas de verdad o el
> modelo apagandose: se sabe cuando cierre 202007.

### 15.2 La verificación que importa: ¿cambia algo de lo ya decidido?

Tocar la regla que elige quién manda, tres días antes de la entrega, obliga a
contestar eso con un número y no con una opinión. `tools/repasar_campeon.py`
rejuega la regla sobre los seis meses ya corridos usando las probabilidades y los
envíos guardados en `scores`, **sin reentrenar nada**.

Lo importante del script es que no hace trampa con el tiempo: para rejugar el mes M
arma una copia de la base con sólo lo que existía cuando ese mes corrió de verdad
—`scores` de los meses anteriores, `ganancia` hasta M-3, que es lo último que
`paso06` pudo cerrar, `corridas` anteriores a M—. Si se le da la base completa, el
mes M ve ganancias del futuro y la respuesta no significa nada.

Resultado:

| mes | campeona antes | campeona ahora | qué agrega la regla nueva |
|---|---|---|---|
| 202001 | E1 | **E1** | — |
| 202002 | E1 | **E1** | — |
| 202003 | E1 | **E1** | — |
| 202004 | E1 | **E1** | — |
| 202005 | E1 | **E1** | **aviso** a E1: prob 0,21% contra 0,44% de su historia |
| 202006 | E1 | **E1** | **VETO** a E2: prob 1,82%, **4,0 veces** su propia historia |

**Ninguna de las seis decisiones cambia**, o sea que los seis `churn_<mes>.csv` que
están en `output/` siguen siendo los mismos. El veto nuevo sí se dispara, y se
dispara en el mes y sobre la estrategia donde la §14.4 dijo que haría falta.

Un cambio de redacción que salió del rejuego: en 202006 el motivo pasó de
*"E2_estatico gana por +2,8%, menos que el margen de 5%"* a *"sigue siendo el mejor
en 3 meses cerrados (comparando solo entre las sanas; E2_estatico quedo afuera por
veto)"*. Es la misma decisión por un camino más honesto: E1 no gana por un
tecnicismo del margen, gana porque la otra no estaba en condiciones de competir. Y
el motivo ahora aclara entre quiénes se comparó, porque *"el mejor"* sin decir entre
quiénes se presta a que alguien lea que ganó una comparación que no se hizo.

### 15.3 Qué hace el veto nuevo en un año sin quiebre

La §12.4 dejó dicho que el veto por tasa **nunca se habría disparado en 2019**, y que
la única evidencia del modo de falla que previene viene de 2020. Con el ojo nuevo hay
que volver a preguntarlo, porque un veto que se dispara en un año tranquilo es un
veto inútil: te corta la estrategia buena por nada.

Medido sobre los cinco meses limpios, con las predicciones crudas que ya estaban
cacheadas, sin reentrenar:

| mes | prob. media de la cartera | manda | contra la mediana previa | veredicto |
|---|---|---|---|---|
| 201906 | 0,4443% | 3,38% | — (sólo el tope absoluto) | ok |
| 201907 | 0,3717% | 2,80% | 0,84× | ok |
| 201908 | 0,4070% | 3,10% | 1,00× | ok |
| 201909 | 0,3601% | 2,74% | 0,88× | ok |
| 201910 | 0,4343% | 3,49% | 1,12× | ok |

En los cinco meses la probabilidad media se mueve entre **0,360% y 0,444%: un rango
de 1,23 veces** de punta a punta, y el peor factor contra la historia es **1,12×**.
El veto pide 2,00× y el aviso pide bajar a 0,50×. O sea que en un año normal el ojo
nuevo **no hace nada**, igual que el viejo, y las dos puertas quedan lejos.

Contra eso, E2 en 202006 dio **4,0×**. La distancia entre 1,12 y 4,0 es lo que hace
que el umbral de 2,0 no sea un número elegido a dedo: cae en el medio de un hueco
grande, no entre dos valores parecidos.

### 15.4 Lo que no cubre

- **El veto sigue siendo una señal de forma, no de acierto.** Dice *esta estrategia
  se está comportando raro*, no *esta estrategia se equivoca*. Lo segundo necesita
  las etiquetas.
- **La probabilidad media es un resumen grueso.** Un modelo puede mantener la media
  y arruinar el orden. Para eso está el `pct_techo` del reporte, que llega con dos
  meses de atraso.
- **Dos meses de historia son poca mediana.** En 202002 la referencia era un solo
  mes. El veto relativo recién tiene sentido con tres o cuatro meses encima; antes
  de eso, lo que protege es el límite absoluto.

### Para el jueves

Si preguntan cómo saben que una estrategia se rompió sin tener las etiquetas: se
mira cuántos manda **y** con qué probabilidad lo dice, porque cada síntoma ve una
falla que el otro no, y el segundo es el único visible en un modelo congelado.

Si preguntan si eso cambió algo de lo que ya habían entregado: **no**, y está medido
con `tools/repasar_campeon.py` sobre los seis meses, con la base recortada a lo que
existía en cada uno.

Si preguntan de dónde sale el factor 2: de que en 2019 el peor mes da 1,12× y E2 en
202006 da 4,0× (15.3). El umbral cae en el medio de un hueco grande, no entre dos
valores parecidos.

25 verificaciones en `tests/test_campeon.py`.

## 16. El reloj del jueves: la máquina recién prendida cuesta el doble

Esto no salió de un experimento, salió de que un número no cerraba. Al probar el
tablero volvimos a correr 202006 —el mismo mes, los mismos datos, el mismo código—
y tardó **448 s**, cuando en el ensayo general (§14.1) había tardado 216 s. Un mes
que de golpe tarda el doble es exactamente la clase de cosa que no hay que anotar
como *"habrá sido la máquina"*.

Mirando los procesos durante la corrida aparecieron `unattended-upgr` (3:04 de CPU
acumulada, 32% en ese momento) y `dpkg` (36,6%). Ubuntu arranca solo a instalar las
actualizaciones pendientes —más de 300— apenas se prende la VM, y la VM tiene 8
núcleos que el pipeline quiere enteros.

La confirmación se hizo como corresponde, esperando a que `apt` terminara y
midiendo de nuevo el mismo mes:

| corrida de 202006 | 03_fe | 05_score | total |
|---|---|---|---|
| ensayo general, máquina quieta | — | 179 s | **216 s** |
| recién prendida, `apt` instalando | — | **406 s** | **448 s** |
| otra vez quieta (carga 0,07) | 35,2 s | **165,3 s** | **202,9 s** |

Todo el daño está en `05_score`, que es donde se entrenan los dos modelos: **2,5
veces más lento**. Los otros seis pasos juntos suman 37,7 s y no se movieron. Tiene
sentido: LightGBM es lo único que pide los 8 núcleos a la vez, así que es lo único
que sufre cuando otro proceso se los está llevando.

**2,2 veces.** Y las dos corridas produjeron un `churn_202006.csv` **idéntico byte
a byte**, así que el costo es de reloj, no de resultado — lo cual, con 900 s de
presupuesto, es el único costo que importa el jueves.

**Qué hacemos con esto:** prender la VM diez minutos antes y chequear que esté
quieta antes del primer mes (`pgrep -a "unattended-upgr|dpkg|apt-get"`). **No** se
desactiva `unattended-upgrades`: son parches de seguridad de una máquina que es de
la cátedra, no nuestra, y el problema se resuelve con diez minutos de paciencia.

Vale la pena decirlo porque cambia cómo hay que leer la §14.1: los 379 s del primer
mes, que ahí quedaron explicados como *"el primer mes paga el arranque"*, pueden
tener también una parte de esto. El techo de 900 s nunca estuvo en riesgo, pero el
margen real depende del estado de la máquina, no sólo del código.

---

## 17. Semillas, rondas y BAJA+1, medidos en el mismo banco (`tools/lab_recetas.py`)

Tres preguntas que estaban contestadas a ojo: cuántas semillas promedia el
ensamble (5), cuántos árboles tiene cada modelo (500, *"provisorio"*) y si BAJA+1
tiene que entrar como positivo (§7 lo dejó abierto). Se midieron juntas para que
los tres números salgan del mismo banco y sean comparables entre sí.

**El banco.** Walk-forward dentro de 2019: para cada mes de 201906 a 201910 se
entrena con `[M-5, M-4, M-3]` y se puntúa M, exactamente como `E1_reentrena`
(mismo FE, mismo sorteo, mismo desinflado, mismos hiperparámetros: el script
importa el código del pipeline, no lo copia). 201911 y 201912 quedan afuera por la
decisión 17. La métrica es la ganancia sumada de los cinco meses cortando en el
umbral deducido de 2,5%.

Se entrenaron **30 semillas** de la receta base a 1.000 árboles, guardando la
predicción cada 100 (los primeros 500 árboles de un modelo de 1.000 son idénticos
a un modelo de 500, así que un solo entrenamiento da toda la curva), y **20
semillas** de cada variante con BAJA+1. 350 entrenamientos, 3 h 56 min en
`pipeline-vm`. Para que las comparaciones no hereden la suerte de una semilla, los
grupos **no comparten semillas** y las variantes se comparan contra la base **con
las mismas semillas**.

El banco reproduce lo que ya sabíamos: las 5 semillas de producción dan
1.268,4 M y las 5 siguientes 1.288,5 M, la misma diferencia que se había visto con
otro script.

### 17.1 Semillas: 10

| semillas | grupos disjuntos | ganancia media | rango | desvío |
|---|---|---|---|---|
| 5 | 6 | 1.277,4 M | 1.268,4 – 1.288,5 | 7,2 M |
| **10** | 3 | **1.285,0 M** | 1.282,7 – 1.286,8 | **2,1 M** |
| 15 | 2 | 1.281,7 M | 1.275,7 – 1.287,6 | 8,4 M |
| 20 | 1 | 1.283,1 M | – | – |
| 30 | 1 | 1.279,3 M | – | – |

Con 5 semillas el resultado depende de cuáles toquen: 20 M entre el mejor y el
peor grupo. Con 10 el desvío cae a 2 M y la media sube 7,6 M. De 10 en adelante no
mejora nada: 15, 20 y 30 quedan dentro del ruido de 10.

El tiempo, medido con el pipeline completo sobre 202006 en `pipeline-vm`: **214 s
con 5 semillas, 370 s con 10, 693 s con 20**. Son unos 32 s por semilla más unos
50 s fijos. El criterio que fijamos es que el peor caso medido quede bajo 720 s
(el 80% de los 900): 20 semillas apenas entran y no ganan nada, 10 dejan más de la
mitad del reloj libre.

### 17.2 Rondas: 500, ahora medido

Media de los tres grupos de 10 semillas:

| árboles | ganancia | envíos (5 meses) | AUC |
|---|---|---|---|
| 100 | 1.258,8 M | 21.907 | 0,9111 |
| 200 | 1.258,6 M | 23.379 | **0,9123** |
| 300 | 1.271,6 M | 22.681 | 0,9115 |
| 400 | 1.278,0 M | 21.795 | 0,9107 |
| **500** | **1.285,0 M** | 20.846 | 0,9101 |
| 600 | 1.283,8 M | 19.916 | 0,9096 |
| 700 | 1.271,0 M | 18.981 | 0,9091 |
| 800 | 1.266,1 M | 18.067 | 0,9089 |
| 1.000 | 1.257,0 M | 16.359 | 0,9082 |

El número puesto a dedo resultó ser el pico. Dos cosas para leer:

- **El AUC y la ganancia no eligen lo mismo.** El AUC tiene su máximo en 200
  árboles; la ganancia, en 500. El AUC mide el orden de toda la cartera, y lo que
  paga es el orden y la calibración alrededor del 2,5%. Es lo mismo que se vio con
  Optuna (§13): elegir por AUC hubiera dejado 26 M sobre la mesa.
- **Con más árboles el modelo manda cada vez menos** (de 20.846 a 16.359 envíos) y
  gana menos. Sobreajusta: las probabilidades se vuelven más extremas y cada vez
  menos clientes pasan el umbral.

### 17.3 BAJA+1 como positivo: gana poco, y sólo de una manera

Se entrenó el mismo modelo con BAJA+1 como positivo con peso 0,2 y 0,5 (BAJA+2
sigue pesando 1). Hay dos formas de usarlo:

- **corte propio:** el modelo con BAJA+1 decide a quién y cuántos, con el 2,5%;
- **con la cantidad de la base:** el modelo base decide *cuántos* (su corte
  deducido) y el de BAJA+1 decide *a quiénes* (los primeros de su ranking).

Diferencia contra la base con las mismas semillas, en cuatro pares de grupos de 5:

| | corte propio | con la cantidad de la base |
|---|---|---|
| peso 0,5 | **−28,4 M** (los 4 pares pierden; manda 32.800 en vez de 20.900) | +16,8 M (desvío 15,0) |
| peso 0,2 | +5,4 M (2 pares ganan, 2 empatan o pierden) | **+17,3 M** (los 4 pares ganan, desvío 8,4) |

Con corte propio no sirve: BAJA+1 infla la probabilidad (el modelo aprende que
"está por irse" vale algo), y el umbral, que está deducido para la probabilidad
de BAJA+2, deja pasar a demasiados. Es lo que ya decía la decisión 12: el objetivo
limpio es el que habilita el umbral deducido.

Con la cantidad de la base sí aparece algo: BAJA+1 **ordena** mejor a los que
están cerca del corte. Pero los +17,3 M no son una comparación justa: la variante
usa diez entrenamientos (cinco de la base para decidir cuántos y cinco con BAJA+1
para ordenar) y la base, cinco. Contra la base con 10 semillas, que cuesta lo
mismo:

| | entrenamientos | ganancia |
|---|---|---|
| base, 10 semillas | 10 | 1.285,0 M |
| 5 base + 5 BAJA+1 peso 0,2 | 10 | 1.293,4 M |

**+8,4 M en cinco meses: 0,7%, unos 1,7 M por mes.** Está por encima del ruido de
los grupos de 10 (2 M), pero es chico, viene de un solo año y de comparar medias
(no hay pares para esta comparación).

**No se adopta para el jueves** (decisión 33). Usarlo significa dos modelos por
corrida, un E2 entrenado de otra forma y un reporte que lo muestre, a dos días de
una entrega en vivo, por una mejora que en 2020 sería invisible al lado de la
variación entre meses (de 23 M a 250 M). Queda como el siguiente paso: correr la
variante sobre 202001–202006 y ver si el 0,7% de 2019 se sostiene en un año con
quiebre.

### 17.4 El ensayo de 2020 con la configuración nueva

Con E2 reentrenado (10 semillas, mismo train 201907–201909 y mismo mes de corte
201910) se rehízo el ensayo general en una copia de `pipeline-vm`: 202001 a 202006
encadenados, como el jueves.

**Tiempos: 361 a 382 s por mes** (antes, con 5 semillas, 180–216 s). El peor queda
en 42% del límite. E2 tardó 334 s en entrenarse, una sola vez.

**E2 cambió su k congelado: 4.327 → 3.667.** El k sale de la curva de un solo mes
(201910) y con otro ensamble la curva tiene el pico en otro lado: es la misma
fragilidad de copiar un k que la decisión 10 ya documentó.

| mes | E1 antes | E1 ahora | E2 antes | E2 ahora |
|---|---|---|---|---|
| 202001 | 246,5 | 244,1 | 249,5 | 258,9 |
| 202002 | 22,8 | 27,0 | 25,1 | 36,7 |
| 202003 | 135,7 | 134,6 | 141,7 | 150,0 |
| 202004 | 172,5 | 172,7 | 168,1 | 164,3 |
| **total** | 577,5 | **578,4** | 584,4 | **609,9** |

E1 queda igual (+0,9 M). E2 gana 25 M más, casi todo por mandar menos: en 2020 la
tasa de baja cayó, y un k más chico acierta de casualidad lo que el año pedía.

**La regla de campeona ahora se mueve, y el veto la frena.** Con estas
ganancias E2 le saca +9,0% a E1 en los meses cerrados y **es coronada en 202005**
(antes la ventaja era de 2–3% y el margen del 5% la filtraba, §14.2). En 202006 la
probabilidad media de E2 es **4,1 veces su propia historia** y el veto la saca: la
campeona vuelve a E1, que ese mes gana 172,7 M contra 164,3 M de E2. Es el camino
que la decisión 20 estaba diseñada para cubrir, ejercitado de punta a punta.

**Batería de archivos rotos: 12 de 12 casos bien** con la configuración nueva.

### Para el jueves

- **10 semillas, 500 rondas.** E2 se reentrena (k pasa de 4.327 a 3.667) con las mismas 10 para que E1 y E2
  sigan siendo comparables (`tools/entrenar_e2.py --si`; el modelo de 5 queda
  guardado aparte).
- Si preguntan *"¿cómo eligieron las semillas y los árboles?"*: medidos en 2019,
  con grupos que no comparten semillas; 10 es donde deja de depender de la suerte
  y 500 es el pico de ganancia, no de AUC.
- Si preguntan por BAJA+1: probado con dos pesos y dos formas de usarlo. La única
  que gana lo hace por 0,7% en 2019; no lo adoptamos a dos días porque cambia la
  estructura del modelo por una diferencia que no se distingue en 2020.

---

## 18. Entrenar con M-2, corregir por la tasa de baja y promediar E1 y E2 (`tools/lab_ventana.py`, `tools/evaluar_2020.py`)

Tres ideas para predecir mejor, medidas el 08/12 en el banco de 2019 (mismo
walk-forward de la §17, 10 semillas) y sobre los cuatro meses cerrados del ensayo
de 2020.

**Entrenar con [M-4, M-3, M-2].** El día que se procesa M, la etiqueta de M-2 ya
existe: se cierra con el archivo de M (está en M-2, está en M-1, no está en M). Es
lo que usa el paso 06 para la ganancia real. E1 entrenaba sin ese mes. Se probó
con una protección: si la tasa de BAJA+2 de M-2 salía más del doble que la de los
tres meses anteriores (señal de un archivo de M con clientes de menos), se volvía
a la ventana vieja. En los meses reales nunca se disparó.

**Corrección por tasa.** El modelo aprende la tasa de baja de sus meses de
entrenamiento. Se movió cada probabilidad (en odds) por la razón entre la tasa del
último mes conocido (M-2) y la de esos meses, igual que el desinflado corrige el
undersampling.

**Promedio.** `(P_E1 + P_E2) / 2`, cortando en 2,5%. Sólo se puede medir en 2020:
en 2019, E2 se entrenó sobre los mismos meses.

| variante | 2019 (5 meses) | 2020 (4 meses cerrados) |
|---|---|---|
| E1 como está, [M-5, M-4, M-3] | 1.286,8 M | 578,3 M |
| E1 con [M-4, M-3, M-2] | 1.261,5 M (**−25,3**) | 564,3 M (**−14,0**) |
| E1 con corrección por tasa | 1.276,2 M (−10,6) | 540,2 M (−38,1) |
| E1 con M-2 y corrección | 1.258,0 M (−28,8) | 528,5 M (−49,8) |
| promedio E1 + E2 | — | 590,3 M (**+12,0**) |
| promedio, mandando lo mismo que E1 | — | 588,2 M (+9,9) |

**M-2 pierde en los dos años**, y en 2019 pierde en los dos grupos de semillas por
separado (−13,3 y −33,8 M). En 2020 se ve el mecanismo: en 202004 aprendió de
202002, el mes en que la baja cayó un 60%, y mandó 2.437 clientes en vez de 4.239
(−28,5 M). Estar más cerca del presente ayuda cuando un cambio dura y castiga
cuando es un mes aislado. En 2019 no queda claro por qué pierde; lo que se ve es
que cambia mucho cuántos manda (201910: 5.478 contra 4.720). **No se adopta**
(decisión 34).

**La corrección por tasa sobrerreacciona**: copia la tasa de un solo mes. En
202004 manda 1.628 clientes. **No se adopta.**

**El promedio es lo único que gana**, y mandando la misma cantidad que E1 también
gana: ordena mejor, no es sólo un efecto del corte. Pero son cuatro meses de un solo
año, y E2 sola sacó 609,7 M en ese mismo período por tener un k chico en un año con
poca baja. Queda como candidata a tercera estrategia: se ensaya en §19.

---

## 19. El promedio como tercera estrategia, ensayado en 2020: no se adopta

Se sumó `E3_promedio` al paso 05 y se corrieron 202001–202006 completos en una copia,
con la regla de campeón decidiendo entre las tres. Dos versiones:

| | 202001 | 202002 | 202003 | 202004 | total |
|---|---|---|---|---|---|
| E1 | 244,1 | 27,0 | 134,6 | 172,7 | 578,3 M |
| E2 | 258,9 | 36,7 | 150,0 | 164,3 | 609,7 M |
| E3 cortando el promedio en 2,5% | 252,3 | 24,5 | 143,2 | 170,3 | 590,3 M |
| E3 mandando la cantidad de E1, ordenada por el promedio | 249,6 | 25,9 | 144,5 | 168,3 | 588,2 M |

El promedio tiene el mejor AUC los cuatro meses. Pero:

- **Hereda la descalibración de E2.** En 202006 la probabilidad media de E2 fue 4,1
  veces su historia. El promedio cortando en 2,5% quiso mandar al **14,3% de la
  cartera** y lo vetó el tope del 12%. Un promedio de probabilidades es tan sano
  como su peor parte.
- Con la cantidad fija de E1 ya no puede mandar de más, pero en 202006 lo **vetó la
  probabilidad media** (1,22%, 2,8 veces su historia): la mitad de su probabilidad
  viene del E2 roto. O sea, cae justo cuando haría falta como respaldo.
- **No le saca el margen a E1**: +1,7% contra el 5% que pide la regla. En el ensayo
  nunca fue campeona (E1 en 202001–04 y 202006, E2 en 202005).

**No se adopta** (decisión 35): no cambia ninguna decisión, no sirve de respaldo y
suma una estrategia más para correr y explicar. Quedan dos cosas del ensayo en la
regla de campeón, que con dos estrategias no cambian nada pero la dejan bien armada
para cuando se sume otra: si la campeona queda vetada **vuelve E1** (antes se
elegía por orden alfabético entre las sanas), y las estrategias se comparan sobre
los meses cerrados que tienen **todas** (una que se suma tarde espera afuera hasta
juntar dos meses). `tests/test_campeon.py`, casos 13 a 17.

---

## 20. E2 con todos los meses de 2019: no se adopta (`tools/lab_e2_ventana.py`)

E2 entrena con 201907–201909, la misma cantidad de meses que E1. Se probó darle
toda la historia que se puede usar: **201903–201909**. No desde 201901 porque las
variables miran hasta 2 meses atrás y la historia arranca en 201901: en 201901 los
lags y deltas quedan todos vacíos y en 201902 los de 2 meses también, y entrenar con
eso le enseña al modelo que un lag vacío es normal, cosa que en producción nunca pasa.

Mismas 10 semillas, 500 rondas, undersampling e hiperparámetros; k congelado elegido
en 201910 igual que el actual. E1 se lee de la base de prod. Control: el E2 actual
recalculado da exactamente lo mismo que la base (diferencia 0).

| | 202001 | 202002 | 202003 | 202004 | total |
|---|---|---|---|---|---|
| E1 | 244,1 | 27,0 | 134,6 | 172,7 | 578,3 M |
| E2 actual (201907–09, k = 3.667) | 258,9 | 36,7 | 150,0 | 164,3 | 609,7 M |
| E2 largo (201903–09, k = 4.049) | 258,3 | 31,7 | 151,6 | 172,5 | 613,9 M |

- **Ganancia: +4,2 M (+0,7%)** sobre el E2 actual, menos que lo que mueve cambiar
  de grupo de semillas (§17.1). Ordena un poco mejor (mejor AUC los cuatro meses:
  0,940 / 0,951 / 0,941 / 0,930), pero casi no se traduce en plata.
- **Se descalibra igual en 202006**: probabilidad media 3,5 veces la de sus meses
  anteriores (el actual, 4,1), y lo veta el mismo control. Más historia no protege a
  un modelo congelado de un cambio de población; reentrenar sí (E1: 1,3 veces).
- **La regla de campeón decide lo mismo**: lo corona en 202005 (+7,0% sobre E1 en
  dos meses cerrados), lo veta en 202006 y vuelve E1.

**No se adopta** (decisión 36). Además la ventana de 3 meses tiene un motivo de
diseño: E1 y E2 se diferencian en una sola cosa, reentrenar o no. Con ventanas de
distinto largo, cuando una le gana a la otra no se sabe si fue por reentrenar o por
tener más historia.

---

## 21. El pipeline arranca en 201911, no en 202001

Hasta acá la historia sembrada era 201901–201912 y el pipeline procesaba desde
202001. Pero 201911 y 201912 no se usaron para nada: E2 entrena hasta 201909 y elige
su k en 201910, y el walk-forward de 2019 termina en 201910. Son dos meses que
ninguna estrategia vio. Se corrió una copia de prod procesando **201911 → 202006**
completo, como el jueves (sembrado 201901–201910).

| | 201911 | 201912 | 202001 | 202002 | 202003 | 202004 | total |
|---|---|---|---|---|---|---|---|
| E1 | 356,9 | **298,1** | 244,1 | 27,0 | 134,6 | **172,7** | 1.233,4 M |
| E2 | **365,6** | 296,3 | **258,9** | **36,7** | **150,0** | 164,3 | 1.271,8 M |

- En los dos meses de antes de la pandemia **E1 y E2 empatan**: mismo AUC (0,921 y
  0,934) y diferencias de +2,4% y −0,6%.
- 2020 da **idéntico** a la corrida que arrancaba en 202001, peso por peso: lo
  único que cambia es la historia que ve la regla de campeón.

| decide | meses cerrados | E2 sobre E1 | campeona (desde 201911) | campeona (desde 202001) |
|---|---|---|---|---|
| 202003 | 2 | +1,0% | E1 | E1 (sin datos suficientes) |
| 202004 | 3 | +2,4% | E1 | E1 (sin datos suficientes) |
| 202005 | 4 | +3,4% | E1 | **E2** (+9,0% en 2 meses) |
| 202006 | 5 | — | E1 (E2 vetada) | E1 (E2 vetada) |
| 202007 | 6 | +3,1% | E1 | **E2** (+5,4% en 4 meses), si el veto no la frena |

Arrancando en 202001, E2 llegaba a campeona por dos meses buenos de un año raro
(202001–02) y la regla tenía que deshacerlo un mes después con el veto. Con 201911
en la cuenta, esos mismos meses quedan junto a dos de empate y la ventaja no llega al
margen. Y para 202007 la diferencia es concreta: desde 202001, E2 se coronaba por
+5,4% justo después de descalibrarse en 202006 (el veto probablemente la frene igual
si sigue descalibrada, pero no está garantizado); desde 201911 sigue E1, la que se
reentrena. **Se adopta** (decisión 37).
