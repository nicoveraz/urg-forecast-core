# Registro de cambios

Los cambios relevantes del proyecto se documentan aquí. El formato sigue
[Keep a Changelog](https://keepachangelog.com/es-ES/1.1.0/) y el proyecto usa
[Versionado Semántico](https://semver.org/lang/es/) (mientras esté en 0.x, la
API puede cambiar entre versiones menores).

## [Sin publicar]

### Cambiado

- **El resumen y la demo ya no sugieren `--calibrar` cuando el backtest sale corto.**
  Cuando lo real quedó bajo el P80 en menos del 65 % de las semanas del backtest, decían
  que era lo típico de un cambio de nivel y que `--calibrar` ensancharía las bandas. Se
  midió qué pasa después de un backtest así: el pronóstico siguiente queda bajo el P80 en
  el 80 % de las semanas en hospitales y en el 73 % en SAPU y SUR, y ensanchar en ese
  caso sube la pérdida P80 un 23 % y un 34 % (`docs/modelos.md`). Ahora dicen que con
  tres ventanas le pasa a cerca de uno de cada ocho establecimientos y que no anticipa
  el pronóstico siguiente. `--calibrar` sigue disponible y no cambia.

### Agregado

- **La demo muestra la cobertura del P80 en toda la red** junto a la del establecimiento
  (`cobertura` en `demo/indice.json`: semanas bajo el P80, establecimientos y cuántos
  quedaron cortos). Con datos al 7 de diciembre de 2026: 80,4 % de las semanas en 604
  establecimientos, 72 de ellos bajo 65 %.
- **Mediciones nuevas sobre los intervalos** (`experiments/calibracion.py`, cuyo resumen
  ahora termina con un diagnóstico): calibrar con los errores más recientes, incluidas
  las semanas ya observadas de las ventanas sin terminar, tampoco rinde, y corregir el
  nivel con el error de las últimas 16 semanas es lo peor de lo probado (+15,7 % de
  pérdida P80 en hospitales). La razón: el error de una ventana es de nivel y no anticipa
  el de la siguiente (correlación +0,02). Lo mismo en una muestra de 145 establecimientos
  de toda la red. Sin cambios en `run_forecast`.

## [0.8.0] - 2026-12-08

El modelo por defecto cambia: los tres miembros de Ensamble usan el calendario, así que
los pronósticos de todos los establecimientos cambian.

### Cambiado

- **Ensamble lleva el calendario en sus tres miembros.** Es la mediana de
  `AutoARIMACalendario`, `ArmónicoCalendario` y `MSTLCalendario`; antes solo el armónico
  conocía los feriados y las vacaciones escolares de la región. La pérdida P80 de Ensamble
  baja cerca de un 4 % más en hospitales (mejor en 31 de 39 a 26 semanas y en 37 de 40 a
  4), en SAPU y SUR (44 de 56) y en menores de 15 años (28 de 36), con la misma cobertura;
  en las atenciones respiratorias y en las demás series por causa no cambia, y en la de
  65 años y más queda hasta un 0,9 % peor (`docs/regresores.md`). En tres
  establecimientos de prueba el valor central de una semana cambió entre −8 % y +3 %, y el
  total de 26 semanas entre −0,3 % y −2,2 %. AutoARIMA y MSTL sin calendario se siguen
  midiendo en el backtest, que ahora muestra ocho modelos y tarda entre lo mismo y un
  50 % más por establecimiento; `ENSEMBLE_MEMBERS` y `REGIONAL_MODELS` cambian con ellos.
- **Los años posteriores a la tabla de fechas escolares repiten las del último año**, en
  las mismas semanas, en vez de usar ventanas fijas (receso del 12 al 26 de julio). Con la
  tabla atrasada un año, `ArmónicoCalendario` conserva así cerca de dos tercios de su
  mejora; con las ventanas fijas la perdía casi toda (`docs/regresores.md`).
  Hoy no cambia ningún pronóstico, porque la tabla llega a 2027.

### Agregado

- **`AutoARIMACalendario` y `MSTLCalendario`**, modelos por defecto, y
  **`RegressorAdjusted`** (`models/exogenous.py`), que le da regresores a cualquier modelo
  que no los acepta: estima su efecto con la regresión de `HarmonicExogenous`, lo resta de
  la historia y lo suma al pronóstico. `HarmonicExogenous` gana `fit_regression()` y
  `effect()`.
- **Mediciones nuevas**, con sus experimentos: el calendario en AutoARIMA y MSTL
  (`experiments/calendario_miembros.py`); cuánto se pierde cuando las fechas escolares de
  un año todavía no se publican (`experiments/calendario_conocido.py`); combinar o elegir
  con el Ensamble nuevo, en el total y en las siete series por causa o edad
  (`experiments/combinar_vs_elegir.py --calendario`): Ensamble rinde igual o más que elegir
  en todas; y calibraciones que también angostan (`experiments/calibracion.py`): ninguna
  estimada con un solo establecimiento rinde más que no calibrar. Las tablas están en
  `docs/modelos.md` y `docs/regresores.md`.
- **`compare_models` y `urg-forecast comparar` muestran el tamaño del cambio con su
  intervalo.** Junto al veredicto entregan un intervalo de 95 % de confianza para el cambio
  mediano de la pérdida por ventana (`Comparison.interval()`, columnas `ic_bajo` e
  `ic_alto` de `summary()`, y el texto de `text()`). Es el espejo de la prueba de signos:
  deja fuera el cero exactamente cuando el veredicto es `mejora` o `empeora`. La demo lo
  muestra en cada tarjeta de la sección de regresores.
- **Un veredicto que no depende de la semana en que se corre:** `positions` en
  `compare_models` y `compare_many`, `--posiciones` en `urg-forecast comparar`. Repite la
  comparación corriendo las ventanas 1, 2... semanas hacia atrás y combina los resultados
  (dos veces la mediana de los valores p). Tarda tantas veces más como posiciones.
- `median_interval` en `urgencias_core.eval.compare`: intervalo de confianza de una
  mediana, sin suponer una distribución.
- **La demo muestra también las atenciones respiratorias y las de menores de 15 años.**
  Bajo el nombre del establecimiento hay un selector de serie; el análisis, el pronóstico,
  el backtest y los comandos para reproducirlo (`--serie`) cambian con él, y el enlace
  guarda la serie (`#24-105/respiratorias`). Aparece en los establecimientos con al menos
  10 atenciones semanales en esa serie. La comparación con información externa sigue
  siendo solo del total. El flujo semanal calcula tres pronósticos por establecimiento y
  reparte ese paso en ocho trabajos en vez de cuatro.

## [0.7.0] - 2026-12-08

El modelo por defecto cambia: Ensamble usa los feriados y las vacaciones escolares de la
región del establecimiento. Los pronósticos de todos los establecimientos cambian, poco en
la mayoría.

### Cambiado

- **Ensamble, el modelo que pronostica por defecto, usa el calendario.** Su miembro
  armónico pasa a ser `ArmónicoCalendario`: el Armónico con los feriados, los interferiados
  y las vacaciones escolares de la región del establecimiento. Frente al Ensamble anterior,
  la pérdida P80 a 26 semanas baja un 1,6 % en los 40 hospitales con más atenciones, un
  0,9 % en SAPU y SUR y un 3,0 % en las atenciones de menores de 15 años, con la misma
  cobertura (`docs/regresores.md`). **Los pronósticos cambian** respecto de la 0.6.1, poco
  en la mayoría de los establecimientos.
- `ArmónicoCalendario` pasa de opcional a modelo por defecto: se mide en cada backtest,
  junto al Armónico solo, que queda como referencia y ya no es miembro de Ensamble. El
  backtest por defecto tiene una fila más.
- `urg-forecast pronosticar` busca la región del establecimiento en la copia semanal
  también cuando no se indica `-m`. Si no la encuentra (sin conexión, establecimiento
  fuera de la lista), usa el calendario escolar que comparte la mayoría de las regiones y
  lo dice.
- `extra_models()` ya no recibe `region` ni incluye `ArmónicoCalendario`, y
  `needs_region(None)` es verdadero, porque los modelos por defecto usan la región.
- **El flujo semanal de datos reparte los establecimientos entre trabajos en paralelo.**
  Los pronósticos de la demo y la comparación de regresores se calculan en cuatro partes
  cada uno (`scripts/construir_datos.py --parte K/N`) y un trabajo final las junta
  (`juntar`) y publica. Una corrida completa pasó de 93 a unos 26 minutos, con los mismos
  resultados. Si falla una parte de los pronósticos no se publica nada; si falla una de
  los regresores, se publica sin ese ejemplo, como antes. Al lanzarlo a mano se puede
  desmarcar `publicar` para probarlo sin tocar la rama `datos`.

### Agregado

- `run_forecast(..., region=)` y `default_models(region=)`: la región del establecimiento,
  escrita de cualquier forma usual, para el calendario escolar de los modelos por defecto.
- Aviso cuando la tabla de fechas escolares del paquete quedó atrás (el año en curso no
  está en ella) y se están usando fechas aproximadas.

### Corregido

- En el sitio, los enlaces a secciones de otra página con tilde o eñe en el título no se
  reescribían.

## [0.6.1] - 2026-12-08

No cambia el código del paquete: trae el snapshot al día, mediciones nuevas y correcciones
a la documentación y a la demo.

### Agregado

- **Las vacaciones escolares en la demo.** La sección "¿Mejora con información externa?"
  suma el botón "Feriados y vacaciones" (`ArmónicoCalendario`), con el calendario escolar
  oficial de la región de cada establecimiento: el pronóstico con y sin él, las semanas
  sin clases marcadas en el gráfico y su veredicto en el backtest, junto a los feriados y
  la circulación viral.
- **El calendario escolar, medido donde faltaba.** A 26 semanas, `ArmónicoCalendario` baja
  la pérdida P80 del Armónico un 7,3 % en los hospitales (mejor en 37 de 39), un 3,4 % en
  una muestra de SAPU y SUR y un 13,9 % en las atenciones de menores de 15 años. Dentro de
  Ensamble, en el lugar del Armónico, la mejora es de 1,6 %, 0,9 % y 3,0 %, sin cambiar la
  cobertura. Sigue siendo opcional: la hoja de ruta dice qué falta para que sea el modelo
  por defecto. Lo reproduce `experiments/calendario_ensamble.py`.
- **Ensamble, confirmado en las series respiratoria y pediátrica y en las ocho posiciones
  de las ventanas.** Con el total y con menores de 15 años le gana a elegir un modelo y a
  cada modelo fijo; con las atenciones respiratorias empata con el Armónico. Frente a
  elegir, la ventaja en pérdida P80 va de 0,0 % a −4,9 % según la posición (la
  documentada era −7,4 %); en WIS, de −6,6 % a −9,9 %. `docs/modelos.md` trae las tablas.
- **Experimentos por serie y por posición.** `experiments/calendario_escolar.py` y
  `experiments/combinar_vs_elegir.py` aceptan `--serie`, y el segundo, `--quitar`.
  `experiments/veredicto_estable.py` compara la prueba de signos con Wilcoxon, una prueba
  t y la combinación de las cuatro posiciones: ninguna da un veredicto estable por
  establecimiento, así que `compare_models` no cambia.

### Cambiado

- **El snapshot incluido trae datos hasta el 7 de diciembre de 2026** (antes, hasta el 31
  de octubre). Es el que usan `--offline`, las pruebas y los ejemplos.
- **La demo avisa que el veredicto de un establecimiento es una señal débil**: con 36
  ventanas, una más o una menos cambia la etiqueta de una semana a otra. El botón de
  feriados y vacaciones ya no usa el color de la línea del VRS.
- **El veredicto por hospital del calendario escolar depende de dónde caen las ventanas.**
  La medición de la 0.6.0 (mejora en 23 de 40 hospitales) se repitió en las cuatro
  posiciones posibles de las ventanas: la pérdida P80 baja entre un 9,4 % y un 11,6 % en
  todas y ningún hospital empeora, pero los hospitales con veredicto `mejora` van de 11 a
  22 (con los feriados, de 6 a 21). `docs/regresores.md` lo explica y la hoja de ruta
  suma el pendiente. `experiments/calendario_escolar.py` acepta `--quitar` y
  `--variantes` para reproducirlo.
- **El flujo semanal de datos tiene 180 minutos en vez de 120.** La corrida del 7 de
  diciembre de 2026 tardó 93: sumar las vacaciones escolares a la demo agregó un modelo a
  los dos pasos más largos. Si el flujo pasa el límite, esa semana no se publica la copia.
- **El flujo semanal de datos publicó la copia mientras el certificado del DEIS estuvo
  vencido.** `repositoriodeis.minsal.cl` entregó un certificado TLS vencido entre el 5 y el
  7 de diciembre de 2026. Ese día el flujo `datos` usó un paso temporal que aceptaba ese
  certificado, y ningún otro, por su clave pública; el DEIS lo renovó y el paso se quitó.
  El paquete nunca dejó de verificar el certificado.
- **La medición de temperatura, lluvia y MP2,5 se repitió con el invierno de 2026** en las
  series respiratoria y pediátrica, que en la 0.6.0 llegaban a diciembre de 2025. El
  resultado no cambia: ninguna mejora el pronóstico. `docs/regresores.md` trae la tabla
  con 36 ventanas para las tres series.

## [0.6.0] - 2026-12-07

Las vacaciones escolares pasan a usar las fechas oficiales de cada región, y con ellas sí
mejoran el pronóstico. La copia semanal suma series por causa y grupo de edad, que el
comando lee con `--serie`. Temperatura, lluvia y MP2,5 se midieron como regresores y no
mejoran.

### Cambiado

- **Las vacaciones escolares usan las fechas oficiales de cada región**, no una ventana
  fija. `calendar_features`, `weekly_calendar` y `regressors.calendar()` leen el receso de
  invierno y el inicio y término de clases de 2022 a 2027 de las resoluciones de cada
  Secretaría Regional Ministerial de Educación (`features.calendar.school_calendar()`). La
  ventana anterior (12 al 26 de julio) no coincidió con el receso real de la mayoría de las
  regiones en 2024, 2025 ni 2026. Para otros años se mantienen las ventanas aproximadas;
  `CalendarConfig(exact_school_dates=False)` las usa siempre, como antes.
- **`ArmónicoCalendario` usa el calendario escolar de la región del establecimiento** en
  `pronosticar`, `demo` y `comparar`. Con las fechas reales baja la pérdida P80 un 10,7 %
  frente al Armónico (mediana de 40 hospitales; mejora en 23 y no empeora en ninguno) y un
  7,8 % frente a `ArmónicoFeriados`; con las aproximadas no agregaba nada. Ver
  `docs/regresores.md` y `experiments/calendario_escolar.py`.

### Agregado

- **Series por causa y edad en la copia semanal.** La rama `datos` suma
  `diario_series.parquet`, con siete series por establecimiento y día: `respiratorias`,
  `circulatorias`, `traumatismos`, `transito`, `pediatricas` (menores de 15 años),
  `respiratorias_pediatricas` y `mayores` (65 años y más). `--serie` en `pronosticar`,
  `analizar` y `comparar`, y `load_deis(..., serie=...)`, las usan en vez del total, sin
  descargar los archivos completos del DEIS. Las causas se eligen por `IdCausa`, porque
  las glosas cambiaron en 2025. `diario.parquet` no cambia. Las series quedan disponibles
  con la primera actualización semanal de datos posterior a esta versión.
- **Temperatura, lluvia y MP2,5, medidas como regresores: no mejoran.**
  `experiments/temperatura.py` (Open-Meteo, reanálisis ERA5) y `experiments/mp25.py`
  (SINCA) las comparan con el Armónico en 40 hospitales, para el total, las causas
  respiratorias y los menores de 15 años. Ninguna baja la pérdida P80, ni conociendo su
  valor futuro. El resultado y sus límites están en `docs/regresores.md`. No se agregan al
  paquete.
- `CalendarConfig(region=...)`, `regressors.calendar(region=...)` y
  `resolve_models(names, region=...)` (también `available_models` y `extra_models`) para
  elegir la región; sin ella se usa el calendario que comparte la mayoría de las regiones.
  `features.calendar.school_region()` reconoce el nombre de la región como lo escribe el
  DEIS.

### Corregido

- **La copia semanal ya no se publica incompleta.** Si un año del DEIS no se podía descargar
  o leer, `build_mirror` lo omitía con una advertencia y el flujo semanal publicaba igual:
  la copia y la demo habrían terminado uno o dos años antes sin que nada fallara. Ahora
  lanza `IncompleteMirror` y no escribe nada, así que el flujo se detiene y queda la copia
  de la semana anterior. Solo puede faltar el año más reciente cuando el DEIS todavía no lo
  publica (un 404, como a comienzos de enero).

## [0.5.0] - 2026-11-02

El pronóstico por defecto cambia según lo que se midió en 40 hospitales: Ensamble en vez de
elegir un modelo por establecimiento, y sin calibrar los intervalos. Elegir el criterio,
las ventanas del backtest y las referencias de cada método quedan documentados.

### Cambiado

- **Ensamble pronostica por defecto, en vez de elegir un modelo por establecimiento.**
  `run_forecast`, `pronosticar` y la demo usan `Ensamble` (la mediana de AutoARIMA, Armónico
  y MSTL), que pasa a `default_models()`; los otros cuatro siguen en el backtest como
  referencia. En 40 hospitales y 11 fechas, usar siempre Ensamble bajó la pérdida P80 un
  7,4 % frente a elegir (mediana; mejor en 29 de 40) y el WIS un 9,3 % (mejor en 33 de 40);
  ver `docs/modelos.md` ("Combinar o elegir") y `experiments/combinar_vs_elegir.py`. Para
  elegir como antes: `--criterio p80` o `select_by="qloss_80"`. Con `-m` sin Ensamble, se
  usa el de menor pérdida P80, como antes. `ForecastResult.select_by` es `None` cuando no se
  eligió.
- **La calibración de intervalos queda desactivada por defecto** (`calibrate=False`): en
  esa misma medición empeoró la pérdida P80 en 30 de 38 hospitales. `--calibrar` la activa;
  `--sin-calibrar` se sigue aceptando y no hace nada. El resumen sugiere `--calibrar` cuando
  el P80 cubrió mucho menos del 80 % de las semanas del backtest.
- **El backtest no ajusta dos veces los miembros de un ensamble**: un
  `partial(MedianEnsemble, miembros)` cuyos miembros están en el mismo backtest se combina
  desde sus pronósticos (`median_of`), con el mismo resultado. Por eso medir Ensamble junto a
  los otros cuatro cuesta casi lo mismo que antes.

### Agregado

- **La demo avanza de lo más simple a lo más detallado**, en cinco secciones numeradas y
  con un índice al inicio: cómo ha sido la demanda, qué se espera, qué tan confiable es,
  si mejora con información externa, y cómo reproducirlo (con la receta para un regresor
  propio).
- **Regresores interactivos en la demo.** En la sección "¿Mejora con información
  externa?", botones para agregar al pronóstico los feriados o la circulación viral (con
  promedio histórico o proyectada) y comparar el Armónico con y sin ese regresor, con lo
  que el modelo supuso para cada semana y el veredicto del backtest cuando existe.
