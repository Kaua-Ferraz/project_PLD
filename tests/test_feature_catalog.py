"""Contrato explícito de colunas, sem alterar a engenharia de features."""

from pathlib import Path

import pandas as pd
import pytest

from pld_forecast.features import catalog


BASELINE_V2 = (
    Path(__file__).parent / "fixtures" / "hourly_baseline_v2"
    / "features_expected.parquet"
)


def test_catalogo_classifica_as_45_colunas_do_baseline_v2():
    columns = pd.read_parquet(BASELINE_V2).columns
    roles = catalog.classify_columns(columns)

    assert len(columns) == len(roles) == 45
    assert len(catalog.F1) == 12
    assert len(catalog.ONS) == 13
    assert len(catalog.F2) == 25
    assert catalog.F2[:len(catalog.F1)] == catalog.F1
    assert set(catalog.F2).isdisjoint(catalog.OTHER_FEATURES)
    assert {name for name, role in roles.items() if role == "feature"} == (
        set(catalog.F2) | set(catalog.OTHER_FEATURES)
    )
    assert roles["target_pld"] == "target"
    assert roles["submercado"] == "identifier"
    assert roles["horizon"] == "identifier"
    assert roles["conjunto_temporal"] == "split"
    assert roles["ear_reference_time"] == "audit"
    assert all(roles[name] == "audit" for name in columns if name.endswith("_reference_time"))
    assert catalog.POST_OUTCOME_ANALYSIS == ()


def test_catalogo_rejeita_coluna_desconhecida():
    columns = list(pd.read_parquet(BASELINE_V2).columns)
    with pytest.raises(ValueError, match="Colunas desconhecidas: preco_futuro"):
        catalog.classify_columns(columns + ["preco_futuro"])


def test_catalogo_rejeita_coluna_duplicada():
    columns = list(pd.read_parquet(BASELINE_V2).columns)
    with pytest.raises(ValueError, match="Colunas duplicadas: target_pld"):
        catalog.classify_columns(columns + ["target_pld"])


def test_catalogo_rejeita_esquema_incompleto():
    columns = list(pd.read_parquet(BASELINE_V2).columns)
    columns.remove("ena_bruta_mwmed_lag_2d")
    with pytest.raises(ValueError, match="Colunas esperadas ausentes: ena_bruta_mwmed_lag_2d"):
        catalog.classify_columns(columns)


def test_catalogo_rejeita_papeis_ambiguos(monkeypatch):
    roles = dict(catalog.ROLE_COLUMNS)
    roles["audit"] = roles["audit"] + ("target_pld",)
    monkeypatch.setattr(catalog, "ROLE_COLUMNS", roles)
    columns = pd.read_parquet(BASELINE_V2).columns
    with pytest.raises(ValueError, match="Colunas em mais de um papel: target_pld"):
        catalog.classify_columns(columns)
