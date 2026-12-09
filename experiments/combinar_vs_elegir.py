"""Combine the models or pick one? A nested rolling-origin study.

``run_forecast`` picks one model per establishment on 3 backtest windows. A companion
study (``ventanas_backtest.py``) found that this choice does no better than always using
the Armónico. This script asks whether combining the models does better than choosing:
``Ensamble``, the median of AutoARIMA, Armónico and MSTL quantile by quantile (its
members when the study was made).

``--calendario`` repeats it with the default models after 0.7.0: AutoARIMA, the Armónico
and MSTL with the calendar (holidays and the school calendar of each establishment's
region) join the models to choose from, and ``Ensamble`` is their median. The earlier
ensembles stay, to see them on the same windows: ``Ensamble070`` (only the Armónico with
the calendar, the default of 0.7.0) and ``EnsambleSinCalendario``.

For each establishment it runs one long rolling backtest (24-week windows every 8 weeks).
At each test window it takes the 3 windows that end before it, as ``run_forecast`` would
on that date, and compares on the test window, which none of them saw:

- ``elegir``: the model with the lowest P80 loss on those windows among the single
  models (what ``run_forecast`` did until 0.4, and does with ``select_by``);
- ``elegir+Ensamble``: the same choice with ``Ensamble`` also competing;
- each model used always, ``Ensamble`` included.

Each arm is scored raw and after the calibration ``run_forecast`` applies (factors from
the same 3 windows). ``Ensamble`` is computed from the members' backtest predictions, which
is what ``MedianEnsemble`` returns, without fitting them twice. Results are written as CSV.
Not part of the installed package.

    uv run python experiments/combinar_vs_elegir.py --espejo CARPETA --out resultados/

``--serie`` repeats the study on one of the series by cause or age of the weekly mirror
(``respiratorias``, ``pediatricas``...) instead of the total of attendances. Establishments
with a median under 10 attendances a week in that series are skipped. ``--quitar N`` drops
the last N weeks of every series, which moves every window N weeks back: 0 to 7 give the
eight possible positions of windows taken 8 weeks apart.

``CARPETA`` holds the weekly mirror files (``diario.parquet``, ``diario_series.parquet``,
``establecimientos.csv``, ``meta.json``) from the repository's ``datos`` branch.
"""

from __future__ import annotations

import argparse
import tempfile
import warnings
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd
from ventanas_backtest import _weekly, busiest, sign_p

LENGTH, STEP, K = 24, 8, 3  # the 3 windows before a test window are i+3, i+4, i+5
BASE = ("SeasonalNaive", "AutoARIMA", "Armónico", "MSTL")
MEMBERS = ("AutoARIMA", "Armónico", "MSTL")  # the ensemble of the study, without calendar
# --calendario: the models with the calendar, and the ensembles built with them
CALENDAR = ("AutoARIMACalendario", "ArmónicoCalendario", "MSTLCalendario")
ENSEMBLES = {
    "Ensamble": CALENDAR,  # the default ensemble after 0.7.0
    "Ensamble070": ("AutoARIMA", "ArmónicoCalendario", "MSTL"),  # the default of 0.7.0
    "EnsambleSinCalendario": MEMBERS,
}
METRICS = ("qloss_80", "wis", "covered")
MIN_MEDIAN_WEEKLY = 10  # as the demo: skip series with almost no activity


def median_combine(preds: list[pd.DataFrame]) -> pd.DataFrame:
    """Quantile-by-quantile median of the members' predictions, as ``MedianEnsemble``."""
    out = pd.DataFrame({"timestamp": preds[0]["timestamp"].to_numpy()})
    for col in [c for c in preds[0].columns if c.startswith("q")]:
        out[col] = np.median(np.vstack([p[col].to_numpy(dtype=float) for p in preds]), axis=0)
    return out


def one(args: tuple[str, str, str, int, str | None]) -> pd.DataFrame:
    """Per test window and arm: the model used and its raw and calibrated test scores.

    The last item is the establishment's region to add the models with the calendar and
    the ensembles built on them (``--calendario``), or ``None`` for the original study.
    """
    code, cache, serie, drop, region = args
    warnings.filterwarnings("ignore")
    from urgencias_core.eval.backtest import backtest
    from urgencias_core.eval.calibration import apply_calibration, calibration_factors
    from urgencias_core.eval.metrics import WIS_QUANTILES, score
    from urgencias_core.models.registry import available_models

    weekly = _weekly(code, cache, serie)
    if weekly["count"].tail(52).median() < MIN_MEDIAN_WEEKLY:
        return pd.DataFrame()
    if drop:
        weekly = weekly.iloc[:-drop]
    base = BASE if region is None else (*BASE, *CALENDAR)
    ensembles = {"Ensamble": MEMBERS} if region is None else ENSEMBLES
    models = {m: f for m, f in available_models(region or None).items() if m in base}
    run = backtest(weekly, models, LENGTH, 40, STEP, quantiles=WIS_QUANTILES)
    wins = run.windows  # most recent first, STEP weeks apart
    for w in wins:
        for name, names in ensembles.items():
            members = [w.preds[m] for m in names if m in w.preds]
            if len(members) == len(names):
                w.preds[name] = median_combine(members)
    s = run.scores()
    gap = LENGTH // STEP  # first window that ends before the test window starts
    if s.empty or len(wins) < gap + K + 1:  # no history for one test window
        return pd.DataFrame()
    table = s.pivot(index="origin", columns="model", values="qloss_80")
    rows = []
    for i, test in enumerate(wins):
        if i + gap + K > len(wins):
            break
        sel = wins[i + gap : i + gap + K]
        past = table.loc[[w.origin for w in sel]].mean()
        arms = {
            "elegir": past[list(base)].idxmin(),
            "elegir+Ensamble": past[[*base, "Ensamble"]].idxmin(),
            **{m: m for m in (*base, *ensembles)},
        }
        for arm, model in arms.items():
            if model not in test.preds:
                continue
            pred = test.preds[model]
            fit = [(w.actual, w.preds[model]) for w in sel if model in w.preds]
            factors = calibration_factors([a for a, _ in fit], [p for _, p in fit], WIS_QUANTILES)
            raw = score(test.actual, pred, WIS_QUANTILES)
            cal = score(test.actual, apply_calibration(pred, factors), WIS_QUANTILES)
            rows.append(
                {
                    "code": code,
                    "test_origin": test.origin,
                    "arm": arm,
                    "model": model,
                    "n": raw["n"],
                    **{m: raw[m] for m in METRICS},
                    **{f"{m}_cal": cal[m] for m in METRICS},
                }
            )
    return pd.DataFrame(rows)


