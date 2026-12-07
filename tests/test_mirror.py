"""Mirror build/read round trip on synthetic DEIS-format ZIPs (no network)."""

from __future__ import annotations

import zipfile
from pathlib import Path

import pandas as pd
import pytest

from urgencias_core.data import mirror as mirror_mod
from urgencias_core.data.deis import YearFetchResult
from urgencias_core.data.fixtures import deis_snapshot_path
from urgencias_core.data.series import load_deis, weekly_series
from urgencias_core.forecast import run_forecast

NAMES = {"24-105": "Hospital de Puerto Montt", "24-115": "Hospital de Frutillar"}


def _raw_zip(path: Path, year: int, snap: pd.DataFrame) -> None:
    """Write a DEIS-like yearly ZIP (raw column names, ; separated, latin-1)."""
    sub = snap[snap["year"] == year]
    raw = pd.DataFrame(
        {
            # Old and new code spellings mixed, like real DEIS files over the years.
            "IdEstablecimiento": sub["facility_code"].map(
                lambda c: ("1" + c.replace("-", "")) if year % 2 else c
            ),
            "NEstablecimiento": sub["facility_code"].map(NAMES),
            "IdCausa": sub["cause_id"],
            "GlosaCausa": sub["cause_group"],
            "Total": sub["count"],
            # Age groups: a fixed split of the total (the snapshot has no ages).
            "Menores_1": sub["count"] // 20,
            "De_1_a_4": sub["count"] // 10,
            "De_5_a_14": sub["count"] // 10,
            "De_15_a_64": sub["count"]
            - sub["count"] // 20
            - 2 * (sub["count"] // 10)
            - sub["count"] // 5,
            "De_65_y_mas": sub["count"] // 5,
            "fecha": pd.to_datetime(sub["date"]).dt.strftime("%d/%m/%Y"),
            "GLOSATIPOESTABLECIMIENTO": "Hospital",
            "NombreRegion": "De Los Lagos",
            "NombreComuna": sub["facility_code"].map(
                {"24-105": "Puerto Montt", "24-115": "Frutillar"}
            ),
            "NombreDependencia": "Servicio de Salud Reloncaví",
        }
    )
    with zipfile.ZipFile(path, "w") as zf:
        zf.writestr(
            f"AtencionesUrgencia{year}.csv", raw.to_csv(sep=";", index=False).encode("latin-1")
        )


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("mirror")
    snap = pd.read_parquet(deis_snapshot_path())
    zips = {}
    for year in sorted(snap["year"].unique()):
        p = tmp / f"AtencionesUrgencia{year}.zip"
        _raw_zip(p, int(year), snap)
        zips[int(year)] = p

    def fake_download(year, cache_dir=None, client=None, **kw):
        if year in zips:
            return YearFetchResult(year=year, path=zips[year], status="cached")
        return YearFetchResult(year=year, path=None, status="not_available")

    mp = pytest.MonkeyPatch()
    mp.setattr(mirror_mod, "download_year", fake_download)
    out = tmp / "salida"
    meta = mirror_mod.build_mirror(out, start_year=2021, end_year=2026)
    mp.undo()
    # Pre-seed a cache as if the files had been downloaded from the repo.
    cache = tmp / "cache"
    (cache / "espejo").mkdir(parents=True)
    for f in ("diario.parquet", "diario_series.parquet", "establecimientos.csv", "meta.json"):
        (cache / "espejo" / f).write_bytes((out / f).read_bytes())
    return {"out": out, "meta": meta, "cache": cache, "snap": snap}


def test_canonical_code() -> None:
    assert mirror_mod.canonical_code(" 124105 ") == "24-105"
    assert mirror_mod.canonical_code("24-105") == "24-105"


def test_mirror_files_and_metadata(built) -> None:
    fac = pd.read_csv(built["out"] / "establecimientos.csv", dtype=str)
    assert sorted(fac["codigo"]) == ["24-105", "24-115"]  # both spellings merged
    row = fac.set_index("codigo").loc["24-115"]
    assert row["nombre"] == "Hospital de Frutillar"
    assert row["tipo"] == "Hospital" and row["comuna"] == "Frutillar"
    assert built["meta"]["establecimientos"] == 2
    daily = pd.read_parquet(built["out"] / "diario.parquet")
    assert set(daily.columns) == {"facility_code", "date", "count"}
    assert not daily.duplicated(["facility_code", "date"]).any()


def test_mirror_matches_direct_totals(built) -> None:
    snap = built["snap"]
    direct = weekly_series(snap.assign(date=pd.to_datetime(snap["date"])), "24-105")
    rows = mirror_mod.mirror_rows({"124105"}, cache_dir=built["cache"])
    via_mirror = weekly_series(rows, "24-105")
    pd.testing.assert_frame_equal(
        direct.reset_index(drop=True), via_mirror.reset_index(drop=True), check_dtype=False
    )


def test_load_deis_from_repo_source(built) -> None:
    df = load_deis(["24-115"], cache_dir=built["cache"], source="repo")
    assert "copia semanal" in df.attrs["source"]
    assert not df["year"].isin([2020, 2021]).any()
    res = run_forecast(weekly_series(df, "24-115"), 4, origins=1)
    assert len(res.forecast) == 4


def test_unreachable_mirror_without_cache_errors(tmp_path, monkeypatch) -> None:
    import httpx

    from urgencias_core.data.series import NoDataError

    def boom(*a, **k):
        raise httpx.ConnectError("offline")

    monkeypatch.setattr(mirror_mod.httpx, "get", boom)
    with pytest.raises(NoDataError, match="--fuente deis"):
        load_deis(["24-105"], cache_dir=tmp_path, source="repo")
    df = load_deis(["24-105"], cache_dir=tmp_path, source="repo", fallback_to_snapshot=True)
    assert "snapshot" in df.attrs["source"]


def test_buscar_uses_mirror(built, capsys) -> None:
    from urgencias_core import cli

    assert cli.main(["buscar", "frutillar", "--cache", str(built["cache"])]) == 0
    out = capsys.readouterr().out
    assert "24-115" in out and "Hospital" in out and "Frutillar" in out


def test_series_by_cause_and_age(built) -> None:
    snap = built["snap"].assign(date=lambda d: pd.to_datetime(d["date"]))
    wide = pd.read_parquet(built["out"] / "diario_series.parquet")
    daily = pd.read_parquet(built["out"] / "diario.parquet")
    assert list(wide.columns) == ["facility_code", "date", *mirror_mod.MIRROR_SERIES]
    assert built["meta"]["series"] == list(mirror_mod.MIRROR_SERIES)
    assert len(wide) == len(daily)  # same rows as the totals
    assert not wide.duplicated(["facility_code", "date"]).any()

    one = snap[snap["facility_code"] == "24-105"]
    # by cause id, whatever the label says (it changed in 2025)
    resp = one[one["cause_id"].astype(str) == "2"].groupby("date")["count"].sum()
    total = one[one["cause_id"].astype(str) == "1"].groupby("date")["count"].sum()
    got = wide[wide["facility_code"] == "24-105"].set_index("date")
    assert (got["respiratorias"].reindex(resp.index) == resp).all()
    assert (got["pediatricas"].reindex(total.index) == total // 20 + 2 * (total // 10)).all()
    assert (got["mayores"].reindex(total.index) == total // 5).all()
    assert (got["respiratorias_pediatricas"] <= got["respiratorias"]).all()
    assert got["respiratorias"].sum() > 0 and got["transito"].sum() > 0

    rows = mirror_mod.mirror_rows({"24-105"}, cache_dir=built["cache"], serie="respiratorias")
    weekly = weekly_series(rows, "24-105")
    assert weekly["count"].sum() <= weekly_series(snap, "24-105")["count"].sum()
    assert int(rows["count"].sum()) == int(resp.sum())
    with pytest.raises(ValueError, match="serie desconocida"):
        mirror_mod.mirror_rows({"24-105"}, cache_dir=built["cache"], serie="dental")


def test_load_deis_with_a_series(built, tmp_path) -> None:
    from urgencias_core.data.series import NoDataError

    df = load_deis(["24-105"], cache_dir=built["cache"], source="repo", serie="pediatricas")
    assert df.attrs["serie"] == "pediatricas"
    total = load_deis(["24-105"], cache_dir=built["cache"], source="repo")
    assert total.attrs["serie"] == "total"
    assert 0 < df["count"].sum() < total["count"].sum()
    res = run_forecast(weekly_series(df, "24-105"), 4, origins=1)
    assert len(res.forecast) == 4
    with pytest.raises(NoDataError, match="solo está en la copia semanal"):
        load_deis(["24-105"], offline=True, serie="pediatricas")
    with pytest.raises(NoDataError, match="solo está en la copia semanal"):
        load_deis(["24-105"], cache_dir=tmp_path, source="deis", serie="pediatricas")
    with pytest.raises(ValueError, match="serie desconocida"):
        load_deis(["24-105"], cache_dir=built["cache"], serie="dental")


def test_series_option_in_the_command(built, tmp_path, capsys) -> None:
    from urgencias_core import cli

    args = ["24-105", "--serie", "respiratorias", "--cache", str(built["cache"])]
    assert cli.main(["analizar", *args, "-o", str(tmp_path)]) == 0
    out = capsys.readouterr().out
    assert "Hospital de Puerto Montt (respiratorias)" in out
    assert "solo causas del sistema respiratorio" in out
    assert "atenciones totales por semana" not in out
    assert (tmp_path / "24-105_hospital-de-puerto-montt-respiratorias").is_dir()
    assert cli.main(["analizar", "24-105", "--serie", "respiratorias", "--offline"]) == 1
    assert "solo está en la copia semanal" in capsys.readouterr().err


def test_build_refuses_to_lose_a_year(built, tmp_path, monkeypatch) -> None:
    """A year that fails to download (not a 404 for the newest one) must stop the build:
    the workflow would otherwise publish a copy that ends years earlier."""
    zips = sorted(built["out"].parent.glob("AtencionesUrgencia*.zip"))
    by_year = {int(p.stem[-4:]): p for p in zips}
    last = max(by_year)

    def download(broken: int, status: str):
        def fake(year, cache_dir=None, client=None, **kw):
            if year == broken or year not in by_year:
                st = status if year == broken else "not_available"
                return YearFetchResult(year=year, path=None, status=st, detail="certificado")
            return YearFetchResult(year=year, path=by_year[year], status="cached")

        return fake

    monkeypatch.setattr(mirror_mod, "download_year", download(last, "error"))
    with pytest.raises(mirror_mod.IncompleteMirror, match=f"{last}: error certificado"):
        mirror_mod.build_mirror(tmp_path / "a", start_year=2021, end_year=last)
    assert not (tmp_path / "a" / "diario.parquet").exists()

    # a 404 in the middle also loses data; only the newest year may be unpublished
    monkeypatch.setattr(mirror_mod, "download_year", download(last - 1, "not_available"))
    with pytest.raises(mirror_mod.IncompleteMirror):
        mirror_mod.build_mirror(tmp_path / "b", start_year=2021, end_year=last)
    monkeypatch.setattr(mirror_mod, "download_year", download(last, "not_available"))
    meta = mirror_mod.build_mirror(tmp_path / "c", start_year=2021, end_year=last)
    assert meta["anios_deis"][-1] == last - 1
