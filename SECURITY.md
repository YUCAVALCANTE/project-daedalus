# Segurança

Encontrou uma falha? **Não abra uma issue pública.** Use **Security → Report a vulnerability** neste repositório no GitHub
(relato privado). A resposta inicial ocorre em até 7 dias.

*English: please report vulnerabilities privately via Security → Report a vulnerability. Español: reporte vulnerabilidades
de forma privada en Security → Report a vulnerability.*

## O que o projeto faz para se proteger

**Página do projeto** (`docs/`, publicada em yucavalcante.com/project-daedalus)

- **Content Security Policy** em todas as páginas (pt-BR, en, es): `default-src 'none'`, estilos, imagens e fontes só do
  próprio site, nenhum JavaScript, `base-uri` e `form-action` bloqueados. Nenhum estilo ou script inline.
- **Nada carregado de terceiros.** A fonte Inter Tight é servida pelo próprio site (`docs/fontes/`, licença OFL), sem
  Google Fonts, CDN, analytics ou rastreadores. Se um dia entrar um recurso externo, ele precisa de hash de integridade (SRI).
- **Referrer** limitado (`strict-origin-when-cross-origin`).
- **Páginas geradas e conferidas.** As três línguas saem de `site/modelo.html` + `site/textos/*.json` por
  `ferramentas/gerar_site.py`; o CI falha se o HTML publicado não bater com a fonte, se faltar tradução ou se a CSP sumir.

**Repositório e CI**

- **Sem segredos no repositório.** Nenhuma chave, token ou senha; `.gitignore` barra `.env`, `*.key` e `*.pem`. Dados
  brutos também ficam fora do Git (só manifestos com hash).
- **CI só de leitura** (`permissions: contents: read`), actions **fixadas por hash** e checkout sem credenciais
  persistidas (`persist-credentials: false`).
- **Dependabot** mensal para actions e dependências Python, e **CodeQL** para o código Python e os workflows.
- **Branch main protegida** por ruleset (`.github/rulesets/main.json`): PR obrigatório, check `testes` verde, sem force
  push e sem exclusão.

**Treino na GPU do Colab** ([ADR 0007](docs/adr/0007-treino-gnn-na-gpu-do-colab.md))

- **Nenhuma credencial no repositório nem no CI.** O notebook não pede token; a CLI do Colab guarda o login no chaveiro de
  quem dispara. O GitHub Actions não dispara treino.
- **Código exato e nada instalado.** O treino clona o repositório público num commit fixo e usa o PyTorch do Colab; o
  disparador recusa commit sujo ou que não está no GitHub. Parâmetros enviados à VM são validados e fixados como literais.
- **Artefatos conferíveis.** Pesos salvos só como tensores, com `manifesto.json` (commit, versões, SHA-256); o disparador
  confere os hashes e extrai o pacote com o filtro seguro do `tarfile`.
- **Notebook limpo.** O CI falha se o notebook tiver saídas commitadas, `pip install` ou algo com cara de segredo.

## Princípios para o código que vem por aí

Autenticação para operações custosas, autorização por escopo, timeouts e quotas, parâmetros validados, logs sem segredos,
conteúdo recuperado tratado como não confiável (defesa contra prompt injection) e nenhum agente com permissão para
modificar sistemas externos. O Daedalus é ferramenta de pesquisa: não é sistema de controle nem suporte certificado a
decisões operacionais.
