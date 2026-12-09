"""Is there a calibration of the intervals that does better than none?

``run_forecast(calibrate=True)`` widens each band by a factor taken from the model's errors
on its 3 backtest windows, and never narrows it. On 40 hospitals that made the P80 loss
worse in most of them (``docs/modelos.md``), so it is off by default. This script tries
other ways of using the same errors, on the forecasts of ``Ensamble``:

- ``banda``: a factor per quantile on the distance to the median, as today, but allowed to
  narrow (``ensanchar`` is today's rule, which only widens);
- ``nivel``: a factor per quantile on the quantile itself, the median included, which also
  corrects a forecast that runs low or high (a change of level);
- ``tramo``: separate factors for weeks 1-4, 5-13 and 14 onwards of the forecast;
- more windows (``k6``: 6 instead of 3) and shrinking the factor halfway to 1 (``mitad``);
- ``conjunto``: one factor for all the establishments, from the windows of every one of
  them, instead of one per establishment;
- ``reciente``: the weeks already observed of the windows that have not ended yet. A
  24-week window that started 8 weeks ago has 8 weeks to learn from, and they are the
  latest: the other methods wait until a window ends, so their newest error is from a
  forecast made half a year ago;
- ``sesgo``: one factor for every quantile, the median of what happened over the median
  forecast. It moves the forecast up or down without changing its shape: the correction
  for a level that changed.

For each establishment it runs one long rolling backtest (24-week windows every 8 weeks)
and keeps the forecasts of ``Ensamble`` (``predicciones.csv``; ``--reusar`` reads them
back instead of fitting again). Then, for each test window, every method takes its factors
from windows that had ended before the test window started, as ``run_forecast`` would on
that date, and is scored on the test window. An establishment counts once (its mean over
the test windows) and each method is compared with not calibrating.

The summary ends with what explains the results (``diagnostics``): how the weeks under
the P80 are spread over horizons, windows and establishments; whether the error of a
window says anything about the next one; and what follows a backtest in which the P80
fell short, the case in which the report used to suggest ``--calibrar``. Not part of the
installed package.

    uv run python experiments/calibracion.py --espejo CARPETA --out resultados/

``--quitar N`` drops the last N weeks of every series, which moves every window; several
values (``--quitar 0 2 4 6``) are pooled as more test windows.

``CARPETA`` holds the weekly mirror files (``diario.parquet``, ``diario_series.parquet``,
``establecimientos.csv``, ``meta.json``) from the repository's ``datos`` branch.
"""

from __future__ import annotations

import argparse
import tempfile
import warnings
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass
from functools import partial
from pathlib import Path

import numpy as np
import pandas as pd
from calendario_ensamble import busiest, load_weekly, sample
from ventanas_backtest import sign_p

LENGTH, STEP = 24, 8
GAP = LENGTH // STEP  # windows between a test window and the last one that ended before it
MEMBERS = ("AutoARIMACalendario", "ArmónicoCalendario", "MSTLCalendario")  # as the default
SEGMENTS = ((0, 4), (4, 13), (13, LENGTH))


@dataclass(frozen=True)
class Method:
    """How the factors are taken from past windows and applied."""

    # banda: on the distance to the median; nivel: on each quantile; sesgo: the same
    # factor on every quantile
    kind: str = "banda"
    windows: int = 3  # past windows of the establishment
    widen_only: bool = False  # never under 1 (today's rule)
    by_segment: bool = False  # separate factors by weeks of the forecast
    shrink: float = 1.0  # 1: the factor as estimated; 0.5: halfway to 1
    pooled: bool = False  # one factor for all the establishments
    recent: bool = False  # also the observed weeks of the windows that have not ended


