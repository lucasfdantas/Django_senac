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

## Execução local futura no Windows

Execute em PowerShell, na raiz do repositório, depois que esta etapa de preparação for concluída e o Python 3.12 estiver instalado. Use o interpretador da `.venv` diretamente para dispensar ativação ou mudanças na política de execução.

```powershell
py -0p
py -3.12 --version
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m pip check
.\.venv\Scripts\python.exe manage.py check
.\.venv\Scripts\python.exe manage.py migrate
.\.venv\Scripts\python.exe manage.py runserver 127.0.0.1:8000
```

O servidor local usa `127.0.0.1:8000`. A migração cria o banco SQLite e as tabelas. O link de ativação e o código de login aparecem no terminal do servidor. A ativação pode exigir a correção da barra duplicada na URL gerada, conforme o diagnóstico. O estado atual é adequado a uma demonstração local com dados de teste.

Para acessar o Admin futuramente, crie uma conta administrativa local depois de aplicar as migrações.

```powershell
.\.venv\Scripts\python.exe manage.py createsuperuser
```

O Admin local usa `127.0.0.1:8000/admin/`. A criação do primeiro produto no Admin pertence à etapa de catálogo.
