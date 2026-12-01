"""Catálogo explícito das colunas da previsão horária.

O catálogo classifica o esquema; não altera nem seleciona linhas ou valores.
Uma coluna candidata pode ficar fora dos conjuntos iniciais F1 e F2.
"""

from collections import Counter
from collections.abc import Iterable

import pandas as pd

from .price import pld_available_at


F1 = (
    "pld_horario_ultimo",
    "pld_horario_lag_24h",
    "pld_horario_lag_48h",
    "pld_horario_lag_168h",
    "pld_horario_media_24h",
    "pld_horario_desvio_24h",
    "pld_horario_media_168h",
    "pld_horario_desvio_168h",
    "sin_hora_alvo",
    "cos_hora_alvo",
    "dia_semana_alvo",
    "mes_alvo",
)

ONS = (
    "geracao_hidraulica_mwmed_lag_2d_hora_alvo",
    "geracao_termica_mwmed_lag_2d_hora_alvo",
    "geracao_eolica_mwmed_lag_2d_hora_alvo",
    "geracao_solar_mwmed_lag_2d_hora_alvo",
    "carga_balanco_mwmed_lag_2d_hora_alvo",
    "intercambio_mwmed_lag_2d_hora_alvo",
    "ear_max_mwmes_lag_2d",
    "ear_mwmes_lag_2d",
    "ear_percentual_lag_2d",
    "ena_bruta_mwmed_lag_2d",
    "ena_bruta_percentual_mlt_lag_2d",
    "ena_armazenavel_mwmed_lag_2d",
    "ena_armazenavel_percentual_mlt_lag_2d",
)

F2 = F1 + ONS

# Candidatas existentes, mas não aprovadas para F1 ou F2.
OTHER_FEATURES = (
    "hora_alvo",
    "fim_de_semana_alvo",
    "periodo_hidrologico",
    "pld_horario_contagem_24h",
    "pld_horario_contagem_168h",
)

IDENTIFIERS = ("issue_time", "target_time", "submercado", "horizon")
TARGET = ("target_pld",)
AUDIT = (
    "pld_horario_ultimo_reference_time",
    "pld_horario_lag_24h_reference_time",
    "pld_horario_lag_48h_reference_time",
    "pld_horario_lag_168h_reference_time",
    "pld_horario_janela_24h_reference_time",
    "pld_horario_janela_168h_reference_time",
    "balanco_horario_reference_time",
    "ear_reference_time",
    "ena_reference_time",
)
SPLIT = ("conjunto_temporal",)
POST_OUTCOME_ANALYSIS = ()

ROLE_COLUMNS = {
    "feature": F2 + OTHER_FEATURES,
    "target": TARGET,
    "identifier": IDENTIFIERS,
    "audit": AUDIT,
    "split": SPLIT,
    "post_outcome_analysis": POST_OUTCOME_ANALYSIS,
}


def classify_columns(columns: Iterable[str]) -> dict[str, str]:
    """Classifica o esquema completo e rejeita nomes duplicados ou desconhecidos."""
    names = list(columns)
    declared = [name for group in ROLE_COLUMNS.values() for name in group]
    ambiguous = sorted(name for name, count in Counter(declared).items() if count > 1)
    if ambiguous:
        raise ValueError(f"Colunas em mais de um papel: {', '.join(ambiguous)}")

    duplicates = sorted(name for name, count in Counter(names).items() if count > 1)
    if duplicates:
        raise ValueError(f"Colunas duplicadas: {', '.join(duplicates)}")

    unknown = sorted(set(names) - set(declared))
    if unknown:
        raise ValueError(f"Colunas desconhecidas: {', '.join(unknown)}")

    missing = sorted(set(declared) - set(names))
    if missing:
        raise ValueError(f"Colunas esperadas ausentes: {', '.join(missing)}")

    roles = {name: role for role, group in ROLE_COLUMNS.items() for name in group}
    return {name: roles[name] for name in names}


