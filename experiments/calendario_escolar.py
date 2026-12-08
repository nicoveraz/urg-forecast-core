"""Does the school calendar help once the real dates are used? A paired backtest (issue #48).

``ArmónicoCalendario`` used a fixed winter break (12-26 July), which in 2024-2026 did not
overlap the real one in most regions. This script repeats the comparison of
``docs/regresores.md`` with the official dates of each establishment's region
(``features/_data/calendario_escolar.csv``). For each establishment it runs one rolling
backtest (4-week windows, up to 36 origins, 4 weeks apart) of the Armónico with:

- nothing (``Armónico``) and the holidays (``Feriados``), the two references;
- holidays, bridge days and school holidays (``Calendario``), the three variables of
  ``ArmónicoCalendario``;
- holidays and school holidays (``Vacaciones``), without the bridge days;
- holidays and the winter break alone (``Invierno``), since a single coefficient for the
  summer and the winter breaks may hide either;

the last three with the approximate windows (``Aprox``) and with the official dates
(``Oficial``). Each candidate is compared with ``Armónico`` and with ``Feriados`` on the
P80 quantile loss, over all windows and over those that forecast a week of June or July.
The approximate windows work as a control: same variables, wrong weeks. The summary also
gives each model's total loss and how often the outcome stayed under its P80. Results are
written as CSV. Not part of the installed package.

    uv run python experiments/calendario_escolar.py --espejo CARPETA --out resultados/

The verdict of one establishment (a sign test over its 36 windows) depends on where the
windows fall. ``--quitar N`` drops the last N weeks of every series, which moves every
window N weeks back: running it with 0, 1, 2 and 3 gives the four possible positions of
4-week windows taken 4 weeks apart. ``--variantes`` limits the candidates, to save time.
``--serie`` measures one of the series by cause or age of the weekly mirror
(``pediatricas``, ``respiratorias``...) instead of the total; establishments with a median
under 10 attendances a week in that series are skipped.

``CARPETA`` holds the weekly mirror files (``diario.parquet``, ``diario_series.parquet``,
``establecimientos.csv``, ``meta.json``) from the repository's ``datos`` branch.
"""

from __future__ import annotations

import argparse
import tempfile
import warnings
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import pandas as pd

HORIZON, WINDOWS, STEP = 4, 36, 4
BASES = ("Armónico", "Feriados")
VARIANTS = {  # name -> columns added to the Armónico
    "Calendario": ("holidays", "bridge_days", "school_holiday"),
    "Vacaciones": ("holidays", "school_holiday"),
    "Invierno": ("holidays", "winter_break"),
}
BREAK_MONTHS = (6, 7)
MIN_MEDIAN_WEEKLY = 10  # as the demo: skip series with almost no activity


def _table(region: str | None, exact: bool) -> pd.DataFrame:
    from urgencias_core.features.calendar import CalendarConfig, weekly_calendar

    end = f"{pd.Timestamp.today().year + 1}-12-31"
    cfg = CalendarConfig(region=region, exact_school_dates=exact)
    table = weekly_calendar("2008-01-01", end, cfg)
    winter = table["timestamp"].dt.month.isin((6, 7, 8))
    return table.assign(winter_break=table["school_holiday"].where(winter, 0.0))


