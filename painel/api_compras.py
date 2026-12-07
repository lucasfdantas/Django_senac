from decimal import Decimal

from django.core.exceptions import ValidationError as DjangoValidationError
from django.db.models import Count, Q
from django.utils import timezone
from rest_framework import serializers
from rest_framework.exceptions import NotFound, ValidationError
from rest_framework.generics import ListAPIView, ListCreateAPIView, RetrieveUpdateAPIView
from rest_framework.response import Response

from app.compras import Situacao, salvar_rascunho, transicionar_compra
from app.documentos import normalizar_documento
from app.estoque import LIMITE_SALDO, cliente_do_painel
from app.models import Compra, Fornecedor, HistoricoCompra, ItemCompra, Produto
from .api import CadastroAPI, Paginacao
from .api_estoque import APIEstoque, executar

VER_FORNECEDOR = 'app.view_fornecedor'
VER_COMPRA = 'app.view_compra'
CUSTOS = 'app.ver_custos_compra'


def validar_campos(serializer, dados):
    if isinstance(dados, dict) and set(dados) - {
        nome for nome, campo in serializer.fields.items() if not campo.read_only
    }:
        raise ValidationError({'detail': 'A operação contém campos não permitidos.'})


def permissoes_compras(usuario):
    habilitado = not cliente_do_painel(usuario)
    ver_fornecedor = habilitado and usuario.has_perm(VER_FORNECEDOR)
    ver_compra = habilitado and usuario.has_perm(VER_COMPRA)
    custos = ver_compra and usuario.has_perm(CUSTOS)
    return {
        'fornecedores': ver_fornecedor,
        'criar_fornecedor': ver_fornecedor and usuario.has_perm('app.add_fornecedor'),
        'editar_fornecedor': ver_fornecedor and usuario.has_perm('app.change_fornecedor'),
        'compras': ver_compra,
        'custos_compra': custos,
        'criar_compra': custos and usuario.has_perm('app.add_compra'),
        'editar_compra': custos and usuario.has_perm('app.change_compra'),
        **{
            operacao + '_compra': ver_compra and usuario.has_perm('app.' + operacao + '_compra')
            for operacao in ('confirmar', 'receber', 'cancelar')
        },
    }


class FornecedorResumo(serializers.ModelSerializer):
    class Meta:
        model = Fornecedor
        fields = ('id', 'nome', 'fantasia', 'ativo')


class FornecedorDetalhe(FornecedorResumo):
    documento = serializers.CharField(max_length=24, allow_blank=True, required=False)
    telefone = serializers.RegexField(r'^[+0-9() .-]*$', max_length=24, allow_blank=True, required=False)

    def to_internal_value(self, dados):
        validar_campos(self, dados)
        return super().to_internal_value(dados)

    def validate_documento(self, valor):
        try:
            documento = normalizar_documento(valor)
        except DjangoValidationError as erro:
            raise serializers.ValidationError(erro.messages) from erro
        candidatos = Fornecedor.objects.filter(documento=documento)
        if self.instance is not None:
            candidatos = candidatos.exclude(pk=self.instance.pk)
        if documento and candidatos.exists():
            raise serializers.ValidationError('Já existe fornecedor com esse documento.')
        return documento

    def validate_telefone(self, valor):
        if valor and not 8 <= sum(c.isdecimal() for c in valor) <= 15:
            raise serializers.ValidationError('Informe um telefone válido.')
        return valor

    class Meta(FornecedorResumo.Meta):
        fields = (*FornecedorResumo.Meta.fields, 'documento', 'email', 'telefone', 'endereco',
                  'observacoes', 'criado_em', 'atualizado_em')


class FiltroFornecedor(serializers.Serializer):
    q = serializers.CharField(required=False, allow_blank=True, max_length=160)
    ativo = serializers.ChoiceField(choices=['0', '1'], required=False)


class Fornecedores(APIEstoque, CadastroAPI, ListCreateAPIView):
    permissoes = (VER_FORNECEDOR,)
    permissoes_escrita = ('app.add_fornecedor',)
    pagination_class = Paginacao

    def get_serializer_class(self):
        return FornecedorDetalhe if self.request.method == 'POST' else FornecedorResumo

    def get_queryset(self):
        filtro = FiltroFornecedor(data=self.request.query_params)
        filtro.is_valid(raise_exception=True)
        dados = filtro.validated_data
        busca = dados.get('q', '')
        fornecedores = Fornecedor.objects.filter(Q(nome__icontains=busca) | Q(fantasia__icontains=busca))
        if 'ativo' in dados:
            fornecedores = fornecedores.filter(ativo=dados['ativo'] == '1')
        return fornecedores


