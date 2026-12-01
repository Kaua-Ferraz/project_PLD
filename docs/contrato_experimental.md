# Contrato experimental: catálogo e validação

O catálogo em
`src/pld_forecast/features/catalog.py` classifica as 45 colunas do baseline v2.
Ele não muda o cálculo das features, não seleciona linhas e não prepara modelos.

## Conjuntos iniciais

**F1 (12 colunas):** `pld_horario_ultimo`, os lags de PLD de 24h, 48h e
168h, médias e desvios móveis de 24h e 168h, `sin_hora_alvo`,
`cos_hora_alvo`, `dia_semana_alvo` e `mes_alvo`. Os nomes literais estão na
constante `F1` do catálogo.

**F2 (25 colunas):** as 12 colunas de F1 e as 13 medidas do ONS declaradas na
constante `ONS`: seis do balanço horário, três de EAR e quatro de ENA. A carga,
gerações e intercâmbio usam a mesma hora do alvo em D−2 da emissão; EAR e ENA
usam a observação diária de D−2. O catálogo não altera essa regra.

As colunas `hora_alvo`, `fim_de_semana_alvo`, `periodo_hidrologico` e as duas
contagens das janelas de PLD continuam classificadas como candidatas
(`feature`), mas não pertencem aos conjuntos F1/F2 aprovados inicialmente.

## Papéis

| Papel | Colunas |
| --- | --- |
| `feature` | F2 e as cinco candidatas adicionais acima |
| `target` | `target_pld` |
| `identifier` | `issue_time`, `target_time`, `submercado`, `horizon` |
| `audit` | As nove colunas `*_reference_time` do esquema atual |
| `split` | `conjunto_temporal` |
| `post_outcome_analysis` | Nenhuma coluna nesta etapa |

`target_pld` e os timestamps de auditoria nunca integram F1 ou F2.
`submercado` permanece identificador. Um futuro modelo compartilhado poderá
receber sua codificação categórica explícita na etapa de modelagem, sem tratá-lo
como número ordinal. `horizon` também permanece identificador da tarefa.

`classify_columns()` exige o esquema atual completo e rejeita colunas ausentes,
desconhecidas, duplicadas ou com mais de um papel. Se um futuro artefato incluir
novos metadados de publicação ou coleta, o catálogo deverá ser atualizado
explicitamente antes de aceitá-lo.

## Validação científica (Subetapa 4.2)

`validate_experiment_dataset(dataframe)` recebe o DataFrame de features e
interrompe a execução diante de esquema incorreto, tipos incompatíveis, chaves
duplicadas, submercados inesperados, horizonte fora de H+12..H+35, relação
incorreta entre emissão/alvo/horizonte ou split incompatível com o ano do alvo.
As mesmas colunas F1/F2 existem nos quatro submercados porque a tabela tem um
único esquema; valores ausentes de uma coluna em algum submercado são permitidos.

Para o PLD, a validação confere as referências dos lags e a hipótese histórica
de publicação antecipada (até 20h do dia anterior à vigência). Por isso, uma
referência posterior à emissão não é automaticamente vazamento. O próprio
período-alvo não pode ser usado como último PLD. As referências das janelas
móveis são conferidas como a hora de emissão, mas o DataFrame final não
contém a proveniência de cada valor que entrou nessas janelas.

Para o ONS, a validação confere D−2 da emissão: balanço na hora do alvo,
EAR e ENA na data diária. Um `*_reference_time` preenchido indica a **chave
solicitada**, não comprova que a linha da fonte exista. Portanto, valor `NaN`
com referência preenchida é permitido; valor presente sem referência é erro.
O validador não remove linhas, não preenche dados nem normaliza valores.

Este contrato cobre o esquema histórico atual, sem `publication_time` ou
`collection_time` no Parquet. Uma versão futura com essas evidências exigirá
ampliar explicitamente o catálogo e a validação. O histórico consolidado pode
conter revisões posteriores; o DataFrame final não comprova sozinho qual
versão de PLD ou ONS estava disponível em cada emissão. Os testes das funções
de produção com entradas congeladas continuam necessários para verificar o
cálculo completo das features.

## Seletores experimentais (Subetapa 4.3)

`src/pld_forecast/features/selection.py` recebe o DataFrame **completo** e o
valida antes de selecionar linhas. Os DataFrames devolvidos mantêm todas as
colunas e todos os `NaN`. Não são matrizes de entrada de modelos.

