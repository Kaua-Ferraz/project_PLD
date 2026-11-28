"""Features de preço consultadas por vigência e disponibilidade na emissão."""

import pandas as pd

from ..data.pipeline import validate_input_dataframe, validate_unique_keys


PLD_PUBLICATION_DEADLINE_HOUR = 20


def _issue_times(
    issue_time: pd.Timestamp | pd.Series,
    index: pd.Index,
) -> pd.Series:
    """Converte uma emissão escalar ou por linha em uma série alinhada."""
    if isinstance(issue_time, pd.Series):
        return pd.to_datetime(issue_time).set_axis(index)
    return pd.Series(pd.Timestamp(issue_time), index=index)


def pld_publication_deadline(reference_time: pd.Series) -> pd.Series:
    """Retorna o limite regulamentar de publicação do PLD de cada vigência.

    O PLD das 24 horas do dia D é divulgado até 20h de D-1. Esta função não
    afirma o instante real de publicação; ela materializa somente a hipótese
    histórica usada quando o arquivo consolidado não contém metadado temporal.
    """
    reference = pd.to_datetime(reference_time)
    return (
        reference.dt.normalize()
        - pd.Timedelta(days=1)
        + pd.Timedelta(hours=PLD_PUBLICATION_DEADLINE_HOUR)
    )


def pld_available_at(
    dataframe: pd.DataFrame,
    issue_time: pd.Timestamp | pd.Series,
    assume_regulatory_deadline: bool = True,
) -> pd.Series:
    """Indica se cada PLD podia ser conhecido na emissão.

    A decisão segue esta hierarquia: publicação real; snapshot coletado até a
    emissão; hipótese histórica do limite de 20h de D-1; desconhecido. Uma
    publicação real posterior à emissão é evidência de indisponibilidade e não
    é substituída pela hipótese histórica.
    """
    if "instante" not in dataframe:
        raise ValueError("PLD precisa da coluna instante para validar disponibilidade")

    issues = _issue_times(issue_time, dataframe.index)
    available = pd.Series(False, index=dataframe.index)
    decided = pd.Series(False, index=dataframe.index)

    if "publication_time" in dataframe:
        publication = pd.to_datetime(dataframe["publication_time"])
        published = publication.notna()
        available.loc[published] = publication.loc[published] <= issues.loc[published]
        decided.loc[published] = True

    if "collection_time" in dataframe:
        collection = pd.to_datetime(dataframe["collection_time"])
        valid_snapshot = ~decided & collection.notna() & (collection <= issues)
        available.loc[valid_snapshot] = True
        decided.loc[valid_snapshot] = True

    if assume_regulatory_deadline:
        presumed = ~decided
        deadline = pld_publication_deadline(dataframe["instante"])
        available.loc[presumed] = deadline.loc[presumed] <= issues.loc[presumed]
        decided.loc[presumed] = True

    return available


def _presumed_reference_cutoff(issue_time: pd.Series) -> pd.Series:
    """Última vigência presumidamente publicada em cada emissão histórica."""
    issue = pd.to_datetime(issue_time)
    deadline_today = issue.dt.normalize() + pd.Timedelta(
        hours=PLD_PUBLICATION_DEADLINE_HOUR
    )
    validity_day = issue.dt.normalize() + pd.to_timedelta(
        (issue >= deadline_today).astype(int), unit="D"
    )
    return validity_day + pd.Timedelta(days=1) - pd.Timedelta(nanoseconds=1)


