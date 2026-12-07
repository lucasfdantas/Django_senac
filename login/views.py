from datetime import timedelta

from django.contrib import messages
from django.contrib.auth import authenticate, login, logout
from django.contrib.auth.models import User
from django.core.mail import send_mail
from django.shortcuts import redirect, render
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.debug import sensitive_post_parameters
from django.views.decorators.http import require_http_methods, require_POST

from .models import TwoFactorCode
from .sessao import mfa_confirmado


def destino_local(request, destino):
    if destino and url_has_allowed_host_and_scheme(
        destino, allowed_hosts={request.get_host()}, require_https=request.is_secure()
    ):
        return destino
    return 'home'


@sensitive_post_parameters('senha')
@require_http_methods(['GET', 'POST'])
def login_view(request):
    destino = request.GET.get('next') or request.POST.get('next')
    confirmar_painel = request.GET.get('confirmar_mfa') == '1'
    if request.user.is_authenticated and (not confirmar_painel or mfa_confirmado(request)):
        return redirect(destino_local(request, destino))

    if request.method == 'POST':
        email = request.POST.get('email', '').strip()
        senha = request.POST.get('senha', '')
        candidato = User.objects.filter(email__iexact=email).first()
        if candidato and not candidato.is_active and candidato.check_password(senha):
            messages.error(request, 'Ative sua conta pelo link enviado por e-mail.')
        else:
            usuario = authenticate(request, username=candidato.username, password=senha) if candidato else None
            if usuario is not None and (
                not request.user.is_authenticated or usuario.pk == request.user.pk
            ):
                TwoFactorCode.objects.filter(user=usuario, is_used=False).update(is_used=True)
                desafio = TwoFactorCode.objects.create(user=usuario)
                send_mail(
                    'Código de autenticação',
                    f'Seu código de acesso é: {desafio.code}',
                    None, [usuario.email],
                )
                request.session.cycle_key()
                request.session['desafio_mfa'] = desafio.pk
                request.session['tentativas_mfa'] = 0
                request.session['login_next_url'] = destino_local(request, destino)
                return redirect('mfa')
            messages.error(request, 'E-mail ou senha inválidos.')
    return render(request, 'login/login.html', {'next': destino})


@sensitive_post_parameters('code')
@require_http_methods(['GET', 'POST'])
def mfa_view(request):
    desafio_id = request.session.get('desafio_mfa')
    if not desafio_id:
        return redirect('login')
    if request.method == 'POST':
        desafio = TwoFactorCode.objects.select_related('user').filter(
            pk=desafio_id, user__is_active=True, is_used=False,
        ).first()
        codigo = request.POST.get('code', '').strip()
        if desafio and (
            not request.user.is_authenticated or request.user.pk == desafio.user_id
        ) and len(codigo) == 6 and TwoFactorCode.objects.filter(
            pk=desafio.pk, code=codigo, is_used=False, user__is_active=True,
            created_at__gte=timezone.now() - timedelta(minutes=5),
        ).update(is_used=True):
            request.session.pop('desafio_mfa')
            request.session.pop('tentativas_mfa', None)
            destino = request.session.pop('login_next_url', None)
            login(request, desafio.user)
            request.session.cycle_key()
            request.session['usuario_mfa_confirmado'] = desafio.user_id
            return redirect(destino_local(request, destino))
        request.session['tentativas_mfa'] = request.session.get('tentativas_mfa', 0) + 1
        messages.error(request, 'Código inválido ou expirado.')
        if request.session['tentativas_mfa'] >= 5:
            TwoFactorCode.objects.filter(pk=desafio_id).update(is_used=True)
            request.session.pop('desafio_mfa', None)
            return redirect('login')
    return render(request, 'login/mfa.html')


@require_POST
def logout_view(request):
    logout(request)
    return redirect('home')
