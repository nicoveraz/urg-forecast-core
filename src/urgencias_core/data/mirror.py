"""Weekly mirror of DEIS daily totals, published on the repository's ``datos`` branch.

Why: every user downloading the yearly DEIS ZIPs (hundreds of MB each) puts
needless load on the DEIS server. A scheduled workflow downloads them once a
week, keeps the daily *total* attendances per establishment plus a few series by
cause and age group, and publishes small files that the command reads by default:

- ``diario.parquet``: one row per (establishment, day): ``facility_code``,
  ``date``, ``count``.
- ``diario_series.parquet``: the same rows with one column per series of
  :data:`MIRROR_SERIES` (respiratory causes, under 15, 65 and over...).
- ``establecimientos.csv``: one row per establishment with its latest name,
  type (Hospital, SAPU, SAR, SUR…), region, commune and health service, plus
  the first and last date with data.
- ``meta.json``: when it was built and from which DEIS years.

The full DEIS files (by cause and age group) remain available through
``urgencias_core.data.deis`` and ``--fuente deis``.
"""

from __future__ import annotations

import json
import logging
import re
import time
from datetime import UTC, datetime
from pathlib import Path

import httpx
import pandas as pd

from urgencias_core.data.deis import DEFAULT_CACHE_DIR, _read_csv_chunks, download_year

logger = logging.getLogger(__name__)

MIRROR_BASE_URL = "https://raw.githubusercontent.com/nicoveraz/urg-forecast-core/datos/"
DAILY_FILE = "diario.parquet"
SERIES_FILE = "diario_series.parquet"
FACILITIES_FILE = "establecimientos.csv"
META_FILE = "meta.json"
MIRROR_MAX_AGE_HOURS = 12
TOTAL_PATTERN = re.compile(r"SECCI.?N 1", re.IGNORECASE)

# Raw DEIS column -> mirror metadata column (only present in recent years).
_META_COLUMNS = {
    "NEstablecimiento": "nombre",
    "GLOSATIPOESTABLECIMIENTO": "tipo",
    "NombreRegion": "region",
    "NombreComuna": "comuna",
    "NombreDependencia": "servicio",
}
_NEW_CODE = re.compile(r"^1(\d{2})(\d{3})$")

TOTAL_SERIES = "total"
_UNDER_15 = ("menores_1", "de_1_a_4", "de_5_a_14")
_OVER_64 = ("de_65_y_mas",)
# Series of SERIES_FILE: name -> (DEIS IdCausa, age columns to add up; None = all ages).
# The cause ids are the same every year; the cause labels are not (they changed in 2025).
MIRROR_SERIES: dict[str, tuple[str, tuple[str, ...] | None]] = {
    "respiratorias": ("2", None),
    "circulatorias": ("12", None),
    "traumatismos": ("18", None),
    "transito": ("19", None),
    "pediatricas": ("1", _UNDER_15),
    "respiratorias_pediatricas": ("2", _UNDER_15),
    "mayores": ("1", _OVER_64),
}
# What each series is, in Spanish (shown to users).
SERIES_INFO = {
    TOTAL_SERIES: "todas las atenciones de urgencia",
    "respiratorias": "causas del sistema respiratorio (J00-J98)",
    "circulatorias": "causas del sistema circulatorio (I00-I99)",
    "traumatismos": "traumatismos y envenenamientos (S00-T98)",
    "transito": "lesiones por accidentes del tránsito",
    "pediatricas": "atenciones de menores de 15 años",
    "respiratorias_pediatricas": "causas respiratorias en menores de 15 años",
    "mayores": "atenciones de personas de 65 años y más",
}


def canonical_code(code: str) -> str:
    """One spelling per establishment: ``SS-NNN`` (DEIS also used ``1SSNNN``)."""
    code = str(code).strip()
    if m := _NEW_CODE.match(code):
        return f"{m.group(1)}-{m.group(2)}"
    return code


# ---------------------------------------------------------------------------
# Build (run by the scheduled workflow)
# ---------------------------------------------------------------------------


