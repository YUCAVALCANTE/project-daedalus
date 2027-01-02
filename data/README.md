# data

Dados brutos e derivados ficam fora do Git. Só os manifestos (`data/manifests/`) são versionados.

## BTS (v0.2)

```bash
pip install -e .
daedalus ingest bts                       # 2023-12 a 2025-01, o recorte de configs/data_sources/bts.yaml
daedalus ingest bts --inicio 2024-01 --fim 2024-03
daedalus ingest bts --offline             # não baixa nada; usa os ZIP que já estão em data/bronze/bts/zip/
```

| Caminho | Conteúdo | No Git? |
|---|---|---|
| `data/bronze/bts/zip/AAAA-MM.zip` | ZIP original do BTS, byte a byte | Não |
| `data/manifests/bts/AAAA-MM.json` | URL, data de aquisição, SHA-256, tamanho e licença do ZIP | **Sim** |
| `data/bronze/bts/parquet/ano=AAAA/mes=MM/parte.parquet` | Cópia tipada das colunas usadas; horários ainda locais e em texto | Não |

O comando é idempotente: se o ZIP existe e o SHA-256 confere com o manifesto, nada é baixado nem reescrito. Se o BTS
republicar um mês com outro conteúdo, ele para e avisa; aceitar a versão nova é uma decisão consciente (apagar o manifesto
antigo e commitar o novo). Um ZIP baixado pelo navegador pode ser colocado em `data/bronze/bts/zip/` e registrado com
`--offline`. Todo arquivo é gravado num temporário e só então renomeado, então uma interrupção nunca deixa arquivo pela metade.

## Silver e relatório de completude (v0.2)

```bash
daedalus silver bts                       # bronze → silver (modelo canônico, UTC) + relatório
```

| Caminho | Conteúdo |
|---|---|
| `data/silver/flight_leg/fonte=bts/ano=AAAA/mes=MM/parte.parquet` | Etapas no contrato `flight_leg`, horários em UTC, `quality_flags` |
| `data/quarantine/bts/AAAA-MM.parquet` | Linhas recusadas, com motivo e posição no bronze |
| `data/reports/bts/silver/AAAA-MM.json` | Contagens do mês: bronze, silver, quarentena por motivo, flags |
| `data/reports/bts/completude.md` e `completude_por_*.csv` | Nulos e flags por mês, companhia e aeroporto de origem |

A partida programada usa o fuso IANA da origem (pacote `airportsdata`, versão gravada no Parquet); chegada e horários reais
saem da duração programada e dos atrasos, e os horários locais do BTS servem de conferência (flag quando divergem). A silver
só é refeita quando muda o ZIP de origem, a versão das regras ou a versão da tabela de fusos. Num computador comum, um mês
(~600 mil etapas) leva cerca de 15 segundos.

## Rotações (v0.3)

```bash
daedalus rotacoes bts                     # silver → rotation_edge, com motivos de recusa
```

| Caminho | Conteúdo |
|---|---|
| `data/silver/rotation_edge/fonte=bts/ano=AAAA/mes=MM/parte.parquet` | Arestas aceitas (contrato `rotation_edge` + colunas de contexto para auditoria e DPE) |
| `data/quarantine/rotation_edge/bts/AAAA-MM.parquet` | Pares recusados, com motivo |
| `data/reports/bts/rotacoes/resumo.json` | Contagens: etapas elegíveis, pares, arestas, recusas por motivo e por mês |

Os 14 meses são processados juntos para resolver as rotações na virada de mês. Num teste com 8 milhões de etapas sintéticas,
levou cerca de 30 s com pico de 4,5 GB de memória.

## Auditoria das rotações e DPE baseline (v0.3)

```bash
daedalus auditoria bts                    # consistência das rotações por mês, companhia e aeroporto
daedalus dpe bts                          # T_min em 2023-12..2024-06, comparação com LateAircraftDelay em 2024-07..2024-12
daedalus dpe bts --calibracao 2024-01:2024-03 --avaliacao 2024-04:2024-06
```

| Caminho | Conteúdo |
|---|---|
| `data/reports/bts/rotacoes/auditoria.md` e `auditoria_por_*.csv` | Aceitação, motivos de recusa, margem negativa e quantis de solo por estrato |
| `data/reports/bts/dpe/comparacao.md` e `comparacao_por_*.csv` | MAE, viés, correlação, precisão e revocação do DPE contra `LateAircraftDelay` |
| `data/reports/bts/dpe/tmin.csv` e `parametros_e_resultado.json` | `T_min` calibrado por grupo e parâmetros da execução |

