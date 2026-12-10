# Estrategias probadas

Todo lo que se midió para decidir cómo trabaja el pipeline, con el resultado y si
quedó adentro. Cada fila se midió con **ganancia en pesos** sobre el walk-forward de
2019 (201906–201910, entrenando con `[M-5, M-4, M-3]`), salvo que diga otra cosa.
El detalle de cada número está en [hallazgos.md](hallazgos.md) y el porqué de cada
decisión en [DECISIONES.md](DECISIONES.md).

| Estrategia | Qué se comparó | Resultado | ¿Adoptada? | Detalle |
|---|---|---|---|---|
| Reentrenar cada mes | Modelo reentrenado contra uno congelado | +2,3% en 2019; sin acantilado, sirve como seguro ante un cambio de régimen | **Sí**: E1 reentrena, E2 queda congelado como retador | §12.1, decisión 9 |
| Corte deducido | P(BAJA+2) > 2,5% contra un top-k tuneado en el mes anterior | Gana en los dos esquemas (+0,1% y +1,7%); el k óptimo se mueve mucho de mes a mes | **Sí** (E1) | §12.2, decisión 10 |
| Calibración extra | Isotónica fija y mensual contra el desinflado analítico solo | +0,1% (ruido) y −1,4% | No | §12.3, decisión 13 |
| Hiperparámetros con Optuna | 100 trials con métrica de ganancia contra los valores actuales | +2,2% en los meses buscados, −0,8% en los nunca vistos | No: se quedan los actuales | §13, decisiones 15 y 18 |
| Recortar variables | Escalera de 40 a 600 variables y canaritos contra las ~1.280 | Ningún recorte queda a menos de 1%; recortar a 28 cuesta 4,9% | No | §11, decisión 16 |
| Más semillas | Grupos disjuntos de 5, 10, 15, 20 y 30 | 10 baja el desvío de 7,2 M a 2,1 M y suma 7,6 M; más de 10 no suma | **Sí: 10** | §17.1, decisión 31 |
| Cantidad de árboles | Curva de 100 a 1.000 | Pico de ganancia en 500 (el AUC tiene su pico en 200) | **Sí: 500** | §17.2, decisión 32 |
| BAJA+1 como positivo | Pesos 0,2 y 0,5, con corte propio y ordenando con la cantidad del modelo base | Corte propio pierde (hasta −28 M); ordenando gana 0,7% | No para el jueves; próxima prueba sobre 2020 | §17.3, decisión 33 |
| Entrenar con el mes más nuevo | [M-4, M-3, M-2] contra [M-5, M-4, M-3], con protección contra archivos incompletos | −25 M en 2019 y −14 M en 2020; en 2020 copia el mes raro de 202002 | No | §18, decisión 34 |
| Corregir la probabilidad por la tasa de baja | Mover las probabilidades por la tasa del último mes conocido | −11 M en 2019 y −38 M en 2020: sobrerreacciona a un mes | No | §18 |
| Promediar E1 y E2 | `(P_E1 + P_E2) / 2` al 2,5%, sólo medible en 2020 | +12 M sobre E1 en 4 meses; mandando lo mismo que E1, +9,9 M (+1,7%), debajo del margen de 5%. En 202006 hereda la descalibración de E2 y queda vetado | No | §18, §19, decisión 35 |
| E2 con todos los meses de 2019 | 201903–201909 contra 201907–201909, mismo k elegido en 201910 | +4,2 M (+0,7%) en 4 meses de 2020, dentro del ruido; en 202006 se descalibra igual y queda vetado | No | §20, decisión 36 |
| Arrancar el pipeline en 201911 | Procesar 201911–201912 (que nadie vio) antes de 2020, para que la regla de campeón tenga dos meses cerrados más | E1 y E2 empatan en esos meses; 2020 idéntico; E2 deja de coronarse en 202005 y 202007 | No: se mantiene el arranque en 202001 | §21, decisión 37 |

## Lo que no se probó

- **Ventanas de entrenamiento más largas para E1.** Para E2 se probó (ver tabla).
  Si se adoptaran, tendría que ser para las dos a la vez: hoy se diferencian solo en
  reentrenar o no, y es lo que hace interpretable compararlas.