def _series_rows(chunk: pd.DataFrame, cols: dict[str, str]) -> pd.DataFrame:
    """Rows of the causes behind :data:`MIRROR_SERIES`: one value column per (cause, ages)."""
    id_col = cols.get("idcausa")
    if id_col is None:
        return pd.DataFrame()
    ids = chunk[id_col].astype(str).str.strip()
    rows = chunk[ids.isin({cid for cid, _ in MIRROR_SERIES.values()})]
    if rows.empty:
        return pd.DataFrame()
    out = pd.DataFrame(
        {
            "facility_code": rows[cols["idestablecimiento"]].map(canonical_code),
            "date": pd.to_datetime(rows[cols["fecha"]], dayfirst=True, errors="coerce"),
            "cause": ids[rows.index],
        }
    )
    for name, (_, ages) in MIRROR_SERIES.items():
        wanted = (cols.get("total"),) if ages is None else tuple(cols.get(a) for a in ages)
        if None in wanted:  # a year without the age columns: that series stays empty
            continue
        values = rows[list(wanted)].apply(pd.to_numeric, errors="coerce").fillna(0).sum(axis=1)
        out[name] = values.where(out["cause"] == MIRROR_SERIES[name][0], 0)
    return out.dropna(subset=["date"]).drop(columns="cause")


def _year_totals(path: Path, year: int) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """Daily totals, per-row metadata and daily series for one DEIS yearly ZIP."""
    totals: list[pd.DataFrame] = []
    meta: list[pd.DataFrame] = []
    series: list[pd.DataFrame] = []
    for _, chunk in _read_csv_chunks(path):
        cols = {c.lower(): c for c in chunk.columns}
        code_col = cols.get("idestablecimiento")
        cause_col = cols.get("glosacausa")
        count_col = cols.get("total")
        date_col = cols.get("fecha")
        if not all((code_col, cause_col, count_col, date_col)):
            raise ValueError(f"DEIS {year}: unexpected columns {sorted(chunk.columns)}")
        part = _series_rows(chunk, cols)
        if not part.empty:
            series.append(part.groupby(["facility_code", "date"], as_index=False).sum())
        rows = chunk[chunk[cause_col].astype(str).str.contains(TOTAL_PATTERN, na=False)]
        if rows.empty:
            continue
        df = pd.DataFrame(
            {
                "facility_code": rows[code_col].map(canonical_code),
                "date": pd.to_datetime(rows[date_col], dayfirst=True, errors="coerce"),
                "count": pd.to_numeric(rows[count_col], errors="coerce").fillna(0),
            },
            index=rows.index,
        ).dropna(subset=["date"])
        totals.append(df.groupby(["facility_code", "date"], as_index=False)["count"].sum())
        m = pd.DataFrame({"facility_code": df["facility_code"], "date": df["date"]})
        for raw, name in _META_COLUMNS.items():
            col = cols.get(raw.lower())
            m[name] = rows.loc[df.index, col].astype(str).str.strip().to_numpy() if col else None
        meta.append(m.sort_values("date").groupby("facility_code").tail(1))
    if not totals:
        empty = pd.DataFrame(columns=["facility_code", "date", "count"])
        return empty, pd.DataFrame(), pd.DataFrame()
    daily = pd.concat(totals).groupby(["facility_code", "date"], as_index=False)["count"].sum()
    by_series = (
        pd.concat(series).groupby(["facility_code", "date"], as_index=False).sum()
        if series
        else pd.DataFrame(columns=["facility_code", "date"])
    )
    return daily, pd.concat(meta), by_series


class IncompleteMirror(RuntimeError):
    """A DEIS year could not be downloaded or read, so the mirror would lose it."""


