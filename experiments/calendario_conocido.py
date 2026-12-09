"""What does the school calendar lose when the dates of a year are not known yet?

``calendario_ensamble.py`` took the calendar as known for the whole horizon. In practice
the official dates of a year are published in November or December of the year before,
and the table of the package (``features/_data/calendario_escolar.csv``) ends at some
year. This script repeats the backtest giving ``ArmónicoCalendario`` only the dates that
were known in each scenario, with two ways of filling the years that were not:

- scenario ``Origen``: at each forecast origin, a year is known if its dates had been
  published by then (column ``publicado``), or if it is already over. An up-to-date
  package, used on that date.
- scenario ``Atrasado``: only the years before the one of the forecast origin are known.
  A package whose table was not updated for a year.
- filling ``Aprox``: fixed windows (winter break 12-26 July, summer 20 December - 28
  February), what the package did for years after its table until December 2026.
- filling ``Anterior``: the dates of the last known year of the region, moved 52 weeks
  per year, which keeps the weekdays. What the package does since then
  (``features.calendar``), after this measurement.

Each of the four models is compared with ``ArmónicoCalendario`` with every date known
(the oracle of the earlier measurements) and with the plain Armónico, alone and as the
harmonic member of ``Ensamble`` (as it was in 0.7.0: AutoARIMA and MSTL without calendar).

Since 0.8.0 the three members of ``Ensamble`` use the calendar. ``EnsambleTres`` is that
ensemble with every date known, and ``EnsambleTresOrigen`` and ``EnsambleTresAtrasado``
give its three members only the dates of each scenario, filled as the package does
(``Anterior``). Results are written as CSV. Not part of the installed package.

    uv run python experiments/calendario_conocido.py --espejo CARPETA --out resultados/

The options are those of ``calendario_ensamble.py``.
"""

from __future__ import annotations

import warnings
from datetime import timedelta
from functools import lru_cache, partial

import pandas as pd
from calendario_ensamble import WINDOWS, load_weekly, main, window_rows

COLUMNS = ("holidays", "bridge_days", "school_holiday")
SCENARIOS = ("Origen", "Atrasado")
FILLS = ("Aprox", "Anterior")
VARIANTS = tuple(f"{s}{f}" for s in SCENARIOS for f in FILLS)
PAIRS = (  # (base, candidate)
    ("Armónico", "ArmónicoCalendario"),
    *(("ArmónicoCalendario", f"Armónico{v}") for v in VARIANTS),
    *(("Armónico", f"Armónico{v}") for v in VARIANTS),
    ("ArmónicoAtrasadoAprox", "ArmónicoAtrasadoAnterior"),
    *(("Ensamble", f"Ensamble{v}") for v in VARIANTS),
    ("EnsambleSinCalendario", "Ensamble"),
    *(("EnsambleSinCalendario", f"Ensamble{v}") for v in VARIANTS),
    ("EnsambleSinCalendario", "EnsambleTres"),
    *(("EnsambleTres", f"EnsambleTres{s}") for s in SCENARIOS),
    *(("EnsambleSinCalendario", f"EnsambleTres{s}") for s in SCENARIOS),
    *(("AutoARIMACalendario", f"AutoARIMA{s}") for s in SCENARIOS),
    *(("MSTLCalendario", f"MSTL{s}") for s in SCENARIOS),
)
PACKAGE_FILL = "Anterior"  # what the package does with the years it does not have
DATE_FIELDS = (
    "inicio_invierno",
    "termino_invierno",
    "sin_estudiantes_desde",
    "regreso_clases",
    "inicio_clases",
    "termino_clases",
)


def known_years(region: str, origin: pd.Timestamp, scenario: str) -> frozenset[int]:
    """The years of the table whose school dates are known at ``origin``."""
    import urgencias_core.features.calendar as cal

    table = cal.school_calendar()
    rows = table[table["region"] == region]
    if scenario == "Atrasado":
        return frozenset(int(y) for y in rows["anio"] if y < origin.year)
    seen = (rows["publicado"] <= origin) | (rows["anio"] < origin.year)
    return frozenset(int(y) for y in rows.loc[seen, "anio"])


