# Modelos

`urg-forecast` trae trece modelos. Por defecto pronostica **Ensamble**, la mediana de
AutoARIMACalendario, ArmónicoCalendario y MSTLCalendario, y mide en el mismo backtest, como
referencia, esos tres, los mismos sin calendario (AutoARIMA, Armónico y MSTL) y
SeasonalNaive. Los otros cinco están para experimentar y se activan con `-m`.
Todos son aproximaciones iniciales: ninguno está ajustado a un establecimiento en
particular.

```bash
urg-forecast modelos                                   # lista con descripción
urg-forecast pronosticar 24-105 --criterio p80         # elige el de menor pérdida P80
urg-forecast pronosticar 24-105 -m TBATS -m Ensamble   # TBATS, como referencia
urg-forecast pronosticar 24-105 -m TBATS -m MSTL       # elige entre esos dos
urg-forecast pronosticar 24-105 -m Armonico            # usa uno sin comparar
```

Los nombres no distinguen mayúsculas ni tildes. Cuando indicas un solo modelo
igual se hace el backtest, para que veas su error, pero no hay elección. Si indicas
varios sin Ensamble, se usa el de menor pérdida P80.

## Cómo se comparan

Cada modelo se ajusta en tres ventanas de backtest tan largas como el horizonte
(máximo 26 semanas), separadas por 8 semanas (`--ventanas` y `--paso` lo cambian; ver
[Ventanas del backtest](#ventanas-del-backtest)), y la tabla del resumen muestra su error
promedio. La medida principal es la **pérdida por cuantil P80**, que castiga más quedarse
corto que pasarse, que es lo que importa al planificar dotación.

El pronóstico lo hace Ensamble, reajustado con toda la historia, aunque otro modelo haya
tenido menos error en esas ventanas: elegir así rindió peor (ver
[Combinar o elegir](#combinar-o-elegir)). Con `--criterio`, en cambio, se usa el de menor
error según ese criterio (ver [Elegir el criterio](#elegir-el-criterio)). Los intervalos son
los del modelo; `--calibrar` los ensancha si en el backtest resultaron estrechos (ver
[Calibrar los intervalos](#calibrar-los-intervalos)). Si un modelo falla al ajustarse, se omite y el resumen lo
informa.

### Combinar o elegir

Hasta noviembre de 2026, el paquete elegía en cada establecimiento el modelo de menor
pérdida P80 en el backtest. Ningún modelo gana en todos lados, así que elegir parecía
razonable. Se midió si rinde, en noviembre de 2026, con datos al 1 de noviembre, en los
mismos 40 hospitales del estudio de [regresores](regresores.md)
(`experiments/combinar_vs_elegir.py`). En 11 fechas entre octubre de 2024 y mayo de 2026,
cada estrategia se aplicó con lo que se sabía en esa fecha (3 ventanas de 24 semanas) y se
evaluó en las 24 semanas siguientes, sin calibrar.

| Estrategia | Pérdida P80 frente a elegir (mediana) | Hospitales mejor / peor | WIS frente a elegir (mediana) | Hospitales mejor / peor |
|---|---|---|---|---|
| Elegir el de menor pérdida P80 (antes) | — | — | — | — |
| **Siempre Ensamble (ahora)** | **−7,4 %** | **29 / 11** | **−9,3 %** | **33 / 7** |
| Elegir, con Ensamble compitiendo | −0,6 % | 23 / 12 | −0,7 % | 29 / 6 |
| Siempre Armónico | −0,6 % | 20 / 19 | −1,2 % | 22 / 17 |
| Siempre MSTL | −0,4 % | 20 / 20 | −1,4 % | 24 / 16 |
| Siempre AutoARIMA | +2,5 % | 17 / 23 | −1,8 % | 21 / 19 |
| Siempre SeasonalNaive | +11,9 % | 14 / 26 | +21,7 % | 6 / 34 |

- **Ensamble rinde más que elegir**, de forma consistente: con una prueba de signos sobre
  los hospitales, p = 0,01 para la pérdida P80 y p < 0,01 para el WIS. La ventaja aparece
  en las dos mitades del período (−7,1 % hasta junio de 2025, −5,0 % desde julio) y frente
  a cada modelo por separado: le gana al Armónico en 29 hospitales de 40, al MSTL en 32 y
  al AutoARIMA en 34.
- **Elegir no rinde más que fijar un modelo.** Con 3 ventanas el ganador es en buena parte
  azar (ver [Ventanas del backtest](#ventanas-del-backtest)): elegir terminó usando
  SeasonalNaive en el 18 % de los casos, y es el que peor rinde después. Que Ensamble
  compita en la elección casi no cambia nada: se elige solo una de cada cuatro veces.
- **Coincide con la literatura.** Combinar pronósticos estuvo entre lo más preciso de la
  competencia M4 (Makridakis y otros, 2020), y la mediana descarta al modelo que se desvía.

**La ventaja en pérdida P80 depende de dónde caen las ventanas; la del WIS, no.** La tabla
es una de las ocho posiciones posibles de ventanas tomadas cada 8 semanas. En diciembre de
2026 se repitió en las ocho (39 hospitales, copia al 6 de diciembre, `--quitar 0` a `7`):

| Ensamble frente a | Pérdida P80 (mediana), de la peor a la mejor posición | Hospitales mejor, de 39 | WIS (mediana) | Hospitales mejor, de 39 |
|---|---|---|---|---|
| Elegir el de menor pérdida P80 | 0,0 % a −4,9 % | 19 a 28 | −6,6 % a −9,9 % | 29 a 35 |
| Siempre Armónico | −3,5 % a −9,1 % | 25 a 29 | −7,0 % a −10,9 % | 27 a 32 |
| Siempre MSTL | −3,9 % a −7,0 % | 28 a 31 | −5,0 % a −7,4 % | 31 a 34 |
| Siempre AutoARIMA | −6,6 % a −10,8 % | 31 a 34 | −7,1 % a −8,6 % | 34 a 37 |

Ensamble no pierde en ninguna posición, pero frente a elegir la ventaja en pérdida P80 es
menor que el −7,4 % de la tabla de arriba, y con las ventanas del 6 de diciembre no
aparece (0,0 %, mejor en 19 hospitales y peor en 20). En WIS, y frente a cada modelo fijo,
gana en las ocho.

**En las series por causa o edad se mantiene.** La misma medición con las atenciones
respiratorias (39 hospitales) y las de menores de 15 años (36), en cuatro posiciones
(`--serie`, `--quitar 0`, `2`, `4` y `6`):

| Serie | Ensamble frente a elegir, pérdida P80 | WIS | Ensamble frente al Armónico, pérdida P80 | WIS |
|---|---|---|---|---|
| Menores de 15 años | −3,6 % a −7,4 % | −9,7 % a −11,4 % | −2,1 % a −8,1 % | −3,8 % a −7,6 % |
| Atenciones respiratorias | 0,0 % a −4,1 % | −6,1 % a −11,3 % | +0,5 % a +3,8 % | +0,1 % a +1,8 % |

En menores de 15 años Ensamble le gana a elegir y a cada modelo, como con el total. En las
atenciones respiratorias Ensamble y el Armónico rinden casi igual (el Armónico es mejor en
20 a 24 hospitales de 39), y los dos superan con claridad a AutoARIMA y a MSTL. No hay una
serie en que convenga otro modelo por defecto.

Por eso Ensamble pronostica por defecto. Elegir sigue disponible con `--criterio` (o
`select_by` en `run_forecast`), por ejemplo si tu criterio es otro que la pérdida P80.

Todo lo anterior se midió con el Ensamble de entonces, la mediana de AutoARIMA, el
Armónico y MSTL sin calendario.

**Con el calendario en sus tres miembros, la ventaja sobre elegir es mayor.** Desde
diciembre de 2026 Ensamble es la mediana de `AutoARIMACalendario`, `ArmónicoCalendario` y
`MSTLCalendario` (ver [Regresores](regresores.md#el-calendario-en-autoarima-y-mstl)). La
medición se repitió con él (`--calendario`, copia al 6 de diciembre, las ocho posiciones
para el total y cuatro para las series). Elegir puede quedarse con cualquiera de los siete
modelos que se miden por defecto, también con los tres que llevan calendario.

| Serie | Ensamble frente a elegir, pérdida P80 | Hospitales mejor | WIS | Hospitales mejor | Frente al Ensamble sin calendario, pérdida P80 | Frente a `ArmónicoCalendario` solo, pérdida P80 |
|---|---|---|---|---|---|---|
| Total (39 hospitales) | −3,3 % a −9,5 % | 23 a 30 | −8,6 % a −14,1 % | 34 | −3,3 % a −5,7 % | −1,4 % a −4,3 % |
| Menores de 15 años (36) | −0,7 % a −9,9 % | 19 a 29 | −5,3 % a −8,9 % | 28 a 32 | −5,0 % a −7,8 % | +5,0 % a −1,1 % |
| Atenciones respiratorias (39) | +0,5 % a −3,7 % | 16 a 24 | −6,7 % a −10,5 % | 29 a 33 | −0,1 % a −1,1 % | +4,8 % a +3,0 % |

- **En el total, Ensamble gana en las ocho posiciones**, a elegir y a cada uno de los
  siete modelos. El mejor por separado es `ArmónicoCalendario`, y Ensamble lo supera en
  22 a 27 hospitales de 39. Frente al Ensamble de la 0.7.0, con el calendario solo en el
  armónico, la pérdida P80 baja entre un 1,1 % y un 3,6 %.
- **Elegir mejoró, porque ahora tiene mejores modelos entre los que elegir, y aun así
  rinde menos.** Se queda con `ArmónicoCalendario` en un tercio de los casos y con
  SeasonalNaive en el 13 a 15 %. Lo real queda bajo su P80 el 80 a 81 % de las semanas;
  bajo el de Ensamble, el 83 a 85 %.
- **En menores de 15 años y en las atenciones respiratorias, `ArmónicoCalendario` solo
  rinde tanto o más que Ensamble en pérdida P80**, pero con bandas más estrechas de lo que
  prometen: lo real queda bajo su P80 el 75 a 76 % de las semanas en menores de 15 años
  (Ensamble, 81 a 82 %) y el 80 a 81 % en las respiratorias (Ensamble, 84 a 85 %). En WIS,
  que mide toda la distribución, van a la par (entre +2,2 % y −3,0 %). Ensamble sigue
  ganando a elegir en WIS en las dos series y en todas las posiciones.

**En las demás series Ensamble también rinde igual o más que elegir.** La misma medición
en las otras cinco series de la copia semanal, en cuatro posiciones, con los hospitales
que tienen al menos 10 atenciones semanales en cada una:

| Serie | Hospitales | Ensamble frente a elegir, pérdida P80 | Hospitales mejor | WIS | Hospitales mejor | Frente al Ensamble de la 0.7.0, pérdida P80 | Hospitales mejor |
|---|---|---|---|---|---|---|---|
| Traumatismos y envenenamientos | 37 | −8,4 % a −10,3 % | 31 a 36 | −8,9 % a −11,9 % | 33 a 35 | −0,4 % a −2,3 % | 20 a 26 |
| 65 años y más | 36 | −5,6 % a −7,6 % | 29 a 33 | −6,2 % a −8,6 % | 29 a 32 | +0,9 % a +0,2 % | 10 a 16 |
| Respiratorias en menores de 15 años | 36 | −2,9 % a −6,1 % | 21 a 25 | −7,7 % a −11,9 % | 28 a 32 | +1,0 % a −1,2 % | 14 a 20 |
| Circulatorias | 36 | 0,0 % a −2,9 % | 18 a 24 | −1,0 % a −3,8 % | 20 a 25 | +0,6 % a −0,2 % | 13 a 20 |
| Accidentes del tránsito | 16 | −0,4 % a −1,8 % | 9 a 10 | 0,0 % a −3,0 % | 8 a 9 | +0,1 % a −0,3 % | 7 a 10 |

- **Frente a elegir, Ensamble no pierde en ninguna serie.** La ventaja es grande en
  traumatismos y en 65 años y más, y chica en circulatorias y en accidentes del tránsito,
  que además solo 16 hospitales tienen en número suficiente.
- **El calendario en los tres miembros ayuda donde pesan las vacaciones escolares**: el
  total, los menores de 15 años y los traumatismos. En las demás series no cambia nada, y
  en 65 años y más Ensamble queda apenas peor que el de la 0.7.0 (entre +0,2 % y +0,9 % de
  pérdida P80, peor en 20 a 26 hospitales de 36).

Por eso Ensamble sigue pronosticando por defecto en todas las series. Si lo que importa
es solo el P80 de una serie de menores de 15 años o respiratoria, `-m ArmonicoCalendario`
es una alternativa razonable, sabiendo que su P80 se queda corto más seguido.

### Calibrar los intervalos

Hasta noviembre de 2026, los intervalos también se ensanchaban por defecto según el error
del backtest: un factor por cuantil, que nunca los angosta. En la misma medición, calibrar
empeoró la pérdida P80 del modelo elegido en 30 de 38 hospitales (mediana +4,7 %) y la de
Ensamble en 30 de 33 (+6,1 %), y el WIS de Ensamble en 37 de 39. Sin calibrar, lo real ya
quedaba bajo el P80 el 80 % de las semanas con el modelo elegido y el 84 % con Ensamble;
calibrar lo llevaba a 83 y 86 %, más margen del que el P80 promete.

Calibrar solo ayudó en las ventanas en que el modelo se quedó muy corto (lo real sobre el
P80 en más de la mitad de las semanas, típicamente porque la demanda cambió de nivel): ahí
bajó la pérdida un 9 %. Pero eso no se sabe de antemano, y que el backtest haya salido
corto no lo anticipa (ver
[más abajo](#un-backtest-corto-no-anticipa-el-pronóstico-siguiente)). Por eso quedó
desactivado por defecto: `--calibrar` (o `calibrate=True`) lo activa. Hasta diciembre de
2026 el resumen lo sugería cuando el P80 quedaba bajo lo real en mucho más de 1 de cada 5
semanas del backtest; ya no lo hace.

**Una calibración que también angoste tampoco rinde, si se estima por establecimiento.**
En diciembre de 2026 se probaron otras formas de usar los mismos errores, sobre los
pronósticos del Ensamble actual (`experiments/calibracion.py`): 39 hospitales en cuatro
posiciones de las ventanas y 56 SAPU y SUR en dos. Los factores salen siempre de ventanas
que terminaron antes de la que se evalúa. Cada celda compara con no calibrar.

| Calibración | Hospitales: pérdida P80 | Mejor / peor | Cobertura P80 | SAPU y SUR: pérdida P80 | Mejor / peor | Cobertura P80 |
|---|---|---|---|---|---|---|
| Ninguna (por defecto) | — | — | 82,3 % | — | — | 81,6 % |
| Solo ensanchar, 3 ventanas (`--calibrar`) | +0,7 % | 6 / 26 | 85,0 % | +0,2 % | 9 / 33 | 84,5 % |
| Ensanchar o angostar, 3 ventanas | +6,1 % | 12 / 27 | 73,8 % | +5,0 % | 18 / 38 | 72,3 % |
| Lo mismo, con el factor a medio camino de 1 | −1,3 % | 21 / 18 | 78,5 % | −1,1 % | 34 / 22 | 77,8 % |
| Ensanchar o angostar, 6 ventanas | +0,5 % | 18 / 21 | 77,2 % | +3,2 % | 23 / 33 | 74,8 % |
| 6 ventanas, un factor por tramo del horizonte | +0,3 % | 18 / 21 | 77,0 % | +2,9 % | 23 / 33 | 74,2 % |
| Mover el cuantil entero, 3 ventanas | +9,5 % | 11 / 28 | 72,5 % | +6,2 % | 15 / 41 | 71,9 % |
| Un factor común a todos los establecimientos | −2,0 % | 30 / 9 | 80,3 % | −3,1 % | 34 / 22 | 78,3 % |
| Con las semanas ya observadas de las ventanas sin terminar, 6 ventanas | +4,0 % | 15 / 24 | 76,2 % | +2,5 % | 25 / 31 | 74,1 % |
| Lo mismo, con el factor a medio camino de 1 | −1,1 % | 23 / 16 | 79,9 % | −1,3 % | 35 / 21 | 78,7 % |
| Corregir el nivel con el error de las últimas 16 semanas | +15,7 % | 9 / 30 | 79,0 % | +8,2 % | 14 / 42 | 79,0 % |
| Lo mismo, a medio camino | +2,5 % | 14 / 25 | 81,7 % | +1,3 % | 23 / 33 | 81,5 % |

- **Con 3 a 6 ventanas de un establecimiento, el factor es sobre todo ruido.** Dejar que
  angoste las bandas las deja cortas (lo real bajo el P80 en el 72 a 77 % de las semanas)
  y empeora la pérdida. Mover el cuantil entero, que además corrige un pronóstico que
  viene bajo o alto, es lo que peor rinde. Aplicar solo la mitad del factor queda igual
  que no calibrar (−1,3 % y −1,1 %, sin diferencia clara).
- **Usar errores más recientes tampoco ayuda.** Las calibraciones de arriba esperan a que
  una ventana termine, así que su error más nuevo es el de un pronóstico hecho hace medio
  año. Una ventana de 24 semanas que partió hace 8 ya tiene 8 semanas para comparar. Con
  ellas, el factor de las bandas sigue siendo ruido, y corregir el nivel del pronóstico
  con el error de las últimas 16 semanas es lo que peor rinde de todo lo probado (+15,7 %
  en hospitales, +8,2 % en SAPU y SUR): el modelo ya se reajustó con esas semanas, y lo
  que le faltó al pronóstico anterior no le falta al nuevo.
- **Solo ayuda un factor común**, sacado de las ventanas de todos los establecimientos del
  grupo: las bandas de Ensamble son algo anchas (el factor del P80 es 0,90 en los
  hospitales, y 1,03 el del P95). La pérdida P80 baja un 2,0 % en los hospitales, mejor en
  30 de 39. En SAPU y SUR no es claro: −3,1 % en la mediana, pero −0,5 % sumando todos, y
  la cobertura baja a 78 %.
- **No se implementó.** `run_forecast` ve un establecimiento a la vez, y un factor común
  tendría que calcularse con muchos y repartirse con el paquete o con la copia semanal de
  datos. Para una ganancia de un 2 % no lo vale por ahora; queda en la
  [hoja de ruta](roadmap.md).

#### Un backtest corto no anticipa el pronóstico siguiente

**En la red completa, los intervalos de Ensamble cumplen.** En los 604 establecimientos de
la demo (tres ventanas de 26 semanas en cada uno, datos al 7 de diciembre de 2026) lo real
quedó bajo el P80 en el 80,4 % de las semanas. En la medición de arriba, sin calibrar, y
en una muestra aparte de 145 establecimientos de toda la red (hospitales, SAPU, SUR y
SAR tomados al azar):

| Lo real quedó bajo el | Hospitales | SAPU y SUR | Muestra de la red |
|---|---|---|---|
| P20 | 16,8 % | 16,5 % | 16,5 % |
| P50 | 50,1 % | 49,5 % | 49,7 % |
| P80 | 81,8 % | 82,2 % | 82,9 % |
| P95 | 94,4 % | 95,0 % | 95,4 % |
| P80, semanas 1 a 4 del pronóstico | 80,4 % | 81,2 % | 81,2 % |
| P80, semanas 5 a 13 | 80,8 % | 81,0 % | 81,9 % |
| P80, semanas 14 a 24 | 83,0 % | 83,6 % | 84,4 % |

**En un establecimiento y con tres ventanas, el resultado se mueve mucho.** El error de
una ventana es sobre todo de nivel: la demanda quedó más alta o más baja que lo
pronosticado, y eso afecta a todas sus semanas a la vez (del error semanal, el 24 % de la
varianza en hospitales, el 51 % en SAPU y SUR y el 44 % en la muestra de la red es
común a la ventana). Si las semanas
fueran independientes, casi ninguna ventana tendría menos de la mitad de sus semanas bajo
el P80. Pasa en el 9 % de las ventanas de hospitales y en el 6 % de las de SAPU y SUR, y
en el 27 % y el 20 % todas las semanas quedan bajo el P80. Con tres ventanas, el backtest
muestra menos de 65 % en el 15 % de los casos en hospitales, en el 12 % en SAPU y SUR
y en el 11 % en la muestra de la red; en la demo, en 72 de los 604 establecimientos.

**Y ese resultado no dice qué va a pasar con el pronóstico siguiente.** Para cada
pronóstico de la medición se miraron las tres ventanas que habían terminado en esa fecha,
como las vería `run_forecast`:

| | Hospitales | SAPU y SUR | Muestra de la red |
|---|---|---|---|
| Correlación entre las semanas bajo el P80 del backtest y las del pronóstico siguiente | +0,11 | +0,13 | +0,13 |
| Correlación entre el error de nivel de una ventana y el de la que terminó justo antes | +0,02 | +0,05 | +0,04 |
| Tras un backtest corto (menos de 65 %), semanas del pronóstico siguiente bajo el P80 | 80 % | 73 % | 78 % |
| Tras los demás | 84 % | 84 % | 85 % |
| Ensanchar tras un backtest corto: cambio de la pérdida P80 | +22,7 % | +33,6 % | +26,3 % |
| Establecimientos donde ensanchar ahí rinde más / menos | 3 / 15 | 5 / 17 | 12 / 49 |

Después de un backtest corto, el pronóstico siguiente queda casi tan bien cubierto como
cualquier otro, y ensanchar las bandas en ese caso, que era lo que el resumen sugería, es
donde más daño hace. En la muestra de la red las calibraciones se ordenan igual que
arriba: corregir el nivel con el error reciente sube la pérdida P80 un 13,2 % (peor en
116 de 145), ensanchar con las semanas recientes un 4,9 %, y solo el factor común la
baja, un 2,0 % (mejor en 85, peor en 60). Por eso ninguna calibración con los errores
del propio establecimiento rinde: no hay nada estable que aprender de ellos. Lo que falla en una
ventana corta es el nivel, y anticipar un cambio de nivel es tarea del modelo, no de la
calibración.

Desde diciembre de 2026, cuando el backtest sale corto, el resumen y la demo dicen eso en
vez de sugerir `--calibrar`, y la demo muestra junto al resultado del establecimiento el
de toda la red, que es el que dice si los intervalos cumplen. Lo reproduce
`experiments/calibracion.py`, cuyo resumen termina con este diagnóstico.

### Elegir el criterio

Si eliges el modelo con `--criterio` (o `select_by` en `run_forecast`), o comparas dos con
`comparar` (`metric` en `compare_models`, `p80` por defecto), el criterio es una elección,
no un dato. El P80 equivale a decir que quedarse corto cuesta 4 veces más que pasarse. Si
quedarse corto cuesta *k* veces más que pasarse, el cuantil que corresponde es *k* / (*k* +
1) (Gneiting, 2011; las fuentes de esta página están en [Referencias](referencias.md)):

| `--criterio` | Mide | Úsalo si quedarse corto cuesta… |
|---|---|---|
| `p50` | pérdida en el P50 | lo mismo que pasarse |
| `p80` | pérdida en el P80 | 4 veces más |
| `p90` | pérdida en el P90 | 9 veces más |
| `p95` | pérdida en el P95 | 19 veces más |
| `media` | promedio de las pérdidas de P50 a P95 | no quieres fijar un costo: evalúa el valor central y la parte alta juntos |
| `wis` | puntaje de intervalos ponderado, de P5 a P95 | quieres evaluar el pronóstico completo, también la parte baja, como los centros de pronóstico epidemiológico |
| `mae` | error del valor central | solo te importa el valor central |

En Python también puedes pasar una función que reciba la tabla del backtest (una fila por
modelo, con `coverage_80` además de los errores) y devuelva el nombre del modelo. Por
ejemplo, quedarse con el más angosto entre los que cubrieron al menos el 75 % de las
semanas y, si ninguno lo logra, con el que más se acercó:

```python
def calibrado_y_angosto(tabla):
    cubren = tabla[tabla["coverage_80"] >= 0.75]
    if cubren.empty:  # ninguno cubre lo que promete
        return tabla["coverage_80"].idxmax()
    return cubren["width_80"].idxmin()

res = run_forecast(semanal, 26, select_by=calibrado_y_angosto)
```

Tres cuidados. Fija el criterio **antes** de mirar los resultados: si pruebas varios y te
quedas con el que deja mejor a tu modelo, encuentras un ganador por azar. Los cuantiles
altos se miden con pocas semanas: de las 78 que pronostica el backtest (42 distintas), solo
unas 4 deberían superar el P95, así que la pérdida P95 es ruidosa. Y el criterio cambia la
elección más de lo que parece: con datos al 1 de noviembre de 2026, en los 602
establecimientos de la demo, el modelo elegido difiere del que elige `p80` en el 42 % de
los casos con `p50` o `mae`, el 33 % con `p95`, el 32 % con `wis`, el 20 % con `p90` y el
13 % con `media`. Parte es que cada criterio premia algo distinto; parte es que los
modelos quedan tan parejos en el backtest que el ganador depende de detalles (ver
[Ventanas del backtest](#ventanas-del-backtest)).

### El WIS

El puntaje de intervalos ponderado (WIS, *weighted interval score*) es la medida con que el
CDC evalúa los pronósticos de influenza de FluSight y la que usó el COVID-19 Forecast Hub.
Mira el pronóstico completo: el error del valor central más, para los intervalos centrales
de 60, 80 y 90 % (de P20 a P80, de P10 a P90 y de P5 a P95), su ancho y una multa por cada
atención que quede fuera. Un intervalo angosto que deja fuera lo real paga la multa; uno
ancho que siempre acierta paga el ancho. Menor es mejor, y se mide en atenciones por
semana, como el MAE: si el pronóstico fuera solo el valor central, el WIS sería el MAE.

Para calcularlo, los modelos entregan además P5, P10 y P20. Los incluidos lo hacen, y con
`--criterio wis` esos cuantiles aparecen también en el pronóstico y en el CSV (con
`--calibrar`, calibrados igual que los de arriba). Un modelo propio que no los entregue queda fuera de la elección
con este criterio (su WIS sale vacío).

`media` se le parece, pero solo mira de la mediana hacia arriba: mide bien la parte que
importa para planificar con margen, no castiga un piso mal puesto y su valor no se puede
comparar con el de esos centros.

Fuentes: Bracher y otros (2021), que define el WIS, y la evaluación de FluSight (Mathis y
otros, 2024); citas completas en [Referencias](referencias.md).

### Ventanas del backtest

El backtest usa 3 ventanas tan largas como el horizonte, cada 8 semanas. Con `--criterio` o
`--calibrar`, son las que eligen el modelo y calibran los intervalos. Con el horizonte de
26 semanas eso implica:

- **Menos semanas de las que parece.** Las ventanas se superponen: juntas cubren las
  últimas 42 semanas (unos 10 meses), no 78, y las del medio cuentan tres veces. Con 12
  semanas de horizonte cubren 28. Con 4 no se superponen: son 12 semanas repartidas en las
  últimas 20.
- **Solo lo reciente.** La elección mira el último invierno y los meses que siguen. Ayuda si
  el establecimiento cambió hace poco y perjudica si ese año fue atípico.
- **Ganadores por poco.** Los modelos quedan tan parejos que el ganador cambia con
  detalles: con el criterio (ver arriba) o con las semanas nuevas de cada actualización.

**¿Ayudan más ventanas?** Se midió en noviembre de 2026, con datos al 1 de noviembre, en
los mismos 40 hospitales del estudio de [regresores](regresores.md)
(`experiments/ventanas_backtest.py`). En 5 fechas entre septiembre de 2025 y mayo de 2026 se
eligió el modelo con las 3, 6 o 9 ventanas anteriores (de 24 semanas, cada 8), como lo
habría hecho `run_forecast` en esa fecha, y se evaluó esa elección en las 24 semanas
siguientes, que ninguna de esas ventanas vio.

| Ventanas | Cambio mediano de la pérdida P80 frente a 3 | Hospitales mejor / peor que con 3 | El modelo elegido cambia de una fecha a la siguiente |
|---|---|---|---|
| 3 (por defecto) | — | — | 33 % |
| 6 | 0,0 % | 16 / 17 | 18 % |
| 9 | 0,0 % | 17 / 19 | 16 % |

- **Más ventanas no eligen mejor.** La pérdida del modelo elegido no cambió, ni la pérdida
  P80 ni el WIS. Con la calibración incluida, 9 ventanas salieron algo peor (mediana
  +3,7 %, mejor en 14 hospitales y peor en 26), sin llegar a ser una diferencia consistente.
- **Sí eligen más estable.** Con 6 ventanas, el modelo elegido cambia la mitad de las veces.
- **Por qué.** El desempeño pasado anticipa poco qué modelo rendirá mejor después. El
  elegido con 3 ventanas fue el mejor de los cuatro en las semanas siguientes solo el 30 %
  de las veces (al azar sería 25 %). Usar siempre el Armónico rindió igual que elegir
  (mediana −2,7 %, mejor en 23 hospitales y peor en 13, sin diferencia consistente). Y
  elegir sabiendo qué pasó, el mejor en cada ventana de prueba, habría bajado la pérdida
  P80 un 21 %. Hay diferencias entre los modelos, pero este historial no permite
  anticiparlas: con una medida tan ruidosa, la elección se sobreajusta (Cawley y Talbot,
  2010; ver [Referencias](referencias.md)). Por eso el paquete ya no elige por defecto
  (ver [Combinar o elegir](#combinar-o-elegir)).
- **La calibración tampoco mejoró en esas fechas.** Sin calibrar, lo real quedó bajo el
  P80 el 83 % de las semanas (se busca el 80 %). Calibrar lo subió a 85 % sin bajar la
  pérdida P80 (mediana 0,0 %; en total, +3 %). Ver [Calibrar los intervalos](#calibrar-los-intervalos).

Son 5 fechas en 8 meses y 40 hospitales: alcanza para ver que más ventanas no traen una
mejora clara, no para descartar una pequeña.

**Qué se decidió.** Se mantienen 3 ventanas. Por defecto ya no se elige el modelo (ver
[Combinar o elegir](#combinar-o-elegir)), así que las ventanas solo muestran cómo le fue a
cada uno. Si eliges con `--criterio`, más ventanas no eligen mejor y tardan más (cada
ventana ajusta todos los modelos de nuevo: 6 ventanas, el doble de tiempo); úsalas si te
importa que el modelo no cambie de una actualización a otra, por ejemplo en un informe
periódico.

**Cambiarlas.** `--ventanas N` y `--paso SEMANAS` en `pronosticar` y `demo`; `origins` y
`step` en `run_forecast`. Cada ventana necesita 104 semanas de historia antes de ella, así
que caben las que permita la historia: con datos desde 2022, en noviembre de 2026 caben 16
de 26 semanas cada 8. El resumen dice cuántas se usaron.

```bash
urg-forecast pronosticar 24-105 --ventanas 6
```

## Modelos por defecto

### Ensamble

Ajusta AutoARIMACalendario, ArmónicoCalendario y MSTLCalendario y toma la mediana de sus
pronósticos, cuantil por cuantil. Es el que pronostica por defecto. Código en
`src/urgencias_core/models/ensemble.py`.

- **Para qué sirve:** combinar modelos razonables reduce el error promedio, porque la
  mediana descarta al que se desvía. No siempre gana una ventana en particular, pero en
  40 hospitales rindió mejor que elegir el mejor modelo de cada uno (ver
  [Combinar o elegir](#combinar-o-elegir)).
- **Costo:** el de los tres modelos juntos (unos pocos segundos). En el backtest no se
  ajustan de nuevo: se combinan los pronósticos que ya hicieron.
- **Región:** sus tres miembros usan los feriados y el calendario escolar de la región
  del establecimiento (ver [ArmónicoCalendario](#armónicocalendario) y
  [AutoARIMACalendario y MSTLCalendario](#autoarimacalendario-y-mstlcalendario)).
- **Miembros:** hasta la 0.6.1 eran AutoARIMA, Armónico y MSTL; en la 0.7.0 el armónico
  pasó a llevar el calendario, y en la 0.8.0 los otros dos. Cada cambio se midió antes (ver
  [Regresores](regresores.md#las-vacaciones-escolares-con-las-fechas-reales)).
- **Para experimentar:** `MedianEnsemble` acepta cualquier conjunto de modelos. Pásalo
  como `partial(MedianEnsemble, miembros)`: si los miembros están en el mismo backtest,
  se combinan sus pronósticos en vez de ajustarlos dos veces.

### SeasonalNaive

Para cada semana del año toma lo que pasó esa misma semana en los años
anteriores y usa sus cuantiles. No tiene parámetros ni tendencia.

- **Para qué sirve:** es la vara mínima. Un modelo que no le gana a este no
  aporta nada.
- **Limitación:** si el nivel cambió (por ejemplo, una temporada respiratoria
  mucho más alta que las anteriores), queda corto y sus intervalos quedan muy
  estrechos.

### AutoARIMA

ARIMA estacional con periodo de 52 semanas, eligiendo los órdenes
automáticamente. Usa una búsqueda acotada (`FAST_ARIMA` en `models/registry.py`) que
tarda cerca de 1 s por ajuste; la búsqueda completa tarda unos 18 s y en la
comparación con datos en vivo mejoró el error en menos de 3%.

- **Para qué sirve:** captura bien la dinámica de corto plazo y, en la
  comparación, fue el mejor calibrado a 26 semanas.
- **Limitación:** con estacionalidad larga el ajuste es sensible y a veces no
  converge del todo (se ve en advertencias internas que la CLI oculta).

### Armónico

Regresión lineal sobre una tendencia y tres pares de senos y cosenos que
describen el ciclo anual (términos de Fourier). Lo que la regresión no explica
se modela con un ARIMA sin estacionalidad, que aporta la dinámica de corto plazo
y los intervalos. Código en `src/urgencias_core/models/harmonic.py`.

- **Para qué sirve:** representa el ciclo anual con pocos parámetros y es
  rápido. Ganó en varios hospitales.
- **Limitación:** la tendencia es lineal; un cambio brusco de nivel la arrastra.
  Sus intervalos tienden a quedar estrechos a horizontes largos.
- **Para experimentar:** `HarmonicRegression(k=6)` usa más términos y permite
  formas estacionales más finas; `trend=False` quita la tendencia.

Ya no es miembro de Ensamble, pero se sigue midiendo por defecto: es la base con que se
compara cada regresor y muestra cuánto aporta el calendario en tu establecimiento.

### ArmónicoCalendario

El Armónico más tres variables del **calendario chileno** por semana DEIS (regresor
`calendar()`): cuántos feriados caen en día hábil, cuántos interferiados, y la fracción de
la semana en vacaciones escolares, con las fechas oficiales de la región del
establecimiento. El calendario se conoce de antemano, así que sirve también para las
semanas que se pronostican. Es el miembro armónico de Ensamble.

- **Para qué sirve:** baja la pérdida P80 del Armónico cerca de un 10 % a 4 semanas y un
  7 % a 26 en los 40 hospitales con más atenciones, sin empeorar en ninguno, y más en las
  atenciones de menores de 15 años (−13,9 %). Dentro de Ensamble la mejora es menor:
  −1,6 % en los hospitales, −0,9 % en SAPU y SUR y −3,0 % en menores de 15 años, a 26
  semanas. Detalle y método en [Regresores](regresores.md).
- **La región:** `urg-forecast` la toma de la lista de establecimientos de la copia
  semanal. En Python se pasa con `run_forecast(..., region="Los Lagos")` o
  `default_models(region=...)`, escrita de cualquier forma usual. Si no se conoce (sin
  conexión, o una serie propia sin región), se usa el calendario que comparte la mayoría
  de las regiones, que es el de la Región Metropolitana; la CLI lo avisa.
- **Limitación:** la tabla de fechas oficiales cubre de 2022 a 2027 y se agrega un año
  cada diciembre. Los años posteriores repiten las fechas del último año de la tabla, en
  las mismas semanas: con un año de atraso se conserva cerca de dos tercios de la mejora
  (ver [Regresores](regresores.md#cuando-las-fechas-del-año-siguiente-todavía-no-se-publican)).
  El paquete avisa cuando la tabla quedó atrás: la solución es actualizarlo. Para los
  años anteriores a 2022 se usan ventanas aproximadas (receso de invierno del 12 al 26 de
  julio, verano del 20 de diciembre al 28 de febrero), con las que las vacaciones no
  aportaban nada. En las atenciones respiratorias ayuda poco.

### MSTL

Separa la serie en estacionalidad anual y tendencia, pronostica la tendencia con
ETS y le suma la estacionalidad.

- **Para qué sirve:** robusto y muy rápido; buen desempeño general.
- **Limitación:** necesita al menos dos años completos de historia.

### AutoARIMACalendario y MSTLCalendario

AutoARIMA y MSTL no aceptan regresores. Estos dos modelos les dan igual el calendario: el
efecto de los feriados, los interferiados y las vacaciones escolares se estima con la
regresión de `ArmónicoCalendario`, se resta de la historia, el modelo se ajusta sobre lo
que queda y el efecto de las semanas que se pronostican se suma de vuelta, igual para
todos los cuantiles. Son, con `ArmónicoCalendario`, los tres miembros de Ensamble. Código
en `RegressorAdjusted` (`src/urgencias_core/models/exogenous.py`).

- **Para qué sirven:** con el calendario en sus tres miembros, la pérdida P80 de Ensamble
  baja cerca de un 4 % más en hospitales, en SAPU y SUR y en menores de 15 años, a 4 y a
  26 semanas, con la misma cobertura. Detalle en
  [Regresores](regresores.md#el-calendario-en-autoarima-y-mstl).
- **Limitación:** `AutoARIMACalendario` es irregular por sí solo: mejora en la mayoría de
  los establecimientos, pero en algunos empeora bastante, porque con otra serie de entrada
  la búsqueda automática elige otro modelo. En las atenciones respiratorias no aportan.
- **Para experimentar:** `RegressorAdjusted.from_regressor(modelo, regresor)` hace lo
  mismo con cualquier modelo y cualquier regresor que se conozca de antemano.

## Modelos extra

### TBATS

Modela la estacionalidad con funciones trigonométricas, con transformación
Box-Cox y errores ARMA. Es un enfoque clásico para estacionalidades largas.

- **Para qué probarlo:** en pruebas con el snapshot quedó cerca de los mejores.
- **Costo:** tarda unos 15 s por ajuste, y el backtest hace varios. Con
  horizonte de 26 semanas y un establecimiento, cuenta con cerca de un minuto
  más.

### Theta

Método Theta con detección automática de estacionalidad. Con datos semanales y
periodo de 52, la prueba no detecta el ciclo anual y el modelo queda como una
tendencia suavizada.

- **Para qué probarlo:** como contraste. Muestra cuánto aporta modelar la
  estacionalidad. Si Theta le gana a los demás en tu establecimiento, la serie
  probablemente tiene poco ciclo anual.

### ArmónicoFeriados

El Armónico con una sola variable del calendario (regresor `calendar()`): cuántos feriados
caen en día hábil esa semana. Es `ArmónicoCalendario`, uno de los modelos por defecto,
sin los interferiados ni las vacaciones escolares, y sirve para ver qué aporta cada parte.

**Los feriados sí mejoran el pronóstico:** en 39 de los 40 hospitales con más atenciones
baja la pérdida P80 (−2,9 % en la mediana), y en 19 la mejora es consistente por sí sola
(entre 6 y 21 según dónde caigan las ventanas).
**Las vacaciones escolares mejoran más**, siempre que se usen las fechas reales de cada
región: el calendario completo baja la pérdida P80 cerca de un 10 % (mediana) y no empeora
en ningún hospital. Los hospitales donde la mejora es consistente por sí sola van de 11 a
22 de 40 según dónde caigan las ventanas del backtest. Con fechas aproximadas no agregaba
nada. La mejora se mantiene a 26 semanas (−7,3 %) y es mayor en las atenciones de menores
de 15 años (−13,9 %). Con `ArmónicoCalendario` en el lugar del Armónico, Ensamble mejora
un 1,6 % en los hospitales y un 0,9 % en SAPU y SUR; por eso es su miembro armónico desde
diciembre de 2026. Detalle y método en [Regresores](regresores.md).

### ArmónicoFluNet y ArmónicoFluNetProy

El Armónico más la **circulación viral**: la positividad semanal nacional de influenza y
VRS que el ISP reporta a la OMS ([FluNet](https://www.who.int/tools/flunet)), publicada con
unas dos semanas de atraso (regresor `flunet()`). Se diferencian en cómo llenan las
semanas que aún no se publican:

- `ArmónicoFluNet` (rezago 3): con el promedio histórico de esa semana del año.
- `ArmónicoFluNetProy` (rezago 1): con una proyección de la positividad desde la temporada
  en curso.

**No mejoran el total de atenciones** en ningún hospital de forma consistente. Detalle,
posibles razones y cómo probar otras fuentes en [Regresores](regresores.md).

## Agregar tu propio modelo

Cualquier clase con `fit(history, target_col)` y `predict(horizon)` que devuelva
`timestamp` y los cuantiles de `horizon.quantiles` (`q50, q80, q90, q95`; con
`--criterio wis` también `q5, q10, q20`) sirve. Guárdala en un `.py` en la carpeta donde
corres el comando y compárala con los incluidos:

```bash
urg-forecast pronosticar 24-105 -m mi_modelo:MiClase -m AutoARIMA -m MSTL   # gana el mejor
urg-forecast pronosticar 24-105 -m mi_modelo:MiClase -m Ensamble            # frente al de por defecto
```

El paso a paso, con un modelo completo y cómo leer el resultado, está en
[Extender](https://github.com/nicoveraz/urg-forecast-core/blob/main/README.md#extender).

## Ideas para seguir

- Modelar por separado las causas respiratorias o la urgencia pediátrica: `--serie` (o
  `load_deis(..., serie=...)`) las entrega desde la copia semanal. Los modelos por defecto
  se eligieron con el total; falta medirlos en esas series.
- Dar el calendario también a AutoARIMA y MSTL, los otros dos miembros de Ensamble.
- Una calibración que también angoste los intervalos, por horizonte o conformal, y que
  rinda mejor que no calibrar.

El detalle de cada punto está en la [hoja de ruta](roadmap.md).