def build_mirror(
    out_dir: Path | str,
    start_year: int = 2021,
    end_year: int | None = None,
    cache_dir: Path | str = DEFAULT_CACHE_DIR,
) -> dict:
    """Download DEIS years and write the mirror files to ``out_dir``. Returns meta.

    Raises :class:`IncompleteMirror`, writing nothing, when a year cannot be downloaded or
    read: the weekly workflow replaces the published copy with what this writes, and a copy
    without its latest years is worse than last week's. The only year that may be missing
    is the last one when DEIS has not published it yet (a 404, as in early January).
    """
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    end = end_year or datetime.now().year
    daily_parts, meta_parts, series_parts, years, failed = [], [], [], [], []
    with httpx.Client(timeout=180.0) as client:
        for year in range(start_year, end + 1):
            result = download_year(year, cache_dir=cache_dir, client=client)
            if result.path is None:
                if result.status == "not_available" and year == end:
                    logger.warning("DEIS %d: todavía no está publicado; se omite.", year)
                else:
                    failed.append(f"{year}: {result.status} {result.detail or ''}".strip())
                continue
            try:
                daily, meta, by_series = _year_totals(result.path, year)
            except (ValueError, KeyError) as exc:
                failed.append(f"{year}: no se pudo leer ({str(exc)[:80]})")
                continue
            logger.info("DEIS %d: %s filas diarias", year, f"{len(daily):,}")
            daily_parts.append(daily)
            meta_parts.append(meta)
            series_parts.append(by_series)
            years.append(year)

    if failed:
        raise IncompleteMirror(
            "no se construye la copia porque quedaría incompleta; DEIS " + "; DEIS ".join(failed)
        )
    daily = (
        pd.concat(daily_parts)
        .groupby(["facility_code", "date"], as_index=False)["count"]
        .sum()
        .sort_values(["facility_code", "date"])
        .reset_index(drop=True)
    )
    daily["count"] = daily["count"].astype("int32")
    daily["facility_code"] = daily["facility_code"].astype("category")
    daily.to_parquet(out / DAILY_FILE, index=False, compression="zstd")

    # Same rows as the totals, one column per series; a day without the cause is 0.
    keys = ["facility_code", "date"]
    wide = pd.concat(series_parts).groupby(keys, as_index=False).sum()
    wide = daily[keys].astype({"facility_code": str}).merge(wide, on=keys, how="left")
    names = [n for n in MIRROR_SERIES if n in wide.columns]
    wide[names] = wide[names].fillna(0).astype("int32")
    wide["facility_code"] = wide["facility_code"].astype("category")
    wide[[*keys, *names]].to_parquet(out / SERIES_FILE, index=False, compression="zstd")

    latest = pd.concat(meta_parts).sort_values("date").groupby("facility_code").tail(1)
    span = daily.groupby("facility_code", observed=True)["date"].agg(["min", "max", "count"])
    fac = (
        latest.drop(columns="date")
        .set_index("facility_code")
        .join(span.rename(columns={"min": "desde", "max": "hasta", "count": "dias"}), how="right")
        .reset_index()
        .rename(columns={"facility_code": "codigo"})
        .sort_values(["region", "nombre"], na_position="last")
    )
    fac["desde"] = fac["desde"].dt.date
    fac["hasta"] = fac["hasta"].dt.date
    fac.to_csv(out / FACILITIES_FILE, index=False)

    meta = {
        "generado": datetime.now(UTC).isoformat(timespec="seconds"),
        "anios_deis": years,
        "ultima_fecha": str(daily["date"].max().date()),
        "establecimientos": int(len(fac)),
        "filas": int(len(daily)),
        "series": names,
        "fuente": "DEIS MINSAL, Atenciones de Urgencia (datos abiertos)",
    }
    (out / META_FILE).write_text(json.dumps(meta, ensure_ascii=False, indent=2) + "\n")
    return meta


# ---------------------------------------------------------------------------
# Read (used by the command)
# ---------------------------------------------------------------------------


class MirrorUnavailable(RuntimeError):
    """The mirror could not be downloaded and there is no cached copy."""


