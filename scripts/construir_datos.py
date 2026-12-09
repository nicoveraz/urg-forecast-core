"""Build the weekly data published on the repository's ``datos`` branch.

Run by .github/workflows/datos.yml. Five steps:

1. ``espejo``: download DEIS once and write the mirror (daily totals per
   establishment + metadata) that ``urg-forecast`` reads by default.
2. ``flunet``: copy Chile's WHO FluNet series (viral circulation) for the example
   regressor model ``ArmónicoFluNet``.
3. ``demo``: run the default forecast for every establishment with enough
   history and write one small JSON per establishment for the site's demo page
   (``demo/<code>.json``), and one more for each series of :data:`DEMO_SERIES` with
   enough attendances (``demo/<serie>/<code>.json``).
4. ``regresor``: the worked example of adding an external regressor. For the busiest
   establishments, compare Armónico with and without external regressors (holidays from
   the calendar, FluNet viral positivity) over many
   backtest windows (:func:`urgencias_core.eval.compare.compare_models`) and write
   ``demo/regresor.json`` for the demo page, plus ``demo/regresor/<code>.json`` with
   what each model predicted week by week in every window (the demo uses it to show why
   a narrower band can be worse). Needs ``flunet`` and ``demo`` first.
5. ``juntar``: only when the work was split. ``demo`` and ``regresor`` take almost all
   the time, fitting models, so the workflow splits the establishments among parallel
   jobs with ``--parte K/N``. Each job writes its establishments' files and a part of the
   index (``demo/indice.parte-K-de-N.json``, ``demo/regresor.parte-K-de-N.json``);
   ``juntar`` merges the parts into ``indice.json`` and ``regresor.json`` and deletes
   them. The result is the same as without ``--parte``.

Usage::

    uv run python scripts/construir_datos.py espejo salida/
    uv run python scripts/construir_datos.py flunet salida/
    uv run python scripts/construir_datos.py demo salida/ --workers 4
    uv run python scripts/construir_datos.py regresor salida/ --workers 4

Split in two, as the workflow does with more parts::

    uv run python scripts/construir_datos.py demo salida/ --parte 1/2
    uv run python scripts/construir_datos.py demo salida/ --parte 2/2
    uv run python scripts/construir_datos.py juntar salida/
    uv run python scripts/construir_datos.py regresor salida/ --parte 1/2
    uv run python scripts/construir_datos.py regresor salida/ --parte 2/2
    uv run python scripts/construir_datos.py juntar salida/
"""

from __future__ import annotations

import argparse
import json
import logging
import re
import sys
import warnings
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path

import pandas as pd

HORIZON = 26
HISTORY_WEEKS_SHOWN = 156
MIN_MEDIAN_WEEKLY = 10  # skip establishments with almost no activity
# Series by cause or age the demo also shows, next to the total: those in which the
# default model was measured (docs/modelos.md). Each one costs as much as the total.
DEMO_SERIES = ("respiratorias", "pediatricas")

# Regressor example: candidates compared against BASE on many short windows.
REG_TOP = 40  # busiest establishments analysed (each takes a few minutes)
REG_HORIZON, REG_WINDOWS, REG_STEP = 4, 36, 4
REG_BASE = "Armónico"
REG_CANDIDATES = (
    "ArmónicoFeriados",
    "ArmónicoCalendario",
    "ArmónicoFluNet",
    "ArmónicoFluNetProy",
)
POSITIVITY_WEEKS_SHOWN = 156
# Other --criterio values whose backtest score each demo detail carries (p80 is always there).
CRITERIA_DEMO = {
    "p50": "qloss_50",
    "p90": "qloss_90",
    "p95": "qloss_95",
    "media": "qloss_mean",
    "wis": "wis",
}


def _round(x: float) -> float:
    return float(round(x, 1))


