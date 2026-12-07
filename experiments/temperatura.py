"""Do temperature and rain help forecast emergency visits? A paired backtest (issue #49).

Daily temperature and precipitation come from Open-Meteo's historical weather API (ERA5
reanalysis and recent model runs; no API key; data under CC BY 4.0), at the coordinates of
each establishment's commune. They are averaged over DEIS weeks and added to the Armónico,
whose annual cycle already explains the season: the coefficient only sees how much a week
departs from what is usual for that time of year.

For each establishment and series (total, respiratory causes, under 15), one rolling
backtest (4-week windows, up to 36 origins, 4 weeks apart) of the Armónico with:

- nothing (``Armónico``), the reference;
- the mean temperature the model could really have had (``Temp``): published with one
  week of delay, used with a lag of one week, and the usual value of the week for what is
  not published yet. Only the first forecast week sees a real temperature;
- the same with a lag of two weeks (``TempRezago2``), so the first two forecast weeks see
  a real temperature, in case visits follow the cold with more delay;
- the same as ``Temp`` with the rain of the week (``TempLluvia``);
- the temperature, and temperature and rain, of the forecast weeks themselves
  (``TempOráculo``, ``TempLluviaOráculo``). Nobody has those in advance: they are the
  ceiling a perfect weather forecast would reach.

Each candidate is compared with ``Armónico`` on the P80 quantile loss, over all windows and
over the winter ones (May to September). Results are written as CSV. Not part of the
installed package.

    uv run python experiments/temperatura.py descargar --espejo CARPETA --clima CLIMA/
    uv run python experiments/temperatura.py comparar --espejo CARPETA --clima CLIMA/ --out res/

``CARPETA`` holds the weekly mirror files (``diario.parquet``, ``diario_series.parquet``,
``establecimientos.csv``, ``meta.json``) from the repository's ``datos`` branch. ``CLIMA``
is where ``descargar`` leaves one CSV per commune; it makes one request per commune.
"""

from __future__ import annotations

import argparse
import json
import tempfile
import time
import urllib.parse
import urllib.request
import warnings
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import pandas as pd

HORIZON, WINDOWS, STEP = 4, 36, 4
SERIES = ("total", "respiratorias", "pediatricas")
START = "2016-01-01"  # six years before the series start, for the usual value of each week
GEOCODING = "https://geocoding-api.open-meteo.com/v1/search"
ARCHIVE = "https://archive-api.open-meteo.com/v1/archive"
DAILY = "temperature_2m_mean,temperature_2m_min,precipitation_sum"
# Communes the geocoder does not find, or confuses with a namesake: (latitude, longitude).
COORDINATES = {
    "Cerro Navia": (-33.42, -70.74),
    "Coihaique": (-45.57, -72.07),
    "San Miguel": (-33.50, -70.65),
    "San Ramón": (-33.54, -70.64),
}
CANDIDATES = {  # name -> (columns, weeks of lag; None: the forecast weeks' own weather)
    "Temp": (("temp",), 1),
    "TempRezago2": (("temp",), 2),
    "TempLluvia": (("temp", "lluvia"), 1),
    "TempOráculo": (("temp",), None),
    "TempLluviaOráculo": (("temp", "lluvia"), None),
}


def _get(url: str, params: dict) -> dict:
    query = urllib.parse.urlencode(params)
    for wait in (0, 20, 60):
        time.sleep(wait)
        try:
            with urllib.request.urlopen(f"{url}?{query}", timeout=120) as resp:
                return json.load(resp)
        except OSError as exc:  # rate limit or network: wait and try again
            error = exc
    raise RuntimeError(f"{url}: {error}")


def busiest(espejo: str, top: int) -> list[str]:
    daily = pd.read_parquet(Path(espejo) / "diario.parquet")
    last = daily[daily["date"] >= daily["date"].max() - pd.Timedelta(days=364)]
    fac = pd.read_csv(Path(espejo) / "establecimientos.csv", dtype=str)
    hospitals = set(fac.loc[fac["tipo"] == "Hospital", "codigo"])
    last = last[last["facility_code"].astype(str).isin(hospitals)]
    return last.groupby("facility_code", observed=True)["count"].sum().nlargest(top).index.tolist()


def _slug(comuna: str) -> str:
    from urgencias_core.report import slug

    return slug(comuna)