def summary(res: pd.DataFrame) -> str:
    """Each arm against ``elegir``, per establishment, on the same test windows."""
    arms = res["arm"].unique().tolist()
    full = res.groupby(["code", "test_origin"])["arm"].transform("size") == len(arms)
    res = res[full]
    lines = [
        f"{res['code'].nunique()} establecimientos, "
        f"{res.groupby('code')['test_origin'].nunique().median():.0f} ventanas de prueba cada uno"
    ]
    for m in ("qloss_80", "qloss_80_cal", "wis", "wis_cal"):
        per = res.groupby(["code", "arm"])[m].mean().unstack("arm")
        lines.append(f"\n{m} frente a 'elegir' (cambio mediano, total, mejor/peor, p):")
        for arm in [a for a in arms if a != "elegir"]:
            rel = per[arm] / per["elegir"] - 1
            better, worse = int((rel < 0).sum()), int((rel > 0).sum())
            total = per[arm].sum() / per["elegir"].sum() - 1
            lines.append(
                f"  {arm:22s} {100 * rel.median():+6.1f} %  {100 * total:+6.1f} %  "
                f"{better:2d}/{worse:2d}  p = {sign_p(better, better + worse):.2f}"
            )
    for m in ("qloss_80", "wis"):
        per = res.groupby(["code", "arm"])[m].mean().unstack("arm")
        lines.append(f"\nEnsamble frente a cada uno, {m} (cambio mediano, mejor/peor):")
        for arm in [a for a in arms if a != "Ensamble"]:
            rel = per["Ensamble"] / per[arm] - 1
            better, worse = int((rel < 0).sum()), int((rel > 0).sum())
            lines.append(f"  {arm:22s} {100 * rel.median():+6.1f} %  {better:2d}/{worse:2d}")
    cov = res.groupby("arm")[["covered", "covered_cal", "n"]].sum()
    lines.append("\ncobertura P80 en prueba (sin calibrar, calibrado):")
    for arm, r in cov.iterrows():
        lines.append(f"  {arm:22s} {r['covered'] / r['n']:.1%}  {r['covered_cal'] / r['n']:.1%}")
    share = res[res["arm"] == "elegir+Ensamble"]["model"].value_counts(normalize=True)
    lines.append(
        "\ncon Ensamble compitiendo, se elige: "
        + ", ".join(f"{k} {v:.0%}" for k, v in share.items())
    )
    return "\n".join(lines)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--espejo", required=True, help="carpeta con diario.parquet")
    ap.add_argument("--out", type=Path, default=Path("resultados_combinar"))
    ap.add_argument("--top", type=int, default=40, help="establecimientos con más atenciones")
    ap.add_argument("--codigos", type=Path, help="archivo con los códigos a usar, en vez de --top")
    ap.add_argument("--workers", type=int, default=2)
    ap.add_argument("--serie", default="total", help="serie de la copia semanal")
    ap.add_argument("--quitar", type=int, default=0, help="semanas finales que se descartan")
    ap.add_argument(
        "--calendario",
        action="store_true",
        help="con los modelos con calendario para elegir y en Ensamble",
    )
    args = ap.parse_args()

    codes = args.codigos.read_text().split() if args.codigos else busiest(args.espejo, args.top)
    args.out.mkdir(parents=True, exist_ok=True)
    fac = pd.read_csv(Path(args.espejo) / "establecimientos.csv", dtype=str).fillna("")
    region = fac.set_index("codigo")["region"].to_dict()
    with tempfile.TemporaryDirectory() as cache:
        # mirror_rows reads <cache>/espejo/; point it at the local copy, no download
        (Path(cache) / "espejo").symlink_to(Path(args.espejo).resolve())
        with ProcessPoolExecutor(args.workers) as pool:
            jobs = [
                (c, cache, args.serie, args.quitar, region.get(c, "") if args.calendario else None)
                for c in codes
            ]
            parts = list(pool.map(one, jobs))
    skipped = [c for c, p in zip(codes, parts, strict=True) if p.empty]
    if skipped:
        print("sin atenciones o historia suficientes:", ", ".join(skipped))
    res = pd.concat(parts, ignore_index=True)
    res.to_csv(args.out / "combinar_por_prueba.csv", index=False)
    text = summary(res)
    (args.out / "resumen.txt").write_text(text + "\n", encoding="utf-8")
    print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