def one(
    args: tuple[str, str, str, int, tuple[str, ...], str],
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Per base, candidate and part (all windows, break windows): the paired statistics;
    plus the P80 loss of every model on every window."""
    code, region, cache, drop, variants, serie = args
    warnings.filterwarnings("ignore")
    from urgencias_core.data.mirror import mirror_rows
    from urgencias_core.data.series import COVID_EXCLUDE_YEARS, weekly_series
    from urgencias_core.eval.backtest import backtest
    from urgencias_core.eval.compare import compare_scores
    from urgencias_core.features.calendar import school_region
    from urgencias_core.models.exogenous import HarmonicExogenous
    from urgencias_core.models.harmonic import HarmonicRegression

    df = mirror_rows({code}, cache_dir=cache, base_url="", max_age_hours=1e9, serie=serie)
    df = df[(df["year"] >= 2022) & ~df["year"].isin(COVID_EXCLUDE_YEARS)]
    weekly = weekly_series(df, code)
    if weekly["count"].tail(52).median() < MIN_MEDIAN_WEEKLY:
        return pd.DataFrame(), pd.DataFrame()
    if drop:
        weekly = weekly.iloc[:-drop]
    tables = {"Aprox": _table(None, False), "Oficial": _table(school_region(region), True)}

    def exo(table: pd.DataFrame, cols: tuple[str, ...]):
        return lambda: HarmonicExogenous(table, cols, known_future=True)

    models = {"Armónico": HarmonicRegression, "Feriados": exo(tables["Oficial"], ("holidays",))}
    candidates = [f"{v}{s}" for v in variants for s in tables]
    for variant in variants:
        for suffix, table in tables.items():
            models[f"{variant}{suffix}"] = exo(table, VARIANTS[variant])
    scores = backtest(weekly, models, HORIZON, WINDOWS, STEP).scores()
    if scores.empty:
        return pd.DataFrame(), pd.DataFrame()
    rows = []
    for base in BASES:
        others = [c for c in ("Feriados", *candidates) if c != base]
        for cand, cmp in compare_scores(scores, base, others, HORIZON).items():
            w = cmp.windows
            targets = [pd.to_datetime(w["origin"]) + pd.Timedelta(weeks=k) for k in range(1, 5)]
            in_break = pd.concat([t.dt.month.isin(BREAK_MONTHS) for t in targets], axis=1)
            for part, sub in (("todas", w), ("receso", w[in_break.any(axis=1)])):
                stats = cmp._stats(sub)
                verdict = "sin diferencia"
                if stats["p"] < cmp.alpha:
                    verdict = "mejora" if stats["gana"] > stats["pierde"] else "empeora"
                rows.append(
                    {"code": code, "region": region, "base": base, "candidate": cand}
                    | {"part": part, "verdict": verdict}
                    | stats
                )
    keep = scores[["origin", "model", "qloss_80", "covered", "n"]].assign(code=code)
    return pd.DataFrame(rows), keep


def busiest(espejo: str, top: int) -> list[str]:
    daily = pd.read_parquet(Path(espejo) / "diario.parquet")
    last = daily[daily["date"] >= daily["date"].max() - pd.Timedelta(days=364)]
    fac = pd.read_csv(Path(espejo) / "establecimientos.csv", dtype=str)
    hospitals = set(fac.loc[fac["tipo"] == "Hospital", "codigo"])
    last = last[last["facility_code"].astype(str).isin(hospitals)]
    return last.groupby("facility_code", observed=True)["count"].sum().nlargest(top).index.tolist()


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--espejo", required=True, help="carpeta con diario.parquet")
    ap.add_argument("--out", type=Path, default=Path("resultados_calendario"))
    ap.add_argument("--top", type=int, default=40, help="hospitales con más atenciones")
    ap.add_argument("--codigos", type=Path, help="archivo con los códigos a usar, en vez de --top")
    ap.add_argument("--workers", type=int, default=2)
    ap.add_argument("--quitar", type=int, default=0, help="semanas finales que se descartan")
    ap.add_argument("--variantes", nargs="+", choices=list(VARIANTS), default=list(VARIANTS))
    ap.add_argument("--serie", default="total", help="serie de la copia semanal")
    args = ap.parse_args()

    codes = args.codigos.read_text().split() if args.codigos else busiest(args.espejo, args.top)
    fac = pd.read_csv(Path(args.espejo) / "establecimientos.csv", dtype=str).fillna("")
    region = fac.set_index("codigo")["region"].to_dict()
    args.out.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as cache:
        # mirror_rows reads <cache>/espejo/; point it at the local copy, no download
        (Path(cache) / "espejo").symlink_to(Path(args.espejo).resolve())
        with ProcessPoolExecutor(args.workers) as pool:
            variants = tuple(args.variantes)
            jobs = [(c, region.get(c, ""), cache, args.quitar, variants, args.serie) for c in codes]
            parts = list(pool.map(one, jobs))
    res = pd.concat([p[0] for p in parts], ignore_index=True)
    res.to_csv(args.out / "comparaciones.csv", index=False)
    pd.concat([p[1] for p in parts]).to_csv(args.out / "puntajes_por_ventana.csv", index=False)

    n = res["code"].nunique()
    scores = pd.concat([p[1] for p in parts])
    lines = [
        f"{n} hospitales, serie {args.serie}, ventanas de {HORIZON} semanas, hasta {WINDOWS} "
        f"por hospital; "
        f"orígenes del {scores['origin'].min():%Y-%m-%d} al {scores['origin'].max():%Y-%m-%d}"
    ]
    lines.append(
        "hospitales por región: "
        + res.drop_duplicates("code")["region"].value_counts().to_string().replace("\n", "; ")
    )
    for part in ("todas", "receso"):
        for base in BASES:
            lines.append(f"\nfrente a {base}, ventanas: {part}")
            sub = res[(res["part"] == part) & (res["base"] == base)]
            for cand, g in sub.groupby("candidate", sort=False):
                won, lost = g["gana"].sum(), g["pierde"].sum()
                v = g["verdict"].value_counts()
                lines.append(
                    f"  {cand:18s} cambio mediano {100 * g['cambio_mediano'].median():+5.1f} %, "
                    f"ventanas ganadas {won / max(won + lost, 1):4.0%}, "
                    f"mejora {v.get('mejora', 0)} / empeora {v.get('empeora', 0)} / "
                    f"sin diferencia {v.get('sin diferencia', 0)}"
                )
    total = scores.groupby("model", sort=False)[["qloss_80", "covered", "n"]].sum()
    lines.append("\npérdida P80 total frente a Armónico y semanas bajo el P80")
    for model, r in total.iterrows():
        change = r["qloss_80"] / total.loc["Armónico", "qloss_80"] - 1
        lines.append(f"  {model:18s} {100 * change:+5.1f} %, {r['covered'] / r['n']:.1%}")
    text = "\n".join(lines)
    (args.out / "resumen.txt").write_text(text + "\n", encoding="utf-8")
    print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
