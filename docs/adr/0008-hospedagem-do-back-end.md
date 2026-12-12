# ADR 0008: Back-end online no Google Cloud Run, com os dados em Parquet num bucket

- **Status:** aceita (decisão antecipada para a v0.8–0.9)
- **Data:** 2026-12-12

## Contexto

Até a v0.7 o Daedalus não precisa de servidor: as fontes (BTS e ANAC) publicam dados uma vez por mês, o processamento roda
em lote numa máquina ([ADR 0002](0002-persistencia-colunar.md), [ADR 0006](0006-sem-infra-distribuida-no-mvp.md)) e a
página é estática no GitHub Pages.

A v0.8–0.9 traz a parte online: a API FastAPI, o servidor MCP somente leitura e a Control Tower, com um botão que dispara
uma simulação. A pergunta é onde esse back-end roda.

O que se sabe sobre a carga:

- **Os dados mudam uma vez por mês.** O servidor só lê; quem escreve é o pipeline em lote. Não há banco para manter.
- **O volume é pequeno.** As tabelas que a API consulta (camada ouro, agregados e resultados de simulação) ficam em centenas
  de MB a poucos GB de Parquet. DuckDB lê isso direto, sem servidor de banco.
- **O tráfego é de projeto de pesquisa.** Pouca gente, em rajadas, com o servidor ocioso quase o tempo todo.
- **A simulação custa CPU.** Uma rodada do SimPy leva de segundos a minutos. É a única operação cara e a única que precisa de
  proteção contra abuso.
- **O mantenedor é uma pessoa, em tempo parcial.** Cada hora gasta com servidor (atualização de sistema, certificado,
  firewall) sai da pesquisa.
- **O Colab não serve como back-end** ([ADR 0007](0007-treino-gnn-na-gpu-do-colab.md)): os termos de uso não permitem, a
  sessão cai e não há endereço fixo. Ele continua só para treino.

## Opções avaliadas

Preços conferidos em dezembro de 2026, em dólar e sem impostos.

| | Google Cloud Run | Fly.io | Render | VPS (Hetzner CX23) |
|---|---|---|---|---|
| **Como funciona** | Contêiner que liga quando chega requisição e desliga quando não há | Máquina pequena que pode desligar sozinha quando ociosa | Serviço web gerenciado | Servidor Linux inteiro, por sua conta |
| **Custo com o tráfego esperado** | US$ 0 a 2/mês (a cota grátis cobre ~50 h de CPU ativa por mês) | ~US$ 7/mês com 1 GB de RAM, menos se desligar quando ociosa | US$ 0 no plano grátis (512 MB, dorme após 15 min); US$ 25/mês com 2 GB | ~US$ 6,50/mês fixo (2 vCPU, 4 GB) |
| **Onde ficam os Parquet** | Bucket do Cloud Storage montado só leitura, ou embutido na imagem | Volume a US$ 0,15/GB ou R2 | Disco a US$ 0,25/GB | Disco do próprio servidor |
| **Segredos** | Secret Manager, entregue ao contêiner como variável | `fly secrets` | Variáveis de ambiente do painel | Arquivo no servidor, por sua conta |
| **Deploy pelo GitHub sem chave guardada** | Sim (Workload Identity Federation via OIDC) | Não: precisa de token de API como segredo | Não: deploy hook ou chave de API | Não: chave SSH como segredo |
| **Simulação longa** | Cloud Run Jobs, sem limite de requisição HTTP | Máquina separada, à mão | Background worker pago | Processo no mesmo servidor |
| **Trabalho de operação** | Quase nenhum | Baixo | Baixo | Alto: atualizações, TLS, firewall, backup, monitoramento |
| **Ponto fraco** | Primeira requisição após ociosidade demora 1 a 3 s; console do Google é complexo | Preço da RAM subiu 20% em out/2026; sem cota grátis | Plano grátis apertado para DuckDB e lento para acordar (até ~1 min) | Tudo que dá errado é com você; preços subiram duas vezes em 2026 |

