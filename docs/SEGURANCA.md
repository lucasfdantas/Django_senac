# Política de segurança e privacidade

O projeto Django SENAC é um portfólio profissional público. Código, documentação, exemplos e demonstrações devem poder ser publicados com dados fictícios. Futuras versões comerciais poderão usar repositórios privados. Os controles desta política são obrigatórios também nessas versões.

## Projeto e implementação

- Adote Security by Design e Privacy by Design desde o levantamento de requisitos. Identifique dados sensíveis, quem precisa acessá-los e quanto tempo precisam ser mantidos. Colete apenas o necessário.
- Use o [OWASP Top 10](https://owasp.org/www-project-top-ten/) para orientar o desenho, a implementação e a revisão. Aplique o menor privilégio a usuários, serviços, bancos e integrações.
- Valide no backend todos os dados recebidos, inclusive parâmetros de URL, formulários, JSON e arquivos. Verifique autenticação e autorização em operações protegidas e valide o acesso ao objeto consultado ou modificado para prevenir IDOR.
- Use o ORM ou consultas parametrizadas contra SQL Injection, preserve o escape contextual de templates contra XSS e aplique a proteção CSRF nas operações pertinentes. Revise outras ameaças conforme os dados e fluxos envolvidos.
- Trate valores enviados pelo frontend como entrada não confiável. Preços e totais vêm dos dados oficiais do servidor. Permissões e regras de negócio são aplicadas no backend.
- Revise dependências diretas e transitivas, comunicados de segurança e vulnerabilidades conhecidas. Registre o tratamento das ocorrências relevantes.

## Segredos e dados

- Mantenha credenciais, senhas, tokens e chaves secretas fora do código-fonte. Forneça configurações sensíveis por variáveis de ambiente e use valores distintos por ambiente.
- Mantenha `.env.example` versionado com nomes de variáveis e somente valores fictícios. Mantenha `.env`, variações locais com segredos, bancos reais, certificados e chaves privadas e logs sensíveis fora do Git.
- Use exclusivamente dados fictícios em testes e demonstrações, inclusive em fixtures, capturas de tela e exemplos de configuração.
- Oculte valores de credenciais em relatórios, respostas, logs e mensagens de erro. Referencie o arquivo, o campo e o impacto ao documentar uma exposição.

## Versionamento e publicação

1. Antes de cada commit, revise o diff e a lista de arquivos preparados. Procure segredos, dados reais, metadados privados, informações comerciais e configurações de infraestrutura.
2. Confira o `.gitignore`, inclusive para arquivos gerados. Confirme que arquivos já rastreados permanecem sob revisão, pois regras de exclusão só impedem a inclusão automática de arquivos ainda fora do índice.
3. Mantenha dados reais, informações comerciais e configurações privadas de infraestrutura fora das publicações.
4. Obtenha autorização explícita antes de executar `git push` ou reescrever o histórico.

## Tratamento de exposição

Em caso de suspeita, registre o tipo de dado, o caminho e o commit, omitindo o valor. Revogue ou rotacione qualquer segredo exposto que esteja em uso, avalie as sessões, os tokens e os ambientes afetados e corrija a configuração atual. Avalie a limpeza do histórico separadamente, com autorização explícita e considerando cópias já distribuídas. [Orientação do GitHub sobre dados sensíveis](https://docs.github.com/en/authentication/keeping-your-account-and-data-secure/removing-sensitive-data-from-a-repository)

## Central de pedidos

As rotas administrativas de pedidos exigem sessão e MFA. O backend aplica permissões distintas para consulta, cancelamento, histórico e exportação. Os históricos de pedidos são somente leitura no Admin. A exportação limita a quantidade de registros, exclui dados do comprador e neutraliza conteúdo textual interpretável como fórmula. Os motivos de cancelamento devem descrever a ação operacional com dados mínimos.

## Fornecedores e compras

As APIs administrativas exigem sessão, MFA e as permissões específicas descritas na [arquitetura](ARQUITETURA.md#fornecedores-e-compras). Mutações exigem CSRF. A listagem de fornecedores exclui documento, e-mail, telefone, endereço e observações. Restrinja o acesso à ficha às pessoas que precisam desses dados. Os custos são omitidos das respostas e dos indicadores sem permissão explícita.

Use dados fictícios em testes e demonstrações. Evite documentos, dados bancários e outras informações pessoais desnecessárias nos campos livres e nos motivos de cancelamento. Backups do SQLite devem ficar fora do Git e ter acesso local restrito.

## Ponto de venda

Conceda `app.operar_pdv` apenas a quem registra vendas. A permissão dá acesso ao catálogo reduzido de produtos disponíveis e ao registro de vendas. A API exige MFA e valida CSRF no POST. Contas do grupo de clientes ficam fora do módulo. O preço cadastral vem do servidor e o histórico identifica o operador pela sessão autenticada. O reenvio de uma venda é vinculado à mesma conta e ao mesmo conteúdo. Os dados devolvidos pelo PDV excluem custos, dados de clientes e informações de cartões.

## Controle de caixa

O caixa e as novas vendas do PDV operam em `DJANGO_ENV=development`, com dados fictícios. O Django aplica sessão, MFA, CSRF e permissões distintas para consultar, operar e administrar. A migração cria as permissões sem atribuí-las aos grupos existentes. Contas do grupo de clientes ficam fora do módulo.

Conceda consulta própria ao operador e consulta de outras sessões apenas a supervisores autorizados. A escrita em uma sessão exige que a conta autenticada seja sua operadora. Relatórios exigem permissão específica e acesso à sessão. Saldo esperado, divergência e justificativa têm controle de visibilidade próprio. A tela de conferência preserva a contagem cega mesmo para contas com acesso ao resumo.

Guarde backups e relatórios impressos fora do Git. Use motivos e justificativas operacionais sem dados pessoais ou bancários. Reenvios devem conservar a mesma chave e os mesmos dados para recuperar o resultado.

## Gestão financeira

O módulo Financeiro opera em `DJANGO_ENV=development` com dados fictícios. Requer sessão Django, MFA, CSRF nas escritas e permissões separadas de consulta, cadastros, operações, relatórios e exportação. Nenhuma permissão é atribuída automaticamente. A vinculação a pedidos, compras ou fornecedores também exige as permissões de consulta da origem.

O backend calcula o valor vinculado, rejeita a identidade do operador no corpo, impede múltiplos títulos por origem e torna títulos encerrados e eventos históricos somente leitura. O CSV reutiliza a proteção contra fórmulas e limita a quantidade de linhas. A resposta financeira inclui os identificadores operacionais necessários. O modelo de conta demonstrativa guarda nome, tipo, data inicial e saldo, sem campos para credenciais bancárias.

## Critérios de conclusão

Uma funcionalidade só está concluída quando atende aos requisitos definidos, possui validações adequadas e testes automatizados proporcionais aos riscos, passou por revisão de segurança, evita a exposição de dados e está documentada. Para fluxos protegidos, cubra nos testes casos de acesso permitido, acesso negado e dados inválidos relevantes.
