import pytest

from pld_forecast import cli
from pld_forecast.data import integration
from pld_forecast.features import engine


def test_cli_expoe_comandos_e_encaminha_snapshot(tmp_path, monkeypatch):
    commands = {"collect", "transform", "integrate", "features"}
    for command in commands:
        assert cli.build_parser().parse_args([command]).command == command
    settings = cli.build_parser().parse_args([
        "integrate", "--issue-hour", "0", "--days-ahead", "3",
        "--first-target-day-offset", "0",
    ])
    assert (settings.issue_hour, settings.days_ahead, settings.first_target_day_offset) == (0, 3, 0)

    received = []

    def fake_ccee(**options):
        received.append(options)
        return [{"status": "downloaded"}]

    monkeypatch.setattr(cli, "update_ccee", fake_ccee)
    monkeypatch.setattr(
        cli, "update_ons", lambda **_options: pytest.fail("ONS não deveria ser consultado")
    )

    status = cli.main([
        "collect", "historical", "--portal", "ccee", "--snapshot",
        "--data-dir", str(tmp_path),
    ])
    assert status == 0
    assert received[0]["mode"] == "historical"
    assert received[0]["snapshot_dir"].is_dir()


def test_integrate_gera_alvos_e_so_atualiza_integrado_com_diagnostics(
    tmp_path, monkeypatch, capsys,
):
    interim = tmp_path / "interim"
    processed = tmp_path / "processed"
    interim.mkdir()
    processed.mkdir()
    (interim / "pld_horario.parquet").touch()
    integrated = processed / "pld_horario_integrado.parquet"
    integrated.write_text("versão anterior", encoding="utf-8")
    monkeypatch.setattr(cli, "DATA_DIRECTORY", tmp_path)
    calls = []

    def fake_targets(**options):
        calls.append(("targets", options))

    def fake_integrated():
        calls.append(("diagnostics", None))
        integrated.write_text("versão atual", encoding="utf-8")

    monkeypatch.setattr(integration, "prepare_multi_horizon_targets", fake_targets)
    monkeypatch.setattr(integration, "integrate_hourly_datasets", fake_integrated)

    arguments = [
        "integrate", "--issue-hour", "0", "--days-ahead", "3",
        "--first-target-day-offset", "0",
    ]
    assert cli.main(arguments) == 0
    assert calls == [("targets", {
        "issue_hour": 0, "days_ahead": 3, "first_target_day_offset": 0,
    })]
    assert integrated.read_text(encoding="utf-8") == "versão anterior"
    output = capsys.readouterr().out
    assert "não foi atualizado" in output
    assert "execução anterior" in output

    assert cli.main([*arguments, "--diagnostics"]) == 0
    assert calls[1:] == [
        ("diagnostics", None),
        ("targets", {
            "issue_hour": 0, "days_ahead": 3,
            "first_target_day_offset": 0,
        }),
    ]
    assert integrated.read_text(encoding="utf-8") == "versão atual"
    assert "não foi atualizado" not in capsys.readouterr().out

    (interim / "pld_horario.parquet").unlink()
    assert cli.main(arguments) == 0
    assert len(calls) == 3
    assert "não foi atualizado" in capsys.readouterr().out


def test_features_so_atualiza_relatorio_com_diagnostics(tmp_path, monkeypatch, capsys):
    processed = tmp_path / "processed"
    processed.mkdir()
    (processed / "pld_horario_alvos.parquet").touch()
    monkeypatch.setattr(cli, "DATA_DIRECTORY", tmp_path)
    calls = []
    monkeypatch.setattr(engine, "create_hourly_features", lambda **options: calls.append(options))

    assert cli.main(["features"]) == 0
    assert calls == [{"ons_lag_days": 2, "diagnostics": False}]
    assert "pode estar desatualizado" in capsys.readouterr().out

    assert cli.main(["features", "--diagnostics"]) == 0
    assert calls[-1] == {"ons_lag_days": 2, "diagnostics": True}
    assert "pode estar desatualizado" not in capsys.readouterr().out
