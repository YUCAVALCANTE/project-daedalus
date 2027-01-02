# Brasil: VRA e Movimentação Aeroportuária (ANAC)

Como os arquivos da ANAC viram etapas de voo (`flight_leg`) e rotações (`rotation_edge`), com as mesmas regras de rotação dos
EUA. Código: `ingestion/anac.py`, `ingestion/silver_anac.py` e `temporal_graph/rotacoes.py`. O recorte é abr/2022 a dez/2024
([ADR 0009](../adr/0009-cobertura-minima-anac.md)); 2025 é recusado pelo código.

## De onde vem cada campo

| Campo na silver | Fonte | Observação |
|---|---|---|
| Voo, origem, destino, cancelamento | VRA | Aeroportos em ICAO; o código IATA entra quando existe |
| Horários previstos | VRA | Sem previsto no VRA (voos extras, por exemplo), vale o do RIMA, com a flag `programado_do_rima` |
| Horários reais | VRA | São de calço: a diferença mediana para o calço do RIMA é zero |
| Matrícula, táxi de saída e de chegada | RIMA | Decolagem procurada na origem e pouso no destino |
| Causa do atraso, desvio, motivo do cancelamento | — | A ANAC não publica nestas bases |

O VRA está em horário de Brasília e o RIMA, no horário local do aeroporto. Tudo vai para UTC antes da junção.

**Republicações.** Em 30/12/2026 a ANAC regravou os arquivos do VRA com outra data na primeira linha e as linhas em outra ordem.
Nos cinco meses comparados com a cópia anterior, o conteúdo é idêntico. O manifesto guarda também um hash que não depende da ordem
(`sha256_conteudo`), para a ingestão aceitar esse caso e continuar parando se algo mudar. Doze meses (jul, nov e dez/2023 e abr a
dez/2024) tiveram o manifesto refeito a partir da versão nova; tamanho, totais da silver e rotações são iguais aos de antes.

## Regras da silver (versão 0.1.0)

1. **Junção:** companhia, número e aeroporto iguais, e o previsto mais próximo em até 3 h. Cada registro do RIMA serve a um voo só.
2. **Matrículas diferentes** na decolagem e no pouso: a matrícula fica nula, com a flag `matricula_divergente`.
3. **Nada é corrigido.** O que não dá para confiar vai para a quarentena, com o motivo:

| Motivo | Linhas | O que é |
|---|---:|---|
| `partida_programada_ausente` | 50.222 | Sem horário previsto completo no VRA nem no RIMA |
| `programado_do_rima_incoerente` | 5.852 | Previsto do RIMA dá uma duração a mais de 60 min da real |
| `previsto_incompativel_com_real` | 2.152 | Mais de 12 h antes ou 72 h depois do previsto; em geral, data prevista um dia errada |
| `fora_do_mes` | 1.188 | Linha de outro mês dentro do arquivo |
| Outros cinco motivos | 550 | Repetida, aeroporto sem fuso, duração ou número inválidos, chegada antes da partida |

## Resultado (observado, execução de 26/12/2026)

- **Voos:** 2.642.312 linhas do VRA, 2.582.348 etapas na silver e 59.964 (2,3%) em quarentena.
- **Matrícula:** 98,2% das etapas domésticas realizadas e 94,4% das internacionais.
- **Rotações:** 2.404.573 pares de voos seguidos da mesma aeronave e **2.188.289 arestas aceitas (91,0%)**, entre 90,0% e 92,0%
  por mês.

| | Brasil, todos | Brasil, domésticos | EUA (dez/2023–jan/2025) |
|---|---:|---:|---:|
| Pares candidatos | 2.404.573 | 2.067.163 | 8.068.121 |
| **Aceitos** | **91,0%** | **95,3%** | **92,0%** |
| Recusa: solo acima de 12 h | 6,7% | 3,4% | 6,0% |
| Recusa: destino ≠ origem | 2,2% | 1,3% | 1,7% |
| Recusa: sobreposição real | 0,05% | 0,03% | 0,03% |

| Companhia | Pares | Aceitos | Solo previsto (mediana) | Solo real (mediana) |
|---|---:|---:|---:|---:|
| Azul (AZU) | 788.784 | 95,3% | 60 min | 64 min |
| LATAM (TAM) | 682.655 | 96,9% | 56 min | 62 min |
| Gol (GLO) | 589.229 | 96,0% | 60 min | 64 min |

Os períodos são diferentes, então a tabela mostra que as rotações têm consistência parecida, não que um país é melhor.

## Cuidados

- **Consistência não é acerto.** Não há uma lista oficial de rotações para conferir.
- **Companhias estrangeiras** só aparecem quando tocam o Brasil. As rotações delas têm buracos (a CMP aceita 57%), então a
  comparação EUA × Brasil deve usar os voos domésticos.
- **Voos desviados** não são identificados pelo VRA e entram como realizados. No BTS, eles são separados.
- **Guarulhos, agosto/2023:** o calço do RIMA está errado em quase todos os voos. Os atrasos não são afetados, porque usam o VRA,
  mas o táxi desse mês em Guarulhos não deve ser usado.
- **Bordas do recorte:** março/2022 e janeiro/2025 não são lidos, então os voos na virada desses meses podem ter uma ponta só.
