from decimal import Decimal

from django.conf import settings
from django.core.validators import MinValueValidator
from django.db import models
from django.db.models.functions import Lower, Trim

from .imagens import caminho_imagem


class Categoria(models.Model):
    nome = models.CharField(max_length=100, unique=True)
    descricao = models.TextField('descrição', blank=True)

    class Meta:
        ordering = ['nome', 'pk']
        constraints = [
            models.CheckConstraint(condition=~models.Q(nome='') & models.Q(nome=Trim('nome')),
                                   name='categoria_nome_valido'),
        ]

    def __str__(self):
        return self.nome


class Produto(models.Model):
    categoria = models.ForeignKey(Categoria, on_delete=models.PROTECT, related_name='produtos')
    nome = models.CharField(max_length=200)
    descricao = models.TextField('descrição', blank=True)
    sku = models.CharField('SKU', max_length=64, unique=True)
    preco_venda = models.DecimalField('preço de venda', max_digits=10, decimal_places=2,
                                      validators=[MinValueValidator(Decimal('0.01'))])
    preco_custo = models.DecimalField('preço de custo', max_digits=10, decimal_places=2,
                                      validators=[MinValueValidator(Decimal('0.00'))])
    imagem = models.ImageField(upload_to=caminho_imagem, blank=True)
    estoque = models.PositiveIntegerField(default=0)
    estoque_minimo = models.PositiveIntegerField('estoque mínimo', default=0)
    ativo = models.BooleanField(default=True)
    criado_em = models.DateTimeField(auto_now_add=True)
    atualizado_em = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['nome', 'pk']
        constraints = [
            models.UniqueConstraint(Lower('sku'), name='produto_sku_sem_caixa'),
            models.CheckConstraint(condition=~models.Q(sku='') & models.Q(sku=Trim('sku')),
                                   name='produto_sku_valido'),
            models.CheckConstraint(condition=~models.Q(nome='') & models.Q(nome=Trim('nome')),
                                   name='produto_nome_valido'),
            models.CheckConstraint(condition=models.Q(preco_venda__gt=0), name='produto_venda_positiva'),
            models.CheckConstraint(condition=models.Q(preco_custo__gte=0), name='produto_custo_valido'),
        ]

    def __str__(self):
        return self.nome


class Pedido(models.Model):
    STATUS_CHOICES = [
        ('pendente', 'Aguardando Pagamento'),
        ('pago', 'Pago'),
        ('cancelado', 'Cancelado'),
    ]

    METODOS_PAGAMENTO = [
        ('pix', 'PIX'),
        ('cartao', 'Cartão de Crédito'),
        ('boleto', 'Boleto Bancário'),
    ]

    usuario = models.CharField(max_length=150)
    comprador = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL,
                                  null=True, related_name='pedidos')
    checkout_token = models.UUIDField(unique=True, null=True, editable=False)
    total = models.DecimalField(max_digits=10, decimal_places=2)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='pendente')
    metodo_pagamento = models.CharField(max_length=20, choices=METODOS_PAGAMENTO, blank=True, null=True)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"Pedido #{self.id} - {self.usuario} ({self.get_status_display()})"


class ItemPedido(models.Model):
    pedido = models.ForeignKey(Pedido, on_delete=models.CASCADE, related_name='itens')
    produto = models.ForeignKey(Produto, on_delete=models.PROTECT, null=True, related_name='itens')
    nome = models.CharField(max_length=200)
    preco = models.DecimalField(max_digits=10, decimal_places=2)
    quantidade = models.PositiveIntegerField(default=1)

    def subtotal(self):
        return self.preco * self.quantidade


class HistoricoPedido(models.Model):
    pedido = models.ForeignKey(Pedido, on_delete=models.PROTECT, related_name='historico')
    anterior = models.CharField(max_length=20, choices=Pedido.STATUS_CHOICES, blank=True)
    novo = models.CharField(max_length=20, choices=Pedido.STATUS_CHOICES)
    responsavel = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True)
    motivo = models.CharField(max_length=300)
    criado_em = models.DateTimeField(auto_now_add=True)
    chave = models.UUIDField(unique=True, editable=False)

    class Meta:
        ordering = ['criado_em', 'pk']
        permissions = [('exportar_pedidos', 'Pode exportar relatórios de pedidos')]
        constraints = [
            models.UniqueConstraint(fields=['pedido', 'novo'], name='pedido_situacao_evento_unico'),
            models.CheckConstraint(
                condition=~models.Q(motivo='') & (
                    models.Q(anterior='', novo='pendente') |
                    models.Q(anterior='pendente', novo='cancelado')
                ),
                name='pedido_situacao_evento_valido',
            ),
        ]


class MovimentacaoEstoque(models.Model):
    class Tipo(models.TextChoices):
        ENTRADA = 'entrada', 'Entrada'
        SAIDA = 'saida', 'Saída'
        AJUSTE = 'ajuste', 'Ajuste de inventário'
        PEDIDO = 'pedido', 'Saída por pedido'
        CANCELAMENTO = 'cancelamento', 'Reposição por cancelamento'

    produto = models.ForeignKey(Produto, on_delete=models.PROTECT, related_name='movimentacoes')
    tipo = models.CharField(max_length=15, choices=Tipo.choices)
    quantidade = models.PositiveIntegerField()
    saldo_anterior = models.PositiveIntegerField()
    saldo_posterior = models.PositiveIntegerField()
    responsavel = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.PROTECT)
    motivo = models.CharField(max_length=300)
    criado_em = models.DateTimeField(auto_now_add=True)
    pedido = models.ForeignKey(Pedido, null=True, on_delete=models.PROTECT)
    chave = models.UUIDField(unique=True)

    class Meta:
        ordering = ['-criado_em', '-pk']
        indexes = [models.Index(fields=['produto', '-criado_em'], name='mov_produto_data_idx')]
        permissions = [('cancelar_pedido_estoque', 'Pode cancelar pedidos pendentes e repor estoque')]
        constraints = [
            models.UniqueConstraint(
                fields=['pedido', 'produto', 'tipo'], name='mov_tipo_unico_por_pedido',
            ),
            models.CheckConstraint(
                condition=(models.Q(tipo__in=['entrada', 'saida', 'ajuste'], pedido__isnull=True)
                           | models.Q(tipo__in=['pedido', 'cancelamento'], pedido__isnull=False)),
                name='mov_tipo_referencia_valida',
            ),
            models.CheckConstraint(
                condition=(models.Q(quantidade__gt=0) & ~models.Q(motivo='') & (
                    models.Q(tipo__in=['entrada', 'ajuste', 'cancelamento'],
                             saldo_posterior=models.F('saldo_anterior') + models.F('quantidade'))
                    | models.Q(tipo__in=['saida', 'ajuste', 'pedido'],
                               saldo_anterior=models.F('saldo_posterior') + models.F('quantidade'))
                )), name='mov_saldos_coerentes',
            ),
        ]