Meses de 2025 são recusados pelo `dpe` (teste final bloqueado).

## Features point-in-time (v0.4)

```bash
daedalus ingest bts --inicio 2018-12 --fim 2024-12   # dez/2018 só alimenta as janelas de jan/2019
daedalus silver bts --inicio 2018-12 --fim 2024-12
daedalus features bts                                # 2019-01 a 2024-12: amostra de 20% no treino, 2024 completo
daedalus features bts --inicio 2024-07 --fim 2024-07 --conferir   # refaz as contas com o futuro adulterado
```

| Caminho | Conteúdo |
|---|---|
| `data/gold/features_partida/fonte=bts/horizonte=HHH/ano=AAAA/mes=MM/parte.parquet` | Uma linha por voo com alvo, no corte `partida programada − HHH` |
| `data/reports/bts/features/AAAA-MM.json` | Contagens: etapas, sem partida real, já partidos no corte, elegíveis e gravadas |

Regras do corte no [ADR 0010](../docs/adr/0010-divisao-temporal-e-corte.md). As janelas de 3 horas e de 21 dias usam todos os
voos, mesmo quando a saída é uma amostra. Meses de 2025 são recusados.

## Grafo de voos (v0.5)

```bash
daedalus malha bts                                   # dez/2018 a dez/2024; precisa da silver
daedalus malha bts --inicio 2023-10 --fim 2023-11 --conferir   # refaz as contas com o futuro adulterado
daedalus experimento e03-e08                         # retoma de onde parou se for interrompido
```

| Caminho | Conteúdo |
|---|---|
| `data/gold/malha/fonte=bts/*.npy` | Todas as etapas em vetores de inteiros: horários, aeroportos, companhia, número e voo anterior observado |
| `data/gold/malha/fonte=bts/resumo.json` | Etapas por mês e acerto da rotação inferida |
| `data/reports/experimentos/e03-e08-*/` | Previsões, métricas, relatório e proveniência |

A malha leva poucos minutos e cerca de 5 GB de memória. O experimento usa até 30 GB de disco temporário em `data/tmp/`, apagados ao
fim de cada horizonte. Regras no [ADR 0011](../docs/adr/0011-comparacao-gnn-baselines.md).

## Viabilidade da ANAC (v0.5.1)

```bash
daedalus viabilidade anac                 # 2019-03 a 2024-12: baixa, mede e aplica o ADR 0009
daedalus viabilidade anac --descartar     # apaga cada CSV depois de medir
```

| Caminho | Conteúdo | No Git? |
|---|---|---|
| `data/bronze/anac/{vra,movimentacao}/AAAA-MM.csv` | CSV original da ANAC, byte a byte | Não |
| `data/manifests/anac/{vra,movimentacao}/AAAA-MM.json` | URL, datas, SHA-256, tamanho e condições de uso | **Sim** |
| `data/reports/anac/viabilidade/*.csv` | Cobertura por mês, e por companhia e origem em 2024 | Não |

Meses de 2025 são recusados. Resultado em [viabilidade-anac.md](../docs/data_dictionary/viabilidade-anac.md).

## Brasil: silver e rotações (v0.5.1)

```bash
daedalus ingest anac                      # VRA e RIMA, 2022-04 a 2024-12 (~1,3 GB)
daedalus silver anac                      # flight_leg em UTC, quarentena e completude
daedalus rotacoes anac                    # mesmas regras do BTS
daedalus auditoria anac
```

Os caminhos são os do BTS, com `anac` no lugar de `bts` (`data/silver/flight_leg/fonte=anac/`, `data/reports/anac/` e assim por
diante). A silver leva cerca de 7 segundos por mês. Regras e resultados em [anac.md](../docs/data_dictionary/anac.md).

## Transferência EUA–Brasil (v0.5.1)

```bash
daedalus ingest bts --inicio 2022-04 --fim 2024-12 && daedalus silver bts --inicio 2022-04 --fim 2024-12
daedalus features bts --inicio 2022-05 && daedalus malha bts --inicio 2022-04   # ou a malha completa da v0.5
daedalus features anac                    # só voos domésticos, todos os voos; aceita --conferir
daedalus malha anac
daedalus experimento e11                  # retoma de onde parou se for interrompido
```

Precisa da silver dos dois países. Regras no [ADR 0012](../docs/adr/0012-transferencia-eua-brasil.md).
