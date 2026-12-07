from django.urls import path

from app.estoque import Tipo
from app.models import HistoricoPedido, MovimentacaoEstoque
from . import api, api_estoque, api_pedidos

urlpatterns = [
    path('me/', api.Identidade.as_view(), name='api_identidade'),
    path('me/csrf/', api.TokenCSRF.as_view(), name='api_csrf'),
    path('me/permissoes/', api.Permissoes.as_view(), name='api_permissoes'),
    path('gerencial/indicadores/', api.Indicadores.as_view(), name='api_indicadores'),
    path('produtos/', api.Produtos.as_view(), name='api_produtos'),
    path('produtos/<int:pk>/', api.ProdutoDetalhe.as_view(), name='api_produto'),
    path('categorias/', api.Categorias.as_view(), name='api_categorias'),
    path('categorias/<int:pk>/', api.CategoriaDetalhe.as_view(), name='api_categoria'),
    path('estoque/', api_estoque.Saldos.as_view(), name='api_estoque'),
    path('estoque/baixo/', api_estoque.Saldos.as_view(somente_baixo=True), name='api_estoque_baixo'),
    path('estoque/movimentacoes/', api_estoque.Historico.as_view(), name='api_movimentacoes'),
    path('estoque/entradas/', api_estoque.RegistrarMovimentacao.as_view(tipo=Tipo.ENTRADA), name='api_estoque_entrada'),
    path('estoque/saidas/', api_estoque.RegistrarMovimentacao.as_view(tipo=Tipo.SAIDA), name='api_estoque_saida'),
    path('estoque/ajustes/', api_estoque.RegistrarMovimentacao.as_view(tipo=Tipo.AJUSTE), name='api_estoque_ajuste'),
    path('pedidos/', api_pedidos.Pedidos.as_view(), name='api_pedidos'),
    path('pedidos/indicadores/', api_pedidos.IndicadoresPedidos.as_view(), name='api_pedidos_indicadores'),
    path('pedidos/exportar/', api_pedidos.ExportarPedidos.as_view(), name='api_pedidos_exportar'),
    path('pedidos/<int:pk>/', api_pedidos.PedidoDetalhe.as_view(), name='api_pedido'),
    path('pedidos/<int:pk>/itens/', api_pedidos.RegistrosPedido.as_view(), name='api_pedido_itens'),
    path('pedidos/<int:pk>/historico/', api_pedidos.RegistrosPedido.as_view(
        modelo=HistoricoPedido, serializer_class=api_pedidos.EventoSerializer,
        permissoes=(api_pedidos.VER_PEDIDOS, api_pedidos.VER_EVENTOS),
    ), name='api_pedido_historico'),
    path('pedidos/<int:pk>/estoque/', api_pedidos.RegistrosPedido.as_view(
        modelo=MovimentacaoEstoque, serializer_class=api_estoque.MovimentacaoSerializer,
        permissoes=(api_pedidos.VER_PEDIDOS, api_estoque.VER_HISTORICO),
    ), name='api_pedido_estoque'),
    path('pedidos/<int:pk>/cancelar/', api_estoque.CancelarPedido.as_view(), name='api_cancelar_pedido'),
]
