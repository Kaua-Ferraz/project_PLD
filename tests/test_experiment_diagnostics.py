"""Contagens de diagnósticos sobre recortes conhecidos, sem dados locais antigos."""

from pathlib import Path

import pandas as pd

from pld_forecast.features.diagnostics import (
    coverage_by_horizon, feature_set_coverage, fraction_coverage,
    missing_hours, missing_reasons, missing_values, ons_incompleteness,
    temporal_comparability,
)
from test_experiment_selection import example


BASELINE = (
    Path(__file__).parent / "fixtures" / "hourly_baseline_v2"
    / "features_expected.parquet"
)


def small():
    data = pd.read_parquet(BASELINE)
    days = sorted(data.target_time.dt.normalize().unique())[:2]
    result = data.loc[
        data.target_time.dt.normalize().isin(days)
        & data.target_time.dt.hour.isin([0, 1])
    ].copy()
    result = result.loc[~(
        (result.submercado == "SUL")
        & (result.target_time.dt.normalize() == days[1])
    )].reset_index(drop=True)
    return result


def test_cobertura_temporal_e_horas_ausentes():
    data = small()
    before = data.copy(deep=True)
    coverage = coverage_by_horizon(data)
    sul = coverage.loc[coverage.submercado == "SUL"]
    assert sul.observacoes.sum() == 2
    assert sul.primeiro_alvo.min() == pd.Timestamp("2024-11-26 00:00")
    assert sul.ultimo_alvo.max() == pd.Timestamp("2024-11-26 01:00")
    absent = missing_hours(data)
    assert len(absent) == 2 * 24 * 4 - len(data)
    full_day = absent.loc[
        (absent.submercado == "SUL") & (absent.data == pd.Timestamp("2024-11-27"))
    ]
    assert len(full_day) == 24
    assert set(full_day.tipo) == {"dia_inteiro_ausente"}
    comparison = temporal_comparability(data)
    sul_comparison = comparison.loc[comparison.submercado == "SUL"].iloc[0]
    assert sul_comparison.horas_presentes == 2
    assert sul_comparison.horas_comuns_aos_quatro == 2
    assert sul_comparison.horas_ausentes_vs_uniao == 2
    pd.testing.assert_frame_equal(data, before, check_exact=True)


def test_nan_alvo_entradas_e_causas_sao_separados():
    data = small()
    row = data.index[data.submercado == "SUL"][0]
    data.loc[row, "target_pld"] = float("nan")
    data.loc[row, "ear_mwmes_lag_2d"] = float("nan")
    data.loc[row, "pld_horario_desvio_24h"] = float("nan")
    data.loc[row, "pld_horario_contagem_24h"] = 1.0
    report = missing_values(data)
    sul = report.loc[report.submercado == "SUL"].set_index("coluna")
    assert sul.loc["target_pld", "papel"] == "target"
    assert sul.loc["target_pld", "ausentes"] == 1
    assert sul.loc["ear_mwmes_lag_2d", "papel"] == "feature"
    assert sul.loc["ear_mwmes_lag_2d", "percentual_ausente"] == 50
    assert report.iloc[0].percentual_ausente == 50
    reasons = missing_reasons(data)
    sul_reasons = reasons.loc[reasons.submercado == "SUL"].set_index("coluna")
    assert sul_reasons.loc["pld_horario_desvio_24h", "motivo"] == "historico_insuficiente"
    assert sul_reasons.loc["ear_mwmes_lag_2d", "motivo"] == "desconhecido"
    assert sul_reasons.loc["target_pld", "motivo"] == "desconhecido"


def test_f1_f2_e_contribuicao_ons():
    data = small()
    row = data.index[data.submercado == "SUL"][0]
    data.loc[row, "ear_mwmes_lag_2d"] = float("nan")
    data.loc[row, "ena_bruta_mwmed_lag_2d"] = float("nan")
    coverage = feature_set_coverage(data)
    sul = coverage.loc[coverage.submercado == "SUL"].set_index("conjunto")
    assert sul.loc["F1", "features"] == 12
    assert sul.loc["F2", "features"] == 25
    assert sul.loc["F1", "percentual_completo"] == 100
    assert sul.loc["F2", "percentual_completo"] == 50
    ons = ons_incompleteness(data)
    sul_ons = ons.loc[ons.submercado == "SUL"].set_index("coluna")
    assert sul_ons.loc["ear_mwmes_lag_2d", "ausencias_ons_em_f2_incompleto"] == 1
    assert sul_ons.loc["ena_bruta_mwmed_lag_2d", "percentual_das_linhas_incompletas"] == 100
    assert sul_ons.ausencias_ons_em_f2_incompleto.sum() == 2  # mesma linha, duas medidas


def test_fracoes_iguais_nas_estrategias():
    report = fraction_coverage(example(), "2026-01-01")
    sul = report.loc[report.submercado_destino == "SUL"].sort_values("fracao")
    assert sul.dias_destino.tolist() == [1, 2, 4, 7]
    assert sul.observacoes_destino.tolist() == [24, 48, 96, 168]
    assert sul.destino_igual_nas_estrategias.all()
    assert (sul.ultimo_dia_destino == pd.Timestamp("2024-12-31")).all()
    assert (sul.observacoes_validacao == 24).all()
    assert (sul.observacoes_teste == 24).all()
