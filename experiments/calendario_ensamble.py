"""Do the holidays and the school calendar help at long horizons and inside Ensamble?

``docs/regresores.md`` measured ``ArmónicoFeriados`` and ``ArmónicoCalendario`` against the
Armónico on 4-week windows, in the 40 busiest hospitals and for the total of attendances.
Before they can join the default models, this script measures what was missing:

- the default horizon, 26 weeks (``--horizonte``, with windows ``--paso`` weeks apart);
- as members of ``Ensamble``: the median of AutoARIMA, Armónico and MSTL (the default
  ensemble until 0.6.1) against the same median with ``ArmónicoFeriados`` or
  ``ArmónicoCalendario`` in the Armónico's place (``EnsambleCalendario``, the default
  ensemble since then);
- small establishments (``--tipos SAPU SUR --muestra 60``: a seeded random sample of the
  establishments of those types with a full history);
- the series by cause or age of the weekly mirror (``--serie``).

For each establishment it runs one rolling backtest of the default models plus the two
Armónico variants; the three ensembles are medians of their predictions, as
``MedianEnsemble`` returns. Each pair of ``PAIRS`` is compared on the windows where both
produced a forecast: the P80 loss and the WIS of the whole window, and the P80 loss of
weeks 1-4, 5-13 and 14 onwards. An establishment counts once (its mean loss over the
windows), and a sign test over the establishments says whether the candidate wins in more
of them than chance would give. Results are written as CSV. Not part of the installed
package.

    uv run python experiments/calendario_ensamble.py --espejo CARPETA --out resultados/

The calendar is taken as known for the whole horizon. The official dates of a year are
published in November or December of the year before, so a 26-week forecast made in the
second half of a year uses dates that were not official yet.

``CARPETA`` holds the weekly mirror files (``diario.parquet``, ``diario_series.parquet``,
``establecimientos.csv``, ``meta.json``) from the repository's ``datos`` branch.
"""

from __future__ import annotations

import argparse
import tempfile
import warnings
from concurrent.futures import ProcessPoolExecutor
from functools import partial
from pathlib import Path

import numpy as np
import pandas as pd

WINDOWS = 40
MIN_MEDIAN_WEEKLY = 10  # as the demo: skip series with almost no activity
MEMBERS = ("AutoARIMA", "Armónico", "MSTL")  # the ensemble without calendar
SEGMENTS = {"1-4": (0, 4), "5-13": (4, 13), "14+": (13, None)}
PAIRS = (  # (base, candidate)
    ("Armónico", "ArmónicoFeriados"),
    ("Armónico", "ArmónicoCalendario"),
    ("ArmónicoFeriados", "ArmónicoCalendario"),
    ("Ensamble", "EnsambleFeriados"),
    ("Ensamble", "EnsambleCalendario"),
    ("EnsambleFeriados", "EnsambleCalendario"),
    ("Ensamble", "ArmónicoCalendario"),
)
METRICS = ("qloss_80", "wis", *(f"qloss_80_{s}" for s in SEGMENTS))


def load_weekly(code: str, cache: str, serie: str) -> pd.DataFrame | None:
    """The weekly series of an establishment since 2022; ``None`` with almost no activity."""
    from urgencias_core.data.mirror import mirror_rows
    from urgencias_core.data.series import COVID_EXCLUDE_YEARS, weekly_series

    df = mirror_rows({code}, cache_dir=cache, base_url="", max_age_hours=1e9, serie=serie)
    df = df[(df["year"] >= 2022) & ~df["year"].isin(COVID_EXCLUDE_YEARS)]
    weekly = weekly_series(df, code)
    return None if weekly["count"].tail(52).median() < MIN_MEDIAN_WEEKLY else weekly


