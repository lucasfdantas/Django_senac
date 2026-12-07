import logging
import os
import runpy
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from django.contrib.auth.models import User
from django.core.exceptions import ImproperlyConfigured
from django.core.management import call_command
from django.core.management.base import CommandError
from django.core.mail import send_mail
from django.test import SimpleTestCase, TestCase, override_settings
from django.utils.crypto import get_random_string

from sistema.management.usuarios_dev import GRUPOS_DEV
from sistema.logs import OcultarLinkAtivacao


class ConfiguracaoTestes(SimpleTestCase):
    def test_logs_de_acesso_ocultam_link_de_ativacao(self):
        registro = logging.LogRecord('django.server', logging.INFO, '', 0, '%s %d',
                                     ('GET /ativar-conta/id/codigo/ HTTP/1.1', 200), None)
        self.assertTrue(OcultarLinkAtivacao().filter(registro))
        self.assertEqual(registro.getMessage(), 'GET /ativar-conta/[oculto]/ HTTP/1.1 200')

    def carregar(self, **variaveis):
        with patch.dict(os.environ, variaveis, clear=True):
            return runpy.run_path(str(Path(__file__).with_name('settings.py')))

    def test_exige_chave(self):
        for variaveis in ({}, {'SECRET_KEY': ' '}):
            with self.subTest(variaveis=variaveis), self.assertRaises(ImproperlyConfigured):
                self.carregar(**variaveis)

    def test_padroes_locais(self):
        configuracao = self.carregar(SECRET_KEY=get_random_string(64))
        self.assertFalse(configuracao['DEBUG'])
        self.assertEqual(configuracao['ALLOWED_HOSTS'], ['localhost', '127.0.0.1', '[::1]'])

    def test_interpreta_variaveis(self):
        configuracao = self.carregar(
            SECRET_KEY=get_random_string(64),
            DEBUG=' True ',
            ALLOWED_HOSTS=' localhost, exemplo.invalid, ',
        )
        self.assertTrue(configuracao['DEBUG'])
        self.assertEqual(configuracao['ALLOWED_HOSTS'], ['localhost', 'exemplo.invalid'])
        self.assertTrue(configuracao['EMAIL_BACKEND'].endswith('filebased.EmailBackend'))
        self.assertFalse(self.carregar(SECRET_KEY=get_random_string(64), DEBUG='False')['DEBUG'])

    def test_email_local_fica_em_arquivo(self):
        configuracao = self.carregar(SECRET_KEY=get_random_string(64), DEBUG='True')
        with TemporaryDirectory(dir=configuracao['BASE_DIR']) as pasta:
            with override_settings(
                EMAIL_BACKEND=configuracao['EMAIL_BACKEND'], EMAIL_FILE_PATH=pasta
            ):
                self.assertEqual(
                    send_mail('Teste', 'Mensagem fictícia', 'origem@exemplo.invalid',
                              ['destino@exemplo.invalid']),
                    1,
                )
            self.assertEqual(len(list(Path(pasta).iterdir())), 1)


class BloqueioComandosTestes(SimpleTestCase):
    def test_exige_desenvolvimento_e_debug_antes_de_consultar_banco(self):
        for ambiente, debug in [('production', True), ('development', False), ('', True)]:
            with self.subTest(ambiente=ambiente, debug=debug):
                with override_settings(DJANGO_ENV=ambiente, DEBUG=debug):
                    for comando in ('criar_usuarios_dev', 'deletar_usuarios_dev'):
                        with self.assertRaisesMessage(CommandError, 'DJANGO_ENV=development'):
                            call_command(comando)


@override_settings(DJANGO_ENV='development', DEBUG=True)
class UsuariosDevTestes(TestCase):
    def test_cria_contas_com_grupos_e_sem_exibir_senhas(self):
        senhas = [get_random_string(30) for _ in GRUPOS_DEV]
        saida = StringIO()
        with patch('sistema.management.commands.criar_usuarios_dev.getpass', side_effect=senhas):
            call_command('criar_usuarios_dev', stdout=saida)
        for grupo, senha in zip(GRUPOS_DEV, senhas):
            usuario = User.objects.get(username=f'user_{grupo}')
            self.assertTrue(usuario.check_password(senha))
            self.assertTrue(usuario.groups.filter(name=grupo).exists())
            self.assertFalse(senha in saida.getvalue())
        with patch('sistema.management.commands.criar_usuarios_dev.getpass') as entrada:
            call_command('criar_usuarios_dev', stdout=StringIO())
            entrada.assert_not_called()

    def test_senha_invalida_nao_cria_conta(self):
        with patch('sistema.management.commands.criar_usuarios_dev.getpass', return_value=''):
            with self.assertRaisesMessage(CommandError, 'Senha recusada'):
                call_command('criar_usuarios_dev', stdout=StringIO())
        self.assertEqual(User.objects.count(), 0)

    def test_exclusao_exige_confirmacao_e_preserva_contas_fora_do_escopo(self):
        User.objects.create(username='user_cliente', email='cliente@dev.com')
        User.objects.create(username='user_caixa', email='outra@exemplo.invalid')
        User.objects.create(username='user_atendente', email='atendente@dev.com', is_staff=True)
        User.objects.create(username='conta_comum')
        call_command('deletar_usuarios_dev', stdout=StringIO())
        self.assertEqual(User.objects.count(), 4)
        with self.assertRaises(CommandError):
            call_command('deletar_usuarios_dev', username='conta_comum', confirmar=True)
        call_command('deletar_usuarios_dev', confirmar=True, stdout=StringIO())
        self.assertCountEqual(
            User.objects.values_list('username', flat=True),
            ['user_caixa', 'user_atendente', 'conta_comum'],
        )
