# Previsão horária do PLD entre submercados

Projeto de Iniciação Científica para investigar aprendizado compartilhado e
Transfer Learning entre os submercados NORTE, NORDESTE, SUDESTE e SUL.

O código implementado até esta etapa cuida de coleta auditável, limpeza,
consolidação, alvos multi-horizonte e features ex ante. Modelos ainda não foram
implementados.

## Cenário atual

A emissão padrão ocorre às 12h de D-1 e produz as 24 previsões de D:

```text
issue_time = 12h de D-1
target_time = cada hora de D
horizon = H+12 até H+35
```

A unidade do alvo é R$/MWh. Carga, gerações e intercâmbio permanecem horários;
EAR e ENA permanecem diárias. A identidade do submercado é preservada em todas
as linhas.

A defasagem D-2 do ONS e a regra atual do PLD são hipóteses explícitas da
pré-modelagem. A disponibilidade do PLD publicado antecipadamente será revista
em uma etapa separada; ela não foi alterada durante a limpeza do legado.

## Fontes preservadas

| Fonte | Dataset principal | Granularidade processada |
| --- | --- | --- |
| CCEE | PLD horário | hora e submercado |
| ONS | Balanço de energia por subsistema | hora e submercado |
| ONS | EAR por subsistema | dia e submercado |
| ONS | ENA por subsistema | dia e submercado |

Os coletores de PLD médio diário e carga diária continuam preservados na
infraestrutura de aquisição, mas não fazem parte da pipeline científica horária.

## Instalação

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -e ".[dev]"
```

## Pipeline

### 1. Coletar

Carga histórica:

```powershell
pld collect historical --snapshot
```

Atualização diária:

```powershell
pld collect daily --snapshot
```

A coleta preserva arquivos atuais, backups, manifesto, hashes e snapshots.
Consulte [docs/coleta_dados.md](docs/coleta_dados.md) e
[docs/automacao_coleta.md](docs/automacao_coleta.md).

### 2. Transformar

```powershell
pld transform
```

Cria:

- `data/interim/pld_horario.parquet`;
- `data/interim/balanco_energia_horario.parquet`;
- `data/interim/ear.parquet`;
- `data/interim/ena.parquet`.

A transformação valida tipos, submercados, duplicatas, conflitos, sequência
horária e dias ausentes. Nenhum valor suspeito é corrigido silenciosamente.

### 3. Integrar e construir alvos

```powershell
pld integrate
```

Cria `data/processed/pld_horario_alvos.parquet`, com
  `issue_time`, `target_time`, `submercado`, `horizon` e `target_pld`.

Para atualizar também `data/processed/pld_horario_integrado.parquet`, usado
somente para diagnóstico, execute `pld integrate --diagnostics`. Sem essa opção,
o comando avisa que o integrado não foi atualizado; um arquivo preexistente
pode corresponder a uma execução anterior.

O integrado contemporâneo não é usado diretamente como matriz de treinamento.
As features consultam novamente cada fonte pelas regras de disponibilidade.

A função de alvos continua capaz de representar D+2 e D+3, mas o protocolo
científico inicial permanece restrito a D+1.

### 4. Criar features

```powershell
pld features
```

Cria `data/processed/pld_horario_features.parquet`.
Para atualizar também `data/processed/pld_horario_features_diagnostico.parquet`,
execute `pld features --diagnostics`. Sem a opção, a CLI avisa que um relatório
existente pode estar desatualizado; ele não é removido.

As features incluem calendário, histórico do PLD, carga, gerações,
intercâmbio, EAR e ENA. Colunas `_reference_time` permitem auditar a origem
temporal dos valores. Nenhum `fillna()` ou `dropna()` é aplicado.

### 5. Testar

```powershell
python -m pytest -q
```

O baseline congelado pode ser validado isoladamente:

```powershell
python -m pytest tests\test_baseline_hourly.py -q
```

Ele usa recortes históricos versionados, preserva a referência v1, executa as
funções reais de produção com `save=False` e compara o resultado atual com a
v2 da disponibilidade do PLD. Atualizações normais dos portais não alteram
esse teste.

## Estrutura principal

```text
src/pld_forecast/
├── collectors/     # CKAN, CCEE, ONS, validação e snapshots
├── data/           # limpeza, consolidação, integração e disponibilidade
├── features/       # preço, calendário, operação, hidrologia e orquestração
├── automation.py   # execução prospectiva no Windows
├── cli.py          # comando pld
└── config.py       # cenário e parâmetros temporais

tests/
├── fixtures/hourly_baseline_v1/
├── fixtures/hourly_baseline_v2/
└── test_baseline_hourly.py
```

A antiga previsão de PLD médio diário, seu merge D+1 e suas features foram
removidos. O histórico Git continua sendo a referência recuperável desse fluxo;
não foi criado um pacote `legacy` permanente.

## Documentação

- [Coleta](docs/coleta_dados.md)
- [Automação prospectiva](docs/automacao_coleta.md)
- [Limpeza e transformação](docs/limpeza_transformacao.md)
- [Integração horária](docs/integracao_dados.md)
- [Pré-modelagem](docs/pre_modelagem.md)
- [Protocolo temporal](docs/protocolo_temporal.md)
- [Baseline anterior à reestruturação](docs/baseline_reestruturacao.md)

## Próximas etapas autorizadas separadamente

1. consolidar o contrato experimental;
2. criar releases imutáveis;
3. somente depois implementar modelos independentes, compartilhados e por
   Transfer Learning.

Concept Drift, GNNs e treinamento de modelos não fazem parte da etapa atual.