METHODS = {
    "ensanchar": Method(widen_only=True),  # run_forecast(calibrate=True)
    "banda": Method(),
    "banda-mitad": Method(shrink=0.5),
    "banda-k6": Method(windows=6),
    "banda-k6-tramo": Method(windows=6, by_segment=True),
    "nivel": Method(kind="nivel"),
    "nivel-mitad": Method(kind="nivel", shrink=0.5),
    "nivel-k6": Method(kind="nivel", windows=6),
    "banda-conjunto": Method(pooled=True, windows=6),
    "banda-conjunto-tramo": Method(pooled=True, windows=6, by_segment=True),
    "nivel-conjunto": Method(kind="nivel", pooled=True, windows=6),
    "banda-reciente": Method(recent=True, windows=6),
    "banda-reciente-mitad": Method(recent=True, windows=6, shrink=0.5),
    "nivel-reciente": Method(kind="nivel", recent=True, windows=6),
    "sesgo-reciente": Method(kind="sesgo", recent=True, windows=2),
    "sesgo-reciente-mitad": Method(kind="sesgo", recent=True, windows=2, shrink=0.5),
    "sesgo-reciente-k1": Method(kind="sesgo", recent=True, windows=1),
    "sesgo-k3": Method(kind="sesgo"),
    "banda-reciente-conjunto": Method(pooled=True, recent=True, windows=6),
    "sesgo-reciente-conjunto": Method(kind="sesgo", pooled=True, recent=True, windows=2),
}


def one(args: tuple[str, str, str, str, int]) -> pd.DataFrame:
    """One row per window and forecast week: the outcome and the quantiles of Ensamble."""
    code, region, cache, serie, drop = args
    warnings.filterwarnings("ignore")
    from urgencias_core.eval.backtest import backtest
    from urgencias_core.eval.metrics import WIS_QUANTILES
    from urgencias_core.models.ensemble import MedianEnsemble
    from urgencias_core.models.registry import default_models

    weekly = load_weekly(code, cache, serie)
    if weekly is None:
        return pd.DataFrame()
    if drop:
        weekly = weekly.iloc[:-drop]
    every = default_models(region or None)
    models = {m: every[m] for m in MEMBERS}
    models["Ensamble"] = partial(MedianEnsemble, dict(models))
    run = backtest(weekly, models, LENGTH, 40, STEP, quantiles=WIS_QUANTILES)
    parts = []
    for w in run.windows:
        if "Ensamble" not in w.preds or len(w.actual) < LENGTH:
            continue
        pred = w.preds["Ensamble"].drop(columns="timestamp").reset_index(drop=True)
        pred.insert(0, "y", w.actual["count"].to_numpy(dtype=float))
        pred.insert(0, "h", np.arange(len(pred)))
        pred.insert(0, "origin", w.origin)
        parts.append(pred)
    if not parts:
        return pd.DataFrame()
    return pd.concat(parts, ignore_index=True).assign(code=code, drop=drop)


def factors(past: pd.DataFrame, cols: list[str], method: Method) -> dict[str, float]:
    """The factor of each quantile column from the rows of past windows."""
    out = {}
    y, med = past["y"].to_numpy(), past["q50"].to_numpy()
    if method.kind == "sesgo":
        ok = med > 1e-9
        f = float(np.median(y[ok] / med[ok])) if ok.sum() >= 5 else 1.0
        return {col: max(1.0 + method.shrink * (f - 1.0), 0.0) for col in cols}
    for col in cols:
        q = int(col[1:]) / 100
        pred = past[col].to_numpy()
        if method.kind == "nivel":
            ok = pred > 1e-9
            ratio, level = y[ok] / pred[ok], q
        elif col == "q50":
            continue
        else:
            sign = 1.0 if q > 0.5 else -1.0
            width = sign * (pred - med)
            ok = width > 1e-9
            ratio, level = sign * (y[ok] - med[ok]) / width[ok], (q if q > 0.5 else 1 - q)
        f = float(np.quantile(ratio, level)) if ok.sum() >= 5 else 1.0
        if method.widen_only:
            f = max(1.0, f)
        out[col] = max(1.0 + method.shrink * (f - 1.0), 0.0)
    return out


