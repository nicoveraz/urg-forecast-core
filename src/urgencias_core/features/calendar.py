"""Chilean calendar features for ED forecasting.

Combines pyholidays.CL, the school calendar by region, bridge-day logic, and
configurable regional events. The default regional event is Semana Musical de
Frutillar (early February), documented as an example for other hospitals to
replace with their own local events.

Sources
-------
- National holidays: ``holidays.CL`` (pyholidays package).
- School calendar: the winter break and the first and last day of classes of each
  region and year, transcribed from the calendars the Ministry of Education (MINEDUC)
  and its regional offices publish (``_data/calendario_escolar.csv``, see
  :func:`school_calendar`). The winter break moves by weeks from one year and one region
  to another, so a fixed window does not work. A year after the table repeats the dates
  of the region's last year in it, moved a whole number of weeks; a year before the
  table, or an empty cell, falls back to fixed approximate windows.
- Semana Musical de Frutillar: https://semanamusicaldefrutillar.cl (first
  ~10 days of February each year; exact dates vary).
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from datetime import date, timedelta
from functools import lru_cache
from pathlib import Path

import holidays as pyholidays
import pandas as pd

SCHOOL_CALENDAR_FILE = Path(__file__).parent / "_data" / "calendario_escolar.csv"
_SCHOOL_DATE_COLUMNS = (
    "inicio_invierno",
    "termino_invierno",
    "sin_estudiantes_desde",
    "regreso_clases",
    "inicio_clases",
    "termino_clases",
    "publicado",
)
# The calendar used when no region is given: the one most of the country shares.
DEFAULT_SCHOOL_REGION = "metropolitana"
# A fragment of the name without accents, spaces or punctuation -> the identifier used in
# the table. DEIS writes "Del Bíobío", "De Aisén del Gral. C. Ibáñez del Campo"...
_REGION_FRAGMENTS = (
    ("arica", "arica_parinacota"),
    ("tarapaca", "tarapaca"),
    ("antofagasta", "antofagasta"),
    ("atacama", "atacama"),
    ("coquimbo", "coquimbo"),
    ("valparaiso", "valparaiso"),
    ("metropolitana", "metropolitana"),
    ("higgins", "ohiggins"),
    ("maule", "maule"),
    ("nuble", "nuble"),
    ("biobio", "biobio"),
    ("araucania", "araucania"),
    ("rios", "los_rios"),
    ("lagos", "los_lagos"),
    ("aisen", "aysen"),
    ("aysen", "aysen"),
    ("magallanes", "magallanes"),
)
SCHOOL_REGIONS = tuple(dict.fromkeys(key for _, key in _REGION_FRAGMENTS))

DEFAULT_REGIONAL_EVENTS: dict[str, tuple[tuple[int, int], tuple[int, int]]] = {
    # name -> ((start_month, start_day), (end_month, end_day))
    "semana_musical_frutillar": ((2, 1), (2, 10)),
}


@dataclass
class CalendarConfig:
    """Configuration for calendar feature generation.

    Attributes
    ----------
    country
        ISO country code for pyholidays. Defaults to ``"CL"``.
    regional_events
        Mapping of event name -> ((start_month, start_day), (end_month, end_day)).
        Each event becomes a ``is_<name>`` boolean column. Override to add or
        remove events for your hospital's region.
    region
        Region whose school calendar applies, in any usual spelling (``"Los Lagos"``,
        ``"De Los Lagos"``, ``"los_lagos"``; see :func:`school_region`). ``None`` uses
        the calendar most regions share (:data:`DEFAULT_SCHOOL_REGION`).
    exact_school_dates
        ``False`` ignores the table and uses the fixed approximate windows for every
        year (the behaviour before the table existed; kept to compare).
    """

    country: str = "CL"
    regional_events: dict[str, tuple[tuple[int, int], tuple[int, int]]] = field(
        default_factory=lambda: dict(DEFAULT_REGIONAL_EVENTS)
    )
    region: str | None = None
    exact_school_dates: bool = True


def school_region(name: str | None) -> str | None:
    """The table's identifier for a Chilean region written in any usual way.

    ``"De Los Lagos"``, ``"Región de Los Lagos"`` and ``"los_lagos"`` all give
    ``"los_lagos"``. Returns ``None`` when the name is empty or not recognised.
    """
    if not name:
        return None
    folded = unicodedata.normalize("NFKD", str(name)).encode("ascii", "ignore").decode()
    folded = re.sub(r"[^a-z]", "", folded.lower())
    for fragment, key in _REGION_FRAGMENTS:
        if fragment in folded:
            return key
    return None


@lru_cache(maxsize=1)
def _school_table() -> pd.DataFrame:
    df = pd.read_csv(SCHOOL_CALENDAR_FILE, dtype=str)
    for col in _SCHOOL_DATE_COLUMNS:
        df[col] = pd.to_datetime(df[col], format="%Y-%m-%d")
    df["anio"] = df["anio"].astype(int)
    return df


def school_calendar() -> pd.DataFrame:
    """School dates by region and year, as published by MINEDUC (semester regime).

    One row per (``anio``, ``region``):

    - ``inicio_invierno``, ``termino_invierno``: first and last day of the winter break as
      the regional resolution states it (a Monday and a Friday);
    - ``sin_estudiantes_desde``, ``regreso_clases``: first day without students before the
      break and first day with students after it. They differ from the two above when the
      calendar sets evaluation or planning days without students next to the break;
    - ``inicio_clases``, ``termino_clases``: first and last day of classes of the school
      year (the last one for schools with the full school day, JEC);
    - ``publicado``: when the winter break that was finally applied became known;
    - ``confianza`` (``alta``: the resolution; ``media``: an official statement or press
      quoting it; ``baja``: sources in conflict) and ``fuente``.

    Empty cells are dates that could not be confirmed. :func:`calendar_features` counts as
    winter break the days from ``sin_estudiantes_desde`` (or ``inicio_invierno``) to the day
    before ``regreso_clases`` (or ``termino_invierno``), and falls back to the approximate
    window when the break itself is empty.

    The table ends at the last year MINEDUC has published. For later years
    :func:`calendar_features` repeats each region's last year, the same weeks of the year:
    forecasts that reach an unpublished year lose little with it, and a lot with the
    fixed windows (``experiments/calendario_conocido.py``).
    """
    return _school_table().copy()


@lru_cache(maxsize=1)
def _school_dates() -> dict[tuple[str, int], dict[str, date | None]]:
    out = {}
    for row in _school_table().itertuples(index=False):
        dates = {c: getattr(row, c) for c in _SCHOOL_DATE_COLUMNS}
        out[(row.region, row.anio)] = {
            c: None if pd.isna(v) else v.date() for c, v in dates.items()
        }
    return out


def _dates_of(region: str | None, year: int) -> dict[str, date | None]:
    """The school dates of ``region`` in ``year``; empty when there are none.

    A year after the region's last one in the table gets that year's dates moved a whole
    number of weeks (52 for the next year), which keeps the weekdays: breaks start within
    a few days of the same date every year, far closer than the fixed windows.
    """
    table = _school_dates()
    if region is None or (region, year) in table:
        return table.get((region, year), {})
    last = max((y for r, y in table if r == region), default=None)
    if last is None or year < last:
        return {}
    shift = timedelta(weeks=round((year - last) * 365.25 / 7))
    return {k: v + shift if v else None for k, v in table[(region, last)].items()}


def _config_region(cfg: CalendarConfig) -> str | None:
    """The school region of ``cfg``; ``None`` means the approximate windows."""
    if not cfg.exact_school_dates:
        return None
    if cfg.region is None:
        return DEFAULT_SCHOOL_REGION
    key = school_region(cfg.region)
    if key is None:
        raise ValueError(
            f"región desconocida: {cfg.region!r}. Opciones: {', '.join(SCHOOL_REGIONS)}"
        )
    return key


def calendar_features(
    timestamps: pd.Series | pd.DatetimeIndex,
    config: CalendarConfig | None = None,
) -> pd.DataFrame:
    """Generate calendar features for each timestamp.

    Returns a DataFrame aligned to the input with columns:

        year, month, day, dayofweek, dayofyear, week_of_month, hour
        is_weekend            bool
        is_holiday            bool
        holiday_name          str ("" when not a holiday)
        is_bridge_day         bool — workday between a holiday and a weekend
        is_school_holiday     bool — summer break, winter break, Fiestas Patrias (the
                              official dates of ``config.region`` where known)
        is_<event_name>       bool for each configured regional event
    """
    cfg = config or CalendarConfig()

    if isinstance(timestamps, pd.Series):
        ts = pd.to_datetime(timestamps).reset_index(drop=True)
    else:
        ts = pd.Series(pd.DatetimeIndex(timestamps))

    years = sorted(ts.dt.year.unique().tolist())
    cl_holidays = pyholidays.country_holidays(cfg.country, years=years)

    out = pd.DataFrame(index=ts.index)
    out["year"] = ts.dt.year.astype("int16")
    out["month"] = ts.dt.month.astype("int8")
    out["day"] = ts.dt.day.astype("int8")
    out["dayofweek"] = ts.dt.dayofweek.astype("int8")
    out["dayofyear"] = ts.dt.dayofyear.astype("int16")
    out["week_of_month"] = (((ts.dt.day - 1) // 7) + 1).astype("int8")
    out["hour"] = ts.dt.hour.astype("int8")
    out["is_weekend"] = out["dayofweek"].isin([5, 6])

    dates_only = ts.dt.date
    out["is_holiday"] = dates_only.map(lambda d: d in cl_holidays)
    out["holiday_name"] = dates_only.map(lambda d: cl_holidays.get(d, ""))

    out["is_bridge_day"] = dates_only.map(lambda d: _is_bridge_day(d, cl_holidays))

    region = _config_region(cfg)
    out["is_school_holiday"] = dates_only.map(lambda d: _is_school_holiday(d, region))

    for name, ((m0, d0), (m1, d1)) in cfg.regional_events.items():
        out[f"is_{name}"] = _in_annual_window(ts, m0, d0, m1, d1)

    return out


def weekly_calendar(
    start: str | pd.Timestamp,
    end: str | pd.Timestamp,
    config: CalendarConfig | None = None,
) -> pd.DataFrame:
    """Calendar variables per DEIS week (W-MON: the 7 days ending on each Monday).

    One row per week ending between ``start`` and ``end``:

        timestamp        the Monday that closes the week
        holidays         public holidays falling on a weekday (Mon-Fri)
        bridge_days      bridge days (see ``calendar_features``)
        school_holiday   share of the 7 days within school holidays (0 to 1)
        <event_name>     share of the 7 days within each regional event (0 to 1)

    The calendar is known in advance, so these columns can be used for future weeks too.
    """
    cfg = config or CalendarConfig()
    first = pd.Timestamp(start).normalize()
    first = first + pd.Timedelta(days=(0 - first.dayofweek) % 7)  # first closing Monday
    last = pd.Timestamp(end).normalize()
    days = pd.Series(pd.date_range(first - pd.Timedelta(days=6), last, freq="D"))
    feats = calendar_features(days, cfg)
    week_end = days + pd.to_timedelta((0 - days.dt.dayofweek) % 7, unit="D")
    frame = pd.DataFrame(
        {
            "timestamp": week_end,
            "holidays": feats["is_holiday"] & (feats["dayofweek"] < 5),
            "bridge_days": feats["is_bridge_day"],
            "school_holiday": feats["is_school_holiday"],
            **{name: feats[f"is_{name}"] for name in cfg.regional_events},
        }
    )
    g = frame.groupby("timestamp")
    out = pd.DataFrame(
        {
            "holidays": g["holidays"].sum().astype(float),
            "bridge_days": g["bridge_days"].sum().astype(float),
            "school_holiday": g["school_holiday"].mean(),
            **{name: g[name].mean() for name in cfg.regional_events},
        }
    ).reset_index()
    return out[out["timestamp"] <= last].reset_index(drop=True)


def _is_bridge_day(d: date, holidays_lookup: pyholidays.HolidayBase) -> bool:
    """A bridge day (``puente``) is a weekday workday adjacent to a holiday
    such that taking the day off would produce a 3+ day stretch of consecutive
    non-workdays (counting holidays + weekends on either side).

    Examples (Chile):
    - Tue after Mon holiday: Sat-Sun-MonHol-TueOff → bridge.
    - Fri after Thu holiday: ThuHol-FriOff-Sat-Sun → bridge.
    - Mon before Tue holiday: Sat-Sun-MonOff-TueHol → bridge.
    """
    if d in holidays_lookup:
        return False
    if d.weekday() >= 5:
        return False

    def _is_off(day: date) -> bool:
        return day in holidays_lookup or day.weekday() >= 5

    left = 0
    cur = d - timedelta(days=1)
    while _is_off(cur):
        left += 1
        cur -= timedelta(days=1)
    right = 0
    cur = d + timedelta(days=1)
    while _is_off(cur):
        right += 1
        cur += timedelta(days=1)

    adjacent_to_holiday = (d - timedelta(days=1)) in holidays_lookup or (
        d + timedelta(days=1)
    ) in holidays_lookup
    return adjacent_to_holiday and (left + 1 + right) >= 3


def _is_school_holiday(d: date, region: str | None = None) -> bool:
    """Whether ``d`` falls in a school break of ``region`` (a :data:`SCHOOL_REGIONS` key).

    - Winter break: the official dates of the region that year, from the first day
      without students to the day before they return.
    - Summer break: after the last day of classes and before the first one.
    - Fiestas Patrias break: Sep 17 - Sep 20.

    A year after the table uses the dates of the region's last year in it, moved to the
    same weeks (:func:`_dates_of`). Where there is still no date (``region=None``, a year
    before the table, an empty cell), fixed approximate windows are used: winter Jul 12 -
    Jul 26, summer Dec 20 - Feb 28.
    """
    md = (d.month, d.day)
    if (9, 17) <= md <= (9, 20):
        return True
    known = _dates_of(region, d.year)
    if known.get("inicio_invierno") and known.get("termino_invierno"):
        start = known.get("sin_estudiantes_desde") or known["inicio_invierno"]
        back = known.get("regreso_clases") or known["termino_invierno"] + timedelta(days=1)
        if start <= d < back:
            return True
    elif (7, 12) <= md <= (7, 26):
        return True
    if d.month <= 4:
        first = known.get("inicio_clases")
        return d < first if first else md <= (2, 28)
    if d.month >= 10:
        last = known.get("termino_clases")
        return d > last if last else md >= (12, 20)
    return False


def _in_annual_window(
    ts: pd.Series,
    m_start: int,
    d_start: int,
    m_end: int,
    d_end: int,
) -> pd.Series:
    month_day = list(zip(ts.dt.month, ts.dt.day, strict=True))
    start = (m_start, d_start)
    end = (m_end, d_end)
    if start <= end:
        return pd.Series([start <= md <= end for md in month_day], index=ts.index)
    # wraps year end (e.g. Dec -> Feb)
    return pd.Series([md >= start or md <= end for md in month_day], index=ts.index)


__all__ = [
    "DEFAULT_SCHOOL_REGION",
    "SCHOOL_REGIONS",
    "CalendarConfig",
    "calendar_features",
    "school_calendar",
    "school_region",
    "weekly_calendar",
]