- **El criterio para elegir el modelo es configurable.** `run_forecast(select_by=...)`,
  `compare_models(metric=...)` y `--criterio` en `pronosticar`, `demo` y `comparar` aceptan
  la pérdida en P50, P80 (por defecto, sin cambios), P90 o P95, el promedio de P50 a P95
  (`qloss_mean`, nueva columna de `score()`) o el MAE; `select_by` también acepta una
  función de la tabla del backtest, que ahora trae `coverage_80`. `docs/modelos.md` explica
  cómo elegirlo según cuánto cuesta quedarse corto.
- **`--ventanas` y `--paso` en `pronosticar` y `demo`**: cuántas ventanas del backtest
  eligen el modelo y calibran los intervalos (3 y 8 semanas por defecto, sin cambios;
  `origins` y `step` en `run_forecast`). `docs/modelos.md` explica qué implican 3 ventanas y
  mide si más ayudan en 40 hospitales: con 6 o 9 la elección es más estable, pero no mejor.
  También documenta cuánto cambia la elección con el criterio. Lo reproduce
  `experiments/ventanas_backtest.py`.
- **Página de referencias** (`docs/referencias.md`, en el sitio): la literatura detrás de
  cada decisión de método (modelos, backtest, pérdida por cuantil, calibración, WIS,
  variables externas), con DOI verificado y dónde se usa cada una. Las páginas de modelos,
  regresores, selección de modelos y arquitectura la citan.
