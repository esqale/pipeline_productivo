# El código, línea por línea

Este documento recorre **el código que corre**, en el orden en que se ejecuta, con las
líneas a la vista y qué hace cada una. Es para poder señalar y decir *esto hace esto*.

Si lo que buscás es el *por qué* de cada decisión, está en
[COMO_FUNCIONA.md](COMO_FUNCIONA.md). Acá hay el mínimo de "por qué" para que la línea se
entienda, y nada más.

**Los números de línea son reales**, copiados de los archivos por el script que generó
este documento, no transcriptos a mano. Abrí el archivo al lado y van a coincidir. Si
alguien edita el código, los números se corren.

**Cuánto código hay:** 1.749 líneas de Python.

| archivo | líneas | qué es |
|---|---|---|
| `run.py` | 111 | el orquestador |
| `src/config.py` | 113 | todos los parámetros |
| `src/fe.py` | 164 | las variables |
| `src/paso01_ingesta.py` | 105 | csv → parquet |
| `src/paso02_calidad_pre.py` | 202 | control del crudo |
| `src/paso03_fe.py` | 61 | arma el panel y llama a `fe.py` |
| `src/paso04_calidad_post.py` | 169 | PSI y vacíos |
| `src/paso05_score.py` | 414 | **entrena, puntúa, elige campeona** |
| `src/paso06_target_lag.py` | 136 | cierra la ganancia real |
| `src/paso07_dashboard.py` | 274 | el reporte |

Las primeras 20-40 líneas de cada archivo son **docstring**: el comentario de arriba que
explica qué hace el archivo y por qué. No las cito como código —son prosa y se leen
solas— pero están ahí y son parte del trabajo.

---

# 1. `run.py` — el orquestador

Es lo que corre cuando escribís `uv run run.py 202007`. Son 111 líneas, y conviene
entenderlo completo porque es el esqueleto de todo lo demás.

## 1.1 La lista de pasos (31-39)

```python
  31  PASOS = [
  32      ("01_ingesta", paso01_ingesta.run),
  33      ("02_calidad_pre", paso02_calidad_pre.run),
  34      ("03_fe", paso03_fe.run),
  35      ("04_calidad_post", paso04_calidad_post.run),
  36      ("05_score", paso05_score.run),
  37      ("06_target_lag", paso06_target_lag.run),
  38      ("07_dashboard", paso07_dashboard.run),
  39  ]
```

Esto es **todo** el diseño del pipeline: una lista de pares `(nombre, función)`. Para
agregar un paso se agrega una línea acá; para sacarlo, se borra.

- La lista es **ordenada** y se ejecuta de arriba hacia abajo. El orden importa: el FE
  necesita que la ingesta haya escrito el parquet, el score necesita el FE.
- Fijate que dice `paso01_ingesta.run` **sin paréntesis**: se guarda la función, no se la
  llama. Se la llama después, en el bucle de la línea 72.

## 1.2 El log (42-53)

```python
  42  def configurar_log(periodo: int) -> logging.Logger:
  43      config.LOGS.mkdir(parents=True, exist_ok=True)
  44      logging.basicConfig(
  45          level=logging.INFO,
  46          format="%(asctime)s | %(levelname)-7s | %(message)s",
  47          datefmt="%H:%M:%S",
  48          handlers=[
  49              logging.StreamHandler(sys.stdout),
  50              logging.FileHandler(config.LOGS / f"{periodo}.log", encoding="utf-8"),
  51          ],
  52      )
  53      return logging.getLogger("pipeline")
```

- **43**: crea `logs/` si no existe (`exist_ok=True` = si ya está, no es error).
- **46-47**: el formato de cada línea: hora, nivel, mensaje.
- **49-50**: **dos destinos a la vez**. `StreamHandler(sys.stdout)` lo saca por pantalla,
  para verlo en vivo; `FileHandler` lo escribe en `logs/202007.log`, para después. Por eso
  el log queda guardado sin que nadie haga nada.

## 1.3 El arranque (56-67)

