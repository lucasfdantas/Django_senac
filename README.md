# Sistema Django Senac

Este projeto é uma aplicação web em Django para um sistema de loja/comércio com autenticação de usuários, cadastro, ativação por e-mail, autenticação em duas etapas (MFA), carrinho de compras e painel de gestão por perfil de usuário.

## Tecnologias

- Python
- Django 6.1.4 (versão fixada em requirements.txt)
- SQLite
- HTML, CSS e JavaScript
- Templates do Django

## Funcionalidades principais

- Página inicial com destaque de produtos
- Catálogo de produtos
- Carrinho de compras em sessão
- Checkout com pedido e confirmação
- Cadastro de usuários
- Ativação de conta via e-mail
- Login com MFA (código temporário)
- Painel por perfil: administração, diretoria, gerência, supervisão, atendente e caixa
- Integração com Django Admin

## Estrutura do projeto

```text
django_senac/
├── app/
│   ├── templates/
│   ├── views.py
│   ├── models.py
│   └── ...
├── cadastro/
│   ├── templates/
│   ├── views.py
│   └── ...
├── login/
│   ├── templates/
│   ├── views.py
│   ├── utils.py
│   └── ...
├── painel/
│   ├── templates/
│   ├── views.py
│   └── ...
├── sistema/
│   ├── settings.py
│   ├── urls.py
│   └── ...
├── static/
├── templates/
├── manage.py
├── db.sqlite3
├── requirements.txt
├── README.md
└── ...
```

## Requisitos

- Python 3.12 a 3.14
- pip
- Ambiente virtual (recomendado)

## Executar localmente no Windows

Use o Python da .venv na raiz do projeto. O arquivo local.py prepara o ambiente de desenvolvimento, limita os hosts ao loopback e fornece uma chave aleatória ao processo se SECRET_KEY estiver ausente. O servidor de desenvolvimento escuta em 127.0.0.1. Para conservar sessões entre reinícios, forneça uma chave estável por variável de ambiente, fora do Git. O arquivo .env.example serve de referência para os nomes das variáveis.

~~~powershell
.\.venv\Scripts\python.exe -m pip check
.\.venv\Scripts\python.exe local.py migrate
.\.venv\Scripts\python.exe local.py popular_catalogo_dev
.\.venv\Scripts\python.exe local.py test
.\.venv\Scripts\python.exe local.py runserver 127.0.0.1:8000
~~~

Em uma instalação offline, use uma pasta local contendo os pacotes do requirements.txt e suas dependências. A instalação usa apenas a origem informada.

~~~powershell
.\.venv\Scripts\python.exe -m pip install --no-index --find-links .\wheels -r requirements.txt
.\.venv\Scripts\python.exe -m django --version
~~~

Acesse o catálogo em /catalogo/ e o carrinho em /carrinho/lista/. Cadastro, ativação e login em duas etapas usam e-mails locais na pasta ignorada .dev-mail/. O checkout dá baixa no estoque e registra um pedido pendente. A escolha de um meio de pagamento serve à demonstração e não gera cobrança.

### Administrar e testar permissões

Use uma conta local de staff com as permissões necessárias em /admin/. Uma instalação nova pode criar sua primeira conta administrativa com o comando abaixo. A gestão do catálogo inclui categorias, produtos, preços, imagens, níveis de estoque e disponibilidade. Pedidos e itens são consultados em modo de leitura.

~~~powershell
.\.venv\Scripts\python.exe local.py createsuperuser
~~~

O painel em /painel/gerencial/ exige as permissões app.view_produto e app.view_pedido. Atribua-as pelo Admin à conta ou ao grupo autorizado. O comando criar_usuarios_dev continua disponível para experimentar os perfis. Cada senha é definida pelo operador sem eco. O comando popular_catalogo_dev acrescenta seis produtos fictícios na primeira execução em banco vazio e preserva as alterações locais nas execuções seguintes.

## Fluxo de uso

### Painel gerencial em React

Use Node.js 22.12 ou superior na série 22 e npm. Em um terminal na raiz, instale as dependências Python e inicie o Django.

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe local.py runserver 127.0.0.1:8000
```

Em outro terminal, use o lockfile para reproduzir a instalação do frontend.

```powershell
Set-Location frontend
npm.cmd ci
npm.cmd run dev
```

Abra o [painel React local](http://127.0.0.1:5173/gestao/) e use o link de autenticação do painel. Conclua o MFA com o código entregue na pasta local `.dev-mail/`. O painel exige as permissões `app.view_produto` e `app.view_pedido`. O proxy aponta para Django em `127.0.0.1:8000`. Use o mesmo endereço `127.0.0.1` no navegador para manter os cookies no mesmo host.

Validação do Django na raiz e do frontend em `frontend/`.

```powershell
.\.venv\Scripts\python.exe local.py test --noinput
Set-Location frontend
npm.cmd run typecheck
npm.cmd run build
npm.cmd audit
```

Pelo menu lateral, abra **Produtos** ou **Categorias**. A consulta exige a permissão `view` do modelo. Para cadastrar e editar, atribua também `add` e `change`, respectivamente. No formulário de produto, a lista de categorias exige `app.view_categoria`. Produtos cadastrados pela API começam com saldo zero. O painel permite configurar o estoque mínimo e desativar produtos mantendo o histórico de pedidos.

### Estoque no painel React

Após executar `local.py migrate`, abra [Estoque](http://127.0.0.1:5173/gestao/estoque/). Use **Movimentar** na linha do produto para registrar uma entrada, saída ou contagem de inventário. Para ajustes, informe o saldo contado. Os acessos de consulta, histórico, movimentação e cancelamento são descritos em [Arquitetura](docs/ARQUITETURA.md#movimentações-de-estoque).

### Central de pedidos

Após executar `local.py migrate`, acesse [Pedidos](http://127.0.0.1:5173/gestao/pedidos/) com uma conta autorizada e confirme o MFA. Use os filtros para consultar pedidos e exportar até mil registros por arquivo CSV. O detalhe mostra os preços registrados na compra e, conforme as permissões, histórico, estoque relacionado e cancelamento com motivo obrigatório.

Os indicadores mostram valores dos pedidos. A confirmação financeira permanece indisponível enquanto a loja opera em modo de demonstração. Consulte [rotas e permissões](docs/ARQUITETURA.md#central-administrativa-de-pedidos).

### Fluxo da loja

- Usuário acessa a página inicial e navega pelo catálogo
- Faz cadastro na rota `/cadastro/`
- Recebe link de ativação por e-mail
- Realiza login e confirma código MFA
- Adiciona produtos ao carrinho
- Finaliza compra e recebe confirmação do pedido
- Usuários com grupos específicos têm acesso ao painel administrativo

## Observações

- O sistema usa SQLite em desenvolvimento, o que facilita testes locais.
- O envio de e-mails em produção pode exigir configuração SMTP e credenciais válidas.

## Licença

Este projeto foi desenvolvido para fins acadêmicos e de estudo.
