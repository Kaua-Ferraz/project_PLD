"""Integração das fontes horárias e construção dos alvos multi-horizonte."""

from pathlib import Path

import pandas as pd

from ..config import SUBMARKETS

from .pipeline import (
    save_parquet,
    sort_dataframe,
    validate_input_dataframe,
    validate_no_missing_values,
    validate_unique_keys,
)


def integrate_hourly_datasets(
    pld: pd.DataFrame | None = None,
    balanco: pd.DataFrame | None = None,
    ear: pd.DataFrame | None = None,
    ena: pd.DataFrame | None = None,
    save: bool = True,
) -> pd.DataFrame:
    """Integra PLD e operação horários com EAR e ENA diárias.

    Valores ONS do próprio alvo ficam neste arquivo apenas para diagnóstico.
    A engenharia de features consulta novamente as fontes com datas anteriores
    à emissão; ela nunca utiliza diretamente essas colunas contemporâneas. A
    Este artefato serve para diagnóstico; as features consultam cada fonte
    novamente com as regras de disponibilidade temporal.
    """
    root = Path(__file__).resolve().parents[3]
    interim = root / "data" / "interim"
    sources = {
        "PLD horário": pld if pld is not None else pd.read_parquet(interim / "pld_horario.parquet"),
        "Balanço horário": balanco if balanco is not None else pd.read_parquet(interim / "balanco_energia_horario.parquet"),
        "EAR": ear if ear is not None else pd.read_parquet(interim / "ear.parquet"),
        "ENA": ena if ena is not None else pd.read_parquet(interim / "ena.parquet"),
    }
    hourly_keys = ["instante", "submercado"]
    daily_keys = ["data", "submercado"]
    for name, source in sources.items():
        keys = hourly_keys if "horário" in name else daily_keys
        validate_input_dataframe(source, set(keys), name)
        validate_no_missing_values(source, keys, name)
        validate_unique_keys(source, keys, name)
        if source.columns.duplicated().any():
            raise ValueError(f"{name}: nomes de colunas duplicados")
        time_key = keys[0]
        if not pd.api.types.is_datetime64_any_dtype(source[time_key]):
            raise TypeError(f"{name}: {time_key} precisa ser datetime")
        if name in ("PLD horário", "Balanço horário"):
            if (source["instante"] != source["instante"].dt.floor("h")).any():
                raise ValueError(f"{name}: instante fora do início da hora")
        elif (source["data"] != source["data"].dt.normalize()).any():
            raise ValueError(f"{name}: data contém horário")
        sources[name] = source.copy()
        sources[name]["submercado"] = source["submercado"].astype("string")

    base = sources["PLD horário"]
    validate_input_dataframe(base, {"data", "hora", "pld_horario"}, "PLD horário")
    if not (base["data"] == base["instante"].dt.normalize()).all():
        raise ValueError("PLD horário: data não corresponde a instante")
    if not (base["hora"] == base["instante"].dt.hour).all():
        raise ValueError("PLD horário: hora não corresponde a instante")
    if not pd.api.types.is_datetime64_any_dtype(base["data"]):
        raise TypeError("PLD horário: data precisa ser datetime")

    result = base.copy()
    for name, source in list(sources.items())[1:]:
        keys = hourly_keys if name == "Balanço horário" else daily_keys
        collision = (set(result.columns) & set(source.columns)) - set(keys)
        if collision:
            raise ValueError(f"{name}: colunas conflitantes: {', '.join(sorted(collision))}")
        correspondence = result[keys].drop_duplicates().merge(
            source[keys], on=keys, how="outer", indicator=True,
            validate="one_to_one",
        )
        print(
            f"{name}: left_only={sum(correspondence['_merge'] == 'left_only')}, "
            f"right_only={sum(correspondence['_merge'] == 'right_only')}"
        )
        for status in ("left_only", "right_only"):
            unmatched = correspondence.loc[correspondence["_merge"] == status, keys]
            if not unmatched.empty:
                print(f"{name}, {status}, primeiras chaves:\n{unmatched.head(20).to_string(index=False)}")
        count = len(result)
        result = result.merge(
            source, on=keys, how="left",
            validate="one_to_one" if name == "Balanço horário" else "many_to_one",
        )
        if len(result) != count:
            raise ValueError(f"{name}: merge alterou a quantidade de linhas")

    validate_unique_keys(result, hourly_keys, "PLD horário integrado")
    result = sort_dataframe(result, hourly_keys)
    print("Nulos após integração horária:\n", result.isna().sum())
    if save:
        save_parquet(result, root / "data" / "processed" / "pld_horario_integrado.parquet")
    return result


