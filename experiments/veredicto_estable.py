"""Would another test give a steadier verdict per establishment than the sign test?

``compare_models`` labels an establishment "mejora" or "empeora" with a sign test over its
36 backtest windows. ``docs/regresores.md`` shows that the label depends on where the
windows fall: the four possible positions of 4-week windows taken 4 weeks apart give
different sets of establishments with "mejora". This script reads the four runs of
``calendario_escolar.py`` (``--quitar 0`` to ``3``) and applies to the same windows:

- ``signos``: the sign test (what the package does);
- ``wilcoxon``: Wilcoxon's signed-rank test on the loss differences, which also uses
  their size;
- ``wilcoxon log`` and ``t log``: the same test and a t-test on ``log(candidate / base)``;
- ``las 4 posiciones``: twice the median of the four p-values of a test, one per position.
  It holds whatever the dependence between positions (they share three weeks of every
  four), so it is one verdict that does not depend on the position, at four times the
  cost of the backtest.

For each pair of models it prints, per test, the establishments with "mejora" / "empeora"
in each position and how many keep the same verdict in the four. Needs scipy (installed
with statsforecast). Not part of the installed package.

    uv run python experiments/veredicto_estable.py CARPETA0 CARPETA1 CARPETA2 CARPETA3

Each ``CARPETA`` is the ``--out`` of one run and holds ``puntajes_por_ventana.csv``.
"""

from __future__ import annotations

import argparse
from math import comb
from pathlib import Path

import numpy as np
import pandas as pd

ALPHA = 0.05
PAIRS = (  # (base, candidate), as calendario_escolar.py names the models
    ("Armónico", "CalendarioOficial"),
    ("Armónico", "Feriados"),
    ("Feriados", "CalendarioOficial"),
    ("Feriados", "CalendarioAprox"),
)


def sign_p(d: np.ndarray) -> float:
    wins, losses = int((d < 0).sum()), int((d > 0).sum())
    n, k = wins + losses, min(wins, losses)
    return min(1.0, 2 * sum(comb(n, i) for i in range(k + 1)) / 2**n) if n else 1.0


def wilcoxon_p(d: np.ndarray) -> float:
    from scipy.stats import wilcoxon

    d = d[d != 0]
    return float(wilcoxon(d).pvalue) if len(d) >= 6 else 1.0


def t_p(d: np.ndarray) -> float:
    from scipy.stats import ttest_1samp

    return float(ttest_1samp(d, 0).pvalue)


TESTS = {  # name -> p-value from the base and candidate losses of the windows
    "signos": lambda b, c: sign_p(c - b),
    "wilcoxon": lambda b, c: wilcoxon_p(c - b),
    "wilcoxon log": lambda b, c: wilcoxon_p(np.log(c / b)),
    "t log": lambda b, c: t_p(np.log(c / b)),
}


def verdict(p: float, better: bool) -> str:
    return "sin diferencia" if p >= ALPHA else ("mejora" if better else "empeora")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("carpetas", nargs="+", type=Path, help="una por posición de las ventanas")
    args = ap.parse_args()

    runs = []
    for folder in args.carpetas:
        s = pd.read_csv(folder / "puntajes_por_ventana.csv", dtype={"code": str})
        runs.append(s.pivot_table(index=["code", "origin"], columns="model", values="qloss_80"))
    codes = sorted(set(runs[0].index.get_level_values("code")))
    print(f"{len(codes)} establecimientos, {len(runs)} posiciones de las ventanas")
    for base, cand in PAIRS:
        print(f"\n{cand} frente a {base}: mejora/empeora por posición; mismo veredicto en todas")
        ps: dict[str, pd.DataFrame] = {}
        sign = pd.DataFrame(index=codes, columns=range(len(runs)), dtype=float)
        for name, test in TESTS.items():
            p = pd.DataFrame(index=codes, columns=range(len(runs)), dtype=float)
            for i, run in enumerate(runs):
                for code in codes:
                    w = run.loc[code][[base, cand]].dropna()
                    b, c = w[base].to_numpy(), w[cand].to_numpy()
                    p.loc[code, i] = test(b, c)
                    sign.loc[code, i] = np.median(np.log(c / b))
            ps[name] = p
            v = pd.DataFrame(
                {i: [verdict(p.loc[c, i], sign.loc[c, i] < 0) for c in codes] for i in p.columns}
            )
            per = "  ".join(
                f"{(v[i] == 'mejora').sum():2d}/{(v[i] == 'empeora').sum()}" for i in v.columns
            )
            print(f"  {name:13s} {per};  {int((v.nunique(axis=1) == 1).sum()):2d}")
        for name in ("signos", "wilcoxon"):
            combined = 2 * ps[name].median(axis=1)
            better = sign.median(axis=1) < 0
            n_better = int(((combined < ALPHA) & better).sum())
            n_worse = int(((combined < ALPHA) & ~better).sum())
            print(f"  las 4 posiciones, {name}: {n_better}/{n_worse}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
