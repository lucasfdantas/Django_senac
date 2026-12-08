import csv
from decimal import Decimal

from django.db import IntegrityError, OperationalError, transaction
from django.db.models import Q
from django.http import HttpResponse
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import serializers
from rest_framework.exceptions import APIException, PermissionDenied, ValidationError
from rest_framework.generics import ListCreateAPIView, RetrieveUpdateAPIView
from rest_framework.response import Response

from app import financeiro as servico, financeiro_relatorios as relatorios
from app.estoque import cliente_do_painel
from app.models import (
    CategoriaFinanceira, Compra, ContaFinanceira, EventoFinanceiro, Fornecedor,
    LiquidacaoFinanceira, NaturezaFinanceira, Pedido, TituloFinanceiro,
)
from .api import APIPrivada, Paginacao
from .api_compras import CamposExplicitos, CUSTOS, VER_COMPRA, VER_FORNECEDOR, validar_campos
from .api_pedidos import LIMITE_CSV, VER_PEDIDOS, celula_csv

VER = 'app.consultar_financeiro'
GERENCIAR = 'app.gerenciar_cadastros_financeiros'
CRIAR = 'app.cadastrar_titulo_financeiro'
EDITAR = 'app.editar_titulo_financeiro'
LIQUIDAR = 'app.liquidar_titulo_financeiro'
CANCELAR = 'app.cancelar_titulo_financeiro'
RELATORIOS = 'app.consultar_relatorios_financeiros'
EXPORTAR = 'app.exportar_financeiro'


def permissoes_financeiro(usuario):
    ver = servico.financeiro_demonstrativo() and not cliente_do_painel(usuario) and usuario.has_perm(VER)
    acoes = {'gerenciar': GERENCIAR, 'criar': CRIAR, 'editar': EDITAR, 'liquidar': LIQUIDAR,
             'cancelar': CANCELAR, 'relatorios': RELATORIOS, 'exportar': EXPORTAR}
    return {'consultar': ver, **{nome: ver and usuario.has_perm(codigo) for nome, codigo in acoes.items()}}


class APIFinanceiro(APIPrivada):
    def check_permissions(self, request):
        super().check_permissions(request)
        if not servico.financeiro_demonstrativo() or cliente_do_painel(request.user) or not request.user.has_perm(VER):
            raise PermissionDenied()


class ConflitoFinanceiro(APIException):
    status_code = 409

    def __init__(self, codigo, detalhe):
        super().__init__({'codigo': codigo, 'detail': detalhe})


def executar(operacao, **dados):
    try:
        with transaction.atomic():
            return operacao(**dados)
    except servico.FinanceiroInvalido as erro:
        raise ConflitoFinanceiro(erro.codigo, str(erro)) from erro
    except IntegrityError as erro:
        raise ConflitoFinanceiro('registro_concorrente', 'Já existe um registro para esta operação ou origem.') from erro
    except OperationalError as erro:
        if 'locked' not in str(erro).lower():
            raise
        raise ConflitoFinanceiro('financeiro_ocupado', 'Financeiro ocupado. Reenvie a mesma operação.') from erro


def validar(classe, dados):
    formulario = classe(data=dados)
    formulario.is_valid(raise_exception=True)
    return formulario.validated_data


def paginar(request, registros, serializar):
    paginacao = Paginacao()
    itens = paginacao.paginate_queryset(registros, request)
    return paginacao.get_paginated_response(serializar(itens))


def identificador(**opcoes):
    return serializers.IntegerField(min_value=1, max_value=2**63 - 1, **opcoes)


def valor_positivo(**opcoes):
    return serializers.DecimalField(max_digits=15, decimal_places=2, min_value=Decimal('0.01'), **opcoes)


class CategoriaSerializer(serializers.ModelSerializer):
    class Meta:
        model = CategoriaFinanceira
        fields = ('id', 'nome', 'natureza', 'ativa')
        extra_kwargs = {'nome': {'trim_whitespace': True}}