| Função | Treino devolvido | Avaliação devolvida |
| --- | --- | --- |
| `select_independent(data, destination, fraction, test_cutoff)` | `train`: somente o destino | `validation` e `test` do destino |
| `select_shared(data, destination, fraction, test_cutoff)` | `train`: outros três mercados completos e fração do destino | Mesmos `validation` e `test` do destino |
| `select_transfer(data, sources, destination, fraction, test_cutoff)` | `source_train` e `target_train` separados; `sources` aceita uma ou mais origens | Mesmos `validation` e `test` do destino |

O treino vai de 2021 a 2024, a validação usa 2025 e o teste usa somente linhas
de 2026 até `test_cutoff`, que deve ser uma data explícita de 2026. Nenhuma
observação do teste entra no treino ou na escolha das frações. A versão dos
dados ainda deverá ser registrada junto ao cutoff na futura etapa de release;
os seletores não produzem releases.

As frações permitidas são 10%, 25%, 50% e 100%. O cálculo usa os dias de alvo
distintos **presentes nas linhas de treino do destino** e arredonda para cima.
São escolhidos os últimos dias, terminando em 31/12/2024. Uma lacuna de dia
nesse trecho gera erro em vez de ser ignorada. Cada dia selecionado mantém
todas as horas que efetivamente existem, sem criar horas ausentes. As frações
são aninhadas; o destino selecionado é idêntico nas três estratégias. Uma
origem nunca inclui o destino e permanece restrita ao treino de 2021–2024.

`submercado` continua identificador, não variável numérica. Quando houver
modelos, a matriz de entrada deverá ser construída apenas com `F1` ou `F2` do
catálogo. Esta etapa não faz codificação, imputação ou normalização.

## Diagnósticos (Subetapa 4.4)

`src/pld_forecast/features/diagnostics.py` devolve DataFrames, sem salvar
arquivos ou alterar observações. As funções validam a base completa antes de
calcular as tabelas:

| Função | Resultado |
| --- | --- |
| `coverage_by_horizon(data)` | Observações, dias, primeiro e último alvo por split, submercado e horizonte |
| `missing_hours(data)` | Cada hora sem linha na grade diária do split, distinguindo hora isolada de dia inteiro ausente |
| `temporal_comparability(data)` | Horas presentes, comuns aos quatro mercados e ausentes perante a união dos mercados |
| `missing_values(data)` | `NaN` e percentual por coluna F2 ou alvo, submercado e split, em ordem decrescente de ausência |
| `missing_reasons(data)` | Motivos demonstráveis de ausência; os demais aparecem como `desconhecido` |
| `feature_set_coverage(data)` | Linhas completas e percentual completo em F1/F2 por submercado e split |
| `ons_incompleteness(data)` | Ausências de cada medida ONS entre linhas incompletas de F2 |
| `fraction_coverage(data, test_cutoff)` | Dias e linhas para as quatro frações e quatro destinos, conferindo igualdade entre as estratégias |

`missing_hours()` usa os dias entre o primeiro e o último alvo observado em
cada split, considerando os quatro submercados. Não infere dias anteriores ao
início nem posteriores ao fim. `temporal_comparability()` usa a união de horas
observadas; uma hora ausente nos quatro mercados aparece em `missing_hours()`,
mas não na diferença perante a união.

No esquema congelado atual, não existem metadados suficientes para afirmar se
um `NaN` decorre de lacuna na fonte ou indisponibilidade temporal. O único
motivo específico inferido da própria tabela é desvio móvel com contagem igual
a uma observação (`historico_insuficiente`). Os outros motivos são
`desconhecido`, inclusive para o alvo. Referência preenchida não prova que o
valor da fonte existe. Para investigar a causa, ainda são necessários os
arquivos de origem ou metadados de publicação/coleta.

As contagens de `ons_incompleteness()` **não são aditivas**: a mesma linha pode
ter mais de uma medida ONS ausente. `fraction_coverage()` exige cutoff explícito
de 2026 e usa os seletores aprovados; não aplica F1/F2 como matriz de modelo.

Os testes usam dados sintéticos e a fixture congelada. O Parquet histórico
local de features é anterior à política v2 do PLD e não representa a cobertura
atual; sua regeneração controlada será tratada separadamente.

## Decisões para subetapas futuras

- A versão dos dados será registrada com o cutoff do teste na futura release.
- Releases, modelos e tratamento de valores ausentes ainda não fazem parte
  desta implementação.
