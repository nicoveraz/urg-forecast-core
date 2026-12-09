"""Is the calendar better estimated inside the ARIMA than taken out before fitting it?

``AutoARIMACalendario`` (a member of ``Ensamble`` since 0.8.0) takes the effect of the
calendar out of the history with the regression of ``ArmónicoCalendario`` and fits
AutoARIMA on what is left. Its P80 loss is lower than AutoARIMA's in the median hospital,
but higher in one of every three. This script measures two other ways of giving the
calendar to the three members:

- ``...X``: the calendar variables as regressors of the ARIMA itself (a regression with
  ARIMA errors, the coefficients estimated together with the ARIMA), instead of the
  two-step adjustment. Only for AutoARIMA.
- ``...2``: the school holidays split in two variables, the winter break and the summer
  holidays, instead of one that shares a coefficient between a break of two weeks and a
  holiday of ten.

For each establishment it runs one rolling backtest (as ``calendario_ensamble.py``:
26-week windows 8 weeks apart by default) and compares each variant with the model of
0.8.0, alone and as a member of ``Ensamble``:

- ``EnsambleX``: AutoARIMAX in the place of AutoARIMACalendario;
- ``Ensamble2``: the three members with the school holidays split;
- ``EnsambleX2``: both changes;
- ``EnsambleSinARIMA``: AutoARIMA without calendar, to see what the calendar in the
  ARIMA adds to the ensemble at all.

Results are written as CSV. Not part of the installed package.

    uv run python experiments/calendario_arima.py --espejo CARPETA --out resultados/

The options are those of ``calendario_ensamble.py``.

Are the establishments where the calendar makes AutoARIMA worse always the same ones?
``--persistencia`` reads the results of a run and splits the windows of each
establishment in an earlier and a later half: if the calendar hurt some establishments
for a reason of their own, those that lose in one half would lose in the other.

    uv run python experiments/calendario_arima.py --persistencia resultados/
"""

from __future__ import annotations

import sys
import warnings
from functools import partial
from pathlib import Path

import numpy as np
import pandas as pd
from calendario_ensamble import WINDOWS, load_weekly, main, window_rows

WINTER_MONTHS = (6, 7, 8)  # the winter break falls between late June and early August
PAIRS = (  # (base, candidate)
    ("AutoARIMA", "AutoARIMACalendario"),
    ("AutoARIMA", "AutoARIMAX"),
    ("AutoARIMACalendario", "AutoARIMAX"),
    ("AutoARIMACalendario", "AutoARIMACalendario2"),
    ("AutoARIMACalendario", "AutoARIMAX2"),
    ("AutoARIMA", "AutoARIMAX2"),
    ("ArmónicoCalendario", "ArmónicoCalendario2"),
    ("MSTLCalendario", "MSTLCalendario2"),
    ("Ensamble", "EnsambleX"),
    ("Ensamble", "Ensamble2"),
    ("Ensamble", "EnsambleX2"),
    ("EnsambleSinARIMA", "Ensamble"),
    ("EnsambleSinARIMA", "EnsambleX"),
)
ENSEMBLES = {
    "Ensamble": ("AutoARIMACalendario", "ArmónicoCalendario", "MSTLCalendario"),  # 0.8.0
    "EnsambleX": ("AutoARIMAX", "ArmónicoCalendario", "MSTLCalendario"),
    "Ensamble2": ("AutoARIMACalendario2", "ArmónicoCalendario2", "MSTLCalendario2"),
    "EnsambleX2": ("AutoARIMAX2", "ArmónicoCalendario2", "MSTLCalendario2"),
    "EnsambleSinARIMA": ("AutoARIMA", "ArmónicoCalendario", "MSTLCalendario"),
}


def split_school(regressor):
    """The calendar with ``school_holiday`` split in ``school_winter`` and ``school_summer``."""
    from urgencias_core.regressors import Regressor

    def load() -> pd.DataFrame:
        df = regressor.load()
        winter = pd.to_datetime(df["timestamp"]).dt.month.isin(WINTER_MONTHS)
        df["school_winter"] = df["school_holiday"].where(winter, 0.0)
        df["school_summer"] = df["school_holiday"].where(~winter, 0.0)
        return df

    columns = ("holidays", "bridge_days", "school_winter", "school_summer")
    return Regressor(name="calendario2", load=load, columns=columns, known_future=True)