```python
  56  def main() -> int:
  57      parser = argparse.ArgumentParser(description="Procesa un mes del pipeline de churn.")
  58      parser.add_argument("periodo", type=int, help="Mes a procesar, formato yyyymm (ej: 202007)")
  59      args = parser.parse_args()
  60  
  61      log = configurar_log(args.periodo)
  62      ctx = config.Contexto(periodo=args.periodo)
  63      t0 = time.time()
  64      log.info("=== Inicio %s ===", args.periodo)
  65      # Si la ingesta escribe el parquet y despues una validacion corta, ese parquet
  66      # tiene que irse: si no, al reintentar paso01 dice "ya fue procesado".
  67      habia_historia = ctx.archivo_historia.exists()
```

- **57-59**: lee el mes de la línea de comandos. `type=int` ya rechaza
  `uv run run.py julio` con un mensaje de `argparse`.
- **62**: **crea el `Contexto`**, el objeto que se va pasando de paso en paso. Es lo único
  que los siete pasos comparten entre sí.
- **67**: `habia_historia` se guarda **antes** de empezar, y es más astuto de lo que
  parece. Sirve para la línea 75: si una validación corta, hay que borrar el parquet que
  **esta** corrida escribió, pero sólo si no estaba antes. Sin esta variable no se puede
  distinguir "lo escribí yo ahora" de "ya estaba de una corrida vieja", y borrarlo en el
  segundo caso destruiría un mes ya procesado.

## 1.4 El bucle (69-73)

```python
  69      for nombre, paso in PASOS:
  70          t = time.time()
  71          try:
  72              paso(ctx)
  73          except config.ErrorBloqueante as e:
```

- **69**: recorre la lista de pasos.
- **70**: arranca el cronómetro **de ese paso**.
- **72**: `paso(ctx)` **ejecuta el paso**. Es la única línea del archivo que hace trabajo
  de verdad; todo el resto es andamio alrededor.
- **73**: atrapa **sólo** `ErrorBloqueante`, que es nuestra excepción, la que un paso lanza
  a propósito cuando el dato está mal.

## 1.5 Las dos clases de error (73-95)

```python
  73          except config.ErrorBloqueante as e:
  74              log.error("BLOQUEANTE en %s: %s", nombre, e)
  75              if not habia_historia and ctx.archivo_historia.exists():
  76                  ctx.archivo_historia.unlink()
  77                  log.error("Se saco %s de la historia: el mes no quedo procesado.",
  78                            ctx.archivo_historia.name)
  79              log.error("Corrida cortada. El input queda en input/ para corregir y reintentar.")
  80              return 1
  81          except Exception:                                   # noqa: BLE001
  82              # Un error que no previmos. No lo tapamos, pero tampoco dejamos a la
  83              # persona de guardia con un traceback pelado y nada que hacer.
  84              log.error("ERROR NO PREVISTO en %s. Traza completa:", nombre, exc_info=True)
  85              log.error("Esto no es una validacion que fallo: es un bug nuestro o un dato que nunca vimos.")
  86              log.error("El csv NO se movio a backup/, sigue en input/.")
  87              log.error("Para reintentar hay que deshacer lo que este paso dejo a medias:")
  88              log.error("    uv run tools/reiniciar.py %s        # dice que borraria", args.periodo)
  89              log.error("    uv run tools/reiniciar.py %s --si   # lo borra", args.periodo)
  90              log.error("y despues 'uv run run.py %s' otra vez.", args.periodo)
  91              log.error("Si no hay tiempo de arreglarlo: el mes anterior ya tiene su")
  92              log.error("churn_<mes>.csv en output/, y el reporte explica con que estrategia salio.")
  93              return 2
  94          ctx.tiempos[nombre] = time.time() - t
  95          log.info("%-16s OK en %5.1f s", nombre, ctx.tiempos[nombre])
```

Acá está la diferencia entre un error **previsto** y uno **no previsto**, que es una de
las cosas que más conviene saber explicar:

