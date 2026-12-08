"""Lançamentos e liquidações do financeiro demonstrativo."""

from decimal import Decimal
from uuid import NAMESPACE_URL, uuid5

from django.conf import settings
from django.db import transaction
from django.db.models import F
from django.utils import timezone

from .models import (
    CategoriaFinanceira, Compra, ContaFinanceira, EventoFinanceiro, Fornecedor,
    LiquidacaoFinanceira, MovimentoCaixa, NaturezaFinanceira, Pedido, TituloFinanceiro,
)

ZERO = Decimal('0.00')
Origem = TituloFinanceiro.Origem
Situacao = TituloFinanceiro.Situacao
Evento = EventoFinanceiro.Tipo


class FinanceiroInvalido(ValueError):
    def __init__(self, codigo, mensagem):
        super().__init__(mensagem)
        self.codigo = codigo


def financeiro_demonstrativo():
    return settings.DJANGO_ENV == 'development'


def bloquear(registros, campo, mensagem):
    # A escrita inicial serializa as operações concorrentes no SQLite.
    if not registros.update(**{campo: F(campo)}):
        raise FinanceiroInvalido('referencia_indisponivel', mensagem)
    return registros.get()


def conferir_reenvio(chave, usuario, tipo, solicitacao):
    anterior = EventoFinanceiro.objects.filter(chave=chave).select_related('titulo').first()
    if anterior:
        if (anterior.responsavel_id, anterior.tipo, anterior.solicitacao) != (usuario.pk, tipo, solicitacao):
            raise FinanceiroInvalido('chave_em_uso', 'Esta chave já identifica outra operação.')
        return anterior.titulo
    return None


def dados_json(dados):
    return {campo: str(valor) if hasattr(valor, 'isoformat') or isinstance(valor, Decimal) else valor
            for campo, valor in dados.items()}


def gravar_evento(titulo, usuario, tipo, chave, solicitacao, *, motivo='', alteracoes=None):
    EventoFinanceiro.objects.create(titulo=titulo, responsavel=usuario, tipo=tipo, chave=chave,
                                   solicitacao=solicitacao, alteracoes=alteracoes or {}, motivo=motivo)


def validar_categoria(categoria, natureza):
    if not categoria.ativa or categoria.natureza != natureza:
        raise FinanceiroInvalido('categoria_invalida', 'Selecione uma categoria ativa da mesma natureza.')


def validar_titulo(valor, competencia, vencimento):
    if valor is None or valor <= ZERO:
        raise FinanceiroInvalido('valor_invalido', 'Informe um valor positivo.')
    if vencimento < competencia:
        raise FinanceiroInvalido('vencimento_invalido', 'O vencimento deve ser igual ou posterior à competência.')


def referencia_compra(compra_id, fornecedor_id):
    compra = Compra.objects.filter(pk=compra_id, situacao=Compra.Situacao.RECEBIDA).first()
    if not compra or (fornecedor_id is not None and fornecedor_id != compra.fornecedor_id):
        raise FinanceiroInvalido('compra_invalida', 'Use uma compra recebida e o fornecedor correspondente.')
    return compra


def pedido_online(pedido_id):
    pedido = Pedido.objects.filter(pk=pedido_id, status__in=['pendente', 'pago'], sessao_caixa__isnull=True).first()
    if not pedido:
        raise FinanceiroInvalido('pedido_invalido', 'Use um pedido online elegível.')
    return pedido


def venda_pdv(pedido_id):
    venda = Pedido.objects.filter(pk=pedido_id, status=Pedido.REGISTRADO_PDV, sessao_caixa__isnull=False).first()
    if not venda:
        raise FinanceiroInvalido('venda_invalida', 'Use uma venda do PDV vinculada a uma sessão de caixa.')
    if venda.metodo_pagamento == 'dinheiro' and not MovimentoCaixa.objects.filter(
        venda_id=venda.pk, sessao_id=venda.sessao_caixa_id, tipo=MovimentoCaixa.Tipo.VENDA, valor=venda.total,
    ).exists():
        raise FinanceiroInvalido('venda_sem_rastro', 'A venda em dinheiro não possui movimentação física correspondente.')
    return venda