class ArimaRegressors:
    """AutoARIMA with external regressors in the model: a regression with ARIMA errors.

    The values of the regressors follow the rule of ``HarmonicExogenous`` (what is
    published at the forecast origin). A column without variation in the history is left
    out of that fit.
    """

    def __init__(self, regressor, season_length: int, **arima) -> None:
        self.regressor = regressor
        self.season_length = season_length
        self.arima = arima

    def _values(self, ts) -> np.ndarray:
        return self._table._exog(pd.Series(pd.to_datetime(ts)).reset_index(drop=True))

    def fit(self, history: pd.DataFrame, target_col: str) -> None:
        from statsforecast.models import AutoARIMA

        from urgencias_core.models.exogenous import HarmonicExogenous

        ts = pd.to_datetime(history["timestamp"]).reset_index(drop=True)
        self._last = ts.iloc[-1]
        self._table = HarmonicExogenous.from_regressor(self.regressor)
        self._table._origin = self._last
        self._table._fill = {}
        X = self._values(ts)
        self._keep = np.ptp(X, axis=0) > 0
        y = history[target_col].to_numpy(dtype=float)
        self._model = AutoARIMA(season_length=self.season_length, **self.arima)
        self._model.fit(y, X=X[:, self._keep] if self._keep.any() else None)

    def predict(self, horizon) -> pd.DataFrame:
        from urgencias_core.models.baselines import _quantile_to_level
        from urgencias_core.models.protocol import future_index

        idx = future_index(self._last, horizon)
        X = self._values(idx)[:, self._keep] if self._keep.any() else None
        levels = sorted({_quantile_to_level(q) for q in horizon.quantiles if q != 0.5})
        pred = self._model.predict(h=horizon.length, X=X, level=levels)
        out = pd.DataFrame({"timestamp": idx})
        for q, col in zip(horizon.quantiles, horizon.quantile_columns, strict=True):
            side = "hi" if q > 0.5 else "lo"
            key = "mean" if q == 0.5 else f"{side}-{_quantile_to_level(q)}"
            out[col] = np.asarray(pred[key], dtype=float)
        return out


def one(args: tuple[str, str, str, str, int, int]) -> pd.DataFrame:
    """The backtest of one establishment: each way of giving the calendar to the members."""
    code, region, cache, serie, length, step = args
    warnings.filterwarnings("ignore")
    from urgencias_core.data.series import SEASON_WEEKS
    from urgencias_core.eval.backtest import backtest
    from urgencias_core.eval.metrics import WIS_QUANTILES
    from urgencias_core.features.calendar import school_region
    from urgencias_core.models.ensemble import MedianEnsemble
    from urgencias_core.models.exogenous import HarmonicExogenous, RegressorAdjusted
    from urgencias_core.models.registry import FAST_ARIMA, default_models
    from urgencias_core.regressors import calendar

    weekly = load_weekly(code, cache, serie)
    if weekly is None:
        return pd.DataFrame()
    key = school_region(region) if region else None
    every = default_models(key)
    names = ("AutoARIMA", "AutoARIMACalendario", "ArmónicoCalendario", "MSTLCalendario")
    models = {m: every[m] for m in names}
    whole, split = calendar(region=key), split_school(calendar(region=key))
    arima = dict(season_length=SEASON_WEEKS, **FAST_ARIMA)
    models["AutoARIMAX"] = partial(ArimaRegressors, whole, **arima)
    models["AutoARIMAX2"] = partial(ArimaRegressors, split, **arima)
    models["ArmónicoCalendario2"] = partial(HarmonicExogenous.from_regressor, split)
    for name in ("AutoARIMA", "MSTL"):
        models[f"{name}Calendario2"] = partial(RegressorAdjusted.from_regressor, every[name], split)
    for name, members in ENSEMBLES.items():
        # the same factories, so the backtest combines their predictions without refitting
        models[name] = partial(MedianEnsemble, {m: models[m] for m in members})
    run = backtest(weekly, models, length, WINDOWS, step, quantiles=WIS_QUANTILES)
    out = window_rows(code, run)
    failed = run.failed
    if failed:
        print(code, "fallas:", {m: e[:80] for m, e in failed.items()}, flush=True)
    return out


PERSISTENCE_PAIRS = (
    ("AutoARIMA", "AutoARIMACalendario"),
    ("AutoARIMACalendario", "AutoARIMAX"),
    ("EnsambleSinARIMA", "Ensamble"),
)


def persistence(folder: Path, pairs=PERSISTENCE_PAIRS, metric: str = "qloss_80") -> str:
    """For each pair, the change of each establishment in the earlier and in the later
    half of its windows: how many lose in each half and in both, how many would lose in
    both if the halves had nothing to do with each other, and the rank correlation."""
    res = pd.read_csv(folder / "puntajes_por_ventana.csv", dtype={"code": str})
    res["origin"] = pd.to_datetime(res["origin"])
    lines = [
        f"{res['code'].nunique()} establecimientos, mitad anterior y posterior de las ventanas"
    ]
    for base, cand in pairs:
        both = res[res["model"].isin((base, cand))]
        wide = both.pivot_table(index=["code", "origin"], columns="model", values=metric)
        wide = wide.dropna().reset_index()
        late = wide["origin"] > wide["origin"].median()
        halves = []
        for part in (wide[~late], wide[late]):
            mean = part.groupby("code")[[base, cand]].mean()
            halves.append(mean[cand] / mean[base] - 1)
        early, later = (h.reindex(halves[0].index.intersection(halves[1].index)) for h in halves)
        worse = (early > 0, later > 0)
        expected = worse[0].mean() * worse[1].mean() * len(early)
        lines.append(
            f"{cand} frente a {base}: empeora en {int(worse[0].sum())} y {int(worse[1].sum())} "
            f"de {len(early)}; en las dos mitades, {int((worse[0] & worse[1]).sum())} "
            f"(si no tuvieran relación: {expected:.1f}); correlación de rangos "
            f"{early.rank().corr(later.rank()):+.2f}"
        )
    return "\n".join(lines)


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "--persistencia":
        text = persistence(Path(sys.argv[2]))
        (Path(sys.argv[2]) / "persistencia.txt").write_text(text + "\n", encoding="utf-8")
        print(text)
        raise SystemExit(0)
    raise SystemExit(main(one, PAIRS, __doc__))
