"""Cria e diagnostica as features da previsão horária.

O cenário principal emite às 12h de D-1 e prevê as 24 horas de D. Carga e
geração permanecem horárias; EAR e ENA permanecem diárias. Sem evidência de
publicação histórica, as observações verificadas do ONS usam a hipótese
conservadora D-2. Nenhuma linha é removida e nenhum NaN é preenchido aqui.
"""

from pathlib import Path

import pandas as pd

from ..config import DEFAULT_ONS_HISTORICAL_LAG_DAYS
from .calendar import add_target_calendar
from .hydrology import add_hydrology_features
from .load_gen import add_load_generation_features
from .price import add_price_features

from ..data.pipeline import (
    save_parquet,
    sort_dataframe,
    validate_input_dataframe,
    validate_unique_keys,
)


PROJECT_ROOT = Path(__file__).resolve().parents[3]
PROCESSED_DIRECTORY = PROJECT_ROOT / "data" / "processed"
INTERIM_DIRECTORY = PROJECT_ROOT / "data" / "interim"


def create_hourly_features(
    targets: pd.DataFrame | None = None,
    pld: pd.DataFrame | None = None,
    ear: pd.DataFrame | None = None,
    ena: pd.DataFrame | None = None,
    balanco_horario: pd.DataFrame | None = None,
    ons_lag_days: int | None = DEFAULT_ONS_HISTORICAL_LAG_DAYS,
    save: bool = True,
    assume_pld_publication_deadline: bool = True,
    diagnostics: bool = False,
) -> pd.DataFrame:
    """Cria features horárias ex ante a partir dos Parquets consolidados.

    Nunca usa as colunas ONS do integrado no próprio target_time. Os arquivos
    de origem são consultados por chaves temporais, sem fillna ou dropna.
    """
    if targets is None:
        targets = pd.read_parquet(PROCESSED_DIRECTORY / "pld_horario_alvos.parquet")
    files = {
        "pld": "pld_horario.parquet",
        "ear": "ear.parquet",
        "ena": "ena.parquet",
        "balanco_horario": "balanco_energia_horario.parquet",
    }
    provided = {
        "pld": pld,
        "ear": ear,
        "ena": ena,
        "balanco_horario": balanco_horario,
    }
    sources = {
        name: frame if frame is not None else pd.read_parquet(INTERIM_DIRECTORY / filename)
        for name, filename in files.items()
        for frame in [provided[name]]
    }
    validate_input_dataframe(
        targets, {"issue_time", "target_time", "submercado", "horizon", "target_pld"},
        "alvos horários",
    )
    validate_unique_keys(
        targets, ["issue_time", "target_time", "submercado"], "alvos horários",
    )
    exact_horizons = (targets["target_time"] - targets["issue_time"]) / pd.Timedelta(hours=1)
    if not (exact_horizons == targets["horizon"]).all():
        raise ValueError("target_time deve ser issue_time + horizon horas")

    result = add_target_calendar(targets)
    result = add_price_features(
        result,
        sources["pld"],
        assume_regulatory_deadline=assume_pld_publication_deadline,
    )
    result = add_load_generation_features(
        result,
        sources["balanco_horario"],
        ons_lag_days,
    )
    result = add_hydrology_features(
        result, sources["ear"], sources["ena"], ons_lag_days,
    )
    target_year = result["target_time"].dt.year
    result["conjunto_temporal"] = pd.Series(
        pd.NA, index=result.index, dtype="string",
    )
    result.loc[target_year <= 2024, "conjunto_temporal"] = "treino"
    result.loc[target_year == 2025, "conjunto_temporal"] = "validacao"
    result.loc[target_year >= 2026, "conjunto_temporal"] = "teste"
    if result["conjunto_temporal"].isna().any():
        raise ValueError("Existem alvos sem conjunto temporal")
    if len(result) != len(targets):
        raise ValueError("Features alteraram a quantidade de alvos")
    for column in [name for name in result if name.endswith("_reference_time")]:
        # As referências futuras do PLD são esperadas quando o preço já foi
        # publicado. "add_price_features" aplica a hierarquia específica da
        # CCEE e também bloqueia o próprio target_time. As regras genéricas
        # abaixo continuam protegendo integralmente as observações do ONS.
        if column.startswith("pld_horario_"):
            continue
        future_reference = result[column].notna() & (
            result[column] > result["issue_time"]
        )
        if not future_reference.any():
            continue
        prefix = column.removesuffix("_reference_time")
        evidence_columns = [
            f"{prefix}_{kind}"
            for kind in ("publication_time", "collection_time")
            if f"{prefix}_{kind}" in result
        ]
        proven = pd.Series(False, index=result.index)
        if evidence_columns:
            has_evidence = result[evidence_columns].notna().any(axis=1)
            valid_evidence = (
                result[evidence_columns].isna()
                | result[evidence_columns].le(result["issue_time"], axis=0)
            ).all(axis=1)
            proven = has_evidence & valid_evidence
        if (future_reference & ~proven).any():
            raise ValueError(f"Vazamento temporal em {column}")
    result = sort_dataframe(result, ["issue_time", "target_time", "submercado"])
    if save:
        destination = PROCESSED_DIRECTORY / "pld_horario_features.parquet"
        save_parquet(result, destination)
        if diagnostics:
            diagnostic_sources = {
                name: sources[name]
                for name in ("ear", "ena", "balanco_horario")
            }
            report = summarize_hourly_missing(
                result, sources["pld"], diagnostic_sources
            )
            save_parquet(
                report, PROCESSED_DIRECTORY / "pld_horario_features_diagnostico.parquet"
            )
        print("Features horárias salvas em:", destination)
    return result