def analysis_block(weekly: pd.DataFrame) -> dict:
    """Descriptive analysis for the demo page (see urgencias_core.analysis)."""
    from urgencias_core.analysis import (
        seasonal_profile,
        summary,
        year_over_year,
        yearly_summary,
    )
    from urgencias_core.analysis.report import week_label

    s = summary(weekly)
    prof = seasonal_profile(weekly)
    yoy = year_over_year(weekly).dropna(subset=["change_pct"])
    last_year = weekly["timestamp"].iloc[-1].year
    cur = weekly[weekly["timestamp"].dt.year == last_year]

    def num(x, digits=1):
        return None if pd.isna(x) else float(round(float(x), digits))

    return {
        "nivel": num(s["weekly_mean_last_year"], 0),
        "cambio_nivel": num(s["level_change_pct"]),
        "interanual": num(yoy["change_pct"].iloc[-1]) if len(yoy) else None,
        "amplitud": num(100 * (s["seasonal_amplitude"] - 1), 0),
        "alta": [s["usual_peak_week"], week_label(s["usual_peak_week"])],
        "baja": [s["usual_low_week"], week_label(s["usual_low_week"])],
        "anual": [
            [int(y), int(r["weeks"]), num(r["weekly_mean"], 0), num(r["change_pct"])]
            for y, r in yearly_summary(weekly).iterrows()
        ],
        "tipico": [
            [int(w), num(r["mean"], 0), num(r["low"], 0), num(r["high"], 0), num(r["index"], 3)]
            for w, r in prof.iterrows()
        ],
        "anio": last_year,
        "actual": [
            [int(t.isocalendar()[1]), int(v)]
            for t, v in zip(cur["timestamp"], cur["count"], strict=True)
        ],
    }


_POSITIVITY: pd.DataFrame | None = None  # FluNet positivity, loaded once per worker


def _positivity(out_dir: str) -> pd.DataFrame | None:
    """FluNet positivity from the copy just written to ``out_dir`` (None if missing)."""
    global _POSITIVITY
    if _POSITIVITY is None:
        from urgencias_core.data.flunet import FLUNET_FILE, weekly_positivity

        path = Path(out_dir) / FLUNET_FILE
        if not path.exists():
            return None
        _POSITIVITY = weekly_positivity(pd.read_csv(path, low_memory=False))
    return _POSITIVITY


def _region(name: str) -> str | None:
    """The school-calendar region for a DEIS region name (None: the most common calendar)."""
    from urgencias_core.features.calendar import school_region

    return school_region(name) if name else None


def regressor_block(weekly: pd.DataFrame, out_dir: str, region: str = "") -> dict:
    """Forecasts of Armónico with and without each example regressor, for the demo toggles.

    Raw quantiles (no calibration) so the only difference between the lines is the
    regressor. ``valores`` holds what each model assumed for the forecast weeks: counts of
    days for the calendar (school holidays as days of the week without classes, from the
    calendar of ``region``) and percentages for the positivity.
    """
    from urgencias_core.models.exogenous import HarmonicExogenous, HarmonicFluNet
    from urgencias_core.models.harmonic import HarmonicRegression
    from urgencias_core.models.protocol import HorizonSpec
    from urgencias_core.models.registry import FLUNET_PROY
    from urgencias_core.regressors import calendar

    spec = HorizonSpec(grain="W-MON", length=HORIZON)
    models: dict = {
        "Armónico": HarmonicRegression,
        "ArmónicoFeriados": lambda: HarmonicExogenous.from_regressor(calendar(), ["holidays"]),
        "ArmónicoCalendario": lambda: HarmonicExogenous.from_regressor(
            calendar(region=_region(region))
        ),
    }
    scales = {"school_holiday": 7, "flu": 100, "rsv": 100}  # share of the week -> days; %
    pos = _positivity(out_dir)
    if pos is not None:
        models["ArmónicoFluNet"] = lambda: HarmonicFluNet(positivity=pos)
        models["ArmónicoFluNetProy"] = lambda: HarmonicFluNet(positivity=pos, **FLUNET_PROY)
    out = {}
    for name, factory in models.items():
        try:
            m = factory()
            m.fit(weekly, "count")
            pred = m.predict(spec)
        except Exception:  # noqa: BLE001 - a failing variant just has no toggle
            continue
        item = {
            "pronostico": [
                [str(r.timestamp.date()), _round(r.q50), _round(r.q80)] for r in pred.itertuples()
            ]
        }
        if hasattr(m, "regressor_path"):
            path = m.regressor_path(spec)
            cols = [c for c in path.columns if c != "timestamp"]
            item["valores"] = [
                [str(t.date())] + [_round(scales.get(c, 1) * float(r[c])) for c in cols]
                for t, (_, r) in zip(path["timestamp"], path.iterrows(), strict=True)
            ]
            item["columnas"] = cols
        out[name] = item
    return out