def download(espejo: str, clima: Path, codes: list[str]) -> None:
    """One CSV of daily weather per commune of ``codes``, and ``comunas.csv`` with the
    coordinates used."""
    from urgencias_core.features.calendar import school_region

    fac = pd.read_csv(Path(espejo) / "establecimientos.csv", dtype=str).fillna("")
    fac = fac.set_index("codigo").loc[codes]
    end = json.loads((Path(espejo) / "meta.json").read_text())["ultima_fecha"]
    clima.mkdir(parents=True, exist_ok=True)
    places = []
    for comuna, region in sorted(set(zip(fac["comuna"], fac["region"], strict=True))):
        if comuna in COORDINATES:
            lat, lon = COORDINATES[comuna]
            found = "(fijada a mano)"
        else:
            query = {"name": comuna, "count": 10, "language": "es", "countryCode": "CL"}
            hits = _get(GEOCODING, query).get("results") or []
            # a namesake in another region is not the commune
            hits = [h for h in hits if school_region(h.get("admin1")) == school_region(region)]
            if not hits:
                print(f"sin coordenadas: {comuna} ({region})")
                continue
            hit = max(hits, key=lambda h: h.get("population") or 0)
            lat, lon, found = hit["latitude"], hit["longitude"], hit["name"]
        places.append({"comuna": comuna, "lat": lat, "lon": lon, "encontrado": found})
        dest = clima / f"{_slug(comuna)}.csv"
        if dest.exists():
            continue
        params = {"latitude": lat, "longitude": lon, "daily": DAILY}
        params |= {"start_date": START, "end_date": end, "timezone": "America/Santiago"}
        data = _get(ARCHIVE, params)["daily"]
        pd.DataFrame(data).rename(columns={"time": "date"}).to_csv(dest, index=False)
        print(f"{comuna}: {len(data['time'])} días")
        time.sleep(2)
    pd.DataFrame(places).to_csv(clima / "comunas.csv", index=False)


def weekly_weather(path: Path) -> pd.DataFrame:
    """Weather per DEIS week (the 7 days ending on each Monday): ``temp`` (mean of the
    daily means, °C) and ``lluvia`` (total, mm). Only complete weeks."""
    daily = pd.read_csv(path, parse_dates=["date"]).set_index("date")
    agg = daily.resample("W-MON").agg(
        temp=("temperature_2m_mean", "mean"),
        lluvia=("precipitation_sum", "sum"),
        dias=("temperature_2m_mean", "count"),
    )
    return agg[agg["dias"] == 7].drop(columns="dias").rename_axis("timestamp").reset_index()


def one(args: tuple) -> pd.DataFrame:
    """Per series, candidate and part (all windows, winter): the paired statistics.

    ``args``: establishment code, a label for it, the cache folder with the mirror, the
    file with its variable, the function that turns that file into a weekly table, the
    candidates (name -> columns and weeks of lag) and the series to compare."""
    code, label, cache, path, weekly_table, candidates, series = args
    warnings.filterwarnings("ignore")
    from urgencias_core.data.mirror import mirror_rows
    from urgencias_core.data.series import COVID_EXCLUDE_YEARS, weekly_series
    from urgencias_core.eval.backtest import backtest
    from urgencias_core.eval.compare import compare_scores
    from urgencias_core.models.exogenous import HarmonicExogenous
    from urgencias_core.models.harmonic import HarmonicRegression

    weather = weekly_table(Path(path))
    models = {"Armónico": HarmonicRegression}
    for name, (cols, lag) in candidates.items():
        if lag:  # a week is published the next one; later weeks get the usual value
            kwargs = {"lag_weeks": lag, "report_delay_weeks": 1, "future": "climatology"}
        else:
            kwargs = {"known_future": True}
        models[name] = lambda cols=cols, kwargs=kwargs: HarmonicExogenous(weather, cols, **kwargs)
    rows = []
    for serie in series:
        df = mirror_rows({code}, cache_dir=cache, base_url="", max_age_hours=1e9, serie=serie)
        df = df[(df["year"] >= 2022) & ~df["year"].isin(COVID_EXCLUDE_YEARS)]
        weekly = weekly_series(df, code)
        if weekly.empty or weekly["count"].tail(52).mean() < 50:
            continue  # too few visits a week for the comparison to mean anything
        scores = backtest(weekly, models, HORIZON, WINDOWS, STEP).scores()
        if scores.empty:
            continue
        for cand, cmp in compare_scores(scores, "Armónico", list(candidates), HORIZON).items():
            w = cmp.windows
            for part, sub in (("todas", w), ("invierno", w[w["winter"]])):
                stats = cmp._stats(sub)
                verdict = "sin diferencia"
                if stats["p"] < cmp.alpha:
                    verdict = "mejora" if stats["gana"] > stats["pierde"] else "empeora"
                rows.append(
                    {"code": code, "lugar": label, "serie": serie, "candidate": cand}
                    | {"part": part, "verdict": verdict}
                    | stats
                )
    return pd.DataFrame(rows)


