# Arquitetura atual

## Painel gerencial React

O frontend em `frontend/` usa React, TypeScript e Vite. A interface em `/gestao/` consulta a API DRF usando URLs relativas. Em desenvolvimento, o Vite encaminha API e páginas de autenticação ao Django preservando o Host. Para produção, o desenho prevê servir `frontend/dist/` em `/gestao/` e encaminhar a API e demais rotas ao Django na mesma origem.

| Endpoint em `/api/v1/` | Acesso |
| --- | --- |
| `me/` e `me/permissoes/` | Sessão do usuário com MFA confirmado. |
| `gerencial/indicadores/` | MFA e permissões `app.view_produto` e `app.view_pedido`. |
| `produtos/` | MFA e permissão `app.view_produto`. Paginação e filtro `estoque_baixo=1`. |
| `categorias/` | MFA e permissão `app.view_categoria`. Lista paginada. |

A API usa autenticação por sessão e respostas privadas sem cache. O Django estabelece a marca de MFA após o segundo fator e renova a sessão. O login do Django Admin sozinho exige confirmação adicional para acessar o painel. As permissões são verificadas em cada chamada. Os indicadores compartilham a mesma consulta do painel HTML, e a serialização de produtos exclui o preço de custo.

### Cadastro de produtos e categorias

As coleções `produtos/` e `categorias/` aceitam GET paginado e POST. Os detalhes `produtos/<id>/` e `categorias/<id>/` aceitam GET e PATCH. Além da permissão de consulta, o POST exige `add` e o PATCH exige `change` do modelo correspondente. A API cadastral oferece desativação de produtos pelo campo `ativo`. Produtos novos começam com saldo zero e alterações cadastrais salvam apenas os campos enviados, preservando o saldo atualizado pelo checkout. O preço de custo é aceito na gravação e omitido das respostas.

Use `q` para buscar nome ou SKU em produtos e nome em categorias. A lista de produtos aceita `categoria=<id>`, `ativo=0|1` e `estoque_baixo=1`. O upload usa multipart e a mesma sanitização de imagens do Django Admin. O React busca o token mascarado em `me/csrf/` e o envia em `X-CSRFToken` com a sessão Django. O cadastro de produtos no React usa a permissão de consulta de categorias para preencher o seletor.

As páginas `/gestao/produtos/` e `/gestao/categorias/` usam o mesmo layout da visão geral. Ao servir o build, configure o retorno do `index.html` para as rotas internas sob `/gestao/`.

O sistema é um monólito Django com HTML renderizado no servidor e JavaScript por página. `manage.py` usa `sistema/settings.py`. O roteamento fica em `sistema/urls.py`, com entradas WSGI e ASGI disponíveis em `sistema/`.

| Componente | Responsabilidade atual |
| --- | --- |
| `app/` | Páginas públicas, catálogo persistido, carrinho, checkout, pagamento simulado e modelos de pedido. |
| `cadastro/` | Cadastro, grupo inicial de cliente e confirmação do endereço de e-mail. |
| `login/` | Login, segunda etapa por código, logout e redirecionamento por grupo. |
| `painel/` | Views de perfis internos e atribuição de grupos. |
| `templates/` | Layout base, navegação e rodapé compartilhados. Os apps têm templates próprios para suas telas. |
| `static/` | CSS global e por página, com JavaScript para catálogo, contato, home e Sobre. |

## Fluxo de compra

1. A página do catálogo consulta produtos ativos pelo ORM. Busca, categoria e página são parâmetros de leitura. A mídia dos produtos usa armazenamento local no desenvolvimento.
2. O navegador envia o ID e a quantidade por POST com CSRF. A sessão guarda esses dois dados e uma chave única de confirmação. O resumo consulta preço e disponibilidade a cada leitura.
3. O checkout exige conta autenticada e POST. Dentro de uma transação, cria o pedido, abate o saldo disponível com atualização condicional, grava os itens pelo preço atual e calcula o total em Decimal. Se faltar uma unidade em qualquer item, toda a transação é revertida.
4. O identificador único do checkout permite recuperar o mesmo pedido em um reenvio. O comprador só consulta os próprios pedidos. A escolha simulada de Pix, cartão ou boleto mantém o pedido pendente.

## Identidade e acesso