def window_rows(code: str, run) -> pd.DataFrame:
    """Per window and model: the scores of the whole window and the P80 loss by segment."""
    from urgencias_core.eval.metrics import WIS_QUANTILES, quantile_loss, score

    rows = []
    for w in run.windows:
        y = w.actual["count"].to_numpy(dtype=float)
        for model, pred in w.preds.items():
            s = score(w.actual, pred, WIS_QUANTILES)
            q80 = pred["q80"].to_numpy(dtype=float)[: len(y)]
            row = {"code": code, "origin": w.origin, "model": model}
            row |= {k: s[k] for k in ("qloss_80", "wis", "covered", "n")}
            for seg, (a, b) in SEGMENTS.items():
                part = slice(a, b)
                row[f"qloss_80_{seg}"] = (
                    quantile_loss(y[part], q80[part], 0.8) if len(y[part]) else np.nan
                )
            rows.append(row)
    return pd.DataFrame(rows)


def one(args: tuple[str, str, str, str, int, int]) -> pd.DataFrame:
    """The backtest of one establishment: the default models and the Armónico variants."""
    code, region, cache, serie, length, step = args
    warnings.filterwarnings("ignore")
    from urgencias_core.eval.backtest import backtest
    from urgencias_core.eval.metrics import WIS_QUANTILES
    from urgencias_core.features.calendar import school_region
    from urgencias_core.models.ensemble import MedianEnsemble
    from urgencias_core.models.registry import available_models

    weekly = load_weekly(code, cache, serie)
    if weekly is None:
        return pd.DataFrame()
    every = available_models(school_region(region) if region else None)
    names = ("AutoARIMA", "Armónico", "MSTL", "ArmónicoFeriados", "ArmónicoCalendario")
    models = {m: every[m] for m in names}
    for suffix, harmonic in (("", "Armónico"), ("Feriados", "ArmónicoFeriados")) + (
        ("Calendario", "ArmónicoCalendario"),
    ):
        members = [harmonic if m == "Armónico" else m for m in MEMBERS]
        # the same factories, so the backtest combines their predictions without refitting
        models[f"Ensamble{suffix}"] = partial(MedianEnsemble, {m: models[m] for m in members})
    run = backtest(weekly, models, length, WINDOWS, step, quantiles=WIS_QUANTILES)
    return window_rows(code, run)


def busiest(espejo: str, top: int) -> list[str]:
    """The hospitals with most attendances in the last year (all causes)."""
    daily = pd.read_parquet(Path(espejo) / "diario.parquet")
    last = daily[daily["date"] >= daily["date"].max() - pd.Timedelta(days=364)]
    fac = pd.read_csv(Path(espejo) / "establecimientos.csv", dtype=str)
    hospitals = set(fac.loc[fac["tipo"] == "Hospital", "codigo"])
    last = last[last["facility_code"].astype(str).isin(hospitals)]
    return last.groupby("facility_code", observed=True)["count"].sum().nlargest(top).index.tolist()


def sample(espejo: str, types: list[str], n: int, seed: int) -> list[str]:
    """A seeded random sample of the establishments of ``types`` with data since the first
    week of 2022 and up to the last week of the mirror."""
    fac = pd.read_csv(Path(espejo) / "establecimientos.csv", dtype=str)
    fac = fac[fac["tipo"].isin(types)]
    since, until = pd.to_datetime(fac["desde"]), pd.to_datetime(fac["hasta"])
    full = fac[(since <= "2022-01-03") & (until >= until.max() - pd.Timedelta(days=7))]
    return full["codigo"].sort_values().sample(min(n, len(full)), random_state=seed).tolist()


