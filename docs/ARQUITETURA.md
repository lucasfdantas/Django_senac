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
