"""Regressor sources, the weekly calendar, and calendar variables known in advance."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from urgencias_core.features.calendar import weekly_calendar
from urgencias_core.models.exogenous import HarmonicExogenous
from urgencias_core.models.harmonic import HarmonicRegression, holidays_per_week
from urgencias_core.models.protocol import HorizonSpec
from urgencias_core.models.registry import resolve_models
from urgencias_core.regressors import Regressor, available_regressors, calendar, flunet


def _history(n: int = 200) -> pd.DataFrame:
    ts = pd.date_range("2022-01-10", periods=n, freq="W-MON")
    t = np.arange(n)
    y = 900 + 120 * np.sin(2 * np.pi * t / 52.18) + np.random.default_rng(3).normal(0, 15, n)
    y -= 60 * holidays_per_week(ts)  # fewer visits in holiday weeks
    return pd.DataFrame({"timestamp": ts, "count": y})


def test_weekly_calendar_rows_are_deis_weeks() -> None:
    wc = weekly_calendar("2025-01-01", "2025-12-31")
    assert (wc["timestamp"].dt.dayofweek == 0).all()
    assert wc["timestamp"].diff().dropna().eq(pd.Timedelta(weeks=1)).all()
    np.testing.assert_array_equal(wc["holidays"], holidays_per_week(wc["timestamp"]))
    assert wc["school_holiday"].between(0, 1).all()
    fiestas = wc.set_index("timestamp").loc["2025-09-22"]  # week of 16-22 Sep 2025
    assert fiestas["holidays"] == 2 and fiestas["school_holiday"] > 0.5


def test_regressor_sources() -> None:
    assert set(available_regressors()) == {"flunet", "calendario"}
    cal = calendar()
    assert cal.known_future and cal.report_delay_weeks == 0
    assert cal.table()["timestamp"].max().year >= pd.Timestamp.today().year + 2
    fl = flunet()
    assert not fl.known_future and fl.report_delay_weeks == 2 and fl.columns == ("flu", "rsv")
    bad = Regressor("x", lambda: pd.DataFrame({"timestamp": []}), ("y",))
    with pytest.raises(ValueError, match="lacks columns"):
        bad.table()


def test_known_future_uses_future_values() -> None:
    hist = _history()
    origin = hist["timestamp"].iloc[-1]
    cal = calendar()
    table = cal.table()
    changed = table.copy()
    changed.loc[changed["timestamp"] > origin, "holidays"] += 3  # the (known) future differs
    h = HorizonSpec(grain="W-MON", length=8)
    preds = []
    for t in (table, changed):
        m = HarmonicExogenous(t, ["holidays"], known_future=True)
        m.fit(hist, "count")
        preds.append(m.predict(h))
    assert not np.allclose(preds[0]["q50"], preds[1]["q50"])
    with pytest.raises(ValueError, match="known future"):
        HarmonicExogenous(table, ["holidays"], report_delay_weeks=1, known_future=True)


def test_from_regressor_takes_the_source_rules() -> None:
    m = HarmonicExogenous.from_regressor(flunet(), lag_weeks=1, future="forecast")
    assert m.report_delay_weeks == 2 and not m.known_future and m.columns == ("flu", "rsv")
    c = HarmonicExogenous.from_regressor(calendar(), ["holidays"])
    assert c.known_future and c.columns == ("holidays",)


def test_feriados_through_the_calendar_matches_the_original() -> None:
    hist = _history()
    h = HorizonSpec(grain="W-MON", length=6)
    new = resolve_models(["ArmonicoFeriados"])["ArmónicoFeriados"]()
    old = HarmonicRegression(holidays=True)
    for m in (new, old):
        m.fit(hist, "count")
    pd.testing.assert_frame_equal(new.predict(h), old.predict(h))
    cal = resolve_models(["ArmonicoCalendario"])["ArmónicoCalendario"]()
    cal.fit(hist, "count")
    assert len(cal.predict(h)) == 6


def test_calendar_regressor_by_region() -> None:
    from urgencias_core.features.calendar import school_calendar
    from urgencias_core.models.registry import needs_region

    table = school_calendar().dropna(subset=["inicio_invierno"])
    by_year = table.pivot(index="anio", columns="region", values="inicio_invierno")
    differ = by_year[by_year["aysen"] != by_year["metropolitana"]].index
    assert len(differ)  # Aysén's winter break is not the one most regions share every year
    general = calendar().table().set_index("timestamp")["school_holiday"]
    aysen = calendar(region="De Aisén del Gral. C. Ibáñez del Campo").table()
    aysen = aysen.set_index("timestamp")["school_holiday"]
    year = int(differ[0])
    winter = slice(f"{year}-06-01", f"{year}-08-15")
    assert not np.allclose(general[winter], aysen[winter])
    pd.testing.assert_series_equal(
        general, calendar(region="metropolitana").table().set_index("timestamp")["school_holiday"]
    )
    with pytest.raises(ValueError, match="región desconocida"):
        calendar(region="Mendoza")

    assert needs_region(["armonicocalendario"]) and not needs_region(["ArmonicoFeriados"])
    assert needs_region(["ensamble"]) and needs_region(None)  # the default models use it
    model = resolve_models(["ArmonicoCalendario"], region="De Los Lagos")["ArmónicoCalendario"]()
    lagos = calendar(region="los_lagos").table()
    pd.testing.assert_frame_equal(model.regressors, lagos)


def test_default_ensemble_uses_the_school_calendar_of_the_region() -> None:
    from functools import partial

    from urgencias_core.models.ensemble import MedianEnsemble
    from urgencias_core.models.registry import ENSEMBLE_MEMBERS, default_models

    # every member knows the calendar; the plain models stay next to them for reference
    assert all(m.endswith("Calendario") for m in ENSEMBLE_MEMBERS)
    models = default_models(region="De Aisén del Gral. C. Ibáñez del Campo")
    ensemble = models["Ensamble"]
    assert isinstance(ensemble, partial) and ensemble.func is MedianEnsemble
    members = ensemble.args[0]
    assert tuple(members) == ENSEMBLE_MEMBERS
    # the very same factories as the single models: the backtest combines, it does not refit
    assert all(members[m] is models[m] for m in members)
    aysen = calendar(region="aysen").table()
    pd.testing.assert_frame_equal(members["ArmónicoCalendario"]().regressors, aysen)
    for name in ("AutoARIMACalendario", "MSTLCalendario"):
        adjusted = members[name]()
        assert adjusted.columns == tuple(calendar().columns)
        pd.testing.assert_frame_equal(adjusted._source(), aysen)
    general = default_models()["ArmónicoCalendario"]().regressors
    pd.testing.assert_frame_equal(general, calendar().table())
    assert not general["school_holiday"].equals(aysen["school_holiday"])
    with pytest.raises(ValueError, match="región desconocida"):
        default_models(region="Mendoza")


def test_calendar_warns_when_the_school_table_is_out_of_date(monkeypatch) -> None:
    import logging

    import urgencias_core.features.calendar as cal
    from urgencias_core.regressors import _calendar_table

    seen: list[str] = []

    class Keep(logging.Handler):
        def emit(self, record: logging.LogRecord) -> None:
            seen.append(record.getMessage())

    # its own handler: the CLI's logging setup stops the package's records from propagating
    logger = logging.getLogger("urgencias_core.regressors")
    handler = Keep(level=logging.WARNING)
    logger.addHandler(handler)
    try:
        _calendar_table.__wrapped__("2024-01-01", "2024-03-31", None)
        assert seen == []
        old = cal.school_calendar()
        monkeypatch.setattr(cal, "school_calendar", lambda: old[old["anio"] <= 2023])
        _calendar_table.__wrapped__("2024-01-01", "2024-03-31", None)
        assert len(seen) == 1 and "llega hasta 2023" in seen[0]
    finally:
        logger.removeHandler(handler)