def forecast_one(code: str, out_dir: str, cache_dir: str) -> dict:
    """Forecast one establishment from the local mirror; return its index entry.

    The entry lists in ``x`` the series of :data:`DEMO_SERIES` that also got a forecast.
    """
    warnings.filterwarnings("ignore")
    from urgencias_core.data.mirror import mirror_facilities

    base = Path(out_dir).resolve().as_uri() + "/"
    fac = mirror_facilities(cache_dir=cache_dir, base_url=base, max_age_hours=1e9)
    info = fac.set_index("codigo").loc[code].to_dict()
    entry = {
        "c": code,
        "n": info.get("nombre", ""),
        "t": info.get("tipo", ""),
        "r": info.get("region", ""),
        "k": info.get("comuna", ""),
        "s": info.get("servicio", ""),
    }
    out = forecast_series(entry, "total", out_dir, cache_dir)
    if out["ok"]:
        done = [s for s in DEMO_SERIES if forecast_series(entry, s, out_dir, cache_dir)["ok"]]
        if done:
            out["x"] = done
    return out


def forecast_series(entry: dict, serie: str, out_dir: str, cache_dir: str) -> dict:
    """Forecast one series of an establishment and write its detail file; return the index
    entry (``ok`` False with the reason when there is no forecast)."""
    from urgencias_core.data.mirror import TOTAL_SERIES, mirror_rows
    from urgencias_core.data.series import COVID_EXCLUDE_YEARS, NoDataError, weekly_series
    from urgencias_core.eval.metrics import WIS_QUANTILES
    from urgencias_core.forecast import min_weeks_needed, run_forecast

    code = entry["c"]
    total = serie == TOTAL_SERIES
    base = Path(out_dir).resolve().as_uri() + "/"
    df = mirror_rows({code}, cache_dir=cache_dir, base_url=base, max_age_hours=1e9, serie=serie)
    df = df[(df["year"] >= 2022) & ~df["year"].isin(COVID_EXCLUDE_YEARS)]
    weekly = weekly_series(df, code)
    if len(weekly) < min_weeks_needed(HORIZON):
        return entry | {"ok": False, "motivo": f"solo {len(weekly)} semanas completas"}
    if weekly["count"].median() < MIN_MEDIAN_WEEKLY:
        return entry | {"ok": False, "motivo": "muy pocas atenciones semanales"}
    try:
        # the package default (Ensamble, uncalibrated), with every model backtested; the
        # lower quantiles feed the WIS column, so the demo can show which model each
        # criterion of --criterio would pick
        res = run_forecast(
            weekly,
            HORIZON,
            code=code,
            name=entry["n"],
            region=_region(entry["r"]),
            quantiles=WIS_QUANTILES,
        )
    except NoDataError as exc:
        return entry | {"ok": False, "motivo": str(exc)}
    except Exception as exc:  # noqa: BLE001 - one bad series must not stop the batch
        return entry | {"ok": False, "motivo": f"error: {str(exc)[:80]}"}

    hist = res.history.tail(HISTORY_WEEKS_SHOWN)
    detail = entry | {
        "ok": True,
        "historia": [
            [str(t.date()), int(v)] for t, v in zip(hist["timestamp"], hist["count"], strict=False)
        ],
        "pronostico": [
            [str(r.timestamp.date()), _round(r.q50), _round(r.q80), _round(r.q95)]
            for r in res.forecast.itertuples()
        ],
        "backtest": [
            {
                "modelo": m,
                "mae": _round(r["mae"]),
                "mape": _round(100 * r["mape"]) if pd.notna(r["mape"]) else None,  # all-zero weeks
                "p80": _round(r["qloss_80"]),
                **{k: _round(r[c]) for k, c in CRITERIA_DEMO.items() if pd.notna(r.get(c))},
            }
            for m, r in res.backtest.sort_values("qloss_80").iterrows()
        ],
        "mejor": res.best,
        "criterio": res.select_by,  # None: the default model, no choice
        "cobertura": list(res.coverage80),
        "ventanas": res.backtest_origins,
        "semanas_backtest": res.backtest_weeks,
        "escala": {k: _round(v) for k, v in res.interval_scale.items()},
        "analisis": analysis_block(weekly),
    }
    folder = Path(out_dir) / "demo"
    if total:  # the regressor example of the demo is about the total of attendances
        detail["regresores"] = regressor_block(weekly, out_dir, entry["r"])
    else:
        detail["serie"] = serie
        folder = folder / serie
        folder.mkdir(exist_ok=True)
    (folder / f"{code}.json").write_text(
        json.dumps(detail, ensure_ascii=False, separators=(",", ":"))
    )
    return entry | {"ok": True, "m": res.best, "u": str(res.history["timestamp"].iloc[-1].date())}


