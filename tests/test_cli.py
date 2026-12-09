"""The urg-forecast command: help, demo output and error paths."""

from __future__ import annotations

import zipfile
from datetime import date

import pandas as pd
import pytest

from urgencias_core import cli
from urgencias_core.data.deis import facilities_in_file, facility_code_variants
from urgencias_core.data.series import load_deis, weekly_series
from urgencias_core.forecast import run_forecast
from urgencias_core.report import summary_text


def test_help_lists_subcommands(capsys) -> None:
    with pytest.raises(SystemExit):
        cli.main(["--help"])
    out = capsys.readouterr().out
    for word in (
        "demo",
        "buscar",
        "pronosticar",
        "modelos",
        "comparar",
        "analizar",
        "flujo típico",
        "aproximación inicial",
    ):
        assert word in out


@pytest.mark.parametrize(
    "command", ["demo", "buscar", "pronosticar", "modelos", "comparar", "analizar"]
)
def test_each_subcommand_help_has_examples(command, capsys) -> None:
    with pytest.raises(SystemExit):
        cli.main([command, "--help"])
    out = capsys.readouterr().out
    assert "ejemplos:" in out
    assert f"urg-forecast {command}" in out


def test_version_flag(capsys) -> None:
    with pytest.raises(SystemExit) as exc:
        cli.main(["--version"])
    assert exc.value.code == 0
    assert capsys.readouterr().out.startswith("urg-forecast ")


def _capture_load_deis(monkeypatch) -> dict:
    from urgencias_core.data import series as pipeline

    seen: dict = {}

    def fake_load_deis(codes, **kwargs):
        seen.update(kwargs)
        raise pipeline.NoDataError("stop")

    monkeypatch.setattr(pipeline, "load_deis", fake_load_deis)
    return seen


def test_cache_option_reaches_load_deis(tmp_path, monkeypatch) -> None:
    seen = _capture_load_deis(monkeypatch)
    assert cli.main(["pronosticar", "24-105", "--cache", str(tmp_path / "c")]) == 1
    assert seen["cache_dir"] == tmp_path / "c"


def test_cache_defaults_to_env_var(tmp_path, monkeypatch) -> None:
    seen = _capture_load_deis(monkeypatch)
    monkeypatch.setenv(cli.CACHE_ENV, str(tmp_path / "env"))
    assert cli.main(["pronosticar", "24-105"]) == 1
    assert seen["cache_dir"] == tmp_path / "env"


def test_no_command_prints_help(capsys) -> None:
    assert cli.main([]) == 0
    assert "pronosticar" in capsys.readouterr().out


def test_invalid_horizon_is_rejected(capsys) -> None:
    with pytest.raises(SystemExit):
        cli.main(["pronosticar", "24-105", "--horizonte", "seis"])
    assert "horizonte inválido" in capsys.readouterr().err


def test_demo_prints_ascii_tables_and_writes_files(tmp_path, capsys) -> None:
    assert cli.main(["demo", "--offline", "-H", "4", "-o", str(tmp_path)]) == 0
    out = capsys.readouterr().out
    assert "Hospital de Puerto Montt (24-105)" in out
    assert "Hospital de Frutillar (24-115)" in out
    assert "+---" in out and "| Modelo" in out
    assert "Horizonte  4 semanas" in out
    for folder in ("24-105_hospital-de-puerto-montt", "24-115_hospital-de-frutillar"):
        d = tmp_path / folder
        for name in ("resumen.txt", "pronostico.csv", "backtest.csv", "pronostico.png"):
            assert (d / name).exists(), name
        header = (d / "pronostico.csv").read_text().splitlines()[0]
        assert header == "timestamp,q50,q80,q90,q95"
        assert len((d / "pronostico.csv").read_text().splitlines()) == 5


def test_pronosticar_offline_unknown_code_fails_cleanly(tmp_path, capsys) -> None:
    assert cli.main(["pronosticar", "09-999", "--offline", "-o", str(tmp_path)]) == 1
    assert "snapshot offline" in capsys.readouterr().err


def test_summary_flags_stale_data() -> None:
    df = load_deis(["24-115"], offline=True)
    result = run_forecast(weekly_series(df, "24-115"), 4, code="24-115", name="F")
    assert "Atención" in summary_text(result, today=date(2030, 1, 1))
    last = result.history["timestamp"].iloc[-1].date()
    assert "Atención" not in summary_text(result, today=last)