O cadastro usa `User` e `Group` do Django. Cria uma conta inativa e associa o grupo `cliente`. A ativação usa um token Django. O login confere e-mail e senha, cria um `TwoFactorCode` associado ao usuário e guarda o ID do desafio na sessão pré-autenticação. A sessão autenticada é criada após a confirmação do código. As páginas legadas de perfil consultam grupos pelo nome. O painel gerencial verifica permissões de consulta no backend, e o Admin usa os controles nativos do Django.

## Persistência

| Registro | Estrutura atual |
| --- | --- |
| `Categoria` e `Produto` | Cada produto pertence a uma categoria e tem SKU único, preços decimais, estoque atual e mínimo, situação e datas. O Admin valida e regrava as imagens enviadas. |
| `Pedido` | Vínculo com o comprador, nome histórico, chave única de confirmação, total, status, método e data. |
| `ItemPedido` | Vínculos com pedido e produto, nome e preço praticados na compra e quantidade. O produto pode estar ausente nos itens anteriores à migração do catálogo. |
| `TwoFactorCode` | Desafio de autenticação por usuário com prazo de validade e registro de uso. |
| Sessão | Carrinho, versão da confirmação e estado temporário da autenticação. |

O SQLite na raiz é o banco de desenvolvimento. O painel exige as permissões de consulta de produtos e de pedidos. Seu indicador de estoque baixo contabiliza produtos cujo saldo é igual ou inferior ao mínimo, inclusive inativos. A migração 0003 preserva os registros anteriores e tenta vincular pedidos legados ao comprador pelo nome de usuário e data da conta. Pedidos sem correspondência permanecem disponíveis à administração.

O comando de demonstração usa os SKUs como identificadores estáveis. Registra entradas apenas para produtos novos com saldo inicial positivo. Repetir a carga preserva estoques e preços editados. O fluxo financeiro é demonstrativo.

## Movimentações de estoque

A migração `0004_movimentacao_estoque` cria o histórico e mantém os saldos existentes. O saldo registrado antes da implantação é a base de partida. A primeira movimentação captura esse saldo no campo `saldo_anterior` e o serviço registra as mudanças posteriores.

Entradas e saídas recebem a quantidade movimentada. Ajustes recebem o saldo contado e gravam a diferença. O serviço bloqueia o produto com uma escrita antes de ler o saldo. A atualização e o histórico usam a mesma transação. A chave UUID identifica a operação e um reenvio com os mesmos dados retorna a movimentação original. A reutilização da chave com dados diferentes retorna HTTP 409.

O checkout registra saída por pedido dentro da transação existente. O cancelamento muda um pedido pendente e repõe somente as baixas comprovadas pelo histórico, na mesma transação. Pedidos legados sem esse histórico exigem conciliação manual. A segunda confirmação de um cancelamento registrado retorna o mesmo estado.

Todas as rotas a seguir usam a base `/api/v1/`, sessão Django e MFA. POST exige CSRF. Clientes ficam fora do módulo. A atribuição de permissões continua explícita por conta ou grupo.

| Rotas | Permissões |
| --- | --- |
| GET `estoque/` e `estoque/baixo/` | `app.view_produto` |
| GET `estoque/movimentacoes/` | `app.view_movimentacaoestoque` |
| POST `estoque/entradas/`, `estoque/saidas/` e `estoque/ajustes/` | `app.view_produto` e `app.add_movimentacaoestoque` |
| POST `pedidos/<id>/cancelar/` | `app.view_pedido` e `app.cancelar_pedido_estoque` |

As consultas são paginadas. Os filtros de saldo aceitam `produto` e `q`. O histórico também aceita `tipo`, `inicio` e `fim` em datas ISO para o fuso do Django. Os registros históricos têm acesso somente de leitura pelo Django Admin e pela API. O saldo aparece como somente leitura no cadastro do produto.

## Central administrativa de pedidos

A migração `0005_historico_pedido` cria um registro de situações para pedidos existentes e futuros. Somente eventos ocorridos após a migração são registrados. A criação pelo checkout usa a chave do checkout. O cancelamento reutiliza o serviço de estoque e registra um único evento, com chave determinística por pedido. Situação, saldo e histórico são gravados na mesma transação. Novas tentativas de cancelar um pedido já tratado retornam o estado atual e preservam o motivo original. Pedidos sem comprovação integral das baixas exigem conciliação antes de automatizar a reposição.