def _fetch(name: str, cache_dir: Path, base_url: str, max_age_hours: float) -> Path:
    dest = cache_dir / "espejo" / name
    fresh = dest.exists() and (time.time() - dest.stat().st_mtime) < max_age_hours * 3600
    if fresh:
        return dest
    try:
        resp = httpx.get(base_url + name, timeout=60.0, follow_redirects=True)
        resp.raise_for_status()
    except httpx.HTTPError as exc:
        if dest.exists():
            logger.warning("No se pudo actualizar %s (%s); se usa la copia local.", name, exc)
            return dest
        raise MirrorUnavailable(f"no se pudo descargar {base_url + name}: {exc}") from exc
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(dest.suffix + ".part")
    tmp.write_bytes(resp.content)
    tmp.replace(dest)
    return dest


def mirror_meta(
    cache_dir: Path | str = DEFAULT_CACHE_DIR,
    base_url: str = MIRROR_BASE_URL,
    max_age_hours: float = MIRROR_MAX_AGE_HOURS,
) -> dict:
    return json.loads(_fetch(META_FILE, Path(cache_dir), base_url, max_age_hours).read_text())


def mirror_facilities(
    cache_dir: Path | str = DEFAULT_CACHE_DIR,
    base_url: str = MIRROR_BASE_URL,
    max_age_hours: float = MIRROR_MAX_AGE_HOURS,
) -> pd.DataFrame:
    """Establishments in the mirror: codigo, nombre, tipo, region, comuna, servicio…"""
    path = _fetch(FACILITIES_FILE, Path(cache_dir), base_url, max_age_hours)
    return pd.read_csv(path, dtype=str).fillna("")


def mirror_rows(
    codes: set[str],
    cache_dir: Path | str = DEFAULT_CACHE_DIR,
    base_url: str = MIRROR_BASE_URL,
    max_age_hours: float = MIRROR_MAX_AGE_HOURS,
    serie: str = TOTAL_SERIES,
) -> pd.DataFrame:
    """Daily counts for ``codes`` in the canonical DEIS row schema used by the pipeline.

    ``serie`` chooses what is counted: every attendance (``"total"``, the default) or one
    of :data:`MIRROR_SERIES`. Whichever it is comes back as the total of the frame, so the
    rest of the pipeline (:func:`~urgencias_core.data.series.weekly_series`, the models,
    the analysis) works on it unchanged.
    """
    from urgencias_core.data.series import TOTAL_CAUSE_GLOSA

    cache = Path(cache_dir)
    if serie == TOTAL_SERIES:
        daily = pd.read_parquet(_fetch(DAILY_FILE, cache, base_url, max_age_hours))
    elif serie in MIRROR_SERIES:
        path = _fetch(SERIES_FILE, cache, base_url, max_age_hours)
        try:
            daily = pd.read_parquet(path, columns=["facility_code", "date", serie])
        except (KeyError, ValueError) as exc:  # a copy built without that series
            raise MirrorUnavailable(f"la copia semanal no trae la serie {serie!r}") from exc
        daily = daily.rename(columns={serie: "count"})
    else:
        raise ValueError(f"serie desconocida: {serie!r}. Opciones: {', '.join(SERIES_INFO)}")
    wanted = {canonical_code(c) for c in codes}
    daily = daily[daily["facility_code"].astype(str).isin(wanted)].copy()
    names = mirror_facilities(cache, base_url, max_age_hours).set_index("codigo")["nombre"]
    daily["facility_code"] = daily["facility_code"].astype(str)
    daily["date"] = pd.to_datetime(daily["date"])
    return pd.DataFrame(
        {
            "year": daily["date"].dt.year.astype("int16"),
            "date": daily["date"],
            "facility_code": daily["facility_code"],
            "facility_name": daily["facility_code"].map(names).fillna(""),
            "cause_id": "1",
            "cause_group": TOTAL_CAUSE_GLOSA,
            "age_group": "",
            "count": daily["count"].astype("int64"),
        }
    ).reset_index(drop=True)


__all__ = [
    "MIRROR_BASE_URL",
    "IncompleteMirror",
    "MIRROR_SERIES",
    "SERIES_INFO",
    "TOTAL_SERIES",
    "MirrorUnavailable",
    "build_mirror",
    "canonical_code",
    "mirror_facilities",
    "mirror_meta",
    "mirror_rows",
]