Fontes: [Cloud Run](https://cloud.google.com/run/pricing), [Fly.io](https://fly.io/pricing-update/),
[Render](https://render.com/pricing), [Hetzner](https://docs.hetzner.com/general/infrastructure-and-availability/price-adjustment/),
[Cloudflare R2](https://developers.cloudflare.com/r2/pricing/).

## Decisão

**O back-end roda no Google Cloud Run, na região `us-central1`.** O VPS é o mais barato em preço fixo, mas troca dinheiro
por horas de operação, que é justamente o recurso escasso. Entre os gerenciados, o Cloud Run é o único que fica de graça
com o tráfego esperado, que roda simulação longa sem gambiarra (Jobs) e que deixa o GitHub publicar sem guardar chave
nenhuma no repositório.

### Arquitetura

```
GitHub Pages (Control Tower, estática)
        │  HTTPS
        ▼
Cloud Run: serviço "api" (FastAPI + MCP + DuckDB, só leitura)
        │  lê                         │  dispara
        ▼                             ▼
Cloud Storage: bucket            Cloud Run Job "simulacao"
daedalus-dados (Parquet)  ◄──────  grava resultado em Parquet
```

1. **Dados.** O pipeline mensal publica a camada ouro num bucket do Cloud Storage, num prefixo por versão
   (`dataset_version=2027-03/`). O serviço monta o bucket só leitura e o DuckDB consulta os arquivos direto. Trocar de
   versão é mudar uma variável e publicar uma revisão; a anterior continua disponível para voltar.
2. **API e MCP.** Um único contêiner, só leitura, com `min-instances=0` (desliga quando ninguém usa) e
   `max-instances=2` (teto de custo). 1 vCPU e 2 GiB de RAM bastam para o volume previsto.
3. **Botão de simulação.** A Control Tower chama `POST /simulacoes`. A API valida os parâmetros, confere a autorização e
   dispara o Job `simulacao`, que grava o resultado no bucket com `run_id`. A página consulta `GET /simulacoes/{run_id}`
   até ficar pronto. A simulação nunca roda dentro da requisição HTTP.
4. **Região.** `us-central1` é faixa 1 de preço e fica perto dos dados do BTS. São Paulo (`southamerica-east1`) é faixa 2,
   mais cara; a latência a partir do Brasil (~150 ms) não pesa numa ferramenta de pesquisa.
5. **GPU, se um dia for preciso na inferência.** Primeiro mede-se a CPU. Se não bastar, a API chama um serviço de GPU sob
   demanda e a chave dele fica só no Secret Manager. Isso exige um novo ADR.

### Segredos e segurança (no padrão do repositório)

A regra é a mesma do resto do projeto: **nenhum segredo no repositório nem no navegador.**

- **Token escondido, sim.** Uma chave de serviço externo (GPU sob demanda, por exemplo) fica no **Secret Manager** e só o
  contêiner da API a lê, como variável de ambiente. O navegador nunca a vê: o botão chama a nossa API, e é a API que usa a
  chave.
- **Deploy sem chave guardada.** O GitHub Actions se autentica no Google por **Workload Identity Federation** (OIDC): o
  Google confia num token de curta duração emitido pelo GitHub para este repositório e esta branch. Não existe arquivo
  JSON de conta de serviço em lugar nenhum.
- **Deploy protegido.** O workflow de deploy roda só na `main`, num *environment* `producao` com aprovação manual. Só esse
  job tem `id-token: write`; o resto do CI continua `contents: read`, com actions fixadas por hash e
  `persist-credentials: false`.
- **Menor privilégio.** A conta de serviço da API só lê o bucket e dispara o Job. A do Job só grava no prefixo de
  resultados. A do deploy só publica revisões.
- **Leitura pública, simulação autenticada.** Consultas de leitura são abertas, com limite de taxa. `POST /simulacoes`
  exige chave de acesso ou login e tem quota por usuário, porque é a única operação que gasta dinheiro.
- **Teto de gasto.** `max-instances` no serviço e no Job, timeout por requisição e um alerta de orçamento em US$ 5/mês na
  conta do Google.
- **Navegador.** Quando a Control Tower entrar, a CSP das páginas passa a permitir `script-src 'self'` e `connect-src`
  apenas para o endereço da API. O resto da política continua igual.
- **MCP** segue o [ADR 0004](0004-llm-fora-do-calculo.md): ferramentas somente leitura, nenhuma escrita em sistema externo.

## Consequências

- Custo esperado perto de zero enquanto o tráfego for de pesquisa, com teto configurado.
- Nenhuma máquina para atualizar, nenhum certificado para renovar, nenhuma chave de longa duração para vazar.
- Dependência de um provedor (Google). O risco é pequeno: o serviço é um contêiner comum e os dados são Parquet comum.
  Migrar para Fly.io ou um VPS é trocar o deploy, não a aplicação.
- A primeira requisição depois de um período ocioso demora alguns segundos. Se isso incomodar, `min-instances=1` resolve
  por alguns dólares por mês.
- É preciso criar uma conta no Google Cloud com cartão. A configuração inicial (projeto, bucket, contas de serviço,
  federação com o GitHub) fica documentada em `infrastructure/` quando a v0.8 começar.
- Este ADR não muda nada até a v0.7: o processamento continua local e em lote.

## Quando rever

- Tráfego que passe da cota grátis por três meses seguidos: comparar de novo com um VPS ou Fly.io.
- Necessidade de escrita concorrente ou de dados em tempo real: rever o [ADR 0002](0002-persistencia-colunar.md) e o
  [ADR 0006](0006-sem-infra-distribuida-no-mvp.md) antes.
