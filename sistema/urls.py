from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.urls import include, path

from app import views as loja
from cadastro import views as cadastro
from login import views as login
from painel import views as painel


urlpatterns = [
    path('api/v1/', include('painel.api_urls')),
    path('admin/', admin.site.urls),
    path('', loja.home, name='home'),
    path('catalogo/', loja.catalogo, name='catalogo'),
    path('contato/', loja.contato, name='contato'),
    path('sobre/', loja.sobre, name='sobre'),
    path('carrinho/', loja.loja_carrinho, name='loja_carrinho'),
    path('carrinho/lista/', loja.lista_carrinho, name='lista_carrinho'),
    path('checkout/', loja.view_checkout, name='view_checkout'),
    path('carrinho/checkout/', loja.view_checkout),
    path('pedido/<int:pedido_id>/pagamento/', loja.pagamento_pedido, name='pagamento_pedido'),
    path('pedido/<int:pedido_id>/sucesso/', loja.sucesso_pedido, name='sucesso_pedido'),
    path('pedido/sucesso/<int:pedido_id>/', loja.sucesso_pedido),
    path('cadastro/', cadastro.cadastro, name='cadastro'),
    path('ativar-conta/<str:uidb64>/<str:token>/', cadastro.ativar_conta, name='ativar_conta'),
    path('login/', login.login_view, name='login'),
    path('mfa/', login.mfa_view, name='mfa'),
    path('logout/', login.logout_view, name='logout'),
    path('painel/', painel.painel_gerencial, name='painel'),
    path('painel/gerencial/', painel.painel_gerencial, name='painel_gerencial'),
    path('painel/principal/', painel.painel_gerencial, name='painel_principal'),
    path('admin-gestao/', painel.administrador, name='view_administrador'),
]

for caminho, grupo, rotulo in (
    ('diretoria', 'diretoria', 'Diretoria'),
    ('gerencia-geral', 'gerencia_geral', 'Gerência geral'),
    ('gerencia', 'gerencia', 'Gerência'),
    ('supervisao', 'supervisao', 'Supervisão'),
    ('atendente', 'atendente', 'Atendimento'),
    ('caixa', 'caixa', 'Caixa'),
):
    urlpatterns.append(path(
        f'{caminho}/', painel.perfil,
        {'grupo': grupo, 'rotulo': rotulo}, name=f'view_{grupo}',
    ))

if settings.DEBUG and settings.MEDIA_ROOT:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