def _local_cache(salida: Path) -> Path:
    """Copy the mirror just built in ``salida`` into a cache dir, so reads need no network."""
    import shutil

    from urgencias_core.data.flunet import FLUNET_FILE
    from urgencias_core.data.mirror import FACILITIES_FILE, META_FILE, SERIES_FILE

    local = salida / ".cache"
    (local / "espejo").mkdir(parents=True, exist_ok=True)
    for f in ("diario.parquet", SERIES_FILE, FACILITIES_FILE, META_FILE, FLUNET_FILE):
        if (salida / f).exists():
            shutil.copy(salida / f, local / "espejo" / f)
    return local


def _pct(x: float) -> float | None:
    return None if pd.isna(x) else float(round(100 * x, 1))


def backtest_summary(scores: pd.DataFrame, names: list[str]) -> dict:
    """Per model, over the windows where every model produced a forecast.

    ``ancho``: mean P50-to-P80 width; ``sobre``: % of weeks above the P80 (expected 20);
    ``corto`` and ``exceso``: the two parts of the P80 loss (weeks above the P80 cost 0.8
    per attendance, weeks below 0.2); ``perdida`` is their sum.
    """
    done = scores.groupby("origin")["model"].nunique()
    s = scores[scores["origin"].isin(done[done == len(names)].index)]
    out = {}
    for m in names:
        g = s[s["model"] == m]
        if g.empty:
            continue
        short, excess = _round(g["qloss_80_short"].mean()), _round(g["qloss_80_excess"].mean())
        out[m] = {
            "ventanas": int(len(g)),
            "ancho": _round(g["width_80"].mean()),
            "sobre": _pct(1 - g["covered"].sum() / g["n"].sum()),
            "corto": short,
            "exceso": excess,
            "perdida": _round(short + excess),
        }
    return out


def backtest_detail(run, names: list[str]) -> list[dict]:
    """Every window, oldest first: its weeks, what happened and each model's P50 and P80."""
    out = []
    for w in sorted(run.windows, key=lambda w: w.origin):
        preds = {}
        for m in names:
            p = w.preds.get(m)
            preds[m] = (
                None
                if p is None
                else [
                    [_round(v) for v in p["q50"]],
                    [_round(v) for v in p["q80"]],
                ]
            )
        out.append(
            {
                "origen": str(w.origin.date()),
                "semanas": [str(t.date()) for t in w.actual["timestamp"]],
                "real": [int(round(v)) for v in w.actual["count"]],
                "modelos": preds,
            }
        )
    return out


