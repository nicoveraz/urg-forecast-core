from __future__ import annotations

import pandas as pd
import pytest

from urgencias_core.features.calendar import (
    SCHOOL_REGIONS,
    CalendarConfig,
    calendar_features,
    school_calendar,
    school_region,
)


def test_output_columns() -> None:
    ts = pd.date_range("2024-01-01", periods=10, freq="D")
    feats = calendar_features(ts)
    expected = {
        "year",
        "month",
        "day",
        "dayofweek",
        "dayofyear",
        "week_of_month",
        "hour",
        "is_weekend",
        "is_holiday",
        "holiday_name",
        "is_bridge_day",
        "is_school_holiday",
        "is_semana_musical_frutillar",
    }
    assert expected.issubset(set(feats.columns))
    assert len(feats) == 10


def test_known_holidays_detected() -> None:
    ts = pd.to_datetime(
        [
            "2024-09-18",  # Independence Day — national holiday
            "2024-09-19",  # Glorias del Ejército — national holiday
            "2024-12-25",  # Christmas — national holiday
            "2024-03-15",  # ordinary workday
        ]
    )
    feats = calendar_features(ts)
    assert feats["is_holiday"].tolist() == [True, True, True, False]
    assert "Independencia" in feats["holiday_name"].iloc[0] or feats["holiday_name"].iloc[0]


def test_weekend_detection() -> None:
    ts = pd.to_datetime(["2024-01-06", "2024-01-07", "2024-01-08"])  # Sat, Sun, Mon
    feats = calendar_features(ts)
    assert feats["is_weekend"].tolist() == [True, True, False]


def test_bridge_day_detection() -> None:
    # 2024-06-20 (Thu) is a national holiday (Pueblos Indígenas), 2024-06-21
    # (Fri) is a workday. Taking Fri off produces Thu-Fri-Sat-Sun: a 4-day
    # stretch, so Fri qualifies as a bridge day.
    ts = pd.to_datetime(["2024-06-21", "2024-03-15"])
    feats = calendar_features(ts)
    assert bool(feats["is_bridge_day"].iloc[0]) is True
    assert bool(feats["is_bridge_day"].iloc[1]) is False


def test_school_holiday_windows() -> None:
    ts = pd.to_datetime(
        [
            "2015-07-20",  # winter break (a year outside the table: approximate window)
            "2024-12-28",  # summer break
            "2024-02-10",  # summer break
            "2024-09-18",  # Fiestas Patrias
            "2024-05-01",  # ordinary
        ]
    )
    feats = calendar_features(ts)
    assert feats["is_school_holiday"].tolist() == [True, True, True, True, False]


def test_school_region_spellings() -> None:
    deis = {  # as written in the DEIS establishment list
        "De Arica y Parinacota": "arica_parinacota",
        "De Tarapacá": "tarapaca",
        "De Antofagasta": "antofagasta",
        "De Atacama": "atacama",
        "De Coquimbo": "coquimbo",
        "De Valparaíso": "valparaiso",
        "Metropolitana de Santiago": "metropolitana",
        "Del Libertador B. O'Higgins": "ohiggins",
        "Del Maule": "maule",
        "De Ñuble": "nuble",
        "Del Bíobío": "biobio",
        "De La Araucanía": "araucania",
        "De Los Ríos": "los_rios",
        "De Los Lagos": "los_lagos",
        "De Aisén del Gral. C. Ibáñez del Campo": "aysen",
        "De Magallanes y de La Antártica Chilena": "magallanes",
    }
    assert {school_region(k) for k in deis} == set(SCHOOL_REGIONS)
    for name, key in deis.items():
        assert school_region(name) == key
        assert school_region(key) == key
    assert school_region("Región del Biobío") == "biobio"
    assert school_region("Aysén") == "aysen"
    assert school_region("") is None and school_region(None) is None
    assert school_region("Mendoza") is None
    with pytest.raises(ValueError, match="región desconocida"):
        calendar_features(pd.to_datetime(["2024-07-01"]), CalendarConfig(region="Mendoza"))


def test_school_calendar_table_is_consistent() -> None:
    table = school_calendar()
    assert not table.duplicated(["anio", "region"]).any()
    assert set(table["region"]) <= set(SCHOOL_REGIONS)
    assert table["fuente"].str.startswith("http").all()
    assert set(table["confianza"]) <= {"alta", "media", "baja"}
    winter = table.dropna(subset=["inicio_invierno", "termino_invierno"])
    assert len(winter) >= 16 * 5  # every region for at least five years
    assert (winter["inicio_invierno"].dt.year == winter["anio"]).all()
    assert winter["inicio_invierno"].dt.month.isin([6, 7]).all()
    days = (winter["termino_invierno"] - winter["inicio_invierno"]).dt.days + 1
    assert days.between(5, 28).all()
    planned = winter[winter["anio"] != 2022]  # the 2022 break was brought forward to a Thursday
    assert (planned["inicio_invierno"].dt.dayofweek == 0).all()
    assert (winter["termino_invierno"].dt.dayofweek == 4).all()
    known = winter.dropna(subset=["publicado"])
    assert (known["publicado"] < known["inicio_invierno"]).all()
    early = winter.dropna(subset=["sin_estudiantes_desde"])
    gap = (early["inicio_invierno"] - early["sin_estudiantes_desde"]).dt.days
    assert gap.between(0, 7).all()
    back = winter.dropna(subset=["regreso_clases"])
    gap = (back["regreso_clases"] - back["termino_invierno"]).dt.days
    assert gap.between(1, 10).all()
    first = table.dropna(subset=["inicio_clases"])
    assert first["inicio_clases"].dt.month.isin([2, 3]).all()
    last = table.dropna(subset=["termino_clases"])
    assert last["termino_clases"].dt.month.isin([11, 12]).all()


