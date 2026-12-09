# calendario_escolar.csv

Fechas del calendario escolar por región y año (2022-2027, régimen semestral), para la
variable `school_holiday` de `urgencias_core.features.calendar`. Se lee con
`school_calendar()`.

Transcrito en diciembre de 2026 de las resoluciones exentas de calendario escolar de cada
Secretaría Regional Ministerial de Educación, que el Mineduc publica a fines del año
anterior. La columna `fuente` enlaza el documento de cada fila.

## Columnas

| Columna | Qué es |
|---|---|
| `anio`, `region` | Año escolar e identificador de la región (`school_region()` lo obtiene del nombre) |
| `inicio_invierno`, `termino_invierno` | Primer y último día del receso de invierno según la resolución |
| `sin_estudiantes_desde` | Primer día sin estudiantes antes del receso, cuando el calendario fija jornadas de evaluación sin clases justo antes |
| `regreso_clases` | Primer día con estudiantes después del receso |
| `inicio_clases`, `termino_clases` | Ingreso de estudiantes y último día de clases del año, para establecimientos con jornada escolar completa (sin ella, unas dos semanas más) |
| `publicado` | Fecha en que quedó fijado el receso que finalmente se aplicó |
| `confianza` | `alta`: resolución o comunicado oficial; `media`: fechas de la mayoría de los establecimientos o de prensa; `baja`: fuentes en conflicto |
| `fuente`, `nota` | Enlace al documento y lo que la fila no alcanza a decir |

Una celda vacía es una fecha que no se pudo confirmar. `calendar_features` cuenta como
receso de invierno desde `sin_estudiantes_desde` (o `inicio_invierno`) hasta el día
anterior a `regreso_clases` (o `termino_invierno`). Un año posterior a la tabla repite las
fechas del último año de la región, corridas un número entero de semanas. Si el receso
está vacío, o el año es anterior a la tabla, usa la ventana aproximada (12 al 26 de julio).

## Lo que conviene saber

- **2022.** El receso de 14 regiones se adelantó y se extendió a tres semanas por los virus
  respiratorios, con un anuncio del 14 de junio para partir el 30. Ese año el receso no se
  conocía de antemano. Aysén y Magallanes mantuvieron su calendario.
- **Antofagasta.** En 2024 la resolución fijó un receso común para toda la región: 24 de
  junio al 5 de julio. Desde 2025 el receso se fija por establecimiento y las filas usan
  las fechas de la mayoría.
- **Arica y Parinacota y Antofagasta, 2023.** Las resoluciones dan regreso el 17 de julio,
  pero hay comunicados y prensa que hablan de regreso el 24.
- **2027.** Los estudiantes vuelven un miércoles: el lunes y el martes posteriores al
  receso son jornadas sin clases.
- No incluye el régimen trimestral, el nivel parvulario ni las suspensiones locales por
  emergencias.

## Actualizar

Cada diciembre, agregar las 16 filas del año siguiente desde las resoluciones que enlaza
el Mineduc en su sitio, y revisar si alguna región modificó el año en curso.
`tests/test_calendar.py` verifica que la tabla sea coherente.