def apply(test: pd.DataFrame, f: dict[str, float], cols: list[str], method: Method) -> pd.DataFrame:
    """The test forecast with the factors applied, the quantiles kept in order."""
    out = test.copy()
    if method.kind in ("nivel", "sesgo"):
        for col in cols:
            out[col] = test[col] * f[col]
    else:
        for col in cols:
            if col != "q50":
                out[col] = test["q50"] + f[col] * (test[col] - test["q50"])
    out[cols] = np.sort(out[cols].to_numpy(dtype=float), axis=1)  # cols go from low to high
    return out


def calibrated(test: pd.DataFrame, past: pd.DataFrame, cols: list[str], m: Method) -> pd.DataFrame:
    if not m.by_segment:
        return apply(test, factors(past, cols, m), cols, m)
    parts = []
    for a, b in SEGMENTS:
        seg = past[(past["h"] >= a) & (past["h"] < b)]
        part = test[(test["h"] >= a) & (test["h"] < b)]
        parts.append(apply(part, factors(seg, cols, m), cols, m))
    return pd.concat(parts).sort_values("h")


def evaluate(preds: pd.DataFrame) -> pd.DataFrame:
    """Per establishment, position, test window and method: the scores on the test window."""
    from urgencias_core.eval.metrics import WIS_QUANTILES, score

    cols = sorted((c for c in preds.columns if c.startswith("q")), key=lambda c: int(c[1:]))
    most = max(m.windows for m in METHODS.values())
    rows = []
    for drop, block in preds.groupby("drop"):
        by_code = {c: g for c, g in block.groupby("code")}
        for code, g in by_code.items():
            origins = sorted(g["origin"].unique(), reverse=True)  # most recent first
            for i, origin in enumerate(origins):
                if i + GAP + most > len(origins):
                    break  # the same test windows for every method
                test = g[g["origin"] == origin]
                actual = pd.DataFrame({"count": test["y"].to_numpy()})
                outs = {"ninguna": test}
                for name, m in METHODS.items():
                    # recent: every window before this one, the weeks observed by now;
                    # otherwise only the windows that had ended
                    past_origins = origins[i + (1 if m.recent else GAP) :][: m.windows]
                    # with pooled, every establishment and the windows of the same weeks
                    # (their grids may be a week apart)
                    source = block if m.pooled else g
                    first = past_origins[-1] - pd.Timedelta(weeks=STEP)
                    past = source[
                        (source["origin"] <= past_origins[0]) & (source["origin"] > first)
                    ]
                    if m.recent:
                        seen = past["origin"] + pd.to_timedelta(7 * (past["h"] + 1), unit="D")
                        past = past[seen <= origin]
                    outs[name] = calibrated(test, past, cols, m)
                for name, out in outs.items():
                    s = score(actual, out[cols].reset_index(drop=True), WIS_QUANTILES)
                    rows.append(
                        {"code": code, "drop": drop, "origin": origin, "method": name}
                        | {k: s[k] for k in ("qloss_80", "wis", "mae", "covered", "n")}
                    )
    return pd.DataFrame(rows)


def summary(res: pd.DataFrame) -> str:
    """Each method against not calibrating, per establishment."""
    per_code = res.groupby(["code", "drop"])["origin"].nunique().groupby("code").sum()
    lines = [
        f"{res['code'].nunique()} establecimientos, {per_code.median():.0f} ventanas de prueba "
        f"cada uno (posiciones: {sorted(int(d) for d in res['drop'].unique())})"
    ]
    for metric in ("qloss_80", "wis", "mae"):
        per = res.groupby(["code", "method"])[metric].mean().unstack("method")
        lines.append(f"\n{metric} frente a no calibrar (cambio mediano, total, mejor/peor, p):")
        for name in METHODS:
            rel = per[name] / per["ninguna"] - 1
            better, worse = int((rel < 0).sum()), int((rel > 0).sum())
            total = per[name].sum() / per["ninguna"].sum() - 1
            lines.append(
                f"  {name:22s} {100 * rel.median():+6.1f} %  {100 * total:+6.1f} %  "
                f"{better:3d}/{worse:3d}  p = {sign_p(better, better + worse):.3f}"
            )
    cov = res.groupby("method", sort=False)[["covered", "n"]].sum()
    lines.append("\nsemanas bajo el P80:")
    for name, r in cov.iterrows():
        lines.append(f"  {name:22s} {r['covered'] / r['n']:.1%}")
    return "\n".join(lines)