- **WIS como criterio** (`--criterio wis`, `select_by="wis"`, `metric="wis"`): el puntaje
  de intervalos ponderado (Bracher y otros, 2021) que usan FluSight y el COVID-19 Forecast
  Hub, sobre P5, P10, P20, P50, P80, P90 y P95. Los modelos producen los cuantiles que pide
  el horizonte, también los de abajo de la mediana; la calibración ensancha también las
  bandas de abajo; `score()` agrega `wis` (vacío si faltan cuantiles) y `run_forecast`,
  `quantiles`. En la demo, la sección "Qué tan confiable es" muestra qué modelo elegiría
  cada criterio y agrega `--criterio` al comando para reproducirlo.
- **Una sola página para desarrolladores.** "API y recetas" y "Para desarrolladores (API)"
  se unen: la referencia de cada función y, al final, las recetas para agregar un modelo o
  un regresor propio (desde la sección "Extender" del README). `/extender/` redirige ahí.
- **Página "Para desarrolladores"** en el sitio: cada función pública, con su
  explicación y parámetros a la izquierda y, a la derecha, un ejemplo y su salida real,
  ejecutados con el snapshot incluido (`scripts/construir_api.py`). Un test ejecuta los
  ejemplos y avisa si una firma documentada cambió sin regenerar la página.
