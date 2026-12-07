# Diagnóstico técnico do projeto Django SENAC

Auditoria estática registrada em 6 de dezembro de 2026, com base no commit `34f7042`. O projeto serve como base para uma loja comercial. Preços, pagamentos, autenticação e operação interna precisam de evolução antes de receber clientes reais.

## Estado funcional

| Área | Estado | Evidência |
| --- | --- | --- |
| Home, Sobre e navegação | Implementadas para apresentação | Templates e estilos por página. Métricas institucionais fixas. |
| Catálogo | Simulado | A view fornece dois exemplos e o template exibe quatro cartões fixos sem consultar o banco. |
| Carrinho | Implementado com lacunas | Adição por JavaScript, ajuste de quantidade, remoção, contador e persistência em sessão. Origem do preço e cálculo exigem revisão. |
| Checkout | Incompleto | Exige login e grava pedido e itens em transação. Cria pedido por GET e reaproveita um total calculado em outra view. |
| Pagamentos | Simulados | Cartão é aprovado ao selecionar o método, Pix mostra um QR com texto de exemplo e boleto exibe uma linha fixa. |
| Cadastro e ativação | Incompletos | Cria usuário inativo e associa o grupo `cliente`. O link usa localhost e o envio atual vai ao console. |
| Login e segunda etapa | Implementados para desenvolvimento | Senha seguida de código por e-mail com validade de cinco minutos. |
| Painel interno | Incompleto | Views e verificações por grupo existem. Faltam templates e provisionamento reproduzível dos grupos internos. |
| Django Admin | Disponível no código | Rota configurada. Modelos de pedido e item ainda aguardam registro. |
| Contato | Simulado | O JavaScript mostra confirmação local. O servidor apenas renderiza a página. |

## Achados priorizados

| Gravidade | Arquivos | Diagnóstico e melhoria |
| --- | --- | --- |
| Crítica | `app/views.py`, `static/js/catalogo.js` | O preço, o nome e o ID vêm do navegador. O total usa `float` e a sessão pode conter um total defasado ou ausente. Usar catálogo persistido, receber ID e quantidade e calcular com `Decimal` no servidor. |
| Crítica | `app/views.py`, `app/templates/pedidos/sucesso.html` | O status pago pode resultar da seleção do cartão. O QR externo recebe ID e valor do pedido. Integrar um provedor e confirmar por evento autenticado e idempotente. |
| Crítica | `sistema/settings.py` | Chave Django versionada, depuração fixa e hosts irrestritos. Antes de publicar, substituir a chave, configurar segredos por ambiente, hosts, HTTPS e cookies seguros. |
| Alta | `app/views.py`, `sistema/urls.py`, `app/templates/catalogo/lista_carrinho.html` | GET cria pedido, sem proteção contra duplicação. Usar POST com CSRF e impedir duplicação em reenvios concorrentes. |
| Alta | `login/models.py`, `login/views.py`, `sistema/urls.py` | Código gerado com `random`, armazenado em claro e sem limite de tentativas. Verificação e consumo são separados. O Admin tem login próprio. Vincular desafio à tentativa, consumir atomicamente, conferir conta ativa e adotar autenticação forte para contas privilegiadas. |
| Alta | `cadastro/views.py`, `sistema/settings.py` | Ativação fixa localhost e acrescenta uma barra ao caminho. Validação de senha parcial, unicidade de e-mail apenas na aplicação e SMTP de exemplo. Usar formulário validado, política de e-mail único e URL canônica. |
| Alta | `painel/views.py`, `login/views.py`, `templates/include/navbar.html` | A navegação usa indicadores de staff e as views usam grupos. A segunda definição de `painel_redirect` sobrescreve a primeira. Atribuição de grupos ampla e sem auditoria. Definir matriz de acesso e registrar alterações de papéis. |
| Alta | `sistema/management/commands/` | Comandos permitem contas com senha compartilhada e remoção de todas as contas. Restringir ao ambiente de desenvolvimento e proteger as operações. |
| Alta | `requirements.txt`, `README.md` | Django 6.1.1 está atrás do patch de segurança 6.1.4. A indicação Python 3.10+ diverge dos requisitos. Validar novamente o conjunto ao atualizar. |
| Média | `app/models.py` | Pedido referencia o comprador por nome de usuário, sem integridade referencial. Uma renomeação pode impedir a consulta de pedidos anteriores. Planejar vínculo por FK e preservar dados históricos dos itens. |
| Média | `sistema/urls.py`, `sistema/settings.py`, `login/views.py` | Checkout e sucesso têm nomes duplicados, a segunda raiz fica encoberta, o destino de login configurado diverge do nome da rota e logout usa GET. Consolidar as rotas e usar POST para logout. |
| Média | `templates/base.html`, `templates/include/navbar.html`, `static/` | Referências a `js/main.js` e `img/logo.png` ausentes, navbar duplicada e inclusão pelo catálogo dependente de JavaScript. Corrigir os estáticos e verificar navegação e formulários. |
| Média | `*/tests.py` | Os quatro arquivos de teste são modelos iniciais sem casos e nenhum fluxo de CI foi identificado. Priorizar preço, checkout, acesso por proprietário, grupos e expiração de código. |

## Ambiente verificado

| Item | Resultado |
| --- | --- |
| Python no Windows | `py -0p` informou que nenhum interpretador foi encontrado. `python` resolveu para o alias de WindowsApps e falhou ao executar. Nenhuma versão utilizável foi confirmada. |
| Ambiente virtual | Sem ambiente ativo e sem diretórios `.venv`, `venv` ou `env` na raiz. |
| Dependências | As seis versões fixadas existem no PyPI. Python 3.12 é a base sugerida para o Django 6.1.1. A resolução completa e a instalação no Windows ficaram pendentes. |
| Configuração local | `sistema/settings.py` contém a configuração usada pelo `manage.py`. O checkout usa SQLite e e-mails no console. `.env` está ausente e o código atual não lê esse arquivo. `db.sqlite3` está ausente e será criado ao aplicar as migrações em uma etapa posterior. |
| Git antes da preparação | Branch `desenvolvimento-v2` limpa, HEAD `34f7042`, sem upstream exibido. `frontend-teste` e `origin/frontend-teste` apontavam para o mesmo commit. Um commit à frente da referência local `origin/main` (`d5d35f6`). O servidor remoto ficou sem consulta. |

Os pacotes fixados são Django, asgiref, django-dotenv, Pillow, sqlparse e tzdata. `django-dotenv` e Pillow não têm uso funcional identificado no código atual. Os passos de execução local estão no [plano de evolução](ROADMAP.md).

Referências para a próxima etapa. [Compatibilidade Python e Django](https://docs.djangoproject.com/pt-br/6.1/faq/install/) · [Django 6.1.1 no PyPI](https://pypi.org/project/Django/6.1.1/) · [Comunicado de segurança do Django 6.1.4](https://www.djangoproject.com/weblog/2026/dec/02/security-releases/)
