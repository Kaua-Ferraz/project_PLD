# Protocolo temporal da previsão horária

[Voltar ao README](../README.md)

Uma previsão precisa usar apenas o que se sabia no momento em que foi emitida.
Por isso, distinguimos cinco horários:

| Campo | Pergunta respondida | Exemplo |
| --- | --- | --- |
| `reference_time` | A que hora o valor se refere? | PLD de 10/01 às 08h |
| `publication_time` | Quando a fonte tornou o valor disponível? | 09/01 às 10h |
| `collection_time` | Quando capturamos o arquivo que contém esse valor? | 09/01 às 10h |
| `issue_time` | Quando a previsão foi emitida? | 09/01 às 12h |
| `target_time` | Para qual hora o PLD é previsto? | 10/01 às 08h |

O cenário horário inicial usa `issue_time` às 12h de D-1 para prever as 24
horas de D. As horas previstas vão de H+12 a H+35. O horário pode ser mudado
com `issue_time_for_target()` em `src/pld_forecast/config.py`.

Para o PLD, `reference_time` é a **hora de vigência do preço**, não sua hora de
publicação. A CCEE calcula cada uma das 24 horas de D e, pelo item 3.72 do
[Procedimento de Comercialização, submódulo 1.4](https://www.ccee.org.br/o/ccee/documentos/CCEE_1031303),
divulga o conjunto até 20h de D-1. Assim, um PLD com
`reference_time > issue_time` pode ser conhecido na emissão.

`pld_available_at()` aplica uma hierarquia explícita:

1. `publication_time` real, quando disponível;
2. snapshot com `collection_time <= issue_time`;
3. hipótese histórica documentada: 20h de D-1 para todas as horas de D;
4. disponibilidade desconhecida, tratada como indisponível.

Uma publicação real posterior à emissão não é substituída pela hipótese. Uma
coleta posterior também não comprova que o arquivo existia antes do corte; na
ausência de publicação real, ela apenas deixa a decisão para a hipótese
histórica. O parâmetro `assume_pld_publication_deadline=False` desativa essa
hipótese e permite testar o estado desconhecido.

O lag continua sendo exatamente `target_time - 24h`. O que mudou foi apenas a
pergunta “esse preço já tinha sido publicado?”. O próprio `target_time` nunca é
selecionado como feature, mesmo se estiver no arquivo consolidado.

Para o ONS histórico consolidado, ainda usamos D-2. Com emissão às 12h de 09/01,
referências até 07/01 passam e 08/01 não passa. Essa regra é uma **hipótese
conservadora**, não uma prova do horário real de publicação.

No código, a conta é uma comparação de datas de calendário:

```python
cutoff_day = issue.normalize() - pd.Timedelta(days=historical_lag_days)
if reference.normalize() > cutoff_day:
    raise ValueError("reference_time viola a defasagem histórica")
```

`normalize()` mantém a data e coloca a hora em 00:00. Isso permite aplicar a
defasagem D-2 a variáveis diárias sem tomar uma linha anterior por posição.
Os alvos e lags continuam a usar chaves temporais explícitas e `merge()`.

Os comandos `pld integrate` e `pld features` preservam a preparação diária e
também executam a horária quando o PLD horário está disponível. O backtest,
a previsão e a avaliação dos modelos são etapas seguintes.

Na preparação horária, `target_time = issue_time + horizon` é conferido em
cada linha. Para 12h de D-1, H+12..H+35 representam as 24 horas de D.
O lag de PLD em `target_time - 24h` entra quando passa pela hierarquia acima.
No cenário das 12h de D-1, todas as horas de D-1 já deveriam ter sido
publicadas até 20h de D-2. Portanto, H+12..H+35 podem consultar seu lag de 24h,
inclusive quando a hora de vigência desse lag é posterior às 12h da emissão.

Carga e geração consultam o balanço **horário** em D-2 do dia de emissão e na
mesma hora de relógio do alvo. EAR e ENA consultam a observação diária de D-2.
O valor contemporâneo integrado nunca é copiado automaticamente para a feature.

Importante: os Parquets históricos consolidados não carregam a data de cada
publicação ou revisão passada. A regra das 20h comprova o calendário
regulamentar, mas **não comprova que o valor hoje consolidado é idêntico à
versão originalmente emitida**. Os históricos podem conter revisões
posteriores; isso é um possível viés de revisão e deve ser medido com snapshots.
Para as fontes ONS, D-2 continua sendo hipótese conservadora,
não prova de disponibilidade ex ante nem proteção completa contra revisões.
Uma avaliação operacional definitiva ainda exigirá materializar as versões dos
snapshots por emissão. O mecanismo atual já sabe validar `publication_time` e
`collection_time`, mas os Parquets consolidados correntes não carregam todo o
histórico de revisões. O integrado preserva valores ONS do instante-alvo apenas
para diagnóstico; a feature engine não os copia.
