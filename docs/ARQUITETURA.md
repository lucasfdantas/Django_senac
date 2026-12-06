# Arquitetura atual

O sistema é um monólito Django com HTML renderizado no servidor e JavaScript por página. `manage.py` usa `sistema/settings.py`. O roteamento fica em `sistema/urls.py`, com entradas WSGI e ASGI disponíveis em `sistema/`.

| Componente | Responsabilidade atual |
| --- | --- |
| `app/` | Páginas públicas, catálogo em HTML, carrinho, checkout, pagamento simulado e modelos de pedido. |
| `cadastro/` | Cadastro, grupo inicial de cliente e confirmação do endereço de e-mail. |
| `login/` | Login, segunda etapa por código, logout e redirecionamento por grupo. |
| `painel/` | Views de perfis internos e atribuição de grupos. |
| `templates/` | Layout base, navegação e rodapé compartilhados. Os apps têm templates próprios para suas telas. |
| `static/` | CSS global e por página, com JavaScript para catálogo, contato, home e Sobre. |

## Fluxo de compra

1. O navegador renderiza cartões fixos do catálogo. O JavaScript envia ID, nome, preço e quantidade para a view de adição, com token CSRF.
2. A view guarda os itens na sessão. Um processador de contexto alimenta o contador da barra de navegação.
3. A listagem calcula o total, grava esse valor na sessão e oferece o link de checkout.
4. O checkout exige autenticação e cria pedido e itens dentro de `transaction.atomic()`. Em seguida, o usuário escolhe um método de pagamento simulado.
5. As views de pagamento e sucesso consultam o pedido pelo ID e pelo nome de usuário gravado.

## Identidade e acesso

O cadastro usa `User` e `Group` do Django. Cria uma conta inativa e associa o grupo `cliente`. A ativação usa um token Django. O login confere e-mail e senha, cria um `TwoFactorCode` associado ao usuário e guarda seu ID na sessão pré-autenticação. A sessão autenticada é criada após a confirmação do código. O painel consulta grupos pelo nome e o Admin usa os controles nativos do Django.

## Persistência

| Registro | Estrutura atual |
| --- | --- |
| `Pedido` | Nome de usuário textual, total decimal, status, método e data de criação. |
| `ItemPedido` | FK para pedido com remoção em cascata, nome, preço unitário e quantidade. Um pedido possui vários itens. |
| `TwoFactorCode` | FK para usuário com remoção em cascata, código, data e indicador de uso. |
| Sessão | Backend padrão em banco de dados, com carrinho e estado temporário de autenticação. |
| Produtos e pagamentos | O catálogo usa dados fixos. As informações de pagamento ficam no pedido e seguem regras simuladas. |

O SQLite é configurado na raiz. O histórico de esquema inclui duas migrações de `app` e uma de `login`, além das migrações dos componentes nativos do Django. As views lidam diretamente com ORM, sessão e regras de negócio. O primeiro limite a reforçar é a criação de pedidos, onde preço, total e itens devem ser consistentes.