- **Códigos de establecimiento explicados** (Uso y demo): las formas `SS-NNN`, `1SSNNN` y
  el código de 6 dígitos, los prefijos por Servicio de Salud y los tipos (Hospital, SAPU,
  SAR, SUR).
- **Demo más clara y reproducible:** cómo leer P50/P80/P95, qué es el backtest y cuánto se
  ensancharon las bandas; el comando de reproducción fija la versión del paquete y dice con
  qué datos se calculó, y hay una versión en Python.
- **El snapshot incluido se regenera antes de cada versión.** El workflow `snapshot`
  (manual) lo reconstruye desde los archivos del DEIS con `scripts/construir_snapshot.py`,
  regenera la página para desarrolladores, corre los tests y deja una rama para revisar en
  un PR. El script se niega a escribir un snapshot que pierda datos, y `publish` avisa si
  el snapshot tiene más de 90 días.
- **Por qué un intervalo más angosto o más bajo puede ser peor** (demo y Regresores). Para
  los 40 establecimientos evaluados, el backtest del regresor ventana por ventana: el P80
  de cada modelo frente a lo que pasó, la cuenta semana a semana de la pérdida P80
  (0,8 por atención sobre el P80, 0,2 bajo él) y una tabla con el ancho del intervalo, las
  semanas sobre el P80 y las dos partes de la pérdida.
