"""Tabelas de cobertura do contrato experimental, sem alterar observações."""

import pandas as pd

from ..config import SUBMARKETS
from .catalog import F1, F2, ONS, validate_experiment_dataset
from .selection import FRACTIONS, select_independent, select_shared, select_transfer


def coverage_by_horizon(dataframe: pd.DataFrame) -> pd.DataFrame:
    """Conta linhas, dias e período por mercado, split e horizonte."""
    validate_experiment_dataset(dataframe)
    grouped = dataframe.groupby(["conjunto_temporal", "submercado", "horizon"])
    return grouped.agg(
        observacoes=("target_time", "size"),
        primeiro_alvo=("target_time", "min"),
        ultimo_alvo=("target_time", "max"),
        dias=("target_time", lambda times: times.dt.normalize().nunique()),
    ).reset_index()


def missing_hours(dataframe: pd.DataFrame) -> pd.DataFrame:
    """Encontra horas ausentes na grade diária de cada split e submercado.

    A grade vai do primeiro ao último dia observado no split, considerando os
    quatro mercados. Não extrapola para antes/depois desse período.
    """
    validate_experiment_dataset(dataframe)
    rows = []
    for split, group in dataframe.groupby("conjunto_temporal"):
        days = pd.date_range(
            group["target_time"].min().normalize(),
            group["target_time"].max().normalize(), freq="D",
        )
        for market in sorted(SUBMARKETS):
            observed = group.loc[group["submercado"] == market, "target_time"]
            observed_times = set(observed)
            observed_days = set(observed.dt.normalize())
            for day in days:
                for hour in range(24):
                    instant = day + pd.Timedelta(hours=hour)
                    if instant not in observed_times:
                        rows.append({
                            "conjunto_temporal": split,
                            "submercado": market,
                            "data": day,
                            "hora": hour,
                            "target_time": instant,
                            "tipo": "hora_ausente" if day in observed_days else "dia_inteiro_ausente",
                        })
    return pd.DataFrame(rows, columns=[
        "conjunto_temporal", "submercado", "data", "hora", "target_time", "tipo",
    ])


def temporal_comparability(dataframe: pd.DataFrame) -> pd.DataFrame:
    """Compara instantes existentes em um mercado com união e interseção dos quatro."""
    validate_experiment_dataset(dataframe)
    rows = []
    for split, group in dataframe.groupby("conjunto_temporal"):
        times = {
            market: set(group.loc[group["submercado"] == market, "target_time"])
            for market in sorted(SUBMARKETS)
        }
        union = set.union(*times.values())
        common = set.intersection(*times.values())
        for market, present in times.items():
            rows.append({
                "conjunto_temporal": split,
                "submercado": market,
                "horas_presentes": len(present),
                "horas_comuns_aos_quatro": len(present & common),
                "horas_ausentes_vs_uniao": len(union - present),
            })
    return pd.DataFrame(rows)


def missing_values(dataframe: pd.DataFrame) -> pd.DataFrame:
    """Conta NaN de F2 e do alvo separadamente; não deduz causa sem prova."""
    validate_experiment_dataset(dataframe)
    rows = []
    for (split, market), group in dataframe.groupby(["conjunto_temporal", "submercado"]):
        for column in (*F2, "target_pld"):
            missing = int(group[column].isna().sum())
            rows.append({
                "conjunto_temporal": split,
                "submercado": market,
                "coluna": column,
                "papel": "target" if column == "target_pld" else "feature",
                "observacoes": len(group),
                "ausentes": missing,
                "percentual_ausente": 100 * missing / len(group),
            })
    return pd.DataFrame(rows).sort_values(
        ["percentual_ausente", "coluna", "submercado", "conjunto_temporal"],
        ascending=[False, True, True, True],
    ).reset_index(drop=True)