class FornecedorIndividual(APIEstoque, CadastroAPI, RetrieveUpdateAPIView):
    http_method_names = ['get', 'patch', 'head', 'options']
    permissoes = (VER_FORNECEDOR,)
    permissoes_escrita = ('app.change_fornecedor',)
    queryset = Fornecedor.objects.all()
    serializer_class = FornecedorDetalhe


class CamposExplicitos(serializers.Serializer):
    def to_internal_value(self, dados):
        validar_campos(self, dados)
        return super().to_internal_value(dados)


class DadosItem(CamposExplicitos):
    produto_id = serializers.PrimaryKeyRelatedField(queryset=Produto.objects.all())
    quantidade = serializers.IntegerField(min_value=1, max_value=LIMITE_SALDO)
    custo_unitario = serializers.DecimalField(max_digits=10, decimal_places=2, min_value=Decimal('0.00'))

    def validate_produto_id(self, produto):
        return produto.pk

    def validate(self, dados):
        if set(dados) != set(self.fields):
            raise ValidationError('Informe produto, quantidade e custo unitário de cada item.')
        return dados


class DadosCompra(CamposExplicitos):
    fornecedor_id = serializers.PrimaryKeyRelatedField(queryset=Fornecedor.objects.all())
    data = serializers.DateField(default=timezone.localdate)
    referencia = serializers.CharField(required=False, allow_blank=True, max_length=100, default='')
    observacoes = serializers.CharField(required=False, allow_blank=True, max_length=500, default='')
    itens = DadosItem(many=True, allow_empty=False, max_length=100)

    def validate_fornecedor_id(self, fornecedor):
        return fornecedor.pk


class CustosOpcionais(serializers.ModelSerializer):
    campos_custo = ()

    def get_fields(self):
        campos = super().get_fields()
        if not self.context['request'].user.has_perm(CUSTOS):
            for campo in self.campos_custo:
                campos.pop(campo, None)
        return campos


class CompraResumo(CustosOpcionais):
    fornecedor_id = serializers.IntegerField()
    fornecedor_nome = serializers.CharField(source='fornecedor.nome')
    campos_custo = ('total',)

    class Meta:
        model = Compra
        fields = ('id', 'fornecedor_id', 'fornecedor_nome', 'data', 'situacao', 'total')


class ItemDetalhe(CustosOpcionais):
    produto_id = serializers.IntegerField()
    produto_nome = serializers.CharField(source='produto.nome')
    movimento_id = serializers.IntegerField(source='movimentacaoestoque.pk', allow_null=True)
    campos_custo = ('custo_unitario', 'subtotal')

    class Meta:
        model = ItemCompra
        fields = ('id', 'produto_id', 'produto_nome', 'quantidade', 'custo_unitario', 'subtotal', 'movimento_id')


class CompraDetalhe(CompraResumo):
    responsavel_id = serializers.IntegerField()
    itens = serializers.SerializerMethodField()

    def get_itens(self, compra):
        itens = compra.itens.filter(ativo=True).select_related('produto', 'movimentacaoestoque').order_by('pk')
        return ItemDetalhe(itens, many=True, context=self.context).data

    class Meta(CompraResumo.Meta):
        fields = (*CompraResumo.Meta.fields, 'responsavel_id', 'referencia', 'observacoes', 'itens')


class FiltroCompras(serializers.Serializer):
    fornecedor = serializers.IntegerField(required=False, min_value=1, max_value=2**63 - 1)
    situacao = serializers.ChoiceField(required=False, choices=Situacao.choices)
    inicio = serializers.DateField(required=False)
    fim = serializers.DateField(required=False)

    def validate(self, dados):
        if 'inicio' in dados and 'fim' in dados and dados['inicio'] > dados['fim']:
            raise ValidationError('O início deve ser anterior ao fim.')
        return dados


class OpcaoCompra(serializers.Serializer):
    id = serializers.IntegerField()
    nome = serializers.CharField()


class OpcoesCompra(APIEstoque, ListAPIView):
    permissoes = (VER_COMPRA, CUSTOS)
    serializer_class = OpcaoCompra
    pagination_class = Paginacao
    fornecedor = False

    def check_permissions(self, request):
        super().check_permissions(request)
        if not any(request.user.has_perm('app.' + acao + '_compra') for acao in ('add', 'change')):
            self.permission_denied(request)

    def get_queryset(self):
        busca = self.request.query_params.get('q', '').strip()[:100]
        if self.fornecedor:
            return Fornecedor.objects.filter(ativo=True).filter(
                Q(nome__icontains=busca) | Q(fantasia__icontains=busca),
            )
        return Produto.objects.filter(Q(nome__icontains=busca) | Q(sku__icontains=busca)).order_by('nome', 'pk')


