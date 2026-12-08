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
    REGISTRADO_PDV = 'registrado_pdv'
    STATUS_CHOICES = [
        ('pendente', 'Aguardando Pagamento'),
        ('pago', 'Pago'),
        ('cancelado', 'Cancelado'),
        (REGISTRADO_PDV, 'Registrado no PDV'),
    ]

    METODOS_CHECKOUT = [
        ('pix', 'PIX'),
        ('cartao', 'Cartão de Crédito'),
        ('boleto', 'Boleto Bancário'),
    ]

    METODOS_PDV = [
        ('pix', 'Pix'), ('debito', 'Débito'), ('cartao', 'Crédito'), ('dinheiro', 'Dinheiro'),
    ]
    METODOS_PAGAMENTO = list(dict(METODOS_PDV + METODOS_CHECKOUT).items())

    usuario = models.CharField(max_length=150)
    comprador = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL,
                                  null=True, related_name='pedidos')
    checkout_token = models.UUIDField(unique=True, null=True, editable=False)
    sessao_caixa = models.ForeignKey('SessaoCaixa', null=True, blank=True, on_delete=models.PROTECT,
                                    related_name='vendas')
    valor_recebido_pdv = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)
    total = models.DecimalField(max_digits=10, decimal_places=2)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='pendente')
    metodo_pagamento = models.CharField(max_length=20, choices=METODOS_PAGAMENTO, blank=True, null=True)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"Pedido #{self.id} - {self.usuario} ({self.get_status_display()})"

    class Meta:
        permissions = [('operar_pdv', 'Pode registrar vendas no ponto de venda')]
        constraints = [
            models.CheckConstraint(
                condition=(models.Q(sessao_caixa__isnull=True, valor_recebido_pdv__isnull=True)
                           | (models.Q(sessao_caixa__isnull=False, status='registrado_pdv',
                                       metodo_pagamento__isnull=False) & (
                               models.Q(metodo_pagamento='dinheiro', valor_recebido_pdv__isnull=False,
                                        valor_recebido_pdv__gte=models.F('total'))
                               | models.Q(metodo_pagamento__in=['pix', 'debito', 'cartao'],
                                          valor_recebido_pdv__isnull=True)
                           ))), name='pedido_sessao_pdv_valida',
            ),
        ]


class Caixa(models.Model):
    nome = models.CharField(max_length=100, unique=True)
    descricao = models.CharField(max_length=300, blank=True)
    ativo = models.BooleanField(default=True)
    criado_em = models.DateTimeField(auto_now_add=True)
    atualizado_em = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['nome', 'pk']
        permissions = [('gerenciar_caixas', 'Pode gerenciar os cadastros de caixa')]
        constraints = [
            models.UniqueConstraint(Lower('nome'), name='caixa_nome_sem_caixa'),
            models.CheckConstraint(condition=~models.Q(nome='') & models.Q(nome=Trim('nome')),
                                   name='caixa_nome_valido'),
        ]

    def __str__(self):
        return self.nome


class SessaoCaixa(models.Model):
    class Situacao(models.TextChoices):
        ABERTA = 'aberta', 'Aberta'
        ENCERRADA = 'encerrada', 'Encerrada'

    caixa = models.ForeignKey(Caixa, on_delete=models.PROTECT)
    nome_caixa = models.CharField(max_length=100)
    operador = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='sessoes_caixa')
    aberta_em = models.DateTimeField(auto_now_add=True)
    saldo_inicial = models.DecimalField(max_digits=12, decimal_places=2)
    situacao = models.CharField(max_length=9, choices=Situacao.choices, default=Situacao.ABERTA)
    chave_abertura = models.UUIDField(unique=True, editable=False)
    fechada_em = models.DateTimeField(null=True, blank=True)
    fechada_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True,
                                   related_name='fechamentos_caixa')
    saldo_esperado = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    valor_contado = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    divergencia = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    justificativa = models.CharField(max_length=300, blank=True)
    chave_fechamento = models.UUIDField(unique=True, null=True, editable=False)

    class Meta:
        ordering = ['-aberta_em', '-pk']
        permissions = [
            ('abrir_caixa', 'Pode abrir sessão de caixa'),
            ('consultar_caixa_proprio', 'Pode consultar as próprias sessões de caixa'),
            ('consultar_outros_caixas', 'Pode consultar sessões de outros operadores'),
            ('fechar_caixa', 'Pode fechar a própria sessão de caixa'),
            ('consultar_divergencias_caixa', 'Pode consultar saldo esperado e divergências de caixa'),
            ('consultar_relatorios_caixa', 'Pode consultar relatórios de fechamento de caixa'),
        ]
        constraints = [
            models.UniqueConstraint(fields=['caixa'], condition=models.Q(situacao='aberta'), name='uma_sessao_por_caixa'),
            models.UniqueConstraint(fields=['operador'], condition=models.Q(situacao='aberta'), name='uma_sessao_por_operador'),
            models.CheckConstraint(condition=models.Q(saldo_inicial__gte=0), name='caixa_saldo_inicial_valido'),
            models.CheckConstraint(condition=(
                models.Q(situacao='aberta', fechada_em__isnull=True, fechada_por__isnull=True, saldo_esperado__isnull=True,
                         valor_contado__isnull=True, divergencia__isnull=True, justificativa='', chave_fechamento__isnull=True)
                | (models.Q(situacao='encerrada', fechada_em__isnull=False, fechada_por=models.F('operador'),
                            fechada_por__isnull=False, saldo_esperado__gte=0, saldo_esperado__isnull=False,
                            valor_contado__gte=0, valor_contado__isnull=False, divergencia__isnull=False,
                            chave_fechamento__isnull=False)
                   & (models.Q(divergencia=0) | ~models.Q(justificativa='')))
            ), name='caixa_fechamento_coerente'),
        ]


