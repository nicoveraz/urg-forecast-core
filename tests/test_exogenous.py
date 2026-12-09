"""The generic external-regressor model and the paired comparison (synthetic data only)."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from urgencias_core.eval.compare import compare_models, sign_test
from urgencias_core.models.exogenous import (
    HarmonicExogenous,
    HarmonicFluNet,
    RegressorAdjusted,
)
from urgencias_core.models.harmonic import HarmonicRegression
from urgencias_core.models.protocol import HorizonSpec

N = 260
TS = pd.date_range("2021-01-04", periods=N, freq="W-MON")


def _signal(seed: int = 1) -> np.ndarray:
    """A seasonal series with a random onset each year, like a viral season."""
    rng = np.random.default_rng(seed)
    t = np.arange(N + 60)
    shift = np.repeat(rng.integers(-6, 7, size=(N + 60) // 52 + 1), 52)[: N + 60]
    return np.clip(np.sin(2 * np.pi * (t - shift) / 52.18), 0, None) + rng.normal(0, 0.05, N + 60)


def _regressor() -> pd.DataFrame:
    ts = pd.date_range(TS[0] - pd.Timedelta(weeks=10), periods=N + 60, freq="W-MON")
    return pd.DataFrame({"timestamp": ts, "x": _signal()})


def _history(reg: pd.DataFrame, lag: int, beta: float) -> pd.DataFrame:
    x = reg.set_index("timestamp")["x"]
    driver = (TS - pd.Timedelta(weeks=lag)).map(x).to_numpy(dtype=float)
    noise = np.random.default_rng(0).normal(0, 10, N)
    return pd.DataFrame({"timestamp": TS, "count": 1000 + beta * driver + noise})


@pytest.mark.parametrize("future", ["climatology", "forecast"])
def test_never_uses_unpublished_weeks(future: str) -> None:
    reg = _regressor()
    hist = _history(reg, lag=1, beta=200)
    cutoff = hist["timestamp"].iloc[-1] - pd.Timedelta(weeks=2)
    tampered = reg.copy()
    tampered.loc[tampered["timestamp"] > cutoff, "x"] = 99.0
    lag = 1 if future == "forecast" else 2
    h = HorizonSpec(grain="W-MON", length=6)
    preds = []
    for r in (reg, tampered):
        m = HarmonicExogenous(r, ["x"], lag_weeks=lag, report_delay_weeks=2, future=future)
        m.fit(hist, "count")
        preds.append(m.predict(h))
    pd.testing.assert_frame_equal(*preds)


def test_projection_follows_the_current_season_and_stays_in_range() -> None:
    reg = _regressor()
    hist = _history(reg, lag=0, beta=200)
    m = HarmonicExogenous(reg, ["x"], lag_weeks=0, report_delay_weeks=2, future="forecast")
    m.fit(hist, "count")
    path = m.regressor_path(HorizonSpec(grain="W-MON", length=8))
    assert len(path) == 8 and path["x"].notna().all()
    assert path["x"].between(reg["x"].min(), reg["x"].max()).all()


def test_climatology_needs_lag_at_least_delay_and_columns_must_exist() -> None:
    with pytest.raises(ValueError, match="future='forecast'"):
        HarmonicExogenous(_regressor(), ["x"], lag_weeks=1, report_delay_weeks=2)
    HarmonicExogenous(_regressor(), ["x"], lag_weeks=1, report_delay_weeks=2, future="forecast")
    with pytest.raises(ValueError, match="future must be"):
        HarmonicExogenous(_regressor(), ["x"], future="magic")
    m = HarmonicExogenous(_regressor(), ["y"])
    with pytest.raises(ValueError, match="lacks columns"):
        m.fit(_history(_regressor(), 0, 0), "count")


def test_regressor_adjusted_gives_a_known_event_to_a_model_without_regressors() -> None:
    from urgencias_core.models.baselines import SeasonalNaiveBaseline

    # an event that moves from year to year (like a winter break), known ahead
    ts = pd.date_range(TS[0], periods=N + 30, freq="W-MON")
    rng = np.random.default_rng(3)
    event = np.zeros(N + 30)
    for start in range(20, N + 30, 52):
        event[start + rng.integers(-4, 5)] = 1.0
    event[N + 3] = 1.0  # one in the forecast weeks, where none fell in earlier years
    table = pd.DataFrame({"timestamp": ts, "event": event})
    season = 100 * np.sin(2 * np.pi * np.arange(N) / 52.18)
    hist = pd.DataFrame(
        {"timestamp": TS, "count": 1000 + season - 300 * event[:N] + rng.normal(0, 5, N)}
    )
    h = HorizonSpec(grain="W-MON", length=8)

    model = RegressorAdjusted(SeasonalNaiveBaseline, table, ["event"], known_future=True)
    with pytest.raises(RuntimeError, match="before fit"):
        model.predict(h)
    model.fit(hist, "count")
    pred = model.predict(h)
    plain = SeasonalNaiveBaseline()
    plain.fit(hist, "count")
    base = plain.predict(h)
    # the event week dips by about its effect; the plain model does not know about it
    assert pred["q50"].iloc[3] < base["q50"].iloc[3] - 200
    effect = model._regression.effect(pred["timestamp"])
    assert effect[3] == pytest.approx(-300, abs=30) and np.allclose(np.delete(effect, 3), 0)
    # every quantile moves by the same amount: the inner model's forecast plus the effect
    inner = SeasonalNaiveBaseline()
    adjusted = hist.assign(count=hist["count"] - model._regression.effect(hist["timestamp"]))
    inner.fit(adjusted, "count")
    for col in h.quantile_columns:
        np.testing.assert_allclose(pred[col], inner.predict(h)[col] + effect)
    # bad arguments fail when the model is built
    with pytest.raises(ValueError, match="future"):
        RegressorAdjusted(SeasonalNaiveBaseline, table, ["event"], future="nada")


def test_regressor_adjusted_never_uses_unpublished_weeks() -> None:
    reg = _regressor()
    hist = _history(reg, lag=2, beta=200)
    tampered = reg.copy()
    cutoff = hist["timestamp"].iloc[-1] - pd.Timedelta(weeks=2)
    tampered.loc[tampered["timestamp"] > cutoff, "x"] = 99.0
    h = HorizonSpec(grain="W-MON", length=6)
    preds = []
    for r in (reg, tampered):
        m = RegressorAdjusted(HarmonicRegression, r, ["x"], lag_weeks=2, report_delay_weeks=2)
        m.fit(hist, "count")
        preds.append(m.predict(h))
    pd.testing.assert_frame_equal(*preds)


def test_flunet_is_an_instance_of_the_generic_model() -> None:
    assert issubclass(HarmonicFluNet, HarmonicExogenous)
    m = HarmonicFluNet(future="forecast", lag_weeks=1)
    assert m.columns == ("flu", "rsv") and m.report_delay_weeks == 2


def test_sign_test() -> None:
    assert sign_test(0, 0) == 1.0
    assert sign_test(5, 10) == 1.0
    assert sign_test(10, 10) == pytest.approx(2 / 2**10)
    assert sign_test(2, 10) == sign_test(8, 10) == pytest.approx(2 * 56 / 1024)


def test_comparison_detects_an_informative_regressor() -> None:
    reg = _regressor()
    hist = _history(reg, lag=4, beta=300)  # the driver is fully published 4 weeks ahead
    cmp = compare_models(
        hist,
        ("Armónico", HarmonicRegression),
        ("ConX", lambda: HarmonicExogenous(reg, ["x"], lag_weeks=4)),
        horizon_weeks=4,
        origins=12,
        step=4,
        min_train_weeks=104,
    )
    assert cmp.n == 12
    assert cmp.verdict == "mejora"
    s = cmp.summary()
    assert list(s.index) == ["todas", "invierno", "resto"]
    assert s.loc["todas", "gana"] + s.loc["todas", "pierde"] <= 12
    assert "Veredicto: mejora" in cmp.text()


def test_median_interval_mirrors_the_sign_test() -> None:
    from urgencias_core.eval.compare import median_interval

    rng = np.random.default_rng(0)
    assert median_interval(np.arange(1.0, 37.0)) == (12.0, 25.0)  # ranks 12 and 25 of 36
    assert all(np.isnan(median_interval([1.0, 2.0, 3.0, 4.0, 5.0])))  # too few for 95 %
    assert median_interval([-3.0, -2.0, -1.0, 1.0, 2.0, np.nan, -4.0]) == (-4.0, 2.0)
    for _ in range(200):
        x = rng.normal(-0.3, 1.0, size=int(rng.integers(8, 40)))
        low, high = median_interval(x)
        wins = int((x < 0).sum())
        rejects = sign_test(wins, len(x)) < 0.05
        assert rejects == (high < 0 or low > 0)


def test_pooled_stats_counts_each_establishment_once() -> None:
    from urgencias_core.eval.compare import median_interval, pooled_stats

    changes = [-0.08, -0.05, -0.04, -0.03, -0.02, -0.01, 0.01, 0.02, np.nan, 0.0]
    s = pooled_stats(changes)
    assert (s["establecimientos"], s["mejor"], s["peor"]) == (9, 6, 2)  # nan out, 0 a tie
    assert s["p"] == pytest.approx(sign_test(6, 8))
    assert s["cambio_mediano"] == pytest.approx(-0.02)
    assert (s["ic_bajo"], s["ic_alto"]) == median_interval(changes)
    assert s["veredicto"] == "sin diferencia clara"
    assert pooled_stats([-0.05] * 9 + [0.01])["veredicto"] == "mejora"
    assert pooled_stats([0.05] * 9 + [-0.01])["veredicto"] == "empeora"
    empty = pooled_stats([])
    assert empty["establecimientos"] == 0 and np.isnan(empty["cambio_mediano"])


def test_compare_establishments_reads_several_together() -> None:
    from urgencias_core.eval.compare import (
        compare_establishments,
        pool_comparisons,
        pooled_stats,
    )

    reg = _regressor()
    with_x = lambda: HarmonicExogenous(reg, ["x"], lag_weeks=4)  # noqa: E731
    histories = {}
    for i in range(6):
        h = _history(reg, lag=4, beta=300)
        h["count"] = h["count"] * (1 + i) + np.random.default_rng(i).normal(0, 5, N)
        histories[f"e{i}"] = h
    histories["corta"] = histories["e0"].iloc[:60]  # no window fits: left out
    args = dict(horizon_weeks=4, origins=8, step=4, min_train_weeks=104)
    pooled = compare_establishments(
        histories,
        ("Armónico", HarmonicRegression),
        ("ConX", {k: with_x for k in histories}),  # a factory per establishment
        **args,
    )
    assert pooled.n == 6 and "corta" not in pooled.comparisons
    table = pooled.establishments
    assert list(table.index) == [f"e{i}" for i in range(6)]
    assert (table["ventanas"] == 8).all() and (table["cambio"] < 0).all()
    # each establishment counts once, with the change of its loss over all its windows
    one = compare_models(
        histories["e3"], ("Armónico", HarmonicRegression), ("ConX", with_x), **args
    )
    w = one.windows
    assert table.loc["e3", "cambio"] == pytest.approx(w["candidate"].sum() / w["base"].sum() - 1)
    assert table.loc["e3", "veredicto"] == one.verdict
    s = pooled.summary()
    assert list(s.index) == ["todas", "invierno", "resto"]
    todas = pooled_stats(table["cambio"])
    assert {k: s.loc["todas", k] for k in todas} == todas
    assert (s.loc["todas", "mejor"], s.loc["todas", "peor"]) == (6, 0)
    assert pooled.verdict == "mejora" and pooled.interval()[1] < 0
    # the total weighs the establishments by their loss
    base = sum(c.windows["base"].mean() for c in pooled.comparisons.values())
    cand = sum(c.windows["candidate"].mean() for c in pooled.comparisons.values())
    assert s.loc["todas", "cambio_total"] == pytest.approx(cand / base - 1)
    assert "en 6 establecimientos" in pooled.text() and "Veredicto: mejora" in pooled.text()

    again = pool_comparisons(pooled.comparisons)
    pd.testing.assert_frame_equal(again.summary(), s)
    other = compare_models(
        histories["e1"], ("Armónico", HarmonicRegression), ("Otro", with_x), **args
    )
    with pytest.raises(ValueError, match="differ"):
        pool_comparisons({"e0": pooled.comparisons["e0"], "e1": other})
    with pytest.raises(ValueError, match="no comparison"):
        compare_establishments(
            {"corta": histories["corta"]},
            ("Armónico", HarmonicRegression),
            ("ConX", with_x),
            **args,
        )
    with pytest.raises(ValueError, match="no factory"):
        compare_establishments(
            histories, ("Armónico", HarmonicRegression), ("ConX", {"e0": with_x}), **args
        )


def test_comparison_reports_an_interval_and_combines_positions() -> None:
    reg = _regressor()
    hist = _history(reg, lag=4, beta=300)
    pair = (
        ("Armónico", HarmonicRegression),
        ("ConX", lambda: HarmonicExogenous(reg, ["x"], lag_weeks=4)),
    )
    one = compare_models(hist, *pair, horizon_weeks=4, origins=12, step=4, min_train_weeks=104)
    low, high = one.interval()
    s = one.summary().loc["todas"]
    assert (low, high) == (s["ic_bajo"], s["ic_alto"])
    assert low <= s["cambio_mediano"] <= high < 0  # it improves, and the interval says so
    assert one.positions == 1 and "position" not in one.windows.columns
    assert "con 95 % de confianza" in one.text()

    many = compare_models(
        hist, *pair, horizon_weeks=4, origins=12, step=4, min_train_weeks=104, positions=3
    )
    assert many.positions == 3 and many.n == 36
    assert sorted(many.windows["position"].unique()) == [0, 1, 2]
    first = many.windows[many.windows["position"] == 0].drop(columns="position")
    pd.testing.assert_frame_equal(first.reset_index(drop=True), one.windows)
    # twice the median p-value of the positions, and the median of their bounds
    ps = []
    for _, g in many.windows.groupby("position"):
        d = g["candidate"] - g["base"]
        ps.append(sign_test(int((d < 0).sum()), int((d != 0).sum())))
    assert many.summary().loc["todas", "p"] == pytest.approx(min(1.0, 2 * np.median(ps)))
    assert many.verdict == "mejora"
    assert "en 3 posiciones" in many.text()
    with pytest.raises(ValueError, match="positions"):
        compare_models(hist, *pair, horizon_weeks=4, origins=12, step=4, positions=5)
