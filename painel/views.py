from django.contrib.auth.decorators import login_required, permission_required
from django.contrib.auth.models import Group, User
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.db.models import Count, F, Q
from django.http import HttpResponseBadRequest
from django.shortcuts import redirect, render
from django.urls import reverse
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_http_methods

from app.models import Pedido, Produto
from login.utils import verificar_grupo
from login.sessao import mfa_confirmado


PERMISSOES_GERENCIAIS = ('app.view_produto', 'app.view_pedido')


def indicadores_gerenciais():
    indicadores = Produto.objects.aggregate(
        total_produtos=Count('pk'),
        produtos_ativos=Count('pk', filter=Q(ativo=True)),
        produtos_inativos=Count('pk', filter=Q(ativo=False)),
        estoque_baixo=Count('pk', filter=Q(estoque__lte=F('estoque_minimo'))),
    )
    contagens = dict(Pedido.objects.values_list('status').annotate(quantidade=Count('pk')))
    indicadores['pedidos_por_status'] = [
        ('Pago no cadastro legado' if status == 'pago' else rotulo, contagens.get(status, 0))
        for status, rotulo in Pedido.STATUS_CHOICES
    ]
    return indicadores


@never_cache
@login_required
@permission_required(PERMISSOES_GERENCIAIS, raise_exception=True)
@require_GET
def painel_gerencial(request):
    if not mfa_confirmado(request):
        return redirect(reverse('login', query={
            'confirmar_mfa': '1', 'next': request.path,
        }))
    return render(request, 'painel/gerencial.html', indicadores_gerenciais())


@login_required
@require_GET
def perfil(request, grupo, rotulo):
    if not verificar_grupo(request.user, grupo):
        raise PermissionDenied
    return render(request, 'painel/perfil.html', {'rotulo': rotulo})


@login_required
@require_http_methods(['GET', 'POST'])
def administrador(request):
    if not verificar_grupo(request.user, 'administradores'):
        raise PermissionDenied
    if not request.user.is_superuser:
        if request.method == 'POST':
            raise PermissionDenied
        return render(request, 'painel/perfil.html', {'rotulo': 'Administração'})

    usuarios = User.objects.order_by('username')
    grupos = Group.objects.order_by('name')
    if request.method == 'POST':
        grupos_por_id = {str(grupo.pk): grupo for grupo in grupos}
        alteracoes = []
        for usuario in usuarios:
            grupo_id = request.POST.get(f'grupo_usuario_{usuario.pk}')
            if grupo_id:
                if grupo_id not in grupos_por_id:
                    return HttpResponseBadRequest('Grupo inválido.')
                alteracoes.append((usuario, grupos_por_id[grupo_id]))
        with transaction.atomic():
            for usuario, grupo in alteracoes:
                usuario.groups.set([grupo])
        return redirect('view_administrador')

    return render(request, 'painel/administrador.html', {'usuarios': usuarios, 'grupos': grupos})