LOW_COVERAGE = 0.65  # as report.py: a backtest far under the 80 % of the P80


def diagnostics(preds: pd.DataFrame, res: pd.DataFrame) -> str:
    """Why calibrating with an establishment's own errors does not work: what its past
    windows say about the next one."""
    d = preds.copy()
    lines = ["\nDiagnóstico (pronósticos de Ensamble sin calibrar)"]
    share = {q: 100 * (d["y"] <= d[f"q{q}"]).mean() for q in (20, 50, 80, 95)}
    lines.append(
        "semanas bajo cada cuantil: " + ", ".join(f"P{q} {v:.1f} %" for q, v in share.items())
    )
    d["in80"] = d["y"] <= d["q80"]
    for label, (a, b) in zip(("1-4", "5-13", "14+"), SEGMENTS, strict=True):
        part = d[(d["h"] >= a) & (d["h"] < b)]
        lines.append(f"  semanas {label}: bajo el P80 {100 * part['in80'].mean():.1f} %")
    # one row per window: its weeks under the P80 and its error of level
    d["ratio"] = np.log(d["y"].clip(lower=1) / d["q50"].clip(lower=1))
    keys = ["drop", "code", "origin"]
    w = d.groupby(keys).agg(
        under=("in80", "sum"), n=("in80", "size"), y=("y", "sum"), q50=("q50", "sum")
    )
    w = w.reset_index().sort_values(keys)
    w["cov"] = w["under"] / w["n"]
    w["bias"] = np.log(w["y"].clip(lower=1) / w["q50"].clip(lower=1))
    draws = np.random.default_rng(0).binomial(LENGTH, d["in80"].mean(), 100000)
    chance = float(np.mean(draws < LENGTH / 2))
    lines.append(
        f"por ventana de {LENGTH} semanas: bajo el P80 en menos de la mitad de las semanas, "
        f"{100 * (w['cov'] < 0.5).mean():.0f} % de las ventanas; en todas, "
        f"{100 * (w['cov'] == 1).mean():.0f} % (si las semanas fueran independientes: "
        f"{100 * chance:.1f} % "
        "bajo la mitad)"
    )
    between = d.groupby(keys)["ratio"].mean().var() / d["ratio"].var()
    lines.append(
        f"del error semanal (log de lo real sobre el P50), {100 * between:.0f} % de la varianza "
        "es común a las semanas de la ventana: un error de nivel"
    )
    # what had been seen when each window started: the 3 windows that had ended (GAP back)
    by = w.groupby(["drop", "code"])
    back = range(GAP, GAP + 3)
    w["past"] = sum(by["under"].shift(k) for k in back) / sum(by["n"].shift(k) for k in back)
    w["past_bias"] = by["bias"].shift(GAP)
    seen = w.dropna(subset=["past"])
    low = seen["past"] < LOW_COVERAGE
    lines.append(
        f"con 3 ventanas, el backtest muestra menos de {100 * LOW_COVERAGE:.0f} % bajo el P80 en "
        f"{100 * low.mean():.0f} % de los casos ({len(seen)} pronósticos con 3 ventanas terminadas)"
    )
    rho = seen["past"].rank().corr(seen["cov"].rank())
    rho_bias = seen["past_bias"].rank().corr(seen["bias"].rank())
    lines.append(
        f"correlación de rangos entre el backtest y el pronóstico siguiente: {rho:+.2f} en las "
        f"semanas bajo el P80; {rho_bias:+.2f} en el error de nivel (frente a la ventana "
        f"que terminó justo antes)"
    )
    wide = res.pivot_table(index=keys, columns="method", values="qloss_80").reset_index()
    seen = seen.merge(wide, on=keys, how="left")
    for label, part in (
        ("corto", seen[seen["past"] < LOW_COVERAGE]),
        ("resto", seen[seen["past"] >= LOW_COVERAGE]),
    ):
        after = 100 * part["under"].sum() / part["n"].sum()
        scored = part.dropna(subset=["ninguna", "ensanchar"])
        per = scored.groupby("code")[["ninguna", "ensanchar"]].mean()
        rel = per["ensanchar"] / per["ninguna"] - 1
        total = scored["ensanchar"].sum() / scored["ninguna"].sum() - 1
        lines.append(
            f"  backtest {label} ({len(part)} casos): el pronóstico siguiente queda bajo el P80 en "
            f"{after:.0f} % de las semanas; ensanchar cambia su pérdida P80 {100 * total:+.1f} % "
            f"(mediana por establecimiento {100 * rel.median():+.1f} %, mejor en "
            f"{int((rel < 0).sum())} y peor en {int((rel > 0).sum())})"
        )
    return "\n".join(lines)


