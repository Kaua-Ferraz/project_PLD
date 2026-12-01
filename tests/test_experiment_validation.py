"""Validação do contrato experimental sobre dados congelados e sintéticos."""

from pathlib import Path

import pandas as pd
import pytest

from pld_forecast.features.catalog import validate_experiment_dataset


BASELINE = (
    Path(__file__).parent / "fixtures" / "hourly_baseline_v2"
    / "features_expected.parquet"
)


def frozen():
    return pd.read_parquet(BASELINE)


def boundary_rows():
    """Quatro mercados em cada fronteira, com fontes faltantes permitidas."""
    example = frozen().groupby("submercado", sort=False).head(1)
    rows = []
    for issue, target, split in (
        ("2024-12-30 12:00", "2024-12-31 00:00", "treino"),
        ("2024-12-31 12:00", "2025-01-01 00:00", "validacao"),
        ("2025-12-31 12:00", "2026-01-01 00:00", "teste"),
    ):
        part = example.copy()
        part["issue_time"] = pd.Timestamp(issue)
        part["target_time"] = pd.Timestamp(target)
        part["horizon"] = 12
        part["conjunto_temporal"] = split
        part["hora_alvo"] = 0
        for column in part.columns:
            if column.startswith("pld_horario_"):
                part[column] = pd.NaT if column.endswith("_reference_time") else float("nan")
        day = pd.Timestamp(issue).normalize() - pd.Timedelta(days=2)
        part["balanco_horario_reference_time"] = day
        part["ear_reference_time"] = day
        part["ena_reference_time"] = day
        for column in part.columns:
            if column.endswith("_lag_2d") or column.endswith("_lag_2d_hora_alvo"):
                part[column] = float("nan")
        rows.append(part)
    return pd.concat(rows, ignore_index=True)


def test_baseline_v2_e_fronteiras_temporais_sao_validos():
    validate_experiment_dataset(frozen())
    validate_experiment_dataset(boundary_rows())


@pytest.mark.parametrize("column,value,error", [
    ("horizon", 11, "Horizontes"),
    ("conjunto_temporal", "treino", "Split"),
    ("ear_reference_time", pd.Timestamp("2024-12-30"), "D-2"),
    ("pld_horario_lag_48h_reference_time", pd.Timestamp("2024-12-31"), "referência incorreta"),
])
def test_rejeita_inconsistencias(column, value, error):
    data = boundary_rows()
    data.loc[4, column] = value
    if column.startswith("pld_horario_lag_48h"):
        data.loc[4, "pld_horario_lag_48h"] = 100.0
    with pytest.raises(ValueError, match=error):
        validate_experiment_dataset(data)


def test_rejeita_chave_duplicada_e_mercado_ausente():
    data = boundary_rows()
    with pytest.raises(ValueError, match="Chaves duplicadas"):
        validate_experiment_dataset(pd.concat([data, data.iloc[[0]]]))
    with pytest.raises(ValueError, match="quatro submercados"):
        validate_experiment_dataset(data.loc[data["submercado"] != "SUL"])


def test_rejeita_horizonte_inconsistente_mesmo_dentro_do_intervalo():
    data = boundary_rows()
    data.loc[0, "horizon"] = 13
    with pytest.raises(ValueError, match=r"issue_time \+ horizon"):
        validate_experiment_dataset(data)


def test_rejeita_tipo_incorreto_sem_rejeitar_nan_de_feature():
    data = boundary_rows()
    data["ear_mwmes_lag_2d"] = "ausente"
    with pytest.raises(TypeError, match="ear_mwmes_lag_2d deve ser numérico"):
        validate_experiment_dataset(data)
    data = boundary_rows()
    assert data["ear_reference_time"].notna().all()
    assert data["ear_mwmes_lag_2d"].isna().all()
    validate_experiment_dataset(data)


def test_pld_com_vigencia_futura_ja_publicada_e_aceito():
    data = boundary_rows()
    index = data.index[data["conjunto_temporal"] == "validacao"][0]
    data.loc[index, "target_time"] = pd.Timestamp("2025-01-01 18:00")
    data.loc[index, "horizon"] = 30
    data.loc[index, "balanco_horario_reference_time"] = pd.Timestamp("2024-12-29 18:00")
    # 31/12 às 18h é posterior à emissão de 31/12 às 12h, mas a
    # publicação do PLD de 31/12 é presumida até 20h de 30/12.
    data.loc[index, "pld_horario_lag_24h"] = 100.0
    data.loc[index, "pld_horario_lag_24h_reference_time"] = pd.Timestamp("2024-12-31 18:00")
    validate_experiment_dataset(data)


def test_pld_ainda_nao_publicado_e_bloqueado():
    data = boundary_rows()
    index = data.index[data["conjunto_temporal"] == "validacao"][0]
    data.loc[index, "target_time"] = pd.Timestamp("2025-01-01 18:00")
    data.loc[index, "horizon"] = 30
    data.loc[index, "balanco_horario_reference_time"] = pd.Timestamp("2024-12-29 18:00")
    # O preço de 01/01 só é presumido publicado às 20h de 31/12.
    data.loc[index, "pld_horario_ultimo"] = 100.0
    data.loc[index, "pld_horario_ultimo_reference_time"] = pd.Timestamp("2025-01-01")
    with pytest.raises(ValueError, match="indisponível na emissão"):
        validate_experiment_dataset(data)


def test_ons_valor_sem_referencia_e_rejeitado():
    data = boundary_rows()
    data.loc[0, "ear_reference_time"] = pd.NaT
    data.loc[0, "ear_mwmes_lag_2d"] = 100.0
    with pytest.raises(ValueError, match="valor ONS sem referência"):
        validate_experiment_dataset(data)


def test_validador_nao_modifica_dataframe():
    data = boundary_rows()
    before = data.copy(deep=True)
    validate_experiment_dataset(data)
    pd.testing.assert_frame_equal(data, before, check_exact=True)
