# Integração horária e alvos multi-horizonte

A integração atual trata exclusivamente o PLD horário. O fluxo de PLD médio
D+1 foi removido na Etapa 1.

Execute:

```powershell
pld integrate
```

Esse comando sempre gera `pld_horario_alvos.parquet`. Para gerar também o
integrado contemporâneo de diagnóstico, execute:

```powershell
pld integrate --diagnostics
```

Sem `--diagnostics`, o arquivo integrado não é atualizado. Se ele já existir,
pode representar uma execução anterior; a CLI avisa isso explicitamente.

## Artefato integrado de diagnóstico

`integrate_hourly_datasets()` usa o PLD como tabela principal e anexa:

- balanço energético pela chave `instante + submercado`;
- EAR pela chave `data + submercado`;
- ENA pela chave `data + submercado`.

A junção é à esquerda, portanto nenhuma linha de PLD é criada ou removida.
Antes de cada merge são validadas chaves, tipos, duplicatas e conflitos de
nomes.

A saída opcional é:

```text
data/processed/pld_horario_integrado.parquet
```

Esse arquivo contém medições contemporâneas e serve para cobertura e
diagnóstico. Ele não é usado diretamente para treinar modelos. A engenharia de
features consulta novamente as fontes respeitando `issue_time`.

A carga diária não participa da integração. A carga horária vem de
`carga_balanco_mwmed`.

## Construção dos alvos

`prepare_multi_horizon_targets()` cria uma grade longa:

| Coluna | Significado |
| --- | --- |
| `issue_time` | instante de emissão |
| `target_time` | hora prevista |
| `submercado` | destino da previsão |
| `horizon` | antecedência em horas |
| `target_pld` | PLD realizado em R$/MWh |

No cenário padrão:

```text
issue_time = 12h de D-1
target_time = 00h a 23h de D
horizon = 12 a 35
```

O alvo é encontrado por `target_time + submercado`, nunca pela posição da
linha. Se uma hora não existir na publicação, `target_pld` permanece nulo.

A saída é:

```text
data/processed/pld_horario_alvos.parquet
```

## Validações

A função rejeita:

- hora de emissão fora de 0–23;
- horizonte negativo;
- submercado desconhecido;
- chave horária duplicada;
- instante sem tipo de data;
- configuração do próprio dia com emissão diferente de 00h.

Também confirma:

```text
target_time = issue_time + horizon
```

## D+2 e D+3

O gerador continua aceitando múltiplos dias:

```powershell
pld integrate --days-ahead 3
```

Essa capacidade foi preservada, mas o primeiro protocolo científico usa apenas
D+1. Ampliar o horizonte exigirá autorização posterior.

## Teste congelado

`tests/test_baseline_hourly.py` chama diretamente
`prepare_multi_horizon_targets()` com PLD congelado, filtra o período de
referência e compara o DataFrame gerado com `targets_expected.parquet` usando
igualdade exata.

[Voltar ao README](../README.md)