def test_facility_code_variants_both_formats() -> None:
    assert facility_code_variants("24-105") >= {"24-105", "124105"}
    assert facility_code_variants("124115") >= {"124115", "24-115"}
    assert facility_code_variants("ABC") == {"ABC"}


def test_facilities_in_file_lists_unique_pairs(tmp_path) -> None:
    csv = (
        "IdEstablecimiento;NEstablecimiento;fecha;GlosaCausa;Total\n"
        "24-105;Hospital de Puerto Montt;01/01/2024;X;10\n"
        "24-105;Hospital de Puerto Montt;02/01/2024;X;12\n"
        "24-115;Hospital de Frutillar;01/01/2024;X;3\n"
    )
    path = tmp_path / "AtencionesUrgencia2024.zip"
    with zipfile.ZipFile(path, "w") as zf:
        zf.writestr("AtencionesUrgencia2024.csv", csv.encode("latin-1"))
    assert sorted(facilities_in_file(path, 2024)["facility_code"]) == ["24-105", "24-115"]


def test_single_model_option(tmp_path, capsys) -> None:
    code = cli.main(["demo", "--offline", "-H", "4", "-m", "MSTL", "-o", str(tmp_path)])
    assert code == 0
    out = capsys.readouterr().out
    assert "MSTL *" in out and "AutoARIMA" not in out


def test_criterio_option_changes_the_choice_and_says_so(tmp_path, capsys) -> None:
    argv = ["demo", "--offline", "-H", "4", "-m", "SeasonalNaive", "-m", "Armonico"]
    assert cli.main([*argv, "--criterio", "p95", "-o", str(tmp_path)]) == 0
    out = capsys.readouterr().out
    assert "el de menor pérdida P95" in out and "Pérdida P95" in out


def test_criterio_wis_writes_lower_quantiles(tmp_path, capsys) -> None:
    argv = ["demo", "--offline", "-H", "4", "-m", "SeasonalNaive", "-m", "Armonico"]
    assert cli.main([*argv, "--criterio", "wis", "-o", str(tmp_path)]) == 0
    assert "el de menor WIS" in capsys.readouterr().out
    csv = next(tmp_path.glob("24-105_*/pronostico.csv")).read_text().splitlines()[0]
    assert csv.startswith("timestamp,q5,q10,q20,q50")


def test_default_forecasts_with_ensamble_uncalibrated(tmp_path, capsys) -> None:
    argv = ["demo", "--offline", "-H", "4", "-o", str(tmp_path)]
    assert cli.main(argv) == 0
    out = capsys.readouterr().out
    assert "(* pronostica; los demás, de referencia)" in out and "Ensamble *" in out
    assert "Pronóstico con Ensamble" in out and "ensanchados" not in out
    assert cli.main([*argv, "-m", "SeasonalNaive", "--calibrar"]) == 0
    assert "ensanchados" in capsys.readouterr().out
    assert cli.main([*argv, "-m", "SeasonalNaive", "--calibrar", "--sin-calibrar"]) == 0
    assert "ensanchados" not in capsys.readouterr().out


def test_ventanas_and_paso_set_the_backtest(tmp_path, capsys) -> None:
    argv = ["demo", "--offline", "-H", "4", "-m", "SeasonalNaive", "-o", str(tmp_path)]
    assert cli.main([*argv, "--ventanas", "5", "--paso", "2"]) == 0
    assert "5 ventanas de 4 semanas" in capsys.readouterr().out
    assert cli.main([*argv, "--ventanas", "999"]) == 0
    assert "ventanas, no 999" in capsys.readouterr().err


@pytest.mark.parametrize("value", ["0", "-2", "tres"])
def test_ventanas_rejects_non_positive(value, capsys) -> None:
    with pytest.raises(SystemExit):
        cli.main(["demo", "--offline", "--ventanas", value])
    assert "--ventanas" in capsys.readouterr().err


def test_criterio_rejects_unknown_values(capsys) -> None:
    with pytest.raises(SystemExit):
        cli.main(["demo", "--offline", "--criterio", "p70"])
    assert "p70" in capsys.readouterr().err


def test_unknown_model_fails_cleanly(tmp_path, capsys) -> None:
    assert cli.main(["demo", "--offline", "-m", "nada", "-o", str(tmp_path)]) == 2
    assert "modelo desconocido" in capsys.readouterr().err


def test_modelos_lists_defaults_and_extras(capsys) -> None:
    assert cli.main(["modelos"]) == 0
    out = capsys.readouterr().out
    for name in ("AutoARIMA", "MSTL", "TBATS", "Ensamble", "ArmónicoFeriados"):
        assert name in out


