from django.conf import settings
from django.core.management.base import CommandError


GRUPOS_DEV = (
    'administradores', 'diretoria', 'gerencia_geral', 'gerencia',
    'supervisao', 'atendente', 'caixa', 'cliente',
)


def exigir_ambiente_de_desenvolvimento():
    if settings.DJANGO_ENV != 'development' or not settings.DEBUG:
        raise CommandError('Este comando exige DJANGO_ENV=development e DEBUG=True.')