def main() -> int:
    from urgencias_core.data.mirror import MIRROR_SERIES, TOTAL_SERIES

    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--espejo", required=True, help="carpeta con diario.parquet")
    ap.add_argument("--out", type=Path, default=Path("resultados_calibracion"))
    ap.add_argument("--top", type=int, default=40, help="hospitales con más atenciones")
    ap.add_argument("--codigos", type=Path, help="archivo con los códigos a usar, en vez de --top")
    ap.add_argument("--tipos", nargs="+", help="muestra de estos tipos, en vez de --top")
    ap.add_argument("--muestra", type=int, default=60, help="tamaño de la muestra de --tipos")
    ap.add_argument("--semilla", type=int, default=0)
    ap.add_argument("--serie", default=TOTAL_SERIES, choices=[TOTAL_SERIES, *MIRROR_SERIES])
    ap.add_argument("--quitar", type=int, nargs="+", default=[0], help="semanas finales quitadas")
    ap.add_argument("--reusar", action="store_true", help="leer predicciones.csv de --out")
    ap.add_argument("--workers", type=int, default=2)
    args = ap.parse_args()

    args.out.mkdir(parents=True, exist_ok=True)
    saved = args.out / "predicciones.csv"
    if args.reusar:
        preds = pd.read_csv(saved, dtype={"code": str}, parse_dates=["origin"])
    else:
        if args.codigos:
            codes = args.codigos.read_text().split()
        elif args.tipos:
            codes = sample(args.espejo, args.tipos, args.muestra, args.semilla)
        else:
            codes = busiest(args.espejo, args.top)
        fac = pd.read_csv(Path(args.espejo) / "establecimientos.csv", dtype=str).fillna("")
        region = fac.set_index("codigo")["region"].to_dict()
        with tempfile.TemporaryDirectory() as cache:
            # mirror_rows reads <cache>/espejo/; point it at the local copy, no download
            (Path(cache) / "espejo").symlink_to(Path(args.espejo).resolve())
            jobs = [
                (c, region.get(c, ""), cache, args.serie, d) for d in args.quitar for c in codes
            ]
            with ProcessPoolExecutor(args.workers) as pool:
                parts = list(pool.map(one, jobs))
        preds = pd.concat(parts, ignore_index=True)
        preds.to_csv(saved, index=False)
    res = evaluate(preds)
    res.to_csv(args.out / "calibracion_por_prueba.csv", index=False)
    text = summary(res) + "\n" + diagnostics(preds, res)
    (args.out / "resumen.txt").write_text(text + "\n", encoding="utf-8")
    print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
