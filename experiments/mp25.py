"""Does fine particulate matter (MP2.5) help forecast emergency visits? (issue #49)

Daily MP2.5 comes from SINCA, the air quality network of the Ministerio del Medio Ambiente
(https://sinca.mma.gob.cl), one station per city. Each day is the validated value, or the
preliminary or not validated one while the validation is pending (the last months). It is
averaged over DEIS weeks, in logarithms, and added to the Armónico, whose annual cycle
already explains the winter: the coefficient only sees how much a week departs from what
is usual for that time of year.

Same backtest and candidates as ``temperatura.py``: MP2.5 as the model could have had it,
with a lag of one or two weeks (``MP25``, ``MP25Rezago2``), and the MP2.5 of the forecast
weeks themselves (``MP25Oráculo``), which nobody has in advance. SINCA publishes the
stations' readings the next day, not validated; the series downloaded today holds the
validated values, which may differ from what was published at the time.

    uv run python experiments/mp25.py descargar --espejo CARPETA --aire AIRE/
    uv run python experiments/mp25.py comparar --espejo CARPETA --aire AIRE/ --out res/

Hospitals in a commune without a station that measures MP2.5 today are left out.
Not part of the installed package.
"""

from __future__ import annotations

import argparse
import json
import time
import urllib.request
from pathlib import Path

import numpy as np
import pandas as pd
from temperatura import SERIES, START, busiest, compare

SINCA = (
    "https://sinca.mma.gob.cl/cgi-bin/APUB-MMA/apub.tsindico2.cgi?outtype=xcl"
    "&macro=./{station}/Cal/PM25//PM25.diario.diario.ic&from={start}&to={end}"
    "&path=/usr/airviro/data/CONAMA/&lang=esp"
)
# Commune of the hospital -> SINCA station (region/key, name). The station of the commune
# when it has one measuring MP2.5 through 2026; a neighbouring one in the same city for
# Iquique, Independencia, San Miguel and San Ramón. Copiapó, Los Andes, Quillota, Quilpué,
# San Antonio, Maipú, Mulchén and Angol have none and are left out.
STATIONS = {
    "Arica": ("RXV/F01", "Arica"),
    "Alto Hospicio": ("RI/117", "Alto Hospicio"),
    "Iquique": ("RI/117", "Alto Hospicio"),
    "Antofagasta": ("RII/237", "Antofagasta"),
    "La Serena": ("RIV/425", "La Serena"),
    "Viña del Mar": ("RV/529", "Viña del Mar"),
    "Valparaíso": ("RV/550", "Valparaíso"),
    "Santiago": ("RM/D14", "Parque O'Higgins"),
    "Independencia": ("RM/D14", "Parque O'Higgins"),
    "San Miguel": ("RM/D14", "Parque O'Higgins"),
    "Cerro Navia": ("RM/D18", "Cerro Navia"),
    "La Florida": ("RM/D12", "La Florida"),
    "Puente Alto": ("RM/D27", "Puente Alto"),
    "San Ramón": ("RM/D17", "El Bosque"),
    "Rancagua": ("RVI/609", "Rancagua I"),
    "San Fernando": ("RVI/612", "San Fernando"),
    "Curicó": ("RVII/709", "Curicó"),
    "Talca": ("RVII/703", "La Florida (Talca)"),
    "Chillán": ("RVIII/873", "Purén"),
    "San Carlos": ("RVIII/884", "San Carlos"),
    "Los Ángeles": ("RVIII/875", "21 de Mayo"),
    "Concepción": ("RVIII/827", "Kingston College"),
    "Talcahuano": ("RVIII/802", "Consultorio San Vicente"),
    "Coronel": ("RVIII/878", "Coronel Norte"),
    "Temuco": ("RIX/901", "Las Encinas"),
    "Valdivia": ("RXIV/E03", "Valdivia"),
    "Osorno": ("RX/A01", "Osorno"),
    "Puerto Montt": ("RX/A07", "Mirasol"),
    "Coihaique": ("RXI/B03", "Coyhaique"),
}
CANDIDATES = {
    "MP25": (("mp25",), 1),
    "MP25Rezago2": (("mp25",), 2),
    "MP25Oráculo": (("mp25",), None),
}
MIN_DAYS = 4  # days with a reading for a week to count


def _file(aire: Path, station: str) -> Path:
    return aire / f"{station.replace('/', '_')}.csv"


def download(espejo: str, aire: Path) -> None:
    """One CSV of daily MP2.5 per station, as SINCA serves it."""
    end = json.loads((Path(espejo) / "meta.json").read_text())["ultima_fecha"]
    start, end = (pd.Timestamp(d).strftime("%y%m%d") for d in (START, end))
    aire.mkdir(parents=True, exist_ok=True)
    for station in sorted({s for s, _ in STATIONS.values()}):
        dest = _file(aire, station)
        if dest.exists():
            continue
        url = SINCA.format(station=station, start=start, end=end)
        with urllib.request.urlopen(url, timeout=120) as resp:
            dest.write_bytes(resp.read())
        print(f"{station}: {len(dest.read_text().splitlines()) - 1} días")
        time.sleep(2)


def daily_mp25(path: Path) -> pd.Series:
    """Daily MP2.5 (µg/m³): validated, else preliminary, else not validated."""
    raw = pd.read_csv(path, sep=";", dtype=str, index_col=False)
    raw.columns = [c.strip() for c in raw.columns]
    date = pd.to_datetime(raw.iloc[:, 0].str.strip(), format="%y%m%d")
    values = raw.iloc[:, 2:5].apply(
        lambda c: pd.to_numeric(c.str.strip().str.replace(",", "."), errors="coerce")
    )
    return values.bfill(axis=1).iloc[:, 0].set_axis(date).rename("mp25")


def weekly_mp25(path: Path) -> pd.DataFrame:
    """Per DEIS week (the 7 days ending on each Monday): ``mp25``, the logarithm of the
    mean of the daily values. Weeks with fewer than ``MIN_DAYS`` readings are left out and
    the model fills them with the usual value of the week."""
    agg = daily_mp25(path).resample("W-MON").agg(["mean", "count"])
    agg = agg[agg["count"] >= MIN_DAYS]
    table = pd.DataFrame({"timestamp": agg.index, "mp25": np.log(agg["mean"].clip(lower=1.0))})
    return table.reset_index(drop=True)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("paso", choices=["descargar", "comparar"])
    ap.add_argument("--espejo", required=True, help="carpeta con la copia semanal")
    ap.add_argument("--aire", type=Path, required=True, help="carpeta de los CSV por estación")
    ap.add_argument("--out", type=Path, default=Path("resultados_mp25"))
    ap.add_argument("--top", type=int, default=40, help="hospitales con más atenciones")
    ap.add_argument("--series", nargs="+", default=list(SERIES), help="series a comparar")
    ap.add_argument(
        "--ranking", help="copia con la que elegir los hospitales (por defecto, --espejo)"
    )
    ap.add_argument("--workers", type=int, default=2)
    args = ap.parse_args()
    if args.paso == "descargar":
        download(args.espejo, args.aire)
        return 0
    fac = pd.read_csv(Path(args.espejo) / "establecimientos.csv", dtype=str).fillna("")
    comuna = fac.set_index("codigo")["comuna"].to_dict()
    files = {}
    for code in busiest(args.ranking or args.espejo, args.top):
        if comuna.get(code) in STATIONS:
            station, name = STATIONS[comuna[code]]
            files[code] = (name, _file(args.aire, station))
    series = tuple(args.series)
    print(compare(args.espejo, files, args.out, series, args.workers, weekly_mp25, CANDIDATES))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
