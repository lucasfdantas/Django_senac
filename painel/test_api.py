from django.contrib.auth.models import Permission, User
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from django.utils.crypto import get_random_string
from django.core.files.uploadedfile import SimpleUploadedFile
from PIL import Image

from app.models import Categoria, Pedido, Produto
from login.models import TwoFactorCode


@override_settings(EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend')
class ApiGerencialTestes(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.senha = get_random_string(32)
        cls.operador = User.objects.create_user(
            'operador-api', 'operador@exemplo.invalid', cls.senha, first_name='Operador',
        )
        cls.categoria = Categoria.objects.create(nome='Categoria fictícia')
        Produto.objects.create(
            sku='API-001', nome='Produto fictício', categoria=cls.categoria, estoque=2,
            estoque_minimo=2, preco_venda='19.99', preco_custo='9.00',
        )
        Produto.objects.create(
            sku='API-002', nome='Outro produto', categoria=cls.categoria, estoque=4,
            estoque_minimo=1, ativo=False, preco_venda='25.00', preco_custo='10.00',
        )
        Pedido.objects.create(usuario='cliente-ficticio', total='19.99')

    def confirmar_mfa(self, cliente, usuario):
        url = reverse('login', query={'confirmar_mfa': '1', 'next': '/gestao/'})
        cliente.get(url)
        campos = {'email': usuario.email, 'senha': self.senha}
        if 'csrftoken' in cliente.cookies:
            campos['csrfmiddlewaretoken'] = cliente.cookies['csrftoken'].value
        self.assertEqual(cliente.post(url, campos)['Location'], '/mfa/')
        desafio = TwoFactorCode.objects.get(user=usuario, is_used=False)
        campos = {'code': desafio.code}
        if 'csrftoken' in cliente.cookies:
            campos['csrfmiddlewaretoken'] = cliente.cookies['csrftoken'].value
        self.assertEqual(cliente.post(reverse('mfa'), campos)['Location'], '/gestao/')

    def test_visitante_e_requisicoes_com_cabecalho_falso_sao_bloqueados(self):
        for rota in ('api_identidade', 'api_permissoes', 'api_indicadores', 'api_produtos', 'api_categorias'):
            with self.subTest(rota=rota):
                resposta = self.client.get(reverse(rota), headers={'X-MFA-Verified': 'true'})
                self.assertEqual(resposta.status_code, 403)
                self.assertIn('no-store', resposta['Cache-Control'])

    def test_permissoes_por_endpoint_e_respostas(self):
        self.confirmar_mfa(self.client, self.operador)
        self.assertEqual(self.client.get(reverse('api_identidade')).json(), {'nome': 'Operador'})
        self.assertEqual(self.client.get(reverse('api_indicadores')).status_code, 403)
        self.assertEqual(self.client.get(reverse('api_produtos')).status_code, 403)
        self.assertEqual(self.client.get(reverse('api_categorias')).status_code, 403)
        for codename in ('view_produto', 'view_pedido', 'view_categoria'):
            self.operador.user_permissions.add(Permission.objects.get(
                content_type__app_label='app', codename=codename,
            ))
        self.assertEqual(self.client.get(reverse('api_permissoes')).json(),
                         {'gerencial': True, 'produtos': True, 'categorias': True,
                          'criar_produto': False, 'editar_produto': False,
                          'criar_categoria': False, 'editar_categoria': False,
                          'estoque': True, 'historico_estoque': False, 'movimentar_estoque': False,
                          'pedidos': True, 'pdv': False, 'cancelar_pedidos': False, 'historico_pedidos': False,
                          'caixa': dict.fromkeys(('gerenciar', 'abrir', 'proprio', 'outros', 'sangria', 'suprimento',
                                                 'fechar', 'divergencias', 'relatorios'), False),
                          'financeiro': dict.fromkeys(('consultar', 'gerenciar', 'criar', 'editar', 'liquidar',
                                                      'cancelar', 'relatorios', 'exportar'), False),
                          'exportar_pedidos': False, 'fornecedores': False,
                          'criar_fornecedor': False, 'editar_fornecedor': False, 'compras': False,
                          'custos_compra': False, 'criar_compra': False, 'editar_compra': False,
                          'confirmar_compra': False, 'receber_compra': False, 'cancelar_compra': False})
        resposta = self.client.get(reverse('api_indicadores')).json()
        self.assertEqual(resposta['total_produtos'], 2)
        self.assertEqual(resposta['estoque_baixo'], 1)
        self.assertEqual(sum(quantidade for _, quantidade in resposta['pedidos_por_status']), 1)
        produtos = self.client.get(reverse('api_produtos'), {'estoque_baixo': '1'}).json()
        self.assertEqual(produtos['count'], 1)
        self.assertTrue(produtos['results'][0]['estoque_baixo'])
        self.assertNotIn('preco_custo', produtos['results'][0])
        self.assertEqual(self.client.get(reverse('api_categorias')).json()['count'], 1)
        self.assertEqual(self.client.post(reverse('api_produtos')).status_code, 403)

    def test_login_admin_ainda_exige_mfa_e_csrf(self):
        conta = User.objects.create_superuser('admin-api', 'admin@exemplo.invalid', self.senha)
        cliente = Client(enforce_csrf_checks=True, HTTP_HOST='127.0.0.1:5173')
        url = reverse('admin:login')
        cliente.get(url)
        resposta = cliente.post(url, {
            'username': conta.username, 'password': self.senha,
            'csrfmiddlewaretoken': cliente.cookies['csrftoken'].value,
        }, HTTP_ORIGIN='http://127.0.0.1:5173')
        self.assertEqual(resposta.status_code, 302)
        self.assertEqual(int(cliente.session['_auth_user_id']), conta.pk)
        resposta = cliente.get(reverse('api_indicadores'))
        self.assertEqual(resposta.status_code, 403)
        self.assertEqual(resposta.json()['codigo'], 'mfa_necessario')
        self.assertEqual(cliente.get(reverse('painel_gerencial')).status_code, 302)
        self.assertEqual(cliente.post(reverse('login') + '?confirmar_mfa=1', {
            'email': conta.email, 'senha': self.senha,
        }).status_code, 403)
        cookie_anterior = cliente.cookies['sessionid'].value
        self.confirmar_mfa(cliente, conta)
        self.assertNotEqual(cliente.cookies['sessionid'].value, cookie_anterior)
        self.assertEqual(cliente.get(reverse('api_indicadores')).status_code, 200)
        self.assertEqual(cliente.post(reverse('api_produtos')).status_code, 403)

    def preparar_cadastro(self, *permissoes):
        cliente = Client(enforce_csrf_checks=True)
        self.operador.user_permissions.add(*Permission.objects.filter(
            content_type__app_label='app', codename__in=permissoes,
        ))
        self.confirmar_mfa(cliente, self.operador)
        token = cliente.get(reverse('api_csrf')).json()['token']
        return cliente, {'X-CSRFToken': token}

    def test_cadastro_de_produto_inicia_zerado_e_respeita_integridade(self):
        cliente, headers = self.preparar_cadastro('view_produto', 'add_produto')
        url = reverse('api_produtos')
        dados = {'nome': 'Nova amostra', 'sku': 'NOVA-01', 'categoria_id': self.categoria.pk,
                 'preco_venda': '20.50', 'preco_custo': '10.00'}
        self.assertEqual(cliente.post(url, dados).status_code, 403)
        self.assertEqual(cliente.post(url, {**dados, 'estoque': 30}, headers=headers).status_code, 400)
        resposta = cliente.post(url, dados, headers=headers)
        self.assertEqual(resposta.status_code, 201, resposta.json())
        self.assertEqual(resposta.json()['estoque'], 0)
        self.assertNotIn('preco_custo', resposta.json())
        self.assertEqual(cliente.post(url, {**dados, 'sku': 'nova-01'}, headers=headers).status_code, 400)
        self.assertEqual(cliente.post(url, {**dados, 'sku': 'OUTRO', 'preco_venda': '-1'}, headers=headers).status_code, 400)
        detalhe = reverse('api_produto', args=[resposta.json()['id']])
        self.assertEqual(cliente.patch(detalhe, {}, 'application/json', headers=headers).status_code, 403)

    def test_edicao_filtros_e_desativacao_preservam_saldo(self):
        cliente, headers = self.preparar_cadastro('view_produto', 'change_produto')
        produto = Produto.objects.get(sku='API-001')
        url = reverse('api_produto', args=[produto.pk])
        self.assertEqual(cliente.get(url).json()['categoria_id'], self.categoria.pk)
        self.assertEqual(cliente.patch(url, {'estoque': 9}, 'application/json', headers=headers).status_code, 400)
        resposta = cliente.patch(url, {'nome': 'Cadastro alterado', 'ativo': False},
                                 'application/json', headers=headers)
        self.assertEqual(resposta.status_code, 200, resposta.json())
        produto.refresh_from_db()
        self.assertEqual(produto.estoque, 2)
        self.assertFalse(produto.ativo)
        filtros = {'q': 'api-001', 'ativo': '0', 'categoria': self.categoria.pk, 'estoque_baixo': '1'}
        self.assertEqual(cliente.get(reverse('api_produtos'), filtros).json()['count'], 1)
        self.assertEqual(cliente.delete(url, headers=headers).status_code, 405)

    def test_upload_rejeita_conteudo_falso(self):
        cliente, headers = self.preparar_cadastro('view_produto', 'add_produto')
        dados = {'nome': 'Amostra', 'sku': 'IMG-1', 'categoria_id': self.categoria.pk,
                 'preco_venda': '20', 'preco_custo': '10',
                 'imagem': SimpleUploadedFile('falsa.png', b'invalida', content_type='image/png')}
        self.assertEqual(cliente.post(reverse('api_produtos'), dados, headers=headers).status_code, 400)
        self.assertFalse(Produto.objects.filter(sku='IMG-1').exists())

    def test_upload_valido_e_regravado(self):
        cliente, headers = self.preparar_cadastro('view_produto', 'add_produto')
        imagem = BytesIO()
        Image.new('RGB', (16, 16), '#448899').save(imagem, format='PNG')
        marcador = b'dado-anexado-ficticio'
        dados = {'nome': 'Amostra', 'sku': 'IMG-2', 'categoria_id': self.categoria.pk,
                 'preco_venda': '20', 'preco_custo': '10',
                 'imagem': SimpleUploadedFile('amostra.png', imagem.getvalue() + marcador)}
        with TemporaryDirectory(dir=settings.BASE_DIR) as pasta, override_settings(MEDIA_ROOT=pasta):
            resposta = cliente.post(reverse('api_produtos'), dados, headers=headers)
            self.assertEqual(resposta.status_code, 201, resposta.json())
            produto = Produto.objects.get(sku='IMG-2')
            with produto.imagem.open() as armazenada:
                self.assertNotIn(marcador, armazenada.read())

    def test_categorias_edicao_busca_e_sem_exclusao(self):
        cliente, headers = self.preparar_cadastro('view_categoria', 'add_categoria', 'change_categoria')
        url = reverse('api_categorias')
        resposta = cliente.post(url, {'nome': 'Amostras'}, headers=headers)
        self.assertEqual(resposta.status_code, 201, resposta.json())
        detalhe = reverse('api_categoria', args=[self.categoria.pk])
        self.assertEqual(cliente.patch(detalhe, {'nome': 'Nova categoria'},
                         'application/json', headers=headers).status_code, 200)
        self.assertEqual(cliente.get(url, {'q': 'Nova'}).json()['count'], 1)
        self.assertEqual(cliente.delete(detalhe, headers=headers).status_code, 405)
        self.assertEqual(Produto.objects.filter(categoria=self.categoria).count(), 2)
from io import BytesIO
from tempfile import TemporaryDirectory

from django.conf import settings
