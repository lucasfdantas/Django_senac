from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from threading import Barrier
from unittest.mock import patch

from django.contrib.auth.models import Group, Permission, User
from django.db import OperationalError, close_old_connections, connection
from django.db.models.deletion import ProtectedError
from django.test import Client, TestCase, TransactionTestCase
from django.urls import reverse
from django.utils import timezone

from app.compras import salvar_rascunho, transicionar_compra
from app.estoque import LIMITE_SALDO
from app.models import Categoria, Compra, Fornecedor, HistoricoCompra, MovimentacaoEstoque, Produto


def produto(sku, estoque=2):
    categoria, _ = Categoria.objects.get_or_create(nome='Categoria fictícia')
    return Produto.objects.create(sku=sku, nome=f'Amostra {sku}', categoria=categoria, estoque=estoque,
                                  preco_venda='20.00', preco_custo='10.00')


class ComprasAPITestes(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.usuario = User.objects.create_user('operador-ficticio')
        cls.fornecedor = Fornecedor.objects.create(nome='Fornecedor fictício')
        cls.produto = produto('TESTE-01')

    def acesso(self, *permissoes, mfa=True):
        self.usuario.user_permissions.set(Permission.objects.filter(content_type__app_label='app',
                                                                    codename__in=permissoes))
        cliente = Client(enforce_csrf_checks=True)
        cliente.force_login(self.usuario)
        if mfa:
            sessao = cliente.session
            sessao['usuario_mfa_confirmado'] = self.usuario.pk
            sessao.save()
        token = cliente.get(reverse('api_csrf')).json().get('token', '')
        return cliente, {'X-CSRFToken': token}

    def dados(self):
        return {'fornecedor_id': self.fornecedor.pk, 'data': '2026-12-01', 'referencia': 'DOC-FICTICIO',
                'itens': [{'produto_id': self.produto.pk, 'quantidade': 3, 'custo_unitario': '7.19'}]}

    def rascunho(self, *itens):
        dados = self.dados()
        dados['data'] = timezone.localdate()
        dados['itens'] = list(itens) or [{**dados['itens'][0], 'custo_unitario': Decimal('7.19')}]
        return salvar_rascunho(self.usuario, dados)

    def post(self, cliente, nome, dados, csrf, pk=None):
        return cliente.post(reverse(nome, args=[] if pk is None else [pk]), dados, 'application/json', headers=csrf)

    def test_fornecedores_validacao_privacidade_e_desativacao(self):
        cliente, csrf = self.acesso('view_fornecedor', 'add_fornecedor', 'change_fornecedor')
        dados = {'nome': 'Amostra fornecedor', 'fantasia': 'Catálogo fictício',
                 'email': 'compras@exemplo.invalid', 'telefone': '+55 (00) 00000-0000',
                 'endereco': 'Endereço fictício', 'observacoes': 'Amostra'}
        for campo in ({'documento': '000.000.000-00'}, {'email': 'invalido'}, {'telefone': '123'},
                      {'nome': '  '}, {'criado_em': '2026-01-01'}):
            self.assertEqual(self.post(cliente, 'api_fornecedores', {**dados, **campo}, csrf).status_code, 400)
        for extra in ({}, {'documento': ''}, {'documento': '12.ABC.345/01DE-35'}):
            resposta = self.post(cliente, 'api_fornecedores', {**dados, **extra}, csrf)
            self.assertEqual(resposta.status_code, 201, resposta.json())
        self.assertEqual(resposta.json()['documento'], '12ABC34501DE35')
        self.assertEqual(self.post(cliente, 'api_fornecedores', {**dados, **extra}, csrf).status_code, 400)
        detalhe = reverse('api_fornecedor', args=[resposta.json()['id']])
        alterado = cliente.patch(detalhe, {'ativo': False, 'nome': 'Amostra editada'}, 'application/json', headers=csrf)
        self.assertEqual(alterado.status_code, 200, alterado.json())
        self.assertFalse(alterado.json()['ativo'])
        lista = cliente.get(reverse('api_fornecedores'), {'q': 'Catálogo', 'ativo': '0'}).json()
        self.assertEqual(lista['count'], 1)
        self.assertEqual(set(lista['results'][0]), {'id', 'nome', 'fantasia', 'ativo'})
        self.assertEqual(cliente.delete(detalhe, headers=csrf).status_code, 405)
        self.rascunho()
        with self.assertRaises(ProtectedError):
            self.fornecedor.delete()

    def test_criacao_edicao_filtros_e_precos_historicos(self):
        cliente, csrf = self.acesso('view_compra', 'ver_custos_compra', 'add_compra', 'change_compra')
        dados = self.dados()
        for extra in ({'total': '0.01'}, {'situacao': 'recebida'},
                      {'itens': [{**dados['itens'][0], 'quantidade': 0}]},
                      {'itens': [{**dados['itens'][0], 'custo_unitario': '-1.00'}]},
                      {'itens': dados['itens'] * 2}):
            self.assertEqual(self.post(cliente, 'api_compras', {**dados, **extra}, csrf).status_code, 400)
        resposta = self.post(cliente, 'api_compras', dados, csrf)
        self.assertEqual(resposta.status_code, 201, resposta.json())
        compra = Compra.objects.get(pk=resposta.json()['id'])
        self.assertEqual(resposta.json()['total'], '21.57')
        self.assertIsNone(resposta.json()['itens'][0]['movimento_id'])
        self.assertEqual(compra.total, Decimal('21.57'))
        self.assertEqual(compra.responsavel_id, self.usuario.pk)
        self.assertEqual(cliente.get(reverse('api_compras'), {'fornecedor': self.fornecedor.pk, 'inicio': '2026-12-01',
                                                              'fim': '2026-12-01'}).json()['count'], 1)
        self.assertEqual(cliente.get(reverse('api_compras'), {'situacao': 'recebida'}).json()['count'], 0)
        self.assertEqual(cliente.get(reverse('api_compras'), {'inicio': '2026-12-02', 'fim': '2026-12-01'}).status_code, 400)
        detalhe = reverse('api_compra', args=[compra.pk])
        self.assertEqual(cliente.patch(detalhe, {'itens': [{'quantidade': 4}]}, 'application/json', headers=csrf).status_code, 400)
        outro = produto('TESTE-02')
        novo_item = {**dados['itens'][0], 'produto_id': outro.pk, 'quantidade': 2, 'custo_unitario': '5.12'}
        alterada = cliente.patch(detalhe, {'itens': [novo_item]}, 'application/json', headers=csrf)
        self.assertEqual(alterada.status_code, 200, alterada.json())
        self.assertEqual(alterada.json()['total'], '10.24')
        self.assertEqual(compra.itens.count(), 2)
        self.assertEqual(compra.itens.filter(ativo=False).get().produto_id, self.produto.pk)
        outro.preco_custo = '99.00'
        outro.save(update_fields=['preco_custo'])
        self.assertEqual(cliente.get(detalhe).json()['itens'][0]['custo_unitario'], '5.12')
        self.assertEqual(cliente.delete(detalhe, headers=csrf).status_code, 405)
        self.produto.refresh_from_db()
        self.assertEqual(self.produto.estoque, 2)

    def test_recebimento_integral_idempotencia_e_auditoria(self):
        compra = self.rascunho()
        cliente, csrf = self.acesso('view_compra', 'confirmar_compra', 'receber_compra',
                                     'cancelar_compra', 'change_compra', 'ver_custos_compra')
        self.assertEqual(self.post(cliente, 'api_compra_receber', {}, csrf, compra.pk).status_code, 400)
        self.assertTrue(self.post(cliente, 'api_compra_confirmar', {}, csrf, compra.pk).json()['alterada'])
        self.assertFalse(MovimentacaoEstoque.objects.exists())
        self.assertEqual(cliente.patch(reverse('api_compra', args=[compra.pk]), {'referencia': 'Outro'},
                                       'application/json', headers=csrf).status_code, 400)
        self.assertTrue(self.post(cliente, 'api_compra_receber', {}, csrf, compra.pk).json()['alterada'])
        self.assertFalse(self.post(cliente, 'api_compra_receber', {}, csrf, compra.pk).json()['alterada'])
        self.assertEqual(self.post(cliente, 'api_compra_cancelar', {'motivo': 'Teste'}, csrf, compra.pk).status_code, 400)
        movimento = MovimentacaoEstoque.objects.get(tipo=MovimentacaoEstoque.Tipo.COMPRA)
        self.assertEqual((movimento.item_compra.compra_id, movimento.quantidade, movimento.saldo_posterior),
                         (compra.pk, 3, 5))
        self.produto.refresh_from_db()
        self.assertEqual((self.produto.estoque, self.produto.preco_custo, self.produto.preco_venda),
                         (5, Decimal('10.00'), Decimal('20.00')))
        historico = cliente.get(reverse('api_compra_historico', args=[compra.pk])).json()
        self.assertEqual([evento['operacao'] for evento in historico['results']], ['criar', 'confirmar', 'receber'])
        self.assertTrue(all(evento['responsavel_id'] == self.usuario.pk for evento in historico['results']))

    def test_cancelamento_e_fornecedor_inativo(self):
        compra = self.rascunho()
        cliente, csrf = self.acesso('view_compra', 'cancelar_compra', 'confirmar_compra', 'add_compra', 'ver_custos_compra')
        self.fornecedor.ativo = False
        self.fornecedor.save(update_fields=['ativo'])
        self.assertEqual(self.post(cliente, 'api_compras', self.dados(), csrf).status_code, 400)
        self.assertEqual(self.post(cliente, 'api_compra_confirmar', {}, csrf, compra.pk).status_code, 400)
        self.assertEqual(self.post(cliente, 'api_compra_cancelar', {}, csrf, compra.pk).status_code, 400)
        self.assertTrue(self.post(cliente, 'api_compra_cancelar', {'motivo': 'Amostra'}, csrf, compra.pk).json()['alterada'])
        self.assertFalse(self.post(cliente, 'api_compra_cancelar', {'motivo': 'Outra'}, csrf, compra.pk).json()['alterada'])
        compra.refresh_from_db()
        self.assertEqual(compra.situacao, Compra.Situacao.CANCELADA)
        self.assertEqual(compra.historico.get(operacao='cancelar').motivo, 'Amostra')
        self.assertFalse(MovimentacaoEstoque.objects.exists())

    def test_falha_no_segundo_item_reverte_saldo_eventos_e_compra(self):
        segundo = produto('TESTE-LIMITE', estoque=LIMITE_SALDO)
        compra = self.rascunho(*[
            {'produto_id': item.pk, 'quantidade': 1, 'custo_unitario': Decimal('5.00')}
            for item in [self.produto, segundo]
        ])
        transicionar_compra(compra.pk, 'confirmar', self.usuario)
        cliente, csrf = self.acesso('view_compra', 'receber_compra')
        self.assertEqual(self.post(cliente, 'api_compra_receber', {}, csrf, compra.pk).status_code, 400)
        self.produto.refresh_from_db()
        compra.refresh_from_db()
        self.assertEqual(self.produto.estoque, 2)
        self.assertEqual(compra.situacao, Compra.Situacao.AGUARDANDO)
        self.assertEqual(compra.historico.count(), 2)
        self.assertFalse(MovimentacaoEstoque.objects.exists())

    def test_falha_ao_auditar_reverte_transacao(self):
        compra = self.rascunho()
        transicionar_compra(compra.pk, 'confirmar', self.usuario)
        with patch('app.compras.HistoricoCompra.objects.create', side_effect=RuntimeError('Falha de teste')):
            with self.assertRaises(RuntimeError):
                transicionar_compra(compra.pk, 'receber', self.usuario)
        compra.refresh_from_db()
        self.produto.refresh_from_db()
        self.assertEqual(compra.situacao, Compra.Situacao.AGUARDANDO)
        self.assertEqual(self.produto.estoque, 2)
        self.assertFalse(MovimentacaoEstoque.objects.exists())

    def test_mfa_csrf_e_permissoes_separadas(self):
        compra = self.rascunho()
        url = reverse('api_compras')
        cliente, _ = self.acesso('view_compra', mfa=False)
        self.assertEqual(cliente.get(url).json()['codigo'], 'mfa_necessario')
        cliente, csrf = self.acesso('view_compra', 'receber_compra')
        self.assertEqual(self.post(cliente, 'api_compra_receber', {}, {}, compra.pk).status_code, 403)
        self.assertEqual(self.post(cliente, 'api_compra_confirmar', {}, csrf, compra.pk).status_code, 403)
        self.assertEqual(self.post(cliente, 'api_compras', self.dados(), csrf).status_code, 403)
        self.assertEqual(cliente.get(reverse('api_fornecedores')).status_code, 403)
        self.assertEqual(cliente.get(reverse('api_compras_opcoes_produtos')).status_code, 403)
        self.usuario.groups.add(Group.objects.create(name='cliente'))
        self.assertEqual(cliente.get(url).status_code, 403)

    def test_custos_omitidos_em_todas_as_consultas(self):
        compra = self.rascunho()
        cliente, _ = self.acesso('view_compra', 'view_fornecedor')
        detalhe = cliente.get(reverse('api_compra', args=[compra.pk])).json()
        self.assertNotIn('total', detalhe)
        self.assertNotIn('custo_unitario', detalhe['itens'][0])
        self.assertNotIn('subtotal', detalhe['itens'][0])
        lista = cliente.get(reverse('api_compras')).json()
        self.assertNotIn('total', lista['results'][0])
        url = reverse('api_compras_indicadores')
        resumo = cliente.get(url).json()
        self.assertEqual(resumo['fornecedores_ativos'], 1)
        self.assertTrue(all('total' not in item for item in resumo['situacoes']))
        cliente, _ = self.acesso('view_compra', 'ver_custos_compra', 'add_compra')
        resumo = cliente.get(url).json()
        self.assertEqual(resumo['situacoes'][0], {'situacao': 'rascunho', 'quantidade': 1, 'total': '21.57'})
        self.assertNotIn('fornecedores_ativos', resumo)
        for nome in ('api_compras_opcoes_produtos', 'api_compras_opcoes_fornecedores'):
            self.assertEqual(set(cliente.get(reverse(nome)).json()['results'][0]), {'id', 'nome'})


class RecebimentoConcorrenteTestes(TransactionTestCase):
    def test_reenvios_concorrentes_registram_uma_entrada(self):
        usuario = User.objects.create_user('recebedor-ficticio')
        fornecedor = Fornecedor.objects.create(nome='Fornecedor fictício')
        item = produto('CONCORRENTE')
        compra = salvar_rascunho(usuario, {
            'fornecedor_id': fornecedor.pk, 'data': timezone.localdate(),
            'itens': [{'produto_id': item.pk, 'quantidade': 2, 'custo_unitario': Decimal('3.00')}],
        })
        transicionar_compra(compra.pk, 'confirmar', usuario)
        barreira = Barrier(2)

        def receber():
            close_old_connections()
            try:
                barreira.wait(timeout=5)
                return transicionar_compra(compra.pk, 'receber', usuario)[1]
            except OperationalError as erro:
                if 'locked' not in str(erro).lower():
                    raise
                return 'ocupado'
            finally:
                connection.close()

        with ThreadPoolExecutor(max_workers=2) as executor:
            tentativas = [executor.submit(receber) for _ in range(2)]
            resultados = [tentativa.result(timeout=10) for tentativa in tentativas]
        self.assertEqual(resultados.count(True), 1, resultados)
        self.assertFalse(transicionar_compra(compra.pk, 'receber', usuario)[1])
        item.refresh_from_db()
        self.assertEqual(item.estoque, 4)
        self.assertEqual(MovimentacaoEstoque.objects.count(), 1)
        self.assertEqual(HistoricoCompra.objects.filter(operacao='receber').count(), 1)
