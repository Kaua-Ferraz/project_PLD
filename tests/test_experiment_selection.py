"""Seletores de treino e avaliação sobre uma base congelada e deslocada."""

from pathlib import Path

import pandas as pd
import pytest

from pld_forecast.features.catalog import AUDIT
from pld_forecast.features.selection import (
    select_independent, select_shared, select_transfer,
)


BASELINE = (
    Path(__file__).parent / "fixtures" / "hourly_baseline_v2"
    / "features_expected.parquet"
)
KEYS = ["issue_time", "target_time", "submercado"]


def move(frame, days, split):
    result = frame.copy()
    for column in ("issue_time", "target_time", *AUDIT):
        result[column] += pd.Timedelta(days=days)
    result["conjunto_temporal"] = split
    return result


def example():
    original = pd.read_parquet(BASELINE)
    train = move(original, 29, "treino")  # 25 a 31/12/2024
    last_day = train.loc[train["target_time"].dt.normalize() == "2024-12-31"]
    validation = move(last_day, 1, "validacao")
    test = move(last_day, 366, "teste")
    return pd.concat([train, validation, test], ignore_index=True)


def test_tres_estrategias_recebem_o_mesmo_destino_e_avaliacao():
    data = example()
    before = data.copy(deep=True)
    independent = select_independent(data, "SUL", 0.25, "2026-01-01")
    shared = select_shared(data, "SUL", 0.25, "2026-01-01")
    transfer = select_transfer(data, ["NORTE", "NORDESTE", "SUDESTE"],
                               "SUL", 0.25, "2026-01-01")

    pd.testing.assert_frame_equal(independent["train"], transfer["target_train"])
    pd.testing.assert_frame_equal(
        shared["train"].loc[shared["train"].submercado == "SUL"].reset_index(drop=True),
        independent["train"],
    )
    for split in ("validation", "test"):
        pd.testing.assert_frame_equal(independent[split], shared[split])
        pd.testing.assert_frame_equal(independent[split], transfer[split])
        assert set(independent[split].submercado) == {"SUL"}
    assert set(shared["train"].submercado) == {"NORTE", "NORDESTE", "SUDESTE", "SUL"}
    assert set(transfer["source_train"].submercado) == {"NORTE", "NORDESTE", "SUDESTE"}
    assert transfer["source_train"].target_time.max().year == 2024
    assert independent["validation"].target_time.min().year == 2025
    assert independent["test"].target_time.min().year == 2026
    assert independent["train"].columns.tolist() == data.columns.tolist()
    pd.testing.assert_frame_equal(data, before, check_exact=True)


def test_origem_unica_e_multi_origem_nao_misturam_destino():
    data = example()
    one = select_transfer(data, ["NORTE"], "SUL", 1.0, "2026-01-01")
    many = select_transfer(data, ["NORTE", "NORDESTE", "SUDESTE"],
                           "SUL", 1.0, "2026-01-01")
    assert set(one["source_train"].submercado) == {"NORTE"}
    assert len(many["source_train"]) == 3 * len(one["source_train"])
    assert set(one["target_train"].submercado) == {"SUL"}


def test_fracoes_sao_aninhadas_e_terminam_no_mesmo_dia():
    data = example()
    selected = {}
    for fraction, days in ((0.10, 1), (0.25, 2), (0.50, 4), (1.0, 7)):
        train = select_independent(data, "SUL", fraction, "2026-01-01")["train"]
        selected[fraction] = set(map(tuple, train[KEYS].itertuples(index=False, name=None)))
        dates = train.target_time.dt.normalize().drop_duplicates().sort_values()
        assert len(dates) == days
        assert dates.iloc[-1] == pd.Timestamp("2024-12-31")
        assert len(train) == days * 24
    assert selected[0.10] < selected[0.25] < selected[0.50] < selected[1.0]


def test_preserva_horas_existentes_e_nan_sem_preencher():
    data = example()
    missing_hour = (
        (data.submercado == "SUL")
        & (data.target_time == pd.Timestamp("2024-12-31 03:00"))
    )
    data = data.loc[~missing_hour].copy()
    data.loc[(data.submercado == "SUL") &
             (data.target_time == pd.Timestamp("2024-12-31 04:00")),
             "ear_mwmes_lag_2d"] = float("nan")
    result = select_independent(data, "SUL", 0.10, "2026-01-01")["train"]
    assert len(result) == 23
    assert set(result.target_time.dt.hour) == set(range(24)) - {3}
    assert result.loc[result.target_time.dt.hour == 4, "ear_mwmes_lag_2d"].isna().all()


@pytest.mark.parametrize("destination,fraction,cutoff", [
    ("INVALIDO", 1.0, "2026-01-01"),
    ("SUL", 0.30, "2026-01-01"),
    ("SUL", 1.0, "2027-01-01"),
    ("SUL", 1.0, "2026-01-01 12:00"),
])
def test_rejeita_configuracoes_invalidas(destination, fraction, cutoff):
    with pytest.raises(ValueError):
        select_independent(example(), destination, fraction, cutoff)


@pytest.mark.parametrize("sources", [[], ["NORTE", "NORTE"], ["SUL"], ["INVALIDO"]])
def test_rejeita_origens_invalidas(sources):
    with pytest.raises(ValueError):
        select_transfer(example(), sources, "SUL", 1.0, "2026-01-01")


def test_cutoff_exclui_2027_e_nao_modifica_base():
    data = example()
    future = move(data.loc[data.target_time.dt.year == 2026], 365, "teste")
    data = pd.concat([data, future], ignore_index=True)
    before = data.copy(deep=True)
    result = select_shared(data, "SUL", 1.0, "2026-01-01")
    assert result["test"].target_time.max() == pd.Timestamp("2026-01-01 23:00")
    pd.testing.assert_frame_equal(data, before, check_exact=True)


def test_lacuna_de_dia_no_treino_e_rejeitada():
    data = example()
    data = data.loc[data.target_time.dt.normalize() != pd.Timestamp("2024-12-29")]
    with pytest.raises(ValueError, match="não são contíguos"):
        select_independent(data, "SUL", 1.0, "2026-01-01")