def summary(res: pd.DataFrame, title: str, pairs=PAIRS) -> tuple[str, pd.DataFrame]:
    """Each pair, per metric: the change of the candidate over the establishments, read
    together as ``compare_establishments`` does (an establishment counts once)."""
    from urgencias_core.eval.compare import pooled_stats

    lines = [title]
    rows = []
    for base, cand in pairs:
        both = res[res["model"].isin((base, cand))]
        paired = both.groupby(["code", "origin"])["model"].transform("nunique") == 2
        per = both[paired].groupby(["code", "model"])[list(METRICS)].mean()
        lines.append(
            f"\n{cand} frente a {base} (cambio mediano [intervalo de 95 %], total, mejor/peor, p):"
        )
        for metric in METRICS:
            t = per[metric].unstack("model").dropna()
            if t.empty:
                continue
            s = pooled_stats(t[cand] / t[base] - 1)
            total = t[cand].sum() / t[base].sum() - 1
            lines.append(
                f"  {metric:14s} {100 * s['cambio_mediano']:+6.1f} %  "
                f"[{100 * s['ic_bajo']:+5.1f}, {100 * s['ic_alto']:+5.1f}]  {100 * total:+6.1f} %  "
                f"{s['mejor']:3d}/{s['peor']:3d}  p = {s['p']:.3f}"
            )
            rows.append(
                {"base": base, "candidate": cand, "metric": metric, "n": s["establecimientos"]}
                | {k: s[k] for k in ("cambio_mediano", "ic_bajo", "ic_alto")}
                | {"cambio_total": total, "mejor": s["mejor"], "peor": s["peor"], "p": s["p"]}
            )
    cov = res.groupby("model", sort=False)[["covered", "n"]].sum()
    lines.append("\nsemanas bajo el P80:")
    for model, r in cov.iterrows():
        lines.append(f"  {model:20s} {r['covered'] / r['n']:.1%}")
    return "\n".join(lines), pd.DataFrame(rows)


def main(one=one, pairs=PAIRS, doc: str = __doc__) -> int:
    """The command line, shared with the experiments that reuse this design with other
    models (``one``) and comparisons (``pairs``)."""
    from urgencias_core.data.mirror import MIRROR_SERIES, TOTAL_SERIES

    ap = argparse.ArgumentParser(description=doc.splitlines()[0])
    ap.add_argument("--espejo", required=True, help="carpeta con diario.parquet")
    ap.add_argument("--out", type=Path, default=Path("resultados_calendario_ensamble"))
    ap.add_argument("--top", type=int, default=40, help="hospitales con más atenciones")
    ap.add_argument("--codigos", type=Path, help="archivo con los códigos a usar, en vez de --top")
    ap.add_argument("--tipos", nargs="+", help="muestra de estos tipos, en vez de --top")
    ap.add_argument("--muestra", type=int, default=60, help="tamaño de la muestra de --tipos")
    ap.add_argument("--semilla", type=int, default=0)
    ap.add_argument("--serie", default=TOTAL_SERIES, choices=[TOTAL_SERIES, *MIRROR_SERIES])
    ap.add_argument("--horizonte", type=int, default=26, help="semanas de cada ventana")
    ap.add_argument("--paso", type=int, default=8, help="semanas entre ventanas")
    ap.add_argument("--workers", type=int, default=2)
    args = ap.parse_args()

    if args.codigos:
        codes = args.codigos.read_text().split()
    elif args.tipos:
        codes = sample(args.espejo, args.tipos, args.muestra, args.semilla)
    else:
        codes = busiest(args.espejo, args.top)
    fac = pd.read_csv(Path(args.espejo) / "establecimientos.csv", dtype=str).fillna("")
    region = fac.set_index("codigo")["region"].to_dict()
    args.out.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as cache:
        # mirror_rows reads <cache>/espejo/; point it at the local copy, no download
        (Path(cache) / "espejo").symlink_to(Path(args.espejo).resolve())
        jobs = [(c, region.get(c, ""), cache, args.serie, args.horizonte, args.paso) for c in codes]
        with ProcessPoolExecutor(args.workers) as pool:
            parts = list(pool.map(one, jobs))
    skipped = [c for c, p in zip(codes, parts, strict=True) if p.empty]
    if skipped:
        print("sin atenciones o historia suficientes:", ", ".join(skipped))
    res = pd.concat(parts, ignore_index=True)
    res.to_csv(args.out / "puntajes_por_ventana.csv", index=False)
    per = res.groupby("code")["origin"].nunique()
    title = (
        f"{res['code'].nunique()} establecimientos, serie {args.serie}, ventanas de "
        f"{args.horizonte} semanas cada {args.paso}; {per.median():.0f} por establecimiento, "
        f"orígenes del {res['origin'].min():%Y-%m-%d} al {res['origin'].max():%Y-%m-%d}"
    )
    text, table = summary(res, title, pairs)
    table.to_csv(args.out / "comparaciones.csv", index=False)
    (args.out / "resumen.txt").write_text(text + "\n", encoding="utf-8")
    print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
