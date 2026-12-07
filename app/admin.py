from django import forms
from django.contrib import admin
from django.core.files.uploadedfile import UploadedFile
from django.db.models import F
from login.sessao import mfa_confirmado

from .estoque import cliente_do_painel
from .imagens import preparar_imagem
from .models import Categoria, HistoricoPedido, ItemPedido, MovimentacaoEstoque, Pedido, Produto


@admin.register(Categoria)
class CategoriaAdmin(admin.ModelAdmin):
    search_fields = ['nome']
    list_display = ['nome']


class ProdutoForm(forms.ModelForm):
    imagem = forms.FileField(required=False, help_text='JPEG, PNG ou WebP estático de até 4 MiB.')

    class Meta:
        model = Produto
        exclude = ('estoque',)

    def clean_imagem(self):
        imagem = self.cleaned_data['imagem']
        if isinstance(imagem, UploadedFile):
            return preparar_imagem(imagem)
        return imagem


class FiltroEstoque(admin.SimpleListFilter):
    title = 'situação do estoque'
    parameter_name = 'situacao_estoque'

    def lookups(self, request, model_admin):
        return [('baixo', 'No mínimo ou abaixo'), ('regular', 'Acima do mínimo')]

    def queryset(self, request, queryset):
        if self.value() == 'baixo':
            return queryset.filter(estoque__lte=F('estoque_minimo'))
        if self.value() == 'regular':
            return queryset.filter(estoque__gt=F('estoque_minimo'))
        return queryset


@admin.register(Produto)
class ProdutoAdmin(admin.ModelAdmin):
    form = ProdutoForm
    list_display = ['sku', 'nome', 'categoria', 'preco_venda', 'estoque', 'estoque_baixo', 'ativo']
    list_filter = ['ativo', 'categoria', FiltroEstoque]
    list_select_related = ['categoria']
    search_fields = ['sku', 'nome', 'categoria__nome']
    readonly_fields = ['estoque', 'criado_em', 'atualizado_em']

    def save_model(self, request, obj, form, change):
        if change:
            # Salve apenas o cadastro para preservar baixas concorrentes.
            obj.save(update_fields=[*form.changed_data, 'atualizado_em'])
        else:
            super().save_model(request, obj, form, change)

    @admin.display(description='Estoque baixo?', boolean=True)
    def estoque_baixo(self, obj):
        return obj.estoque <= obj.estoque_minimo


class SomenteConsulta:
    def has_add_permission(self, request, obj=None):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(MovimentacaoEstoque)
class MovimentacaoEstoqueAdmin(SomenteConsulta, admin.ModelAdmin):
    list_display = ['produto', 'tipo', 'quantidade', 'saldo_anterior', 'saldo_posterior', 'criado_em']
    list_filter = ['tipo', 'criado_em']
    search_fields = ['produto__sku', 'produto__nome']

    def has_view_permission(self, request, obj=None):
        usuario = request.user
        return (
            mfa_confirmado(request)
            and not cliente_do_painel(usuario)
            and super().has_view_permission(request, obj)
        )


class ItemInline(SomenteConsulta, admin.TabularInline):
    model = ItemPedido
    fields = ['produto', 'nome', 'preco', 'quantidade']
    extra = 0


@admin.register(HistoricoPedido)
class HistoricoPedidoAdmin(SomenteConsulta, admin.ModelAdmin):
    list_display = ['pedido_id', 'anterior', 'novo', 'criado_em']
    exclude = ['chave']

    def has_view_permission(self, request, obj=None):
        return (
            mfa_confirmado(request)
            and not cliente_do_painel(request.user)
            and request.user.has_perms(('app.view_pedido', 'app.view_historicopedido'))
        )


@admin.register(Pedido)
class PedidoAdmin(SomenteConsulta, admin.ModelAdmin):
    list_display = ['id', 'usuario', 'total', 'status', 'created_at']
    list_filter = ['status', 'created_at']
    search_fields = ['=id', 'usuario']
    exclude = ['checkout_token']
    inlines = [ItemInline]

    def has_view_permission(self, request, obj=None):
        return (
            mfa_confirmado(request)
            and not cliente_do_painel(request.user)
            and request.user.has_perm('app.view_pedido')
        )