def compare_one(code: str, out_dir: str, cache_dir: str, region: str = "") -> dict:
    """Paired comparison of the regressor candidates against the base for one establishment.

    One backtest feeds both the comparisons and the week-by-week detail (``detalle``),
    which :func:`regressor_example` writes to its own file. ``region`` (as DEIS writes it)
    chooses the school calendar of ``ArmónicoCalendario``.
    """
    warnings.filterwarnings("ignore")
    from urgencias_core.data.flunet import load_flunet, weekly_positivity
    from urgencias_core.data.mirror import mirror_rows
    from urgencias_core.data.series import COVID_EXCLUDE_YEARS, weekly_series
    from urgencias_core.eval.backtest import backtest
    from urgencias_core.eval.compare import compare_scores
    from urgencias_core.models.exogenous import HarmonicFluNet
    from urgencias_core.models.registry import FLUNET_PROY, available_models

    base = Path(out_dir).resolve().as_uri() + "/"
    df = mirror_rows({code}, cache_dir=cache_dir, base_url=base, max_age_hours=1e9)
    df = df[(df["year"] >= 2022) & ~df["year"].isin(COVID_EXCLUDE_YEARS)]
    weekly = weekly_series(df, code)
    pos = weekly_positivity(load_flunet(cache_dir=cache_dir, base_url=base, max_age_hours=1e9))
    models = available_models(_region(region))
    fixed = {  # same models as the registry, with the positivity already loaded
        "ArmónicoFluNet": lambda: HarmonicFluNet(positivity=pos),
        "ArmónicoFluNetProy": lambda: HarmonicFluNet(positivity=pos, **FLUNET_PROY),
    }
    names = [REG_BASE, *REG_CANDIDATES]
    run = backtest(
        weekly,
        {m: fixed.get(m, models.get(m)) for m in names},
        REG_HORIZON,
        REG_WINDOWS,
        REG_STEP,
    )
    scores = run.scores()
    comparisons = compare_scores(scores, REG_BASE, list(REG_CANDIDATES), REG_HORIZON)
    out: dict = {"c": code, "candidatos": {}}
    windows = None
    for cand, cmp in comparisons.items():
        s = cmp.summary()
        out["candidatos"][cand] = {
            "veredicto": cmp.verdict,
            **{
                part: {
                    "n": int(r["ventanas"]),
                    "gana": int(r["gana"]),
                    "pierde": int(r["pierde"]),
                    "p": float(round(r["p"], 3)),
                    "mediana": _pct(r["cambio_mediano"]),
                    "ic": [_pct(r["ic_bajo"]), _pct(r["ic_alto"])],
                    "total": _pct(r["cambio_total"]),
                }
                for part, r in s.iterrows()
            },
        }
        w = cmp.windows.set_index("origin")
        if windows is None:
            windows = w[["base", "winter"]].copy()
        windows[cand] = w["candidate"]
    if windows is not None:
        out["ventanas"] = [
            [str(t.date()), bool(r["winter"]), _round(r["base"])]
            + [None if pd.isna(r[c]) else _round(r[c]) for c in REG_CANDIDATES]
            for t, r in windows.sort_index().iterrows()
        ]
    out["resumen"] = backtest_summary(scores, names)
    out["detalle"] = backtest_detail(run, names)
    return out


Part = tuple[int, int]  # (K, N) of --parte K/N: the K-th of N parts, from 1


def parse_part(text: str) -> Part:
    m = re.fullmatch(r"(\d+)/(\d+)", text)
    if not m or not 1 <= int(m[1]) <= int(m[2]):
        raise argparse.ArgumentTypeError("usa K/N, con K entre 1 y N (por ejemplo 2/4)")
    return int(m[1]), int(m[2])


def take_part(items: list, part: Part | None) -> list:
    """The items of one part: every N-th, so the parts get alike loads whatever the order."""
    return items if part is None else items[part[0] - 1 :: part[1]]


