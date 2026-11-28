"""Regressão determinística do fluxo horário antes da reestruturação.

As entradas deste teste são recortes históricos congelados. Portanto, uma
atualização normal dos arquivos em ``data/raw`` ou ``data/interim`` não altera
o resultado esperado.
"""

import hashlib
import json
from pathlib import Path

import pandas as pd
from pandas.testing import assert_frame_equal

from pld_forecast.data.integration import prepare_multi_horizon_targets
from pld_forecast.features.engine import create_hourly_features


FIXTURES = Path(__file__).parent / "fixtures"
BASELINE_V1 = FIXTURES / "hourly_baseline_v1"
BASELINE_V2 = FIXTURES / "hourly_baseline_v2"


def _sha256_file(path: Path) -> str:
    """Calcula o hash binário de um arquivo congelado."""
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _semantic_fingerprint(dataframe: pd.DataFrame, keys: list[str]) -> str:
    """Resume valores e tipos sem depender dos bytes internos do Parquet."""
    ordered = dataframe.sort_values(keys).reset_index(drop=True)
    row_hashes = pd.util.hash_pandas_object(
        ordered,
        index=False,
        categorize=True,
    ).to_numpy()
    return hashlib.sha256(row_hashes.tobytes()).hexdigest()


def _load_manifest(directory: Path) -> dict:
    return json.loads((directory / "manifest.json").read_text(encoding="utf-8"))


def test_fixture_congelada_corresponde_ao_manifesto():
    """Detecta alterações acidentais nos arquivos que formam o baseline v1."""
    manifest = _load_manifest(BASELINE_V1)

    for filename, expected in manifest["files"].items():
        path = BASELINE_V1 / filename
        dataframe = pd.read_parquet(path)

        assert path.exists()
        assert _sha256_file(path) == expected["sha256"]
        assert len(dataframe) == expected["rows"]
        assert dataframe.columns.tolist() == expected["columns"]
        assert {
            column: str(dtype)
            for column, dtype in dataframe.dtypes.items()
        } == expected["dtypes"]
        assert _semantic_fingerprint(
            dataframe,
            expected["keys"],
        ) == expected["semantic_fingerprint"]


def test_fixture_v2_corresponde_ao_manifesto():
    """Protege a saída da nova política sem substituir o baseline v1."""
    manifest = _load_manifest(BASELINE_V2)
    expected = manifest["files"]["features_expected.parquet"]
    path = BASELINE_V2 / "features_expected.parquet"
    dataframe = pd.read_parquet(path)

    assert manifest["baseline_version"] == 2
    assert _sha256_file(path) == expected["sha256"]
    assert len(dataframe) == expected["rows"]
    assert dataframe.columns.tolist() == expected["columns"]
    assert {column: str(dtype) for column, dtype in dataframe.dtypes.items()} == (
        expected["dtypes"]
    )
    assert _semantic_fingerprint(dataframe, expected["keys"]) == (
        expected["semantic_fingerprint"]
    )


def _generate_current_features() -> tuple[pd.DataFrame, pd.DataFrame]:
    """Executa as funções de produção sobre as entradas congeladas da v1."""
    pld = pd.read_parquet(BASELINE_V1 / "pld_horario.parquet")
    balanco = pd.read_parquet(BASELINE_V1 / "balanco_horario.parquet")
    ear = pd.read_parquet(BASELINE_V1 / "ear.parquet")
    ena = pd.read_parquet(BASELINE_V1 / "ena.parquet")
    expected_targets = pd.read_parquet(
        BASELINE_V1 / "targets_expected.parquet"
    )

    generated_targets = prepare_multi_horizon_targets(pld=pld, save=False)
    generated_targets = generated_targets.loc[
        generated_targets["target_time"].between(
            expected_targets["target_time"].min(),
            expected_targets["target_time"].max(),
        )
    ].reset_index(drop=True)

    generated_features = create_hourly_features(
        targets=generated_targets,
        pld=pld,
        ear=ear,
        ena=ena,
        balanco_horario=balanco,
        ons_lag_days=2,
        save=False,
    )

    # O gerador mantém ``object`` em memória, enquanto o round-trip Parquet
    # devolve o mesmo texto como ``string``. Normalizamos somente essa
    # representação para comparar valores e estrutura científica.
    generated_targets["submercado"] = generated_targets["submercado"].astype(
        expected_targets["submercado"].dtype
    )

    return generated_targets, generated_features


def test_pipeline_horaria_reproduz_baseline_v2():
    """Compara a produção atual com a saída congelada após a correção do PLD."""
    generated_targets, generated_features = _generate_current_features()
    expected_targets = pd.read_parquet(BASELINE_V1 / "targets_expected.parquet")
    expected_features = pd.read_parquet(BASELINE_V2 / "features_expected.parquet")

    assert_frame_equal(generated_targets, expected_targets, check_exact=True)
    assert_frame_equal(generated_features, expected_features, check_exact=True)
    assert generated_features["pld_horario_lag_24h"].isna().sum() == 0


def test_diferenca_v1_v2_fica_restrita_ao_pld_documentado():
    """Garante que a revisão não alterou calendário, alvos nem dados do ONS."""
    old = pd.read_parquet(BASELINE_V1 / "features_expected.parquet")
    new = pd.read_parquet(BASELINE_V2 / "features_expected.parquet")
    manifest = _load_manifest(BASELINE_V2)["comparison_to_v1"]

    non_pld_columns = [
        column for column in old.columns if not column.startswith("pld_horario_")
    ]
    assert_frame_equal(old[non_pld_columns], new[non_pld_columns], check_exact=True)

    changed = {}
    for column in old.columns:
        equal = old[column].eq(new[column]) | (
            old[column].isna() & new[column].isna()
        )
        if not equal.all():
            changed[column] = int((~equal).sum())

    assert changed == manifest["changed_cells_by_column"]
    assert old["pld_horario_lag_24h"].isna().sum() == 308
    assert new["pld_horario_lag_24h"].isna().sum() == 0