class ContaSerializer(serializers.ModelSerializer):
    class Meta:
        model = ContaFinanceira
        fields = ('id', 'nome', 'tipo', 'ativa', 'saldo_inicial', 'inicio_em')

    def validate_saldo_inicial(self, valor):
        if valor < 0:
            raise ValidationError('Use um saldo inicial maior ou igual a zero.')
        return valor

    def validate_inicio_em(self, valor):
        if valor > timezone.localdate():
            raise ValidationError('A data inicial deve ser igual ou anterior a hoje.')
        return valor


class FiltroCadastro(serializers.Serializer):
    q = serializers.CharField(max_length=100, required=False, allow_blank=True)
    ativa = serializers.ChoiceField(choices=['0', '1'], required=False)
    natureza = serializers.ChoiceField(choices=NaturezaFinanceira.choices, required=False)


class Cadastros(APIFinanceiro, ListCreateAPIView):
    permissoes_escrita = (GERENCIAR,)
    pagination_class = Paginacao
    modelo = CategoriaFinanceira
    serializer_class = CategoriaSerializer

    def get_queryset(self):
        filtros = validar(FiltroCadastro, self.request.query_params)
        registros = self.modelo.objects.filter(nome__icontains=filtros.get('q', ''))
        if 'ativa' in filtros:
            registros = registros.filter(ativa=filtros['ativa'] == '1')
        if self.modelo is CategoriaFinanceira and 'natureza' in filtros:
            registros = registros.filter(natureza=filtros['natureza'])
        return registros

    def perform_create(self, serializer):
        validar_campos(serializer, self.request.data)
        executar(serializer.save)


class CadastroIndividual(APIFinanceiro, RetrieveUpdateAPIView):
    http_method_names = ['get', 'patch', 'head', 'options']
    permissoes_escrita = (GERENCIAR,)
    serializer_class = CategoriaSerializer
    queryset = CategoriaFinanceira.objects.all()

    def perform_update(self, serializer):
        alterar = serializer.validated_data
        validar_campos(serializer, self.request.data)
        if set(alterar) - {'nome', 'ativa'}:
            raise ValidationError('A edição permite alterar somente nome e situação do cadastro.')
        # Grava só os campos autorizados, sem reverter uma desativação simultânea.
        executar(self.atualizar, consulta=self.get_queryset().filter(pk=serializer.instance.pk), campos=alterar)
        serializer.instance.refresh_from_db()

    @staticmethod
    def atualizar(consulta, campos):
        consulta.update(**campos)


class FiltroPeriodo(serializers.Serializer):
    inicio = serializers.DateField(required=False)
    fim = serializers.DateField(required=False)
    categoria = identificador(required=False)
    origem = serializers.ChoiceField(choices=servico.Origem.choices, required=False)
    natureza = serializers.ChoiceField(choices=NaturezaFinanceira.choices, required=False)

    def validate(self, dados):
        if 'inicio' in dados and 'fim' in dados and dados['inicio'] > dados['fim']:
            raise ValidationError('A data inicial deve preceder a final.')
        return dados


class FiltroTitulos(FiltroPeriodo):
    q = serializers.CharField(max_length=200, required=False, allow_blank=True)
    situacao = serializers.ChoiceField(choices=[*servico.Situacao.values, 'vencido'], required=False)
    referencia = serializers.ChoiceField(choices=['vencimento', 'competencia', 'liquidacao'], default='vencimento')


def com_periodo(registros, filtros, campo):
    for nome, limite in [('inicio', 'gte'), ('fim', 'lte')]:
        if nome in filtros:
            registros = registros.filter(**{f'{campo}__{limite}': filtros[nome]})
    return registros


def com_classificacao(registros, filtros, prefixo=''):
    return registros.filter(**{prefixo + chave: filtros[chave] for chave in ('categoria', 'origem', 'natureza')
                               if chave in filtros})


def titulos():
    return TituloFinanceiro.objects.select_related('categoria', 'fornecedor', 'liquidacao__conta')