def test_school_holiday_follows_the_table() -> None:
    table = school_calendar().dropna(subset=["inicio_invierno", "termino_invierno"])
    for row in table.itertuples():
        inside = pd.date_range(row.inicio_invierno, row.termino_invierno, freq="D")
        before = row.inicio_invierno - pd.Timedelta(days=8)  # the week before, in class
        feats = calendar_features(
            inside.append(pd.DatetimeIndex([before])), CalendarConfig(region=row.region)
        )
        assert feats["is_school_holiday"].iloc[:-1].all(), (row.anio, row.region)
        assert not feats["is_school_holiday"].iloc[-1], (row.anio, row.region)


def test_school_holiday_known_cases() -> None:
    def off(day: str, region: str | None = None) -> bool:
        feats = calendar_features(pd.to_datetime([day]), CalendarConfig(region=region))
        return bool(feats["is_school_holiday"].iloc[0])

    # 2026: most regions 22 June - 3 July, Los Lagos 6 - 17 July, Aysén until 24 July
    assert off("2026-06-24") and not off("2026-07-08")
    assert not off("2026-06-24", "De Los Lagos") and off("2026-07-08", "De Los Lagos")
    assert off("2026-07-22", "aysen") and not off("2026-07-22", "los_lagos")
    # days without students next to the break: the Friday before (2026), the Monday and
    # Tuesday after (2027: students return on Wednesday 21 July)
    assert off("2026-06-19") and not off("2026-06-18")
    assert off("2027-07-20") and not off("2027-07-21")
    # the fixed window (12-26 July) no longer applies where the dates are known
    assert not off("2024-07-20") and off("2024-07-20", "aysen")
    # summer: until the day before students return, from the day after the last class
    assert off("2026-03-03") and not off("2026-03-04")
    assert not off("2026-12-04") and off("2026-12-05")
    # Antofagasta 2024: the resolution fixed one break for the whole region
    # (24 June - 5 July), instead of the approximate window
    assert off("2024-06-26", "antofagasta") and not off("2024-07-20", "antofagasta")


def test_years_after_the_table_repeat_the_last_one() -> None:
    def off(day: str, region: str | None = None) -> bool:
        cfg = CalendarConfig(region=region)
        return bool(calendar_features(pd.to_datetime([day]), cfg)["is_school_holiday"].iloc[0])

    table = school_calendar()
    last = int(table["anio"].max())
    row = table[(table["anio"] == last) & (table["region"] == "los_lagos")].iloc[0]
    start = row["sin_estudiantes_desde"] if pd.notna(row["sin_estudiantes_desde"]) else None
    start = start or row["inicio_invierno"]
    for years, weeks in ((1, 52), (2, 104), (5, 261)):
        first = start + pd.Timedelta(weeks=weeks)
        assert first.year == last + years and first.weekday() == start.weekday()
        assert off(str(first.date()), "los_lagos")
        assert not off(str((first - pd.Timedelta(days=3)).date()), "los_lagos")
        # summer: classes start the same week as in the last year
        back = row["inicio_clases"] + pd.Timedelta(weeks=weeks)
        assert off(str((back - pd.Timedelta(days=1)).date()), "los_lagos")
        assert not off(str(back.date()), "los_lagos")
    # each region keeps its own break
    aysen = table[(table["anio"] == last) & (table["region"] == "aysen")].iloc[0]
    if aysen["inicio_invierno"] != row["inicio_invierno"]:
        day = str((aysen["inicio_invierno"] + pd.Timedelta(weeks=52, days=1)).date())
        assert off(day, "aysen")
    # before the table there is nothing to repeat: the fixed window
    assert off("2015-07-20", "los_lagos") and not off("2015-06-30", "los_lagos")


def test_school_holiday_differs_by_region_and_from_the_approximation() -> None:
    table = school_calendar().dropna(subset=["inicio_invierno"])
    starts = table.groupby("anio")["inicio_invierno"].nunique()
    assert (starts > 1).any()  # some year the regions do not share the break
    days = pd.date_range("2022-06-01", "2026-08-31", freq="D")
    exact = calendar_features(days)["is_school_holiday"]
    approx = calendar_features(days, CalendarConfig(exact_school_dates=False))
    assert (exact != approx["is_school_holiday"]).any()
    july = (days.month == 7) & (days.day >= 12) & (days.day <= 26)
    assert approx.loc[july, "is_school_holiday"].all()


def test_regional_event_frutillar() -> None:
    ts = pd.to_datetime(["2024-02-05", "2024-06-01"])
    feats = calendar_features(ts)
    assert feats["is_semana_musical_frutillar"].tolist() == [True, False]


def test_custom_regional_event() -> None:
    cfg = CalendarConfig(regional_events={"my_event": ((12, 1), (12, 5))})
    ts = pd.to_datetime(["2024-12-03", "2024-12-10"])
    feats = calendar_features(ts, config=cfg)
    assert "is_my_event" in feats.columns
    assert "is_semana_musical_frutillar" not in feats.columns
    assert feats["is_my_event"].tolist() == [True, False]


def test_week_of_month() -> None:
    ts = pd.to_datetime(["2024-01-01", "2024-01-08", "2024-01-15", "2024-01-29"])
    feats = calendar_features(ts)
    assert feats["week_of_month"].tolist() == [1, 2, 3, 5]
