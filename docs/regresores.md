# Regresores

Un **regresor** es una variable semanal que no viene del DEIS y que podría ayudar a
pronosticar las atenciones, por ejemplo los feriados, la circulación de virus
respiratorios, la temperatura o una campaña de vacunación. Esta página explica cómo se
agregan sin hacer trampa, cuáles vienen incluidos, qué mostraron con datos reales y cómo
probar uno propio.

En la [demo](https://nicoveraz.github.io/urg-forecast-core/demo/) puedes agregarlos al
pronóstico con un botón y comparar las dos curvas.

## Cómo funcionan

El modelo `Armónico` describe cada semana con una tendencia y un ciclo anual. Un regresor
le agrega una o más columnas: por ejemplo "cuántos feriados caen en día hábil esa semana".
Si esa columna explica parte de lo que el ciclo anual no explica, el pronóstico mejora. Si
no, solo agrega ruido.

Cada regresor es una tabla con `timestamp` (el lunes que cierra cada semana DEIS) y una
columna por variable, más **las reglas de su fuente**:

- **Atraso de publicación** (`report_delay_weeks`). FluNet publica una semana unas dos
  semanas después. Al pronosticar desde una fecha, esas dos últimas semanas todavía no
  existen.
- **Futuro conocido** (`known_future`). Los feriados de 2027 ya se saben; la positividad
  de influenza de julio de 2027, no.

Y dos decisiones del modelo:

- **Rezago** (`lag_weeks`): la semana `t` usa el valor de la semana `t − rezago`.
- **Qué hacer con lo que aún no se publica** (`future`): el promedio histórico de esa
  semana del año (`"climatology"`) o una proyección de la propia serie desde la temporada
  en curso (`"forecast"`), que arrastra si la temporada viene adelantada o atrasada.

La regla que lo mantiene honesto: **en cada ventana del backtest el modelo solo ve lo que
estaba publicado en esa fecha.** Si se usaran los valores reales de las semanas
siguientes, el backtest se vería mejor de lo que el modelo puede rendir en la práctica.

## Los incluidos

| Regresor | Variables | Atraso | Futuro | Modelos (`-m`) |
|---|---|---|---|---|
| `calendar()` | feriados en día hábil, interferiados, fracción de la semana en vacaciones escolares (fechas oficiales de la región) | — | conocido | `ArmónicoFeriados` (solo feriados), `ArmónicoCalendario` (las tres) |
| `flunet()` | positividad nacional de influenza y VRS (OMS FluNet, reportada por el ISP) | 2 semanas | no | `ArmónicoFluNet` (promedio histórico, rezago 3), `ArmónicoFluNetProy` (proyección, rezago 1) |

Los feriados salen de la biblioteca `holidays`. Las vacaciones escolares, de las
resoluciones de calendario escolar que publica cada Secretaría Regional Ministerial de
Educación, transcritas por región para 2022-2027 (`features.calendar.school_calendar()`);
`calendar(region=...)` elige la región y, sin ella, usa el calendario que comparte la
mayoría. Los años posteriores a la tabla repiten las fechas del último año de la región
(ver [más abajo](#cuando-las-fechas-del-año-siguiente-todavía-no-se-publican)). FluNet se
copia cada semana a la rama `datos` del repositorio (`flunet_chl.csv`). Es semanal desde
1997 y **solo nacional**: no distingue regiones.

## Qué mostraron con datos reales

Cada variante se comparó con el Armónico sin regresor en los 40 hospitales públicos con más
atenciones, con hasta 36 ventanas de 4 semanas desde enero de 2024 (tres inviernos), en
noviembre de 2026. Para cada hospital, una prueba de signos dice si la diferencia es
consistente (`mejora` o `empeora`) o ruido (`sin diferencia`).

| Variante | Cambio mediano de la pérdida P80 | Ventanas ganadas | Mejora / empeora / sin diferencia |
|---|---|---|---|
| Feriados | **−2,9 %** | **66 %** | **19** / 0 / 21 |
| Calendario completo, con vacaciones aproximadas | −3,4 % | 62 % | 7 / 0 / 33 |
| Virus, promedio histórico (rezago 3) | +1,0 % | 45 % | 0 / 7 / 33 |
| Virus, proyección (rezago 3) | +0,9 % | 45 % | 0 / 2 / 38 |
| Virus, proyección (rezago 1) | +1,8 % | 44 % | 0 / 3 / 37 |

**Los feriados sí ayudan.** La pérdida mediana baja en 39 de los 40 hospitales y ninguno
empeora. Por azar se esperaría que uno de 40 saliera "mejora", no 19; ese número depende de
dónde caen las ventanas (entre 6 y 21 según la posición, ver
[más abajo](#el-veredicto-depende-de-las-ventanas)), pero en todas supera al azar y
ninguno empeora. La ganancia es mayor
en septiembre (−7,5 %, gana en el 88 % de las ventanas: Fiestas Patrias), pero se mantiene
el resto del año. En esa medición, sumar interferiados y vacaciones escolares no agregaba,
pero las vacaciones estaban mal fechadas: con las fechas reales sí agregan (ver
[más abajo](#las-vacaciones-escolares-con-las-fechas-reales)).

**La circulación viral no ayuda con el total de atenciones.** Ningún hospital mejora de
forma consistente, y los que ganan un invierno no son los que ganan el siguiente: la
correlación entre inviernos es cercana a cero. El daño se concentra en invierno, cuando
la positividad suma variabilidad sin aportar información que el ciclo anual no tenga.
Proyectarla reduce los hospitales que empeoran, pero no logra que mejoren. Puede rendir
más con series más específicas (atenciones respiratorias o pediátricas) o con vigilancia
regional: en la literatura, la circulación viral explica sobre todo las consultas por
infecciones respiratorias, no el total (Satia y otros, 2020; ver
[Referencias](referencias.md)).

Las dos conclusiones son útiles: un resultado negativo bien medido le ahorra trabajo a
quien venga después. Lo mismo vale para la temperatura, la lluvia y el MP2,5, que tampoco
mejoraron ([más abajo](#temperatura-lluvia-y-mp25-no-mejoran)).

### Las vacaciones escolares, con las fechas reales

La primera versión del calendario suponía vacaciones de invierno del 12 al 26 de julio
todos los años. Las fechas reales fueron otras, y distintas según la región:

| Año | Receso de invierno en la mayoría de las regiones | Otras regiones |
|---|---|---|
| 2022 | 30 de junio al 22 de julio (adelantado y extendido con dos semanas de aviso) | Aysén y Magallanes, 11 al 29 de julio |
| 2023 | 3 al 14 de julio | Tarapacá, 10 al 21; Aysén y Magallanes, hasta el 21 |
| 2024 | 24 de junio al 5 de julio | Arica y Parinacota y Tarapacá, 8 al 19 de julio; Magallanes, 1 al 19; Aysén, 8 al 26 |
| 2025 | 23 de junio al 4 de julio | Arica y Parinacota y Tarapacá, 7 al 18 de julio; Magallanes, 30 de junio al 18 de julio; Aysén, 7 al 25 |
| 2026 | 22 de junio al 3 de julio | Los Lagos, 6 al 17 de julio; Arica y Parinacota y Tarapacá, 13 al 24; Magallanes, 29 de junio al 17 de julio; Aysén, 6 al 24 |

En los tres inviernos del backtest, la variable marcó semanas con clases en casi todo el
país. En diciembre de 2026 se transcribieron las fechas oficiales por región y se repitió
la comparación en los 40 hospitales con más atenciones (ventanas de 4 semanas, hasta 36
por hospital, datos al 30 de noviembre de 2026). Cada fila es el Armónico más las variables
indicadas, frente al Armónico solo:

| Variables | Cambio mediano de la pérdida P80 | Ventanas ganadas | Mejora / empeora / sin diferencia |
|---|---|---|---|
| Feriados | −3,3 % | 65 % | 16 / 0 / 24 |
| Feriados, interferiados y vacaciones aproximadas | −3,8 % | 62 % | 9 / 0 / 31 |
| Feriados, interferiados y vacaciones oficiales (`ArmónicoCalendario`) | **−10,7 %** | **69 %** | **23** / 0 / 17 |
| Feriados y vacaciones oficiales | −10,3 % | 70 % | 24 / 0 / 16 |
| Feriados y solo el receso de invierno oficial | −6,4 % | 65 % | 18 / 0 / 22 |

**Con las fechas reales, las vacaciones escolares sí ayudan, y más que los feriados.**
Frente a `ArmónicoFeriados`, el calendario con fechas oficiales baja la pérdida P80 un 7,8 %
(mediana), mejora de forma consistente en 13 hospitales y no empeora en ninguno; con las
fechas aproximadas mejoraba en 3. La pérdida sumada de todas las ventanas baja un 13,6 %
frente al Armónico, y lo real quedó bajo el P80 en el 80,4 % de las semanas (79,2 % sin
regresor): el intervalo mejora sin dejar de estar calibrado.

Qué se ve en el detalle:

- **El tamaño del efecto.** Una semana completa de receso de invierno baja las atenciones
  cerca de un 13 % (mediana de los hospitales). Con las fechas aproximadas el modelo
  estimaba un 2 %: medía semanas con clases.
- **Las fechas aproximadas sirven de control.** Son las mismas variables con las semanas
  equivocadas, y no mejoran. En las ventanas de julio empeoraban la pérdida un 22 %.
- **La ganancia se concentra en julio y agosto** (la pérdida baja un 27 % y un 24 % frente
  a los feriados), pero aparece casi todo el año: al explicar la caída del receso, el ciclo
  anual se ajusta mejor. En las ventanas de junio, las que pronostican el inicio del
  receso, no hay ganancia.
- **El receso de invierno explica parte.** El resto viene de fechar bien el verano: las
  clases terminan a comienzos de diciembre y empiezan en la primera semana de marzo, no el
  20 de diciembre ni el 28 de febrero.
- **Los interferiados no agregan** a los feriados y las vacaciones.

#### El veredicto depende de las ventanas

El backtest toma ventanas de 4 semanas cada 4 semanas, contadas hacia atrás desde la última
semana con datos. Con una semana más de datos todas las ventanas se corren una semana, y
hay cuatro posiciones posibles. La medición de arriba usa una. En diciembre de 2026 se
repitió en las cuatro (los mismos 40 hospitales, copia al 6 de diciembre, quitando 0, 1, 2
y 3 semanas finales). Cada celda: cambio mediano de la pérdida P80 · ventanas ganadas ·
hospitales con veredicto `mejora` / `empeora`.

| Semanas quitadas | Calendario oficial frente al Armónico | Feriados frente al Armónico | Calendario oficial frente a Feriados |
|---|---|---|---|
| 0 | −9,4 % · 66 % · 16 / 0 | −3,4 % · 68 % · 21 / 0 | −6,7 % · 62 % · 11 / 0 |
| 1 (las ventanas de la medición de arriba) | −11,6 % · 69 % · 22 / 0 | −3,5 % · 66 % · 18 / 0 | −8,2 % · 63 % · 10 / 0 |
| 2 | −10,3 % · 67 % · 17 / 0 | −3,1 % · 62 % · 6 / 0 | −5,1 % · 61 % · 9 / 0 |
| 3 | −9,5 % · 64 % · 11 / 0 | −2,9 % · 60 % · 8 / 0 | −6,6 % · 62 % · 10 / 0 |

**El tamaño de la mejora no depende de la posición; el número de hospitales con veredicto
`mejora`, sí.** Con el calendario oficial la pérdida P80 baja entre un 9,4 % y un 11,6 % en
la mediana, y la pérdida sumada de todas las ventanas, entre un 11,5 % y un 13,1 %. En 37
de los 40 hospitales el cambio mediano es una mejora en las cuatro posiciones, y ningún
hospital empeora en ninguna. Pero los hospitales con veredicto `mejora` van de 11 a 22:
solo 5 lo tienen en las cuatro posiciones y 10 en ninguna. Con los feriados pasa lo mismo,
de 6 a 21.

La razón es la prueba de signos por hospital. Un regresor que gana dos de cada tres
ventanas gana unas 24 de 36, y el veredicto cambia justo ahí: con 24 ventanas ganadas es
`sin diferencia` (p = 0,065) y con 25, `mejora` (p = 0,029). Una o dos ventanas deciden
la etiqueta de cada hospital. Por eso el veredicto de un establecimiento, también el que
muestra la demo, hay que leerlo como una señal débil: lo que sostiene la conclusión es que
la mejora se repite en casi todos los hospitales y en las cuatro posiciones. Las fechas
aproximadas siguen sin agregar a los feriados en ninguna posición (entre −0,2 % y −1,1 %).

**Cambiar la prueba no lo arregla.** Con las mismas ventanas se probaron la prueba de
rangos con signo de Wilcoxon, que también usa el tamaño de cada diferencia, y una prueba t
sobre el logaritmo del cociente de las pérdidas. Con Wilcoxon, los hospitales con `mejora`
para el calendario oficial van de 22 a 26 en vez de 11 a 22, pero el veredicto de un
hospital es el mismo en las cuatro posiciones solo en 22 de 40 (15 con la prueba de
signos); con los feriados, en 14 de 40 (10). Donde no hay efecto (las fechas aproximadas
frente a los feriados), las cuatro pruebas dan veredicto en 0 a 5 hospitales por posición.
Un veredicto que combine las cuatro posiciones (dos veces la mediana de los cuatro valores
p, válido aunque las posiciones compartan semanas) no depende de la semana en que se
corra, pero cuesta cuatro backtests y es más exigente: da `mejora` en 11 hospitales con la
prueba de signos y en 19 con Wilcoxon. El límite es la cantidad de ventanas, no la prueba:
con 36, un efecto de este tamaño queda cerca del umbral en muchos hospitales.

**Lo que sí ayuda es mostrar el tamaño con su intervalo.** Desde diciembre de 2026
`compare_models` (y `urg-forecast comparar`) entrega, junto al veredicto, un intervalo de
95 % de confianza para el cambio mediano de la pérdida por ventana. Sale de los
estadísticos de orden, sin suponer una distribución, y es el espejo de la prueba de signos:
deja fuera el cero exactamente cuando el veredicto es `mejora` o `empeora`. No vuelve más
estable la etiqueta, pero muestra lo que la etiqueta esconde. Con el calendario oficial el
intervalo de un hospital típico mide 21 puntos (por ejemplo, de −20 % a +3 %): la mejor
estimación es una mejora cercana al 10 %, y los datos de un solo hospital no alcanzan para
descartar que sea cero. En los 40 hospitales y en las cuatro posiciones, el intervalo
contiene el promedio de las cuatro medianas del hospital: se mueve la etiqueta, no lo que
el intervalo dice. La demo muestra ese intervalo en cada tarjeta.

**Y hay un veredicto que no depende de la semana, para quien lo necesite.**
`compare_models(..., positions=4)` (`--posiciones 4`) corre la comparación en las cuatro
posiciones y las combina: el valor p es dos veces la mediana de los cuatro y el intervalo,
la mediana de los límites de cada posición. Tarda cuatro veces más y es más exigente (con
el calendario oficial, `mejora` en 11 hospitales de 40), así que sirve para decidir sobre
un establecimiento, no para reemplazar la medición en muchos. La demo sigue usando una
posición.

Lo reproducen `experiments/calendario_escolar.py --quitar N --variantes Calendario` y
`experiments/veredicto_estable.py`, que lee esas cuatro corridas.

#### A 26 semanas, en Ensamble, en SAPU y SUR y por serie

Las mediciones de arriba son a 4 semanas, en hospitales grandes, con el total de atenciones
y frente al Armónico solo. En diciembre de 2026 se midió lo que faltaba (copia al 6 de
diciembre, `experiments/calendario_ensamble.py`): ventanas de 26 semanas, el horizonte por
defecto, cada 8 semanas (16 por establecimiento, desde enero de 2024); una muestra al azar
de SAPU y SUR; las series de atenciones respiratorias y de menores de 15 años; y Ensamble
con `ArmónicoCalendario` en el lugar del Armónico, frente al Ensamble de entonces (la
mediana de AutoARIMA, el Armónico solo y MSTL).

Cada celda es el cambio mediano de la pérdida P80 entre los establecimientos y, entre
paréntesis, en cuántos mejora y en cuántos empeora. Aquí cada establecimiento cuenta una
vez, con su pérdida promedio de todas las ventanas. Las filas de 4 semanas usan 38
ventanas tomadas cada 4 semanas.

| Establecimientos y serie | Ventanas | Armónico con calendario, frente al Armónico | Ensamble con calendario, frente a Ensamble |
|---|---|---|---|
| 40 hospitales, total | 4 semanas | −9,8 % (39 / 1) | −2,6 % (36 / 4) |
| 39 hospitales, total | 26 semanas | −7,3 % (37 / 2) | −1,6 % (34 / 5) |
| 56 SAPU y SUR, total | 4 semanas | −4,9 % (46 / 10) | −1,8 % (45 / 11) |
| 56 SAPU y SUR, total | 26 semanas | −3,4 % (48 / 8) | −0,9 % (43 / 13) |
| 39 hospitales, atenciones respiratorias | 26 semanas | −3,3 % (37 / 2) | −0,8 % (31 / 8) |
| 36 hospitales, menores de 15 años | 26 semanas | −13,9 % (36 / 0) | −3,0 % (35 / 1) |

- **A 26 semanas el calendario sigue ayudando.** En los hospitales la pérdida P80 del
  Armónico baja un 8,8 % en las semanas 1 a 4 del pronóstico, un 9,0 % en las semanas 5 a
  13 y un 5,9 % de la 14 en adelante.
- **Dentro de Ensamble la mejora es menor, pero aparece en todos los grupos.** El Armónico
  es uno de tres miembros y la mediana toma su valor solo cuando queda al medio. El WIS
  baja en la misma medida (−1,8 % en los hospitales a 26 semanas, mejor en 35 de 39) y lo
  real queda bajo el P80 con la misma frecuencia (81,0 % con y sin calendario). Solo los
  feriados aportan menos: −0,5 % en los hospitales a 26 semanas y −0,2 % en SAPU y SUR.
- **En establecimientos pequeños ayuda la mitad.** La muestra son 60 SAPU y SUR elegidos
  al azar entre los que tienen datos desde 2022; 56 tienen atenciones suficientes (41 SAPU
  y 15 SUR de 13 regiones, mediana de 400 atenciones por semana; los hospitales, 1.400).
- **En menores de 15 años es donde más ayuda**, como se esperaba: son quienes salen de
  vacaciones. A 4 semanas y frente al Armónico, la pérdida P80 baja entre un 12,9 % y un
  16,6 % según la posición de las ventanas, con veredicto `mejora` en 22 a 27 de 37
  hospitales. En esta serie `ArmónicoCalendario`, por sí solo, rinde más que el Ensamble
  sin calendario (−7,9 % a 26 semanas, mejor en 29 de 36); con el total no hay diferencia clara
  entre los dos.
- **En las atenciones respiratorias ayuda poco, y no en las primeras semanas.** A 4
  semanas no hay ganancia clara (entre −0,2 % y −2,6 %; `mejora` en 0 a 2 de 40
  hospitales). A 26 semanas el Armónico con calendario empeora las semanas 1 a 4 (+2,4 %,
  peor en 27 de 39) y mejora desde la quinta (−4,6 % y −3,0 %).

Para esta medición el calendario se dio por conocido en las 26 semanas. Qué pasa cuando no
lo es está [más abajo](#cuando-las-fechas-del-año-siguiente-todavía-no-se-publican).

Con estos resultados, desde la versión 0.7.0 `ArmónicoCalendario` es el miembro armónico
de Ensamble, el modelo que pronostica por defecto, y se mide en cada backtest junto al
Armónico solo. La mejora es chica (entre 0,9 % y 3,0 % de la pérdida P80), pero aparece en
todos los grupos y no cambia la cobertura. Después se le dio el calendario también a los
otros dos miembros ([más abajo](#el-calendario-en-autoarima-y-mstl)). Qué región se usa y qué pasa cuando no se
conoce está en [Modelos](modelos.md#armónicocalendario).

#### El calendario en AutoARIMA y MSTL

Hasta la versión 0.7.0 solo el miembro armónico de Ensamble conocía el calendario.
AutoARIMA y MSTL no aceptan regresores, así que para dárselo se usa un ajuste que sirve
con cualquier modelo (`RegressorAdjusted`, en `models/exogenous.py`):

1. el efecto de cada variable se estima con la regresión de `ArmónicoCalendario`
   (tendencia, ciclo anual y las tres variables del calendario);
2. ese efecto se resta de la historia, y el modelo se ajusta sobre lo que queda;
3. el efecto de las semanas que se pronostican, que se conoce de antemano, se suma a
   todos los cuantiles.

Así una semana con feriado deja de ser una caída sin explicación que el modelo tiene que
absorber, y el pronóstico baja en las semanas que tienen uno. Se midió en diciembre de
2026 con las mismas ventanas de arriba (`experiments/calendario_miembros.py`). Cada celda
es el cambio mediano y, entre paréntesis, en cuántos establecimientos mejora y en cuántos
empeora. Las dos últimas columnas comparan Ensamble con el calendario en sus tres miembros
frente al de la 0.7.0, que lo tenía solo en el armónico.

| Establecimientos y serie | Ventanas | AutoARIMA con calendario, pérdida P80 | MSTL con calendario, pérdida P80 | Ensamble, pérdida P80 | Ensamble, WIS |
|---|---|---|---|---|---|
| 40 hospitales, total | 4 semanas | −10,6 % (35 / 5) | −2,1 % (28 / 12) | −4,8 % (37 / 3) | −3,8 % (34 / 6) |
| 39 hospitales, total | 26 semanas | −5,4 % (25 / 14) | −3,1 % (30 / 9) | −4,2 % (31 / 8) | −3,5 % (30 / 9) |
| 56 SAPU y SUR, total | 26 semanas | −6,8 % (45 / 11) | −2,3 % (46 / 10) | −3,8 % (44 / 12) | −3,0 % (42 / 14) |
| 36 hospitales, menores de 15 años | 26 semanas | −4,1 % (25 / 11) | −5,0 % (34 / 2) | −3,8 % (28 / 8) | −4,3 % (32 / 4) |
| 39 hospitales, atenciones respiratorias | 26 semanas | −0,6 % (21 / 18) | +0,2 % (18 / 21) | −0,5 % (22 / 17) | −0,9 % (29 / 10) |

- **Ensamble mejora cerca de un 4 % en todos los grupos, salvo en las atenciones
  respiratorias**, donde el calendario ya ayudaba poco y no cambia nada. Tampoco cambia en
  las series circulatorias, de accidentes del tránsito y respiratorias en menores de 15
  años, y en la de 65 años y más queda apenas peor (hasta +0,9 %; ver
  [Combinar o elegir](modelos.md#combinar-o-elegir)). Es más de lo que
  aportó poner el calendario en el miembro armónico (entre 0,9 % y 3,0 %).
- **La cobertura no cambia.** Lo real queda bajo el P80 el 82,3 % de las semanas en los
  hospitales a 26 semanas (antes 81,0 %), el 82,8 % en SAPU y SUR (82,8 %), el 79,9 % en
  menores de 15 años (78,7 %) y el 82,9 % en las respiratorias (82,1 %).
- **Aparece en todo el horizonte.** En los hospitales, a 26 semanas, la pérdida P80 de
  Ensamble baja un 3,9 % en las semanas 1 a 4, un 4,8 % en las semanas 5 a 13 y un 2,4 %
  de la 14 en adelante.
- **Casi todo viene de AutoARIMA.** Con el calendario solo en AutoARIMA y en el armónico,
  Ensamble baja un 3,6 % en los hospitales y un 3,8 % en SAPU y SUR; solo en MSTL y en el
  armónico, un 1,1 % y un 0,9 %. En menores de 15 años aportan parecido (2,8 % y 2,7 %).
- **AutoARIMA con calendario es el más irregular.** Mejora mucho en la mediana, pero
  empeora en 14 de 39 hospitales a 26 semanas: con otra serie de entrada, la búsqueda
  automática elige a veces otro modelo. Dentro de Ensamble la mediana lo amortigua.
- **Ensamble vuelve a rendir más que su mejor miembro.** El de la 0.7.0 no superaba en
  pérdida P80 a `ArmónicoCalendario` solo (−0,7 % en los hospitales, 0,0 % en SAPU y SUR)
  y en menores de 15 años era peor (+3,8 %, peor en 24 de 36). Con el calendario en los
  tres queda en −5,5 % (mejor en 25, peor en 14), −4,5 % (40 / 16) y −1,0 % (19 / 17). En
  las atenciones respiratorias `ArmónicoCalendario` solo sigue algo mejor en pérdida P80
  (Ensamble +2,8 %, mejor en 17 y peor en 22) e igual en WIS.

Con estos resultados, Ensamble es ahora la mediana de `AutoARIMACalendario`,
`ArmónicoCalendario` y `MSTLCalendario`. AutoARIMA y MSTL sin calendario se siguen midiendo
en cada backtest, como referencia.

#### Dos variantes que no rindieron más

`AutoARIMACalendario` mejora en la mediana, pero empeora en cerca de uno de cada tres
hospitales. En diciembre de 2026 se probaron dos cambios para ver si eso se podía
corregir (`experiments/calendario_arima.py`, mismas ventanas; con `--persistencia`
compara la mitad anterior y la posterior de las ventanas de cada establecimiento):

- **Estimar el calendario dentro del ARIMA.** En vez de restar el efecto antes de
  ajustar, las tres variables entran como regresores del propio modelo, que estima sus
  coeficientes junto con la estructura ARIMA (`AutoARIMA.fit(y, X=...)` de statsforecast).
- **Separar el receso de invierno de las vacaciones de verano**, que hoy comparten una
  sola variable, en los tres miembros.

Cada celda es el cambio mediano de la pérdida P80 y, entre paréntesis, en cuántos
establecimientos mejora y en cuántos empeora.

| Establecimientos y serie | Ventanas | ARIMA con el calendario adentro, frente a `AutoARIMACalendario` | Ensamble con ese ARIMA, frente a Ensamble | Ensamble con el receso separado, frente a Ensamble | Ensamble frente a Ensamble sin su ARIMA |
|---|---|---|---|---|---|
| 40 hospitales, total | 4 semanas | +2,7 % (16 / 24) | +0,2 % (18 / 22) | +1,7 % (9 / 31) | −3,7 % (31 / 9) |
| 39 hospitales, total | 26 semanas | +1,8 % (12 / 27) | +0,1 % (18 / 21) | +0,9 % (11 / 28) | −1,8 % (26 / 13) |
| 56 SAPU y SUR, total | 26 semanas | +3,0 % (13 / 43) | +0,6 % (17 / 39) | +0,8 % (17 / 39) | −2,3 % (39 / 17) |
| 36 hospitales, menores de 15 años | 26 semanas | +2,1 % (15 / 21) | −0,9 % (21 / 15) | +1,5 % (10 / 26) | −1,4 % (23 / 13) |
| 39 hospitales, atenciones respiratorias | 26 semanas | +4,3 % (9 / 30) | +0,3 % (16 / 23) | +0,7 % (13 / 26) | −0,4 % (23 / 16) |
| 36 hospitales, 65 años y más | 26 semanas | −0,7 % (23 / 13) | −0,4 % (23 / 13) | +0,3 % (13 / 23) | +0,1 % (15 / 21) |

- **Adentro del ARIMA rinde menos que restarlo antes**, en cinco de los seis grupos (entre
  un 1,8 % y un 4,3 % más de pérdida P80). En el total y en menores de 15 años sigue
  siendo mejor que AutoARIMA sin calendario, pero conserva menos de la mejora; en las
  atenciones respiratorias queda peor que sin calendario (+3,2 %). Dentro de Ensamble la
  diferencia casi desaparece (entre −0,9 % y +0,6 %, sin un signo claro), porque la
  mediana amortigua a cada miembro.
- **Separar invierno y verano no aporta.** Ensamble queda entre un 0,3 % y un 1,7 % peor
  en los seis grupos, y ningún miembro mejora: es una variable más que estimar con las
  mismas pocas semanas de receso por año.
- **En 65 años y más el calendario no le sirve a AutoARIMA**, ni restado antes (+0,8 %
  frente a AutoARIMA sin calendario, mejor en 16 y peor en 20) ni adentro (−1,0 %, 21 /
  15). Es la serie donde Ensamble tampoco gana con el calendario en sus tres miembros.
- **Los hospitales donde `AutoARIMACalendario` empeora no son siempre los mismos.** Con
  las ventanas de cada hospital partidas en una mitad anterior y una posterior (26
  semanas, total), empeora en 13 y en 19 de 39; en las dos mitades, en 7, cuando por azar
  se esperarían 6. La correlación entre el cambio de una mitad y el de la otra es +0,10
  (+0,15 en SAPU y SUR, +0,04 en menores de 15 años, +0,11 en las respiratorias). No es
  un grupo de establecimientos al que el calendario le haga mal: es la variación de 16
  ventanas que se traslapan. Por eso tampoco sirve elegir por establecimiento si usar el
  ajuste. A 4 semanas, con 36 ventanas, sí hay algo que se repite (+0,46), pero ahí
  empeoran pocos: 8 y 6 de 39, y 3 en las dos mitades.
- **El miembro ARIMA sigue aportando.** Sin él, la mediana de los otros dos rinde entre
  un 0,4 % y un 3,7 % menos en cinco grupos; en 65 años y más da lo mismo.

Ensamble queda como estaba.

#### Cuando las fechas del año siguiente todavía no se publican

Las fechas escolares de un año se publican en noviembre o diciembre del anterior. Un
pronóstico de 26 semanas hecho en el segundo semestre llega a semanas cuyo calendario
todavía no es oficial, y la tabla del paquete termina en algún año. En diciembre de 2026
se midió cuánto se pierde (`experiments/calendario_conocido.py`, las mismas ventanas de 26
semanas), dando a `ArmónicoCalendario` solo las fechas que se conocían en dos situaciones:

- **Al día:** en cada fecha de pronóstico se conocen los años publicados hasta ese día
  (columna `publicado` de la tabla). Es el paquete actualizado.
- **Atrasado un año:** solo se conocen los años anteriores al de la fecha del pronóstico.
  Es un paquete que nadie actualizó en un año.

Los años que faltan se llenaron de dos formas: con ventanas fijas (receso de invierno del
12 al 26 de julio, verano del 20 de diciembre al 28 de febrero), que era lo que hacía el
paquete, o repitiendo las fechas del último año conocido de la región, corridas 52
semanas, lo que conserva los días de la semana.

Cada celda es el cambio mediano de la pérdida P80 frente al Armónico sin calendario y,
entre paréntesis, en cuántos establecimientos mejora y en cuántos empeora.

| Fechas conocidas | Años que faltan | 39 hospitales | 56 SAPU y SUR |
|---|---|---|---|
| Todas (la medición de arriba) | — | −7,3 % (37 / 2) | −3,4 % (48 / 8) |
| Al día | Ventanas fijas | −7,3 % (36 / 3) | −3,3 % (46 / 10) |
| Al día | Último año conocido | −7,1 % (36 / 3) | −3,3 % (48 / 8) |
| Atrasado un año | Ventanas fijas | −0,5 % (22 / 17) | 0,0 % (28 / 28) |
| Atrasado un año | Último año conocido | −5,3 % (38 / 1) | −2,3 % (44 / 12) |

- **Con el paquete al día casi no se pierde nada.** Frente a conocer todas las fechas, la
  pérdida P80 sube entre un 0,0 % y un 0,3 %. Las semanas sin fecha oficial son pocas y
  casi todas de verano y de inicio de clases, que cambian pocos días de un año a otro.
- **Con la tabla atrasada, las ventanas fijas pierden casi toda la mejora.** El modelo
  aprende el efecto de las vacaciones con las fechas reales y lo aplica a semanas que no
  son: en SAPU y SUR el WIS queda peor que sin calendario (+1,5 %).
- **Repetir el último año conserva la mayor parte:** −5,3 % en vez de −7,3 % en los
  hospitales y −2,3 % en vez de −3,4 % en SAPU y SUR. Frente a las ventanas fijas, mejora
  en 35 de 39 hospitales y en 46 de 56 SAPU y SUR.
- **En menores de 15 años, donde el calendario pesa más, la diferencia es mayor.** Con un
  año de atraso, repetir el último año deja la mejora en −11,2 % (con todas las fechas,
  −13,9 %); las ventanas fijas, en −1,6 %.
- **En Ensamble pasa lo mismo, en menor escala.** Frente al Ensamble sin calendario, con
  la tabla atrasada un año la pérdida P80 baja un 1,1 % en los hospitales (mejor en 32,
  peor en 7) y un 0,7 % en SAPU y SUR (39 / 17) repitiendo el último año, y un 0,9 %
  (28 / 11) y un 0,1 % (30 / 26) con las ventanas fijas. Con todas las fechas baja un
  1,6 % y un 0,9 %. Esto es con el calendario solo en el miembro armónico, como en la
  0.7.0.
- **Con el calendario en los tres miembros, igual.** Se repitió dando a AutoARIMA y a
  MSTL las mismas fechas que al armónico, con los años que faltan llenados como lo hace
  el paquete. Frente al Ensamble sin calendario:

  | Fechas conocidas | 39 hospitales | 56 SAPU y SUR |
  |---|---|---|
  | Todas | −5,7 % (30 / 9) | −5,3 % (46 / 10) |
  | Al día | −5,7 % (30 / 9) | −5,3 % (46 / 10) |
  | Atrasado un año | −3,2 % (30 / 9) | −4,2 % (42 / 14) |

  Al día no se pierde nada (+0,1 % y 0,0 % frente a conocer todas las fechas). Con un
  año de atraso la pérdida P80 sube un 2,0 % y un 1,1 %, y se conserva más de la mitad
  de la mejora. Cada miembro pierde parecido: AutoARIMA un 1,0 % y un 1,1 %, MSTL un
  1,6 % y un 0,7 %. La cobertura del P80 no cambia.

Por eso, desde diciembre de 2026 el paquete repite las fechas del último año de la tabla
en los años posteriores, en vez de usar las ventanas fijas. Actualizarlo sigue siendo lo
mejor, y el paquete lo avisa cuando la tabla quedó atrás. No se midió un atraso de dos
años o más. Las ventanas fijas quedan para los años anteriores a 2022 y para las fechas
que no se pudieron confirmar.

#### Límites

- **Una sola posición de las ventanas** en la tabla principal y en el detalle por mes y
  tamaño del efecto: la más favorable de las cuatro para el número de hospitales
  con `mejora`, no para el tamaño de la mejora.
- **El receso se conoce de antemano casi siempre.** Los calendarios de 2024 a 2027 se
  fijaron en noviembre o diciembre del año anterior, y el backtest solo usa esos años. En
  2022 el receso se adelantó con dos semanas de aviso; un cambio así no se puede anticipar.
- **El calendario en AutoARIMA y MSTL se midió aquí en una sola posición de las
  ventanas.** La comparación de [Combinar o elegir](modelos.md#combinar-o-elegir), con
  ventanas de 24 semanas en las ocho posiciones, lo confirma: Ensamble baja entre un 1,1 %
  y un 3,6 % frente al de la 0.7.0 en todas.
- **Antofagasta fija el receso por establecimiento**: la tabla usa las fechas de la mayoría
  (2025 y 2026) y la ventana aproximada donde no se pudo confirmar (2024).

Lo reproduce `experiments/calendario_escolar.py`. Las fechas, sus fuentes y sus dudas están
en `src/urgencias_core/features/_data/` (la tabla y su `README`).

### Temperatura, lluvia y MP2,5: no mejoran

Las tres siguen el ciclo anual, que el Armónico ya explica. Lo que puede aportar un
regresor es la desviación: una semana más fría, más lluviosa o con más humo que lo usual
para esa época. Se midió en diciembre de 2026 con los mismos 40 hospitales y el mismo
backtest (36 ventanas de 4 semanas, tres inviernos, pérdida P80, prueba de signos por
hospital), para el total de atenciones, las causas respiratorias y los menores de 15 años.

- **Temperatura media y lluvia** de la comuna del hospital, por semana DEIS, de la API
  histórica de Open-Meteo (reanálisis ERA5, celdas de unos 25 km).
- **MP2,5** de una estación de SINCA (Ministerio del Medio Ambiente) en la ciudad del
  hospital, promedio semanal en logaritmo. 32 de los 40 hospitales tienen una estación que
  mide hoy.

Cada variable se probó de dos formas. La primera es la que un pronóstico real puede usar:
el valor publicado, con una o dos semanas de rezago, y lo usual para la semana en lo que
todavía no existe. La segunda es un techo: el valor de las mismas semanas que se
pronostican (`Oráculo`), que nadie tiene por adelantado. Si ni el techo mejora, no sirve
conseguir un pronóstico del tiempo.

Cada celda: cambio mediano de la pérdida P80 frente al Armónico · ventanas ganadas ·
hospitales que mejoran / empeoran / sin diferencia.

| Variante | Total | Respiratorias | Menores de 15 años |
|---|---|---|---|
| Temperatura, rezago 1 | −0,0 % · 51 % · 2 / 1 / 37 | +0,1 % · 49 % · 0 / 1 / 39 | −0,0 % · 51 % · 1 / 0 / 36 |
| Temperatura, rezago 2 | +0,2 % · 48 % · 0 / 1 / 39 | −0,1 % · 51 % · 0 / 2 / 38 | +0,1 % · 51 % · 1 / 0 / 36 |
| Temperatura y lluvia, rezago 1 | +0,1 % · 50 % · 3 / 2 / 35 | +0,7 % · 47 % · 0 / 3 / 37 | −0,2 % · 52 % · 1 / 0 / 36 |
| Temperatura, oráculo | +0,2 % · 48 % · 0 / 0 / 40 | +0,4 % · 47 % · 0 / 1 / 39 | +0,1 % · 50 % · 0 / 0 / 37 |
| Temperatura y lluvia, oráculo | +0,9 % · 49 % · 2 / 0 / 38 | +1,5 % · 44 % · 0 / 3 / 37 | −0,4 % · 50 % · 0 / 1 / 36 |
| MP2,5, rezago 1 | +0,8 % · 43 % · 2 / 9 / 21 | +0,6 % · 45 % · 1 / 3 / 28 | +0,6 % · 43 % · 0 / 4 / 25 |
| MP2,5, rezago 2 | +0,3 % · 43 % · 0 / 5 / 27 | +0,3 % · 45 % · 1 / 3 / 28 | +0,3 % · 45 % · 1 / 3 / 25 |
| MP2,5, oráculo | +0,2 % · 48 % · 1 / 1 / 30 | +0,3 % · 44 % · 0 / 1 / 31 | +0,0 % · 51 % · 0 / 0 / 29 |

En menores de 15 años quedan fuera los hospitales con menos de 50 atenciones semanales de
ese grupo.

**Ninguna mejora.** Todas ganan cerca de la mitad de las ventanas, que es lo que da el
azar, y los hospitales con veredicto `mejora` son a lo más tres de 40, los que se esperan
sin efecto alguno. En las ventanas de invierno tampoco: el cambio mediano queda entre
−0,8 % y +1,2 %. El MP2,5 con una semana de rezago empeora el total en 9 hospitales. Ni en
Coyhaique, Osorno o Temuco, donde el humo de leña multiplica el MP2,5 por diez en
invierno, el oráculo mejora las atenciones respiratorias.

**Por qué.** El efecto existe, pero es chico frente al error del pronóstico. Ajustado sobre
toda la serie, una semana 1 °C más cálida que lo usual trae un 0,7 % más de atenciones
totales y un 0,8 % más de respiratorias (mediana de los hospitales; el signo se invierte
dos semanas después), y 10 mm más de lluvia, un 0,7 % menos. La temperatura semanal se
desvía de lo usual 1,4 °C en una semana típica, así que mueve las atenciones cerca de un
1 %, cuando el error habitual a 4 semanas es varias veces mayor. El frío y el humo del
invierno ya están en el ciclo anual.

**Lo que esta medición no cubre.**

- **Es semanal.** Una ola de calor, un temporal o un episodio crítico de dos días pueden
  mover las atenciones de esos días sin que se note en la semana.
- **ERA5 no es una estación.** Suaviza el clima local, sobre todo en la costa y los valles.
- **El MP2,5 es el validado que SINCA entrega hoy**, que puede diferir del preliminar
  publicado en su momento, y una estación por ciudad.

No se agregó ninguna de las tres al paquete. Lo reproducen `experiments/temperatura.py` y
`experiments/mp25.py`, que descargan los datos (sin clave) y corren la comparación sobre
la copia semanal.

## Por qué un intervalo más angosto o más bajo puede ser peor

Al sumar un regresor, el P80 a veces baja y queda más cerca del valor central: el
intervalo se ve más angosto y el pronóstico, más preciso. Eso no basta para que sea mejor.
El P80 es el número de atenciones que no se debería superar en 4 de cada 5 semanas, y la
pérdida P80 mide qué tan bien puesto quedó. Cobra por cada atención de diferencia, pero no
igual:

- si lo real supera el P80 (faltaron), **0,8** por atención;
- si queda bajo el P80 (sobraron), **0,2** por atención.

Quedarse corto cuesta 4 veces más. Un ejemplo, con el P80 10 atenciones más abajo:

| | Real | P80 en 1.050 | P80 en 1.040 | Diferencia |
|---|---|---|---|---|
| Semana tranquila | 1.000 | sobran 50 → pérdida 10 | sobran 40 → pérdida 8 | −2, mejor |
| Semana cargada | 1.100 | faltan 50 → pérdida 40 | faltan 60 → pérdida 48 | +8, peor |

Bajar el P80 mejora un poco cada semana tranquila y empeora cuatro veces más cada semana
cargada. Con 4 semanas tranquilas y 1 cargada, queda igual (4 × 2 = 8): por eso el mejor P80
es el que se supera justo 1 de cada 5 semanas. Si lo real supera el P80 más bajo en más de 1
de cada 5 semanas, sale peor, aunque se vea más preciso. Es el principio de buscar el
intervalo más angosto *siempre que esté calibrado* (Gneiting, Balabdaoui y Raftery, 2007;
ver [Referencias](referencias.md)).

En los 40 hospitales evaluados, con datos al 31 de octubre de 2026, casi todos los
regresores angostan el intervalo: los feriados en 37 y la positividad viral en 35. Con los
feriados, la pérdida P80 bajó en 31 de esos 37; con la positividad viral, subió en 21 de
esos 35. Lo que decide no es el ancho, sino si lo real sigue quedando bajo el P80 4 de cada
5 semanas.

La demo lo muestra con el backtest real de cada uno de los 40 establecimientos evaluados.
Hay un gráfico con el P80 de cada ventana y lo que pasó, la cuenta semana a semana de la
ventana que elijas, y una tabla con el ancho, las semanas sobre el P80 y las dos partes de
la pérdida. En Python, `backtest(...).scores()` trae esas columnas para cada ventana:
`width_80` (P80 menos P50), `qloss_80_short` (la parte por quedarse corto) y
`qloss_80_excess` (la parte por pasarse); las dos suman `qloss_80`.

```python
from urgencias_core import backtest
from urgencias_core.models.registry import available_models

modelos = available_models()
dos = {m: modelos[m] for m in ("Armónico", "ArmónicoFeriados")}
corrida = backtest(semanal, dos, length=4, origins=36, step=4)
cols = ["width_80", "qloss_80_short", "qloss_80_excess", "qloss_80"]
print(corrida.scores().groupby("model")[cols].mean())
```

## Probarlo

**En la demo.** La sección 4 de cada establecimiento, "¿Mejora con información externa?",
tiene cuatro botones: Feriados, Feriados y vacaciones (con el calendario escolar de la
región del establecimiento), Virus respiratorios y Virus proyectados. Cada uno muestra un
gráfico que compara el Armónico solo (línea punteada) con el Armónico más ese regresor
(línea de color y su banda hasta P80), sin la calibración de intervalos, para que la única
diferencia sea el regresor. El texto bajo el gráfico dice cuánto cambian las próximas
cuatro semanas y, si el establecimiento está entre los 40 evaluados, el veredicto de su
backtest. En el gráfico y su detalle se ve qué supuso el modelo para cada semana: los
feriados o la positividad publicada o proyectada. Más abajo vienen la comparación en 36
ventanas y el backtest semana a semana (ver la sección anterior).

**En la terminal.**

```bash
urg-forecast pronosticar 24-105 -m ArmonicoFeriados -m Armonico   # pronóstico con y sin
urg-forecast comparar 24-105 -m ArmonicoFeriados                  # ¿mejora acá? 36 ventanas
urg-forecast comparar 24-105 -m ArmonicoCalendario                # con las vacaciones de su región
urg-forecast comparar 24-105 -m ArmonicoFeriados --posiciones 4   # veredicto que no depende de la semana
```

**En Python.** [`examples/04_regresor_externo.py`](https://github.com/nicoveraz/urg-forecast-core/blob/main/examples/04_regresor_externo.py)
compara las variantes en un establecimiento y grafica lo que supuso el modelo.

## Agregar uno propio

Un regresor propio se declara igual que los incluidos:

```python
import pandas as pd
from urgencias_core.eval.compare import compare_models
from urgencias_core.models.exogenous import HarmonicExogenous
from urgencias_core.models.harmonic import HarmonicRegression
from urgencias_core.regressors import Regressor

temperatura = Regressor(
    name="temperatura",
    load=lambda: pd.read_csv("temperatura_semanal.csv", parse_dates=["timestamp"]),
    columns=("temp_min",),        # una columna por variable
    report_delay_weeks=1,         # se publica con una semana de atraso
)
con_temp = lambda: HarmonicExogenous.from_regressor(
    temperatura, lag_weeks=0, future="forecast"
)
cmp = compare_models(semanal, ("Armónico", HarmonicRegression), ("ConTemp", con_temp))
print(cmp.text())
```

Antes de concluir que sirve:

- **Semanas DEIS.** `timestamp` es el lunes que cierra la semana (los 7 días que terminan
  ese lunes). Agrega tus datos diarios a esas semanas.
- **Un atraso realista.** Si en la práctica el dato llega tarde, decláralo. Si no, el
  backtest queda mejor de lo que el modelo puede rendir de verdad.
- **Muchos establecimientos, no uno.** Con 40 hospitales y un umbral de 5 %, unos dos
  saldrán "mejora" o "empeora" por azar. Un regresor útil mejora en muchos.
- **Lo que ya explica la estación.** Una variable que sube y baja cada año igual que las
  atenciones (la temperatura, por ejemplo) puede no agregar nada al ciclo anual.
- **Fechas exactas.** Una variable que marca las semanas equivocadas parece inútil aunque
  el efecto exista: pasó con las vacaciones escolares hasta que se usaron las fechas reales.
- **Documenta el resultado**, aunque sea negativo.

Si gana, se registra como modelo opcional en `models/registry.py` y se suma a
`available_regressors()` en `regressors.py`. Para pasar a los modelos por defecto tiene
que ganar también a 26 semanas, en establecimientos pequeños y dentro de Ensamble, como
el calendario escolar. Si la variable se conoce de antemano, `RegressorAdjusted.from_regressor(modelo, regresor)`
se la da también a los modelos que no aceptan regresores (ver
[El calendario en AutoARIMA y MSTL](#el-calendario-en-autoarima-y-mstl)). Dónde va cada cosa está en
[Arquitectura](arquitectura.md).
