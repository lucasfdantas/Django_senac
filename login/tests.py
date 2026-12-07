from secrets import token_urlsafe
from urllib.parse import urlsplit

from django.contrib.auth.models import User
from django.core import mail
from django.test import Client, TestCase

from .models import TwoFactorCode


class FluxoDeContaTests(TestCase):
    def setUp(self):
        self.client = Client(enforce_csrf_checks=True)
        self.senha = token_urlsafe(32)
        self.email = 'visitante@example.invalid'

    def postar(self, caminho, **dados):
        dados['csrfmiddlewaretoken'] = self.client.cookies['csrftoken'].value
        return self.client.post(caminho, dados)

    def iniciar_desafio(self):
        self.client.get('/login/')
        resposta = self.postar('/login/', email=self.email, senha=self.senha)
        self.assertRedirects(resposta, '/mfa/')
        return TwoFactorCode.objects.get(pk=self.client.session['desafio_mfa'])

    def test_cadastro_ativacao_login_mfa_e_logout(self):
        self.client.get('/cadastro/')
        resposta = self.postar('/cadastro/', usuario='Visitante', email=self.email,
                               senha=self.senha, confirmar_senha=self.senha)
        self.assertRedirects(resposta, '/login/')
        usuario = User.objects.get(email=self.email)
        self.assertFalse(usuario.is_active)
        self.assertTrue(usuario.groups.filter(name='cliente').exists())
        caminho = urlsplit(mail.outbox[-1].body.split()[-1]).path
        self.assertEqual(self.client.get(caminho).status_code, 200)
        usuario.refresh_from_db()
        self.assertFalse(usuario.is_active)
        self.assertEqual(self.client.post(caminho).status_code, 403)
        self.assertRedirects(self.postar(caminho), '/login/')
        desafio = self.iniciar_desafio()
        self.assertNotIn('_auth_user_id', self.client.session)
        self.assertRedirects(self.postar('/mfa/', code=desafio.code), '/')
        self.assertEqual(int(self.client.session['_auth_user_id']), usuario.pk)
        desafio.refresh_from_db()
        self.assertTrue(desafio.is_used)
        self.assertEqual(self.client.get('/logout/').status_code, 405)
        self.assertEqual(self.client.post('/logout/').status_code, 403)
        self.assertRedirects(self.postar('/logout/'), '/')
        self.assertNotIn('_auth_user_id', self.client.session)

    def test_mfa_recusa_conta_desativada_e_limita_tentativas(self):
        usuario = User.objects.create_user('visitante', self.email, self.senha)
        desafio = self.iniciar_desafio()
        usuario.is_active = False
        usuario.save(update_fields=['is_active'])
        for _ in range(5):
            resposta = self.postar('/mfa/', code=desafio.code)
        self.assertRedirects(resposta, '/login/')
        self.assertNotIn('_auth_user_id', self.client.session)
        self.assertFalse(TwoFactorCode.objects.filter(pk=desafio.pk, is_used=False).exists())

    def test_dados_ausentes_no_cadastro(self):
        self.client.get('/cadastro/')
        self.assertEqual(self.postar('/cadastro/').status_code, 200)
        self.assertFalse(User.objects.exists())