| Rota sob `/api/v1/` | Permissões |
| --- | --- |
| GET `pedidos/`, `pedidos/<id>/` e `pedidos/<id>/itens/` | `app.view_pedido` |
| GET `pedidos/indicadores/` | `app.view_pedido` |
| GET `pedidos/<id>/historico/` | Consulta e `app.view_historicopedido` |
| GET `pedidos/<id>/estoque/` | Consulta e `app.view_movimentacaoestoque` |
| POST `pedidos/<id>/cancelar/` com `motivo` | Consulta e `app.cancelar_pedido_estoque` |
| GET `pedidos/exportar/` | Consulta e `app.exportar_pedidos` |

O administrador pode atribuir essas permissões no Django Admin, em Usuários ou Grupos. Conceda primeiro a consulta e adicione somente as ações necessárias ao papel. Nenhum grupo recebe novas permissões pela migração. As interfaces de compra continuam limitadas ao comprador. As rotas administrativas exigem MFA e o POST exige CSRF.

As listas são paginadas em 12 registros. Listagem, indicadores e CSV compartilham filtros por `numero`, `status`, `metodo` (inclusive `sem_metodo`), `inicio` e `fim` em ISO no fuso do Django. A consulta autoriza `ordem=data|-data|valor|-valor`. A contagem de itens soma as quantidades. O CSV exclui o comprador, preserva os valores registrados e exige filtros mais restritos acima de mil pedidos.

Valor de pedido e receita são métricas distintas. O valor total inclui todos os pedidos selecionados, enquanto os subtotais de pendentes e cancelados são exibidos separadamente. Pedidos pagos no cadastro legado carecem de comprovação financeira. Por isso as métricas de contagem de pagamentos confirmados e receita retornam `null` até a integração com uma fonte confiável.

## Fornecedores e compras

`Fornecedor` guarda nome e situação, com documento e contato opcionais. CPF e CNPJ são normalizados e validados pelo dígito verificador. A unicidade vale para documentos preenchidos. A relação protegida com `Compra` preserva o vínculo mesmo depois da desativação. Cada `ItemCompra` referencia um produto existente e guarda quantidade, custo unitário e subtotal. O serviço calcula valores em `Decimal`. Um rascunho tem até 100 produtos distintos e os itens retirados permanecem registrados como inativos. `HistoricoCompra` identifica a operação, situações, responsável, data e motivo de cancelamento.

O fluxo é **Rascunho → Aguardando recebimento → Recebida**. A edição é restrita ao rascunho. O cancelamento exige motivo e está disponível em rascunho ou aguardando. Um fornecedor ativo é exigido para cadastrar, editar e confirmar a ordem. O recebimento de uma ordem já confirmada continua possível após a desativação do fornecedor.

Em `app/compras.py`, o recebimento integral serializa as transições concorrentes e chama `app/estoque.py` para cada item. A chave determinística e a referência única de `MovimentacaoEstoque` ao item impedem uma segunda entrada. Estado, histórico, movimentos e saldos pertencem à mesma transação. Em caso de conflito transitório de escrita do SQLite, a API pode retornar 409. É seguro reenviar o recebimento. A migração `0006_fornecedores_compras` deixa em branco a nova referência nos movimentos anteriores.

| Rota sob `/api/v1/` | Permissões |
| --- | --- |
| GET `fornecedores/` e `fornecedores/<id>/` | `app.view_fornecedor` |
| POST `fornecedores/` | Consulta de fornecedor e `app.add_fornecedor` |
| PATCH `fornecedores/<id>/` | Consulta de fornecedor e `app.change_fornecedor`. Desative com `ativo: false`. |
| GET `compras/`, `compras/<id>/`, `compras/<id>/historico/` e `compras/indicadores/` | `app.view_compra`. Valores exigem `app.ver_custos_compra`. A contagem de fornecedores exige `app.view_fornecedor`. |
| POST `compras/` | Consulta de compras, `app.add_compra` e `app.ver_custos_compra` |
| PATCH `compras/<id>/` | Consulta de compras, `app.change_compra` e `app.ver_custos_compra` |
| GET `compras/opcoes/produtos/` e `compras/opcoes/fornecedores/` | Consulta de compras, custos e permissão de cadastrar ou editar compra |
| POST `compras/<id>/confirmar/` | Consulta de compras e `app.confirmar_compra` |
| POST `compras/<id>/receber/` | Consulta de compras e `app.receber_compra` |
| POST `compras/<id>/cancelar/` com `motivo` | Consulta de compras e `app.cancelar_compra` |

