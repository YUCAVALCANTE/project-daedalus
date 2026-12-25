# Viabilidade dos dados da ANAC (outubro/2024)

Medição exploratória de 25/12/2026, com um mês de arquivos reais. Responde se dá para saber a matrícula em cada voo brasileiro.
O código usado não está no repositório: a ingestão da v0.5.1 precisa refazer estes números de forma reproduzível.

**Arquivos** ([portal da ANAC](https://sistemas.anac.gov.br/dadosabertos/)):

| Arquivo | Linhas | SHA-256 |
|---|---:|---|
| `Movimentacoes_Aeroportuarias_202410.csv` | 193.578 | `bb312c5838f0d55fbb247e294428afb4a74054ce82e177e495e2cb2592d63418` |
| `VRA_202410.csv` | 84.232 | `3a713b27c06f853a7976ed618a96f995da269372516aab0a1ad2022ef51a878b` |

**Junção:** companhia (ICAO), número do voo e aeroporto iguais, com o horário previsto mais próximo em até 3 h. A decolagem é
procurada na origem e o pouso, no destino. Entram só os voos `REALIZADO` do VRA.

| Resultado (observado) | Domésticos | Internacionais |
|---|---:|---:|
| Voos realizados no VRA | 67.937 | 12.592 |
| Com matrícula encontrada em pelo menos uma ponta | **99,5%** | 91,6% |
| Com matrícula encontrada nas duas pontas | 83,1% | não se aplica |
| Mesma matrícula nas duas pontas, quando há as duas | 99,3% | não se aplica |

- A Movimentação cobre 60 aeroportos. A matrícula é inválida em 85 linhas (0,04%), algumas com cara de data (`MAR/50`),
  provável conversão de planilha.
- Nas companhias maiores, a matrícula aparece em 99,7% (AZU), 99,9% (TAM) e 99,9% (GLO) dos voos domésticos.
- Em voos domésticos seguidos da mesma aeronave, o destino bate com a origem seguinte em **98,9%** dos 66.110 pares. Isso mede
  consistência, não prova que a rotação está certa. As regras da v0.3 (solo, sobreposição, desvio) ainda não foram aplicadas.

**Cuidados para a ingestão**

- O VRA tem 2.857 voos realizados sem partida prevista; a junção usou o horário real nesses casos.
- O horário real do VRA coincide com o calço do RIMA em cerca de um terço dos voos e fica a até 15 min dele em 93% a 94%.
  Falta entender a diferença e escolher qual usar.
- Os arquivos não informam o fuso. Conferir os aeroportos fora do horário de Brasília antes de converter para UTC.
- Um mês não representa a série: repetir em outros meses e anos antes de concluir.