def compras_filtradas(request):
    filtro = FiltroCompras(data=request.query_params)
    filtro.is_valid(raise_exception=True)
    qs = Compra.objects.select_related('fornecedor')
    for parametro, campo in [('fornecedor', 'fornecedor_id'), ('situacao', 'situacao'),
                             ('inicio', 'data__gte'), ('fim', 'data__lte')]:
        if parametro in filtro.validated_data:
            qs = qs.filter(**{campo: filtro.validated_data[parametro]})
    return qs


def responder_rascunho(view, request, pk=None):
    dados = DadosCompra(data=request.data, partial=pk is not None)
    dados.is_valid(raise_exception=True)
    try:
        compra, erro = executar(lambda: salvar_rascunho(request.user, dados.validated_data, pk))
    except Compra.DoesNotExist as falha:
        raise NotFound('Compra não encontrada.') from falha
    if erro is not None:
        return erro
    return Response(CompraDetalhe(compra, context=view.get_serializer_context()).data,
                    status=201 if pk is None else 200)


class Compras(APIEstoque, ListCreateAPIView):
    permissoes = (VER_COMPRA,)
    permissoes_escrita = ('app.add_compra', CUSTOS)
    serializer_class = CompraResumo
    pagination_class = Paginacao

    def get_queryset(self):
        return compras_filtradas(self.request)

    def post(self, request):
        return responder_rascunho(self, request)


class CompraIndividual(APIEstoque, RetrieveUpdateAPIView):
    http_method_names = ['get', 'patch', 'head', 'options']
    permissoes = (VER_COMPRA,)
    permissoes_escrita = ('app.change_compra', CUSTOS)
    queryset = Compra.objects.select_related('fornecedor')
    serializer_class = CompraDetalhe

    def patch(self, request, pk):
        return responder_rascunho(self, request, pk)


class Motivo(CamposExplicitos):
    motivo = serializers.CharField(max_length=300, allow_blank=False)


class TransicaoCompra(APIEstoque):
    permissoes = (VER_COMPRA,)
    operacao = None

    def check_permissions(self, request):
        self.permissoes_escrita = ('app.' + self.operacao + '_compra',)
        super().check_permissions(request)

    def post(self, request, pk):
        motivo = ''
        if self.operacao == 'cancelar':
            dados = Motivo(data=request.data)
            dados.is_valid(raise_exception=True)
            motivo = dados.validated_data['motivo']
        elif request.data:
            raise ValidationError('Esta operação não recebe campos adicionais.')
        try:
            resultado, erro = executar(lambda: transicionar_compra(pk, self.operacao, request.user, motivo))
        except Compra.DoesNotExist as falha:
            raise NotFound('Compra não encontrada.') from falha
        if erro is not None:
            return erro
        compra, alterada = resultado
        return Response({'id': compra.pk, 'situacao': compra.situacao, 'alterada': alterada})


class EventoCompra(serializers.ModelSerializer):
    responsavel_id = serializers.IntegerField()

    class Meta:
        model = HistoricoCompra
        fields = ('id', 'responsavel_id', 'anterior', 'nova', 'operacao', 'motivo', 'criado_em')


class Historico(APIEstoque, ListAPIView):
    permissoes = (VER_COMPRA,)
    serializer_class = EventoCompra
    pagination_class = Paginacao

    def get_queryset(self):
        pk = self.kwargs['pk']
        if not Compra.objects.filter(pk=pk).exists():
            raise NotFound('Compra não encontrada.')
        return HistoricoCompra.objects.filter(compra_id=pk)


class IndicadoresCompras(APIEstoque):
    permissoes = (VER_COMPRA,)

    def get(self, request):
        compras = compras_filtradas(request).order_by()
        tem_custos = request.user.has_perm(CUSTOS)
        por_situacao = dict(compras.values('situacao').annotate(quantidade=Count('pk')).values_list('situacao', 'quantidade'))
        totais = dict.fromkeys(Situacao.values, Decimal('0.00'))
        if tem_custos:
            for situacao, total in compras.values_list('situacao', 'total').iterator():
                totais[situacao] += total
        resposta = {'situacoes': [
            {'situacao': situacao, 'quantidade': por_situacao.get(situacao, 0),
             **({'total': format(totais[situacao], '.2f')} if tem_custos else {})}
            for situacao in Situacao.values
        ]}
        if request.user.has_perm(VER_FORNECEDOR):
            resposta['fornecedores_ativos'] = Fornecedor.objects.filter(ativo=True).count()
        return Response(resposta)
