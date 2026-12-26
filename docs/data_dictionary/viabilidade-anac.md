# Viabilidade dos dados da ANAC (março/2019 a dezembro/2024)

**Resultado: restringir.** Dá para reconstruir as rotações brasileiras no recorte de **abril/2022 a dezembro/2024** (33 meses).
Nele, 98,4% dos 2.164.856 voos domésticos têm matrícula. Em 2024, são 99,3% de 794.921 voos.

Os limites foram fixados no [ADR 0009](../adr/0009-cobertura-minima-anac.md) antes de medir a série. Na data do ADR, só
outubro/2024 era conhecido. Todos os números abaixo são observados, da execução de 25/12/2026.

```bash
daedalus viabilidade anac                 # baixa e mede 2019-03 a 2024-12 (~2 GB)
daedalus viabilidade anac --descartar     # apaga cada CSV depois de medir; o manifesto fica
```

**Junção:** companhia (ICAO), número do voo e aeroporto iguais, com o horário previsto mais próximo em até 3 h. A decolagem é
procurada na origem e o pouso, no destino. Entram só os voos `REALIZADO` do VRA. Nada é preenchido por suposição.

## Resultado por período

| Período | Meses aprovados | Cobertura doméstica (mín. a máx. por mês) | Observação |
|---|---:|---:|---|
| mar/2019 – jan/2020 | 4 de 11 | 94,3% a 96,6% | Só 17 a 23 aeroportos no RIMA; vários meses logo abaixo de 95% |
| fev – mar/2020 | 0 de 2 | sem dados | O VRA publicado tem todos os horários corrompidos na origem |
| abr/2020 – fev/2022 | 5 de 23 | 89,9% a 96,6% | Pandemia; 25 a 29 aeroportos |
| mar/2022 | 0 de 1 | 3,8% | O arquivo do RIMA só tem um aeroporto (Fortaleza) |
| **abr/2022 – dez/2024** | **33 de 33** | **96,7% a 99,5%** | 45 a 60 aeroportos |

No total, 42 dos 70 meses são aprovados (60%), abaixo dos 90% exigidos para usar a série inteira. No recorte, a concordância
entre decolagem e pouso fica em pelo menos 99,1% e a continuidade, em pelo menos 98,2%, em todos os meses.
Os números de cada mês, com o SHA-256 dos dois arquivos, estão em [viabilidade-anac-por-mes.csv](viabilidade-anac-por-mes.csv).

## Companhias e aeroportos em 2024

- **Azul (AZU) 99,6%, LATAM (TAM) 99,9% e Gol (GLO) 99,9%** dos voos domésticos com matrícula.
- Ficam fora da comparação EUA × Brasil, com cobertura abaixo de 90%: PAM, TPA, LAE, LCO, CQB, GEC e CLX.
- Também ficam fora 17 aeroportos de origem: SBJE, SBJD, SBUY, SBAX, SBPB, SWKO, SBSJ, SNPD, SBIH, SBMY, SSOU, SSRS, SBMD,
  SWCA, SBTB, SDSC e SWLB.
- Nos voos internacionais, que só têm a ponta brasileira, a cobertura é de 91,7%.

## Fuso, período e licença

- **Fuso:** a ANAC não informa o fuso nos arquivos. Em outubro/2024, o previsto do RIMA fica 60 min antes do VRA em Manaus,
  Cuiabá, Campo Grande, Porto Velho e Boa Vista, e 120 min antes em Rio Branco; em Guarulhos, Recife e Brasília coincidem. Ou seja, o
  **VRA usa o horário de Brasília e o RIMA, o horário local do aeroporto**. As
  [regras do RIMA](https://www.anac.gov.br/assuntos/legislacao/legislacao-1/portarias/2018/portaria-no-1017-sra-sia-26-03-2018/@@display-file/arquivo_norma/PA2018-1017%20-%20Compilado%20at%C3%A9%20PA2019-2176.pdf)
  confirmam o horário local. A janela de 3 h absorve a diferença na junção; a etapa 2 precisa converter as duas fontes para UTC.
- **Período:** o RIMA começa em março/2019. Há arquivos de 2025 e 2026, que não foram abertos.
- **Licença:** não encontramos licença por conjunto. O [Decreto 8.777/2016](https://planalto.gov.br/ccivil_03/_ato2015-2018/2016/decreto/d8777.htm)
  define as bases abertas federais como de livre utilização e permite exigir, no máximo, o crédito da fonte.

## Limitações

- Continuidade e concordância medem consistência, não acerto. As regras da v0.3 (solo, sobreposição, desvio) ainda não foram
  aplicadas ao Brasil.
- O horário real do VRA coincide com o calço do RIMA em cerca de um terço dos voos de outubro/2024. Falta escolher qual usar.
- O recorte não tem período anterior à pandemia. O treino brasileiro fica com abr/2022 a dez/2023, contra 2019–2023 nos EUA.
