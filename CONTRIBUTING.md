# Como contribuir

O projeto está em concepção; o desenvolvimento começa em janeiro de 2027. Sugestões de literatura, fontes de dados e críticas ao
método são bem-vindas desde já, por issue.

* Issues pequenas, com hipótese, critério de aceite e evidência (modelo em `.github/ISSUE_TEMPLATE`).
* Commits rastreáveis, revisão antes do merge, tags semânticas e dependências travadas.
* Testes unitários podem usar fixtures artificiais mínimas; pesquisa e benchmarks usam só dados reais.
* Dados brutos e artefatos grandes não entram no Git: manifestos e scripts permitem obtê-los.
* Mudanças em pergunta, dados, divisão temporal, métricas, contratos ou arquitetura exigem ADR/RFC.

* A página do projeto não se edita em `docs/index.html`: o HTML fica em `site/modelo.html` e os textos em
  `site/textos/` (pt-BR, en, es). Depois de mudar, rode `python ferramentas/gerar_site.py`. Toda chave nova precisa existir
  nos três idiomas, e nada de script, estilo inline ou recurso de outro domínio (a CSP bloqueia).

**Definition of Done:** código revisado, testes passando, documentação atualizada, reprodução demonstrada e resultados
qualificados quanto ao tipo de evidência.
