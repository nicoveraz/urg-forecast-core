# Datos de urg-forecast

Esta rama la genera automáticamente cada semana el workflow `datos.yml` del
repositorio. No la edites a mano: se reemplaza completa en cada actualización.

| Archivo | Contenido |
|---|---|
| `diario.parquet` | atenciones de urgencia totales por establecimiento y día (`facility_code`, `date`, `count`) |
| `diario_series.parquet` | las mismas filas que `diario.parquet`, con una columna por serie: `respiratorias`, `circulatorias`, `traumatismos` y `transito` (por causa, todas las edades), `pediatricas` (menores de 15 años), `respiratorias_pediatricas` y `mayores` (65 años y más). `--serie` las lee |
| `establecimientos.csv` | código, nombre, tipo, región, comuna y servicio de salud de cada establecimiento, con el rango de fechas disponible |
| `meta.json` | fecha de generación, años DEIS incluidos y última fecha con datos |
| `flunet_chl.csv` | vigilancia de laboratorio de virus respiratorios de Chile reportada a la OMS (FluNet): muestras procesadas y detecciones por virus y semana, red centinela y no centinela. La usan los modelos de ejemplo `ArmónicoFluNet` y `ArmónicoFluNetProy` |
| `demo/` | pronósticos y análisis descriptivos precalculados para la página de demo; `demo/respiratorias/` y `demo/pediatricas/` traen lo mismo para esas dos series; `demo/regresor.json` trae el ejemplo de regresor externo (feriados, calendario escolar de cada región y positividad FluNet, con su comparación en los establecimientos con más atenciones, uno por uno y leídos juntos en `red`) |

`urg-forecast` lee estos archivos por defecto, para no descargar los archivos
anuales completos del DEIS en cada uso. Con `--fuente deis` se descargan
directo desde la fuente.

**Fuente y atribución.** DEIS, Departamento de Estadísticas e Información de
Salud, Ministerio de Salud de Chile: datos abiertos *Atenciones de Urgencia*
(<https://deis.minsal.cl/#datosabiertos>). Esta copia contiene solo los totales
diarios (sección 1) de los establecimientos de la red pública y unas pocas series
por causa y grupo de edad, sumadas de los mismos archivos. Las causas se eligen
por su identificador (`IdCausa`: 2 respiratorias, 12 circulatorias, 18
traumatismos, 19 tránsito), que no cambia de un año a otro; las glosas sí. Si
usas estos datos, mantén la atribución al DEIS.

`flunet_chl.csv`: Organización Mundial de la Salud, FluNet
(<https://www.who.int/tools/flunet>), con datos que reporta el Instituto de Salud Pública
de Chile. Se publica con unas dos semanas de rezago y solo a nivel nacional.
