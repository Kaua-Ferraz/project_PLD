# Baseline reproduzível anterior à reestruturação

Baseline registrado em **20/11/2026**, antes da reestruturação voltada a
Transfer Learning entre submercados. Esta etapa não modificou módulos de
produção, regras temporais, dados brutos ou código legado.

## Ambiente

| Item | Valor |
| --- | --- |
| Commit de origem | `e4c727d0093307529660ea5634db9c6defd22276` |
| Python | 3.14.7 |
| NumPy | 2.5.4 |
| Pandas | 3.0.6 |
| PyArrow | 26.0.0 |
| Pytest | 9.1.1 |
| SHA-256 de `requirements.txt` | `61be0213cb7b2b2c2d31becaf46e656d25edf0bfdc53ab08154bc1e9659fd36f` |
| SHA-256 de `pyproject.toml` | `8e7815643a5c52c2f54704c2cd9132a5f144f80abcdb46f8ab09a388006c6bae` |

`git status --short` apresentou `fatal: this operation must be run in a work
tree`, embora `git rev-parse --is-inside-work-tree` tenha retornado `true`.
Para verificar o estado sem alterar o repositório foram usados
`git ls-files -m`, `git diff --cached --name-only` e
`git ls-files --others --exclude-standard`. Antes da Etapa 0 não havia arquivos
modificados, staged ou não rastreados.

## Testes antes do baseline

A suíte original continha 83 testes. A execução foi dividida em grupos porque
o executor do Codex interrompe a execução única depois que um teste usa
`monkeypatch.chdir()` e tenta retornar ao diretório em `Documents`.

Resultado agregado:

| Grupo | Resultado |
| --- | ---: |
| automação, CKAN e CLI | 31 aprovados |
| consolidação | 9 aprovados, 1 falhou |
| pipeline, features e integração horária | 37 aprovados |
| diagnósticos e integração diária | 5 aprovados |
| **Total original** | **82 aprovados, 1 falhou** |

A falha foi `test_consolidacao_balanco`. Não é uma falha de cálculo da função:
os CSVs brutos do balanço já alcançavam **18/11/2026**, enquanto
`balanco_energia.parquet` terminava em **21/10/2026**. O teste compara a
quantidade atual dos CSVs com um Parquet ainda não reprocessado:

| Artefato | Última data | Registros esperados/observados |
| --- | --- | ---: |
| CSVs horários sem SIN | 18/11/2026 23:00 | 206.208 |
| Balanço diário esperado | 18/11/2026 | 8.592 |
| Balanço diário existente | 21/10/2026 | 8.480 |

Nenhum `transform` foi executado para ocultar essa diferença. Ela demonstra por
que um teste de regressão não deve depender de arquivos que continuam recebendo
atualizações normais.

## Artefatos locais observados

Estes hashes registram o estado dos Parquets locais em 20/11/2026. Eles são uma
evidência de auditoria, não a entrada do novo teste determinístico.

| Artefato | Dimensão | Período final | SHA-256 | Fingerprint semântico |
| --- | ---: | --- | --- | --- |
| PLD horário | 203.712 × 5 | 23/10/2026 23:00 | `d23d6974753e7bef268b75fab3bb02d6ca1b859b1d61f26bedc1f72ab09a4957` | `269cf9eaeeb491dc0b4fd9d08aa0acd1f2d209ce342f4ecb0c5df0743f967f60` |
| Balanço horário | 203.520 × 8 | 21/10/2026 23:00 | `282ed1e559eec17282802a8aa42b678b5651492bd0bf42e581308ad4b890452e` | `6870ff7dc8a10d100454a8284325e25c9fdabd8c76ae61eccda119be7de90611` |
| EAR | 8.480 × 5 | 21/10/2026 | `1d215e333ea808459275bc5778db9c2ef334a21cb032e4909d74d68faa352589` | `fa5a36e7368788e09f2ed88e95c6fb1b31c398700da157181919d217d4bc4be7` |
| ENA | 8.480 × 6 | 21/10/2026 | `d836474d93d65dcd974051aafb203615411be2244eea89aab2f61795a7af2a25` | `e12e3b7abb07a631503b4ebd1826acea4762bf1034bf84aeb3ec8f437637ea61` |
| Alvos horários | 203.712 × 5 | 23/10/2026 23:00 | `99b5897a491364ae824be03ec75fdbf0a5ac2d451caebb5936714bb1e1e6d42b` | `fa39bbb927380b868366dd64b56ebdfc9e3e6499f8abc2427f920cd38baa5f10` |
| Features horárias | 203.712 × 45 | 23/10/2026 23:00 | `3eaa6b3615b929f9bd6351de20136610568d1499ac04ddacf96dcccf8f15bb7d` | `772805da8bb6b35ac93ec0fa432f368a6f3c7ba67edbe682879bfe6be9ed46fd` |

Todos esses artefatos tinham zero duplicatas em suas chaves. PLD, balanço,
EAR, ENA e alvos não tinham valores nulos. O arquivo de features possuía
192.888 células nulas, incluindo 93.420 valores de
`pld_horario_lag_24h` e suas 93.420 referências temporais.

Esses nulos do lag de 24 horas registram apenas o comportamento anterior à
reestruturação. Eles não significam que o PLD estava realmente indisponível. A
regra de publicação antecipada da CCEE será tratada e comparada separadamente
na Etapa 2.

