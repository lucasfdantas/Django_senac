from django.contrib.auth.models import Group, User
from django.test import TestCase


class PerfisInternosTests(TestCase):
    def test_rota_legada_exige_grupo_e_so_superusuario_atribui_papeis(self):
        user = User.objects.create_user('operador')
        self.client.force_login(user)
        self.assertEqual(self.client.get('/diretoria/').status_code, 403)
        grupo = Group.objects.create(name='diretoria')
        user.groups.add(grupo)
        self.assertEqual(self.client.get('/diretoria/').status_code, 200)
        user.groups.add(Group.objects.create(name='administradores'))
        self.assertEqual(self.client.get('/admin-gestao/').status_code, 200)
        self.assertEqual(self.client.post('/admin-gestao/').status_code, 403)

    def test_superusuario_pode_atribuir_grupos_previstos(self):
        admin = User.objects.create_superuser(username='responsavel')
        user = User.objects.create(username='operador')
        grupo = Group.objects.create(name='caixa')
        self.client.force_login(admin)
        campo = f'grupo_usuario_{user.pk}'
        self.assertEqual(self.client.post('/admin-gestao/', {campo: 'invalido'}).status_code, 400)
        self.assertRedirects(self.client.post('/admin-gestao/', {campo: grupo.pk}), '/admin-gestao/')
        self.assertTrue(user.groups.filter(pk=grupo.pk).exists())
