import csv
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from decimal import Decimal
from io import StringIO
from threading import Barrier
from unittest.mock import patch
from uuid import uuid4

from django.contrib.auth.models import Group, Permission, User
from django.db import IntegrityError, OperationalError, connections
from django.test import Client, TestCase, TransactionTestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from app import caixa, financeiro
from app.carrinho import criar_pedido
from app.compras import salvar_rascunho, transicionar_compra
from app.estoque import EstoqueInvalido, cancelar_pedido
from app.models import (
    Caixa, Categoria, CategoriaFinanceira, ContaFinanceira, EventoFinanceiro, Fornecedor,
    LiquidacaoFinanceira, MovimentoCaixa, Pedido, Produto, TituloFinanceiro,
)


def conceder(usuario, *codigos):
    usuario.user_permissions.add(*Permission.objects.filter(content_type__app_label='app', codename__in=codigos))


def produto_ficticio():
    return Produto.objects.create(nome='Produto financeiro fictício', sku='DEMO-FIN-01',
                                  categoria=Categoria.objects.create(nome='Amostras financeiras'),
                                  preco_venda=Decimal('12.50'), preco_custo=Decimal('5.00'), estoque=15)


@override_settings(DJANGO_ENV='development')
class FinanceiroAPITestes(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.hoje = timezone.localdate()
        cls.operador = User.objects.create_user('operador-financeiro-ficticio')
        conceder(cls.operador, 'consultar_financeiro', 'cadastrar_titulo_financeiro', 'editar_titulo_financeiro',
                 'liquidar_titulo_financeiro', 'cancelar_titulo_financeiro', 'consultar_relatorios_financeiros',
                 'exportar_financeiro', 'gerenciar_cadastros_financeiros', 'view_pedido', 'view_fornecedor',
                 'view_compra', 'ver_custos_compra')
        cls.pagar = CategoriaFinanceira.objects.create(nome='Pagamento fictício', natureza='pagar')
        cls.receber = CategoriaFinanceira.objects.create(nome='Recebimento fictício', natureza='receber')
        cls.banco = ContaFinanceira.objects.create(nome='Banco fictício', tipo='bancaria',
                                                   saldo_inicial=Decimal('100.00'), inicio_em=cls.hoje)
        cls.conta_caixa = ContaFinanceira.objects.create(nome='Conta caixa fictícia', tipo='caixa',
                                                         saldo_inicial=Decimal('10.00'), inicio_em=cls.hoje)
        cls.produto = produto_ficticio()

    def setUp(self):
        self.cliente, self.token = self.autenticar(self.operador)

    def autenticar(self, usuario, mfa=True):
        cliente = Client(enforce_csrf_checks=True)
        cliente.force_login(usuario)
        if mfa:
            sessao = cliente.session
            sessao['usuario_mfa_confirmado'] = usuario.pk
            sessao.save()
        return cliente, cliente.get(reverse('api_csrf')).json().get('token')

    def gravar(self, nome, dados, pk=None, verbo='post'):
        url = reverse(nome, args=[pk] if pk is not None else [])
        return getattr(self.cliente, verbo)(url, dados, content_type='application/json', headers={'X-CSRFToken': self.token})

    def cadastro(self, natureza, **dados):
        valor = {} if 'compra_id' in dados or 'pedido_id' in dados else {'valor': '20.00'}
        return self.gravar('api_fin_' + natureza, {
            'descricao': 'Exemplo fictício', 'categoria_id': getattr(self, natureza).pk,
            'competencia': self.hoje.isoformat(), 'vencimento': self.hoje.isoformat(), 'chave': str(uuid4()),
            **valor, **dados,
        })

    def criar(self, natureza, **dados):
        resposta = self.cadastro(natureza, **dados)
        self.assertEqual(resposta.status_code, 201, resposta.content)
        return resposta.json()['id']

    def transicao(self, natureza, pk, tipo='liquidar', **dados):
        conta = {'conta_id': self.banco.pk} if tipo == 'liquidar' else {}
        return self.gravar(f'api_fin_{natureza}_{tipo}', {
            'chave': str(uuid4()), 'motivo': 'Conferência fictícia', **conta, **dados,
        }, pk)

    def consulta(self, nome, **filtros):
        resposta = self.cliente.get(reverse(nome), filtros)
        self.assertEqual(resposta.status_code, 200, resposta.content)
        return resposta.json()

    def test_cadastro_das_duas_naturezas_e_reenvio_exato(self):
        for natureza in ('pagar', 'receber'):
            chave = str(uuid4())
            primeiro = self.criar(natureza, chave=chave)
            repetido = self.cadastro(natureza, chave=chave)
            self.assertEqual(repetido.status_code, 200)
            self.assertEqual(repetido.json()['id'], primeiro)
            self.assertTrue(repetido.json()['demonstrativo'])
            self.assertEqual(repetido.json()['responsavel_id'], self.operador.pk)
            self.assertEqual(self.cadastro(natureza, chave=chave, valor='21.00').json()['codigo'], 'chave_em_uso')
        self.assertEqual(TituloFinanceiro.objects.count(), 2)
        self.assertEqual(EventoFinanceiro.objects.count(), 2)
        self.assertFalse(LiquidacaoFinanceira.objects.exists())

    def test_valores_categoria_vencimento_e_identidade_validos(self):
        for valor in ('0', '-1', '0.001', '10000000000000.00'):
            self.assertEqual(self.cadastro('pagar', valor=valor).status_code, 400)
        data_anterior = (self.hoje - timedelta(days=1)).isoformat()
        self.assertEqual(self.cadastro('pagar', vencimento=data_anterior).json()['codigo'], 'vencimento_invalido')
        self.assertEqual(self.cadastro('pagar', categoria_id=self.receber.pk).json()['codigo'], 'categoria_invalida')
        self.assertEqual(self.cadastro('pagar', responsavel_id=99999).status_code, 400)
        self.assertFalse(TituloFinanceiro.objects.exists())

    def test_filtros_de_vencidos_competencia_e_categoria(self):
        antigo = (self.hoje - timedelta(days=3)).isoformat()
        pk = self.criar('pagar', descricao='Adiantamento fictício', competencia=antigo, vencimento=antigo)
        outro = self.criar('pagar')
        vencido = self.consulta('api_fin_pagar', situacao='vencido', categoria=self.pagar.pk, q='Adiantamento')
        self.assertEqual([(item['id'], item['vencido']) for item in vencido['results']], [(pk, True)])
        pendente = self.consulta('api_fin_pagar', situacao='pendente')
        self.assertEqual([item['id'] for item in pendente['results']], [outro])
        competencia = self.consulta('api_fin_pagar', referencia='competencia', fim=antigo)
        self.assertEqual(competencia['count'], 1)

    def test_liquidacao_integral_idempotente_e_imutavel(self):
        pk = self.criar('pagar', valor='20.04')
        chave = str(uuid4())
        primeira = self.transicao('pagar', pk, chave=chave)
        self.assertEqual(primeira.status_code, 200, primeira.content)
        self.assertEqual(primeira.json()['liquidacao']['conta_id'], self.banco.pk)
        self.assertEqual(primeira.json()['valor'], '20.04')
        self.assertEqual(self.transicao('pagar', pk, chave=chave).json(), primeira.json())
        self.assertEqual(self.transicao('pagar', pk).json()['codigo'], 'titulo_encerrado')
        self.assertEqual(self.transicao('pagar', pk, chave=chave, motivo='Mudança').json()['codigo'], 'chave_em_uso')
        self.assertEqual(self.transicao('pagar', pk, tipo='cancelar').json()['codigo'], 'titulo_encerrado')
        self.assertEqual(self.gravar('api_fin_pagar_titulo', {'chave': str(uuid4()), 'valor': '9.99'},
                                      pk, verbo='patch').json()['codigo'], 'titulo_encerrado')
        self.assertEqual(LiquidacaoFinanceira.objects.count(), 1)
        self.assertEqual(EventoFinanceiro.objects.filter(tipo='liquidado').count(), 1)

    def test_liquidacao_rejeita_valor_de_cliente_e_conta_inativa(self):
        pk = self.criar('receber')
        self.assertEqual(self.transicao('receber', pk, valor='1.00').status_code, 400)
        self.banco.ativa = False
        self.banco.save(update_fields=['ativa'])
        self.assertEqual(self.transicao('receber', pk).json()['codigo'], 'conta_indisponivel')
        self.assertFalse(LiquidacaoFinanceira.objects.exists())

    def test_cancelamento_e_edicao_pendente_auditaveis(self):
        pk = self.criar('receber')
        edicao = self.gravar('api_fin_receber_titulo', {'chave': str(uuid4()), 'valor': '39.99'}, pk, verbo='patch')
        self.assertEqual(edicao.status_code, 200, edicao.content)
        chave = str(uuid4())
        resp = self.transicao('receber', pk, tipo='cancelar', chave=chave)
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(self.transicao('receber', pk, tipo='cancelar', chave=chave).json()['situacao'], 'cancelado')
        self.assertEqual(self.transicao('receber', pk).json()['codigo'], 'titulo_encerrado')
        eventos = self.consulta('api_fin_historico', titulo=pk)
        self.assertEqual([e['tipo'] for e in eventos['results']], ['cancelado', 'editado', 'cadastrado'])
        self.assertEqual(eventos['results'][1]['alteracoes'], {'antes': {'valor': '20.00'}, 'depois': {'valor': '39.99'}})

    def test_reversao_transacional_quando_o_historico_falha(self):
        pk = self.criar('pagar')
        with patch('app.financeiro.gravar_evento', side_effect=IntegrityError('Falha fictícia')):
            self.assertEqual(self.transicao('pagar', pk).status_code, 409)
        self.assertFalse(LiquidacaoFinanceira.objects.exists())
        self.assertEqual(TituloFinanceiro.objects.get(pk=pk).situacao, 'pendente')
        self.assertEqual(EventoFinanceiro.objects.count(), 1)

    def test_saldo_exato_previsoes_e_filtros_do_regime_de_caixa(self):
        pagamento = self.criar('pagar', valor='19.99')
        entrada = self.criar('receber', valor='30.01')
        self.assertEqual(self.transicao('pagar', pagamento).status_code, 200)
        self.assertEqual(self.transicao('receber', entrada).status_code, 200)
        ontem = (self.hoje - timedelta(days=1)).isoformat()
        self.criar('pagar', valor='42.10', competencia=ontem, vencimento=ontem)
        self.criar('receber', valor='5.50')
        dados = self.consulta('api_fin_indicadores', categoria=self.receber.pk)
        self.assertEqual((dados['saldo_inicial'], dados['saldo'], dados['saldo_projetado']), ('110.00', '120.02', '83.42'))
        self.assertEqual((dados['a_pagar'], dados['a_receber'], dados['vencido_a_pagar']), ('42.10', '5.50', '42.10'))
        self.assertEqual((dados['entradas_periodo'], dados['saidas_periodo']), ('30.01', '0.00'))
        self.assertEqual(dados['serie_diaria'], [{'data': self.hoje.isoformat(), 'entradas': '30.01', 'saidas': '0.00'}])
        self.assertTrue(dados['demonstrativo'])
        por_conta = self.consulta('api_fin_saldos')
        self.assertEqual({r['id']: r['saldo'] for r in por_conta['results']},
                         {self.banco.pk: '110.02', self.conta_caixa.pk: '10.00'})
        self.assertEqual(self.consulta('api_fin_fluxo', natureza='pagar')['count'], 1)
        self.assertEqual(self.consulta('api_fin_fluxo', fim=ontem)['count'], 0)

    def test_compra_recebida_origem_unica_com_total_e_fornecedor(self):
        fornecedor = Fornecedor.objects.create(nome='Fornecedor fictício')
        compra = salvar_rascunho(self.operador, {
            'fornecedor_id': fornecedor.pk, 'data': self.hoje,
            'itens': [{'produto_id': self.produto.pk, 'quantidade': 2, 'custo_unitario': Decimal('5.25')}],
        })
        self.assertEqual(self.cadastro('pagar', compra_id=compra.pk).json()['codigo'], 'compra_invalida')
        transicionar_compra(compra.pk, 'confirmar', self.operador)
        transicionar_compra(compra.pk, 'receber', self.operador)
        self.assertFalse(TituloFinanceiro.objects.exists())
        self.assertFalse(LiquidacaoFinanceira.objects.exists())
        resposta = self.cadastro('pagar', compra_id=compra.pk)
        self.assertEqual(resposta.status_code, 201, resposta.content)
        self.assertEqual((resposta.json()['valor'], resposta.json()['fornecedor_id']), ('10.50', fornecedor.pk))
        self.assertEqual(self.cadastro('pagar', compra_id=compra.pk).json()['codigo'], 'origem_em_uso')
        self.assertEqual(self.cadastro('pagar', compra_id=compra.pk, valor='1').status_code, 400)
        self.assertFalse(LiquidacaoFinanceira.objects.exists())
        compra.refresh_from_db()
        self.assertEqual(compra.situacao, 'recebida')

    def test_pedido_online_e_pago_legado_sao_previsoes_ate_liquidacao_explicita(self):
        comprador = User.objects.create_user('comprador-financeiro-ficticio')
        pedido = criar_pedido(comprador, {self.produto.pk: 1}, uuid4())
        legado = Pedido.objects.create(usuario='cliente-ficticio', total='5.00', status='pago')
        self.assertFalse(TituloFinanceiro.objects.exists())
        primeiro = self.criar('receber', pedido_id=pedido.pk)
        self.criar('receber', pedido_id=legado.pk)
        self.assertEqual(self.consulta('api_fin_fluxo')['count'], 0)
        self.assertEqual(self.consulta('api_fin_indicadores')['a_receber'], '17.50')
        with self.assertRaises(EstoqueInvalido):
            cancelar_pedido(pedido.pk, self.operador)
        pedido.refresh_from_db()
        self.assertEqual(pedido.status, 'pendente')
        self.assertEqual(self.transicao('receber', primeiro, tipo='cancelar').status_code, 200)
        cancelar_pedido(pedido.pk, self.operador)
        pedido.refresh_from_db()
        self.assertEqual(pedido.status, 'cancelado')

    def test_caixa_fisico_e_pdv_registram_separadamente_sem_duplicar(self):
        sessao, _ = caixa.abrir_caixa(caixa_id=Caixa.objects.create(nome='Caixa físico fictício').pk,
                                    operador=self.operador, saldo_inicial=Decimal('10.00'), chave=uuid4())
        for tipo in ('suprimento', 'sangria'):
            caixa.registrar_movimento(sessao_id=sessao.pk, operador=self.operador, tipo=tipo,
                                      valor=Decimal('2.00'), motivo='Movimento fictício', chave=uuid4())
        vendas = {}
        for metodo in ('dinheiro', 'pix'):
            vendas[metodo], _ = caixa.registrar_venda(
                sessao_id=sessao.pk, operador=self.operador, itens={self.produto.pk: 1}, chave=uuid4(),
                metodo=metodo, total_exibido=Decimal('12.50'),
                valor_recebido=Decimal('15.00') if metodo == 'dinheiro' else None,
            )
        caixa.fechar_caixa(sessao_id=sessao.pk, operador=self.operador, valor_contado=Decimal('22.50'),
                          justificativa='', chave=uuid4())
        self.assertFalse(TituloFinanceiro.objects.exists())
        self.assertEqual(self.consulta('api_fin_indicadores')['saldo'], '110.00')
        for metodo, conta in [('dinheiro', self.conta_caixa), ('pix', self.banco)]:
            venda = vendas[metodo]
            self.assertEqual(self.cadastro('receber', pedido_id=venda.pk).json()['codigo'], 'pedido_invalido')
            dados = {'pedido_id': venda.pk, 'categoria_id': self.receber.pk, 'conta_id': conta.pk,
                     'chave': str(uuid4()), 'motivo': 'Confirmação fictícia'}
            resposta = self.gravar('api_fin_registrar_pdv', dados)
            self.assertEqual(resposta.status_code, 201, resposta.content)
            self.assertEqual((resposta.json()['origem'], resposta.json()['valor']), ('pdv', '12.50'))
            self.assertEqual(self.gravar('api_fin_registrar_pdv', dados).status_code, 200)
            self.assertEqual(self.gravar('api_fin_registrar_pdv', {**dados, 'chave': str(uuid4())}).json()['codigo'],
                             'origem_em_uso')
        self.assertEqual(MovimentoCaixa.objects.filter(sessao=sessao).count(), 3)
        self.assertEqual(LiquidacaoFinanceira.objects.count(), 2)
        self.assertEqual(self.consulta('api_fin_indicadores')['saldo'], '135.00')
        sessao.refresh_from_db()
        self.assertEqual(sessao.saldo_esperado, Decimal('22.50'))

    def test_pdv_legado_e_sem_trilha_nao_sao_reconhecidos(self):
        legado = Pedido.objects.create(usuario='', total='12.50', status=Pedido.REGISTRADO_PDV,
                                       metodo_pagamento='dinheiro')
        dados = {'pedido_id': legado.pk, 'categoria_id': self.receber.pk, 'conta_id': self.conta_caixa.pk,
                 'chave': str(uuid4()), 'motivo': 'Teste fictício'}
        self.assertEqual(self.gravar('api_fin_registrar_pdv', dados).json()['codigo'], 'venda_invalida')
        sessao, _ = caixa.abrir_caixa(caixa_id=Caixa.objects.create(nome='Caixa sem trilha fictícia').pk,
                                    operador=self.operador, saldo_inicial=Decimal('0.00'), chave=uuid4())
        sem_trilha = Pedido.objects.create(usuario='', total='12.50', status=Pedido.REGISTRADO_PDV,
                                         metodo_pagamento='dinheiro', sessao_caixa=sessao, valor_recebido_pdv='20.00')
        self.assertEqual(self.gravar('api_fin_registrar_pdv', {**dados, 'pedido_id': sem_trilha.pk}).json()['codigo'],
                         'venda_sem_rastro')
        self.assertFalse(TituloFinanceiro.objects.exists())

    def test_preserva_saldo_de_abertura_e_protege_cadastros(self):
        data = self.hoje.isoformat()
        conta = self.gravar('api_fin_contas', {'nome': 'Conta de teste', 'tipo': 'caixa',
                                             'saldo_inicial': '9.99', 'inicio_em': data})
        self.assertEqual(conta.status_code, 201, conta.content)
        pk = conta.json()['id']
        self.assertEqual(self.gravar('api_fin_conta', {'saldo_inicial': '20.00'}, pk, verbo='patch').status_code, 400)
        self.assertEqual(self.gravar('api_fin_conta', {'ativa': False}, pk, verbo='patch').status_code, 200)
        self.assertEqual(ContaFinanceira.objects.get(pk=pk).saldo_inicial, Decimal('9.99'))
        self.assertEqual(self.gravar('api_fin_categorias', {'nome': 'Categoria teste', 'natureza': 'pagar'}).status_code, 201)
        self.assertEqual(self.gravar('api_fin_categorias', {'nome': 'CATEGORIA TESTE', 'natureza': 'pagar'}).status_code, 409)
        self.assertEqual(self.gravar('api_fin_categoria', {'natureza': 'pagar'}, self.receber.pk, verbo='patch').status_code, 400)

    def test_mfa_csrf_permissoes_privacidade_e_ambiente(self):
        pk = self.criar('pagar')
        sem_mfa, _ = self.autenticar(self.operador, mfa=False)
        self.assertEqual(sem_mfa.get(reverse('api_fin_pagar')).status_code, 403)
        self.assertEqual(self.cliente.post(reverse('api_fin_pagar'), {}, content_type='application/json').status_code, 403)
        leitura = User.objects.create_user('leitura-financeira-ficticia')
        conceder(leitura, 'consultar_financeiro')
        self.cliente, self.token = self.autenticar(leitura)
        self.assertEqual(self.consulta('api_fin_pagar')['count'], 1)
        self.assertEqual(self.cadastro('pagar').status_code, 403)
        self.assertEqual(self.transicao('pagar', pk).status_code, 403)
        self.assertEqual(self.transicao('pagar', pk, tipo='cancelar').status_code, 403)
        self.assertEqual(self.gravar('api_fin_pagar_titulo', {'chave': str(uuid4()), 'valor': '1.00'},
                                      pk, verbo='patch').status_code, 403)
        self.assertEqual(self.cliente.get(reverse('api_fin_indicadores')).status_code, 403)
        self.assertEqual(self.cliente.get(reverse('api_fin_exportar')).status_code, 403)
        self.assertEqual(self.cliente.get(reverse('api_fin_origens'), {'tipo': 'compra'}).status_code, 403)
        leitura.groups.add(Group.objects.create(name='cliente'))
        self.assertEqual(self.cliente.get(reverse('api_fin_pagar')).status_code, 403)
        with override_settings(DJANGO_ENV='production'):
            self.cliente, self.token = self.autenticar(self.operador)
            self.assertEqual(self.cliente.get(reverse('api_fin_pagar')).status_code, 403)
            self.assertFalse(self.cliente.get(reverse('api_permissoes')).json()['financeiro']['consultar'])

    def test_csv_neutraliza_formulas_e_acesso(self):
        self.criar('receber', descricao='=1+1')
        resposta = self.cliente.get(reverse('api_fin_exportar'), {'natureza': 'receber'})
        self.assertEqual(resposta.status_code, 200)
        linhas = list(csv.reader(StringIO(resposta.content.decode('utf-8-sig'))))
        self.assertEqual(linhas[1][0], 'Demonstrativo')
        self.assertEqual(linhas[1][2], "'=1+1")
        self.assertIn('no-store', resposta['Cache-Control'])
        with patch('painel.api_financeiro.LIMITE_CSV', 0):
            self.assertEqual(self.cliente.get(reverse('api_fin_exportar')).status_code, 400)


class FinanceiroConcorrenciaTestes(TransactionTestCase):
    def test_liquidacoes_concorrentes_gravam_um_movimento(self):
        usuario = User.objects.create_user('concorrencia-financeiro-ficticio')
        hoje = timezone.localdate()
        categoria = CategoriaFinanceira.objects.create(nome='Categoria demonstração', natureza='pagar')
        conta = ContaFinanceira.objects.create(nome='Conta demonstração', tipo='bancaria', inicio_em=hoje,
                                               saldo_inicial=Decimal('100.00'))
        titulo, _ = financeiro.cadastrar_titulo(
            natureza='pagar', usuario=usuario, chave=uuid4(), categoria_id=categoria.pk, descricao='Conta fictícia',
            competencia=hoje, vencimento=hoje, valor=Decimal('20.00'),
        )
        inicio = Barrier(2, timeout=10)

        def liquidar():
            try:
                inicio.wait()
                financeiro.encerrar_titulo(pk=titulo.pk, natureza='pagar', usuario=usuario, chave=uuid4(),
                                           tipo=financeiro.Evento.LIQUIDADO, motivo='Confirmação fictícia', conta_id=conta.pk)
                return 'ok'
            except financeiro.FinanceiroInvalido as erro:
                return erro.codigo
            except OperationalError as erro:
                if 'locked' not in str(erro).lower():
                    raise
                return 'bloqueado'
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=2) as executor:
            resultados = list(executor.map(lambda _: liquidar(), range(2)))
        self.assertEqual(resultados.count('ok'), 1)
        self.assertTrue(any(resposta in ('titulo_encerrado', 'bloqueado') for resposta in resultados))
        self.assertEqual(LiquidacaoFinanceira.objects.filter(titulo=titulo).count(), 1)
        self.assertEqual(EventoFinanceiro.objects.filter(titulo=titulo, tipo='liquidado').count(), 1)