## Fixture histórica congelada

A regressão usa `tests/fixtures/hourly_baseline_v1/`, não os Parquets vivos.

- fontes: 16/11/2024 00:00 a 02/12/2024 23:00;
- alvos: 26/11/2024 00:00 a 02/12/2024 23:00;
- quatro submercados;
- 1.632 observações horárias por fonte horária;
- 672 alvos H+12 a H+35;
- 120 horas acopladas e 48 desacopladas;
- spread máximo de R$ 390,65/MWh;
- histórico suficiente para janelas de até 168 horas.

| Arquivo congelado | Linhas | SHA-256 | Fingerprint semântico |
| --- | ---: | --- | --- |
| `pld_horario.parquet` | 1.632 | `7c2ca6457d060f062dd60a1cdd36a3c2b251cf7665b636bec3f1f940c251b75b` | `75f4e370b60b946bc7732c167d0646f234ead2142c7f9a17bfc5a21df675ade3` |
| `balanco_horario.parquet` | 1.632 | `d5b83f6349b41406fa353c2345147f0010630ff3706c889de39180abc17ecd98` | `4a2e085326133c2ad0e7229d31f6e197c46717fd92ece85b3cdefcadda571b3b` |
| `ear.parquet` | 68 | `c12e898db9e7823d69ab68889b439f233a054fbad89be5768f73297de654b165` | `2ec7821bb243280834910698e9872d27cf0510f4805bff57edf34968f76d7f5a` |
| `ena.parquet` | 68 | `17cc8b312a14856a9edb519d6195e0d0bcec26e9a5e12c27354ea334827bcbaa` | `092b2584b528cdfe363db8c5957e087b412b759ae3c1a15fcb6b5c12de832b0d` |
| `targets_expected.parquet` | 672 | `b89b408a712d2463deb3a0636e5d8cbaa9362690ef152cf6ca382f27f2a8f24c` | `a811878ebb59c2a8293360b8faa8ea0cb42cd72652759543cf279e3dc8084dc4` |
| `features_expected.parquet` | 672 | `a258b40ed54db875024212f398a1532cca62eccbcdeaa8f7f56a4d146722e1c8` | `a90ddcfd8f5c0b3fb3b59b87a9586579e01203eb066e96bf98c30f5f85190e8e` |

O fingerprint semântico ordena o DataFrame pelas chaves, calcula
`pandas.util.hash_pandas_object()` por linha e aplica SHA-256 aos hashes. Assim,
uma diferença nos bytes internos do Parquet pode ser distinguida de uma mudança
nos valores tabulares.

O manifesto registra também esquema, tipos, chaves e contagens de nulos de cada
arquivo.

## Teste de regressão

`tests/test_baseline_hourly.py` faz duas verificações:

1. confirma que os arquivos congelados continuam iguais ao manifesto;
2. executa `prepare_multi_horizon_targets()` e `create_hourly_features()` sobre
   as entradas congeladas e compara as saídas, com igualdade exata, aos
   resultados esperados.

O teste registra explicitamente os 308 valores ausentes do lag de 24 horas no
recorte. A correção intencional da disponibilidade foi registrada separadamente
na v2; todos os arquivos e hashes da v1 foram preservados.

Comando isolado:

```powershell
python -m pytest tests/test_baseline_hourly.py -q
```

Resultado inicial da v1:

```text
2 passed
```

Depois da inclusão dos dois testes determinísticos, a coleção passou de 83
para 85 testes. A validação final, novamente dividida nos mesmos grupos,
resultou em **84 aprovados e a mesma falha preexistente** na comparação entre
os CSVs atualizados e o Parquet diário desatualizado do balanço. Os dois testes
do baseline passaram; nenhuma nova falha foi introduzida.

## Baseline v2 da disponibilidade do PLD

`tests/fixtures/hourly_baseline_v2/` reutiliza as entradas congeladas da v1 e
armazena a nova saída esperada. Isso evita confundir uma mudança deliberada na
regra do PLD com atualizações normais dos portais.

| Artefato v2 | Linhas | SHA-256 | Fingerprint semântico |
| --- | ---: | --- | --- |
| `features_expected.parquet` | 672 | `a96e0a0203169360335579f5f868b8bc034fa58ca3c95b3c358ac912a4a93d1e` | `ac8916df178d356e48049f19afaa320082cd16e57250761b9f774820570bde08` |

Diferenças exatas em relação à v1:

- 308 valores e 308 referências de `pld_horario_lag_24h` foram recuperados;
- 312 valores de `pld_horario_ultimo` mudaram;
- as 672 referências de `pld_horario_ultimo` passaram da última hora anterior
  à emissão para a última hora de vigência que já deveria estar publicada;
- as 29 colunas não relacionadas ao PLD permaneceram idênticas;
- nenhuma ausência nova foi criada.

O arquivo v2 tem **zero** ausências no lag de 24h. A suíte de regressão agora
preserva a v1, reproduz a v2 com as funções de produção e compara a diferença
entre ambas com as contagens registradas no manifesto.

## Limites deste baseline

- Ele descreve o comportamento atual; não aprova cientificamente todas as
  regras atuais.
- Não comprova disponibilidade histórica que nunca foi registrada por
  snapshot.
- Não atualiza os Parquets derivados que estavam defasados em relação aos CSVs.
- Não inicia limpeza do legado, correção temporal ou modelagem.