def dates_as_known(region: str, known: frozenset[int], fill: str) -> dict:
    """The school dates of ``region`` with only the ``known`` years; with
    ``fill="Anterior"`` the other years repeat the last known one, 52 weeks later each."""
    import urgencias_core.features.calendar as cal

    full = {y: d for (r, y), d in cal._school_dates().items() if r == region}
    out = {(region, y): d for y, d in full.items() if y in known}
    for year in range(min(full), max(full) + 3):
        if year in known:
            continue
        # an empty row: the fixed windows, whatever the package does past its table
        out[(region, year)] = dict.fromkeys(full[max(full)])
        past = [y for y in known if y < year]
        if fill == "Anterior" and past:
            last = max(past)
            shift = timedelta(weeks=52 * (year - last))
            out[(region, year)] = {
                k: (v + shift if v is not None and k in DATE_FIELDS else None)
                for k, v in full[last].items()
            }
    return out


@lru_cache(maxsize=64)
def table_as_known(region: str, known: frozenset[int], fill: str, end: str) -> pd.DataFrame:
    """The weekly calendar of ``region`` built from the dates of :func:`dates_as_known`."""
    import urgencias_core.features.calendar as cal

    dates = dates_as_known(region, known, fill)
    original = cal._school_dates
    cal._school_dates = lambda: dates  # the lookup of _is_school_holiday
    try:
        return cal.weekly_calendar("2021-01-01", end, cal.CalendarConfig(region=region))
    finally:
        cal._school_dates = original


def as_known_model(region: str, scenario: str, fill: str, end: str):
    """A factory of ``ArmónicoCalendario`` that sees the calendar of the scenario."""
    from urgencias_core.models.exogenous import HarmonicExogenous

    class AsKnown(HarmonicExogenous):
        @property
        def regressors(self) -> pd.DataFrame:
            known = known_years(region, self._origin, scenario)
            return table_as_known(region, known, fill, end)

    return partial(AsKnown, None, COLUMNS, known_future=True)


def as_known_adjusted(inner, region: str, scenario: str, end: str):
    """A factory of ``inner`` with the calendar of the scenario taken out of its history
    and added to its forecast, as ``AutoARIMACalendario`` and ``MSTLCalendario`` do."""
    from urgencias_core.models.exogenous import RegressorAdjusted

    regression = as_known_model(region, scenario, PACKAGE_FILL, end)

    class AdjustedAsKnown(RegressorAdjusted):
        def _regression_model(self):
            return regression()

    return partial(AdjustedAsKnown, inner, None, COLUMNS, known_future=True)


def one(args: tuple[str, str, str, str, int, int]) -> pd.DataFrame:
    """The backtest of one establishment: the calendar as known in each scenario."""
    code, region, cache, serie, length, step = args
    warnings.filterwarnings("ignore")
    from urgencias_core.eval.backtest import backtest
    from urgencias_core.eval.metrics import WIS_QUANTILES
    from urgencias_core.features.calendar import DEFAULT_SCHOOL_REGION, school_region
    from urgencias_core.models.ensemble import MedianEnsemble
    from urgencias_core.models.registry import default_models

    weekly = load_weekly(code, cache, serie)
    if weekly is None:
        return pd.DataFrame()
    key = school_region(region) or DEFAULT_SCHOOL_REGION
    every = default_models(key)
    models = {m: every[m] for m in every if m not in ("SeasonalNaive", "Ensamble")}
    end = f"{weekly['timestamp'].max().year + 2}-12-31"
    for scenario in SCENARIOS:
        for fill in FILLS:
            models[f"Armónico{scenario}{fill}"] = as_known_model(key, scenario, fill, end)
    ensembles = {"Ensamble": "ArmónicoCalendario", "EnsambleSinCalendario": "Armónico"}
    ensembles |= {f"Ensamble{v}": f"Armónico{v}" for v in VARIANTS}
    for name, harmonic in ensembles.items():
        # the same factories, so the backtest combines their predictions without refitting
        members = {m: models[m] for m in ("AutoARIMA", harmonic, "MSTL")}
        models[name] = partial(MedianEnsemble, members)
    three = {"EnsambleTres": [f"{m}Calendario" for m in ("AutoARIMA", "Armónico", "MSTL")]}
    for scenario in SCENARIOS:
        for inner in ("AutoARIMA", "MSTL"):
            models[f"{inner}{scenario}"] = as_known_adjusted(every[inner], key, scenario, end)
        harmonic = f"Armónico{scenario}{PACKAGE_FILL}"
        three[f"EnsambleTres{scenario}"] = [f"AutoARIMA{scenario}", harmonic, f"MSTL{scenario}"]
    for name, members in three.items():
        models[name] = partial(MedianEnsemble, {m: models[m] for m in members})
    run = backtest(weekly, models, length, WINDOWS, step, quantiles=WIS_QUANTILES)
    return window_rows(code, run)


if __name__ == "__main__":
    raise SystemExit(main(one, PAIRS, __doc__))