class MovimentoCaixa(models.Model):
    class Tipo(models.TextChoices):
        VENDA = 'venda', 'Venda em dinheiro'
        SANGRIA = 'sangria', 'Sangria'
        SUPRIMENTO = 'suprimento', 'Suprimento'

    sessao = models.ForeignKey(SessaoCaixa, on_delete=models.PROTECT, related_name='movimentos')
    tipo = models.CharField(max_length=10, choices=Tipo.choices)
    valor = models.DecimalField(max_digits=12, decimal_places=2)
    responsavel = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    motivo = models.CharField(max_length=300)
    criado_em = models.DateTimeField(auto_now_add=True)
    venda = models.OneToOneField(Pedido, on_delete=models.PROTECT, null=True, blank=True)
    chave = models.UUIDField(unique=True, editable=False)

    class Meta:
        ordering = ['-criado_em', '-pk']
        permissions = [
            ('registrar_sangria', 'Pode registrar sangria na própria sessão'),
            ('registrar_suprimento', 'Pode registrar suprimento na própria sessão'),
        ]
        constraints = [
            models.CheckConstraint(condition=models.Q(valor__gt=0) & ~models.Q(motivo=''),
                                   name='movimento_caixa_valor_motivo'),
            models.CheckConstraint(condition=(models.Q(tipo='venda', venda__isnull=False)
                                   | models.Q(tipo__in=['sangria', 'suprimento'], venda__isnull=True)),
                                   name='movimento_caixa_venda_valida'),
        ]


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
                    models.Q(anterior='', novo__in=['pendente', 'registrado_pdv']) |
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
        COMPRA = 'receb_compra', 'Recebimento de compra'

    produto = models.ForeignKey(Produto, on_delete=models.PROTECT, related_name='movimentacoes')
    tipo = models.CharField(max_length=15, choices=Tipo.choices)
    quantidade = models.PositiveIntegerField()
    saldo_anterior = models.PositiveIntegerField()
    saldo_posterior = models.PositiveIntegerField()
    responsavel = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.PROTECT)
    motivo = models.CharField(max_length=300)
    criado_em = models.DateTimeField(auto_now_add=True)
    pedido = models.ForeignKey(Pedido, null=True, on_delete=models.PROTECT)
    item_compra = models.OneToOneField('ItemCompra', null=True, on_delete=models.PROTECT)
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
                condition=(models.Q(tipo__in=['entrada', 'saida', 'ajuste'], pedido__isnull=True, item_compra__isnull=True)
                           | models.Q(tipo__in=['pedido', 'cancelamento'], pedido__isnull=False, item_compra__isnull=True)
                           | models.Q(tipo='receb_compra', pedido__isnull=True, item_compra__isnull=False)),
                name='mov_tipo_referencia_valida',
            ),
            models.CheckConstraint(
                condition=(models.Q(quantidade__gt=0) & ~models.Q(motivo='') & (
                    models.Q(tipo__in=['entrada', 'ajuste', 'cancelamento', 'receb_compra'],
                             saldo_posterior=models.F('saldo_anterior') + models.F('quantidade'))
                    | models.Q(tipo__in=['saida', 'ajuste', 'pedido'],
                               saldo_anterior=models.F('saldo_posterior') + models.F('quantidade'))
                )), name='mov_saldos_coerentes',
            ),
        ]