- **Explicaciones más claras en la demo.** El P80 y la pérdida P80 se explican paso a paso
  (qué es el P80, en la sección del pronóstico; cómo se cobra, en la de confiabilidad; un
  ejemplo con una semana tranquila y una cargada, en la de regresores). La comparación de
  regresores muestra uno a la vez, en barras verdes (se equivocó menos) o rojas (más), y
  sus tarjetas lo seleccionan.
- `score()` (y `Backtest.scores()`) separa la pérdida P80 en `qloss_80_short` y
  `qloss_80_excess` y agrega el ancho `width_80`. `compare_scores()` compara modelos desde
  una corrida de `backtest` ya hecha.
- **Hoja de ruta revisada:** sin los puntos ya resueltos (backtest con varias ventanas,
  variables exógenas, análisis), ordenada por impacto, con por qué importa cada punto,
  por dónde empezar y cuáles sirven como primera contribución.
- **Página "Regresores"** (`docs/regresores.md`, en el sitio bajo Modelos): cómo se
  agregan sin hacer trampa, los incluidos, qué mostraron con datos reales, cómo probarlos
  y cómo sumar uno propio.

### Corregido

- La tabla del backtest conserva la columna MAPE aunque todas las semanas evaluadas tengan
  cero atenciones (un servicio que dejó de reportar); antes se perdía y la generación de la
  demo fallaba.
