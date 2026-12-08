# Plano de evolução

A proposta inicial considera uma loja de operação única. Se o produto precisar atender negócios independentes no mesmo sistema, a separação de dados e permissões por empresa exige uma decisão arquitetural antes da modelagem.

| Etapa | Entrega | Critério de conclusão | Aprendizado |
| --- | --- | --- | --- |
| 0. Preparação | Documentação, inventário do ambiente e comandos de execução. | Escopo, riscos e pré-requisitos registrados. | Leitura de um repositório e diagnóstico técnico. |
| 1. Ambiente local | Python, ambiente virtual, dependências e SQLite local. | Django inicia localmente e as verificações de configuração e dependências passam. | Ambientes, configuração e migrações. |
| 2. Catálogo persistido | Modelo `Produto`, cadastro no Admin e renderização por consulta ao banco. | Produto ativo criado no Admin aparece com os dados cadastrados. Produto inativo fica fora do catálogo. | ORM, Admin, templates e testes Django. |
| 3. Checkout consistente | Carrinho por ID e quantidade, preço calculado no servidor, checkout por POST e proteção contra duplicação. | Total do pedido igual à soma dos itens. Reenvio não cria outra venda para a mesma submissão. | Validação, transações, dinheiro e idempotência. |
| 4. Operação interna | Gestão de pedidos, ativação por e-mail, permissões e autenticação de contas privilegiadas. | Testes demonstram os acessos permitidos por perfil e cobrem falhas de autenticação. | Autorização, desenho de papéis e auditoria. |
| 5. Pagamento e publicação | Integração com provedor, ambientes separados, persistência e operação de produção. | Confirmação de pagamento validada em ambiente de testes, com repetição de eventos, backups e procedimentos operacionais verificados antes das vendas. | Integrações, segurança e operação. |

Associe cada entrega a uma mudança pequena, testes e uma explicação da decisão técnica. Mudanças arquiteturais, incluindo eventual adoção do PostgreSQL ou mudança no modelo de usuário, dependem de aprovação.

## Execução local no Windows

A Sprint 05 entrega a central administrativa de pedidos, o histórico de situações, a exportação CSV e o cancelamento com reposição rastreável. A confirmação financeira depende da futura integração com o provedor prevista na etapa de pagamento.

A Sprint 06 entrega fornecedores, compras e recebimento integral com entradas rastreáveis. Recebimento parcial e devolução ao fornecedor são evoluções do módulo. A atualização automática de custos cadastrais, métodos de custeio e registros financeiros exigem planejamento próprio.

A Sprint 07 entrega o ponto de venda em `/gestao/pdv/`. O operador consulta produtos disponíveis, monta a venda, informa o método usado e registra a saída de estoque. A central de pedidos exibe a situação **Registrado no PDV**.

A Sprint 08 integra o controle de caixa ao PDV. Inclui abertura por operador, suprimento, sangria, separação por meio de pagamento, conferência cega, fechamento auditável e relatório imprimível. Estorno, comprovante fiscal e integração com provedores permanecem como evoluções.

A Sprint 09 entrega gestão financeira demonstrativa com contas a pagar e receber, liquidações integrais, origem rastreável, relatórios, saldo projetado e CSV. Compras recebidas e pedidos online podem originar títulos previstos. As vendas do PDV entram mediante registro autorizado. A Sprint 10 poderá consumir as séries diárias e os totais da API para os dashboards analíticos.

Siga os [comandos do README](../README.md#executar-localmente-no-windows). O MVP local contempla as etapas de catálogo, controle de estoque, checkout e indicadores gerenciais. A integração financeira real permanece planejada.
