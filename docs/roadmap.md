# Hoja de ruta

Lo que falta, ordenado por impacto dentro de cada área. Cada punto dice por qué importa y
por dónde empezar; los marcados como **primera contribución** son acotados y no requieren
conocer todo el paquete. Dónde va cada cosa está en [Arquitectura](arquitectura.md).

## Datos

- **Más series en la copia semanal.** La rama `datos` trae el total diario y siete series
  por causa o edad (`--serie`: respiratorias, circulatorias, traumatismos, tránsito,
  menores de 15 años, respiratorias en menores de 15 y 65 años y más). Faltan en la demo,
  que solo muestra el total, y falta decidir si se agregan otras (salud mental, causas
  respiratorias específicas como influenza o neumonía). Cada serie nueva es una línea en
  `MIRROR_SERIES` (`data/mirror.py`), por `IdCausa` y columnas de edad.
- **Medir los modelos en las otras series.** Ensamble se eligió con el total de atenciones
  y ya se confirmó en las atenciones respiratorias y en las de menores de 15 años (ver
  [Combinar o elegir](modelos.md#combinar-o-elegir)). Falta repetirlo en las demás series
  (circulatorias, traumatismos, tránsito, 65 años y más) y en establecimientos pequeños,
  donde las series por causa tienen pocas atenciones por semana.
- **Historia anterior a la pandemia.** La copia semanal parte en 2021 y 2020–2021 se
  excluyen, así que los modelos entrenan con unos cuatro años y medio. Más temporadas darían
  backtests más confiables y un año típico más estable. Los archivos DEIS 2017–2019 vienen
  como `.xlsx` + `.mdb` dentro del ZIP anual y el lector actual los salta con una
  advertencia. Hay que leer ese formato y revisar los años anteriores. Dónde:
  `data/deis.py` (`load_year`).
- **Archivo DEIS 2020.** Tiene una cabecera corrupta en la fuente. Como 2020 se excluye por
  la pandemia, el valor es bajo.

## Análisis

- **Por causa y grupo de edad.** `analizar --serie respiratorias` describe una serie con las
  mismas funciones que el total. Falta compararlas entre sí: qué parte del total explica
  cada una y cuál mueve el invierno.
- **Comparar establecimientos.** Hoy todo es por establecimiento. Agregados por Servicio de
  Salud o región, y una tabla con el cambio interanual de cada uno, ayudarían a ver la red.
  **Primera contribución:** una función en `analysis/` que reciba varias series semanales.

## Modelos y evaluación

- **Intervalos que se quedan cortos cuando cambia el nivel.** Cuando la demanda sube de un
  año a otro, el P80 queda bajo lo real en muchas más semanas de lo esperado (en el Hospital
  de Puerto Montt, a noviembre de 2026, cubrió el 38 % de las semanas del backtest).
  `eval/calibration.py` ensancha las bandas con un solo factor para todo el horizonte, pero
  en 40 hospitales empeoró la pérdida P80 en la mayoría, así que quedó desactivado por
  defecto (ver [Calibrar los intervalos](modelos.md#calibrar-los-intervalos)). Falta una calibración que también
  angoste, por horizonte o conformal, y que rinda mejor que no calibrar.
- **Un veredicto por establecimiento más estable.** `compare_models` decide `mejora` o
  `empeora` con una prueba de signos sobre 36 ventanas, y un regresor que gana dos de cada
  tres queda justo en el umbral: con el calendario escolar, los hospitales con `mejora` van
  de 11 a 22 según la semana en que se corra. Cambiar la prueba (Wilcoxon, prueba t) no lo
  resuelve, y combinar las cuatro posiciones de las ventanas da un veredicto que no
  depende de la semana, pero cuesta cuatro backtests (ver
  [Regresores](regresores.md#el-veredicto-depende-de-las-ventanas)). Queda decidir si
  `compare_models` ofrece esa combinación como opción, y cambiar lo que muestra la demo:
  el tamaño de la mejora con un intervalo dice más que una etiqueta.
- **Un ensamble mejor.** Ensamble pronostica por defecto porque rindió más que elegir un
  modelo por establecimiento (ver [Combinar o elegir](modelos.md#combinar-o-elegir)). Falta
  probar otros miembros (TBATS) o pesos sacados del backtest, siempre frente a la mediana
  simple de los tres actuales. El calendario escolar como miembro ya se midió (punto
  siguiente).
- **El calendario escolar en el modelo por defecto.** Ya se midió a 26 semanas, en SAPU y
  SUR, por serie y dentro de Ensamble: con `ArmónicoCalendario` en el lugar del Armónico,
  Ensamble baja la pérdida P80 un 1,6 % en los hospitales (mejor en 34 de 39), un 0,9 % en
  SAPU y SUR y un 3,0 % en menores de 15 años, sin cambiar la cobertura (ver
  [Regresores](regresores.md#a-26-semanas-en-ensamble-en-sapu-y-sur-y-por-serie)).
  Falta decidir si pasa a ser el modelo por defecto. Para eso el pronóstico tiene que
  conocer la región del establecimiento (la trae la copia semanal, no un CSV propio), el
  calendario tiene que cubrir todo el horizonte (hoy llega a 2027 y se agrega un año cada
  diciembre) y hay que definir qué se usa cuando falta alguno de los dos. También falta
  probar el calendario en AutoARIMA y MSTL, los otros dos miembros.
- **Granularidad diaria.** Todo es semanal. Pasar a diario exige revisar el rezago con que
  el DEIS completa cada día.

## Regresores

- **Virus para lo que sí depende de los virus.** La positividad nacional de FluNet no mejoró
  el total de atenciones. Con las series por causa de la copia semanal (`--serie`), vale la
  pena probarla con las atenciones respiratorias o pediátricas, y con vigilancia regional
  si existe una fuente pública.
- **Otras variables.** Temperatura, lluvia y MP2,5 ya se midieron y no mejoran el total, las
  atenciones respiratorias ni las de menores de 15 años, ni siquiera conociendo su valor
  futuro (ver [Regresores](regresores.md#temperatura-lluvia-y-mp25-no-mejoran)).
  Quedan por probar las campañas de vacunación y los eventos de pocos días (olas de calor,
  temporales, episodios críticos), que una media semanal esconde y que necesitan datos
  diarios. Mismo estándar: `Regressor` y `compare_models` en varios establecimientos, con la
  fuente pública y su atraso confirmados. **Primera contribución:** un `Regressor` nuevo
  con su comparación documentada, aunque el resultado sea negativo.
- **Mantener y afinar el calendario escolar.** Las fechas oficiales por región cubren
  2022-2027 (`features/_data/calendario_escolar.csv`). Cada diciembre hay que agregar el año
  siguiente desde las resoluciones que enlaza el Mineduc. Queda por confirmar el receso de
  Antofagasta en 2024 (se fija por establecimiento), agregar los años anteriores a 2022 si
  se suma historia, y separar el receso de invierno del verano, que hoy comparten una sola
  variable. **Primera contribución:** las 16 filas de un año nuevo, con su fuente.

### Fuentes revisadas

Revisadas el 6 y 7 de diciembre de 2026. Ninguna está integrada en el paquete.

| Variable | Fuente | Qué se confirmó | Estado |
|---|---|---|---|
| Temperatura y lluvia diarias por coordenadas | Open-Meteo, API histórica (reanálisis ERA5, desde 1940) | no pide clave; datos con licencia CC BY 4.0; 5 días de atraso; el uso gratuito es no comercial | medida, no mejora (`experiments/temperatura.py`) |
| Temperatura y lluvia diarias por estación | Dirección Meteorológica de Chile, servicios web JSON de `climatologia.meteochile.gob.cl` | publican por estación; cada llamada pide un correo registrado y un token | no se usó; serviría para repetir la medición con estaciones en vez de reanálisis |
| MP2,5 | SINCA, Ministerio del Medio Ambiente (`sinca.mma.gob.cl`) | CSV diario por estación, sin clave, con columnas separadas para registros validados, preliminares y no validados; publica el día siguiente; estaciones en 29 de las 37 comunas de los 40 hospitales | medida, no mejora (`experiments/mp25.py`); falta confirmar la licencia |
| Virus respiratorios | ISP, informes semanales de circulación de virus respiratorios (`ispch.gob.cl`) | informe semanal en PDF por semana epidemiológica | sin fuente en datos: no se encontró una tabla descargable ni desglose regional; FluNet sigue siendo la única serie |
| Lesionados en siniestros de tránsito | CONASET, con datos de Carabineros | publica reportes; un estudio obtuvo las bases por solicitud | sin fuente en datos: no se confirmó una base descargable con fecha diaria o semanal |

## Operación y mantenimiento

- **El flujo semanal de datos tarda cerca de 30 minutos.** Casi todo es ajustar modelos:
  los pronósticos de la demo para unos 600 establecimientos y la comparación de regresores
  en los 40 con más atenciones. Desde diciembre de 2026 cada una se reparte entre cuatro
  trabajos en paralelo (`--parte K/N` en `scripts/construir_datos.py`) y un trabajo final
  junta las partes y publica; en un solo trabajo tardaba 93 minutos. Cada modelo que se
  suma a la demo lo alarga: si vuelve a acercarse a la hora, basta agregar partes a las
  matrices de `datos.yml`. Guardar resultados de una semana a otra no sirve, porque todos
  los establecimientos reciben una semana nueva y las ventanas del backtest se corren con
  ella.