def compare(
    espejo: str,
    files: dict[str, tuple[str, Path]],
    out: Path,
    series: tuple[str, ...],
    workers: int,
    weekly_table=weekly_weather,
    candidates: dict | None = None,
) -> str:
    """Run :func:`one` for every establishment of ``files`` (code -> label and file with
    its variable) and write ``comparaciones.csv`` and ``resumen.txt`` to ``out``."""
    candidates = candidates or CANDIDATES
    out.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as cache:
        # mirror_rows reads <cache>/espejo/; point it at the local copy, no download
        (Path(cache) / "espejo").symlink_to(Path(espejo).resolve())
        jobs = [
            (code, label, cache, str(path), weekly_table, candidates, series)
            for code, (label, path) in files.items()
        ]
        with ProcessPoolExecutor(workers) as pool:
            parts = list(pool.map(one, jobs))
    res = pd.concat(parts, ignore_index=True)
    res.to_csv(out / "comparaciones.csv", index=False)
    end = json.loads((Path(espejo) / "meta.json").read_text())["ultima_fecha"]
    lines = [
        f"{len(files)} hospitales, datos hasta {end}, ventanas de {HORIZON} semanas, "
        f"hasta {WINDOWS} por hospital"
    ]
    for serie in series:
        for part in ("todas", "invierno"):
            sub = res[(res["serie"] == serie) & (res["part"] == part)]
            n = sub["code"].nunique()
            per = sub.groupby("code")["ventanas"].first().median() if n else 0
            lines.append(
                f"\n{serie} ({n} hospitales, {per:.0f} ventanas por hospital), frente a "
                f"Armónico, ventanas: {part}"
            )
            for cand, g in sub.groupby("candidate", sort=False):
                won, lost = g["gana"].sum(), g["pierde"].sum()
                v = g["verdict"].value_counts()
                lines.append(
                    f"  {cand:18s} cambio mediano {100 * g['cambio_mediano'].median():+5.1f} %, "
                    f"pérdida total {100 * g['cambio_total'].median():+5.1f} %, "
                    f"ventanas ganadas {won / max(won + lost, 1):4.0%}, "
                    f"mejora {v.get('mejora', 0)} / empeora {v.get('empeora', 0)} / "
                    f"sin diferencia {v.get('sin diferencia', 0)}"
                )
    text = "\n".join(lines)
    (out / "resumen.txt").write_text(text + "\n", encoding="utf-8")
    return text


def weather_files(espejo: str, clima: Path, codes: list[str]) -> dict[str, tuple[str, Path]]:
    """Code -> commune and its weather file, for the establishments that have one."""
    fac = pd.read_csv(Path(espejo) / "establecimientos.csv", dtype=str).fillna("")
    comuna = fac.set_index("codigo")["comuna"].to_dict()
    files = {c: (comuna[c], clima / f"{_slug(comuna[c])}.csv") for c in codes if c in comuna}
    return {c: f for c, f in files.items() if f[1].exists()}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("paso", choices=["descargar", "comparar"])
    ap.add_argument("--espejo", required=True, help="carpeta con la copia semanal")
    ap.add_argument("--clima", type=Path, required=True, help="carpeta de los CSV por comuna")
    ap.add_argument("--out", type=Path, default=Path("resultados_temperatura"))
    ap.add_argument("--top", type=int, default=40, help="hospitales con más atenciones")
    ap.add_argument("--series", nargs="+", default=list(SERIES), help="series a comparar")
    ap.add_argument(
        "--ranking", help="copia con la que elegir los hospitales (por defecto, --espejo)"
    )
    ap.add_argument("--workers", type=int, default=2)
    args = ap.parse_args()
    codes = busiest(args.ranking or args.espejo, args.top)
    if args.paso == "descargar":
        download(args.espejo, args.clima, codes)
    else:
        files = weather_files(args.espejo, args.clima, codes)
        print(compare(args.espejo, files, args.out, tuple(args.series), args.workers))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
