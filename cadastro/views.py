import uuid

from django import forms
from django.contrib import messages
from django.contrib.auth.models import Group, User
from django.contrib.auth.password_validation import validate_password
from django.contrib.auth.tokens import default_token_generator
from django.core.mail import send_mail
from django.db import transaction
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils.encoding import force_bytes, force_str
from django.utils.http import urlsafe_base64_decode, urlsafe_base64_encode
from django.views.decorators.debug import sensitive_post_parameters
from django.views.decorators.http import require_http_methods


class CadastroForm(forms.Form):
    usuario = forms.CharField(max_length=150, label='Nome')
    email = forms.EmailField(max_length=254, label='E-mail')
    senha = forms.CharField(strip=False)
    confirmar_senha = forms.CharField(strip=False)

    def clean_email(self):
        email = self.cleaned_data['email'].lower()
        if User.objects.filter(email__iexact=email).exists():
            raise forms.ValidationError('Este e-mail já está cadastrado.')
        return email

    def clean(self):
        dados = super().clean()
        senha = dados.get('senha')
        if senha:
            if senha != dados.get('confirmar_senha'):
                self.add_error('confirmar_senha', 'As senhas não coincidem.')
            usuario = User(first_name=dados.get('usuario', ''), email=dados.get('email', ''))
            validate_password(senha, usuario)
        return dados


@sensitive_post_parameters('senha', 'confirmar_senha')
@require_http_methods(['GET', 'POST'])
def cadastro(request):
    if request.method == 'POST':
        form = CadastroForm(request.POST)
        if form.is_valid():
            dados = form.cleaned_data
            with transaction.atomic():
                user = User.objects.create_user(
                    username=uuid.uuid4().hex[:30], email=dados['email'],
                    password=dados['senha'], first_name=dados['usuario'], is_active=False,
                )
                grupo, _ = Group.objects.get_or_create(name='cliente')
                user.groups.add(grupo)
                caminho = reverse('ativar_conta', kwargs={
                    'uidb64': urlsafe_base64_encode(force_bytes(user.pk)),
                    'token': default_token_generator.make_token(user),
                })
                link = request.build_absolute_uri(caminho)
                send_mail('Confirme seu e-mail de cadastro',
                          f'Olá, {user.first_name}!\n\nConfirme sua conta em {link}',
                          None, [user.email])
            messages.success(request, 'Cadastro realizado. Verifique seu e-mail para ativar a conta.')
            return redirect('login')
        for erros in form.errors.values():
            for erro in erros:
                messages.error(request, erro)
    return render(request, 'cadastro/cadastro.html')


@require_http_methods(['GET', 'POST'])
def ativar_conta(request, uidb64, token):
    try:
        uid = force_str(urlsafe_base64_decode(uidb64))
        user = User.objects.get(pk=uid, is_active=False)
    except (TypeError, ValueError, OverflowError, User.DoesNotExist):
        user = None
    if user is None or not default_token_generator.check_token(user, token):
        messages.error(request, 'O link de ativação é inválido ou expirou.')
        return redirect('login')
    if request.method == 'POST':
        user.is_active = True
        user.save(update_fields=['is_active'])
        messages.success(request, 'Conta ativada. Você já pode entrar.')
        return redirect('login')
    return render(request, 'cadastro/ativar.html')