- **73-80 → código 1.** Una validación nuestra cortó. El mensaje de la excepción ya dice
  qué dato está mal, así que la línea 74 lo escribe tal cual.
- **75-78**: si esta corrida escribió el parquet, **se lo saca de la historia**
  (`unlink()` = borrar el archivo). Si no, al reintentar el paso 01 contestaría "ya fue
  procesado" mientras el mensaje dice "corregí y reintentá".
- **81-93 → código 2.** Cualquier **otra** excepción: un bug nuestro o un dato que nunca
  vimos. `exc_info=True` (84) mete la traza completa en el log.
- **87-92**: y además le dice a quien está de guardia **qué hacer**: que el csv sigue en
  `input/`, qué comando deshace lo que quedó a medias, y qué hacer si no hay tiempo de
  arreglarlo. Antes, cualquier excepción salía como un traceback pelado: correcto, e
  inútil para alguien con quince minutos de reloj.
- **94-95**: si el paso salió bien, se guarda cuánto tardó en `ctx.tiempos` y se loguea.
  De ahí sale la tabla de tiempos por paso del reporte.

## 1.6 El cierre (97-111)

```python
  97      # Todo OK: el input original va a backup/ (cada archivo se procesa una sola vez)
  98      config.BACKUP.mkdir(parents=True, exist_ok=True)
  99      shutil.move(str(ctx.archivo_input), str(config.BACKUP / ctx.archivo_input.name))
 100  
 101      total = time.time() - t0
 102      estado = "dentro" if total <= config.PRESUPUESTO_SEG else "FUERA"
 103      log.info("=== Fin %s: %.1f s (%s del límite de %d s) ===",
 104               args.periodo, total, estado, config.PRESUPUESTO_SEG)
 105      for a in ctx.alertas:
 106          log.warning("Alerta: %s", a)
 107      return 0
 108  
 109  
 110  if __name__ == "__main__":
 111      sys.exit(main())
```

- **99**: **sólo si llegó hasta acá** —los siete pasos OK— el csv se mueve a `backup/`.
  Así se implementa la regla de la consigna de que cada archivo se procesa una sola vez:
  si falló, el csv sigue en `input/` y se puede reintentar sin tocar nada.
- **101-104**: el tiempo total y si entró en los 900 segundos del límite.
- **105-106**: **todas las alertas se repiten juntas al final**. Durante la corrida salen
  mezcladas con el resto del log; acá quedan en bloque, que es lo que uno mira.
- **107**: `return 0`. Los tres códigos de salida son 0 (bien), 1 (validación), 2 (no
  previsto).
- **110-111**: `sys.exit(main())` devuelve ese código al shell, que es lo que permite
  encadenar `uv run run.py 202007 && uv run run.py 202008`.

---

# 2. `src/config.py` — todos los números en un solo lugar

No hace nada: define. Pero es el archivo que más conviene tener a mano, porque **cada
número del pipeline está acá y en ningún otro lado**. Si te preguntan de dónde sale un
umbral, la respuesta siempre es una línea de este archivo.

## 2.1 Las rutas (5-15)

```python
   5  RAIZ = Path(__file__).resolve().parent.parent
   6  
   7  INPUT = RAIZ / "input"
   8  BACKUP = RAIZ / "backup"
   9  OUTPUT = RAIZ / "output"
  10  DASHBOARDS = RAIZ / "dashboards"
  11  DB = RAIZ / "db" / "pipeline.duckdb"
  12  HISTORIA = RAIZ / "datos" / "historia"
  13  EXTERNOS = RAIZ / "datos" / "externos"
  14  MODELOS = RAIZ / "modelos"
  15  LOGS = RAIZ / "logs"
```

- **5**: `RAIZ` se calcula **desde el propio archivo** (`__file__`), subiendo dos
  carpetas. Por eso el proyecto funciona igual en tu Mac, en la VM de Alejandro y en
  cualquier otra: no hay ninguna ruta absoluta escrita a mano en ningún lado.
