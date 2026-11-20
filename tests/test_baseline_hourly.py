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


FIXTURE_DIRECTORY = Path(__file__).parent / "fixtures" / "hourly_baseline_v1"
MANIFEST_PATH = FIXTURE_DIRECTORY / "manifest.json"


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


def _load_manifest() -> dict:
    return json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))


def test_fixture_congelada_corresponde_ao_manifesto():
    """Detecta alterações acidentais nos arquivos que formam o baseline v1."""
    manifest = _load_manifest()

    for filename, expected in manifest["files"].items():
        path = FIXTURE_DIRECTORY / filename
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


def test_pipeline_horaria_reproduz_baseline_v1():
    """Compara alvos e features atuais com as saídas congeladas da Etapa 0."""
    pld = pd.read_parquet(FIXTURE_DIRECTORY / "pld_horario.parquet")
    balanco = pd.read_parquet(FIXTURE_DIRECTORY / "balanco_horario.parquet")
    ear = pd.read_parquet(FIXTURE_DIRECTORY / "ear.parquet")
    ena = pd.read_parquet(FIXTURE_DIRECTORY / "ena.parquet")
    expected_targets = pd.read_parquet(
        FIXTURE_DIRECTORY / "targets_expected.parquet"
    )
    expected_features = pd.read_parquet(
        FIXTURE_DIRECTORY / "features_expected.parquet"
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

    assert_frame_equal(generated_targets, expected_targets, check_exact=True)
    assert_frame_equal(generated_features, expected_features, check_exact=True)

    # Este número registra o comportamento anterior à revisão da regra do PLD.
    # Ele não afirma que os 308 valores estavam realmente indisponíveis.
    assert generated_features["pld_horario_lag_24h"].isna().sum() == 308
