"""Recortes experimentais; não escolhe features nem prepara matrizes de modelo."""

from math import ceil

import pandas as pd

from ..config import SUBMARKETS
from .catalog import validate_experiment_dataset


FRACTIONS = (0.10, 0.25, 0.50, 1.0)


def _prepare(dataframe, destination, fraction, test_cutoff):
    """Valida a base completa e devolve treino do destino, validação e teste."""
    validate_experiment_dataset(dataframe)
    if destination not in SUBMARKETS:
        raise ValueError("Submercado de destino inválido")
    if fraction not in FRACTIONS:
        raise ValueError("Fração deve ser 0.10, 0.25, 0.50 ou 1.0")
    cutoff = pd.Timestamp(test_cutoff)
    if cutoff.tzinfo is not None or cutoff != cutoff.normalize() or cutoff.year != 2026:
        raise ValueError("test_cutoff deve ser uma data de 2026, sem horário")

    train = dataframe.loc[dataframe["conjunto_temporal"] == "treino"]
    destination_train = train.loc[train["submercado"] == destination]
    days = pd.DatetimeIndex(
        sorted(destination_train["target_time"].dt.normalize().unique())
    )
    if days.empty or days[-1] != pd.Timestamp("2024-12-31"):
        raise ValueError("Treino do destino deve terminar em 31/12/2024")
    chosen = days[-ceil(len(days) * fraction):]
    if not chosen[1:].equals(chosen[:-1] + pd.Timedelta(days=1)):
        raise ValueError("Dias selecionados do destino não são contíguos")
    destination_train = destination_train.loc[
        destination_train["target_time"].dt.normalize().isin(chosen)
    ]

    destination_rows = dataframe.loc[dataframe["submercado"] == destination]
    validation = destination_rows.loc[
        destination_rows["conjunto_temporal"] == "validacao"
    ]
    test = destination_rows.loc[
        (destination_rows["conjunto_temporal"] == "teste")
        & (destination_rows["target_time"].dt.normalize() <= cutoff)
    ]
    return train, destination_train, validation, test


def _ordered(dataframe):
    """Devolve cópia cronológica sem descartar colunas, linhas ou NaN."""
    return dataframe.sort_values(
        ["target_time", "issue_time", "submercado"]
    ).reset_index(drop=True).copy()


def select_independent(dataframe, destination, fraction, test_cutoff):
    """Treino somente do destino e avaliação somente desse submercado."""
    _, target_train, validation, test = _prepare(
        dataframe, destination, fraction, test_cutoff
    )
    return {
        "train": _ordered(target_train),
        "validation": _ordered(validation),
        "test": _ordered(test),
    }


def select_shared(dataframe, destination, fraction, test_cutoff):
    """Treino dos quatro mercados com a mesma fração do destino."""
    train, target_train, validation, test = _prepare(
        dataframe, destination, fraction, test_cutoff
    )
    other_markets = train.loc[train["submercado"] != destination]
    return {
        "train": _ordered(pd.concat([other_markets, target_train])),
        "validation": _ordered(validation),
        "test": _ordered(test),
    }


def select_transfer(dataframe, sources, destination, fraction, test_cutoff):
    """Separa treino das origens e do destino para futuro fine-tuning."""
    origins = list(sources) if sources is not None else []
    if not origins or len(origins) != len(set(origins)):
        raise ValueError("Origens vazias ou duplicadas")
    if set(origins) - SUBMARKETS or destination in origins:
        raise ValueError("Origens inválidas ou incluem o destino")
    train, target_train, validation, test = _prepare(
        dataframe, destination, fraction, test_cutoff
    )
    source_train = train.loc[train["submercado"].isin(origins)]
    return {
        "source_train": _ordered(source_train),
        "target_train": _ordered(target_train),
        "validation": _ordered(validation),
        "test": _ordered(test),
    }
