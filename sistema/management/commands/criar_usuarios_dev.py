import warnings
from getpass import GetPassWarning, getpass

from django.contrib.auth.models import Group, User
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from sistema.management.usuarios_dev import GRUPOS_DEV, exigir_ambiente_de_desenvolvimento


class Command(BaseCommand):
    help = 'Cria contas locais de teste para os grupos de permissões.'

    def handle(self, *args, **options):
        exigir_ambiente_de_desenvolvimento()

        for nome in GRUPOS_DEV:
            username = f'user_{nome}'
            if User.objects.filter(username=username).exists():
                self.stdout.write(f'Conta {username} já existe.')
                continue

            usuario = User(
                username=username,
                email=f'{nome}@dev.com',
                first_name=nome.capitalize(),
            )
            try:
                with warnings.catch_warnings():
                    warnings.simplefilter('error', GetPassWarning)
                    senha = getpass(f'Defina a senha de {username}: ')
                validate_password(senha, usuario)
            except (GetPassWarning, EOFError, KeyboardInterrupt):
                raise CommandError('Use um terminal interativo com entrada de senha sem eco.') from None
            except ValidationError:
                raise CommandError(
                    'Senha recusada. Use uma senha longa, incomum e diferente dos dados da conta.'
                ) from None

            usuario.set_password(senha)
            with transaction.atomic():
                grupo, _ = Group.objects.get_or_create(name=nome)
                usuario.save(force_insert=True)
                usuario.groups.add(grupo)

            self.stdout.write(self.style.SUCCESS(f'Conta {username} criada no grupo {nome}.'))