- Los gráficos de la demo a veces no mostraban las fechas del eje horizontal (dependía del
  día del mes en que empezaba la serie).

### Eliminado

- Las rutas obsoletas desde 0.4: `urgencias_core.pipeline`, `urgencias_core.eval.baselines`
  y `run_harness` (con `HarnessReport`). Usa `urgencias_core.data.series`,
  `urgencias_core.models.registry`, `urgencias_core.forecast` y
  `urgencias_core.eval.calibration` (o los nombres de `urgencias_core`), y `backtest` o
  `compare_models` en vez de `run_harness`.

## [0.4.0] - 2026-11-01

La base se ordena en torno a su objetivo: analizar y proyectar las atenciones de urgencia,
con ejemplos que se pueden ejecutar y una forma estándar de agregar módulos.

### Agregado

- **Análisis descriptivo de la demanda** (`urgencias_core.analysis` y el comando
  `urg-forecast analizar`): resumen por año (comparando las mismas semanas del año
  anterior, así un año incompleto no engaña), nivel de 52 semanas y su cambio, año típico
  con cada semana frente al nivel de su propio año (sin confundir crecimiento con
  estación), comparación interanual de 4 semanas, semanas pico y día de la semana.
  Escribe `analisis.txt`, `analisis.png` y las tablas en CSV. La demo tiene una sección
  "Cómo ha sido la demanda".
- **Forma estándar de agregar un regresor y medir si sirve.** Un `Regressor`
  (`urgencias_core.regressors`) es una tabla semanal más las reglas de su fuente: atraso
  de publicación y si el futuro se conoce. `HarmonicExogenous.from_regressor` lo suma al
  Armónico usando en cada ventana solo lo ya publicado, y rellena lo que falta con el
  promedio histórico o con una proyección de la propia serie. `compare_models` y el
  comando `urg-forecast comparar` lo comparan con el Armónico en 36 ventanas, con prueba
  de signos, invierno aparte y un veredicto por establecimiento.
- **Dos regresores incluidos, con resultados opuestos.** `calendar()`: feriados,
  interferiados y vacaciones escolares por semana DEIS
  (`features.calendar.weekly_calendar`); con solo los feriados (`ArmónicoFeriados`), la
  pérdida P80 baja en 39 de los 40 hospitales con más atenciones y la mejora es
  significativa en 19. `flunet()`: positividad nacional de influenza y VRS de la OMS,
  copiada cada semana a la rama `datos`; no mejora el total de atenciones
  (`ArmónicoFluNet`, `ArmónicoFluNetProy`). Ambos siguen siendo opcionales. La demo
  compara los tres modelos en los 40 hospitales. Modelo opcional nuevo:
  `ArmónicoCalendario`. La idea de FluNet llegó como sugerencia en LinkedIn.
- **Ejemplos ejecutables** en `examples/` (pronóstico, backtest, modelo propio, regresor
  externo y análisis), probados en la CI, y `docs/arquitectura.md`: el alcance, los
  contratos y dónde va cada cosa nueva. Ambos tienen página en el sitio, bajo "Extender".
- Sección Comunidad en el sitio: cómo contribuir, código de conducta y seguridad. El
  código de conducta ahora está en español.

### Cambiado

- **El paquete se ordena por pregunta.** `pipeline.py` se dividió en
  `data/series.py` (`load_deis`, `weekly_series`), `models/registry.py` (nombres de
  modelos), `forecast.py` (`run_forecast`) y `eval/calibration.py`. Los modelos base
  (`SeasonalNaiveBaseline`, `auto_arima`, …) pasaron de `eval/baselines.py` a
  `models/baselines.py`. Las rutas antiguas siguen funcionando con un aviso
  (`DeprecationWarning`) y se eliminan en 0.5. Las funciones de uso común se importan
  directo desde `urgencias_core`.
- **Un solo motor de backtest** (`urgencias_core.eval.backtest`): `run_forecast` y
  `compare_models` lo usan; antes cada uno tenía su propio ciclo. Los resultados no
  cambian. `ArmónicoFeriados` ahora usa el regresor de calendario, con resultados
  idénticos.

### Obsoleto

- `run_harness` (un único holdout): usa `backtest` o `compare_models`. Se elimina en 0.5.
- Las rutas `urgencias_core.pipeline` y `urgencias_core.eval.baselines`: se eliminan en
  0.5.

## [0.3.0] - 2026-10-06

### Agregado

