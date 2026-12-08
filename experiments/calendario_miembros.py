"""Does the calendar help the other two members of Ensamble, AutoARIMA and MSTL?

In 0.7.0 the harmonic member of ``Ensamble`` knew the holidays and the school calendar of
the establishment's region (``ArmónicoCalendario``); AutoARIMA and MSTL did not. This
script gives them the same variables with a wrapper that works for any model
(``urgencias_core.models.exogenous.RegressorAdjusted``, written for this measurement):

1. the effect of each calendar variable is estimated with the regression of
   ``ArmónicoCalendario`` (trend, annual cycle and the three variables);
2. that effect is taken out of the history and the model is fitted on what is left;
3. the effect of the forecast weeks, known in advance, is added to every quantile.

For each establishment it runs one rolling backtest (as ``calendario_ensamble.py``:
26-week windows 8 weeks apart by default) and compares each wrapped model with the plain
one, and the ensembles built with them with ``Ensamble`` as it was in 0.7.0:

- ``EnsambleARIMA``: AutoARIMA with calendar, ArmónicoCalendario, MSTL;
- ``EnsambleMSTL``: AutoARIMA, ArmónicoCalendario, MSTL with calendar;
- ``EnsambleTodos``: the three members with calendar. The default since this measurement.

Results are written as CSV. Not part of the installed package.

    uv run python experiments/calendario_miembros.py --espejo CARPETA --out resultados/

The options are those of ``calendario_ensamble.py``.
"""

from __future__ import annotations

import warnings
from functools import partial

import pandas as pd
from calendario_ensamble import WINDOWS, load_weekly, main, window_rows

PAIRS = (  # (base, candidate)
    ("AutoARIMA", "AutoARIMACalendario"),
    ("MSTL", "MSTLCalendario"),
    ("Armónico", "ArmónicoCalendario"),
    ("Ensamble", "EnsambleARIMA"),
    ("Ensamble", "EnsambleMSTL"),
    ("Ensamble", "EnsambleTodos"),
)
ENSEMBLES = {
    "Ensamble": ("AutoARIMA", "ArmónicoCalendario", "MSTL"),  # the default of 0.7.0
    "EnsambleARIMA": ("AutoARIMACalendario", "ArmónicoCalendario", "MSTL"),
    "EnsambleMSTL": ("AutoARIMA", "ArmónicoCalendario", "MSTLCalendario"),
    "EnsambleTodos": ("AutoARIMACalendario", "ArmónicoCalendario", "MSTLCalendario"),
}


def one(args: tuple[str, str, str, str, int, int]) -> pd.DataFrame:
    """The backtest of one establishment: the members with and without the calendar."""
    code, region, cache, serie, length, step = args
    warnings.filterwarnings("ignore")
    from urgencias_core.eval.backtest import backtest
    from urgencias_core.eval.metrics import WIS_QUANTILES
    from urgencias_core.features.calendar import school_region
    from urgencias_core.models.ensemble import MedianEnsemble
    from urgencias_core.models.exogenous import RegressorAdjusted
    from urgencias_core.models.registry import default_models
    from urgencias_core.regressors import calendar

    weekly = load_weekly(code, cache, serie)
    if weekly is None:
        return pd.DataFrame()
    key = school_region(region) if region else None
    every = default_models(key)
    models = {m: every[m] for m in ("AutoARIMA", "Armónico", "ArmónicoCalendario", "MSTL")}
    for name in ("AutoARIMA", "MSTL"):
        wrapped = partial(RegressorAdjusted.from_regressor, every[name], calendar(region=key))
        models[f"{name}Calendario"] = wrapped
    for name, members in ENSEMBLES.items():
        # the same factories, so the backtest combines their predictions without refitting
        models[name] = partial(MedianEnsemble, {m: models[m] for m in members})
    run = backtest(weekly, models, length, WINDOWS, step, quantiles=WIS_QUANTILES)
    return window_rows(code, run)


if __name__ == "__main__":
    raise SystemExit(main(one, PAIRS, __doc__))
