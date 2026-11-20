# Limpeza e transformação da pipeline horária

A transformação converte os CSVs anuais em quatro Parquets usados pela pesquisa:

| Fonte | Função | Saída |
| --- | --- | --- |
| PLD horário | `read_pld_horario()` | `pld_horario.parquet` |
| Balanço horário | `read_balanco_horario()` | `balanco_energia_horario.parquet` |
| EAR diária | `read_ear()` | `ear.parquet` |
| ENA diária | `read_ena()` | `ena.parquet` |

Execute:

```powershell
pld transform
```

## Etapas comuns

`process_csv_dataset()`:

1. encontra os CSVs;
2. lê cada arquivo;
3. chama a limpeza específica;
4. concatena os anos;
5. remove somente duplicatas idênticas;
6. interrompe diante de conflitos;
7. ordena pelas chaves;
8. grava o Parquet sem índice.

Uma chave repetida com valores diferentes não é escolhida automaticamente.

## PLD horário

`clean_pld_horario()` produz:

| Coluna | Significado |
| --- | --- |
| `instante` | hora de vigência do PLD |
| `data` | dia de vigência |
| `hora` | hora local de 0 a 23 |
| `submercado` | NORTE, NORDESTE, SUDESTE ou SUL |
| `pld_horario` | preço em R$/MWh |

A chave é `instante + submercado`. A função valida datas, períodos comerciais,
submercados, valores finitos, preços não negativos, duplicatas e conflitos.

O instante de vigência não é necessariamente o instante de publicação. Essa
diferença será tratada na etapa específica de disponibilidade temporal; a
limpeza não tenta inferi-la.

## Balanço energético horário

`clean_balanco_horario()` mantém:

| Coluna | Unidade |
| --- | --- |
| `geracao_hidraulica_mwmed` | MW médios |
| `geracao_termica_mwmed` | MW médios |
| `geracao_eolica_mwmed` | MW médios |
| `geracao_solar_mwmed` | MW médios |
| `carga_balanco_mwmed` | MW médios |
| `intercambio_mwmed` | MW médios, com sinal |

A função:

- valida código e nome dos subsistemas;
- remove o agregado SIN;
- exige os quatro submercados;
- exige instante no início exato da hora;
- exige 24 registros e a sequência 00–23 por dia e submercado;
- detecta dias inteiros ausentes;
- preserva gerações negativas para investigação, emitindo aviso;
- rejeita carga negativa;
- preserva intercâmbio positivo e negativo.

O sinal do intercâmbio não é convertido com `abs()`.

A média diária do balanço foi removida porque não participa mais da pesquisa
horária. A carga principal vem de `carga_balanco_mwmed`.

## EAR diária

`clean_ear()` preserva três grandezas diferentes:

| Coluna | Unidade |
| --- | --- |
| `ear_max_mwmes` | MWmês |
| `ear_mwmes` | MWmês |
| `ear_percentual` | % |

EAR absoluta e percentual não são substitutas. A primeira representa energia
armazenada; a segunda contextualiza essa energia em relação à capacidade.

## ENA diária

`clean_ena()` preserva:

| Coluna | Unidade |
| --- | --- |
| `ena_bruta_mwmed` | MW médios |
| `ena_bruta_percentual_mlt` | % da MLT |
| `ena_armazenavel_mwmed` | MW médios |
| `ena_armazenavel_percentual_mlt` | % da MLT |

Valores absolutos mostram a afluência física. Percentuais da MLT mostram quão
seco ou úmido o período está em relação ao histórico esperado.

## O que foi removido

A Etapa 1 retirou:

- limpeza e consolidação do PLD médio diário;
- limpeza e consolidação da carga diária independente;
- agregação diária do balanço;
- wrappers antigos em `src/clean.py` e `src/transform.py`.

Os coletores dessas fontes continuam preservados. A remoção afeta somente a
pipeline de preparação usada pela pesquisa.

## Testes

Os testes do balanço usam exemplos sintéticos para validar horas, dias,
duplicatas, conflitos e sinal. O baseline v1 executa as funções de produção
sobre recortes históricos congelados, evitando depender da atualização diária
dos portais.

[Voltar ao README](../README.md)