- **Copia semanal de los datos en el repositorio.** Un workflow (`datos.yml`)
  descarga el DEIS una vez por semana y publica en la rama `datos` los totales
  diarios de todos los establecimientos (`diario.parquet`), su listado con tipo,
  región, comuna y servicio de salud (`establecimientos.csv`) y `meta.json`.
  Módulo `urgencias_core.data.mirror`.
- **Demo en el sitio**
  (<https://nicoveraz.github.io/urg-forecast-core/demo/>): buscar un
  establecimiento público por nombre, comuna, tipo o región y ver su pronóstico,
  con gráfico interactivo, cifras clave, backtest y el comando para
  reproducirlo. Los pronósticos se precalculan cada semana
  (`scripts/construir_datos.py`).
- `--fuente repo|deis` en `demo`, `buscar` y `pronosticar`.
- Sitio de documentación en español en
  <https://nicoveraz.github.io/urg-forecast-core/> (Astro Starlight en
  `sitio/`, publicado desde `main` con `.github/workflows/docs.yml`). Sus
  páginas se generan del README, de `docs/` y de este registro, así que no hay
  contenido duplicado. Incluye un ejemplo paso a paso para agregar un modelo y
  una instrucción lista para pedirle a una IA que extienda la herramienta.
- Enlace `Documentation` en los metadatos de PyPI.

### Cambiado

- **Por defecto los datos se leen de la copia del repositorio**, no del DEIS:
  unos pocos MB en vez de cientos por año, y sin cargar el servidor del DEIS.
  `--fuente deis` mantiene la descarga directa.
- `buscar` es instantáneo y filtra también por tipo, comuna, región y servicio
  de salud.

## [0.2.0] - 2026-10-06

El alcance se acota a una sola tarea: pronóstico semanal de atenciones de
urgencia con datos públicos del DEIS MINSAL, como base para construir encima.
**Rompe compatibilidad:** fija `urg-forecast-core<0.2` si dependes de los
módulos eliminados.

### Agregado

- Comando `urg-forecast` con `demo`, `buscar` (código DEIS de un
  establecimiento), `pronosticar` (backtest y pronóstico para cualquier
  establecimiento) y `modelos` (lista de modelos). Imprime un resumen con tablas
  ASCII y guarda CSV y figuras en una carpeta por establecimiento.
- Horizonte configurable: `-H 12`, `12s` (semanas) o `6m` (meses).
- Backtest con varias ventanas: tres, tan largas como el horizonte (máximo 26
  semanas) y separadas por 8 semanas; se usa el modelo con menor pérdida por
  cuantil P80 promedio. Los modelos que fallan se omiten y se informan.
- Modelos por defecto: SeasonalNaive (referencia), AutoARIMA, Armónico
  (`HarmonicRegression`: tendencia + términos de Fourier anuales + ARIMA en los
  residuos) y MSTL, elegidos a partir de una comparación con datos DEIS en vivo
  de siete hospitales (`docs/seleccion-de-modelos.md`,
  `experiments/model_comparison.py`).
- Modelos extra para experimentar, con `-m`: TBATS, Theta, Ensamble
  (`MedianEnsemble`, mediana por cuantil) y ArmónicoFeriados (feriados chilenos
  en día hábil como covariable, `holidays_per_week`). Documentados en
  `docs/modelos.md`.
- `-m/--modelo` (repetible): modelos incluidos o uno propio como `modulo:Clase`
  importable desde la carpeta actual (`pipeline.resolve_models`). Los nombres
  no distinguen mayúsculas ni tildes.
- Calibración de intervalos: las bandas del pronóstico se ensanchan según el
  error del backtest del modelo elegido cuando ahí resultaron estrechas
  (`pipeline.calibration_factors`, `apply_calibration`); `--sin-calibrar` lo
  desactiva.
- `urg-forecast demo` descarga los datos DEIS más recientes y usa el snapshot
  incluido si no hay conexión; el resumen indica la fuente y avisa si los datos
  tienen más de cuatro semanas.
- `urgencias_core.pipeline` (`load_deis`, `weekly_series`, `run_forecast`,
  `parse_horizon`) y `urgencias_core.report`.
- `data.deis.facility_code_variants`, `facilities_in_file`, `list_facilities` y
  `deis_reachable`. Los códigos se aceptan como `24-105` o `124105`.
- `HarnessReport.predictions`: predicciones de cada modelo en el holdout.
- `--cache CARPETA` en todos los subcomandos y la variable de entorno
  `URG_FORECAST_CACHE` para elegir dónde se guardan los ZIP del DEIS (por
  defecto sigue siendo `./data/external/deis_cache`, relativo a la carpeta
  actual); `load_deis` suma el argumento `cache_dir`.
- `--help` por subcomando con ejemplos, un "flujo típico" y los códigos de
  salida en la ayuda general, y una nota de alcance en cada pantalla de ayuda.

### Cambiado