def garantir_origem_livre(**campos):
    if TituloFinanceiro.objects.filter(**campos).exists():
        raise FinanceiroInvalido('origem_em_uso', 'Já existe um título para essa origem.')


@transaction.atomic
def cadastrar_titulo(*, natureza, usuario, chave, categoria_id, descricao, competencia, vencimento,
                     valor=None, compra_id=None, pedido_id=None, fornecedor_id=None):
    categoria = bloquear(CategoriaFinanceira.objects.filter(pk=categoria_id), 'ativa', 'Categoria indisponível.')
    solicitacao = dados_json({
        'natureza': natureza, 'categoria_id': categoria_id, 'descricao': descricao, 'competencia': competencia,
        'vencimento': vencimento, 'valor': valor, 'compra_id': compra_id, 'pedido_id': pedido_id,
        'fornecedor_id': fornecedor_id,
    })
    anterior = conferir_reenvio(chave, usuario, Evento.CADASTRADO, solicitacao)
    if anterior:
        return anterior, False
    validar_categoria(categoria, natureza)
    origem = Origem.MANUAL
    if compra_id is not None:
        compra = referencia_compra(compra_id, fornecedor_id)
        garantir_origem_livre(compra_id=compra_id)
        origem, valor, fornecedor_id = Origem.COMPRA, compra.total, compra.fornecedor_id
    elif pedido_id is not None:
        pedido = pedido_online(pedido_id)
        garantir_origem_livre(pedido_id=pedido_id)
        origem, valor = Origem.PEDIDO, pedido.total
    elif fornecedor_id is not None and not Fornecedor.objects.filter(pk=fornecedor_id, ativo=True).exists():
        raise FinanceiroInvalido('fornecedor_invalido', 'Use um fornecedor ativo.')
    validar_titulo(valor, competencia, vencimento)
    titulo = TituloFinanceiro.objects.create(
        natureza=natureza, origem=origem, descricao=descricao, categoria=categoria, valor=valor,
        competencia=competencia, vencimento=vencimento, responsavel=usuario, compra_id=compra_id,
        pedido_id=pedido_id, fornecedor_id=fornecedor_id,
    )
    gravar_evento(titulo, usuario, Evento.CADASTRADO, chave, solicitacao)
    return titulo, True


def titulo_bloqueado(pk, natureza):
    return bloquear(TituloFinanceiro.objects.filter(pk=pk, natureza=natureza), 'situacao', 'Título indisponível.')


def exigir_pendente(titulo):
    if titulo.situacao != Situacao.PENDENTE:
        raise FinanceiroInvalido('titulo_encerrado', 'Somente títulos pendentes podem receber esta operação.')


@transaction.atomic
def editar_titulo(*, pk, natureza, usuario, chave, campos):
    titulo = titulo_bloqueado(pk, natureza)
    solicitacao = dados_json({'titulo_id': pk, **campos})
    anterior = conferir_reenvio(chave, usuario, Evento.EDITADO, solicitacao)
    if anterior:
        return anterior
    exigir_pendente(titulo)
    if 'valor' in campos and titulo.origem != Origem.MANUAL:
        raise FinanceiroInvalido('valor_da_origem', 'O valor vinculado vem do total da origem.')
    if 'categoria_id' in campos:
        categoria = CategoriaFinanceira.objects.filter(pk=campos['categoria_id']).first()
        if not categoria:
            raise FinanceiroInvalido('categoria_invalida', 'Categoria indisponível.')
        validar_categoria(categoria, natureza)
    validar_titulo(campos.get('valor', titulo.valor), campos.get('competencia', titulo.competencia),
                   campos.get('vencimento', titulo.vencimento))
    antes = dados_json({campo: getattr(titulo, campo) for campo in campos})
    for campo, valor in campos.items():
        setattr(titulo, campo, valor)
    titulo.save(update_fields=list(campos))
    gravar_evento(titulo, usuario, Evento.EDITADO, chave, solicitacao,
                  alteracoes={'antes': antes, 'depois': dados_json(campos)})
    return titulo


