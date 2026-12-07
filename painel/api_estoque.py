from django.db import IntegrityError, OperationalError
from django.db.models import F, Q
from rest_framework import serializers
from rest_framework.exceptions import NotFound, PermissionDenied, ValidationError
from rest_framework.generics import ListAPIView
from rest_framework.response import Response

from app.estoque import (
    LIMITE_SALDO, ConflitoMovimentacao, EstoqueInvalido, Tipo, cancelar_pedido, cliente_do_painel, movimentar,
)
from app.models import MovimentacaoEstoque, Pedido
from .api import APIPrivada, Paginacao, produtos_com_estoque

VER_SALDO = 'app.view_produto'
VER_HISTORICO = 'app.view_movimentacaoestoque'
REGISTRAR = 'app.add_movimentacaoestoque'
CANCELAR = 'app.cancelar_pedido_estoque'


class APIEstoque(APIPrivada):
    def check_permissions(self, request):
        super().check_permissions(request)
        if cliente_do_painel(request.user):
            raise PermissionDenied()


class FiltroProduto(serializers.Serializer):
    produto = serializers.IntegerField(required=False, min_value=1, max_value=2**63 - 1)
    q = serializers.CharField(required=False, allow_blank=True, max_length=200)


class FiltroHistorico(FiltroProduto):
    tipo = serializers.ChoiceField(choices=Tipo.choices, required=False)
    inicio = serializers.DateField(required=False)
    fim = serializers.DateField(required=False)

    def validate(self, dados):
        inicio, fim = dados.get('inicio'), dados.get('fim')
        if inicio and fim and inicio > fim:
            raise serializers.ValidationError('A data inicial deve vir antes da final.')
        return dados


def filtrar(queryset, dados, prefixo=''):
    if produto := dados.get('produto'):
        queryset = queryset.filter(**{prefixo + 'pk': produto})
    if busca := dados.get('q'):
        queryset = queryset.filter(
            Q(**{prefixo + 'nome__icontains': busca}) | Q(**{prefixo + 'sku__icontains': busca}),
        )
    return queryset


class SaldoSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    nome = serializers.CharField()
    sku = serializers.CharField()
    ativo = serializers.BooleanField()
    estoque = serializers.IntegerField()
    estoque_minimo = serializers.IntegerField()


class Saldos(APIEstoque, ListAPIView):
    permissoes = (VER_SALDO,)
    serializer_class = SaldoSerializer
    pagination_class = Paginacao
    somente_baixo = False

    def get_queryset(self):
        filtro = FiltroProduto(data=self.request.query_params)
        filtro.is_valid(raise_exception=True)
        saldos = produtos_com_estoque()
        if self.somente_baixo:
            saldos = saldos.filter(estoque__lte=F('estoque_minimo'))
        return filtrar(saldos, filtro.validated_data)


class MovimentacaoSerializer(serializers.ModelSerializer):
    produto_nome = serializers.CharField(source='produto.nome')
    tipo_nome = serializers.CharField(source='get_tipo_display')

    class Meta:
        model = MovimentacaoEstoque
        fields = ('id', 'produto', 'produto_nome', 'tipo', 'tipo_nome', 'quantidade',
                  'saldo_anterior', 'saldo_posterior', 'responsavel', 'motivo', 'pedido', 'criado_em')


class Historico(APIEstoque, ListAPIView):
    permissoes = (VER_HISTORICO,)
    serializer_class = MovimentacaoSerializer
    pagination_class = Paginacao

    def get_queryset(self):
        filtro = FiltroHistorico(data=self.request.query_params)
        filtro.is_valid(raise_exception=True)
        dados = filtro.validated_data
        historico = filtrar(MovimentacaoEstoque.objects.select_related('produto'), dados, 'produto__')
        for parametro, campo in [('tipo', 'tipo'), ('inicio', 'criado_em__date__gte'), ('fim', 'criado_em__date__lte')]:
            if parametro in dados:
                historico = historico.filter(**{campo: dados[parametro]})
        return historico


class OperacaoManual(serializers.Serializer):
    produto_id = serializers.IntegerField(min_value=1, max_value=2**63 - 1)
    quantidade = serializers.IntegerField(min_value=0, max_value=LIMITE_SALDO)
    motivo = serializers.CharField(max_length=300)
    chave = serializers.UUIDField()


def executar(operacao):
    try:
        return operacao(), None
    except ConflitoMovimentacao as erro:
        return None, Response({'detail': str(erro)}, status=409)
    except EstoqueInvalido as erro:
        raise ValidationError({'detail': str(erro)}) from erro
    except IntegrityError:
        return None, Response({'detail': 'Movimentação em conflito. Confira o identificador.'}, status=409)
    except OperationalError as erro:
        if 'locked' not in str(erro).lower():
            raise
        return None, Response({'detail': 'Estoque ocupado. Reenvie a mesma operação.'}, status=409)


class RegistrarMovimentacao(APIEstoque):
    permissoes = (VER_SALDO, REGISTRAR)
    tipo = None

    def post(self, request):
        dados = OperacaoManual(data=request.data)
        dados.is_valid(raise_exception=True)
        resultado, erro = executar(lambda: movimentar(
            **dados.validated_data, tipo=self.tipo, responsavel=request.user,
        ))
        if erro is not None:
            return erro
        registro, criado = resultado
        return Response(MovimentacaoSerializer(registro).data, status=201 if criado else 200)


class CancelarPedido(APIEstoque):
    permissoes = ('app.view_pedido', CANCELAR)

    def post(self, request, pk):
        dados = MotivoCancelamento(data=request.data)
        dados.is_valid(raise_exception=True)
        try:
            resultado, erro = executar(lambda: cancelar_pedido(pk, request.user, dados.validated_data['motivo']))
        except Pedido.DoesNotExist as falha:
            raise NotFound('Pedido não encontrado.') from falha
        if erro is not None:
            return erro
        pedido, alterado = resultado
        return Response({'id': pedido.pk, 'status': pedido.status, 'alterado': alterado})


class MotivoCancelamento(serializers.Serializer):
    motivo = serializers.CharField(max_length=300)