def validate_experiment_dataset(dataframe: pd.DataFrame) -> None:
    """Valida o esquema horário atual sem modificar dados ou rejeitar NaN de features.

    Os Parquets históricos não comprovam a versão disponível em cada emissão.
    A referência D-2 identifica a consulta solicitada, mesmo sem observação.
    """
    classify_columns(dataframe.columns)
    if dataframe.empty:
        raise ValueError("Dataset de features vazio")

    datetime_columns = ("issue_time", "target_time", *AUDIT)
    integer_columns = ("horizon", "hora_alvo", "dia_semana_alvo", "mes_alvo")
    string_columns = ("submercado", "conjunto_temporal", "periodo_hidrologico")
    numeric_columns = (*F2, "target_pld", "pld_horario_contagem_24h",
                       "pld_horario_contagem_168h")
    for column in datetime_columns:
        if not pd.api.types.is_datetime64_any_dtype(dataframe[column]):
            raise TypeError(f"{column} deve ser datetime")
    for column in integer_columns:
        if not pd.api.types.is_integer_dtype(dataframe[column]):
            raise TypeError(f"{column} deve ser inteiro")
    for column in string_columns:
        values = dataframe[column].dropna()
        if not values.map(lambda value: isinstance(value, str)).all():
            raise TypeError(f"{column} deve conter texto")
    for column in numeric_columns:
        dtype = dataframe[column].dtype
        if not pd.api.types.is_numeric_dtype(dtype) or pd.api.types.is_bool_dtype(dtype):
            raise TypeError(f"{column} deve ser numérico")
    if not pd.api.types.is_bool_dtype(dataframe["fim_de_semana_alvo"]):
        raise TypeError("fim_de_semana_alvo deve ser booleano")

    keys = ["issue_time", "target_time", "submercado"]
    if dataframe[[*keys, "horizon", "conjunto_temporal"]].isna().any().any():
        raise ValueError("Chaves, horizonte ou split ausentes")
    if dataframe.duplicated(keys).any():
        raise ValueError("Chaves duplicadas: issue_time, target_time, submercado")
    markets = {"NORTE", "NORDESTE", "SUDESTE", "SUL"}
    if set(dataframe["submercado"]) != markets:
        raise ValueError("Dataset deve conter exatamente os quatro submercados")
    if not dataframe["horizon"].between(12, 35).all():
        raise ValueError("Horizontes devem estar entre H+12 e H+35")
    hours = (dataframe["target_time"] - dataframe["issue_time"]) / pd.Timedelta(hours=1)
    if not hours.eq(dataframe["horizon"]).all():
        raise ValueError("target_time deve ser issue_time + horizon horas")

    year = dataframe["target_time"].dt.year
    expected_split = pd.Series("treino", index=dataframe.index)
    expected_split.loc[year == 2025] = "validacao"
    expected_split.loc[year >= 2026] = "teste"
    if (year < 2021).any() or not dataframe["conjunto_temporal"].eq(expected_split).all():
        raise ValueError("Split incompatível com o ano do alvo")

    # Uma referência de PLD pode ser posterior à emissão: a vigência do preço
    # difere da publicação. A função existente aplica a hipótese histórica.
    for hours_lag in (24, 48, 168):
        feature = f"pld_horario_lag_{hours_lag}h"
        reference = f"{feature}_reference_time"
        found = dataframe[feature].notna()
        if (found & dataframe[reference].isna()).any():
            raise ValueError(f"{feature}: valor sem referência")
        if (found & dataframe[reference].ne(
            dataframe["target_time"] - pd.Timedelta(hours=hours_lag)
        )).any():
            raise ValueError(f"{feature}: referência incorreta")
        if found.any():
            lookup = pd.DataFrame({"instante": dataframe.loc[found, reference]})
            if not pld_available_at(lookup, dataframe.loc[found, "issue_time"]).all():
                raise ValueError(f"{feature}: PLD indisponível na emissão")

    found_last = dataframe["pld_horario_ultimo"].notna()
    last_reference = dataframe["pld_horario_ultimo_reference_time"]
    if (found_last & last_reference.isna()).any():
        raise ValueError("Último PLD com valor e sem referência")
    if (found_last & last_reference.ge(dataframe["target_time"])).any():
        raise ValueError("Último PLD alcança o período-alvo")
    if found_last.any():
        lookup = pd.DataFrame({"instante": last_reference.loc[found_last]})
        if not pld_available_at(lookup, dataframe.loc[found_last, "issue_time"]).all():
            raise ValueError("Último PLD indisponível na emissão")

    for window in (24, 168):
        reference = f"pld_horario_janela_{window}h_reference_time"
        if dataframe[reference].notna().any() and not dataframe.loc[
            dataframe[reference].notna(), reference
        ].eq(dataframe.loc[dataframe[reference].notna(), "issue_time"]).all():
            raise ValueError(f"Janela PLD de {window}h com referência incorreta")

    day = dataframe["issue_time"].dt.normalize() - pd.Timedelta(days=2)
    ons_references = {
        "balanco_horario_reference_time": day + pd.to_timedelta(
            dataframe["target_time"].dt.hour, unit="h"
        ),
        "ear_reference_time": day,
        "ena_reference_time": day,
    }
    ons_columns = {
        "balanco_horario_reference_time": ONS[:6],
        "ear_reference_time": ONS[6:9],
        "ena_reference_time": ONS[9:],
    }
    for reference, expected in ons_references.items():
        present = dataframe[reference].notna()
        if not dataframe.loc[present, reference].eq(expected.loc[present]).all():
            raise ValueError(f"{reference}: referência não corresponde a D-2")
        has_value = dataframe[list(ons_columns[reference])].notna().any(axis=1)
        if (has_value & ~present).any():
            raise ValueError(f"{reference}: valor ONS sem referência")
        # Referência preenchida com valor ausente é válida: a chave foi
        # solicitada, mas a observação pode não existir no arquivo histórico.
