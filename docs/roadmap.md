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
- **Medir los modelos en las series nuevas.** Ensamble y los modelos por defecto se
  eligieron con el total de atenciones en 40 hospitales. Falta repetir esa medición con las
  causas respiratorias y la urgencia pediátrica, que tienen un ciclo anual más marcado.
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
- **Un ensamble mejor.** Ensamble pronostica por defecto porque rindió más que elegir un
  modelo por establecimiento (ver [Combinar o elegir](modelos.md#combinar-o-elegir)). Falta
  probar otros miembros (TBATS, ArmónicoFeriados) o pesos sacados del backtest, siempre
  frente a la mediana simple de los tres actuales.
- **Feriados y vacaciones escolares en los modelos por defecto.** `ArmónicoFeriados` mejoró
  la pérdida P80 en 19 de los 40 hospitales con más atenciones y no empeoró en ninguno;
  `ArmónicoCalendario`, con las vacaciones escolares de cada región, mejoró en 23 y bajó la
  pérdida un 10,7 % en la mediana (ver [Regresores](regresores.md)). Hoy son opcionales.
  Antes de sumarlos a los modelos por defecto falta evaluarlos a 26 semanas (el horizonte
  por defecto), en establecimientos pequeños (SAPU, SUR) y como miembros de Ensamble.
- **Granularidad diaria.** Todo es semanal. Pasar a diario exige revisar el rezago con que
  el DEIS completa cada día.

## Regresores

- **Virus para lo que sí depende de los virus.** La positividad nacional de FluNet no mejoró
  el total de atenciones. Con las series por causa de la copia semanal (`--serie`), vale la
  pena probarla con las atenciones respiratorias o pediátricas, y con vigilancia regional
  si existe una fuente pública.
- **Otras variables.** Temperatura, contaminación o campañas de vacunación, con el mismo
  estándar (`Regressor` y `compare_models` en varios establecimientos). Hay que confirmar
  primero que la fuente es pública y cuánto tarda en publicarse, y cuidar que la variable
  no repita lo que el ciclo anual ya explica. **Primera contribución:** un `Regressor` nuevo
  con su comparación documentada, aunque el resultado sea negativo.
- **Mantener y afinar el calendario escolar.** Las fechas oficiales por región cubren
  2022-2027 (`features/_data/calendario_escolar.csv`). Cada diciembre hay que agregar el año
  siguiente desde las resoluciones que enlaza el Mineduc. Queda por confirmar el receso de
  Antofagasta en 2024 (se fija por establecimiento), agregar los años anteriores a 2022 si
  se suma historia, y separar el receso de invierno del verano, que hoy comparten una sola
  variable. Con la serie pediátrica de la copia semanal (`--serie pediatricas`), repetir
  la comparación ahí. **Primera contribución:** las 16 filas de un año nuevo, con su fuente.

### Fuentes candidatas

Revisadas el 6 y 7 de diciembre de 2026. Ninguna está integrada; antes de usarlas hay que
confirmar la licencia y medir el atraso real de publicación.

| Variable | Fuente | Qué se confirmó | Qué falta |
|---|---|---|---|
| Temperatura y lluvia diarias | Dirección Meteorológica de Chile, servicios web JSON de `climatologia.meteochile.gob.cl` (catastro de estaciones, resumen diario, históricos de temperatura diaria) | existen y publican por estación; cada llamada pide un correo registrado y un token | términos de uso, atraso |
| Temperatura diaria por coordenadas | Open-Meteo, API histórica (reanálisis ERA5, desde 1940) | no pide clave; datos con licencia CC BY 4.0; 5 días de atraso | cuánto suaviza lo local (celdas de 0,25°); el uso gratuito es no comercial |
| MP2,5 | SINCA, Ministerio del Medio Ambiente (`sinca.mma.gob.cl`) | estaciones con representatividad poblacional en Puerto Montt (Alerce, Mirasol), Puerto Varas y Osorno | formato de descarga por estación, diferencia entre dato preliminar y validado, licencia |
| Virus respiratorios | ISP, informes semanales de circulación de virus respiratorios (`ispch.gob.cl`) | informe semanal en PDF por semana epidemiológica | no se encontró una tabla descargable ni desglose regional; FluNet sigue siendo la única serie en datos |
| Lesionados en siniestros de tránsito | CONASET, con datos de Carabineros | publica reportes; un estudio obtuvo las bases por solicitud | no se confirmó una base descargable con fecha diaria o semanal |

La temperatura y el MP2,5 siguen el ciclo anual: lo esperable es que aporten, si aportan, en
las series por causa (respiratorias) y como desviación respecto de lo normal para la semana.

## Operación y mantenimiento

- **Demo.** La comparación de regresores cubre los 40 establecimientos con más atenciones
  (unos 30 minutos por semana en la CI). Si se amplía, conviene guardar los resultados y
  recalcular solo los establecimientos con datos nuevos.
