from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from unittest.mock import patch
from uuid import uuid4

from django.contrib.auth.models import Group, Permission, User
from django.db import OperationalError, connections
from django.test import Client, TestCase, TransactionTestCase
from django.urls import reverse

from .carrinho import criar_pedido
from .estoque import ConflitoMovimentacao, EstoqueInvalido, Tipo, cancelar_pedido, movimentar
from .models import Categoria, ItemPedido, MovimentacaoEstoque, Pedido, Produto


def produto_ficticio(estoque=4, sku='EST-1'):
    categoria, _ = Categoria.objects.get_or_create(nome='Estoque fictício')
    return Produto.objects.create(
        nome=sku, sku=sku, categoria=categoria, estoque=estoque,
        preco_venda='10.00', preco_custo='5.00',
    )


class EstoqueTestes(TestCase):
    def setUp(self):
        self.produto = produto_ficticio()
        self.operador = User.objects.create_user('operador-ficticio')

    def mover(self, tipo, quantidade, chave=None, motivo='Conferência fictícia'):
        return movimentar(produto_id=self.produto.pk, tipo=tipo, quantidade=quantidade,
                          chave=chave or uuid4(), motivo=motivo, responsavel=self.operador)

    def test_entrada_saida_ajuste_a_zero_e_saldo_preexistente(self):
        self.assertFalse(MovimentacaoEstoque.objects.exists())
        entrada, _ = self.mover(Tipo.ENTRADA, 3)
        saida, _ = self.mover(Tipo.SAIDA, 1)
        ajuste, _ = self.mover(Tipo.AJUSTE, 0)
        self.assertEqual((entrada.saldo_anterior, entrada.saldo_posterior), (4, 7))
        self.assertEqual((saida.saldo_anterior, saida.saldo_posterior), (7, 6))
        self.assertEqual((ajuste.quantidade, ajuste.saldo_posterior), (6, 0))
        self.assertEqual(ajuste.responsavel, self.operador)

    def test_limites_e_reenvio_conflitante(self):
        for tipo, qtd, motivo in [(Tipo.SAIDA, 5, 'Teste'), (Tipo.ENTRADA, 0, 'Teste'),
                                  (Tipo.AJUSTE, -1, 'Teste'), (Tipo.ENTRADA, 1, '  ')]:
            with self.subTest(tipo=tipo, qtd=qtd), self.assertRaises(EstoqueInvalido):
                self.mover(tipo, qtd, motivo=motivo)
        chave = uuid4()
        ajuste, criado = self.mover(Tipo.AJUSTE, 7, chave)
        self.assertTrue(criado)
        self.assertEqual(self.mover(Tipo.AJUSTE, 7, chave), (ajuste, False))
        with self.assertRaises(ConflitoMovimentacao):
            self.mover(Tipo.AJUSTE, 6, chave)
        self.produto.refresh_from_db()
        self.assertEqual(self.produto.estoque, 7)
        self.assertEqual(MovimentacaoEstoque.objects.count(), 1)

    def test_falha_no_historico_reverte_saldo(self):
        with patch('app.estoque.MovimentacaoEstoque.objects.create', side_effect=RuntimeError('teste')):
            with self.assertRaises(RuntimeError):
                self.mover(Tipo.ENTRADA, 3)
        self.produto.refresh_from_db()
        self.assertEqual(self.produto.estoque, 4)
        self.assertFalse(MovimentacaoEstoque.objects.exists())

    def test_checkout_e_cancelamento_idempotente(self):
        pedido = criar_pedido(self.operador, {str(self.produto.pk): 3}, uuid4())
        baixa = MovimentacaoEstoque.objects.get(pedido=pedido)
        self.assertEqual((baixa.tipo, baixa.saldo_posterior), (Tipo.PEDIDO, 1))
        self.assertTrue(cancelar_pedido(pedido.pk, self.operador)[1])
        self.assertFalse(cancelar_pedido(pedido.pk, self.operador)[1])
        self.produto.refresh_from_db()
        self.assertEqual(self.produto.estoque, 4)
        self.assertEqual(MovimentacaoEstoque.objects.filter(pedido=pedido).count(), 2)

    def test_cancelamento_reverte_status_e_reposicao_em_falha(self):
        outro = produto_ficticio(sku='EST-2')
        pedido = criar_pedido(self.operador, {str(self.produto.pk): 2, str(outro.pk): 1}, uuid4())
        # Saldo válido, mas sem espaço para uma unidade adicional.
        movimentar(produto_id=outro.pk, tipo=Tipo.AJUSTE, quantidade=2**31 - 1,
                   chave=uuid4(), motivo='Contagem fictícia')
        with self.assertRaises(EstoqueInvalido):
            cancelar_pedido(pedido.pk, self.operador)
        pedido.refresh_from_db()
        self.produto.refresh_from_db()
        self.assertEqual(pedido.status, 'pendente')
        self.assertEqual(self.produto.estoque, 2)
        self.assertFalse(MovimentacaoEstoque.objects.filter(tipo=Tipo.CANCELAMENTO).exists())

    def test_pedido_legado_permanece_sem_reposicao_presumida(self):
        pedido = Pedido.objects.create(usuario='comprador-ficticio', total='10.00')
        ItemPedido.objects.create(pedido=pedido, produto=self.produto, nome='Amostra', preco='10', quantidade=1)
        with self.assertRaisesMessage(EstoqueInvalido, 'histórico completo'):
            cancelar_pedido(pedido.pk, self.operador)
        pedido.refresh_from_db()
        self.produto.refresh_from_db()
        self.assertEqual((pedido.status, self.produto.estoque), ('pendente', 4))
        self.assertTrue(pedido.itens.exists())

    def test_permissoes_mfa_csrf_e_historico_somente_leitura(self):
        cliente = Client(enforce_csrf_checks=True)
        cliente.force_login(self.operador)
        self.operador.user_permissions.add(*Permission.objects.filter(
            content_type__app_label='app', codename__in=['view_produto', 'view_movimentacaoestoque'],
        ))
        entrada = reverse('api_estoque_entrada')
        self.assertEqual(cliente.get(reverse('api_estoque')).json()['codigo'], 'mfa_necessario')
        sessao = cliente.session
        sessao['usuario_mfa_confirmado'] = self.operador.pk
        sessao.save()
        token = cliente.get(reverse('api_csrf')).json()['token']
        headers = {'X-CSRFToken': token}
        dados = {'produto_id': self.produto.pk, 'quantidade': 2, 'chave': str(uuid4()),
                 'motivo': 'Teste fictício', 'saldo_posterior': 123, 'responsavel': 123}
        self.assertEqual(cliente.post(entrada, dados, headers=headers).status_code, 403)
        self.operador.user_permissions.add(Permission.objects.get(
            content_type__app_label='app', codename='add_movimentacaoestoque',
        ))
        self.assertEqual(cliente.post(entrada, dados).status_code, 403)
        self.assertEqual(cliente.post(entrada, dados, headers=headers).status_code, 201)
        self.assertEqual(cliente.post(entrada, dados, headers=headers).status_code, 200)
        historico = reverse('api_movimentacoes')
        resposta = cliente.get(historico, {'produto': self.produto.pk, 'tipo': Tipo.ENTRADA}).json()
        self.assertEqual(resposta['count'], 1)
        self.assertEqual(resposta['results'][0]['saldo_posterior'], 6)
        self.assertEqual(resposta['results'][0]['responsavel'], self.operador.pk)
        self.assertEqual(cliente.delete(historico, headers=headers).status_code, 405)
        grupo, _ = Group.objects.get_or_create(name='cliente')
        self.operador.groups.add(grupo)
        self.assertEqual(cliente.get(historico).status_code, 403)

    def test_api_cancelamento_exige_permissao_e_csrf(self):
        pedido = criar_pedido(self.operador, {str(self.produto.pk): 1}, uuid4())
        cliente = Client(enforce_csrf_checks=True)
        cliente.force_login(self.operador)
        sessao = cliente.session
        sessao['usuario_mfa_confirmado'] = self.operador.pk
        sessao.save()
        token = cliente.get(reverse('api_csrf')).json()['token']
        headers = {'X-CSRFToken': token}
        url = reverse('api_cancelar_pedido', args=[pedido.pk])
        self.assertEqual(cliente.post(url, headers=headers).status_code, 403)
        self.operador.user_permissions.add(*Permission.objects.filter(
            content_type__app_label='app', codename__in=['view_pedido', 'cancelar_pedido_estoque'],
        ))
        self.assertEqual(cliente.post(url).status_code, 403)
        self.assertEqual(cliente.post(url, headers=headers).status_code, 400)
        dados = {'motivo': 'Cancelamento solicitado no teste.'}
        self.assertTrue(cliente.post(url, dados, headers=headers).json()['alterado'])
        self.assertFalse(cliente.post(url, dados, headers=headers).json()['alterado'])

    def test_admin_historico_exige_mfa_e_bloqueia_edicao(self):
        registro, _ = self.mover(Tipo.ENTRADA, 1)
        admin = User.objects.create_superuser('admin-estoque-ficticio')
        self.client.force_login(admin)
        lista = reverse('admin:app_movimentacaoestoque_changelist')
        self.assertEqual(self.client.get(lista).status_code, 403)
        sessao = self.client.session
        sessao['usuario_mfa_confirmado'] = admin.pk
        sessao.save()
        self.assertEqual(self.client.get(lista).status_code, 200)
        editar = reverse('admin:app_movimentacaoestoque_change', args=[registro.pk])
        excluir = reverse('admin:app_movimentacaoestoque_delete', args=[registro.pk])
        self.assertEqual(self.client.post(editar, {'quantidade': 8}).status_code, 403)
        self.assertEqual(self.client.post(excluir, {'post': 'yes'}).status_code, 403)


class MovimentacaoConcorrenteTestes(TransactionTestCase):
    def test_duas_saidas_na_ultima_unidade(self):
        produto = produto_ficticio(estoque=1)
        barreira = Barrier(2, timeout=5)

        def tentar():
            try:
                barreira.wait()
                movimentar(produto_id=produto.pk, tipo=Tipo.SAIDA, quantidade=1,
                           motivo='Teste concorrente', chave=uuid4())
                return True
            except EstoqueInvalido:
                return False
            except OperationalError as erro:
                if 'locked' not in str(erro).lower():
                    raise
                return False
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=2) as pool:
            resultados = list(pool.map(lambda _: tentar(), range(2)))
        self.assertCountEqual(resultados, [True, False])
        produto.refresh_from_db()
        self.assertEqual(produto.estoque, 0)
        self.assertEqual(MovimentacaoEstoque.objects.count(), 1)