def validar_conta(conta, data):
    if not conta or not conta.ativa or conta.inicio_em > data:
        raise FinanceiroInvalido('conta_indisponivel', 'Selecione uma conta ativa com início até a data de liquidação.')


def criar_liquidacao(titulo, conta, data, usuario):
    LiquidacaoFinanceira.objects.create(titulo=titulo, conta=conta, data=data, responsavel=usuario)
    titulo.situacao = Situacao.LIQUIDADO
    titulo.save(update_fields=['situacao'])


@transaction.atomic
def encerrar_titulo(*, pk, natureza, usuario, chave, tipo, motivo, conta_id=None):
    titulo = titulo_bloqueado(pk, natureza)
    solicitacao = {'titulo_id': pk, 'motivo': motivo, 'conta_id': conta_id}
    anterior = conferir_reenvio(chave, usuario, tipo, solicitacao)
    if anterior:
        return anterior
    exigir_pendente(titulo)
    if tipo == Evento.LIQUIDADO:
        hoje = timezone.localdate()
        conta = ContaFinanceira.objects.filter(pk=conta_id).first()
        validar_conta(conta, hoje)
        if titulo.origem == Origem.PEDIDO:
            pedido_online(titulo.pedido_id)
        criar_liquidacao(titulo, conta, hoje, usuario)
    else:
        titulo.situacao = Situacao.CANCELADO
        titulo.save(update_fields=['situacao'])
    gravar_evento(titulo, usuario, tipo, chave, solicitacao, motivo=motivo)
    return titulo


@transaction.atomic
def registrar_pdv(*, pedido_id, categoria_id, conta_id, motivo, chave, usuario):
    categoria = bloquear(CategoriaFinanceira.objects.filter(pk=categoria_id), 'ativa', 'Categoria indisponível.')
    solicitacao = {'pedido_id': pedido_id, 'categoria_id': categoria_id, 'conta_id': conta_id, 'motivo': motivo}
    anterior = conferir_reenvio(chave, usuario, Evento.LIQUIDADO, solicitacao)
    if anterior:
        return anterior, False
    validar_categoria(categoria, NaturezaFinanceira.RECEBER)
    venda = venda_pdv(pedido_id)
    garantir_origem_livre(pedido_id=pedido_id)
    conta = ContaFinanceira.objects.filter(pk=conta_id).first()
    hoje = timezone.localdate()
    validar_conta(conta, hoje)
    tipo = ContaFinanceira.Tipo.CAIXA if venda.metodo_pagamento == 'dinheiro' else ContaFinanceira.Tipo.BANCARIA
    if conta.tipo != tipo:
        raise FinanceiroInvalido('conta_incompativel', 'Escolha a conta demonstrativa compatível com o método do PDV.')
    competencia = timezone.localdate(venda.created_at)
    validar_titulo(venda.total, competencia, competencia)
    titulo = TituloFinanceiro.objects.create(
        natureza=NaturezaFinanceira.RECEBER, origem=Origem.PDV, categoria=categoria,
        descricao=f'Venda PDV #{venda.pk}', valor=venda.total, competencia=competencia,
        vencimento=competencia, pedido=venda, responsavel=usuario,
    )
    chave_cadastro = uuid5(NAMESPACE_URL, f'techstore:financeiro:pdv:{chave}:cadastro')
    gravar_evento(titulo, usuario, Evento.CADASTRADO, chave_cadastro, solicitacao)
    criar_liquidacao(titulo, conta, hoje, usuario)
    gravar_evento(titulo, usuario, Evento.LIQUIDADO, chave, solicitacao, motivo=motivo)
    return titulo, True
