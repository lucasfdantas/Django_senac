from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from decimal import Decimal
from importlib import import_module
from io import BytesIO, StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Barrier
from uuid import uuid4

from django.apps import apps
from django.conf import settings
from django.contrib import admin
from django.contrib.auth.models import Permission, User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import IntegrityError, OperationalError, connection, connections, transaction
from django.test import Client, RequestFactory, TestCase, TransactionTestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from PIL import Image

from .carrinho import CarrinhoInvalido, criar_pedido
from .models import Categoria, ItemPedido, Pedido, Produto


def produto_ficticio(categoria, sku='TESTE-01', **campos):
    valores = {
        'nome': f'Produto fictício {sku}', 'descricao': 'Amostra de teste',
        'preco_venda': Decimal('7.35'), 'preco_custo': Decimal('2.19'),
        'estoque': 5, 'estoque_minimo': 1,
    }
    return Produto.objects.create(categoria=categoria, sku=sku, **(valores | campos))


class CatalogoTestes(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.categoria = Categoria.objects.create(nome='Papelaria de teste')
        outra = Categoria.objects.create(nome='Outros de teste')
        cls.produto = produto_ficticio(cls.categoria, nome='Caderno Aurora')
        produto_ficticio(outra, 'TESTE-02', nome='Caderno Estelar')
        produto_ficticio(cls.categoria, 'TESTE-03', nome='Envelope Lunar', estoque=0)
        produto_ficticio(cls.categoria, 'TESTE-04', nome='Caderno Oculto', ativo=False)

    def test_busca_categoria_e_privacidade(self):
        resposta = self.client.get(reverse('catalogo'), {'q': 'cADERno', 'categoria': self.categoria.pk})
        self.assertContains(resposta, self.produto.nome)
        for texto in ['Estelar', 'Oculto', 'Lunar', '2,19', '2.19']:
            self.assertNotContains(resposta, texto)

    def test_paginas_sem_repeticao_e_sem_inativos(self):
        for i in range(15):
            produto_ficticio(self.categoria, f'PAG-{i}')
        primeira = self.client.get(reverse('catalogo')).context['produtos']
        segunda = self.client.get(reverse('catalogo'), {'page': 2}).context['produtos']
        resultados = [produto.pk for produto in [*primeira, *segunda]]
        self.assertEqual(len(resultados), len(set(resultados)))
        self.assertEqual(set(resultados), set(Produto.objects.filter(ativo=True).values_list('pk', flat=True)))

    def test_restricoes_no_banco_inclusive_updates(self):
        for campo, valor in [('preco_venda', 0), ('preco_custo', -1), ('estoque', -1), ('estoque_minimo', -1)]:
            with self.subTest(campo=campo), self.assertRaises(IntegrityError), transaction.atomic():
                Produto.objects.filter(pk=self.produto.pk).update(**{campo: valor})
        with self.assertRaises(IntegrityError), transaction.atomic():
            produto_ficticio(self.categoria, self.produto.sku.lower())


class CompraTestes(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.categoria = Categoria.objects.create(nome='Categoria de teste')
        cls.produto = produto_ficticio(cls.categoria)
        cls.usuario = User.objects.create_user(username='comprador-ficticio')

    def setUp(self):
        self.client.force_login(self.usuario)

    def adicionar(self, quantidade=1, produto=None, **extras):
        dados = {'produto_id': (produto or self.produto).pk, 'quantidade': quantidade, **extras}
        return self.client.post(reverse('loja_carrinho'), dados)

    def chave(self, cliente=None):
        resposta = (cliente or self.client).get(reverse('lista_carrinho'))
        return str(resposta.context['chave_checkout'])

    def finalizar(self, chave, cliente=None):
        return (cliente or self.client).post(reverse('view_checkout'), {'chave_checkout': chave})

    def test_precos_do_banco_snapshot_e_reenvio(self):
        self.adicionar(3, preco_produto='0.01', nome_produto='Nome fictício enviado pelo cliente')
        chave = self.chave()
        Produto.objects.filter(pk=self.produto.pk).update(preco_venda=Decimal('8.15'))
        self.finalizar(chave)
        self.finalizar(chave)
        pedido = Pedido.objects.get()
        item = ItemPedido.objects.get(pedido=pedido)
        self.assertEqual(pedido.comprador, self.usuario)
        self.assertEqual(item.produto, self.produto)
        self.assertEqual(item.nome, self.produto.nome)
        self.assertEqual(item.preco, Decimal('8.15'))
        self.assertEqual(pedido.total, Decimal('24.45'))
        self.assertEqual(item.subtotal(), pedido.total)
        self.produto.refresh_from_db()
        self.assertEqual(self.produto.estoque, 2)
        self.client.post(reverse('pagamento_pedido', args=[pedido.pk]), {'metodo_pagamento': 'cartao'})
        pedido.refresh_from_db()
        self.assertEqual(pedido.status, 'pendente')
        self.assertEqual(pedido.metodo_pagamento, 'cartao')

    def test_rejeita_quantidades_invalidas_e_produto_inativo(self):
        for valor in ['0', '-1', '1.5', '99', '', 'inválido']:
            with self.subTest(valor=valor):
                self.adicionar(valor)
                self.assertFalse(self.client.session.get('carrinho'))
        Produto.objects.filter(pk=self.produto.pk).update(ativo=False)
        self.adicionar()
        self.assertFalse(self.client.session.get('carrinho'))

    def test_sessao_antiga_nao_vira_compra_de_produto_com_id_coincidente(self):
        sessao = self.client.session
        sessao['carrinho'] = {str(self.produto.pk): {'preco': '42.30', 'qtd': 2, 'nome': 'Item estático'}}
        sessao['total_carrinho'] = 84.60
        sessao.save()
        resumo = self.client.get(reverse('lista_carrinho'))
        self.assertFalse(resumo.context['pode_finalizar'])
        self.assertFalse(resumo.context['itens'])

    def test_rollback_quando_um_item_fica_indisponivel(self):
        outro = produto_ficticio(self.categoria, 'TESTE-02')
        self.adicionar(2)
        self.adicionar(2, outro)
        chave = self.chave()
        Produto.objects.filter(pk=outro.pk).update(estoque=1)
        self.finalizar(chave)
        self.produto.refresh_from_db()
        self.assertEqual(self.produto.estoque, 5)
        self.assertFalse(Pedido.objects.exists())
        self.assertFalse(ItemPedido.objects.exists())

    def test_compradores_disputam_ultimo_item_com_carrinhos_distintos(self):
        Produto.objects.filter(pk=self.produto.pk).update(estoque=1)
        self.adicionar()
        segundo = Client()
        segundo.force_login(User.objects.create_user(username='segundo-ficticio'))
        segundo.post(reverse('loja_carrinho'), {'produto_id': self.produto.pk, 'quantidade': 1})
        primeira_chave = self.chave()
        segunda_chave = self.chave(segundo)
        self.finalizar(primeira_chave)
        self.finalizar(segunda_chave, segundo)
        self.assertEqual(Pedido.objects.count(), 1)
        self.produto.refresh_from_db()
        self.assertEqual(self.produto.estoque, 0)

    def test_checkout_exige_post_csrf_autenticacao_e_chave(self):
        self.adicionar()
        self.assertEqual(self.client.get(reverse('view_checkout')).status_code, 405)
        self.finalizar('invalida')
        cliente_csrf = Client(enforce_csrf_checks=True)
        cliente_csrf.force_login(self.usuario)
        self.assertEqual(self.finalizar(self.chave(), cliente_csrf).status_code, 403)
        self.assertEqual(Client().post(reverse('view_checkout')).status_code, 302)
        self.assertFalse(Pedido.objects.exists())

    def test_pedido_so_pode_ser_consultado_e_alterado_pelo_comprador(self):
        self.adicionar()
        self.finalizar(self.chave())
        pedido = Pedido.objects.get()
        self.client.force_login(User.objects.create_user(username='terceiro-ficticio'))
        for rota in ['pagamento_pedido', 'sucesso_pedido']:
            self.assertEqual(self.client.get(reverse(rota, args=[pedido.pk])).status_code, 404)
        resposta = self.client.post(reverse('pagamento_pedido', args=[pedido.pk]), {'metodo_pagamento': 'pix'})
        self.assertEqual(resposta.status_code, 404)
        pedido.refresh_from_db()
        self.assertFalse(pedido.metodo_pagamento)

    def test_vinculo_legado_exige_conta_existente_na_data_do_pedido(self):
        migracao = import_module('app.migrations.0003_catalogo_estoque')
        hoje = timezone.now()
        User.objects.filter(pk=self.usuario.pk).update(date_joined=hoje - timedelta(days=1))
        pedido = Pedido.objects.create(usuario=self.usuario.username, total=2)
        anterior = Pedido.objects.create(usuario=self.usuario.username, total=3)
        Pedido.objects.filter(pk=anterior.pk).update(created_at=hoje - timedelta(days=2))
        migracao.vincular_compradores(apps, connection.schema_editor())
        pedido.refresh_from_db()
        anterior.refresh_from_db()
        self.assertEqual(pedido.comprador_id, self.usuario.pk)
        self.assertIsNone(anterior.comprador_id)


class ConcorrenciaEstoqueTestes(TransactionTestCase):
    def test_transacoes_simultaneas_so_vendem_uma_unidade(self):
        categoria = Categoria.objects.create(nome='Categoria de concorrência')
        produto = produto_ficticio(categoria, estoque=1)
        compradores = [User.objects.create_user(username=f'comprador-{i}') for i in range(2)]
        partida = Barrier(2, timeout=10)

        def tentar_compra(comprador):
            try:
                partida.wait()
                criar_pedido(comprador, {str(produto.pk): 1}, uuid4())
                return True
            except CarrinhoInvalido:
                return False
            except OperationalError as erro:
                # O SQLite também pode sinalizar contenção imediatamente.
                if 'locked' not in str(erro).lower():
                    raise
                return False
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=2) as executor:
            resultados = list(executor.map(tentar_compra, compradores))
        self.assertCountEqual(resultados, [True, False])
        produto.refresh_from_db()
        self.assertEqual(produto.estoque, 0)
        self.assertEqual(Pedido.objects.count(), 1)
        self.assertEqual(ItemPedido.objects.get().quantidade, 1)


class GestaoTestes(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.usuario = User.objects.create_user(username='gestor-ficticio', is_staff=True)
        cls.categoria = Categoria.objects.create(nome='Categoria de teste')
        produto_ficticio(cls.categoria, estoque=1)
        produto_ficticio(cls.categoria, 'TESTE-02', ativo=False)
        Pedido.objects.create(usuario='cliente-ficticio', total=Decimal('1.00'), status='pendente')

    def test_painel_exige_as_duas_permissoes_e_apresenta_indicadores(self):
        url = reverse('painel_gerencial')
        self.assertEqual(self.client.get(url).status_code, 302)
        self.client.force_login(self.usuario)
        self.assertEqual(self.client.get(url).status_code, 403)
        sessao = self.client.session
        sessao['usuario_mfa_confirmado'] = self.usuario.pk
        sessao.save()
        for permissao in ['view_produto', 'view_pedido']:
            self.usuario.user_permissions.add(Permission.objects.get(content_type__app_label='app', codename=permissao))
            resposta = self.client.get(url)
            if permissao == 'view_produto':
                self.assertEqual(resposta.status_code, 403)
        self.assertEqual(resposta.status_code, 200)
        for campo, esperado in [('total_produtos', 2), ('produtos_ativos', 1), ('produtos_inativos', 1), ('estoque_baixo', 1)]:
            self.assertEqual(resposta.context[campo], esperado)
        self.assertEqual(sum(qtd for _, qtd in resposta.context['pedidos_por_status']), 1)

    def test_admin_exige_permissao_por_modelo(self):
        self.client.force_login(self.usuario)
        for modelo in [Categoria, Produto, Pedido]:
            url = reverse(f'admin:app_{modelo._meta.model_name}_changelist')
            self.assertEqual(self.client.get(url).status_code, 403)
            self.usuario.user_permissions.add(Permission.objects.get(
                content_type__app_label='app', codename=f'view_{modelo._meta.model_name}',
            ))
            if modelo is Pedido:
                self.assertEqual(self.client.get(url).status_code, 403)
                sessao = self.client.session
                sessao['usuario_mfa_confirmado'] = self.usuario.pk
                sessao.save()
            self.assertEqual(self.client.get(url).status_code, 200)

    def test_formulario_admin_valida_arquivo_por_conteudo_e_extensao(self):
        gestor = User.objects.create_superuser(username='admin-ficticio')
        req = RequestFactory().get('/')
        req.user = gestor
        formulario = admin.site._registry[Produto].get_form(req)
        dados = {'categoria': self.categoria.pk, 'nome': 'Imagem de teste', 'descricao': 'Fictícia',
                 'sku': 'TESTE-IMG', 'preco_venda': '7.00', 'preco_custo': '2.00', 'estoque': '1',
                 'estoque_minimo': '1', 'ativo': True}
        imagem = BytesIO()
        Image.new('RGB', (2, 2), 'white').save(imagem, format='PNG')
        for nome, conteudo, valida in [
            ('valida.png', imagem.getvalue(), True),
            ('formato.jpg', imagem.getvalue(), False),
            ('texto.png', b'amostra de teste', False),
        ]:
            with self.subTest(nome=nome):
                form = formulario(dados, {'imagem': SimpleUploadedFile(nome, conteudo, 'image/png')})
                self.assertEqual(form.is_valid(), valida, msg=str(form.errors))
                if not valida:
                    self.assertIn('imagem', form.errors)

    def test_cadastro_com_imagem_pelo_admin_aparece_no_catalogo(self):
        cliente = Client(enforce_csrf_checks=True)
        cliente.force_login(User.objects.create_superuser(username='operador-teste'))
        url_categoria = reverse('admin:app_categoria_add')
        self.assertEqual(cliente.get(url_categoria).status_code, 200)
        dados_categoria = {
            'nome': 'Categoria criada no Admin', 'descricao': 'Fictícia',
            'csrfmiddlewaretoken': cliente.cookies['csrftoken'].value,
        }
        self.assertEqual(cliente.post(url_categoria, dados_categoria).status_code, 302)
        categoria = Categoria.objects.get(nome=dados_categoria['nome'])

        url_produto = reverse('admin:app_produto_add')
        self.assertEqual(cliente.get(url_produto).status_code, 200)
        imagem = BytesIO()
        Image.new('RGB', (16, 12), 'blue').save(imagem, format='PNG')
        dados_produto = {
            'categoria': categoria.pk, 'nome': 'Amostra azul', 'descricao': 'Produto fictício',
            'sku': 'TESTE-ADMIN-IMG', 'preco_venda': '12.95', 'preco_custo': '4.25',
            'estoque': '6', 'estoque_minimo': '1', 'ativo': 'on',
            'imagem': SimpleUploadedFile('amostra.png', imagem.getvalue(), content_type='image/png'),
            'csrfmiddlewaretoken': cliente.cookies['csrftoken'].value,
        }
        with TemporaryDirectory(dir=settings.BASE_DIR) as pasta, override_settings(MEDIA_ROOT=pasta):
            self.assertEqual(cliente.post(url_produto, dados_produto).status_code, 302)
            produto = Produto.objects.get(sku=dados_produto['sku'])
            self.assertEqual(produto.estoque, 0)  # O campo forjado não altera o saldo.
            arquivo = Path(produto.imagem.path)
            self.assertTrue(arquivo.is_relative_to(Path(pasta)))
            with Image.open(arquivo) as salva:
                self.assertEqual(salva.size, (16, 12))
                self.assertEqual(salva.format, 'PNG')
                salva.verify()
            catalogo = Client().get(reverse('catalogo'), {'categoria': categoria.pk})
            self.assertContains(catalogo, produto.nome)
            self.assertContains(catalogo, produto.imagem.url)

    @override_settings(DJANGO_ENV='development', DEBUG=True)
    def test_populacao_demo_e_idempotente(self):
        call_command('popular_catalogo_dev', stdout=StringIO())
        contagens = (Categoria.objects.count(), Produto.objects.count())
        self.assertGreater(contagens[1], 2)
        call_command('popular_catalogo_dev', stdout=StringIO())
        self.assertEqual((Categoria.objects.count(), Produto.objects.count()), contagens)

    @override_settings(DJANGO_ENV='production', DEBUG=True)
    def test_populacao_demo_bloqueada_fora_de_desenvolvimento(self):
        with self.assertRaises(CommandError):
            call_command('popular_catalogo_dev', stdout=StringIO())
        self.assertEqual(Produto.objects.count(), 2)