- Documentación primero en español: `README.md` en español y `README.en.md`
  como traducción; `CONTRIBUTING.md`, `SECURITY.md`, este registro y las
  plantillas de issues en español.
- Una sola instalación, sin extras: statsforecast, httpx, matplotlib y tabulate
  pasan a ser dependencias base; pydantic ya no se necesita.
- El archivo DEIS del año anterior se vuelve a descargar semanalmente hasta
  marzo, porque el DEIS lo sigue corrigiendo.
- AutoARIMA usa por defecto una búsqueda acotada (~1 s en vez de ~20 s por
  ajuste con estacionalidad de 52 semanas).
- Se muestra el nombre más reciente del establecimiento; los años DEIS omitidos
  generan mensajes breves en español.
- `--version` usa la acción estándar de argparse; las pantallas de ayuda están
  completamente en español (títulos de sección y `-h`).
- Los README incluyen una referencia de comandos (opciones, caché, códigos de
  salida) y la sección "Una base, no un producto" con lo que conviene revisar
  antes de usar un pronóstico.
- Estado en PyPI: `3 - Alpha`.

### Eliminado

Salen de este repositorio:

- AutoETS de la comparación por defecto: con periodo de 52 semanas statsforecast
  descarta su estacionalidad y el pronóstico queda plano.
- Carga de datos por atención y serie horaria de ocupación (`data.loader`,
  `data.timeseries`) y el fixture sintético.
- Simulación Monte Carlo de censo (`simulation`).
- Dashboard de referencia (`server`) y su archivo de configuración.
- Modelo LightGBM por cuantiles (`models.lgb_quantile`) y cliente Open-Meteo
  (`features.weather`).
- Comandos `urgencias-demo-synthetic`, `urgencias-demo-deis` y
  `urgencias-server`, el paquete `demos` y la carpeta `scripts/`.
- Extras opcionales (`models`, `viz`, `server`, `fetch`, `all`).
- Borradores de artículos en `paper/` y `docs/decisions.md`.

## [0.1.0] - 2026-07-20

Primera versión pública: el pipeline de referencia empaquetado para `pip install`.

### Agregado

- Librería base: de atenciones a serie horaria de ocupación (suma acumulada de
  eventos), variables de calendario chileno, muestreo empírico de estadía,
  simulación Monte Carlo de ocupación, protocolo `Forecaster`, modelos
  seasonal-naive / statsforecast / LightGBM por cuantiles y arnés de evaluación.
- Cliente DEIS MINSAL *Atenciones de Urgencia* con snapshot offline incluido en
  el paquete.
- Servidor de referencia mínimo en FastAPI con gráficos generados en el servidor.
- Comandos de consola: `urgencias-demo-synthetic`, `urgencias-demo-deis`,
  `urgencias-server`.
- Extras opcionales: `models`, `viz`, `server`, `fetch`, `all`. La instalación
  base incluye solo pandas/numpy/pyarrow/holidays/pydantic; los módulos que
  necesitan un extra dan un error que indica cuál instalar.
- Marcador `py.typed`, metadatos de PyPI y datos de demostración incluidos, para
  que el servidor y los demos funcionen desde el wheel instalado.
- CI: lint, tests en Python 3.11/3.12, build + `twine check` y prueba de
  instalación base.

### Corregido

- El fixture por defecto del servidor se resolvía con una ruta relativa al
  repositorio (`parents[3]`) que salía de `site-packages` en un wheel
  instalado; ahora se resuelve con `importlib.resources`.
- La agregación semanal DEIS (`demos.deis._to_weekly`) ahora descarta semanas
  incompletas en ambos extremos de la serie. Una última semana con un día
  faltante (rezago de reporte) se conservaba y aparecía como una caída falsa al
  final que contaminaba el backtest.

### Cambiado

- Formato unificado con `ruff format` (se dejó black).

[Sin publicar]: https://github.com/nicoveraz/urg-forecast-core/compare/v0.8.0...HEAD
[0.8.0]: https://github.com/nicoveraz/urg-forecast-core/compare/v0.7.0...v0.8.0
[0.7.0]: https://github.com/nicoveraz/urg-forecast-core/compare/v0.6.1...v0.7.0
[0.6.1]: https://github.com/nicoveraz/urg-forecast-core/compare/v0.6.0...v0.6.1
[0.6.0]: https://github.com/nicoveraz/urg-forecast-core/compare/v0.5.0...v0.6.0
[0.5.0]: https://github.com/nicoveraz/urg-forecast-core/compare/v0.4.0...v0.5.0
[0.4.0]: https://github.com/nicoveraz/urg-forecast-core/compare/v0.3.0...v0.4.0
[0.3.0]: https://github.com/nicoveraz/urg-forecast-core/compare/v0.2.0...v0.3.0
[0.2.0]: https://github.com/nicoveraz/urg-forecast-core/compare/v0.1.0...v0.2.0
[0.1.0]: https://github.com/nicoveraz/urg-forecast-core/releases/tag/v0.1.0