def titulos_filtrados(request, natureza=None):
    filtros = validar(FiltroTitulos, request.query_params)
    registros = titulos()
    if natureza:
        registros = registros.filter(natureza=natureza)
    registros = com_classificacao(registros, filtros)
    situacao = filtros.get('situacao')
    if situacao == 'vencido':
        registros = registros.filter(situacao=servico.Situacao.PENDENTE, vencimento__lt=timezone.localdate())
    elif situacao == servico.Situacao.PENDENTE:
        registros = registros.filter(situacao=situacao, vencimento__gte=timezone.localdate())
    elif situacao:
        registros = registros.filter(situacao=situacao)
    if filtros.get('q'):
        registros = registros.filter(Q(descricao__icontains=filtros['q']) | Q(fornecedor__nome__icontains=filtros['q']))
    campo = 'liquidacao__data' if filtros['referencia'] == 'liquidacao' else filtros['referencia']
    return com_periodo(registros, filtros, campo)


def titulo_json(titulo):
    liquidacao = getattr(titulo, 'liquidacao', None)
    return {
        'id': titulo.pk, 'demonstrativo': True, 'descricao': titulo.descricao, 'natureza': titulo.natureza,
        'origem': titulo.origem, 'situacao': titulo.situacao, 'categoria_id': titulo.categoria_id,
        'categoria': titulo.categoria.nome, 'valor': relatorios.moeda(titulo.valor),
        'competencia': titulo.competencia, 'vencimento': titulo.vencimento,
        'vencido': titulo.situacao == servico.Situacao.PENDENTE and titulo.vencimento < timezone.localdate(),
        'fornecedor_id': titulo.fornecedor_id, 'fornecedor': titulo.fornecedor.nome if titulo.fornecedor_id else None,
        'compra_id': titulo.compra_id, 'pedido_id': titulo.pedido_id, 'responsavel_id': titulo.responsavel_id,
        'liquidacao': {'data': liquidacao.data, 'conta_id': liquidacao.conta_id, 'conta': liquidacao.conta.nome,
                       'responsavel_id': liquidacao.responsavel_id} if liquidacao else None,
    }


class TituloCampos(CamposExplicitos):
    descricao = serializers.CharField(max_length=200)
    categoria_id = identificador()
    competencia = serializers.DateField()
    vencimento = serializers.DateField()
    valor = valor_positivo(required=False)
    chave = serializers.UUIDField()


class NovoTitulo(TituloCampos):
    compra_id = identificador(required=False)
    pedido_id = identificador(required=False)
    fornecedor_id = identificador(required=False)


class EditarTitulo(CamposExplicitos):
    descricao = serializers.CharField(max_length=200, required=False)
    categoria_id = identificador(required=False)
    competencia = serializers.DateField(required=False)
    vencimento = serializers.DateField(required=False)
    valor = valor_positivo(required=False)
    chave = serializers.UUIDField()


class RotaTitulo(APIFinanceiro):
    natureza = None

    def buscar(self, pk):
        return get_object_or_404(titulos(), pk=pk, natureza=self.natureza)


class Titulos(RotaTitulo):
    permissoes_escrita = (CRIAR,)

    def get(self, request):
        return paginar(request, titulos_filtrados(request, self.natureza), lambda itens: [titulo_json(t) for t in itens])

    def post(self, request):
        dados = validar(NovoTitulo, request.data)
        if ('compra_id' in dados and self.natureza != NaturezaFinanceira.PAGAR or
            'pedido_id' in dados and self.natureza != NaturezaFinanceira.RECEBER or
            'fornecedor_id' in dados and self.natureza != NaturezaFinanceira.PAGAR):
            raise ValidationError('A referência é incompatível com a natureza do título.')
        if 'compra_id' in dados or 'pedido_id' in dados:
            if 'valor' in dados:
                raise ValidationError({'valor': 'O servidor obtém o valor da origem.'})
        elif 'valor' not in dados:
            raise ValidationError({'valor': 'Informe um valor positivo.'})
        exigir_origens(request.user, dados)
        titulo, criado = executar(servico.cadastrar_titulo, natureza=self.natureza, usuario=request.user, **dados)
        return Response(titulo_json(self.buscar(titulo.pk)), status=201 if criado else 200)


