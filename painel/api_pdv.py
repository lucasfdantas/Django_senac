from decimal import Decimal

from django.db.models import Q
from rest_framework import serializers
from rest_framework.exceptions import PermissionDenied
from rest_framework.generics import ListAPIView
from rest_framework.response import Response

from app import caixa
from app.carrinho import CarrinhoInvalido
from app.estoque import cliente_do_painel
from app.models import Categoria, Pedido, Produto, SessaoCaixa
from .api import APIPrivada, Paginacao
from .api_caixa import executar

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
    sessao_id = serializers.IntegerField(min_value=1, max_value=2**63 - 1,
                                        required=False, allow_null=True, default=None)
    valor_recebido = serializers.DecimalField(max_digits=10, decimal_places=2, min_value=Decimal('0.01'),
                                              required=False, allow_null=True, default=None)
    total_exibido = serializers.DecimalField(max_digits=10, decimal_places=2, min_value=Decimal('0.01'))
    itens = ItemPDVSerializer(many=True, allow_empty=False, max_length=LIMITE_ITENS)

    def validate_itens(self, itens):
        quantidades = {item['produto']: item['quantidade'] for item in itens}
        if len(quantidades) != len(itens):
            raise serializers.ValidationError('Informe cada produto uma única vez.')
        return quantidades

    def validate(self, dados):
        if dados['metodo'] != 'dinheiro' and dados['valor_recebido'] is not None:
            raise serializers.ValidationError({'valor_recebido': 'Use apenas para recebimento em dinheiro.'})
        return dados


class PDVComCaixa(APIPDV):
    def check_permissions(self, request):
        super().check_permissions(request)
        if not caixa.caixa_demonstrativo():
            raise PermissionDenied()


class CaixaPDV(PDVComCaixa):
    def get(self, request):
        sessao = SessaoCaixa.objects.filter(operador=request.user, situacao=caixa.ABERTA).values(
            'id', 'nome_caixa',
        ).first()
        return Response({'sessao': sessao})


class VendasPDV(PDVComCaixa):
    def post(self, request):
        entrada = VendaPDVSerializer(data=request.data)
        entrada.is_valid(raise_exception=True)
        dados = entrada.validated_data
        try:
            pedido, criado = executar(caixa.registrar_venda, operador=request.user, **dados)
        except CarrinhoInvalido as erro:
            return Response({'codigo': 'revisar_venda', 'detail': str(erro)}, status=409)
        recebido = pedido.valor_recebido_pdv
        return Response({
            'id': pedido.pk, 'total': format(pedido.total, '.2f'), 'metodo': pedido.metodo_pagamento,
            'troco': format(recebido - pedido.total, '.2f') if recebido is not None else None,
        }, status=201 if criado else 200)
