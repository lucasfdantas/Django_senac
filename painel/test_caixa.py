from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from threading import Barrier
from unittest.mock import patch
from uuid import uuid4

from django.contrib.auth.models import Group, Permission, User
from django.db import OperationalError, connections
from django.test import Client, TestCase, TransactionTestCase, override_settings
from django.urls import reverse

from app import caixa as operacoes
from app.carrinho import criar_pedido
from app.models import Caixa, Categoria, HistoricoPedido, ItemPedido, MovimentoCaixa, MovimentacaoEstoque, Pedido, Produto, SessaoCaixa


def operador(nome, *permissoes):
    usuario = User.objects.create_user(nome)
    usuario.user_permissions.add(*Permission.objects.filter(content_type__app_label='app', codename__in=permissoes))
    return usuario


def produto_demo(estoque=10):
    return Produto.objects.create(nome='Caderno fictício', sku='DEMO-CAIXA-01',
                                  categoria=Categoria.objects.create(nome='Categoria fictícia'),
                                  preco_venda=Decimal('3.50'), preco_custo=Decimal('1.00'), estoque=estoque)


@override_settings(DJANGO_ENV='development')
class CaixaAPITestes(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.operador = operador('operador-ficticio', 'abrir_caixa', 'consultar_caixa_proprio', 'fechar_caixa',
                                'registrar_sangria', 'registrar_suprimento', 'operar_pdv', 'view_pedido')
        cls.caixa = Caixa.objects.create(nome='Caixa demonstração A')
        cls.outro_caixa = Caixa.objects.create(nome='Caixa demonstração B')
        cls.produto = produto_demo()

    def setUp(self):
        self.cliente, self.token = self.autenticar(self.operador)

    def autenticar(self, usuario, *, mfa=True):
        cliente = Client(enforce_csrf_checks=True)
        cliente.force_login(usuario)
        if mfa:
            sessao = cliente.session
            sessao['usuario_mfa_confirmado'] = usuario.pk
            sessao.save()
        token = cliente.get(reverse('api_csrf')).json().get('token')
        return cliente, token

    def conceder(self, *permissoes):
        self.operador.user_permissions.add(*Permission.objects.filter(
            content_type__app_label='app', codename__in=permissoes,
        ))

    def gravar(self, rota, dados, pk=None):
        url = reverse(rota, args=[pk] if pk is not None else [])
        return self.cliente.post(url, dados, content_type='application/json', headers={'X-CSRFToken': self.token})

    def abrir(self, saldo='10.00', **extras):
        return self.gravar('api_abrir_caixa', {'chave': str(uuid4()), 'caixa_id': self.caixa.pk,
                                              'saldo_inicial': saldo, **extras})

    def sessao_aberta(self, saldo='10.00'):
        resultado = self.abrir(saldo)
        self.assertEqual(resultado.status_code, 201, resultado.json())
        return resultado.json()['id']

    def movimentar(self, sessao_id, tipo, valor, **extras):
        dados = {'chave': str(uuid4()), 'valor': valor, 'motivo': 'Motivo fictício', **extras}
        return self.gravar(f'api_{tipo}_caixa', dados, sessao_id)

    def fechar(self, sessao_id, contado, **extras):
        return self.gravar('api_fechar_caixa', {'chave': str(uuid4()), 'valor_contado': contado, **extras}, sessao_id)

    def vender(self, sessao_id, metodo='dinheiro', **extras):
        dados = {'chave': str(uuid4()), 'sessao_id': sessao_id, 'total_exibido': '3.50', 'metodo': metodo,
                 'valor_recebido': '5.00' if metodo == 'dinheiro' else None,
                 'itens': [{'produto': self.produto.pk, 'quantidade': 1}], **extras}
        return self.gravar('api_pdv_vendas', dados)

    def resumo(self, sessao_id):
        resposta = self.cliente.get(reverse('api_resumo_caixa', args=[sessao_id]))
        self.assertEqual(resposta.status_code, 200, resposta.json())
        return resposta.json()

    def test_abertura_idempotente_ignora_operador_do_cliente(self):
        chave = str(uuid4())
        primeira = self.abrir(chave=chave, operador_id=123)
        self.assertEqual(primeira.status_code, 201)
        self.assertEqual(primeira.json()['operador_id'], self.operador.pk)
        repetida = self.abrir(chave=chave)
        self.assertEqual(repetida.status_code, 200)
        self.assertEqual(repetida.json()['id'], primeira.json()['id'])
        self.assertEqual(self.abrir('20.00', chave=chave).json()['codigo'], 'chave_em_uso')
        sessao = self.cliente.get(reverse('api_sessao_caixa_atual')).json()['sessao']
        self.assertEqual(sessao['saldo_inicial'], '10.00')
        self.assertEqual(sessao['situacao'], 'aberta')

    def test_abertura_duplicada_por_caixa_ou_operador(self):
        self.sessao_aberta()
        self.assertEqual(self.abrir(caixa_id=self.outro_caixa.pk).json()['codigo'], 'sessao_aberta')
        outro_operador = operador('outro-operador-ficticio', 'abrir_caixa')
        self.cliente, self.token = self.autenticar(outro_operador)
        self.assertEqual(self.abrir().json()['codigo'], 'sessao_aberta')
        self.assertEqual(SessaoCaixa.objects.count(), 1)

    def test_abertura_rejeita_saldo_negativo_caixa_inativo_e_inexistente(self):
        self.assertEqual(self.abrir('-0.01').status_code, 400)
        self.outro_caixa.ativo = False
        self.outro_caixa.save(update_fields=['ativo'])
        for pk in [self.outro_caixa.pk, 9999]:
            self.assertEqual(self.abrir(caixa_id=pk).json()['codigo'], 'caixa_indisponivel')
        self.assertFalse(SessaoCaixa.objects.exists())

    def test_cria_e_edita_caixa_sem_crud_destrutivo(self):
        self.conceder('gerenciar_caixas')
        nome = 'Caixa fictício C'
        caixa = self.gravar('api_caixas', {'nome': nome, 'descricao': 'Amostra'})
        self.assertEqual(caixa.status_code, 201)
        self.assertEqual(self.gravar('api_caixas', {'nome': nome.lower()}).status_code, 400)
        pk = caixa.json()['id']
        url = reverse('api_caixa', args=[pk])
        def alterar(dados):
            return self.cliente.patch(url, dados, content_type='application/json', headers={'X-CSRFToken': self.token})

        self.assertEqual(self.abrir(caixa_id=pk).status_code, 201)
        self.assertEqual(alterar({'ativo': False}).json()['codigo'], 'caixa_em_uso')
        self.assertEqual(alterar({'nome': 'Caixa renomeado'}).status_code, 200)
        self.assertEqual(SessaoCaixa.objects.get().nome_caixa, nome)
        self.assertEqual(self.cliente.delete(url, headers={'X-CSRFToken': self.token}).status_code, 405)

    def test_sangria_suprimento_idempotentes_e_saldo_disponivel(self):
        sessao = self.sessao_aberta()
        chave = str(uuid4())
        primeiro = self.movimentar(sessao, 'suprimento', '7.00', chave=chave, responsavel_id=123)
        self.assertEqual(primeiro.status_code, 201)
        self.assertEqual(self.movimentar(sessao, 'suprimento', '7.00', chave=chave).json(), primeiro.json())
        self.assertEqual(self.movimentar(sessao, 'suprimento', '6.99', chave=chave).json()['codigo'], 'chave_em_uso')
        self.assertEqual(self.movimentar(sessao, 'sangria', '17.01').json()['codigo'], 'saldo_insuficiente')
        self.assertEqual(self.movimentar(sessao, 'sangria', '17.00').status_code, 201)
        self.assertEqual(self.movimentar(sessao, 'suprimento', '0.00').status_code, 400)
        self.assertEqual(self.movimentar(sessao, 'suprimento', '2.00', motivo='  ').status_code, 400)
        self.assertEqual(MovimentoCaixa.objects.count(), 2)
        self.assertTrue(all(m.responsavel_id == self.operador.pk for m in MovimentoCaixa.objects.all()))
        url = reverse('api_movimentos_caixa', args=[sessao])
        self.assertEqual(self.cliente.get(url).json()['count'], 2)
        self.assertEqual(self.cliente.delete(url, headers={'X-CSRFToken': self.token}).status_code, 405)

    def test_saldo_fisico_inclui_dinheiro_liquido_e_exclui_outros_metodos(self):
        sessao = self.sessao_aberta('10.03')
        self.conceder('consultar_divergencias_caixa')
        dinheiro = self.vender(sessao)
        self.assertEqual(dinheiro.status_code, 201, dinheiro.json())
        self.assertEqual(dinheiro.json()['troco'], '1.50')
        for metodo in ('pix', 'debito', 'cartao'):
            resposta = self.vender(sessao, metodo)
            self.assertEqual(resposta.status_code, 201, resposta.json())
            self.assertIsNone(resposta.json()['troco'])
        self.assertEqual(self.movimentar(sessao, 'suprimento', '2.01').status_code, 201)
        self.assertEqual(self.movimentar(sessao, 'sangria', '1.02').status_code, 201)
        saldo = self.resumo(sessao)
        self.assertEqual(saldo['vendas'], dict.fromkeys(('pix', 'cartao', 'debito', 'dinheiro'), '3.50'))
        self.assertEqual(saldo['saldo_fisico_esperado'], '14.52')
        self.assertEqual(saldo['quantidade_vendas'], 4)
        self.assertEqual(MovimentoCaixa.objects.filter(tipo='venda').get().valor, Decimal('3.50'))

    def test_fechamento_conciliado_idempotente_e_imutavel(self):
        sessao = self.sessao_aberta()
        self.conceder('consultar_divergencias_caixa')
        chave = str(uuid4())
        primeira = self.fechar(sessao, '10.00', chave=chave)
        self.assertEqual(primeira.status_code, 200)
        self.assertEqual(primeira.json()['divergencia'], '0.00')
        self.assertEqual(primeira.json()['situacao'], 'encerrada')
        self.assertEqual(self.fechar(sessao, '10.00', chave=chave).json(), primeira.json())
        self.assertEqual(self.fechar(sessao, '10.00').json()['codigo'], 'sessao_encerrada')
        self.assertEqual(self.fechar(sessao, '11.00', chave=chave).json()['codigo'], 'chave_em_uso')
        self.assertEqual(self.vender(sessao).json()['codigo'], 'sessao_encerrada')
        self.assertEqual(self.movimentar(sessao, 'suprimento', '1.00').json()['codigo'], 'sessao_encerrada')
        self.assertEqual(self.movimentar(sessao, 'sangria', '1.00').json()['codigo'], 'sessao_encerrada')
        self.assertIsNone(self.cliente.get(reverse('api_sessao_caixa_atual')).json()['sessao'])
        self.assertEqual(self.abrir().status_code, 201)

    def test_conferencia_cega_e_sobra_ou_falta_justificadas(self):
        for contado, divergencia in [('11.50', '1.50'), ('9.99', '-0.01')]:
            with self.subTest(contado=contado):
                sessao = self.sessao_aberta()
                self.assertNotIn('saldo_fisico_esperado', self.resumo(sessao))
                sem_motivo = self.fechar(sessao, contado)
                self.assertEqual(sem_motivo.json()['codigo'], 'justificativa_necessaria')
                self.assertEqual(set(sem_motivo.json()), {'codigo', 'detail'})
                self.assertEqual(SessaoCaixa.objects.get(pk=sessao).situacao, 'aberta')
                fechado = self.fechar(sessao, contado, justificativa='Conferência fictícia')
                self.assertEqual(fechado.status_code, 200)
                self.assertNotIn('divergencia', fechado.json())
                self.assertEqual(SessaoCaixa.objects.get(pk=sessao).divergencia, Decimal(divergencia))

    def test_relatorio_filtros_e_isolamento_por_operador(self):
        sessao = self.sessao_aberta()
        outro = operador('supervisor-ficticio', 'consultar_caixa_proprio', 'consultar_relatorios_caixa',
                         'fechar_caixa', 'registrar_sangria')
        primeiro, token = self.autenticar(outro)
        url = reverse('api_relatorio_caixa', args=[sessao])
        self.assertEqual(primeiro.get(url).status_code, 404)
        for rota in ('api_sessao_caixa', 'api_resumo_caixa', 'api_movimentos_caixa'):
            self.assertEqual(primeiro.get(reverse(rota, args=[sessao])).status_code, 404)
        tentativa = primeiro.post(reverse('api_sangria_caixa', args=[sessao]),
                                  {'chave': str(uuid4()), 'valor': '0.10', 'motivo': 'Fictício'},
                                  content_type='application/json', headers={'X-CSRFToken': token})
        self.assertEqual(tentativa.json()['codigo'], 'sem_caixa')
        outro.user_permissions.add(Permission.objects.get(content_type__app_label='app', codename='consultar_outros_caixas'))
        self.assertEqual(primeiro.get(url).json()['codigo'], 'sessao_aberta')
        self.assertEqual(self.fechar(sessao, '10.00').status_code, 200)
        self.assertEqual(self.cliente.get(url).status_code, 403)
        relatorio = primeiro.get(url)
        self.assertEqual(relatorio.status_code, 200)
        self.assertNotIn('saldo_fisico_esperado', relatorio.json())
        url_lista = reverse('api_sessoes_caixa')
        resultado = primeiro.get(url_lista, {'operador': self.operador.pk, 'caixa': self.caixa.pk, 'situacao': 'encerrada'})
        self.assertEqual(resultado.json()['count'], 1)
        self.assertEqual(primeiro.get(url_lista, {'operador': outro.pk}).json()['count'], 0)
        self.assertEqual(primeiro.get(url_lista, {'inicio': '2026-12-02', 'fim': '2026-12-01'}).status_code, 400)

    def test_exige_mfa_csrf_permissao_especifica_e_ambiente_de_demonstracao(self):
        sem_mfa, _ = self.autenticar(self.operador, mfa=False)
        self.assertEqual(sem_mfa.get(reverse('api_sessao_caixa_atual')).status_code, 403)
        url = reverse('api_abrir_caixa')
        dados = {'caixa_id': self.caixa.pk, 'saldo_inicial': '0.00', 'chave': str(uuid4())}
        self.assertEqual(self.cliente.post(url, dados, content_type='application/json').status_code, 403)
        sessao = self.sessao_aberta()
        consulta = operador('somente-consulta-ficticio', 'consultar_outros_caixas')
        self.cliente, self.token = self.autenticar(consulta)
        self.assertEqual(self.abrir().status_code, 403)
        self.assertEqual(self.fechar(sessao, '10.00').status_code, 403)
        self.assertEqual(self.movimentar(sessao, 'sangria', '1.00').status_code, 403)
        self.assertEqual(self.movimentar(sessao, 'suprimento', '1.00').status_code, 403)
        consulta.groups.add(Group.objects.create(name='cliente'))
        self.assertEqual(self.cliente.get(reverse('api_sessoes_caixa')).status_code, 403)
        with override_settings(DJANGO_ENV='production'):
            self.cliente, self.token = self.autenticar(self.operador)
            self.assertEqual(self.vender(sessao).status_code, 403)
            self.assertEqual(self.cliente.get(reverse('api_sessoes_caixa')).status_code, 403)

    def test_pedido_online_preserva_fluxo_e_pdv_legado_permanece_sem_sessao(self):
        online = criar_pedido(self.operador, {self.produto.pk: 1}, uuid4())
        legado = Pedido.objects.create(usuario='', total='3.50', status=Pedido.REGISTRADO_PDV,
                                       metodo_pagamento='dinheiro')
        for pedido, anterior in [(online, False), (legado, True)]:
            self.assertIsNone(pedido.sessao_caixa_id)
            dados = self.cliente.get(reverse('api_pedido', args=[pedido.pk])).json()
            self.assertEqual(dados['pdv_anterior_ao_caixa'], anterior)
        self.assertFalse(MovimentoCaixa.objects.exists())

    def test_reverte_venda_quando_o_movimento_financeiro_falha(self):
        sessao = self.sessao_aberta()
        with patch('app.caixa.MovimentoCaixa.objects.create', side_effect=operacoes.CaixaInvalido('teste', 'Falha fictícia')):
            self.assertEqual(self.vender(sessao).status_code, 409)
        self.produto.refresh_from_db()
        self.assertEqual(self.produto.estoque, 10)
        for modelo in (Pedido, ItemPedido, HistoricoPedido, MovimentacaoEstoque, MovimentoCaixa):
            self.assertFalse(modelo.objects.exists())


class CaixaConcorrenciaTestes(TransactionTestCase):
    def concorrentes(self, *acoes):
        inicio = Barrier(len(acoes), timeout=10)

        def executar(acao):
            try:
                inicio.wait()
                acao()
                return 'ok'
            except operacoes.CaixaInvalido as erro:
                return erro.codigo
            except OperationalError as erro:
                if 'locked' not in str(erro).lower():
                    raise
                return 'bloqueado'
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=len(acoes)) as executor:
            return list(executor.map(executar, acoes))

    def test_abertura_concorrente_por_caixa_e_por_operador(self):
        primeiro, segundo = (operador('concorrente-demo-a'), operador('concorrente-demo-b'))
        caixas = [Caixa.objects.create(nome=f'Caixa demonstração {numero}') for numero in range(3)]
        def abrir(conta, caixa):
            operacoes.abrir_caixa(caixa_id=caixa.pk, operador=conta, saldo_inicial=Decimal('0.00'), chave=uuid4())

        disputa_caixa = self.concorrentes(lambda: abrir(primeiro, caixas[0]), lambda: abrir(segundo, caixas[0]))
        self.assertEqual(disputa_caixa.count('ok'), 1)
        vencedor = SessaoCaixa.objects.get(caixa=caixas[0]).operador_id
        livre = primeiro if vencedor == segundo.pk else segundo
        disputa_operador = self.concorrentes(lambda: abrir(livre, caixas[1]), lambda: abrir(livre, caixas[2]))
        self.assertEqual(disputa_operador.count('ok'), 1)
        self.assertEqual(SessaoCaixa.objects.count(), 2)

    def test_venda_e_fechamento_concorrentes_preservam_snapshot(self):
        conta = operador('concorrente-fechamento-demo')
        produto = produto_demo()
        sessao, _ = operacoes.abrir_caixa(caixa_id=Caixa.objects.create(nome='Caixa concorrente fictício').pk,
                                        operador=conta, saldo_inicial=Decimal('0.00'), chave=uuid4())
        argumentos = {'sessao_id': sessao.pk, 'operador': conta}
        chave_fechamento = uuid4()

        def venda():
            operacoes.registrar_venda(**argumentos, itens={produto.pk: 1}, chave=uuid4(), metodo='dinheiro',
                                      total_exibido=Decimal('3.50'), valor_recebido=Decimal('5.00'))

        def fechar():
            operacoes.fechar_caixa(**argumentos, chave=chave_fechamento,
                                  valor_contado=Decimal('0.00'), justificativa='Conferência fictícia')

        venda_resultado, fechamento_resultado = self.concorrentes(venda, fechar)
        self.assertIn(venda_resultado, ('ok', 'sessao_encerrada', 'bloqueado'))
        self.assertIn(fechamento_resultado, ('ok', 'bloqueado'))
        fechar()
        sessao.refresh_from_db()
        produto.refresh_from_db()
        vendido = venda_resultado == 'ok'
        self.assertEqual(sessao.situacao, 'encerrada')
        self.assertEqual(sessao.saldo_esperado, Decimal('3.50') if vendido else Decimal('0.00'))
        self.assertEqual(produto.estoque, 9 if vendido else 10)
        self.assertEqual(sessao.vendas.count(), int(vendido))
        self.assertEqual(sessao.movimentos.count(), int(vendido))

    def test_sangrias_concorrentes_nao_ultrapassam_saldo(self):
        conta = operador('concorrente-sangria-demo')
        sessao, _ = operacoes.abrir_caixa(caixa_id=Caixa.objects.create(nome='Caixa sangria fictício').pk,
                                        operador=conta, saldo_inicial=Decimal('10.00'), chave=uuid4())

        def retirar():
            operacoes.registrar_movimento(sessao_id=sessao.pk, operador=conta, tipo='sangria',
                                          valor=Decimal('8.00'), motivo='Retirada fictícia', chave=uuid4())

        resultados = self.concorrentes(retirar, retirar)
        self.assertEqual(resultados.count('ok'), 1)
        self.assertTrue(any(resultado in ('saldo_insuficiente', 'bloqueado') for resultado in resultados))
        self.assertEqual(sessao.movimentos.get().valor, Decimal('8.00'))
        self.assertEqual(operacoes.resumo_sessao(sessao)[3], Decimal('2.00'))