def add_price_features(
    targets: pd.DataFrame,
    pld: pd.DataFrame,
    assume_regulatory_deadline: bool = True,
) -> pd.DataFrame:
    """Anexa PLD conhecido, lags de calendário e estatísticas até a emissão.

    A janela de 24h significa (issue_time - 24h, issue_time]; horas sem
    publicação não são preenchidas nem substituídas pela hora adjacente.
    """
    validate_input_dataframe(pld, {"instante", "submercado", "pld_horario"}, "PLD horário")
    validate_unique_keys(pld, ["instante", "submercado"], "PLD horário")
    result = targets.copy()
    for column in ("issue_time", "target_time"):
        result[column] = pd.to_datetime(result[column]).astype("datetime64[ns]")
    result["submercado"] = result["submercado"].astype("string")
    evidence_columns = [
        column
        for column in ("publication_time", "collection_time")
        if column in pld
    ]
    lookup = pld[[
        "instante", "submercado", "pld_horario", *evidence_columns
    ]].copy()
    lookup["instante"] = pd.to_datetime(lookup["instante"]).astype("datetime64[ns]")
    lookup["submercado"] = lookup["submercado"].astype("string")

    if not evidence_columns and assume_regulatory_deadline:
        # O arquivo histórico não informa quando cada versão foi publicada.
        # Aplicamos o limite documentado de 20h de D-1 e nunca usamos o próprio
        # target_time como feature, mesmo que já exista no consolidado.
        ordered = result.reset_index(names="_row")
        ordered["_pld_cutoff"] = _presumed_reference_cutoff(
            ordered["issue_time"]
        ).clip(upper=ordered["target_time"] - pd.Timedelta(nanoseconds=1))
        ordered = ordered.sort_values("_pld_cutoff")
        last = pd.merge_asof(
            ordered, lookup.sort_values("instante"),
            left_on="_pld_cutoff", right_on="instante", by="submercado",
            direction="backward", allow_exact_matches=True,
        ).sort_values("_row")
        result["pld_horario_ultimo"] = last["pld_horario"].to_numpy()
        result["pld_horario_ultimo_reference_time"] = last["instante"].to_numpy()
    elif not evidence_columns:
        result["pld_horario_ultimo"] = float("nan")
        result["pld_horario_ultimo_reference_time"] = pd.NaT
    else:
        last_rows = []
        for target in result[[
            "issue_time", "target_time", "submercado"
        ]].itertuples(index=False):
            market = lookup[lookup["submercado"] == target.submercado]
            eligible = market.loc[
                pld_available_at(
                    market,
                    target.issue_time,
                    assume_regulatory_deadline=assume_regulatory_deadline,
                )
                & (market["instante"] < target.target_time)
            ].sort_values("instante")
            last_rows.append(None if eligible.empty else eligible.iloc[-1])
        result["pld_horario_ultimo"] = [
            float("nan") if row is None else row["pld_horario"]
            for row in last_rows
        ]
        result["pld_horario_ultimo_reference_time"] = pd.to_datetime([
            pd.NaT if row is None else row["instante"] for row in last_rows
        ])
        for evidence in evidence_columns:
            result[f"pld_horario_ultimo_{evidence}"] = pd.to_datetime([
                pd.NaT if row is None else row[evidence] for row in last_rows
            ])

    for hours in (24, 48, 168):
        column = f"pld_horario_lag_{hours}h"
        reference = f"{column}_reference_time"
        result[reference] = result["target_time"] - pd.Timedelta(hours=hours)
        query = lookup.rename(columns={
            "instante": reference, "pld_horario": column,
            **{
                evidence: f"{column}_{evidence}"
                for evidence in evidence_columns
            },
        })
        result = result.merge(query, on=[reference, "submercado"], how="left", validate="many_to_one")
        availability = pd.DataFrame({"instante": result[reference]})
        for evidence in evidence_columns:
            metadata = f"{column}_{evidence}"
            availability[evidence] = result[metadata]
        available = pld_available_at(
            availability,
            result["issue_time"],
            assume_regulatory_deadline=assume_regulatory_deadline,
        )
        unavailable = ~available | result[column].isna()
        result.loc[unavailable, [column, reference]] = [float("nan"), pd.NaT]

    # Reindexamos pela união de instantes publicados e de emissão. O rolling
    # temporal ignora lacunas, mas nunca consulta instantes posteriores.
    for market, rows in result.groupby("submercado"):
        market_history = lookup.loc[lookup["submercado"] == market]
        issues = pd.DatetimeIndex(rows["issue_time"].unique())
        if not evidence_columns and assume_regulatory_deadline:
            history = market_history.set_index("instante")["pld_horario"]
            timeline = history.reindex(history.index.union(issues)).sort_index()
            statistics = {}
            for hours in (24, 168):
                window = timeline.rolling(f"{hours}h", closed="right")
                statistics[hours] = (
                    window.mean().reindex(issues),
                    window.std().reindex(issues),
                    window.count().reindex(issues),
                )
        elif evidence_columns:
            statistics = {}
            for hours in (24, 168):
                values = []
                for issue in issues:
                    eligible = market_history.loc[
                        pld_available_at(
                            market_history,
                            issue,
                            assume_regulatory_deadline=assume_regulatory_deadline,
                        )
                        & (market_history["instante"] > issue - pd.Timedelta(hours=hours))
                        & (market_history["instante"] <= issue),
                        "pld_horario",
                    ]
                    values.append((eligible.mean(), eligible.std(), eligible.count()))
                statistics[hours] = tuple(
                    pd.Series([value[index] for value in values], index=issues)
                    for index in range(3)
                )
        else:
            statistics = {
                hours: (
                    pd.Series(float("nan"), index=issues),
                    pd.Series(float("nan"), index=issues),
                    pd.Series(0.0, index=issues),
                )
                for hours in (24, 168)
            }
        for hours, (mean, std, count) in statistics.items():
            result.loc[rows.index, f"pld_horario_media_{hours}h"] = (
                mean.reindex(rows["issue_time"]).to_numpy()
            )
            result.loc[rows.index, f"pld_horario_desvio_{hours}h"] = (
                std.reindex(rows["issue_time"]).to_numpy()
            )
            result.loc[rows.index, f"pld_horario_contagem_{hours}h"] = (
                count.reindex(rows["issue_time"]).to_numpy()
            )
            result.loc[
                rows.index, f"pld_horario_janela_{hours}h_reference_time"
            ] = rows["issue_time"].to_numpy()
    return result
