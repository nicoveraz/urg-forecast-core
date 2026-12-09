# Hoja de ruta

Lo que falta, ordenado por impacto dentro de cada área. Cada punto dice por qué importa y
por dónde empezar; los marcados como **primera contribución** son acotados y no requieren
conocer todo el paquete. Dónde va cada cosa está en [Arquitectura](arquitectura.md).

## Datos

- **Más series en la copia semanal.** La rama `datos` trae el total diario y siete series
  por causa o edad (`--serie`: respiratorias, circulatorias, traumatismos, tránsito,
  menores de 15 años, respiratorias en menores de 15 y 65 años y más). La demo muestra el
  total y dos de ellas, las respiratorias y las de menores de 15 años; cada serie que se
  sume a la demo cuesta tanto cómputo semanal como el total (`DEMO_SERIES` en
  `scripts/construir_datos.py`). Falta decidir si se agregan otras a la copia (salud
  mental, causas respiratorias específicas como influenza o neumonía). Cada serie nueva es una línea en
  `MIRROR_SERIES` (`data/mirror.py`), por `IdCausa` y columnas de edad.
- **Medir los modelos en las series de establecimientos pequeños.** Ensamble se eligió
  con el total de atenciones y ya se midió en las siete series por causa o edad de los
  hospitales con más atenciones: rinde igual o más que elegir en todas (ver
  [Combinar o elegir](modelos.md#combinar-o-elegir)). Falta repetirlo en SAPU, SUR y
  hospitales pequeños, donde las series por causa tienen pocas atenciones por semana, y
  decidir si en las series sin efecto de las vacaciones escolares (65 años y más,
  circulatorias) conviene un Ensamble sin calendario en AutoARIMA y MSTL: hoy queda hasta
  un 0,9 % peor en 65 años y más.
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

- **Anticipar los cambios de nivel.** En la red completa el P80 cumple (lo real queda
  debajo en el 80 % de las semanas), pero en un establecimiento el backtest sale corto en
  uno de cada ocho casos: el error de una ventana es de nivel y afecta a todas sus
  semanas. No se arregla calibrando. En diciembre de 2026 se probó todo lo que usa los
  errores del propio establecimiento (ensanchar, angostar, por tramo del horizonte, más
  ventanas, mover el cuantil, los errores más recientes) y nada rinde más que no
  calibrar, porque un backtest corto no anticipa el pronóstico siguiente (ver
  [Calibrar los intervalos](modelos.md#un-backtest-corto-no-anticipa-el-pronóstico-siguiente)).
  Lo que queda es del modelo: probar si una tendencia amortiguada, o el crecimiento del
  último año como variable, reduce el error de nivel a 26 semanas. Y un intervalo para el
  total de varias semanas, que es donde un error de nivel pesa más y que hoy no se
  entrega.
- **Un factor común para las bandas.** Lo único que bajó la pérdida P80 fue un factor
  igual para todos los establecimientos, que angosta un poco el P80 (−2 % en hospitales;
  en SAPU y SUR no es claro). Habría que calcularlo cada semana con los backtests de la
  demo y publicarlo con la copia de datos. Por ahora no lo vale.
- **Juntar la evidencia de varios establecimientos.** El veredicto de un establecimiento
  sale de 36 ventanas y es una señal débil: `compare_models` ya muestra el tamaño del
  cambio con su intervalo y puede combinar las posiciones de las ventanas (`positions`),
  pero con un solo establecimiento el intervalo es ancho (ver
  [Regresores](regresores.md#el-veredicto-depende-de-las-ventanas)). Lo que sostiene cada
  conclusión es que el efecto se repite en muchos establecimientos, y eso hoy se cuenta a
  mano en `experiments/`. Falta una función que compare dos modelos en varios
  establecimientos a la vez y entregue el efecto conjunto con su intervalo, y que la demo
  la use para el resumen de los 40 con más atenciones.
- **Un ensamble mejor.** Ensamble pronostica por defecto porque rindió más que elegir un
  modelo por establecimiento (ver [Combinar o elegir](modelos.md#combinar-o-elegir)). Falta
  probar otros miembros (TBATS) o pesos sacados del backtest, siempre frente a la mediana
  simple de los tres actuales.
- **Afinar el calendario en AutoARIMA y MSTL.** Los tres miembros de Ensamble conocen los
  feriados y las vacaciones escolares de la región: el armónico en su regresión, y
  AutoARIMA y MSTL con un ajuste que resta el efecto del calendario de la historia y lo
  suma al pronóstico (ver
  [Regresores](regresores.md#el-calendario-en-autoarima-y-mstl)). Ensamble bajó la pérdida
  P80 cerca de un 4 % más. Queda por probar: estimar el efecto dentro del ARIMA
  (regresores en el propio modelo) en vez de restarlo antes, porque `AutoARIMACalendario`
  empeora en uno de cada tres hospitales aunque mejore en la mediana; y medir con las
  fechas conocidas a la fecha del pronóstico, que solo se hizo para el miembro armónico.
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
  siguiente desde las resoluciones que enlaza el Mineduc; mientras no esté, ese año repite
  las fechas del último, con lo que se conserva cerca de dos tercios de la mejora (ver
  [Regresores](regresores.md#cuando-las-fechas-del-año-siguiente-todavía-no-se-publican)). Queda por confirmar el receso de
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

- **El flujo semanal de datos tarda cerca de 35 minutos.** Casi todo es ajustar modelos:
  los pronósticos de la demo para unos 600 establecimientos (el total y dos series de
  cada uno) y la comparación de regresores en los 40 con más atenciones. Desde diciembre de
  2026 cada una se reparte entre varios trabajos en paralelo (`--parte K/N` en
  `scripts/construir_datos.py`) y un trabajo final junta las partes y publica; en un solo
  trabajo, y solo con el total, tardaba 93 minutos. Cada modelo que se
  suma a la demo lo alarga: si vuelve a acercarse a la hora, basta agregar partes a las
  matrices de `datos.yml`. Guardar resultados de una semana a otra no sirve, porque todos
  los establecimientos reciben una semana nueva y las ventanas del backtest se corren con
  ella.