- **7-15**: todas las carpetas salen de `RAIZ`. `INPUT` es donde se copia el csv,
  `BACKUP` donde va después de procesarse, `HISTORIA` donde viven los parquet.

## 2.2 La plata y el umbral (17-28)

```python
  17  PRESUPUESTO_SEG = 15 * 60          # límite de la consigna
  18  PRIMER_PERIODO = 201901            # primer mes de la historia
  19  ULTIMO_CON_TARGET_TRAIN = 201910   # último mes con target usado para definir estrategias
  20  
  21  # Ganancia de ESTA competencia (la 02). Antes estaban las de la 01 (780.000 / 20.000),
  22  # que daban toda la plata un 37,5% baja.
  23  GANANCIA_ACIERTO = 1_072_500
  24  COSTO_ESTIMULO = 27_500
  25  
  26  # Punto de equilibrio: estimular paga mientras P(BAJA+2) supere este valor.
  27  # Sale de la consigna, no de ajustar nada contra los datos. Ver docs/hallazgos.md §4.
  28  UMBRAL = COSTO_ESTIMULO / (GANANCIA_ACIERTO + COSTO_ESTIMULO)   # 0,025
```

Estas doce líneas son el negocio entero:

- **17**: `PRESUPUESTO_SEG = 15 * 60` → los 900 segundos del límite. Está escrito
  `15 * 60` y no `900` a propósito: se lee "quince minutos".
- **19**: `ULTIMO_CON_TARGET_TRAIN = 201910` → el último mes con etiqueta legítima. Está
  acá para que nadie tenga que acordarse de por qué 201911 no se puede usar.
- **23-24**: el premio y el costo.
- **28**: **el umbral del 2,5%**, y fijate que es una **cuenta**, no un número escrito.
  `27.500 / (1.072.500 + 27.500) = 0,025`. Si la cátedra cambiara los montos, el umbral
  se recalcula solo y no hay que buscar un 0.025 perdido en el código.

## 2.3 El modelado (31-42)

```python
  31  # El ensamble promedia estas. 10 y no 5: con 5 la ganancia depende de cuáles toquen
  32  # (±7 M entre grupos), con 10 eso cae a ±2 M; 20 o 30 no suman (hallazgos §17).
  33  SEMILLAS = (800011, 800029, 800053, 800077, 800101,
  34              800113, 800131, 800159, 800173, 800189)
  35  RETENCION = 0.2            # fracción de negativos que sobrevive al undersampling
  36  RONDAS = 500               # medido: el pico de la curva de ganancia (hallazgos §17)
  37  VENTANA_TRAIN = (5, 4, 3)  # meses hacia atrás: [M-5, M-4, M-3], los últimos etiquetados
  38  MESES_HISTORIA_FE = 9      # historia que necesita el FE para lags y ventanas de 3
  39  
  40  PARAMS_LGB = dict(objective="binary", learning_rate=0.027, num_leaves=31,
  41                    min_data_in_leaf=200, feature_fraction=0.5, max_bin=255,
  42                    verbosity=-1, num_threads=8)
```

- **33-34**: las **10 semillas** del ensamble. Son números fijos y escritos: así una
  corrida de hoy da exactamente lo mismo que una de ayer.
- **35**: `RETENCION = 0.2` → sobrevive el 20% de los negativos al undersampling. Este
  mismo número se usa después para **desinflar** las probabilidades, en
  `paso05.desinflar`. Que sea una sola constante es lo que garantiza que las dos cosas
  no se desincronicen.
- **36**: `RONDAS = 500` → cuántos árboles. Es el pico de la curva de ganancia medida.
- **37**: `VENTANA_TRAIN = (5, 4, 3)` → los meses hacia atrás con los que se entrena.
  No dice `[M-5, M-4, M-3]`, dice `(5, 4, 3)`: son los **k** que después se le pasan a
  `menos(periodo, k)` en la línea 113.
- **38**: `MESES_HISTORIA_FE = 9` → cuántos meses lee el FE.
- **40-42**: los hiperparámetros de LightGBM. `num_threads=8` son los 8 núcleos de la VM:
  es el único parámetro que depende de la máquina y no del problema.