def part_file(salida: Path, stem: str, part: Part) -> Path:
    return salida / "demo" / f"{stem}.parte-{part[0]}-de-{part[1]}.json"


def read_parts(salida: Path, stem: str) -> list[dict] | None:
    """The parts of ``stem`` in order, or None if there is none. Fails if some is missing
    or they come from different splits."""
    found = {}
    for path in (salida / "demo").glob(f"{stem}.parte-*-de-*.json"):
        k, n = (int(x) for x in re.findall(r"\d+", path.name[len(stem) :]))
        found[k, n] = path
    if not found:
        return None
    sizes = {n for _, n in found}
    if len(sizes) != 1 or {k for k, _ in found} != set(range(1, max(sizes) + 1)):
        got = ", ".join(sorted(p.name for p in found.values()))
        raise SystemExit(f"{stem}: faltan partes o son de divisiones distintas ({got})")
    return [json.loads(found[k, n].read_text()) for k, n in sorted(found)]


def drop_parts(salida: Path, stem: str) -> None:
    for path in (salida / "demo").glob(f"{stem}.parte-*-de-*.json"):
        path.unlink()


def regressor_payload(salida: Path, results: list[dict]) -> dict:
    """``demo/regresor.json``: FluNet positivity, its projection and the comparisons."""
    from urgencias_core.data.flunet import FLUNET_FILE, weekly_positivity
    from urgencias_core.models.exogenous import project_series

    pos = weekly_positivity(pd.read_csv(salida / FLUNET_FILE, low_memory=False))
    pos = pos.dropna(subset=["flu", "rsv"])
    proj = {v: project_series(pos, v, 26) for v in ("flu", "rsv")}
    tail = pos.tail(POSITIVITY_WEEKS_SHOWN)
    return {
        "base": REG_BASE,
        "candidatos": list(REG_CANDIDATES),
        "horizonte": REG_HORIZON,
        "ventanas": REG_WINDOWS,
        "paso": REG_STEP,
        "flunet_hasta": str(pos["timestamp"].iloc[-1].date()),
        "positividad": [
            [str(t.date()), _round(100 * f), _round(100 * r)]
            for t, f, r in zip(tail["timestamp"], tail["flu"], tail["rsv"], strict=True)
        ],
        "proyeccion": [
            [str(t.date()), _round(100 * proj["flu"][t]), _round(100 * proj["rsv"][t])]
            for t in proj["flu"].index
        ],
        "establecimientos": sorted(results, key=lambda r: -r["vol"]),
    }


def write_regressor(salida: Path, results: list[dict]) -> None:
    (salida / "demo" / "regresor.json").write_text(
        json.dumps(regressor_payload(salida, results), ensure_ascii=False, separators=(",", ":"))
    )
    print(f"regresor: {len(results)} establecimientos comparados")


