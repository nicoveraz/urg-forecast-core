# urg-forecast-core

[![ci](https://github.com/nicoveraz/urg-forecast-core/actions/workflows/ci.yml/badge.svg)](https://github.com/nicoveraz/urg-forecast-core/actions/workflows/ci.yml)
[![PyPI](https://img.shields.io/pypi/v/urg-forecast-core.svg)](https://pypi.org/project/urg-forecast-core/)
[![Python](https://img.shields.io/pypi/pyversions/urg-forecast-core.svg)](https://pypi.org/project/urg-forecast-core/)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](https://github.com/nicoveraz/urg-forecast-core/blob/main/LICENSE)
[![DOI](https://zenodo.org/badge/DOI/10.5281/zenodo.21449610.svg)](https://doi.org/10.5281/zenodo.21449610)

**A free, open base for forecasting emergency department demand in Chile from
public DEIS MINSAL data.** One command gives you a backtest and a weekly
forecast for any public-network establishment that reports to DEIS. It is a
first approximation: tuning it to your setting is up to you, and the code is
built for that.

**[Try the demo](https://nicoveraz.github.io/urg-forecast-core/demo/)**: pick an
establishment in the browser and see its forecast, nothing to install.

> **A base, not a decision tool.** The models are simple and statistical,
> untuned, on public aggregated data. Use the results to explore and to
> benchmark your own work, not to staff a shift or plan a budget without local
> validation. See [A base, not a product](#a-base-not-a-product).

*Documentación principal en [español](https://github.com/nicoveraz/urg-forecast-core/blob/main/README.md). This is an English translation.*

Full documentation (in Spanish) at
[nicoveraz.github.io/urg-forecast-core](https://nicoveraz.github.io/urg-forecast-core/).

## Quickstart

```bash
pip install urg-forecast-core                          # Python 3.11 or 3.12

urg-forecast demo                                      # Puerto Montt and Frutillar hospitals
urg-forecast buscar "osorno"                           # find your establishment's DEIS code
urg-forecast pronosticar 24-105                        # backtest + 26-week forecast
urg-forecast pronosticar 24-105 -H 6m                  # choose the horizon: 12, 12s (weeks) or 6m (months)
urg-forecast analizar 24-105                           # level, typical year, year over year
urg-forecast modelos                                   # list available models
urg-forecast pronosticar 24-105 -m AutoARIMA           # use one model instead of comparing
urg-forecast pronosticar 24-105 -m TBATS -m Theta      # try extra models
urg-forecast pronosticar 24-105 -m my_module:MyModel   # or your own model
```

Each run prints a summary with ASCII tables and writes CSVs and figures to
`./urg-forecast-salida/<code>_<name>/` (change it with `-o`):

| File | Content |
|---|---|
| `resumen.txt` | the printed summary |
| `pronostico.csv` | weekly forecast: `q50`, `q80`, `q90`, `q95` |
| `backtest.csv` | error of each model on the backtest window |
| `historia_semanal.csv` | the weekly series that was modeled |
| `pronostico.png`, `backtest.png` | figures |

Run `urg-forecast -h`, or `urg-forecast <command> -h`, for every option with
examples. Details in the [command reference](#command-reference).

Example output of `urg-forecast demo` with the DEIS data copy as of 2026-11-01 (interface in Spanish):

```text
Hospital de Puerto Montt (24-105)
=================================

Datos      DEIS MINSAL, copia semanal del repositorio (al 2026-11-01); atenciones totales por semana
Historia   2022-01-10 a 2026-10-19 (250 semanas completas; 2020–2021 excluidos)
Horizonte  26 semanas

Backtest: 3 ventanas de 26 semanas, promedio (* pronostica; los demás, de referencia)
+---------------+-------+----------+---------------+
| Modelo        |   MAE |   MAPE % |   Pérdida P80 |
|---------------+-------+----------+---------------|
| Armónico      |   211 |     10.4 |          96.3 |
| Ensamble *    |   219 |     10.8 |         106.6 |
| AutoARIMA     |   224 |     11.0 |         108.4 |
| MSTL          |   241 |     11.9 |         113.6 |
| SeasonalNaive |   403 |     19.7 |         259.2 |
+---------------+-------+----------+---------------+
Con Ensamble, el valor real quedó bajo el P80 en 30 de 78 semanas.
Bastante menos que el 80 % esperable, lo típico cuando la demanda cambia de nivel;
si eso sigue, --calibrar ensancha las bandas según ese error.
Armónico tuvo menor pérdida P80 en estas ventanas; con tan pocas semanas eso
es en buena parte azar. Elegir así rindió peor que Ensamble en 40 hospitales
(docs/modelos.md). Para elegir igual: --criterio p80.

Pronóstico con Ensamble: atenciones semanales
+--------------------+-------+-------+-------+
| Semana (termina)   |   P50 |   P80 |   P95 |
|--------------------+-------+-------+-------|
| 2026-10-26         |  1951 |  2014 |  2086 |
| 2026-11-02         |  1914 |  1987 |  2068 |
| ...                |       |       |       |
```

![26-week forecast, Hospital de Puerto Montt](https://raw.githubusercontent.com/nicoveraz/urg-forecast-core/main/docs/img/pronostico_puerto_montt.png)

## Command reference

| Command | What it does |
|---|---|
| `urg-forecast demo` | Forecast for Hospital de Puerto Montt (24-105) and Hospital de Frutillar (24-115). Falls back to the bundled snapshot offline. |
| `urg-forecast buscar [TEXT]` | Lists establishments whose name, code, type (Hospital, SAPU, SAR, SUR), commune, region or health service contains `TEXT` (all if empty). The first column is the code `pronosticar` takes. |
| `urg-forecast pronosticar CODE [CODE ...]` | Backtest + forecast for one or more establishments. Codes like `24-105` or `124105`. |
| `urg-forecast modelos` | Lists the available models and which are compared by default. |
| `urg-forecast analizar CODE [CODE ...]` | Describes demand: level and its change over the last year, the typical year (busiest and quietest weeks against their year's level), the latest weeks against the same weeks a year earlier, a yearly summary and the weekday profile. |
| `urg-forecast comparar CODE -m MODEL` | Does a regressor or a new model help? Compares it with Armónico on many windows and says whether the difference is consistent or noise. |

| Option | Commands | Meaning |
|---|---|---|
| `-H`, `--horizonte` | demo, pronosticar | Horizon: weeks (`12`, `12s`) or months (`6m`). Default 26 weeks. |
| `-o`, `--salida` | demo, pronosticar | Output folder (default `./urg-forecast-salida`); one subfolder per establishment. |
| `-m`, `--modelo` | demo, pronosticar | Model to use, repeatable. A name from `urg-forecast modelos` or `file:Class` for your own. See [Models](#models). |
| `--calibrar` | demo, pronosticar | Widen the intervals by the backtest error. Off by default: on 40 hospitals it made the P80 loss worse in most. |
| `--criterio` | demo, pronosticar, comparar | In `pronosticar` and `demo`, pick the model by backtest instead of using Ensamble; in `comparar`, what is compared (`p80` by default). Options: `p80`, `p50`, `p90`, `p95`, `media` (mean of P50 to P95), `wis` (weighted interval score, P5 to P95) or `mae`. |
| `--ventanas`, `--paso` | demo, pronosticar | Backtest windows (3) and weeks between them (8). With `--criterio` or `--calibrar`, they pick the model and calibrate the intervals. |
| `--desde YEAR` | pronosticar | First DEIS year to use (default 2022). 2020–2021 are always excluded. |
| `--offline` | demo, pronosticar | Bundled snapshot only, no network. It contains only the two demo hospitals. |
| `--fuente repo\|deis` | demo, buscar, pronosticar | Where to read data from (see below). Default `repo`. |
| `--anio YEAR` | buscar | With `--fuente deis`: DEIS year to search (default current). |
| `--cache DIR` | demo, buscar, pronosticar | Where to store downloads (see below). |
| `--version` | — | Show the version. |

**Where the data come from.** By default (`--fuente repo`) the command reads a
weekly copy of daily totals for every establishment, published by the project
on the repository's
[`datos`](https://github.com/nicoveraz/urg-forecast-core/tree/datos) branch. It
is a few MB and is built once a week with a single DEIS download, so users do
not load the DEIS server. `--fuente deis` downloads the full yearly DEIS files
(hundreds of MB each), which also carry every cause. The weekly copy includes a
few series by cause and age (`--serie respiratorias`, `--serie pediatricas`...).

**Download cache.** Downloads go to `./data/external/deis_cache/`, **relative to
the folder you run the command from**. To share one cache across folders, set
`URG_FORECAST_CACHE=/path/to/cache` or pass `--cache`.

**Exit codes.** `0` if at least one establishment was forecast, `1` if there
was no data (unknown code, too little history, no connection) or no search
match, `2` for invalid arguments or model. A forecast needs at least
`backtest + 104` complete weeks: 130 weeks with the default 26-week horizon.

### Establishment codes

Each establishment is identified by the code DEIS uses in its emergency-attendance data
(the first column of `urg-forecast buscar`). Older establishments have the form `SS-NNN`
(e.g. `24-105`, Hospital de Puerto Montt): the first two digits are the health service
(Servicio de Salud), the last three number the establishment within it; DEIS also publishes
them as `1SSNNN` (`124105`) and both forms are accepted. Establishments created in recent
years (mostly SAPU, SAR and SUR) only have a 6-digit number with no structure (`201067`).
The table of health-service prefixes is in the Spanish README.

## How it works

1. Reads the establishment's daily totals from the repository's weekly copy (or,
   with `--fuente deis`, from the DEIS files). Every Tuesday a repository
   workflow downloads DEIS, refreshes that copy and recomputes the
   [demo](https://nicoveraz.github.io/urg-forecast-core/demo/) forecasts.
2. Sums total attendances per complete week (partial weeks at the edges are
   dropped, since DEIS reports with a lag). 2020–2021 are excluded (COVID),
   and the 2017–2019 files (xlsx/mdb) are not read yet, so in practice the
   history starts in 2022 even with `--desde`.
3. Backtests eight models over three windows as long as the horizon (max. 26
   weeks): seasonal naive (reference); AutoARIMA, a harmonic regression and
   MSTL, each alone and with the calendar (holidays and the region's school
   holidays); and Ensamble, the median of the three with calendar.
4. Forecasts with Ensamble, refitted on all the history. No model wins
   everywhere, but picking the backtest winner does not help either: on 40
   hospitals, always using Ensamble did better (see
   [`docs/modelos.md`](https://github.com/nicoveraz/urg-forecast-core/blob/main/docs/modelos.md#combinar-o-elegir),
   in Spanish). `--criterio` picks the model by backtest anyway.
5. Returns the model's intervals as they are. `--calibrar` widens them by the
   backtest error; it is off by default because on those 40 hospitals it made
   the P80 loss worse in most.

Each step rests on peer-reviewed literature; the sources, and where each one is used, are
listed (in Spanish) in [Referencias](https://github.com/nicoveraz/urg-forecast-core/blob/main/docs/referencias.md).

`urg-forecast demo` falls back to a snapshot bundled with the package when there
is no connection; the summary says which source was used.
`--offline` forces the snapshot.

## A base, not a product

You get a working, tested pipeline from public data to a forecast with an
honest backtest. You do not get:

- **Tuned models.** They are statistical models with no tuning for your
  establishment, no weather and no local events (except holidays in
  `ArmónicoFeriados`).
- **Detail.** It forecasts **total weekly attendances** or one of the `--serie`
  series (respiratory causes, under 15 and a few others), not by acuity, and not
  daily or hourly. The models were chosen and measured on the total.
- **Exact intervals.** Step 5 widens them by past error, which does not
  anticipate an unusual season.
- **Validation.** It has not been validated as a clinical or operational
  decision tool, and DEIS data are aggregated and published with a lag.

Before relying on a forecast for real decisions, at least:

1. Check the backtest table and the P80 coverage line for *your*
   establishment; short history or a structural change (new service, a change
   in catchment population) makes them unreliable.
2. Compare it with what your team already uses (same week last year, a
   spreadsheet): the model has to beat it to be worth anything.
3. Add what you know locally: covariates, your own models, your own data.
4. Re-run it often; the summary warns when the data are more than four weeks
   old.

The value is in what you add. That is the point of the next two sections.

## Models

Ensamble forecasts by default; the other seven are backtested next to it for reference.
Five more are available for experimenting with `-m`:

| Model | Default | In short |
|---|---|---|
| Ensamble | forecasts | median of AutoARIMACalendario, ArmónicoCalendario and MSTLCalendario |
| SeasonalNaive | compared | reference: the same week in previous years |
| AutoARIMA | compared | seasonal ARIMA (52 weeks), bounded search |
| AutoARIMACalendario | compared | AutoARIMA on the series without the calendar effect, which is added back to the forecast |
| Armónico | compared | trend + annual cycle (Fourier) + ARIMA on residuals |
| ArmónicoCalendario | compared | Armónico + holidays, bridge days and the region's school holidays |
| MSTL | compared | seasonal decomposition + ETS trend |
| MSTLCalendario | compared | MSTL with the same calendar adjustment |
| TBATS | | trigonometric seasonality with Box-Cox; slow |
| Theta | | trend only; a contrast |
| ArmónicoFeriados | | Armónico + Chilean weekday holidays |
| ArmónicoFluNet | | Armónico + viral circulation (WHO FluNet); external-data example |
| ArmónicoFluNetProy | | same, but projects viral circulation instead of using its seasonal average |

Names ignore case and accents (`-m armonicoferiados` works). Details, when each
one helps and how to add your own (in Spanish):
[`docs/modelos.md`](https://github.com/nicoveraz/urg-forecast-core/blob/main/docs/modelos.md).
Why these models, and why combine them instead of picking one:
[`docs/seleccion-de-modelos.md`](https://github.com/nicoveraz/urg-forecast-core/blob/main/docs/seleccion-de-modelos.md).

## Extending it

Everything the command does is a few plain functions over DataFrames:

```python
from urgencias_core import load_deis, weekly_series, run_forecast

df = load_deis(["24-105"])
weekly = weekly_series(df, "24-105")              # timestamp, count
result = run_forecast(weekly, horizon_weeks=12)
result.backtest                                    # per model, averaged over windows
result.forecast                                    # timestamp, q50, q80, q90, q95
```

### Adding your own model

A model is a class with two methods: `fit(history, target_col)` receives the
weekly history (`timestamp` plus `target_col`); `predict(horizon)` returns one
row per future week with `timestamp` and one column per quantile in
`horizon.quantiles` (`q50, q80, q90, q95`, plus `q5, q10, q20` with `--criterio wis`).
The constructor must not require arguments.

The step-by-step example in the Spanish README
([Extender](https://github.com/nicoveraz/urg-forecast-core/blob/main/README.md#extender))
builds `PromedioAnual`: each future week is the mean of the same ISO week over
the last three years, with intervals from that rule's past errors. Save it as
`mi_modelo.py` where you run the command and compare it with built-in models:

```bash
urg-forecast pronosticar 24-105 -H 12 -m mi_modelo:PromedioAnual -m AutoARIMA -m MSTL
```

It is scored in the same backtest windows and wins only with the lowest P80
loss. From Python:

```python
from urgencias_core import default_models
from mi_modelo import PromedioAnual

modelos = default_models() | {"PromedioAnual": PromedioAnual}
resultado = run_forecast(weekly, 12, models=modelos)  # Ensamble forecasts; yours is shown
elegido = run_forecast(weekly, 12, models=modelos, select_by="qloss_80")  # best one wins
```

More examples in `src/urgencias_core/models/`: `harmonic.py` and
`ensemble.py`.

### Asking an AI assistant to extend it

The Spanish README has a ready-to-paste instruction for an AI assistant
(ChatGPT, Claude, Copilot…) with the context and rules a custom model needs:
[Pedirle a una IA que lo extienda](https://github.com/nicoveraz/urg-forecast-core/blob/main/README.md#pedirle-a-una-ia-que-lo-extienda).
Judge what it returns like any other model: by the backtest table.

### Other ideas

**Other series.** `--serie` (or `load_deis(..., serie=...)`) analyses and
forecasts respiratory causes, pediatrics (under 15) and a few other series
instead of the total.

**Chilean calendar.** `urgencias_core.features.calendar_features` builds
holiday, bridge-day, school-calendar and regional-event features, ready to use
as covariates. The school calendar uses each region's official dates (2022-2027).

See [`docs/roadmap.md`](https://github.com/nicoveraz/urg-forecast-core/blob/main/docs/roadmap.md)
for known gaps that make good first contributions.

## Public data: DEIS MINSAL

Data come from the open *Atenciones de Urgencia* dataset of Chile's Ministry of
Health ([deis.minsal.cl](https://deis.minsal.cl/#datosabiertos)), published
since 2008 and updated weekly during the winter campaign (March–September). It
covers public-network emergency units: hospitals, SAPU, SAR and SUR. The
repository copy holds only daily totals. If you use this code, the copy or its
outputs, keep the DEIS attribution.

The demo uses Hospital de Puerto Montt (24-105) and Hospital de Frutillar
(24-115), chosen on geographic grounds. It is a methodological illustration,
not an operational or quality evaluation of either hospital.

## Status, contributing and citing

Version 0.x, maintained on a best-effort basis by Nicolás Vera Z.; the API may
change between minor versions. Issues and pull requests are welcome — see
[`CONTRIBUTING.md`](https://github.com/nicoveraz/urg-forecast-core/blob/main/CONTRIBUTING.md).
Run the tests with `uv run pytest -q`.

Version 0.2 narrowed the scope to DEIS-based forecasting. Version 0.1.0, which
also included visit-level analytics, Monte Carlo simulation and a dashboard,
remains on PyPI and Zenodo.

> **Known issue in 0.1.0: the simulation underestimates the census.** The 0.1.0
> simulator (`urgencias_core.simulation.engine.simulate`) counts, for each hour,
> only the patients still present at the end of that hour, and places every
> arrival at the start of its hour. A patient who arrives and leaves within the
> same hour is not counted. The simulated census comes out below the real one,
> and more so the shorter the stays: ten patients who stay 30 minutes each give
> a mean census of 5 for that hour, and 0.1.0 returns 0. In the measurement
> described in the commit that fixed it, the simulated census was about 30%
> below the observed one. Do not use the simulated census of 0.1.0 to size
> staffing. The fix (September 2026) is in this repository's history, after the
> `v0.1.0` tag. No published version includes it, because 0.2 removed the
> simulation. Details in the
> [changelog](https://github.com/nicoveraz/urg-forecast-core/blob/main/CHANGELOG.md).

If you use it in research, cite it via
[`CITATION.cff`](https://github.com/nicoveraz/urg-forecast-core/blob/main/CITATION.cff)
(concept DOI [10.5281/zenodo.21449610](https://doi.org/10.5281/zenodo.21449610)).

## License

MIT. See [LICENSE](https://github.com/nicoveraz/urg-forecast-core/blob/main/LICENSE).
