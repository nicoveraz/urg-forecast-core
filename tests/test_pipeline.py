"""Data loading and forecasting: horizon parsing, weekly aggregation, backtest + forecast."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from urgencias_core.data.series import (
    NoDataError,
    facility_name,
    load_deis,
    to_weekly,
    weekly_series,
)
from urgencias_core.forecast import choose_model, parse_horizon, run_forecast
from urgencias_core.models.baselines import SeasonalNaiveBaseline
from urgencias_core.models.harmonic import HarmonicRegression


@pytest.mark.parametrize(
    ("text", "weeks"), [("12", 12), ("12s", 12), (" 4S ", 4), ("6m", 26), ("1m", 4), (8, 8)]
)
def test_parse_horizon(text, weeks) -> None:
    assert parse_horizon(text) == weeks


@pytest.mark.parametrize("text", ["0", "abc", "6 meses", "-3", ""])
def test_parse_horizon_rejects(text) -> None:
    with pytest.raises(ValueError):
        parse_horizon(text)


# --- to_weekly: DEIS is near-real-time, so partial edge weeks must be trimmed ---


def _daily(start: str, periods: int, value: int = 100) -> pd.DataFrame:
    dates = pd.date_range(start, periods=periods, freq="D")
    return pd.DataFrame({"timestamp": dates, "count": value})


def test_to_weekly_keeps_only_complete_weeks() -> None:
    weekly = to_weekly(_daily("2024-01-02", 28))  # Tuesday start: four W-MON weeks
    assert len(weekly) == 4
    assert (weekly["count"] == 700).all()


def test_to_weekly_drops_trailing_incomplete_week() -> None:
    weekly = to_weekly(_daily("2024-01-02", 28).iloc[:-1])
    assert len(weekly) == 3
    assert weekly["timestamp"].max() == pd.Timestamp("2024-01-22")


def test_to_weekly_drops_leading_incomplete_week() -> None:
    weekly = to_weekly(_daily("2024-01-04", 26))
    assert (weekly["count"] == 700).all()
    assert weekly["timestamp"].min() == pd.Timestamp("2024-01-15")


def test_to_weekly_keeps_internal_low_week_to_preserve_spacing() -> None:
    daily = _daily("2024-01-02", 28)
    daily = daily[daily["timestamp"] != pd.Timestamp("2024-01-10")]
    weekly = to_weekly(daily)
    assert len(weekly) == 4
    assert weekly["count"].iloc[1] == 600


def test_to_weekly_empty_when_no_complete_week() -> None:
    assert to_weekly(_daily("2024-01-04", 3)).empty


# --- offline snapshot end to end ---


def test_load_deis_offline_accepts_both_code_formats() -> None:
    a = load_deis(["24-115"], offline=True)
    b = load_deis(["124115"], offline=True)
    assert len(a) == len(b) > 0
    assert not a["year"].isin([2020, 2021]).any()
    assert facility_name(a, "124115") == "Hospital de Frutillar"


def test_load_deis_offline_rejects_unknown_facility() -> None:
    with pytest.raises(NoDataError, match="snapshot offline"):
        load_deis(["09-999"], offline=True)


def test_run_forecast_on_snapshot() -> None:
    df = load_deis(["24-115"], offline=True)
    result = run_forecast(
        weekly_series(df, "24-115"), 8, code="24-115", name="Frutillar", region="De Los Lagos"
    )
    assert result.backtest_weeks == 8
    assert len(result.forecast) == 8
    assert {"q50", "q80", "q90", "q95"} <= set(result.forecast.columns)
    assert (result.forecast["q95"] >= result.forecast["q50"]).all()
    assert set(result.backtest.index) == {
        "SeasonalNaive",
        "AutoARIMA",
        "AutoARIMACalendario",
        "Armónico",
        "ArmónicoCalendario",
        "MSTL",
        "MSTLCalendario",
        "Ensamble",
    }
    assert result.backtest_origins == 3
    covered, total = result.coverage80
    assert total == 3 * 8 and 0 <= covered <= total
    # Ensamble forecasts by default, uncalibrated; the others are there for reference
    assert result.best == "Ensamble" and result.select_by is None
    assert result.interval_scale == {}
    assert len(result.backtest_pred) == 8


def test_run_forecast_chooses_only_when_asked() -> None:
    from urgencias_core.models.baselines import SeasonalNaiveBaseline
    from urgencias_core.models.harmonic import HarmonicRegression

    weekly = weekly_series(load_deis(["24-115"], offline=True), "24-115")
    chosen = run_forecast(weekly, 4, select_by="qloss_80")
    assert chosen.best == chosen.backtest["qloss_80"].idxmin()
    assert chosen.select_by == "qloss_80"
    # without Ensamble among the models, the lowest P80 loss is used, as before
    two = {"SeasonalNaive": SeasonalNaiveBaseline, "Armónico": HarmonicRegression}
    res = run_forecast(weekly, 4, models=two)
    assert res.best == res.backtest["qloss_80"].idxmin() and res.select_by == "qloss_80"
    assert run_forecast(weekly, 4, models=two, calibrate=True).interval_scale


def test_choose_model_by_column_or_function() -> None:
    table = pd.DataFrame(
        {"qloss_80": [3.0, 2.0], "qloss_95": [1.0, 2.0], "coverage_80": [0.7, 0.9]},
        index=["A", "B"],
    )
    assert choose_model(table) == "B"  # P80 by default
    assert choose_model(table, "qloss_95") == "A"
    calibrated = lambda t: t[t["coverage_80"] >= 0.8]["qloss_80"].idxmin()  # noqa: E731
    assert choose_model(table, calibrated) == "B"
    with pytest.raises(ValueError, match="criterio desconocido"):
        choose_model(table, "p80")
    with pytest.raises(ValueError, match="no está entre los modelos"):
        choose_model(table, lambda t: "C")


def test_run_forecast_select_by() -> None:
    weekly = weekly_series(load_deis(["24-115"], offline=True), "24-115")
    two = {"SeasonalNaive": SeasonalNaiveBaseline, "Armónico": HarmonicRegression}
    for crit in ("qloss_50", "qloss_95", "qloss_mean", "mae"):
        result = run_forecast(weekly, 8, models=two, select_by=crit)
        assert result.best == result.backtest[crit].idxmin()
        assert result.select_by == crit
    assert {"qloss_mean", "coverage_80"} <= set(result.backtest.columns)

    def siempre_naive(table: pd.DataFrame) -> str:
        return "SeasonalNaive"

    result = run_forecast(weekly, 8, models=two, select_by=siempre_naive)
    assert result.best == "SeasonalNaive" and result.select_by == "siempre_naive"


def test_run_forecast_on_wis_adds_lower_quantiles_only_then() -> None:
    weekly = weekly_series(load_deis(["24-115"], offline=True), "24-115")
    two = {"SeasonalNaive": SeasonalNaiveBaseline, "Armónico": HarmonicRegression}
    result = run_forecast(weekly, 8, models=two, select_by="wis")
    assert result.best == result.backtest["wis"].idxmin()
    assert {"q5", "q10", "q20"} <= set(result.forecast.columns)
    default = run_forecast(weekly, 8, models=two)
    assert "wis" not in default.backtest.columns and "q5" not in default.forecast.columns


def test_backtest_table_keeps_mape_when_every_week_was_zero() -> None:
    weekly = weekly_series(load_deis(["24-115"], offline=True), "24-115")
    weekly.loc[weekly.index[-20:], "count"] = 0.0  # a service that stopped reporting
    result = run_forecast(weekly, 4, models={"SeasonalNaive": SeasonalNaiveBaseline})
    assert "mape" in result.backtest.columns and result.backtest["mape"].isna().all()
    assert "wis" not in result.backtest.columns


class _OnlyUpper(SeasonalNaiveBaseline):
    """A custom model that only gives the default quantiles."""

    def predict(self, horizon):
        out = super().predict(horizon)
        return out.drop(columns=[c for c in ("q5", "q10", "q20") if c in out.columns])


def test_wis_leaves_out_models_without_lower_quantiles() -> None:
    weekly = weekly_series(load_deis(["24-115"], offline=True), "24-115")
    result = run_forecast(
        weekly, 8, models={"Propio": _OnlyUpper, "Armónico": HarmonicRegression}, select_by="wis"
    )
    assert result.best == "Armónico" and np.isnan(result.backtest.loc["Propio", "wis"])
    with pytest.raises(ValueError, match="q5, q10 y q20"):
        run_forecast(weekly, 8, models={"Propio": _OnlyUpper}, select_by="wis")


def test_backtest_window_is_capped() -> None:
    df = load_deis(["24-115"], offline=True)
    fast = {"SeasonalNaive": SeasonalNaiveBaseline}  # keep this test quick
    result = run_forecast(weekly_series(df, "24-115"), 40, models=fast)
    assert result.backtest_weeks == 26
    assert len(result.forecast) == 40


def test_run_forecast_needs_enough_history() -> None:
    df = load_deis(["24-115"], offline=True)
    short = weekly_series(df, "24-115").tail(30)
    with pytest.raises(NoDataError, match="semanas completas"):
        run_forecast(short, 12)


def test_fallback_to_snapshot_when_deis_unreachable(monkeypatch) -> None:
    import urgencias_core.data.series as pl

    monkeypatch.setattr(pl, "deis_reachable", lambda: False)
    df = pl.load_deis(["24-105"], fallback_to_snapshot=True, source="deis")
    assert len(df) > 0
    assert df.attrs["source"] == pl.SOURCE_SNAPSHOT


def test_fallback_when_live_fetch_is_empty(monkeypatch) -> None:
    import urgencias_core.data.series as pl

    monkeypatch.setattr(pl, "deis_reachable", lambda: True)
    monkeypatch.setattr(pl, "fetch", lambda **kw: pd.DataFrame())
    df = pl.load_deis(["24-105"], fallback_to_snapshot=True, source="deis")
    assert df.attrs["source"] == pl.SOURCE_SNAPSHOT
    with pytest.raises(pl.NoDataError, match="No hay datos DEIS"):
        pl.load_deis(["24-105"], source="deis")


def test_facility_name_uses_most_recent_name() -> None:
    df = pd.DataFrame(
        {
            "facility_code": ["23-100", "123100"],
            "facility_name": ["Hospital Base de Osorno", "Hospital Base San José de Osorno"],
            "date": pd.to_datetime(["2022-01-01", "2026-01-01"]),
        }
    )
    assert facility_name(df, "23-100") == "Hospital Base San José de Osorno"


def test_rolling_origins_shrink_with_short_history() -> None:
    df = load_deis(["24-115"], offline=True)
    weekly = weekly_series(df, "24-115").tail(104 + 12 + 4)
    result = run_forecast(weekly, 12)
    assert result.backtest_origins == 1


def test_failing_model_is_skipped() -> None:
    from urgencias_core.models.registry import default_models

    class Broken:
        def fit(self, history, target_col):
            raise ValueError("boom")

        def predict(self, horizon):  # pragma: no cover
            raise AssertionError

    df = load_deis(["24-115"], offline=True)
    models = default_models() | {"Broken": Broken}
    result = run_forecast(weekly_series(df, "24-115"), 4, models=models)
    assert "Broken" in result.skipped
    assert "Broken" not in result.backtest.index


def test_harmonic_regression_follows_annual_cycle() -> None:
    import numpy as np

    from urgencias_core.models.harmonic import HarmonicRegression
    from urgencias_core.models.protocol import HorizonSpec

    ts = pd.date_range("2020-01-06", periods=260, freq="W-MON")
    t = np.arange(260)
    y = (
        1000
        + 200 * np.sin(2 * np.pi * t / (365.25 / 7))
        + np.random.default_rng(0).normal(0, 10, 260)
    )
    hist = pd.DataFrame({"timestamp": ts[:208], "count": y[:208]})
    m = HarmonicRegression(k=2)
    m.fit(hist, "count")
    pred = m.predict(HorizonSpec(grain="W-MON", length=52))
    assert np.mean(np.abs(pred["q50"].to_numpy() - y[208:])) < 40
    assert (pred["q95"] >= pred["q50"]).all()


def test_calibration_widens_too_narrow_bands() -> None:
    from urgencias_core.eval.calibration import apply_calibration, calibration_factors

    rng = np.random.default_rng(1)
    y = 100 + rng.normal(0, 20, 60)
    actual = pd.DataFrame({"count": y})
    # Bands far too narrow: q80 = q50 + 2 while sd is 20
    pred = pd.DataFrame({"q50": 100.0, "q80": 102.0, "q90": 103.0, "q95": 104.0}, index=range(60))
    f = calibration_factors([actual], [pred])
    assert f["q80"] > 3
    widened = apply_calibration(pred.assign(timestamp=0), f)
    assert np.mean(y <= widened["q80"]) >= 0.78
    assert (widened["q95"] >= widened["q90"]).all() and (widened["q90"] >= widened["q80"]).all()


def test_calibration_widens_lower_bands_too() -> None:
    from urgencias_core.eval.calibration import apply_calibration, calibration_factors
    from urgencias_core.eval.metrics import WIS_QUANTILES

    rng = np.random.default_rng(2)
    y = 100 + rng.normal(0, 20, 80)
    actual = pd.DataFrame({"count": y})
    pred = pd.DataFrame(
        {
            "q5": 96.0,
            "q10": 97.0,
            "q20": 98.0,
            "q50": 100.0,
            "q80": 102.0,
            "q90": 103.0,
            "q95": 104.0,
        },
        index=range(80),
    )
    f = calibration_factors([actual], [pred], WIS_QUANTILES)
    assert f["q20"] > 3 and f["q80"] > 3
    out = apply_calibration(pred.assign(timestamp=0), f)
    assert np.mean(y < out["q20"]) <= 0.22 and np.mean(y < out["q5"]) <= 0.07
    assert (out["q5"] <= out["q10"]).all() and (out["q10"] <= out["q20"]).all()
    assert (out["q20"] <= out["q50"]).all()


def test_calibration_never_narrows() -> None:
    from urgencias_core.eval.calibration import calibration_factors

    actual = pd.DataFrame({"count": np.full(30, 100.0)})
    pred = pd.DataFrame({"q50": 100.0, "q80": 150.0, "q90": 160.0, "q95": 170.0}, index=range(30))
    assert set(calibration_factors([actual], [pred]).values()) == {1.0}


def test_resolve_models_builtin_custom_and_errors() -> None:
    from urgencias_core.models.registry import resolve_models

    assert list(resolve_models(["autoarima", "Armonico"])) == ["AutoARIMA", "Armónico"]
    custom = resolve_models(["urgencias_core.models.harmonic:HarmonicRegression"])
    assert list(custom) == ["HarmonicRegression"]
    with pytest.raises(ValueError, match="desconocido"):
        resolve_models(["nada"])
    with pytest.raises(ValueError, match="importar"):
        resolve_models(["no_existe:Clase"])
    assert list(resolve_models(None)) == [
        "SeasonalNaive",
        "AutoARIMA",
        "AutoARIMACalendario",
        "Armónico",
        "ArmónicoCalendario",
        "MSTL",
        "MSTLCalendario",
        "Ensamble",
    ]


def test_holidays_per_week_counts_weekday_holidays() -> None:
    from urgencias_core.models.harmonic import holidays_per_week

    # W-MON week Tue 2024-12-24 .. Mon 2024-12-30 contains Christmas (Wed)
    # W-MON week Tue 2024-11-12 .. Mon 2024-11-18 has no holiday
    counts = holidays_per_week(pd.to_datetime(["2024-12-30", "2024-11-18"]))
    assert counts.tolist() == [1, 0]


def test_median_ensemble_takes_quantile_median() -> None:
    from urgencias_core.models.ensemble import MedianEnsemble
    from urgencias_core.models.protocol import HorizonSpec

    class Const:
        def __init__(self, v):
            self.v = v

        def fit(self, history, target_col):
            self.end = history["timestamp"].iloc[-1]

        def predict(self, horizon):
            from urgencias_core.models.protocol import future_index

            idx = future_index(self.end, horizon)
            return pd.DataFrame({"timestamp": idx} | {c: self.v for c in horizon.quantile_columns})

    class Broken:
        def fit(self, history, target_col):
            raise ValueError

    hist = pd.DataFrame(
        {"timestamp": pd.date_range("2024-01-01", periods=10, freq="W-MON"), "y": 1}
    )
    ens = MedianEnsemble(
        {"a": lambda: Const(1), "b": lambda: Const(5), "c": lambda: Const(9), "x": Broken}
    )
    ens.fit(hist, "y")
    pred = ens.predict(HorizonSpec(grain="W-MON", length=3))
    assert (pred["q50"] == 5).all() and (pred["q95"] == 5).all()


def test_extra_models_resolve_by_folded_name() -> None:
    from urgencias_core.models.registry import MODEL_INFO, available_models, resolve_models

    assert list(resolve_models(["armonicoferiados", "ENSAMBLE"])) == [
        "ArmónicoFeriados",
        "Ensamble",
    ]
    assert set(available_models()) == set(MODEL_INFO)


def test_extra_models_run_on_snapshot() -> None:
    from urgencias_core.models.registry import resolve_models

    df = load_deis(["24-115"], offline=True)
    models = resolve_models(["Ensamble", "ArmonicoFeriados", "Theta"])
    result = run_forecast(weekly_series(df, "24-115"), 4, models=models, origins=1)
    assert set(result.backtest.index) == {"Ensamble", "ArmónicoFeriados", "Theta"}
    assert not result.skipped
