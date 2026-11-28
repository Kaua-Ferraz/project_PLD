# Pré-modelagem horária e disponibilidade temporal

`pld features` cria o dataset horário ex ante:

```text
data/processed/pld_horario_features.parquet
```

Cada linha preserva:

```text
issue_time
target_time
horizon
submercado
target_pld
```

Nenhum modelo é treinado nesta etapa.

## Componentes

### Calendário

`calendar.py` acrescenta:

- hora-alvo;
- seno e cosseno da hora;
- dia da semana;
- fim de semana;
- mês;
- período hidrológico convencional.

São informações conhecidas antes da emissão.

### Histórico do preço

`price.py` acrescenta:

- último PLD considerado disponível;
- lags de 24h, 48h e 168h;
- média, desvio e contagem em janelas de 24h e 168h;
- referências temporais usadas em cada consulta.

A Etapa 2 passou a distinguir hora de vigência e hora de publicação do PLD.
Quando existe, `publication_time` é a evidência prioritária. Depois vêm um
snapshot coletado até a emissão, a hipótese histórica do limite de 20h de D-1
e, por fim, o estado desconhecido. O lag continua sendo
`target_time - 24h`; somente sua validação de disponibilidade foi corrigida.

### Operação horária

`load_gen.py` consulta somente o balanço energético horário:

- geração hidráulica;
- geração térmica;
- geração eólica;
- geração solar;
- carga;
- intercâmbio com sinal.

A carga diária independente e a média diária do balanço foram removidas da
pipeline para evitar redundância.

### Hidrologia

`hydrology.py` consulta EAR e ENA diárias sem substituir valores absolutos por
percentuais.

Na ausência de evidência histórica de publicação, as fontes verificadas do ONS
usam a hipótese conservadora D-2. Essa regra permaneceu inalterada nesta
subetapa da Etapa 2.

## Ausências

A engenharia de features:

- não executa `fillna(0)`;
- não interpola;
- não remove linhas;
- pode classificar causas no arquivo
  `pld_horario_features_diagnostico.parquet` com
  `pld features --diagnostics`.

Sem `--diagnostics`, somente as features são atualizadas. Um relatório antigo
permanece no disco e pode estar desatualizado; a CLI informa isso.

Entre os motivos estão:

- início da série;
- lacuna histórica;
- ausência original;
- fim ainda não publicado;
- indisponibilidade na emissão;
- amostra insuficiente para desvio.

## Divisão temporal atual

A marcação existente é:

| Conjunto | Período |
| --- | --- |
| treino | até 31/12/2024 |
| validação | 2025 |
| teste | desde 01/01/2026 |

Treino será usado para ajuste. Validação poderá e deverá orientar seleção de
modelos, hiperparâmetros e early stopping. Teste ficará reservado à avaliação
final. O contrato científico detalhado será consolidado em etapa posterior.

## Baseline v1

A fixture congelada contém:

- fontes de 16/11/2024 a 02/12/2024;
- 672 alvos entre 26/11 e 02/12;
- quatro submercados;
- H+12 a H+35;
- horas acopladas e desacopladas.

O teste chama diretamente:

```python
prepare_multi_horizon_targets(...)
create_hourly_features(...)
```

As saídas são comparadas com igualdade exata aos Parquets esperados. O baseline
registra 308 ausências no lag de 24 horas, sem afirmar que essa regra era
cientificamente correta. Ele foi preservado sem alterações.

## Baseline v2 — disponibilidade do PLD

O baseline v2 usa exatamente as mesmas entradas congeladas e os mesmos 672
alvos da v1. Somente a saída de features foi congelada novamente após a
correção. A comparação exata encontrou:

| Coluna | Células diferentes entre v1 e v2 |
| --- | ---: |
| `pld_horario_ultimo` | 312 |
| `pld_horario_ultimo_reference_time` | 672 |
| `pld_horario_lag_24h` | 308 |
| `pld_horario_lag_24h_reference_time` | 308 |

As ausências de `pld_horario_lag_24h` caíram de **308 para 0**. As 29 colunas
que não começam por `pld_horario_` permaneceram exatamente iguais, incluindo
alvo, calendário, balanço, EAR, ENA e divisão temporal. Lags de 48h e 168h e
estatísticas móveis do PLD também não mudaram.

Fingerprint semântico das features:

- v1: `a90ddcfd8f5c0b3fb3b59b87a9586579e01203eb066e96bf98c30f5f85190e8e`;
- v2: `ac8916df178d356e48049f19afaa320082cd16e57250761b9f774820570bde08`.

## Limitação de revisão histórica

Os Parquets históricos consolidados não reconstroem todas as versões que
existiam em cada emissão passada. A hipótese D-2 reduz risco de vazamento nas
fontes verificadas do ONS, mas não elimina viés de revisão. Para o PLD, o corte
das 20h informa quando o preço deveria estar disponível, mas o valor
consolidado atual ainda pode incorporar revisão posterior à emissão original.

A coleta prospectiva com snapshots permitirá avaliar disponibilidade real para
as novas datas. Uma coleta posterior ao issue time não comprova disponibilidade
anterior.

## O que foi removido

A Etapa 1 eliminou:

- features para PLD médio diário;
- baseline diário `pld_d1`;
- união diária de PLD, carga, EAR, ENA e balanço;
- diagnósticos exclusivos desse fluxo;
- modos de compatibilidade com carga e balanço diários.

As regras horárias foram preservadas e comparadas com o baseline v1.

[Voltar ao README](../README.md)