Atribua permissões em **Admin → Usuários** ou **Grupos**. Nenhum grupo recebe privilégios automaticamente. Os formulários React consultam opções com ID e nome. As listas são paginadas. Fornecedores aceitam `q` e `ativo=0|1`. Compras e seus indicadores aceitam `fornecedor`, `situacao`, `inicio` e `fim`. A API usa sessão, MFA, autorização no backend e CSRF em escritas.

Os valores dos indicadores representam ordens de compra. O recebimento não modifica o custo cadastral nem o preço de venda e não registra pagamentos. Recebimento parcial, devoluções, custo médio, PEPS e outros métodos contábeis permanecem fora do fluxo.

## Ponto de venda

O React serve a tela em `/gestao/pdv/`. A migração `0007_ponto_de_venda` adiciona a permissão `app.operar_pdv`, os métodos Débito e Dinheiro e a situação **Registrado no PDV**. A venda usa `Pedido`, `ItemPedido` e `HistoricoPedido`. O operador autenticado fica no histórico e nas baixas de estoque. A venda de balcão dispensa cadastro de comprador. O checkout da loja mantém Pix, cartão e boleto como opções.

| Rota sob `/api/v1/` | Contrato |
| --- | --- |
| GET `pdv/produtos/` | Nove produtos ativos com saldo por página. `q` busca nome, SKU ou ID interno. `categoria` recebe o ID da categoria. |
| GET `pdv/categorias/` | Categorias com produtos ativos e saldo disponível, paginadas. |
| GET `pdv/caixa/` | Identificação mínima da sessão aberta do operador do PDV. |
| POST `pdv/vendas/` | Recebe `sessao_id`, `chave` UUID, `metodo`, `total_exibido` e até 100 itens com `produto` e `quantidade`. Em dinheiro, exige `valor_recebido` e devolve o troco calculado pelo servidor. |

Todas as rotas exigem sessão, MFA e a permissão de operar o PDV. A escrita exige CSRF. O servidor bloqueia os produtos em ordem de ID, usa os preços do catálogo e compara o total recalculado com o total apresentado. Se o estoque ou o total mudar, a transação reverte o pedido, os itens, o histórico e as baixas. O primeiro registro retorna HTTP 201. O mesmo operador pode repetir o envio com a mesma chave e os mesmos dados para recuperar o registro com HTTP 200. Alterar os dados ou usar outra conta com a chave anterior resulta em HTTP 409.

O método informado registra o recebimento operacional de Pix, débito, crédito ou dinheiro. A confirmação financeira por provedor continua pendente de integração. O cancelamento da central permanece disponível para pedidos pendentes. Estornos de vendas presenciais dependem de um fluxo próprio.

## Controle de caixa

A migração `app.0008_controle_caixa` cria `Caixa`, `SessaoCaixa` e `MovimentoCaixa`. A sessão guarda o nome do caixa na abertura, operador, saldo inicial e os valores finais da conciliação. A venda presencial continua sendo um `Pedido`. As vendas novas vinculam a sessão em `Pedido.sessao_caixa`, e o campo `valor_recebido_pdv` registra o valor entregue em dinheiro antes do troco. A migração deixa o vínculo vazio para pedidos online e PDVs legados. A API de pedidos identifica os PDVs legados pelo campo `pdv_anterior_ao_caixa`.

Uma restrição única parcial por caixa e outra por operador limitam as sessões abertas. O SQLite serializa as escritas. O serviço bloqueia o cadastro na abertura e a sessão nas movimentações, nas vendas e no fechamento antes de ler seu estado. Venda, itens, histórico, saldo de estoque, sessão e movimento de dinheiro pertencem à mesma transação. Uma transação de fechamento posterior a uma venda inclui a venda no saldo. Uma venda com chave nova após fechamento é rejeitada.

A abertura, o suprimento, a sangria, a venda e o fechamento têm chaves UUID. O reenvio com os mesmos dados recupera o registro original, inclusive se a sessão tiver sido encerrada depois da operação. Dados diferentes com a mesma chave recebem conflito. A consulta de um caixa alheio depende de permissão. Movimentação, fechamento e venda são restritos à conta que abriu a sessão.