def regressor_example(salida: Path, workers: int, top: int, part: Part | None = None) -> int:
    """Write ``demo/regresor.json``: FluNet positivity and the paired comparisons.

    With ``part``, compare only that part of the establishments and leave the results in
    a part file for ``juntar``.
    """
    import shutil

    from urgencias_core.data.flunet import FLUNET_FILE

    if not (salida / FLUNET_FILE).exists():
        print("regresor: no FluNet copy this week; skipped")
        return 0
    index = json.loads((salida / "demo" / "indice.json").read_text())["establecimientos"]
    ok = [e["c"] for e in index if e["ok"]]
    # busiest = highest median weekly attendance over the last year shown in each detail
    volume = {}
    for code in ok:
        hist = json.loads((salida / "demo" / f"{code}.json").read_text())["historia"][-52:]
        volume[code] = float(pd.Series([v for _, v in hist]).median())
    codes = take_part(sorted(volume, key=volume.get, reverse=True)[:top], part)
    names = {e["c"]: e for e in index}

    local = _local_cache(salida)
    detail_dir = salida / "demo" / "regresor"
    detail_dir.mkdir(parents=True, exist_ok=True)
    results = []
    with ProcessPoolExecutor(max_workers=workers) as pool:
        futs = {
            pool.submit(compare_one, c, str(salida), str(local), names[c]["r"]): c for c in codes
        }
        for i, fut in enumerate(as_completed(futs), 1):
            code = futs[fut]
            try:
                r = fut.result()
            except Exception as exc:  # noqa: BLE001 - one bad series must not stop the batch
                print(f"regresor: {code} failed ({str(exc)[:80]})")
                continue
            e = names[code]
            detail = {"c": code, "n": e["n"], "ventanas": r.pop("detalle")}
            (detail_dir / f"{code}.json").write_text(
                json.dumps(detail, ensure_ascii=False, separators=(",", ":"))
            )
            results.append(r | {"n": e["n"], "r": e["r"], "t": e["t"], "vol": volume[code]})
            print(f"regresor {i}/{len(codes)}", flush=True)
    shutil.rmtree(local)
    if part is None:
        write_regressor(salida, results)
    else:
        part_file(salida, "regresor", part).write_text(
            json.dumps(results, ensure_ascii=False, separators=(",", ":"))
        )
        print(f"regresor, parte {part[0]} de {part[1]}: {len(results)} establecimientos")
    return 0


def network_coverage(salida: Path, index: list[dict]) -> dict | None:
    """The backtests of every establishment together: in how many weeks the real value
    stayed under the P80 (``semanas``: covered, total), over how many establishments, and
    in how many of them it fell short enough for the report to say so (``cortos``).

    One establishment's three windows say little about its intervals; the whole network
    says whether the P80 keeps its promise. ``None`` when no detail has a backtest.
    """
    from urgencias_core.report import LOW_COVERAGE

    covered = weeks = count = short = 0
    for e in index:
        path = salida / "demo" / f"{e['c']}.json"
        if not e["ok"] or not path.exists():
            continue
        c, n = json.loads(path.read_text()).get("cobertura") or (0, 0)
        if n:
            covered, weeks, count = covered + c, weeks + n, count + 1
            short += c / n < LOW_COVERAGE
    if not weeks:
        return None
    return {"semanas": [covered, weeks], "establecimientos": count, "cortos": short}


def write_index(salida: Path, index: list[dict]) -> None:
    """``demo/indice.json``: the mirror's metadata, the backtests of the whole network
    together (:func:`network_coverage`) and one entry per establishment."""
    from urgencias_core import __version__
    from urgencias_core.data.mirror import META_FILE

    index = sorted(index, key=lambda e: (e.get("r") or "~", e.get("n") or ""))
    meta = json.loads((salida / META_FILE).read_text())
    meta |= {"version": __version__, "calculado": pd.Timestamp.now(tz="UTC").strftime("%Y-%m-%d")}
    payload = {"meta": meta, "horizonte": HORIZON, "establecimientos": index}
    network = network_coverage(salida, index)
    if network:
        payload["cobertura"] = network
    (salida / "demo" / "indice.json").write_text(
        json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
    )
    ok = sum(e["ok"] for e in index)
    print(f"demo: {ok} con pronóstico, {len(index) - ok} sin datos suficientes")


