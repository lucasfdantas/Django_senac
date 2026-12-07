def mfa_confirmado(request):
    return (
        request.user.is_authenticated
        and request.session.get('usuario_mfa_confirmado') == request.user.pk
    )