**Saldo físico esperado** · Saldo inicial + vendas líquidas em dinheiro + suprimentos − sangrias. O troco é a diferença entre o dinheiro entregue e o total oficial do pedido. O movimento de caixa guarda o valor líquido uma vez. Pix, débito e crédito entram apenas nos totais por método. A sangria acima do saldo é rejeitada.

O formulário de conferência oculta o saldo esperado e pede primeiro o valor contado. O backend calcula `divergência = contado − esperado` e exige justificativa quando diferente de zero. O fechamento armazena os saldos finais e a pessoa responsável. Sessões encerradas e movimentações são somente leitura. O relatório usa os registros finalizados e pode ser impresso pelo navegador. Os valores são demonstrativos.

| Rota sob `/api/v1/` | Permissões e contrato |
| --- | --- |
| GET `caixa/caixas/` | Gerenciar, abrir ou consultar sessões. Lista paginada com `q` e `ativo=0\|1`. Apenas gestores enxergam inativos. |
| POST `caixa/caixas/`, GET/PATCH `caixa/caixas/<id>/` | `app.gerenciar_caixas`. Cadastro e atualização de nome, descrição e situação. Só é possível desativar um caixa sem sessão aberta. |
| GET `caixa/sessoes/atual/` | `app.consultar_caixa_proprio` ou `app.consultar_outros_caixas`. Retorna a sessão própria ou `null` no campo `sessao`. |
| POST `caixa/sessoes/abrir/` | `app.abrir_caixa`. Envie `caixa_id`, `saldo_inicial` e `chave`. |
| GET `caixa/sessoes/` | Consulta própria ou outras. Lista paginada com `caixa`, `operador`, `situacao`, `inicio` e `fim`. O período filtra pela data de abertura no fuso do Django. |
| GET `caixa/sessoes/<id>/`, `resumo/` e `movimentos/` | Consulta própria ou outras, com isolamento por sessão. Movimentos são paginados. |
| POST `caixa/sessoes/<id>/sangria/` ou `suprimento/` | `app.registrar_sangria` ou `app.registrar_suprimento`. Envie `valor`, `motivo` e `chave`. |
| POST `caixa/sessoes/<id>/fechar/` | `app.fechar_caixa`. Envie `valor_contado`, `chave` e `justificativa` se houver divergência. |
| GET `caixa/sessoes/<id>/relatorio/` | Consulta própria ou outras e `app.consultar_relatorios_caixa`. Disponível após o fechamento. |
| GET `pdv/caixa/`, POST `pdv/vendas/` | `app.operar_pdv`. A consulta expõe somente a identificação mínima da sessão própria aberta. |

O saldo esperado, a divergência e a justificativa exigem `app.consultar_divergencias_caixa` além do acesso à operação ou à sessão. Os componentes do resumo podem ser usados para estimar o saldo. A conferência cega oculta a comparação automática na etapa de contagem. Todos os endpoints de caixa operam em `DJANGO_ENV=development` com sessão Django, MFA e CSRF em escritas.

## Gestão financeira demonstrativa

A migração `app.0009_gestao_financeira` cria cinco tabelas sem preenchimento retroativo. `CategoriaFinanceira` classifica títulos por natureza. `ContaFinanceira` representa uma posição de caixa ou bancária demonstrativa, com data e saldo inicial definidos no cadastro. O saldo inicial é uma posição de partida. Nome e situação são editáveis. A natureza da categoria e a base da conta são fixas.

`TituloFinanceiro` representa compromissos a pagar e a receber no mesmo modelo. Guarda origem, valor, competência, vencimento, situação, categoria e responsável. A edição é restrita a títulos pendentes. As referências da origem ficam fixas mesmo após cancelamento, preservando o limite de um título por compra ou pedido. `LiquidacaoFinanceira` tem vínculo único com o título e guarda conta, data e responsável. O valor vem do título, que fica imutável após a liquidação. `EventoFinanceiro` armazena cadastro, edição, liquidação e cancelamento com UUID, responsável, data, motivo e os campos alterados.