class Fornecedor(models.Model):
    nome = models.CharField(max_length=160)
    fantasia = models.CharField(max_length=160, blank=True)
    documento = models.CharField(max_length=14, blank=True, default='')
    email = models.EmailField(blank=True)
    telefone = models.CharField(max_length=24, blank=True)
    endereco = models.CharField(max_length=300, blank=True)
    observacoes = models.CharField(max_length=500, blank=True)
    ativo = models.BooleanField(default=True)
    criado_em = models.DateTimeField(auto_now_add=True)
    atualizado_em = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['nome', 'pk']
        constraints = [models.UniqueConstraint(fields=['documento'], condition=~models.Q(documento=''),
                                               name='fornecedor_documento_informado_unico')]

    def __str__(self):
        return self.nome


class Compra(models.Model):
    class Situacao(models.TextChoices):
        RASCUNHO = 'rascunho', 'Rascunho'
        AGUARDANDO = 'aguardando', 'Aguardando recebimento'
        RECEBIDA = 'recebida', 'Recebida'
        CANCELADA = 'cancelada', 'Cancelada'

    fornecedor = models.ForeignKey(Fornecedor, on_delete=models.PROTECT)
    responsavel = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    data = models.DateField()
    situacao = models.CharField(max_length=12, choices=Situacao.choices, default=Situacao.RASCUNHO)
    referencia = models.CharField(max_length=100, blank=True)
    observacoes = models.CharField(max_length=500, blank=True)
    total = models.DecimalField(max_digits=15, decimal_places=2)

    class Meta:
        ordering = ['-data', '-pk']
        permissions = [
            ('confirmar_compra', 'Pode confirmar ordens de compra'),
            ('receber_compra', 'Pode receber mercadorias'),
            ('cancelar_compra', 'Pode cancelar ordens de compra'),
            ('ver_custos_compra', 'Pode consultar custos de compras'),
        ]
        constraints = [
            models.CheckConstraint(condition=models.Q(total__gte=0), name='compra_total_nao_negativo'),
            models.CheckConstraint(condition=models.Q(situacao__in=['rascunho', 'aguardando', 'recebida', 'cancelada']),
                                   name='compra_situacao_valida'),
        ]


class ItemCompra(models.Model):
    compra = models.ForeignKey(Compra, on_delete=models.PROTECT, related_name='itens')
    produto = models.ForeignKey(Produto, on_delete=models.PROTECT)
    quantidade = models.PositiveIntegerField()
    custo_unitario = models.DecimalField(max_digits=10, decimal_places=2)
    subtotal = models.DecimalField(max_digits=15, decimal_places=2)
    ativo = models.BooleanField(default=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=['compra', 'produto'], name='compra_produto_unico'),
            models.CheckConstraint(condition=models.Q(quantidade__gt=0, custo_unitario__gte=0, subtotal__gte=0),
                                   name='compra_item_valores_validos'),
        ]


class HistoricoCompra(models.Model):
    compra = models.ForeignKey(Compra, on_delete=models.PROTECT, related_name='historico')
    responsavel = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    anterior = models.CharField(max_length=12, blank=True)
    nova = models.CharField(max_length=12)
    operacao = models.CharField(max_length=12)
    motivo = models.CharField(max_length=300, blank=True)
    criado_em = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['criado_em', 'pk']


class NaturezaFinanceira(models.TextChoices):
    PAGAR = 'pagar', 'A pagar'
    RECEBER = 'receber', 'A receber'


class CategoriaFinanceira(models.Model):
    nome = models.CharField(max_length=100)
    natureza = models.CharField(max_length=7, choices=NaturezaFinanceira.choices)
    ativa = models.BooleanField(default=True)

    class Meta:
        ordering = ['nome', 'pk']
        constraints = [
            models.UniqueConstraint(Lower('nome'), 'natureza', name='fin_categoria_nome_natureza'),
            models.CheckConstraint(condition=~models.Q(nome='') & models.Q(nome=Trim('nome')) &
                                   models.Q(natureza__in=NaturezaFinanceira.values), name='fin_categoria_valida'),
        ]


class ContaFinanceira(models.Model):
    class Tipo(models.TextChoices):
        CAIXA = 'caixa', 'Caixa demonstrativo'
        BANCARIA = 'bancaria', 'Conta bancária demonstrativa'

    nome = models.CharField(max_length=100)
    tipo = models.CharField(max_length=8, choices=Tipo.choices)
    saldo_inicial = models.DecimalField(max_digits=15, decimal_places=2)
    inicio_em = models.DateField()
    ativa = models.BooleanField(default=True)

    class Meta:
        ordering = ['nome', 'pk']
        constraints = [
            models.UniqueConstraint(Lower('nome'), name='fin_conta_nome_unico'),
            models.CheckConstraint(condition=~models.Q(nome='') & models.Q(nome=Trim('nome')) &
                                   models.Q(tipo__in=['caixa', 'bancaria'], saldo_inicial__gte=0),
                                   name='fin_conta_valida'),
        ]


