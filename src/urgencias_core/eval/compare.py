"""Paired comparison of two models over many backtest windows: does a regressor help?

The usual backtest (three windows) picks a model, but cannot tell whether a new regressor
really helps one establishment: with few windows the difference is mostly noise.
:func:`compare_models` fits both models on the same windows (many origins, a few weeks
apart, spanning several seasons) and reports:

- the median relative change in P80 quantile loss per window (negative = candidate better),
  or in any other score column passed as ``metric`` (see
  :data:`~urgencias_core.eval.metrics.CRITERIA`);
- a confidence interval for that median change, which says how large the difference may
  be and not only whether there is one (:func:`median_interval`);
- how many windows the candidate wins, with an exact two-sided sign test;
- the same split by season (winter windows, May-September, versus the rest), because a
  respiratory-virus regressor should matter in winter if it matters at all;
- a verdict in plain Spanish: "mejora", "empeora" or "sin diferencia clara".

The verdict is per establishment. When you check many establishments, expect about one in
twenty to come out "mejora" or "empeora" by chance at ``alpha=0.05``.

With few dozen windows the verdict of one establishment is a weak signal: the windows are
counted back from the last week of data, so one more week moves all of them, and a model
that wins two windows out of three sits right at the threshold. ``positions`` runs the
comparison at several positions of the windows (dropping 0, 1, 2... of the last weeks) and
combines them, which gives a verdict that does not depend on the week it is run, at that
many times the cost (see ``docs/regresores.md``).

What holds a conclusion is that the effect repeats across establishments.
:func:`compare_establishments` runs the comparison in several of them and reads the results
together (:class:`PooledComparison`): each establishment counts once, with the change of its
loss over all its windows, and the summary gives in how many the candidate does better, the
median change with its confidence interval and a joint verdict.
:func:`pool_comparisons` does the same from comparisons already run.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from math import comb

import numpy as np
import pandas as pd

from urgencias_core.eval.backtest import MIN_TRAIN_WEEKS, backtest
from urgencias_core.eval.metrics import (
    CRITERIA,
    DEFAULT_CRITERION,
    QUANTILES,
    criterion_label,
    quantiles_for,
)
from urgencias_core.models.protocol import Forecaster

WINTER_MONTHS = (5, 6, 7, 8, 9)


def sign_test(wins: int, n: int) -> float:
    """Exact two-sided sign test p-value for ``wins`` successes in ``n`` ties-free trials."""
    if n == 0:
        return 1.0
    k = min(wins, n - wins)
    p = 2 * sum(comb(n, i) for i in range(k + 1)) / 2**n
    return float(min(1.0, p))


def median_interval(values, level: float = 0.95) -> tuple[float, float]:
    """Confidence interval for the median of ``values``, from its order statistics.

    It assumes nothing about the shape of the distribution, only that the values are
    independent, and it is the mirror of :func:`sign_test`: the interval leaves zero out
    exactly when the sign test rejects at ``1 - level`` (ties aside). Returns
    ``(nan, nan)`` when there are too few values for that level (fewer than 6 at 95 %).
    """
    x = np.sort(np.asarray(values, dtype=float))
    x = x[~np.isnan(x)]
    n = len(x)
    tail, cdf, j = (1 - level) / 2, 0.0, 0
    for i in range(n + 1):  # the largest j with P(Binomial(n, 1/2) <= j - 1) <= tail
        cdf += comb(n, i) / 2**n
        if cdf > tail:
            break
        j = i + 1
    if j == 0:
        return float("nan"), float("nan")
    return float(x[j - 1]), float(x[n - j])


def paired_windows(
    history: pd.DataFrame,
    models: dict[str, Callable[[], Forecaster]],
    horizon_weeks: int = 4,
    origins: int = 36,
    step: int = 4,
    min_train_weeks: int = MIN_TRAIN_WEEKS,
    quantiles: tuple[float, ...] = QUANTILES,
) -> pd.DataFrame:
    """Per-window scores of each model on the same rolling windows.

    Returns one row per (window, model): ``origin`` (last training week), ``model`` and
    every :func:`~urgencias_core.eval.metrics.score` column. Windows run backwards from
    the end of ``history``, ``step`` weeks apart, while at least ``min_train_weeks`` remain
    for training. A model that fails on a window is left out of that window.
    """
    scores = backtest(
        history, models, horizon_weeks, origins, step, min_train_weeks, quantiles
    ).scores()
    return scores if not scores.empty else pd.DataFrame(columns=["origin", "model", *CRITERIA])


@dataclass
class Comparison:
    """Result of :func:`compare_models` (candidate against base)."""

    base: str
    candidate: str
    # origin, base, candidate, rel_change, winter; and position when there are several
    windows: pd.DataFrame
    horizon_weeks: int
    alpha: float = 0.05
    metric: str = DEFAULT_CRITERION  # score column compared in each window (lower is better)

    @property
    def n(self) -> int:
        return len(self.windows)

    @property
    def positions(self) -> int:
        """How many positions of the windows were combined (1: the usual comparison)."""
        w = self.windows
        return int(w["position"].nunique()) if "position" in w.columns and len(w) else 1

    def _stats(self, w: pd.DataFrame) -> dict:
        diff = w["candidate"] - w["base"]
        wins, losses = int((diff < 0).sum()), int((diff > 0).sum())
        if self.positions > 1:
            # The windows of two positions overlap, so they cannot be pooled as if they
            # were independent. Twice the median p-value is valid whatever the dependence
            # between the positions, and the interval follows the same rule: the median
            # of the bounds of each position, at the level that matches alpha / 2.
            parts = [g for _, g in w.groupby("position")]
            ps, lows, highs = [], [], []
            for g in parts:
                d = g["candidate"] - g["base"]
                ps.append(sign_test(int((d < 0).sum()), int((d != 0).sum())))
                lo, hi = median_interval(g["rel_change"], 1 - self.alpha / 2)
                lows.append(lo)
                highs.append(hi)
            p = float(min(1.0, 2 * np.median(ps))) if ps else 1.0
            low = float(np.median(lows)) if ps else float("nan")
            high = float(np.median(highs)) if ps else float("nan")
        else:
            p = sign_test(wins, wins + losses)
            low, high = median_interval(w["rel_change"], 1 - self.alpha)
        return {
            "ventanas": len(w),
            "cambio_mediano": float(w["rel_change"].median()) if len(w) else float("nan"),
            "ic_bajo": low,
            "ic_alto": high,
            "cambio_total": float(w["candidate"].sum() / w["base"].sum() - 1)
            if len(w) and w["base"].sum() > 0
            else float("nan"),
            "gana": wins,
            "pierde": losses,
            "p": p,
        }

    def interval(self) -> tuple[float, float]:
        """Confidence interval (level ``1 - alpha``) for the median relative change of
        the score per window. Negative values mean the candidate is better."""
        s = self._stats(self.windows)
        return s["ic_bajo"], s["ic_alto"]

    def summary(self) -> pd.DataFrame:
        """Stats for all windows, winter windows and the rest (one row each)."""
        w = self.windows
        parts = {"todas": w, "invierno": w[w["winter"]], "resto": w[~w["winter"]]}
        return pd.DataFrame({k: self._stats(v) for k, v in parts.items()}).T

    @property
    def verdict(self) -> str:
        s = self._stats(self.windows)
        if s["p"] >= self.alpha:
            return "sin diferencia clara"
        return "mejora" if s["gana"] > s["pierde"] else "empeora"

    def text(self) -> str:
        """A short Spanish summary, e.g. for a report or the demo."""
        s = self._stats(self.windows)
        where = f" en {self.positions} posiciones" if self.positions > 1 else ""
        level = f"{100 * (1 - self.alpha):.0f}"
        between = ""
        if not np.isnan(s["ic_bajo"]):
            between = (
                f" (entre {100 * s['ic_bajo']:+.1f} % y {100 * s['ic_alto']:+.1f} %, "
                f"con {level} % de confianza)"
            )
        return (
            f"{self.candidate} frente a {self.base}, {s['ventanas']} ventanas de "
            f"{self.horizon_weeks} semanas{where}: gana {s['gana']}, pierde {s['pierde']} "
            f"(p = {s['p']:.2f}); cambio mediano de la {criterion_label(self.metric)} "
            f"{100 * s['cambio_mediano']:+.1f} %{between}. Veredicto: {self.verdict}."
        )


def _comparison(
    long: pd.DataFrame, bname: str, cname: str, horizon_weeks: int, alpha: float, metric: str
) -> Comparison:
    if metric not in long.columns:
        raise ValueError(f"métrica desconocida: {metric!r}; usa una de {', '.join(CRITERIA)}")
    sub = long[long["model"].isin([bname, cname])]
    several = "position" in sub.columns and sub["position"].nunique() > 1
    index = ["position", "origin"] if several else "origin"
    wide = sub.pivot(index=index, columns="model", values=metric)
    wide = wide.reindex(columns=[bname, cname]).dropna()
    wide = wide.rename(columns={bname: "base", cname: "candidate"}).reset_index()
    wide.columns.name = None
    wide["rel_change"] = wide["candidate"] / wide["base"].where(wide["base"] > 0) - 1
    first_target = pd.to_datetime(wide["origin"]) + pd.Timedelta(weeks=1)
    wide["winter"] = first_target.dt.month.isin(WINTER_MONTHS)
    wide = wide.sort_values("origin").reset_index(drop=True)
    return Comparison(bname, cname, wide, horizon_weeks, alpha, metric)


def compare_many(
    history: pd.DataFrame,
    base: tuple[str, Callable[[], Forecaster]],
    candidates: dict[str, Callable[[], Forecaster]],
    horizon_weeks: int = 4,
    origins: int = 36,
    step: int = 4,
    min_train_weeks: int = MIN_TRAIN_WEEKS,
    alpha: float = 0.05,
    metric: str = DEFAULT_CRITERION,
    positions: int = 1,
) -> dict[str, Comparison]:
    """Like :func:`compare_models` for several candidates, fitting the base only once."""
    bname, bf = base
    if bname in candidates:
        raise ValueError("base and candidates need different names")
    if not 1 <= positions <= step:
        raise ValueError(f"positions must be between 1 and step ({step}), not {positions}")
    parts = []
    for drop in range(positions):  # position k: the windows without the last k weeks
        part = paired_windows(
            history.iloc[: len(history) - drop],
            {bname: bf, **candidates},
            horizon_weeks,
            origins,
            step,
            min_train_weeks,
            quantiles_for(metric),
        )
        parts.append(part.assign(position=drop) if positions > 1 else part)
    long = pd.concat(parts, ignore_index=True) if positions > 1 else parts[0]
    return compare_scores(long, bname, list(candidates), horizon_weeks, alpha, metric)


def compare_scores(
    scores: pd.DataFrame,
    base: str,
    candidates: list[str],
    horizon_weeks: int,
    alpha: float = 0.05,
    metric: str = DEFAULT_CRITERION,
) -> dict[str, Comparison]:
    """The comparisons of :func:`compare_many` from a backtest already run.

    ``scores`` is ``Backtest.scores()`` (or :func:`paired_windows`). Use it to run the
    backtest once and both compare the models and look at what each one predicted. With a
    ``position`` column, the scores of several positions of the windows are combined.
    """
    if base in candidates:
        raise ValueError("base and candidates need different names")
    return {c: _comparison(scores, base, c, horizon_weeks, alpha, metric) for c in candidates}


def compare_models(
    history: pd.DataFrame,
    base: tuple[str, Callable[[], Forecaster]],
    candidate: tuple[str, Callable[[], Forecaster]],
    horizon_weeks: int = 4,
    origins: int = 36,
    step: int = 4,
    min_train_weeks: int = MIN_TRAIN_WEEKS,
    alpha: float = 0.05,
    metric: str = DEFAULT_CRITERION,
    positions: int = 1,
) -> Comparison:
    """Paired backtest of ``candidate`` against ``base`` (each a ``(name, factory)`` pair).

    Defaults: 4-week windows, up to 36 origins 4 weeks apart (about three winters), at least
    two years of training, compared on the P80 quantile loss (``metric``: any column of
    :data:`~urgencias_core.eval.metrics.CRITERIA`). Only windows where both models fit are
    compared.

    ``positions`` (1 to ``step``) repeats the comparison without the last 1, 2... weeks of
    ``history``, which moves every window, and combines the results: the verdict uses twice
    the median p-value of the positions and no longer depends on the week it is run. With
    ``positions=step`` every week of the period is forecast from every distance. It costs
    ``positions`` backtests.
    """
    cname, cf = candidate
    if base[0] == cname:
        raise ValueError("base and candidate need different names")
    out = compare_many(
        history,
        base,
        {cname: cf},
        horizon_weeks,
        origins,
        step,
        min_train_weeks,
        alpha,
        metric,
        positions,
    )
    return out[cname]


def _total_change(w: pd.DataFrame) -> float:
    """Change of the loss summed over the windows ``w`` (candidate over base, minus 1)."""
    base = w["base"].sum()
    return float(w["candidate"].sum() / base - 1) if len(w) and base > 0 else float("nan")


def pooled_stats(changes, alpha: float = 0.05) -> dict:
    """Several establishments read together, from the relative change of each one.

    ``changes`` holds one value per establishment (negative: the candidate does better
    there); missing values are left out. Returns how many there are
    (``establecimientos``), in how many the candidate does better and worse (``mejor``,
    ``peor``), the exact sign test of that split (``p``), the median change
    (``cambio_mediano``) with its confidence interval (``ic_bajo``, ``ic_alto``, from
    :func:`median_interval`) and the ``veredicto``: "mejora" or "empeora" when ``p`` is
    under ``alpha``, "sin diferencia clara" otherwise.

    The test takes the establishments as independent. They share the weeks, so an
    outbreak that hits all of them at once makes it somewhat optimistic.
    """
    x = np.asarray(list(changes), dtype=float)
    x = x[~np.isnan(x)]
    better, worse = int((x < 0).sum()), int((x > 0).sum())
    p = sign_test(better, better + worse)
    low, high = median_interval(x, 1 - alpha)
    verdict = "sin diferencia clara"
    if p < alpha:
        verdict = "mejora" if better > worse else "empeora"
    return {
        "establecimientos": int(len(x)),
        "cambio_mediano": float(np.median(x)) if len(x) else float("nan"),
        "ic_bajo": low,
        "ic_alto": high,
        "mejor": better,
        "peor": worse,
        "p": p,
        "veredicto": verdict,
    }


@dataclass
class PooledComparison:
    """The comparison of the same two models in several establishments, read together.

    Result of :func:`compare_establishments` and :func:`pool_comparisons`. Each
    establishment counts once, whatever its size: its value is the change of the loss
    summed over its windows.
    """

    base: str
    candidate: str
    comparisons: dict[str, Comparison]  # by establishment, those with at least one window
    horizon_weeks: int
    alpha: float = 0.05
    metric: str = DEFAULT_CRITERION

    @property
    def n(self) -> int:
        """How many establishments were compared."""
        return len(self.comparisons)

    @property
    def establishments(self) -> pd.DataFrame:
        """One row per establishment: its windows, the change of its loss (all the
        windows, the winter ones and the rest) and its own verdict."""
        rows = {}
        for key, cmp in self.comparisons.items():
            w = cmp.windows
            diff = w["candidate"] - w["base"]
            rows[key] = {
                "ventanas": len(w),
                "cambio": _total_change(w),
                "cambio_invierno": _total_change(w[w["winter"]]),
                "cambio_resto": _total_change(w[~w["winter"]]),
                "gana": int((diff < 0).sum()),
                "pierde": int((diff > 0).sum()),
                "veredicto": cmp.verdict,
            }
        columns = ["ventanas", "cambio", "cambio_invierno", "cambio_resto", "gana", "pierde"]
        return pd.DataFrame.from_dict(rows, orient="index", columns=[*columns, "veredicto"])

    def _stats(self, column: str, winter: bool | None) -> dict:
        out = pooled_stats(self.establishments[column], self.alpha)
        base = cand = 0.0
        for cmp in self.comparisons.values():  # each establishment's mean loss per window
            w = cmp.windows if winter is None else cmp.windows[cmp.windows["winter"] == winter]
            if len(w):
                base += w["base"].mean()
                cand += w["candidate"].mean()
        out["cambio_total"] = cand / base - 1 if base > 0 else float("nan")
        return out

    def summary(self) -> pd.DataFrame:
        """:func:`pooled_stats` for all the windows, the winter ones and the rest (one row
        each), plus ``cambio_total``: the change of the loss added over the establishments,
        where the large ones weigh more."""
        parts = {
            "todas": self._stats("cambio", None),
            "invierno": self._stats("cambio_invierno", True),
            "resto": self._stats("cambio_resto", False),
        }
        return pd.DataFrame(parts).T

    def interval(self) -> tuple[float, float]:
        """Confidence interval (level ``1 - alpha``) for the change of the median
        establishment. Negative values mean the candidate is better."""
        s = self._stats("cambio", None)
        return s["ic_bajo"], s["ic_alto"]

    @property
    def verdict(self) -> str:
        return self._stats("cambio", None)["veredicto"]

    def text(self) -> str:
        """A short Spanish summary, e.g. for a report or the demo."""
        s = self._stats("cambio", None)
        level = f"{100 * (1 - self.alpha):.0f}"
        between = ""
        if not np.isnan(s["ic_bajo"]):
            between = (
                f" (entre {100 * s['ic_bajo']:+.1f} % y {100 * s['ic_alto']:+.1f} %, "
                f"con {level} % de confianza)"
            )
        return (
            f"{self.candidate} frente a {self.base} en {s['establecimientos']} "
            f"establecimientos, ventanas de {self.horizon_weeks} semanas: rinde más en "
            f"{s['mejor']} y menos en {s['peor']} (p = {s['p']:.2f}); cambio mediano de la "
            f"{criterion_label(self.metric)} {100 * s['cambio_mediano']:+.1f} %{between}. "
            f"Veredicto: {s['veredicto']}."
        )


def pool_comparisons(
    comparisons: Mapping[str, Comparison], alpha: float | None = None
) -> PooledComparison:
    """Read together the comparisons of the same two models in several establishments.

    ``comparisons`` maps each establishment to its :class:`Comparison` (from
    :func:`compare_models` or :func:`compare_scores`); those without windows are left
    out. ``alpha`` defaults to that of the comparisons.
    """
    kept = {str(k): c for k, c in comparisons.items() if c.n > 0}
    if not kept:
        raise ValueError("no comparison has any window")
    first = next(iter(kept.values()))
    for c in kept.values():
        same = (c.base, c.candidate, c.metric, c.horizon_weeks) == (
            first.base,
            first.candidate,
            first.metric,
            first.horizon_weeks,
        )
        if not same:
            raise ValueError("the comparisons differ in models, metric or horizon")
    return PooledComparison(
        first.base,
        first.candidate,
        kept,
        first.horizon_weeks,
        first.alpha if alpha is None else alpha,
        first.metric,
    )


Factory = Callable[[], Forecaster]


def compare_establishments(
    histories: Mapping[str, pd.DataFrame],
    base: tuple[str, Factory | Mapping[str, Factory]],
    candidate: tuple[str, Factory | Mapping[str, Factory]],
    horizon_weeks: int = 4,
    origins: int = 36,
    step: int = 4,
    min_train_weeks: int = MIN_TRAIN_WEEKS,
    alpha: float = 0.05,
    metric: str = DEFAULT_CRITERION,
    positions: int = 1,
) -> PooledComparison:
    """:func:`compare_models` in several establishments, read together.

    ``histories`` maps each establishment to its weekly history. ``base`` and
    ``candidate`` are ``(name, factory)`` pairs as in :func:`compare_models`; when the
    model depends on the establishment (the school calendar of its region), give a
    mapping from establishment to factory in the factory's place. The other arguments
    are those of :func:`compare_models`, applied to each establishment.

    Returns a :class:`PooledComparison`. Establishments without enough history for a
    window are left out; it raises ``ValueError`` when none has one. It fits both models
    in every window of every establishment, one after another.
    """

    def factory_for(pair, key) -> Factory:
        f = pair[1]
        if isinstance(f, Mapping):
            if key not in f:
                raise ValueError(f"{pair[0]} has no factory for {key!r}")
            return f[key]
        return f

    out = {}
    for key, history in histories.items():
        out[key] = compare_models(
            history,
            (base[0], factory_for(base, key)),
            (candidate[0], factory_for(candidate, key)),
            horizon_weeks,
            origins,
            step,
            min_train_weeks,
            alpha,
            metric,
            positions,
        )
    return pool_comparisons(out, alpha)


__all__ = [
    "Comparison",
    "PooledComparison",
    "WINTER_MONTHS",
    "compare_establishments",
    "compare_many",
    "compare_models",
    "compare_scores",
    "median_interval",
    "paired_windows",
    "pool_comparisons",
    "pooled_stats",
    "sign_test",
]
