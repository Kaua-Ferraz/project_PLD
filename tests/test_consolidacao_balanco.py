import pandas as pd
import pytest

from pld_forecast.data.clean import clean_balanco_horario


def _criar_balanco_horario(datas: list[str]) -> pd.DataFrame:
    """Cria dados horários mínimos para testar regras da limpeza."""
    nomes = {
        "N": "NORTE",
        "NE": "NORDESTE",
        "S": "SUL",
        "SE": "SUDESTE/CENTRO-OESTE",
    }
    linhas = []

    for data in datas:
        for codigo, nome in nomes.items():
            for hora in range(24):
                linhas.append({
                    "id_subsistema": codigo,
                    "nom_subsistema": nome,
                    "din_instante": f"{data} {hora:02d}:00:00",
                    "val_gerhidraulica": 100.0,
                    "val_gertermica": 20.0,
                    "val_gereolica": 10.0,
                    "val_gersolar": 5.0,
                    "val_carga": 120.0,
                    "val_intercambio": -15.0 if codigo == "S" else 15.0,
                })

    return pd.DataFrame(linhas)


def test_clean_balanco_rejeita_horario_fora_da_hora():
    """Ter 24 linhas não basta se uma delas não representar a hora exata."""
    df = _criar_balanco_horario(["2021-01-01"])
    df.loc[0, "din_instante"] = "2021-01-01 00:30:00"

    with pytest.raises(ValueError, match="início exato da hora"):
        clean_balanco_horario(df)


def test_clean_balanco_rejeita_dia_inteiro_ausente():
    """Detecta uma data ausente mesmo quando os outros dias têm 24 horas."""
    df = _criar_balanco_horario([
        "2021-01-01",
        "2021-01-03",
    ])

    with pytest.raises(ValueError, match="dias inteiros ausentes"):
        clean_balanco_horario(df)


def test_clean_balanco_horario_preserva_as_24_horas_e_o_sinal():
    bruto = _criar_balanco_horario(["2021-01-01"])
    horario = clean_balanco_horario(bruto)

    assert len(horario) == 24 * 4
    assert not horario.duplicated(subset=["instante", "submercado"]).any()
    assert str(horario["submercado"].dtype) == "string"
    assert (horario.loc[
        horario["submercado"] == "SUL", "intercambio_mwmed"
    ] == -15.0).all()


def test_balanco_horario_consolida_copia_identica_e_bloqueia_conflito():
    bruto = _criar_balanco_horario(["2021-01-01"])
    duplicado = pd.concat([bruto, bruto.iloc[[0]]], ignore_index=True)
    assert len(clean_balanco_horario(duplicado)) == 96

    duplicado.loc[len(duplicado) - 1, "val_carga"] = 999.0
    with pytest.raises(ValueError, match="valores conflitantes"):
        clean_balanco_horario(duplicado)
