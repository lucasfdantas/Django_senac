from django.urls import include, path
from app.estoque import Tipo
from app.models import HistoricoPedido, MovimentacaoEstoque
from . import api, api_caixa, api_compras, api_estoque, api_pdv, api_pedidos

urlpatterns = [
    path('financeiro/', include('painel.api_financeiro_urls')),
    path('pdv/produtos/', api_pdv.ProdutosPDV.as_view(), name='api_pdv_produtos'),
    path('pdv/categorias/', api_pdv.CategoriasPDV.as_view(), name='api_pdv_categorias'),
    path('pdv/vendas/', api_pdv.VendasPDV.as_view(), name='api_pdv_vendas'),
    path('pdv/caixa/', api_pdv.CaixaPDV.as_view(), name='api_pdv_caixa'),
    path('caixa/caixas/', api_caixa.Caixas.as_view(), name='api_caixas'),
    path('caixa/caixas/<int:pk>/', api_caixa.CaixaIndividual.as_view(), name='api_caixa'),
    path('caixa/sessoes/', api_caixa.Sessoes.as_view(), name='api_sessoes_caixa'),
    path('caixa/sessoes/atual/', api_caixa.SessaoAtual.as_view(), name='api_sessao_caixa_atual'),
    path('caixa/sessoes/abrir/', api_caixa.AbrirCaixa.as_view(), name='api_abrir_caixa'),
    path('caixa/sessoes/<int:pk>/', api_caixa.SessaoIndividual.as_view(), name='api_sessao_caixa'),
    path('caixa/sessoes/<int:pk>/resumo/', api_caixa.ResumoSessao.as_view(), name='api_resumo_caixa'),
    path('caixa/sessoes/<int:pk>/movimentos/', api_caixa.Movimentos.as_view(), name='api_movimentos_caixa'),
    path('caixa/sessoes/<int:pk>/relatorio/', api_caixa.RelatorioFechamento.as_view(), name='api_relatorio_caixa'),
    path('caixa/sessoes/<int:pk>/fechar/', api_caixa.FecharCaixa.as_view(), name='api_fechar_caixa'),
    *[
        path(f'caixa/sessoes/<int:pk>/{tipo}/', api_caixa.RegistrarMovimento.as_view(tipo=tipo, permissoes=(permissao,)),
             name=f'api_{tipo}_caixa')
        for tipo, permissao in (('sangria', api_caixa.SANGRIA), ('suprimento', api_caixa.SUPRIMENTO))
    ],
    path('fornecedores/', api_compras.Fornecedores.as_view(), name='api_fornecedores'),
    path('fornecedores/<int:pk>/', api_compras.FornecedorIndividual.as_view(), name='api_fornecedor'),
    path('compras/', api_compras.Compras.as_view(), name='api_compras'),
    path('compras/indicadores/', api_compras.IndicadoresCompras.as_view(), name='api_compras_indicadores'),
    path('compras/opcoes/fornecedores/', api_compras.OpcoesCompra.as_view(fornecedor=True),
         name='api_compras_opcoes_fornecedores'),
    path('compras/opcoes/produtos/', api_compras.OpcoesCompra.as_view(), name='api_compras_opcoes_produtos'),
    path('compras/<int:pk>/', api_compras.CompraIndividual.as_view(), name='api_compra'),
    path('compras/<int:pk>/historico/', api_compras.Historico.as_view(), name='api_compra_historico'),
    *[
        path('compras/<int:pk>/' + operacao + '/', api_compras.TransicaoCompra.as_view(operacao=operacao),
             name='api_compra_' + operacao)
        for operacao in ('confirmar', 'receber', 'cancelar')
    ],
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
