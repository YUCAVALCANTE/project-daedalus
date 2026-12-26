# ADR 0009: Cobertura mínima de matrícula para seguir com o Brasil

- **Status:** aceita (v0.5.1, etapa 1)
- **Data:** 2026-12-25

## Contexto

A fase do Brasil só faz sentido se der para saber qual aeronave fez cada voo. O VRA não traz matrícula; ela vem da Movimentação
Aeroportuária (RIMA) e precisa ser juntada voo a voo. Os limites abaixo foram fixados **antes** de medir a série. Só outubro/2024
já era conhecido ([medição exploratória](../data_dictionary/viabilidade-anac.md)): 99,5% de cobertura, 99,3% de concordância e
98,9% de continuidade. Os limites ficam abaixo desses valores para admitir meses piores, mas não são cegos a eles.

## Decisão

**Recorte medido:** março/2019 (primeiro mês publicado da Movimentação) a dezembro/2024. Os arquivos de 2025 não são abertos.

**Um mês é aprovado** quando os três critérios valem para os voos domésticos realizados do VRA:

| Critério | Mínimo |
|---|---:|
| Cobertura: voos com matrícula em pelo menos uma ponta | 95% |
| Concordância: mesma matrícula na decolagem e no pouso, quando há as duas | 98% |
| Continuidade: destino igual à origem seguinte, em voos domésticos seguidos da mesma aeronave | 95% |

**Decisão da fase:**

- **Seguir:** os 12 meses de 2024 e pelo menos 90% dos 70 meses são aprovados.
- **Restringir:** os 12 meses de 2024 são aprovados, mas a série tem mais falhas. O recorte passa a ser a maior sequência
  aprovada que termina em dezembro/2024.
- **Parar:** algum mês de 2024 é reprovado sem uma causa localizada e documentada.

**Estratos:** companhia ou aeroporto de origem com 100 voos ou mais em 2024 e cobertura abaixo de 90% fica fora da comparação
EUA × Brasil e é listado no relatório.

## Consequências

- Mês reprovado não é corrigido nem preenchido: fica marcado e fora dos modelos.
- Continuidade mede consistência, não acerto. A auditoria com as regras da v0.3 continua necessária na etapa 2.
- Mudar um limite depois de ver a série exige um novo ADR.
