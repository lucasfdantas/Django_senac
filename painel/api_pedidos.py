import csv
from decimal import Decimal

from django.db.models import Count, Q, Sum
from django.http import HttpResponse
from rest_framework import serializers
from rest_framework.exceptions import NotFound
from rest_framework.generics import ListAPIView, RetrieveAPIView
from rest_framework.response import Response

from app.models import HistoricoPedido, ItemPedido, MovimentacaoEstoque, Pedido
from .api import Paginacao
from .api_estoque import APIEstoque, MovimentacaoSerializer, VER_HISTORICO

VER_PEDIDOS = 'app.view_pedido'
VER_EVENTOS = 'app.view_historicopedido'
EXPORTAR = 'app.exportar_pedidos'
LIMITE_CSV = 1000


class FiltroPedidos(serializers.Serializer):
    numero = serializers.IntegerField(required=False, min_value=1, max_value=2**63 - 1)
    status = serializers.ChoiceField(required=False, choices=Pedido.STATUS_CHOICES)
    metodo = serializers.ChoiceField(required=False, choices=[*Pedido.METODOS_PAGAMENTO, ('sem_metodo', 'Sem método')])
    inicio = serializers.DateField(required=False)
    fim = serializers.DateField(required=False)
    ordem = serializers.ChoiceField(
        required=False, default='-data', choices=['data', '-data', 'valor', '-valor'],
    )

    def validate(self, dados):
        if 'inicio' in dados and 'fim' in dados and dados['inicio'] > dados['fim']:
            raise serializers.ValidationError('A data inicial deve preceder a data final.')
        return dados


def pedidos_filtrados(request):
    filtro = FiltroPedidos(data=request.query_params)
    filtro.is_valid(raise_exception=True)
    dados = filtro.validated_data
    pedidos = Pedido.objects.all()
    for chave, campo in [('numero', 'pk'), ('status', 'status'), ('inicio', 'created_at__date__gte'),
                         ('fim', 'created_at__date__lte')]:
        if chave in dados:
            pedidos = pedidos.filter(**{campo: dados[chave]})
    metodo = dados.get('metodo')
    if metodo == 'sem_metodo':
        pedidos = pedidos.filter(Q(metodo_pagamento__isnull=True) | Q(metodo_pagamento=''))
    elif metodo:
        pedidos = pedidos.filter(metodo_pagamento=metodo)
    ordem = dados['ordem']
    campo = 'created_at' if ordem.endswith('data') else 'total'
    prefixo = '-' if ordem.startswith('-') else ''
    return pedidos.order_by(prefixo + campo, prefixo + 'pk')


class PedidoSerializer(serializers.ModelSerializer):
    quantidade_itens = serializers.IntegerField()
    pagamento_confirmado = serializers.SerializerMethodField()
    pdv_anterior_ao_caixa = serializers.SerializerMethodField()

    def get_pagamento_confirmado(self, pedido):
        return False  # A aplicação ainda não tem uma fonte de confirmação financeira.

    def get_pdv_anterior_ao_caixa(self, pedido):
        return pedido.status == Pedido.REGISTRADO_PDV and pedido.sessao_caixa_id is None

    class Meta:
        model = Pedido
        fields = ('id', 'created_at', 'quantidade_itens', 'total', 'status',
                  'metodo_pagamento', 'pagamento_confirmado', 'pdv_anterior_ao_caixa')


class PedidoDetalheSerializer(PedidoSerializer):
    cliente_id = serializers.IntegerField(source='comprador_id')

    class Meta(PedidoSerializer.Meta):
        fields = (*PedidoSerializer.Meta.fields, 'cliente_id')


class ItemSerializer(serializers.ModelSerializer):
    subtotal = serializers.DecimalField(max_digits=20, decimal_places=2, read_only=True)

    class Meta:
        model = ItemPedido
        fields = ('id', 'produto_id', 'nome', 'quantidade', 'preco', 'subtotal')


class EventoSerializer(serializers.ModelSerializer):
    class Meta:
        model = HistoricoPedido
        fields = ('id', 'anterior', 'novo', 'responsavel', 'motivo', 'criado_em')


class Pedidos(APIEstoque, ListAPIView):
    permissoes = (VER_PEDIDOS,)
    serializer_class = PedidoSerializer
    pagination_class = Paginacao

    def get_queryset(self):
        return pedidos_filtrados(self.request).annotate(quantidade_itens=Sum('itens__quantidade', default=0))


class PedidoDetalhe(APIEstoque, RetrieveAPIView):
    permissoes = (VER_PEDIDOS,)
    serializer_class = PedidoDetalheSerializer
    queryset = Pedido.objects.annotate(quantidade_itens=Sum('itens__quantidade', default=0))


class RegistrosPedido(APIEstoque, ListAPIView):
    permissoes = (VER_PEDIDOS,)
    pagination_class = Paginacao
    modelo = ItemPedido
    serializer_class = ItemSerializer

    def get_queryset(self):
        pk = self.kwargs['pk']
        if not Pedido.objects.filter(pk=pk).exists():
            raise NotFound('Pedido não encontrado.')
        return self.modelo.objects.filter(pedido_id=pk).order_by('pk')


class IndicadoresPedidos(APIEstoque):
    permissoes = (VER_PEDIDOS,)

    def get(self, request):
        pendentes = Q(status='pendente')
        cancelados = Q(status='cancelado')
        dados = pedidos_filtrados(request).aggregate(
            total_pedidos=Count('pk'),
            pendentes=Count('pk', filter=pendentes),
            cancelados=Count('pk', filter=cancelados),
            valor_pedidos=Sum('total', default=Decimal('0')),
            valor_pendente=Sum('total', filter=pendentes, default=Decimal('0')),
            valor_cancelado=Sum('total', filter=cancelados, default=Decimal('0')),
        )
        for campo in ('valor_pedidos', 'valor_pendente', 'valor_cancelado'):
            dados[campo] = format(dados[campo], '.2f')
        return Response({**dados, 'pagos_confirmados': None, 'valor_confirmado': None})


def celula_csv(valor):
    if isinstance(valor, str) and (
        valor.startswith(('\t', '\r', '\n')) or valor.lstrip().startswith(('=', '+', '-', '@', '＝', '＋', '－', '＠'))
    ):
        return "'" + valor
    return valor


class ExportarPedidos(APIEstoque):
    permissoes = (VER_PEDIDOS, EXPORTAR)

    def get(self, request):
        pedidos = list(pedidos_filtrados(request).annotate(
            quantidade_itens=Sum('itens__quantidade', default=0),
        )[:LIMITE_CSV + 1])
        if len(pedidos) > LIMITE_CSV:
            return Response({'detail': 'Aplique filtros para exportar até 1000 pedidos.'}, status=400)
        resposta = HttpResponse('\ufeff', content_type='text/csv; charset=utf-8')
        resposta['Content-Disposition'] = 'attachment; filename="pedidos.csv"'
        writer = csv.writer(resposta)
        writer.writerow(('Número', 'Data ISO', 'Itens', 'Valor do pedido', 'Método', 'Situação cadastral'))
        for pedido in pedidos:
            writer.writerow(map(celula_csv, (
                pedido.pk, pedido.created_at.isoformat(), pedido.quantidade_itens,
                pedido.total, pedido.get_metodo_pagamento_display() or '',
                'Pago no cadastro legado' if pedido.status == 'pago' else pedido.get_status_display(),
            )))
        return resposta
