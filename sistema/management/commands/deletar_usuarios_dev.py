from django.contrib.auth.models import User
from django.core.management.base import BaseCommand, CommandError
from django.db.models import Q

from sistema.management.usuarios_dev import GRUPOS_DEV, exigir_ambiente_de_desenvolvimento


class Command(BaseCommand):
    help = 'Exclui somente contas locais de teste reconhecidas pelo comando de criação.'

    def add_arguments(self, parser):
        selecao = parser.add_mutually_exclusive_group()
        selecao.add_argument('--dev', action='store_true', help='Seleciona todas as contas dev.')
        selecao.add_argument('--username', help='Seleciona uma única conta dev.')
        parser.add_argument('--confirmar', action='store_true', help='Confirma a exclusão.')

    def handle(self, *args, **options):
        exigir_ambiente_de_desenvolvimento()
        username = options['username']
        if username is not None and username not in {f'user_{nome}' for nome in GRUPOS_DEV}:
            raise CommandError('O usuário informado não pertence ao conjunto de contas dev.')

        identidades = Q()
        for nome in GRUPOS_DEV:
            identidades |= Q(username=f'user_{nome}', email=f'{nome}@dev.com')
        contas = User.objects.filter(identidades, is_staff=False, is_superuser=False)
        if username is not None:
            contas = contas.filter(username=username)

        if not options['confirmar']:
            self.stdout.write(f'{contas.count()} conta(s) dev selecionada(s). Use --confirmar para excluir.')
            return

        _, removidos = contas.delete()
        total = removidos.get(User._meta.label, 0)
        self.stdout.write(self.style.SUCCESS(f'{total} conta(s) dev excluída(s).'))