def exigir_origens(usuario, dados):
    for campo, permissoes in (
        ('compra_id', (VER_COMPRA, CUSTOS)), ('pedido_id', (VER_PEDIDOS,)), ('fornecedor_id', (VER_FORNECEDOR,)),
    ):
        if campo in dados and not usuario.has_perms(permissoes):
            raise PermissionDenied()


class TituloIndividual(RotaTitulo):
    permissoes_escrita = (EDITAR,)

    def get(self, request, pk):
        return Response(titulo_json(self.buscar(pk)))

    def patch(self, request, pk):
        self.buscar(pk)
        dados = validar(EditarTitulo, request.data)
        chave = dados.pop('chave')
        if not dados:
            raise ValidationError('Informe os campos a editar.')
        executar(servico.editar_titulo, pk=pk, natureza=self.natureza, usuario=request.user, chave=chave, campos=dados)
        return Response(titulo_json(self.buscar(pk)))


class Transicao(CamposExplicitos):
    chave = serializers.UUIDField()
    motivo = serializers.CharField(max_length=300)


class DadosLiquidacao(Transicao):
    conta_id = identificador()


class EncerrarTitulo(RotaTitulo):
    tipo = None

    def post(self, request, pk):
        self.buscar(pk)
        dados = validar(DadosLiquidacao if self.tipo == servico.Evento.LIQUIDADO else Transicao, request.data)
        executar(servico.encerrar_titulo, pk=pk, natureza=self.natureza, usuario=request.user, tipo=self.tipo, **dados)
        return Response(titulo_json(self.buscar(pk)))


class DadosPDV(DadosLiquidacao):
    pedido_id = identificador()
    categoria_id = identificador()


class RegistrarPDV(APIFinanceiro):
    permissoes = (CRIAR, LIQUIDAR, VER_PEDIDOS)

    def post(self, request):
        dados = validar(DadosPDV, request.data)
        titulo, criado = executar(servico.registrar_pdv, usuario=request.user, **dados)
        return Response(titulo_json(titulos().get(pk=titulo.pk)), status=201 if criado else 200)


class FiltroOrigens(serializers.Serializer):
    tipo = serializers.ChoiceField(choices=['compra', 'pedido', 'pdv', 'fornecedor'])
    numero = identificador(required=False)


class Origens(APIFinanceiro):
    def get(self, request):
        filtros = validar(FiltroOrigens, request.query_params)
        tipo = filtros['tipo']
        exigir_origens(request.user, {('pedido' if tipo == 'pdv' else tipo) + '_id': True})
        if tipo == 'compra':
            registros = Compra.objects.filter(situacao=Compra.Situacao.RECEBIDA, titulofinanceiro__isnull=True)
        elif tipo == 'fornecedor':
            registros = Fornecedor.objects.filter(ativo=True)
        else:
            registros = Pedido.objects.filter(titulofinanceiro__isnull=True)
            if tipo == 'pdv':
                registros = registros.filter(status=Pedido.REGISTRADO_PDV, sessao_caixa__isnull=False)
            else:
                registros = registros.filter(status__in=['pendente', 'pago'], sessao_caixa__isnull=True)
        if 'numero' in filtros:
            registros = registros.filter(pk=filtros['numero'])
        campos = {'fornecedor': ('id', 'nome'), 'compra': ('id', 'total'), 'pedido': ('id', 'total'),
                  'pdv': ('id', 'total', 'metodo_pagamento')}[tipo]
        return paginar(request, registros.order_by('-pk').values(*campos), lambda itens: [
            {**item, **({'total': relatorios.moeda(item['total'])} if 'total' in item else {})} for item in itens
        ])


class FiltroHistorico(FiltroPeriodo):
    tipo = serializers.ChoiceField(choices=servico.Evento.choices, required=False)
    titulo = identificador(required=False)