| Origem | Regra de integração |
| --- | --- |
| Manual | Previsto no cadastro. Uma conta a pagar pode referenciar um fornecedor ativo. |
| Compra recebida | Vinculação explícita. O backend usa o fornecedor e o total da ordem. O recebimento atualiza estoque e a liquidação do título exige uma confirmação posterior. |
| Pedido online | Vinculação explícita por um título previsto com o valor oficial. Pedidos pendentes e pagamentos legados exigem conferência antes de liquidar. Um título ativo impede o cancelamento do pedido até a resolução financeira. Um título liquidado exige tratamento fora deste fluxo. |
| Venda presencial | Registro demonstrativo explícito de uma venda com sessão de caixa. Dinheiro exige movimento físico correspondente e conta financeira do tipo caixa. Pix, débito e crédito usam conta bancária demonstrativa. O valor é o total da venda, líquido de troco. A competência usa a data da venda e a liquidação usa a data do reconhecimento. |
| Operações físicas do caixa | Abertura, sangria, suprimento e fechamento permanecem no histórico da sessão. Transferências internas também ficam fora de receitas e despesas. |

A exclusividade das origens e da liquidação é garantida no banco. O serviço adquire a escrita no SQLite antes de verificar estado, valor e chave. Título, liquidação e histórico são gravados na mesma transação. Reenvios da mesma ação, com a mesma chave, conta de usuário e dados recuperam o resultado. A chave com dados diferentes retorna conflito. Liquidação e cancelamento exigem motivo. O módulo consulta dados do caixa sem reescrever o saldo físico.

**Regime de caixa** usa a data da liquidação e soma apenas os registros liquidados. A posição global soma os saldos iniciais e entradas, menos as saídas, até a data atual. **Competência** e **vencimento** são opções de filtro na lista de títulos. Um título é vencido se está pendente e seu vencimento é anterior à data atual no fuso do Django. O saldo projetado soma os recebimentos previstos e deduz todos os pagamentos pendentes do saldo atual. A projeção é demonstrativa e representa posição de caixa.

| Rota sob `/api/v1/financeiro/` | Uso e permissão adicional a `app.consultar_financeiro` |
| --- | --- |
| GET `categorias/`, `contas/` e seus detalhes | Consultas de cadastro. Listas paginadas com busca `q` e situação `ativa`. |
| POST `categorias/`, `contas/`; PATCH nos detalhes | `app.gerenciar_cadastros_financeiros`. |
| GET `pagar/`, `receber/` e seus detalhes | Títulos paginados. Aceitam `q`, `situacao`, `categoria`, `origem`, `inicio`, `fim` e `referencia` (vencimento, competência ou liquidação). |
| POST `pagar/`, `receber/`; PATCH nos detalhes | `app.cadastrar_titulo_financeiro` no POST e `app.editar_titulo_financeiro` no PATCH. O valor vinculado vem da origem. |
| POST `pagar/<id>/liquidar/` ou `receber/<id>/liquidar/` | `app.liquidar_titulo_financeiro`. Envie `conta_id`, `motivo` e `chave`. |
| POST `pagar/<id>/cancelar/` ou `receber/<id>/cancelar/` | `app.cancelar_titulo_financeiro`. Envie `motivo` e `chave`. |
| GET `origens/` | Lista opções por `tipo` e `numero`, paginada. Compra exige `app.view_compra` e `app.ver_custos_compra`. Pedidos e PDV exigem `app.view_pedido`. Fornecedor manual exige `app.view_fornecedor`. Os vínculos também validam essas permissões. |
| POST `pdv/registrar/` | Cadastro, liquidação e `app.view_pedido`. Envie `pedido_id`, `categoria_id`, `conta_id`, `motivo` e `chave`. |
| GET `historico/` | Auditoria paginada por título, evento, categoria, natureza, origem e período. |
| GET `indicadores/`, `saldos/`, `fluxo/` | `app.consultar_relatorios_financeiros`. Posição consolidada, saldos paginados e fluxo liquidado paginado. Filtros de período, categoria, origem, natureza e conta afetam o fluxo e a série de liquidações, enquanto a posição global permanece completa. Sem datas explícitas, a série usa o mês corrente até hoje. |
| GET `exportar/` | Relatórios e `app.exportar_financeiro`. Modos `titulos` ou `fluxo`, filtros equivalentes às listas e limite de mil linhas. |

As rotas operam em `DJANGO_ENV=development`. O módulo não processa pagamentos, transferências, estornos, valores parciais, recebimentos retroativos ou confirmações bancárias. Vendas presenciais legadas sem sessão, diferenças entre fornecedores e pagamentos simulados do checkout exigem conferência manual. Pagamentos legados continuam sem comprovação bancária no módulo de pedidos.