def missing_reasons(dataframe: pd.DataFrame) -> pd.DataFrame:
    """Classifica apenas desvio com uma amostra; outros motivos são desconhecidos."""
    validate_experiment_dataset(dataframe)
    rows = []
    for (split, market), group in dataframe.groupby(["conjunto_temporal", "submercado"]):
        for column in (*F2, "target_pld"):
            missing = group[column].isna()
            if not missing.any():
                continue
            reasons = pd.Series("desconhecido", index=group.index)
            for window in (24, 168):
                if column == f"pld_horario_desvio_{window}h":
                    count = group[f"pld_horario_contagem_{window}h"]
                    reasons.loc[missing & count.eq(1)] = "historico_insuficiente"
            for reason, amount in reasons.loc[missing].value_counts().items():
                rows.append({
                    "conjunto_temporal": split, "submercado": market,
                    "coluna": column, "papel": "target" if column == "target_pld" else "feature",
                    "motivo": reason, "ausentes": int(amount),
                })
    return pd.DataFrame(rows, columns=[
        "conjunto_temporal", "submercado", "coluna", "papel", "motivo", "ausentes",
    ])


def feature_set_coverage(dataframe: pd.DataFrame) -> pd.DataFrame:
    """Conta linhas completas em F1 e F2 por mercado e split."""
    validate_experiment_dataset(dataframe)
    rows = []
    for (split, market), group in dataframe.groupby(["conjunto_temporal", "submercado"]):
        for name, columns in (("F1", F1), ("F2", F2)):
            complete = int(group[list(columns)].notna().all(axis=1).sum())
            rows.append({
                "conjunto_temporal": split, "submercado": market,
                "conjunto": name, "features": len(columns), "observacoes": len(group),
                "linhas_completas": complete,
                "percentual_completo": 100 * complete / len(group),
            })
    return pd.DataFrame(rows)


def ons_incompleteness(dataframe: pd.DataFrame) -> pd.DataFrame:
    """Conta quais medidas ONS faltam nas linhas incompletas de F2.

    Uma linha pode faltar em várias medidas; as contagens não são aditivas.
    """
    validate_experiment_dataset(dataframe)
    rows = []
    for (split, market), group in dataframe.groupby(["conjunto_temporal", "submercado"]):
        incomplete = ~group[list(F2)].notna().all(axis=1)
        for column in ONS:
            count = int((incomplete & group[column].isna()).sum())
            rows.append({
                "conjunto_temporal": split, "submercado": market,
                "coluna": column, "linhas_f2_incompletas": int(incomplete.sum()),
                "ausencias_ons_em_f2_incompleto": count,
                "percentual_das_linhas_incompletas": (
                    100 * count / incomplete.sum() if incomplete.any() else 0.0
                ),
            })
    return pd.DataFrame(rows).sort_values(
        ["ausencias_ons_em_f2_incompleto", "coluna"], ascending=[False, True]
    ).reset_index(drop=True)


def fraction_coverage(dataframe: pd.DataFrame, test_cutoff: str) -> pd.DataFrame:
    """Confere equivalência do destino nas três estratégias e conta frações."""
    validate_experiment_dataset(dataframe)
    rows = []
    keys = ["issue_time", "target_time", "submercado"]
    for destination in sorted(SUBMARKETS):
        origins = sorted(SUBMARKETS - {destination})
        for fraction in FRACTIONS:
            independent = select_independent(dataframe, destination, fraction, test_cutoff)
            shared = select_shared(dataframe, destination, fraction, test_cutoff)
            transfer = select_transfer(dataframe, origins, destination, fraction, test_cutoff)
            target = independent["train"]
            shared_target = shared["train"].loc[
                shared["train"]["submercado"] == destination
            ].reset_index(drop=True)
            if not target[keys].equals(shared_target[keys]) or not target[keys].equals(
                transfer["target_train"][keys]
            ):
                raise ValueError("Estratégias receberam observações diferentes do destino")
            for split in ("validation", "test"):
                if not independent[split][keys].equals(shared[split][keys]) or not (
                    independent[split][keys].equals(transfer[split][keys])
                ):
                    raise ValueError(f"Estratégias receberam {split} diferente")
            rows.append({
                "submercado_destino": destination, "fracao": fraction,
                "dias_destino": target["target_time"].dt.normalize().nunique(),
                "primeiro_dia_destino": target["target_time"].min().normalize(),
                "ultimo_dia_destino": target["target_time"].max().normalize(),
                "observacoes_destino": len(target),
                "observacoes_compartilhado": len(shared["train"]),
                "observacoes_origens": len(transfer["source_train"]),
                "observacoes_validacao": len(independent["validation"]),
                "observacoes_teste": len(independent["test"]),
                "destino_igual_nas_estrategias": True,
            })
    return pd.DataFrame(rows)