def prepare_multi_horizon_targets(
    pld: pd.DataFrame | None = None,
    issue_hour: int = 12,
    days_ahead: int = 1,
    first_target_day_offset: int = 1,
    submarkets: list[str] | None = None,
    save: bool = True,
) -> pd.DataFrame:
    """Gera grade longa de alvos e consulta o PLD pela hora de calendário.

    Uma hora não publicada permanece NaN: não deslocamos a série por linha.
    As horas são relógio local de São Paulo, sem fuso no Parquet, de acordo
    com os CSVs originais da CCEE. O fuso é interpretado na validação temporal.
    """
    if not 0 <= issue_hour <= 23:
        raise ValueError("issue_hour deve estar entre 0 e 23")
    if days_ahead < 1 or first_target_day_offset < 0:
        raise ValueError("days_ahead deve ser positivo e o deslocamento não negativo")
    if first_target_day_offset == 0 and issue_hour != 0:
        raise ValueError("Para prever o próprio dia, a emissão deve ocorrer às 00h")

    root = Path(__file__).resolve().parents[3]
    if pld is None:
        pld = pd.read_parquet(root / "data" / "interim" / "pld_horario.parquet")
    validate_input_dataframe(pld, {"instante", "submercado", "pld_horario"}, "PLD horário")
    validate_no_missing_values(pld, ["instante", "submercado", "pld_horario"], "PLD horário")
    validate_unique_keys(pld, ["instante", "submercado"], "PLD horário")
    if not pd.api.types.is_datetime64_any_dtype(pld["instante"]):
        raise TypeError("instante precisa ser datetime")

    first_day = pld["instante"].min().normalize()
    last_day = pld["instante"].max().normalize()
    issue_days = pd.date_range(
        first_day - pd.Timedelta(days=first_target_day_offset),
        last_day - pd.Timedelta(days=first_target_day_offset), freq="D",
    )
    offsets = range(first_target_day_offset, first_target_day_offset + days_ahead)
    markets = sorted(SUBMARKETS) if submarkets is None else sorted(submarkets)
    if not markets or not set(markets).issubset(SUBMARKETS):
        raise ValueError("A grade deve usar submercados conhecidos")
    if not set(pld["submercado"].unique()).issubset(set(markets)):
        raise ValueError("Existem submercados do PLD fora da grade")
    grid = pd.MultiIndex.from_product(
        [issue_days, offsets, range(24), markets],
        names=["issue_day", "target_day_offset", "hora_alvo", "submercado"],
    ).to_frame(index=False)
    grid["issue_time"] = grid["issue_day"] + pd.Timedelta(hours=issue_hour)
    grid["target_time"] = (
        grid["issue_day"]
        + pd.to_timedelta(grid["target_day_offset"], unit="D")
        + pd.to_timedelta(grid["hora_alvo"], unit="h")
    )
    grid["horizon"] = (
        (grid["target_time"] - grid["issue_time"]) / pd.Timedelta(hours=1)
    ).astype("int64")
    if (grid["horizon"] < 0).any():
        raise ValueError("Existem alvos anteriores à emissão")

    lookup = pld[["instante", "submercado", "pld_horario"]].rename(
        columns={"instante": "target_time", "pld_horario": "target_pld"}
    )
    result = grid.merge(
        lookup, on=["target_time", "submercado"], how="left", validate="many_to_one",
    )
    if len(result) != len(grid):
        raise ValueError("A consulta do alvo alterou a grade horária")
    result = result[["issue_time", "target_time", "submercado", "horizon", "target_pld"]]
    validate_unique_keys(result, ["issue_time", "target_time", "submercado"], "alvos horários")
    result = sort_dataframe(result, ["issue_time", "target_time", "submercado"])
    print("Alvos horários ausentes na publicação:", result["target_pld"].isna().sum())
    if save:
        save_parquet(result, root / "data" / "processed" / "pld_horario_alvos.parquet")
    return result


