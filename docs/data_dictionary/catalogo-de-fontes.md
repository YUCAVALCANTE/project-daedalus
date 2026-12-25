# Catálogo de fontes

Fontes públicas previstas, o papel de cada uma e as condições de uso. Uma fonte só entra no pipeline depois que as condições
estiverem confirmadas na página oficial (coluna **Situação**) e registradas no manifesto de cada arquivo baixado.

| Fonte | Papel no Daedalus | Acesso | Condições de uso | Situação |
|---|---|---|---|---|
| [BTS Reporting Carrier On-Time Performance](https://www.transtats.bts.gov/Fields.asp?gnoyr_VQ=FGJ) | Base primária do MVP: etapas, matrícula, horários, causas de atraso | ZIP mensal (CSV) em `transtats.bts.gov/PREZIP/` | Obra do governo federal dos EUA, domínio público (17 U.S.C. § 105); citar a fonte | Confirmada |
| [BTS Aviation Support Tables](https://www.transtats.bts.gov/Tables.asp?QO_VQ=EFD) (Master Coordinate, Carrier Decode) | Identidade estável de aeroportos (`AirportID`) e companhias, com validade | CSV no TranStats | Domínio público (governo dos EUA) | Confirmada |
| [airportsdata](https://pypi.org/project/airportsdata/) | Fuso IANA por código IATA/ICAO para converter horários locais em UTC | Pacote PyPI, versão fixada | Licença MIT | Confirmada |
| [IEM ASOS/METAR](https://mesonet.agron.iastate.edu/request/download.phtml) (Iowa Environmental Mesonet) | METAR bruto por aeroporto, com horário de observação | Serviço `asos.py` (CSV) | Sem licença formal publicada; conferir termos e limite de requisições antes do uso em lote | A confirmar |
| [ANAC VRA](https://www.anac.gov.br/acesso-a-informacao/dados-abertos/areas-de-atuacao/voos-e-operacoes-aereas/voo-regular-ativo-vra/62-voo-regular-ativo-vra) | Transferência para o Brasil (v0.5.1): voos regulares programados, realizados e cancelados. **Sem matrícula** | CSV mensal no portal de dados abertos | Livre utilização pelo Decreto 8.777/2016, citando a fonte; sem licença publicada por conjunto | Confirmada, exceto fev–mar/2020 (corrompidos na origem); horário de Brasília |
| [ANAC Movimentação Aeroportuária](https://www.anac.gov.br/acesso-a-informacao/dados-abertos/areas-de-atuacao/operador-aeroportuario/dados-de-movimentacao-aeroportuaria/60-dados-de-movimentacao-aeroportuaria) (RIMA) | Pousos e decolagens com **matrícula** (`NR_AERONAVE_MARCAS`), voo, previsto, calço e toque; base das rotações no Brasil. Só aeroportos concedidos e da Infraero com movimento relevante | CSV mensal no portal de dados abertos | Como o VRA | Confirmada para abr/2022 a dez/2024 ([viabilidade](viabilidade-anac.md)); horário local do aeroporto |
| ANAC RAB | Tipo e operador por matrícula brasileira (enriquecimento opcional) | Portal de dados abertos da ANAC | Como o VRA | A confirmar |
| [FAA Aircraft Registry](https://www.faa.gov/licenses_certificates/aircraft_certification/aircraft_registry/releasable_aircraft_download) | Tipo de aeronave por matrícula `N` (enriquecimento opcional) | ZIP do registro liberável | Domínio público (governo dos EUA) | Confirmada |

## Regras para qualquer fonte

- **Proveniência:** cada arquivo baixado gera um manifesto em `data/manifests/<fonte>/` com URL, data de aquisição, SHA-256,
  tamanho, versão do schema e licença. Só os manifestos entram no Git; os dados ficam fora.
- **Reprodução:** o download é idempotente. Se o arquivo já existe e o hash confere, nada é baixado de novo.
- **Sem dados pessoais:** nenhuma fonte prevista tem dados de passageiros ou tripulantes; matrícula de aeronave é dado público.
- **Rótulos retrospectivos:** causas de atraso (`CarrierDelay`, `LateAircraftDelay` etc.) servem para avaliação, nunca como
  entrada de previsão.
- **Fonte nova:** entra neste catálogo, com as condições confirmadas, antes de qualquer código de ingestão.