## 2.4 La regla campeón-retador (48-70)

```python
  48  CAMPEON_POR_DEFECTO = "E1_reentrena"
  49  MESES_PARA_CAMBIAR_CAMPEON = 2    # meses cerrados antes de dejar que los datos manden
  50  MARGEN_CAMPEON = 0.05             # el retador no destrona empatando: tiene que ganar por 5%
  51  VETO_TASA_ABSOLUTA = 0.12         # mandar a más del 12% de la cartera es señal de alarma
  52  VETO_FACTOR = 2.0                 # o el doble de lo que esa misma estrategia venía mandando
  53                                    # (vale para los dos síntomas: cuántos manda y con qué
  54                                    #  probabilidad media lo dice)
  55  
  56  # Se mira la tasa de envío Y la probabilidad media, porque hay una falla que la
  57  # tasa no puede ver: E2_estatico manda un top-k congelado, así que su tasa es la
  58  # misma todos los meses pase lo que pase, y su descalibración sólo aparece en la
  59  # probabilidad (hallazgos.md §14.4).
  60  VETO_PROB_ABSOLUTA = UMBRAL       # si la probabilidad MEDIA de la cartera pasa el punto de
  61                                    # equilibrio, el modelo está diciendo que conviene estimular
  62                                    # al cliente promedio. Eso no es un mes raro, es un modelo roto
  63  AVISO_PROB_BAJA = 0.5             # cae a menos de la mitad de su historia: AVISA, no veta.
  64                                    # La asimetría es a propósito: mandar de más cuesta plata
  65                                    # (27.500 por estímulo errado), mandar de menos sólo deja
  66                                    # plata sobre la mesa. Y en 202002 la tasa base de verdad
  67                                    # se cayó un 60% (§14.3): un modelo bien calibrado TIENE
  68                                    # que bajar su probabilidad ahí, y vetarlo sería castigarlo
  69                                    # por tener razón. Sin las etiquetas no se distinguen los
  70                                    # dos casos, y las etiquetas llegan dos meses después
```

Seis números, y cada uno con su comentario explicando por qué es ese y no otro. Esto es
lo que lee `elegir_campeon` en el paso 05:

- **48**: `CAMPEON_POR_DEFECTO` → quién manda cuando no hay historia, y quién vuelve si
  la campeona queda vetada.
- **49**: `MESES_PARA_CAMBIAR_CAMPEON = 2` → cuántos meses cerrados hacen falta antes de
  dejar que la ganancia decida.
- **50**: `MARGEN_CAMPEON = 0.05` → el retador tiene que ganar por 5%. **Empatar no
  destrona.**
- **51**: `VETO_TASA_ABSOLUTA = 0.12` → mandar a más del 12% de la cartera es alarma.
- **52**: `VETO_FACTOR = 2.0` → o el doble de lo que esa misma estrategia venía mandando.
  Se usa para **los dos síntomas**: cuántos manda y con qué probabilidad lo dice.
- **60**: `VETO_PROB_ABSOLUTA = UMBRAL` → y acá está la línea más linda del archivo. El
  límite no es un número inventado: **es el mismo umbral**. Si la probabilidad media de
  la cartera pasa el punto de equilibrio, el modelo está diciendo que conviene estimular
  al cliente promedio, y eso no es un mes raro, es un modelo roto.
- **63**: `AVISO_PROB_BAJA = 0.5` → si la probabilidad **cae** a menos de la mitad,
  **avisa y no veta**. El comentario de las líneas 64-70 explica la asimetría: mandar de
  más cuesta plata, mandar de menos sólo deja plata sobre la mesa; y en 202002 la tasa de
  baja cayó 60% de verdad, así que un modelo bien calibrado **tiene** que bajar ahí y
  vetarlo sería castigarlo por tener razón.

## 2.5 Las dos clases (73-93)