def summarize_hourly_missing(
    features: pd.DataFrame,
    pld: pd.DataFrame,
    sources: dict[str, pd.DataFrame],
) -> pd.DataFrame:
    """Classifica NaN por cobertura, lacuna, ausência original ou indisponibilidade.

    Retorna contagens por coluna e motivo. Não modifica nem remove observações.
    ``sources`` mapeia EAR, ENA e balanço horário aos seus DataFrames.
    """
    rows = []
    mapping = {"target_pld": (pld, "instante", "target_time", "pld_horario")}
    mapping["pld_horario_ultimo"] = (
        pld, "instante", "pld_horario_ultimo_reference_time", "pld_horario",
    )
    for hours in (24, 48, 168):
        name = f"pld_horario_lag_{hours}h"
        mapping[name] = (pld, "instante", f"{name}_reference_time", "pld_horario")
    for hours in (24, 168):
        for measure in ("media", "desvio"):
            name = f"pld_horario_{measure}_{hours}h"
            mapping[name] = (
                pld, "instante", f"pld_horario_janela_{hours}h_reference_time",
                "pld_horario",
            )
    for source_name, source in sources.items():
        time_column = "instante" if source_name == "balanco_horario" else "data"
        reference = f"{source_name}_reference_time"
        for column in source.columns:
            if column in {
                time_column, "submercado", "publication_time", "collection_time"
            }:
                continue
            if source_name == "balanco_horario":
                candidate = next((name for name in features if name.startswith(f"{column}_") and name.endswith("_hora_alvo")), None)
            else:
                candidate = next((name for name in features if name.startswith(f"{column}_lag_") or name == f"{column}_disponivel"), None)
            if candidate is not None:
                mapping[candidate] = (source, time_column, reference, column)

    for feature, (source, source_time, reference, source_value) in mapping.items():
        if feature not in features or not features[feature].isna().any():
            continue
        missing = features.loc[features[feature].isna(), ["submercado", "issue_time"]].copy()
        missing["reference_time"] = (
            features.loc[missing.index, reference].to_numpy()
            if reference in features else features.loc[missing.index, "target_time"].to_numpy()
        )
        lookup = source[[source_time, "submercado", source_value]].rename(
            columns={source_time: "reference_time", source_value: "valor_origem"}
        ).copy()
        lookup["chave_encontrada"] = True
        missing = missing.merge(
            lookup, on=["reference_time", "submercado"], how="left", validate="many_to_one",
        )
        first = source.groupby("submercado")[source_time].min()
        last = source.groupby("submercado")[source_time].max()
        missing["primeira"] = missing["submercado"].map(first)
        missing["ultima"] = missing["submercado"].map(last)
        missing["motivo"] = "lacuna_historica_da_fonte"
        missing.loc[missing["reference_time"] < missing["primeira"], "motivo"] = "inicio_da_serie"
        missing.loc[missing["reference_time"] > missing["ultima"], "motivo"] = "fim_da_serie_nao_publicado"
        original = missing["chave_encontrada"].fillna(False) & missing["valor_origem"].isna()
        missing.loc[original, "motivo"] = "ausencia_original_da_fonte"
        if source_time == "instante":
            missing.loc[missing["motivo"] == "lacuna_historica_da_fonte", "motivo"] = "horario_historico_sem_pld" if source_value == "pld_horario" else "lacuna_historica_da_fonte"
        missing.loc[missing["reference_time"].isna() & (feature != "pld_horario_ultimo"), "motivo"] = "indisponivel_na_emissao"
        missing.loc[missing["reference_time"].isna() & (feature == "pld_horario_ultimo"), "motivo"] = "inicio_da_serie"
        if feature.startswith("pld_horario_desvio_"):
            hours = feature.removeprefix("pld_horario_desvio_").removesuffix("h")
            count = features.loc[features[feature].isna(), f"pld_horario_contagem_{hours}h"].to_numpy()
            missing.loc[count == 1, "motivo"] = "amostra_insuficiente_na_janela"
        for reason, group in missing.groupby("motivo"):
            rows.append({"coluna": feature, "motivo": reason, "registros": len(group)})
    return pd.DataFrame(rows, columns=["coluna", "motivo", "registros"])
