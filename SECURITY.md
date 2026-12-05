# Segurança

Para relatar uma vulnerabilidade, abra uma issue sem detalhes exploráveis pedindo contato, ou use o *private vulnerability
reporting* do GitHub.

Princípios do projeto: autenticação para operações custosas, autorização por escopo, timeouts e quotas, parâmetros validados,
logs sem segredos, conteúdo recuperado tratado como não confiável (defesa contra prompt injection) e nenhum agente com permissão
para modificar sistemas externos. O Daedalus é ferramenta de pesquisa: não é sistema de controle nem suporte certificado a
decisões operacionais.