class Historico(APIFinanceiro):
    def get(self, request):
        filtros = validar(FiltroHistorico, request.query_params)
        eventos = EventoFinanceiro.objects.select_related('titulo')
        eventos = com_periodo(com_classificacao(eventos, filtros, 'titulo__'), filtros, 'criado_em__date')
        for campo in ('tipo', 'titulo'):
            if campo in filtros:
                eventos = eventos.filter(**{campo: filtros[campo]})
        return paginar(request, eventos, lambda itens: [{
            'id': evento.pk, 'titulo_id': evento.titulo_id, 'natureza': evento.titulo.natureza,
            'tipo': evento.tipo, 'motivo': evento.motivo, 'responsavel_id': evento.responsavel_id,
            'criado_em': evento.criado_em, 'alteracoes': evento.alteracoes,
        } for evento in itens])


class FiltroFluxo(FiltroPeriodo):
    conta = identificador(required=False)


def liquidacoes_filtradas(request):
    filtros = validar(FiltroFluxo, request.query_params)
    if 'inicio' not in filtros and 'fim' not in filtros:
        filtros['inicio'] = timezone.localdate().replace(day=1)
        filtros['fim'] = timezone.localdate()
    registros = LiquidacaoFinanceira.objects.select_related('titulo__categoria', 'conta')
    registros = com_periodo(com_classificacao(registros, filtros, 'titulo__'), filtros, 'data')
    if 'conta' in filtros:
        registros = registros.filter(conta_id=filtros['conta'])
    return registros


class Indicadores(APIFinanceiro):
    permissoes = (RELATORIOS,)

    def get(self, request):
        return Response(relatorios.indicadores(liquidacoes_filtradas(request)))


class Saldos(APIFinanceiro):
    permissoes = (RELATORIOS,)

    def get(self, request):
        return paginar(request, ContaFinanceira.objects.all(), relatorios.saldos_contas)


class Fluxo(APIFinanceiro):
    permissoes = (RELATORIOS,)

    def get(self, request):
        return paginar(request, liquidacoes_filtradas(request), lambda itens: [{
            'id': item.pk, 'titulo_id': item.titulo_id, 'natureza': item.titulo.natureza,
            'descricao': item.titulo.descricao, 'categoria': item.titulo.categoria.nome, 'origem': item.titulo.origem,
            'data': item.data, 'conta': item.conta.nome, 'valor': relatorios.moeda(item.titulo.valor),
            'demonstrativo': True,
        } for item in itens])


class Exportar(APIFinanceiro):
    permissoes = (RELATORIOS, EXPORTAR)

    def get(self, request):
        modo = request.query_params.get('modo', 'titulos')
        if modo not in ('titulos', 'fluxo'):
            raise ValidationError({'modo': 'Use titulos ou fluxo.'})
        fluxo = modo == 'fluxo'
        registros = liquidacoes_filtradas(request) if fluxo else titulos_filtrados(request)
        itens = list(registros[:LIMITE_CSV + 1])
        if len(itens) > LIMITE_CSV:
            raise ValidationError('Aplique filtros para exportar até 1000 registros.')
        resposta = HttpResponse('\ufeff', content_type='text/csv; charset=utf-8')
        resposta['Content-Disposition'] = f'attachment; filename="financeiro-{modo}.csv"'
        writer = csv.writer(resposta)
        writer.writerow(('Ambiente', 'Título', 'Descrição', 'Natureza', 'Origem', 'Categoria', 'Valor',
                         'Competência', 'Vencimento', 'Situação', 'Liquidação', 'Conta financeira'))
        for registro in itens:
            titulo = registro.titulo if fluxo else registro
            liquidacao = registro if fluxo else getattr(titulo, 'liquidacao', None)
            writer.writerow(map(celula_csv, (
                'Demonstrativo', titulo.pk, titulo.descricao, titulo.get_natureza_display(),
                titulo.get_origem_display(), titulo.categoria.nome, relatorios.moeda(titulo.valor),
                titulo.competencia, titulo.vencimento, titulo.get_situacao_display(),
                liquidacao.data if liquidacao else '', liquidacao.conta.nome if liquidacao else '',
            )))
        return resposta
