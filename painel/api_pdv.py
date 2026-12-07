from decimal import Decimal

from django.db import IntegrityError, OperationalError
from django.db.models import Q
from rest_framework import serializers
from rest_framework.exceptions import PermissionDenied
from rest_framework.generics import ListAPIView
from rest_framework.response import Response

from app.carrinho import CarrinhoInvalido, gravar_pedido
from app.estoque import cliente_do_painel
from app.models import Categoria, HistoricoPedido, Pedido, Produto
from .api import APIPrivada, Paginacao

OPERAR_PDV = 'app.operar_pdv'
LIMITE_ITENS = 100


class APIPDV(APIPrivada):
    permissoes = (OPERAR_PDV,)

    def check_permissions(self, request):
        super().check_permissions(request)
        if cliente_do_painel(request.user):
            raise PermissionDenied()


class ConsultaPDV(Paginacao):
    page_size = 9


class ProdutoPDVSerializer(serializers.ModelSerializer):
    class Meta:
        model = Produto
        fields = ('id', 'nome', 'sku', 'preco_venda', 'estoque', 'imagem')


class CategoriaPDVSerializer(serializers.ModelSerializer):
    class Meta:
        model = Categoria
        fields = ('id', 'nome')


class FiltroPDV(serializers.Serializer):
    q = serializers.CharField(required=False, allow_blank=True, max_length=200)
    categoria = serializers.IntegerField(required=False, min_value=1, max_value=2**63 - 1)


class ProdutosPDV(APIPDV, ListAPIView):
    pagination_class = ConsultaPDV
    serializer_class = ProdutoPDVSerializer

    def get_queryset(self):
        filtro = FiltroPDV(data=self.request.query_params)
        filtro.is_valid(raise_exception=True)
        busca = filtro.validated_data.get('q', '')
        categoria = filtro.validated_data.get('categoria')
        produtos = Produto.objects.filter(ativo=True, estoque__gt=0)
        if categoria is not None:
            produtos = produtos.filter(categoria_id=categoria)
        if busca:
            consulta = Q(nome__icontains=busca) | Q(sku__icontains=busca)
            if busca.isascii() and busca.isdecimal() and len(busca) <= 19 and int(busca) < 2**63:
                consulta |= Q(pk=int(busca))
            produtos = produtos.filter(consulta)
        return produtos


class CategoriasPDV(APIPDV, ListAPIView):
    pagination_class = ConsultaPDV
    serializer_class = CategoriaPDVSerializer
    queryset = Categoria.objects.filter(pk__in=Produto.objects.filter(
        ativo=True, estoque__gt=0,
    ).values('categoria_id'))


class ItemPDVSerializer(serializers.Serializer):
    produto = serializers.IntegerField(min_value=1, max_value=2**63 - 1)
    quantidade = serializers.IntegerField(min_value=1, max_value=2**31 - 1)


class VendaPDVSerializer(serializers.Serializer):
    chave = serializers.UUIDField()
    metodo = serializers.ChoiceField(choices=Pedido.METODOS_PDV)
    total_exibido = serializers.DecimalField(max_digits=10, decimal_places=2, min_value=Decimal('0.01'))
    itens = ItemPDVSerializer(many=True, allow_empty=False, max_length=LIMITE_ITENS)

    def validate_itens(self, itens):
        quantidades = {item['produto']: item['quantidade'] for item in itens}
        if len(quantidades) != len(itens):
            raise serializers.ValidationError('Informe cada produto uma única vez.')
        return quantidades


def comprovante(pedido, *, criado):
    return Response({
        'id': pedido.pk, 'total': format(pedido.total, '.2f'), 'metodo': pedido.metodo_pagamento,
    }, status=201 if criado else 200)


class VendasPDV(APIPDV):
    def post(self, request):
        entrada = VendaPDVSerializer(data=request.data)
        entrada.is_valid(raise_exception=True)
        dados = entrada.validated_data
        try:
            pedido = gravar_pedido(
                request.user, dados['itens'], dados['chave'],
                metodo_pdv=dados['metodo'], total_exibido=dados['total_exibido'],
            )
        except CarrinhoInvalido as erro:
            return Response({'codigo': 'revisar_venda', 'detail': str(erro)}, status=409)
        except IntegrityError:
            evento = HistoricoPedido.objects.select_related('pedido').filter(
                chave=dados['chave'], novo=Pedido.REGISTRADO_PDV, responsavel=request.user,
            ).first()
            if evento:
                pedido = evento.pedido
                itens = dict(pedido.itens.values_list('produto_id', 'quantidade'))
                if (itens, pedido.total, pedido.metodo_pagamento) == (
                    dados['itens'], dados['total_exibido'], dados['metodo'],
                ):
                    return comprovante(pedido, criado=False)
            if not Pedido.objects.filter(checkout_token=dados['chave']).exists():
                raise
            return Response({'codigo': 'chave_em_uso', 'detail': 'Identificador de venda já utilizado.'}, status=409)
        except OperationalError as erro:
            if 'locked' not in str(erro).lower():
                raise
            return Response({
                'codigo': 'estoque_ocupado', 'detail': 'Estoque ocupado. Tente finalizar novamente.',
            }, status=409)
        return comprovante(pedido, criado=True)
