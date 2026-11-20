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

A regra atual do lag de 24 horas faz parte do baseline v1. Ela ainda trata
`reference_time > issue_time` de maneira conservadora quando não há metadado
individual. Isso não será corrigido na Etapa 1. A Etapa 2 distinguirá hora de
vigência e hora de publicação da CCEE.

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
usam a hipótese conservadora D-2. Essa regra permanece inalterada até a Etapa 2.

## Ausências

A engenharia de features:

- não executa `fillna(0)`;
- não interpola;
- não remove linhas;
- classifica causas no arquivo
  `pld_horario_features_diagnostico.parquet`.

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
registra 308 ausências atuais no lag de 24 horas, sem afirmar que essa regra é
cientificamente correta.

## Limitação de revisão histórica

Os Parquets históricos consolidados não reconstroem todas as versões que
existiam em cada emissão passada. A hipótese D-2 reduz risco de vazamento em
fontes verificadas, mas não elimina viés de revisão.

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
