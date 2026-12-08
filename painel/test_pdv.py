from decimal import Decimal
from uuid import uuid4

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group, Permission
from django.test import Client, TestCase, override_settings
from django.urls import reverse

from app.caixa import abrir_caixa, fechar_caixa
from app.models import Caixa, Categoria, HistoricoPedido, MovimentoCaixa, MovimentacaoEstoque, Pedido, Produto


@override_settings(DJANGO_ENV='development')
class PontoDeVendaTestes(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.operador = cls.criar_operador('caixa-exemplo')
        cls.categoria = Categoria.objects.create(nome='Bebidas fictícias')
        cls.agua = cls.criar_produto('EX-01', 'Água fictícia', '5.00', 5)
        cls.suco = cls.criar_produto('EX-02', 'Suco fictício', '10.00', 2)
        cls.criar_produto('EX-03', 'Sem saldo', '1.00', 0)
        cls.criar_produto('EX-04', 'Inativo', '1.00', 10, ativo=False)

    @classmethod
    def criar_operador(cls, nome):
        usuario = get_user_model().objects.create_user(nome)
        usuario.user_permissions.add(Permission.objects.get(
            content_type__app_label='app', codename='operar_pdv',
        ))
        return usuario

    @classmethod
    def criar_produto(cls, sku, nome, preco, saldo, ativo=True):
        return Produto.objects.create(
            categoria=cls.categoria, sku=sku, nome=nome, preco_venda=preco,
            preco_custo='0.50', estoque=saldo, ativo=ativo,
        )

    def autenticar(self, usuario, *, mfa=True):
        cliente = Client(enforce_csrf_checks=True)
        cliente.force_login(usuario)
        if mfa:
            sessao = cliente.session
            sessao['usuario_mfa_confirmado'] = usuario.pk
            sessao.save()
        csrf = cliente.get(reverse('api_csrf'))
        return cliente, csrf.json().get('token')

    def setUp(self):
        self.caixa, self.csrf = self.autenticar(self.operador)
        self.sessao, _ = abrir_caixa(caixa_id=Caixa.objects.create(nome='Caixa fictício').pk,
                                    operador=self.operador, saldo_inicial=Decimal('0.00'), chave=uuid4())
        self.dados = {
            'chave': str(uuid4()), 'metodo': 'dinheiro', 'total_exibido': '20.00',
            'sessao_id': self.sessao.pk, 'valor_recebido': '25.00',
            'itens': [{'produto': self.agua.pk, 'quantidade': 2}, {'produto': self.suco.pk, 'quantidade': 1}],
        }
        self.vendas = reverse('api_pdv_vendas')
        self.produtos = reverse('api_pdv_produtos')

    def registrar(self, **alteracoes):
        dados = dict(self.dados)
        if alteracoes.get('metodo', 'dinheiro') != 'dinheiro':
            dados['valor_recebido'] = None
        return self.caixa.post(self.vendas, {**dados, **alteracoes}, content_type='application/json',
                              headers={'X-CSRFToken': self.csrf})

    def conferir_estoque(self, agua, suco):
        self.agua.refresh_from_db()
        self.suco.refresh_from_db()
        self.assertEqual((self.agua.estoque, self.suco.estoque), (agua, suco))

    def test_acesso_minimo_mfa_e_csrf(self):
        sem_mfa, _ = self.autenticar(self.operador, mfa=False)
        self.assertEqual(sem_mfa.get(self.produtos).status_code, 403)
        self.assertEqual(self.client.get(self.produtos).status_code, 403)
        self.assertTrue(self.caixa.get(reverse('api_permissoes')).json()['pdv'])
        self.assertEqual(self.caixa.get(reverse('api_pedidos')).status_code, 403)
        self.assertEqual(self.caixa.get(reverse('api_produtos')).status_code, 403)
        self.assertEqual(self.caixa.post(self.vendas, self.dados, content_type='application/json').status_code, 403)
        cliente = self.criar_operador('cliente-exemplo')
        cliente.groups.add(Group.objects.create(name='cliente'))
        conta, token = self.autenticar(cliente)
        self.assertFalse(conta.get(reverse('api_permissoes')).json()['pdv'])
        self.assertEqual(conta.get(self.produtos).status_code, 403)
        self.assertEqual(conta.post(self.vendas, self.dados, content_type='application/json',
                                    headers={'X-CSRFToken': token}).status_code, 403)
        sem_permissao, _ = self.autenticar(get_user_model().objects.create_user('sem-permissao'))
        self.assertEqual(sem_permissao.get(self.produtos).status_code, 403)
        self.assertFalse(Pedido.objects.exists())

    def test_catalogo_busca_filtro_e_campos_minimos(self):
        resposta = self.caixa.get(self.produtos)
        self.assertEqual(resposta.status_code, 200)
        self.assertIn('no-store', resposta['Cache-Control'])
        self.assertEqual(resposta.json()['count'], 2)
        self.assertEqual(set(resposta.json()['results'][0]), {'id', 'nome', 'sku', 'preco_venda', 'estoque', 'imagem'})
        for busca in ('Suco', 'EX-02', str(self.suco.pk)):
            with self.subTest(busca=busca):
                dados = self.caixa.get(self.produtos, {'q': busca, 'categoria': self.categoria.pk}).json()
                self.assertEqual([produto['id'] for produto in dados['results']], [self.suco.pk])
        self.assertEqual(self.caixa.get(self.produtos, {'categoria': 'inválida'}).status_code, 400)
        self.assertEqual(self.caixa.get(reverse('api_pdv_categorias')).json()['count'], 1)

    def test_venda_grava_preco_estoque_historico_e_registro_administrativo(self):
        resposta = self.registrar()
        self.assertEqual(resposta.status_code, 201, resposta.json())
        pedido = Pedido.objects.get(pk=resposta.json()['id'])
        self.assertEqual(pedido.status, Pedido.REGISTRADO_PDV)
        self.assertIsNone(pedido.comprador)
        self.assertEqual(pedido.sessao_caixa, self.sessao)
        self.assertEqual(pedido.total, Decimal('20.00'))
        self.assertEqual(pedido.valor_recebido_pdv, Decimal('25.00'))
        self.assertEqual(resposta.json()['troco'], '5.00')
        self.assertEqual(MovimentoCaixa.objects.get(venda=pedido).valor, Decimal('20.00'))
        self.assertEqual(dict(pedido.itens.values_list('produto_id', 'preco')),
                         {self.agua.pk: Decimal('5.00'), self.suco.pk: Decimal('10.00')})
        self.assertEqual(HistoricoPedido.objects.get(pedido=pedido).responsavel, self.operador)
        self.assertEqual(MovimentacaoEstoque.objects.filter(pedido=pedido, responsavel=self.operador).count(), 2)
        self.conferir_estoque(3, 1)
        self.assertEqual(self.caixa.get(reverse('sucesso_pedido', args=[pedido.pk])).status_code, 404)
        self.operador.user_permissions.add(Permission.objects.get(
            content_type__app_label='app', codename='view_pedido',
        ))
        pedido_api = self.caixa.get(reverse('api_pedido', args=[pedido.pk])).json()
        self.assertEqual(pedido_api['status'], Pedido.REGISTRADO_PDV)
        self.assertFalse(pedido_api['pagamento_confirmado'])
        self.assertFalse(pedido_api['pdv_anterior_ao_caixa'])

    def test_reenvio_recupera_venda_sem_segunda_baixa_e_nao_expoe_a_outro_operador(self):
        primeira = self.registrar(metodo='debito')
        self.suco.ativo = False
        self.suco.save(update_fields=['ativo'])
        repetida = self.registrar(metodo='debito', itens=list(reversed(self.dados['itens'])))
        self.assertEqual(repetida.status_code, 200)
        self.assertEqual(repetida.json(), primeira.json())
        self.assertEqual(self.registrar(metodo='pix').json()['codigo'], 'chave_em_uso')
        self.caixa, self.csrf = self.autenticar(self.criar_operador('outro-caixa'))
        conflito = self.registrar(metodo='debito')
        self.assertEqual(conflito.status_code, 409)
        self.assertNotIn('id', conflito.json())
        self.assertEqual(Pedido.objects.count(), 1)
        self.assertEqual(HistoricoPedido.objects.count(), 1)
        self.assertEqual(MovimentacaoEstoque.objects.count(), 2)
        self.conferir_estoque(3, 1)

    def test_preco_alterado_e_falta_de_estoque_revertem_toda_a_venda(self):
        sem_saldo = [self.dados['itens'][0], {'produto': self.suco.pk, 'quantidade': 3}]
        for alteracoes in ({'itens': sem_saldo}, {'total_exibido': '0.01'}):
            with self.subTest(alteracoes=alteracoes):
                resposta = self.registrar(**alteracoes)
                self.assertEqual(resposta.status_code, 409)
                self.assertEqual(resposta.json()['codigo'], 'revisar_venda')
                self.assertFalse(Pedido.objects.exists())
                self.assertFalse(MovimentacaoEstoque.objects.exists())
                self.assertFalse(HistoricoPedido.objects.exists())
                self.conferir_estoque(5, 2)

    def test_rejeita_metodo_invalido_itens_duplicados_e_quantidades_invalidas(self):
        item = self.dados['itens'][0]
        for alteracoes in ({'metodo': 'boleto'}, {'itens': [item, item]}, {'itens': []},
                           {'itens': [{**item, 'quantidade': -1}]}, {'chave': 'inválida'}):
            with self.subTest(alteracoes=alteracoes):
                self.assertEqual(self.registrar(**alteracoes).status_code, 400)
        self.assertFalse(Pedido.objects.exists())

    def test_exige_sessao_aberta_da_conta_e_protege_campos(self):
        self.assertIsNotNone(self.caixa.get(reverse('api_pdv_caixa')).json()['sessao'])
        self.assertEqual(self.registrar(sessao_id=None).json()['codigo'], 'sem_caixa')
        self.assertEqual(self.registrar(sessao_id=self.sessao.pk + 1).json()['codigo'], 'sem_caixa')
        self.assertEqual(self.registrar(valor_recebido='19.99').json()['codigo'], 'valor_recebido_invalido')
        self.assertEqual(self.registrar(metodo='pix', valor_recebido='20.00').status_code, 400)
        self.assertFalse(Pedido.objects.exists())
        self.conferir_estoque(5, 2)

    def test_reenvio_depois_de_fechar_retorna_venda_sem_criar_nova(self):
        resposta = self.registrar()
        self.assertEqual(resposta.status_code, 201)
        fechar_caixa(sessao_id=self.sessao.pk, operador=self.operador,
                     valor_contado=Decimal('20.00'), justificativa='', chave=uuid4())
        self.assertEqual(self.registrar().json(), resposta.json())
        self.assertEqual(self.registrar(chave=str(uuid4())).json()['codigo'], 'sessao_encerrada')
        self.assertIsNone(self.caixa.get(reverse('api_pdv_caixa')).json()['sessao'])
        self.assertEqual(Pedido.objects.count(), 1)
        self.assertEqual(MovimentoCaixa.objects.count(), 1)
        self.conferir_estoque(3, 1)