def join_parts(salida: Path, only: list[str] | None = None) -> int:
    """Merge what the parallel jobs left: the index parts, then the regressor parts.

    The index needs every part and every establishment of the mirror exactly once (or
    those of ``only``, when the demo was limited with ``--solo``). The
    regressor example never blocks the publish: if a part is missing it is left out whole
    (no ``regresor.json``, no week-by-week detail), as when the step fails unsplit.
    """
    import shutil

    from urgencias_core.data.mirror import FACILITIES_FILE

    parts = read_parts(salida, "indice")
    if parts is not None:
        index = [e for part in parts for e in part]
        codes = sorted(e["c"] for e in index)
        expected = sorted(only or pd.read_csv(salida / FACILITIES_FILE, dtype=str)["codigo"])
        if codes != expected:
            raise SystemExit(
                f"indice: las partes traen {len(codes)} establecimientos y la copia "
                f"{len(expected)}; no se escribe el índice"
            )
        write_index(salida, index)
        drop_parts(salida, "indice")
    elif not (salida / "demo" / "indice.json").exists():
        raise SystemExit("indice: no hay partes ni demo/indice.json")
    try:
        parts = read_parts(salida, "regresor")
    except SystemExit as exc:
        print(f"{exc}; la demo queda sin el ejemplo de regresores")
        drop_parts(salida, "regresor")
        shutil.rmtree(salida / "demo" / "regresor", ignore_errors=True)
        return 0
    if parts is not None:
        write_regressor(salida, [r for part in parts for r in part])
        drop_parts(salida, "regresor")
    return 0


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    ap = argparse.ArgumentParser()
    ap.add_argument("paso", choices=["espejo", "flunet", "demo", "regresor", "juntar"])
    ap.add_argument("salida", type=Path)
    ap.add_argument("--cache", default="data/external/deis_cache")
    ap.add_argument("--desde", type=int, default=2021)
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--solo", nargs="*", help="demo, juntar: limit the demo to these codes")
    ap.add_argument("--top", type=int, default=REG_TOP, help="regresor: establishments")
    ap.add_argument("--parte", type=parse_part, metavar="K/N", help="demo, regresor: one part")
    args = ap.parse_args()

    if args.paso == "espejo":
        from urgencias_core.data.mirror import build_mirror

        meta = build_mirror(args.salida, start_year=args.desde, cache_dir=args.cache)
        print(json.dumps(meta, ensure_ascii=False, indent=2))
        return 0

    if args.paso == "flunet":
        from urgencias_core.data.flunet import FLUNET_FILE, download_flunet, weekly_positivity

        raw = download_flunet("CHL")
        weekly_positivity(raw)  # fail here, not in users' hands, if the format changed
        args.salida.mkdir(parents=True, exist_ok=True)
        raw.to_csv(args.salida / FLUNET_FILE, index=False)
        print(f"FluNet CHL: {len(raw)} rows, up to {raw['ISO_WEEKSTARTDATE'].max()}")
        return 0

    if args.paso == "regresor":
        return regressor_example(args.salida, args.workers, args.top, args.parte)

    if args.paso == "juntar":
        return join_parts(args.salida, args.solo)

    # demo: read the mirror just built in `salida` (no network), via a local cache dir
    import shutil

    from urgencias_core.data.mirror import FACILITIES_FILE

    (args.salida / "demo").mkdir(parents=True, exist_ok=True)
    local_cache = _local_cache(args.salida)
    fac = pd.read_csv(args.salida / FACILITIES_FILE, dtype=str)
    codes = take_part(args.solo or sorted(fac["codigo"]), args.parte)
    index = []
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        futs = {pool.submit(forecast_one, c, str(args.salida), str(local_cache)): c for c in codes}
        for i, fut in enumerate(as_completed(futs), 1):
            try:
                index.append(fut.result())
            except Exception as exc:  # noqa: BLE001 - one bad series must not stop the batch
                code = futs[fut]
                print(f"demo: {code} failed ({str(exc)[:80]})", flush=True)
                index.append(
                    {"c": code, "n": code, "ok": False, "motivo": f"error: {str(exc)[:80]}"}
                )
            if i % 25 == 0 or i == len(codes):
                print(f"{i}/{len(codes)}", flush=True)
    shutil.rmtree(local_cache)
    if args.parte is None:
        write_index(args.salida, index)
    else:
        part_file(args.salida, "indice", args.parte).write_text(
            json.dumps(index, ensure_ascii=False, separators=(",", ":"))
        )
        print(f"demo, parte {args.parte[0]} de {args.parte[1]}: {len(index)} establecimientos")
    return 0


if __name__ == "__main__":
    sys.exit(main())
