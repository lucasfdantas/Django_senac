from django.urls import path

from app.models import ContaFinanceira, NaturezaFinanceira
from . import api_financeiro as api

urlpatterns = [
    path('categorias/', api.Cadastros.as_view(), name='api_fin_categorias'),
    path('categorias/<int:pk>/', api.CadastroIndividual.as_view(), name='api_fin_categoria'),
    path('contas/', api.Cadastros.as_view(modelo=ContaFinanceira, serializer_class=api.ContaSerializer), name='api_fin_contas'),
    path('contas/<int:pk>/', api.CadastroIndividual.as_view(
        queryset=ContaFinanceira.objects.all(), serializer_class=api.ContaSerializer,
    ), name='api_fin_conta'),
    path('origens/', api.Origens.as_view(), name='api_fin_origens'),
    path('pdv/registrar/', api.RegistrarPDV.as_view(), name='api_fin_registrar_pdv'),
    path('historico/', api.Historico.as_view(), name='api_fin_historico'),
    path('indicadores/', api.Indicadores.as_view(), name='api_fin_indicadores'),
    path('saldos/', api.Saldos.as_view(), name='api_fin_saldos'),
    path('fluxo/', api.Fluxo.as_view(), name='api_fin_fluxo'),
    path('exportar/', api.Exportar.as_view(), name='api_fin_exportar'),
]

for natureza in NaturezaFinanceira.values:
    urlpatterns += [
        path(f'{natureza}/', api.Titulos.as_view(natureza=natureza), name=f'api_fin_{natureza}'),
        path(f'{natureza}/<int:pk>/', api.TituloIndividual.as_view(natureza=natureza), name=f'api_fin_{natureza}_titulo'),
        path(f'{natureza}/<int:pk>/liquidar/', api.EncerrarTitulo.as_view(
            natureza=natureza, tipo=api.servico.Evento.LIQUIDADO, permissoes=(api.LIQUIDAR,),
        ), name=f'api_fin_{natureza}_liquidar'),
        path(f'{natureza}/<int:pk>/cancelar/', api.EncerrarTitulo.as_view(
            natureza=natureza, tipo=api.servico.Evento.CANCELADO, permissoes=(api.CANCELAR,),
        ), name=f'api_fin_{natureza}_cancelar'),
    ]
