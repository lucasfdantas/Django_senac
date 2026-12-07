import csv
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from unittest.mock import patch
from uuid import uuid4

from django.contrib.auth.models import Group, Permission, User
from django.db import OperationalError, connections
from django.test import Client, TestCase, TransactionTestCase
from django.urls import reverse
from django.utils import timezone

from app.carrinho import criar_pedido
from app.estoque import cancelar_pedido
from app.models import Categoria, HistoricoPedido, MovimentacaoEstoque, Pedido, Produto


def amostra():
    categoria = Categoria.objects.create(nome='Categoria fictícia')
    return Produto.objects.create(categoria=categoria, nome='Amostra', sku='TESTE-PED',
                                  estoque=6, preco_venda='23.50', preco_custo='2.00')


def permissao(codigo):
    return Permission.objects.get(content_type__app_label='app', codename=codigo)


class PedidosTestes(TestCase):
    def setUp(self):
        self.produto = amostra()
        self.comprador = User.objects.create_user('comprador-ficticio')
        self.operador = User.objects.create_user('operador-ficticio')
        self.operador.user_permissions.add(permissao('view_pedido'))
        self.pedido = criar_pedido(self.comprador, {str(self.produto.pk): 2}, uuid4())

    def logar(self, usuario, *, mfa=True):
        cliente = Client(enforce_csrf_checks=True)
        cliente.force_login(usuario)
        if mfa:
            sessao = cliente.session
            sessao['usuario_mfa_confirmado'] = usuario.pk
            sessao.save()
        return cliente

    def test_lista_paginada_pesquisa_e_filtros(self):
        Pedido.objects.bulk_create([Pedido(usuario='ficticio', total=10, metodo_pagamento='pix') for _ in range(13)])
        cliente = self.logar(self.operador)
        url = reverse('api_pedidos')
        self.assertEqual(len(cliente.get(url).json()['results']), 12)
        self.assertEqual(len(cliente.get(url, {'page': 2}).json()['results']), 2)
        hoje = timezone.localdate().isoformat()
        filtros = {'numero': self.pedido.pk, 'status': 'pendente', 'inicio': hoje, 'fim': hoje, 'metodo': 'sem_metodo'}
        resultado = cliente.get(url, filtros).json()
        self.assertEqual(resultado['count'], 1)
        self.assertEqual(resultado['results'][0]['quantidade_itens'], 2)
        self.assertEqual(cliente.get(url, {'ordem': '-valor'}).json()['results'][0]['id'], self.pedido.pk)
        self.assertEqual(cliente.get(url, {'metodo': 'pix'}).json()['count'], 13)
        self.assertEqual(cliente.get(url, {'inicio': '2026-10-02', 'fim': '2026-10-01'}).status_code, 400)

    def test_detalhe_protegido_e_precos_historicos(self):
        pk = [self.pedido.pk]
        detalhe = reverse('api_pedido', args=pk)
        self.assertEqual(self.logar(self.operador, mfa=False).get(detalhe).status_code, 403)
        self.comprador.groups.add(Group.objects.create(name='cliente'))
        self.comprador.user_permissions.add(permissao('view_pedido'))
        cliente = self.logar(self.comprador)
        self.assertEqual(cliente.get(detalhe).status_code, 403)
        self.assertEqual(cliente.get(reverse('sucesso_pedido', args=pk)).status_code, 200)
        self.assertEqual(self.logar(User.objects.create_user('outro-ficticio')).get(
            reverse('sucesso_pedido', args=pk)).status_code, 404)
        cliente = self.logar(self.operador)
        self.produto.preco_venda = '99.00'
        self.produto.save(update_fields=['preco_venda'])
        dados = cliente.get(detalhe).json()
        self.assertEqual(dados['cliente_id'], self.comprador.pk)
        self.assertNotIn('usuario', dados)
        item = cliente.get(reverse('api_pedido_itens', args=pk)).json()['results'][0]
        self.assertEqual((item['preco'], item['subtotal']), ('23.50', '47.00'))
        self.assertNotIn('preco_custo', item)

    def test_historico_e_estoque_tem_permissoes_independentes(self):
        cliente = self.logar(self.operador)
        historico = reverse('api_pedido_historico', args=[self.pedido.pk])
        estoque = reverse('api_pedido_estoque', args=[self.pedido.pk])
        self.assertEqual(cliente.get(historico).status_code, 403)
        self.assertEqual(cliente.get(estoque).status_code, 403)
        self.operador.user_permissions.add(permissao('view_historicopedido'))
        self.assertEqual(cliente.get(historico).json()['results'][0]['anterior'], '')
        self.assertEqual(cliente.get(estoque).status_code, 403)
        self.operador.user_permissions.add(permissao('view_movimentacaoestoque'))
        self.assertEqual(cliente.get(estoque).json()['count'], 1)
        token = cliente.get(reverse('api_csrf')).json()['token']
        self.assertEqual(cliente.delete(historico, headers={'X-CSRFToken': token}).status_code, 405)
        antigo = Pedido.objects.create(usuario='legado-ficticio', total=10)
        self.assertEqual(cliente.get(reverse('api_pedido_historico', args=[antigo.pk])).json()['count'], 0)

    def test_cancelamento_reverte_quando_gravacao_do_evento_falha(self):
        with patch('app.estoque.HistoricoPedido.objects.create', side_effect=RuntimeError):
            with self.assertRaises(RuntimeError):
                cancelar_pedido(self.pedido.pk, self.operador, 'Falha fictícia')
        self.pedido.refresh_from_db()
        self.produto.refresh_from_db()
        self.assertEqual((self.pedido.status, self.produto.estoque), ('pendente', 4))
        self.assertEqual(MovimentacaoEstoque.objects.filter(pedido=self.pedido).count(), 1)
        self.assertEqual(self.pedido.historico.count(), 1)
        cancelar_pedido(self.pedido.pk, self.operador, 'Motivo original')
        cancelar_pedido(self.pedido.pk, self.operador, 'Tentativa repetida')
        self.assertEqual(self.pedido.historico.get(novo='cancelado').motivo, 'Motivo original')

    def test_checkout_reverte_quando_gravacao_do_evento_falha(self):
        with patch('app.carrinho.HistoricoPedido.objects.create', side_effect=RuntimeError):
            with self.assertRaises(RuntimeError):
                criar_pedido(self.comprador, {str(self.produto.pk): 1}, uuid4())
        self.produto.refresh_from_db()
        self.assertEqual(self.produto.estoque, 4)
        self.assertEqual(Pedido.objects.count(), 1)
        self.assertEqual(MovimentacaoEstoque.objects.count(), 1)

    def test_csv_limite_formulas_e_dados_minimos(self):
        cliente = self.logar(self.operador)
        url = reverse('api_pedidos_exportar')
        self.assertEqual(cliente.get(url).status_code, 403)
        self.operador.user_permissions.add(permissao('exportar_pedidos'))
        Pedido.objects.filter(pk=self.pedido.pk).update(metodo_pagamento=' =1+1')
        resposta = cliente.get(url, {'numero': self.pedido.pk})
        self.assertEqual(resposta.status_code, 200)
        linhas = list(csv.reader(resposta.content.decode('utf-8-sig').splitlines()))
        self.assertEqual(len(linhas), 2)
        self.assertEqual(linhas[1][3:5], ['47.00', "' =1+1"])
        self.assertNotIn('comprador-ficticio', resposta.content.decode())
        with patch('painel.api_pedidos.LIMITE_CSV', 0):
            self.assertEqual(cliente.get(url).status_code, 400)

    def test_indicadores_distinguem_pago_legado_de_receita(self):
        Pedido.objects.create(usuario='legado-ficticio', total='80.00', status='pago')
        Pedido.objects.create(usuario='cancelado-ficticio', total='5.00', status='cancelado')
        dados = self.logar(self.operador).get(reverse('api_pedidos_indicadores')).json()
        self.assertEqual((dados['valor_pedidos'], dados['valor_pendente'], dados['valor_cancelado']),
                         ('132.00', '47.00', '5.00'))
        self.assertIsNone(dados['valor_confirmado'])
        self.assertIsNone(dados['pagos_confirmados'])


class CancelamentosConcorrentesTestes(TransactionTestCase):
    def test_reposicao_e_evento_ocorrem_uma_vez(self):
        produto = amostra()
        usuario = User.objects.create_user('operador-concorrente-ficticio')
        pedido = criar_pedido(usuario, {str(produto.pk): 2}, uuid4())
        partida = Barrier(2, timeout=10)

        def cancelar():
            try:
                partida.wait()
                return cancelar_pedido(pedido.pk, usuario, 'Cancelamento fictício')[1]
            except OperationalError as erro:
                if 'locked' not in str(erro).lower():
                    raise
                return False
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=2) as executor:
            resultados = list(executor.map(lambda _: cancelar(), range(2)))
        self.assertCountEqual(resultados, [True, False])
        self.assertFalse(cancelar_pedido(pedido.pk, usuario, 'Reenvio')[1])
        produto.refresh_from_db()
        self.assertEqual(produto.estoque, 6)
        self.assertEqual(pedido.historico.filter(novo='cancelado').count(), 1)