class TituloFinanceiro(models.Model):
    class Situacao(models.TextChoices):
        PENDENTE = 'pendente', 'Pendente'
        LIQUIDADO = 'liquidado', 'Liquidado'
        CANCELADO = 'cancelado', 'Cancelado'

    class Origem(models.TextChoices):
        MANUAL = 'manual', 'Manual'
        COMPRA = 'compra', 'Compra recebida'
        PEDIDO = 'pedido', 'Pedido online'
        PDV = 'pdv', 'Venda demonstrativa do PDV'

    natureza = models.CharField(max_length=7, choices=NaturezaFinanceira.choices)
    origem = models.CharField(max_length=6, choices=Origem.choices)
    situacao = models.CharField(max_length=9, choices=Situacao.choices, default=Situacao.PENDENTE)
    descricao = models.CharField(max_length=200)
    categoria = models.ForeignKey(CategoriaFinanceira, on_delete=models.PROTECT)
    valor = models.DecimalField(max_digits=15, decimal_places=2)
    competencia = models.DateField()
    vencimento = models.DateField()
    responsavel = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    fornecedor = models.ForeignKey(Fornecedor, on_delete=models.PROTECT, null=True, blank=True)
    compra = models.OneToOneField(Compra, on_delete=models.PROTECT, null=True, blank=True)
    pedido = models.OneToOneField(Pedido, on_delete=models.PROTECT, null=True, blank=True)
    criado_em = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['vencimento', 'pk']
        indexes = [models.Index(fields=['situacao', 'vencimento'], name='fin_titulo_sit_venc')]
        permissions = [
            ('consultar_financeiro', 'Pode consultar o financeiro'),
            ('gerenciar_cadastros_financeiros', 'Pode gerenciar categorias e contas financeiras'),
            ('cadastrar_titulo_financeiro', 'Pode cadastrar títulos financeiros'),
            ('editar_titulo_financeiro', 'Pode editar títulos financeiros pendentes'),
            ('liquidar_titulo_financeiro', 'Pode liquidar títulos financeiros'),
            ('cancelar_titulo_financeiro', 'Pode cancelar títulos financeiros pendentes'),
            ('consultar_relatorios_financeiros', 'Pode consultar relatórios financeiros'),
            ('exportar_financeiro', 'Pode exportar dados financeiros'),
        ]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(valor__gt=0, vencimento__gte=models.F('competencia'),
                                   situacao__in=['pendente', 'liquidado', 'cancelado']) & ~models.Q(descricao=''),
                name='fin_titulo_valido',
            ),
            models.CheckConstraint(
                condition=(
                    models.Q(origem='manual', compra__isnull=True, pedido__isnull=True,
                             natureza__in=NaturezaFinanceira.values)
                    | models.Q(origem='compra', natureza='pagar', compra__isnull=False, pedido__isnull=True,
                               fornecedor__isnull=False)
                    | models.Q(origem__in=['pedido', 'pdv'], natureza='receber', pedido__isnull=False,
                               compra__isnull=True)
                ) & (models.Q(natureza='pagar') | models.Q(fornecedor__isnull=True)),
                name='fin_titulo_origem_valida',
            ),
        ]


class LiquidacaoFinanceira(models.Model):
    titulo = models.OneToOneField(TituloFinanceiro, on_delete=models.PROTECT, related_name='liquidacao')
    conta = models.ForeignKey(ContaFinanceira, on_delete=models.PROTECT, related_name='liquidacoes')
    responsavel = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    data = models.DateField(db_index=True)
    criada_em = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-data', '-pk']


class EventoFinanceiro(models.Model):
    class Tipo(models.TextChoices):
        CADASTRADO = 'cadastrado', 'Cadastro'
        EDITADO = 'editado', 'Edição'
        LIQUIDADO = 'liquidado', 'Liquidação'
        CANCELADO = 'cancelado', 'Cancelamento'

    titulo = models.ForeignKey(TituloFinanceiro, on_delete=models.PROTECT, related_name='eventos')
    tipo = models.CharField(max_length=10, choices=Tipo.choices)
    responsavel = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    chave = models.UUIDField(unique=True, editable=False)
    motivo = models.CharField(max_length=300, blank=True)
    solicitacao = models.JSONField()
    alteracoes = models.JSONField(default=dict)
    criado_em = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-criado_em', '-pk']