def test_fuente_option_reaches_load_deis(monkeypatch) -> None:
    seen = _capture_load_deis(monkeypatch)
    assert cli.main(["pronosticar", "24-105"]) == 1
    assert seen["source"] == "repo"
    assert cli.main(["pronosticar", "24-105", "--fuente", "deis"]) == 1
    assert seen["source"] == "deis"


def test_comparar_reports_windows_and_writes_csv(tmp_path, monkeypatch, capsys) -> None:
    import urgencias_core.data.series as pipeline

    snapshot = load_deis(["24-105"], offline=True)
    monkeypatch.setattr(pipeline, "load_deis", lambda *a, **k: snapshot)
    argv = ["comparar", "24-105", "-m", "armonicoferiados", "--ventanas", "3", "-o", str(tmp_path)]
    assert cli.main(argv) == 0
    out = capsys.readouterr().out
    assert "ArmónicoFeriados frente a Armónico, 3 ventanas" in out
    assert "cambio mediano de la pérdida P80" in out
    assert cli.main([*argv, "--criterio", "media"]) == 0
    assert "cambio mediano de la pérdida media P50–P95" in capsys.readouterr().out
    assert "invierno" in out
    assert (tmp_path / "24-105" / "comparacion.csv").exists()


def test_comparar_with_several_codes_adds_the_joint_summary(tmp_path, monkeypatch, capsys) -> None:
    import urgencias_core.data.series as pipeline

    snapshot = load_deis(["24-105", "24-115"], offline=True)
    monkeypatch.setattr(pipeline, "load_deis", lambda *a, **k: snapshot)
    argv = ["comparar", "24-105", "24-115", "-m", "armonicoferiados", "--ventanas", "3"]
    assert cli.main([*argv, "-o", str(tmp_path)]) == 0
    out = capsys.readouterr().out
    assert out.count("ArmónicoFeriados frente a Armónico, 3 ventanas") == 2
    assert "Los 2 establecimientos juntos" in out
    assert "ArmónicoFeriados frente a Armónico en 2 establecimientos" in out
    for code in ("24-105", "24-115"):
        assert (tmp_path / code / "comparacion.csv").exists()
    joint = pd.read_csv(tmp_path / "comparacion_conjunta.csv", dtype={"codigo": str})
    assert list(joint["codigo"]) == ["24-105", "24-115"]
    assert {"nombre", "ventanas", "cambio", "veredicto"} <= set(joint.columns)


def test_comparar_rejects_same_model(capsys) -> None:
    assert cli.main(["comparar", "24-105", "-m", "armonico"]) == 2


def test_analizar_offline_prints_and_writes(tmp_path, capsys) -> None:
    assert cli.main(["analizar", "24-105", "--offline", "-o", str(tmp_path)]) == 0
    out = capsys.readouterr().out
    assert "Año típico" in out and "Día de la semana" in out
    folder = next(tmp_path.iterdir())
    assert (folder / "analisis.png").exists() and (folder / "analisis_anual.csv").exists()


def test_analizar_unknown_code_offline_fails_cleanly(tmp_path, capsys) -> None:
    assert cli.main(["analizar", "99-999", "--offline", "-o", str(tmp_path)]) == 1


def test_calendar_model_uses_the_region_of_the_establishment(tmp_path, monkeypatch) -> None:
    from urgencias_core.data import mirror
    from urgencias_core.regressors import calendar

    # the demo hospitals are in Los Lagos; offline, any other establishment has no region
    assert cli._school_region("24-105", tmp_path, offline=True) == "los_lagos"
    assert cli._school_region("124105", tmp_path, offline=True) == "los_lagos"
    assert cli._school_region("11-195", tmp_path, offline=True) is None

    listing = mirror.pd.DataFrame(
        {"codigo": ["11-195", "09-100"], "region": ["De Aisén del Gral. C. Ibáñez del Campo", ""]}
    )
    monkeypatch.setattr(mirror, "mirror_facilities", lambda **kwargs: listing)
    assert cli._school_region("11-195", tmp_path) == "aysen"
    assert cli._school_region("09-100", tmp_path) is None  # no region in the list
    assert cli._school_region("99-999", tmp_path) is None  # not in the list

    models = cli._regional_models(["ArmonicoCalendario"], "11-195", tmp_path)
    table = models["ArmónicoCalendario"]().regressors
    mirror.pd.testing.assert_frame_equal(table, calendar(region="aysen").table())
    assert list(cli._regional_models(["MSTL"], "11-195", tmp_path)) == ["MSTL"]
