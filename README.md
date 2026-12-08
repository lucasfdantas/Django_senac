# TechStore — Plataforma Integrada de Gestão Comercial

![Python 3.12+](https://img.shields.io/badge/Python-3.12%2B-3776AB?style=flat-square&logo=python&logoColor=white)
![Django 6.1.4](https://img.shields.io/badge/Django-6.1.4-092E20?style=flat-square&logo=django&logoColor=white)
![Django REST Framework 3.18.3](https://img.shields.io/badge/Django_REST_Framework-3.18.3-A30000?style=flat-square)
![React 19.3.1](https://img.shields.io/badge/React-19.3.1-087EA4?style=flat-square&logo=react&logoColor=white)
![TypeScript 5.9.3](https://img.shields.io/badge/TypeScript-5.9.3-3178C6?style=flat-square&logo=typescript&logoColor=white)

![Vite 8.4.1](https://img.shields.io/badge/Vite-8.4.1-646CFF?style=flat-square&logo=vite&logoColor=white)
![SQLite para desenvolvimento](https://img.shields.io/badge/SQLite-desenvolvimento-003B57?style=flat-square&logo=sqlite&logoColor=white)
![Git para versionamento](https://img.shields.io/badge/Git-versionamento-F05032?style=flat-square&logo=git&logoColor=white)
![Tag local v0.4.0](https://img.shields.io/badge/Tag_local-v0.4.0-475569?style=flat-square)
![Status em desenvolvimento](https://img.shields.io/badge/Status-em_desenvolvimento-905600?style=flat-square)

O TechStore reúne loja virtual e ponto de venda (PDV) em uma operação comercial com catálogo, estoque e pedidos compartilhados. O projeto começou no curso de Desenvolvimento de Sistemas em Python com Django do SENAC e evoluiu para uma aplicação full stack com loja renderizada pelo Django e painel React integrado a uma API REST.

O sistema busca reduzir divergências de estoque entre os canais de venda, evitar lançamentos duplicados em reenvios e facilitar o acompanhamento de pedidos, compras e recebimentos. Foi modelado para uma loja de operação única.

**Estado atual** · A árvore de trabalho em `desenvolvimento-v2` inclui controle de caixa e gestão financeira demonstrativa. A tag local `v0.4.0` registra a versão com PDV da Sprint 07. O projeto está em desenvolvimento e é apresentado como portfólio com demonstração local.

[Funcionalidades](#funcionalidades) · [Arquitetura](#arquitetura) · [Execução local](#executar-localmente-no-windows) · [Validação](#testes-e-validação) · [Roadmap](#limites-e-próximas-etapas)

## Funcionalidades

| Área | O que está implementado |
| --- | --- |
| Loja virtual | Catálogo persistido com busca e filtros, carrinho em sessão, cadastro com ativação por e-mail e checkout com cálculo de preços no servidor. |
| Painel gerencial | Indicadores de produtos, estoque baixo e pedidos por situação. Cadastro de categorias e produtos com controle de acesso. |
| Estoque | Entradas, saídas e ajustes de inventário com registro de quantidade, saldo anterior, saldo posterior e responsável. |
| Central de pedidos | Filtros, detalhes, histórico de situações e exportação CSV. Pedidos pendentes podem ser cancelados com motivo e reposição das baixas rastreáveis. |
| Fornecedores e compras | Cadastro de fornecedores, ordens de compra em rascunho, confirmação e recebimento integral com entrada de estoque rastreável. |
| PDV | Busca de produtos por nome, SKU ou ID, venda de balcão com Pix, débito, crédito ou dinheiro e baixa no mesmo estoque da loja. A venda aparece na central como **Registrado no PDV**. |
| Controle de caixa | Abertura por operador, suprimento, sangria, conferência cega, histórico e relatório de fechamento para impressão. |
| Financeiro | Contas a pagar e receber, cadastros financeiros, liquidação integral demonstrativa, histórico, fluxo por período, saldos e exportação CSV. |

Uma compra de fornecedor dá entrada no estoque no recebimento. O checkout da loja e a finalização no PDV dão baixa nesse saldo. No PDV, o Django recalcula o valor da venda e grava pedido, itens, histórico e baixas em uma transação. O reenvio da mesma operação pela mesma conta pode recuperar a venda registrada sem duplicar o movimento.

## Arquitetura

- A loja virtual usa templates do Django com HTML, CSS e JavaScript.
- O painel gerencial e o PDV usam React e TypeScript, com Vite para desenvolvimento e build.
- O monólito Django expõe a API interna sob `/api/v1/`. A API usa sessão, MFA por código e permissões verificadas no servidor. Operações de escrita usam proteção CSRF.
- A execução local usa o ORM do Django e SQLite. As regras de preço, estoque e autorização ficam no backend.

### Estrutura do repositório

| Caminho | Responsabilidade |
| --- | --- |
| `app/` | Loja pública, modelos de catálogo e pedidos, serviços de estoque e compras, migrações e carga fictícia. |
| `cadastro/`, `login/` | Cadastro, ativação de conta, autenticação e MFA. |
| `painel/` | APIs e interfaces administrativas Django. |
| `frontend/` | Painel React e PDV, incluindo código TypeScript e lockfile npm. |
| `sistema/` | Configurações do projeto Django e roteamento. |
| `templates/`, `static/` | Templates compartilhados e arquivos estáticos da interface Django. |
| `docs/` | Arquitetura, plano de evolução, política de segurança e diagnóstico inicial. |

Consulte [Arquitetura](docs/ARQUITETURA.md) para os contratos e as permissões da API.

## Executar localmente no Windows

Use PowerShell na raiz do repositório. O Django requer Python 3.12 ou superior. Para o frontend, use Node.js 22.12 ou superior na série 22 e npm. O ambiente verificado usou Python 3.14.5, Node.js 22.23.0 e SQLite 3.50.4.

### 1. Preparar e iniciar o Django

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe local.py migrate
.\.venv\Scripts\python.exe local.py popular_catalogo_dev
.\.venv\Scripts\python.exe local.py createsuperuser
.\.venv\Scripts\python.exe local.py runserver 127.0.0.1:8000
```

`popular_catalogo_dev` cria produtos fictícios para demonstração. Antes de migrar um banco de desenvolvimento existente, faça um backup consistente e mantenha a cópia fora do Git. `local.py` prepara o ambiente de desenvolvimento e gera uma chave para o processo quando `SECRET_KEY` está ausente. Para manter sessões entre reinícios, forneça uma chave estável via variável de ambiente.

Para instalação Python offline, reúna os pacotes e suas dependências em `wheels/` e execute `.\.venv\Scripts\python.exe -m pip install --no-index --find-links .\wheels -r requirements.txt`.

### 2. Iniciar o frontend

Abra outro terminal na raiz do repositório e inicie o Vite.

```powershell
Set-Location frontend
npm.cmd ci
npm.cmd run dev
```

Use `127.0.0.1` tanto para o Django quanto para o Vite. O proxy do Vite encaminha as rotas da API e da autenticação para o Django na porta 8000.

| Acesso | Endereço local |
| --- | --- |
| Catálogo da loja | [127.0.0.1:8000/catalogo/](http://127.0.0.1:8000/catalogo/) |
| Django Admin | [127.0.0.1:8000/admin/](http://127.0.0.1:8000/admin/) |
| Painel gerencial | [127.0.0.1:5173/gestao/](http://127.0.0.1:5173/gestao/) |
| Ponto de venda | [127.0.0.1:5173/gestao/pdv/](http://127.0.0.1:5173/gestao/pdv/) |
| Controle de caixa | [127.0.0.1:5173/gestao/caixa/](http://127.0.0.1:5173/gestao/caixa/) |
| Financeiro | [127.0.0.1:5173/gestao/financeiro/](http://127.0.0.1:5173/gestao/financeiro/) |

### 3. Experimentar os fluxos

Os e-mails de ativação e os códigos de MFA são gravados na pasta local `.dev-mail/`. Entre no painel pelo fluxo de login e conclua o MFA. Para contas de teste, ajuste no Django Admin apenas as permissões necessárias. A visão geral exige `app.view_produto` e `app.view_pedido`. O PDV exige `app.operar_pdv`. Consulte a matriz de permissões para os demais módulos. [Arquitetura](docs/ARQUITETURA.md)

1. No painel, cadastre um fornecedor ativo em **Fornecedores** e confirme uma ordem em **Compras**. Registre o recebimento integral para lançar a entrada no estoque.
2. Em **Caixa → Cadastros**, cadastre um caixa ativo com uma conta que tenha `app.gerenciar_caixas`. Na conta de operação, conceda `app.abrir_caixa`, `app.consultar_caixa_proprio` e `app.operar_pdv`. Abra a sessão em **Caixa → Sessão atual** com um saldo fictício.
3. Venda um produto fictício em dinheiro no PDV e informe o valor recebido. Confira o pedido, o troco e a baixa no estoque. Se perder a resposta, mantenha a aba aberta e use **Reenviar venda** com a mesma conta.
4. Registre um suprimento e uma sangria com as permissões correspondentes. Em **Conferir e fechar caixa**, informe o dinheiro contado. Justifique sobras ou faltas. Use **Histórico** para consultar a sessão e abra **Relatório de fechamento** para imprimir com a permissão de relatórios.
5. Na loja, cadastre e ative uma conta de cliente, monte um carrinho e finalize um pedido de demonstração. A venda online independe de sessão de caixa.

O saldo físico considera saldo inicial, vendas em dinheiro líquidas do troco, suprimentos e sangrias. Pix, crédito e débito aparecem em totais separados. A matriz completa de acessos está na documentação da Sprint 08. [Controle de caixa](docs/ARQUITETURA.md#controle-de-caixa)

### Experimentar o financeiro

Em **Financeiro**, cadastre categorias a pagar e a receber e uma conta demonstrativa com saldo inicial. Cadastre um compromisso manual ou vincule uma compra recebida ou um pedido online. Confirme a liquidação integral com uma conta e um motivo para ver o efeito em **Fluxo de caixa**. Em **Contas a receber → Registrar venda PDV**, concilie explicitamente uma venda com sessão de caixa e confira seu lançamento demonstrativo. O saldo da gaveta continua no módulo Caixa.

Use `app.consultar_financeiro` para visualizar o módulo. Conceda as demais permissões conforme a operação e utilize dados fictícios. [Regras e permissões do financeiro](docs/ARQUITETURA.md#gestão-financeira-demonstrativa)

## Testes e validação

A validação da Sprint 09 registrou **108 testes Django aprovados**, incluindo concorrência, reversão transacional, integração com compras e PDV, permissões e CSV. O system check, a verificação de migrações, o `pip check`, o typecheck e o build passaram. O fluxo autenticado pelo proxy do Vite passou com dados fictícios, incluindo MFA, CSRF, liquidação, contas previstas, registro de venda do PDV e exportação. O `npm audit` ficou inconclusivo por falha de DNS. A validação visual e de responsividade ficou pendente porque o navegador não alcançou a instância isolada.

```powershell
.\.venv\Scripts\python.exe local.py test --noinput
.\.venv\Scripts\python.exe local.py makemigrations --check --dry-run
Set-Location frontend
npm.cmd run typecheck
npm.cmd run build
npm.cmd audit
```

## Limites e próximas etapas

- O checkout simula a seleção de pagamento. O financeiro registra liquidações demonstrativas por confirmação explícita. A integração com provedores, a cobrança bancária e a conciliação automática seguem planejadas.
- Recebimento parcial, devolução ao fornecedor, estorno de venda presencial e comprovante fiscal seguem planejados.
- A execução documentada usa SQLite e e-mail em arquivo local. A publicação requer configuração e validação do ambiente de produção.

Use dados fictícios em demonstrações e mantenha credenciais, bancos locais, backups e e-mails de desenvolvimento fora do Git. [Política de segurança](docs/SEGURANCA.md)

A sequência de evolução e os critérios de entrega estão no [Roadmap](docs/ROADMAP.md). O [diagnóstico inicial](docs/DIAGNOSTICO.md) registra o estado do projeto antes das implementações descritas aqui.