```python
  73  class ErrorBloqueante(Exception):
  74      """Error que impide seguir: el pipeline se corta y avisa."""
  75  
  76  
  77  @dataclass
  78  class Contexto:
  79      """Lo que cada paso le pasa al siguiente durante una corrida."""
  80      periodo: int
  81      alertas: list = field(default_factory=list)
  82      tiempos: dict = field(default_factory=dict)
  83      feats: object = None        # features de la ventana, las pasa paso03 a paso04 y paso05
  84      campeon: str = None         # estrategia que mandó la recomendación de este mes
  85      resumen: dict = field(default_factory=dict)   # números del mes para el reporte
  86  
  87      @property
  88      def archivo_input(self) -> Path:
  89          return INPUT / f"{self.periodo}.csv"
  90  
  91      @property
  92      def archivo_historia(self) -> Path:
  93          return HISTORIA / f"{self.periodo}.parquet"
```

- **73-74**: `ErrorBloqueante` es una excepción propia, y existe sólo para que `run.py`
  pueda distinguirla de cualquier otra con el `except` de la línea 73 de `run.py`. Dos
  líneas de código que compran los dos códigos de salida distintos.
- **77-85**: el **`Contexto`**, con `@dataclass` para no escribir el `__init__` a mano.
  Es lo que viaja de paso en paso:
  - `periodo` — el mes que se procesa.
  - `alertas` — la lista donde cada paso va agregando lo que encontró. `field(default_factory=list)`
    y no `= []` porque una lista como valor por defecto en Python se **comparte entre
    instancias**; es un error clásico y `dataclass` directamente no te deja cometerlo.
  - `tiempos` — cuánto tardó cada paso, lo llena `run.py`.
  - `feats` — **las features**. Las construye el paso 03 y las usan el 04 y el 05. Por eso
    el FE se calcula **una sola vez** por corrida y no tres.
  - `campeon`, `resumen` — lo que el paso 07 necesita para el reporte.
- **87-93**: dos `@property`, que son atajos que se calculan al vuelo: `ctx.archivo_input`
  devuelve `input/202007.csv` y `ctx.archivo_historia` devuelve
  `datos/historia/202007.parquet`. Se escriben como si fueran atributos, sin paréntesis.

## 2.6 La aritmética de meses (96-113)

```python
  96  def mes_anterior(periodo: int) -> int:
  97      anio, mes = divmod(periodo, 100)
  98      return (anio - 1) * 100 + 12 if mes == 1 else periodo - 1
  99  
 100  
 101  def menos(periodo: int, k: int) -> int:
 102      """El mes que está k meses antes de `periodo`."""
 103      i = (periodo // 100) * 12 + (periodo % 100) - 1 - k
 104      return (i // 12) * 100 + (i % 12) + 1
 105  
 106  
 107  def meses_entrenamiento(periodo: int) -> list:
 108      """Los 3 últimos meses ETIQUETADOS parado en `periodo`.
 109  
 110      La clase de un mes se conoce dos meses después, así que el más nuevo
 111      utilizable es M-3 (su clase se cierra en M-1).
 112      """
 113      return sorted(menos(periodo, k) for k in VENTANA_TRAIN)
```

Tres funciones chicas que resuelven un problema real: **restarle meses a un `yyyymm` no
es restarle un número**, porque 202001 − 1 tiene que dar 201912 y no 202000.

- **96-98**: `mes_anterior` → el caso simple, con el `if mes == 1` para el salto de año.
- **101-104**: `menos(periodo, k)` → la versión general. El truco es pasar a un
  **contador corrido de meses**: `(año × 12) + mes − 1` convierte cualquier `yyyymm` en
  un entero donde restar sí funciona, y la línea 104 lo convierte de vuelta. Es la función
  más usada de todo el proyecto.
- **107-113**: `meses_entrenamiento(periodo)` → aplica `menos` a los tres `k` de
  `VENTANA_TRAIN` y los ordena. Parado en 202007 devuelve `[202002, 202003, 202004]`.
  El docstring de 108-112 dice por qué el más nuevo es M−3 y no M−1.

---
