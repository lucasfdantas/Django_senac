"""Operações transacionais do caixa demonstrativo."""

from decimal import Decimal
from uuid import NAMESPACE_URL, uuid5

from django.conf import settings
from django.db import transaction
from django.db.models import F, Q
from django.utils import timezone

from .carrinho import gravar_pedido
from .models import Caixa, HistoricoPedido, MovimentoCaixa, Pedido, SessaoCaixa

ZERO = Decimal('0.00')
LIMITE_SALDO = Decimal('9999999999.99')
ABERTA = SessaoCaixa.Situacao.ABERTA
ENCERRADA = SessaoCaixa.Situacao.ENCERRADA
TIPO = MovimentoCaixa.Tipo


class CaixaInvalido(ValueError):
    def __init__(self, codigo, mensagem):
        super().__init__(mensagem)
        self.codigo = codigo


def caixa_demonstrativo():
    return settings.DJANGO_ENV == 'development'


@transaction.atomic
def editar_caixa(caixa_id, campos):
    caixas = Caixa.objects.filter(pk=caixa_id)
    # No SQLite, a primeira escrita serializa aberturas e alterações do cadastro.
    if not caixas.update(ativo=F('ativo')):
        raise CaixaInvalido('caixa_indisponivel', 'Caixa indisponível.')
    caixa = caixas.get()
    if campos.get('ativo') is False and SessaoCaixa.objects.filter(caixa=caixa, situacao=ABERTA).exists():
        raise CaixaInvalido('caixa_em_uso', 'Encerre a sessão antes de desativar o caixa.')
    for campo, valor in campos.items():
        setattr(caixa, campo, valor)
    caixa.save(update_fields=[*campos, 'atualizado_em'])
    return caixa


@transaction.atomic
def abrir_caixa(*, caixa_id, operador, saldo_inicial, chave):
    caixas = Caixa.objects.filter(pk=caixa_id)
    if not caixas.update(ativo=F('ativo')):
        raise CaixaInvalido('caixa_indisponivel', 'Escolha um caixa ativo.')
    existente = SessaoCaixa.objects.filter(chave_abertura=chave).first()
    if existente:
        if (existente.caixa_id, existente.operador_id, existente.saldo_inicial) == (caixa_id, operador.pk, saldo_inicial):
            return existente, False
        raise CaixaInvalido('chave_em_uso', 'Identificador de abertura já utilizado.')
    caixa = caixas.get()
    if not caixa.ativo:
        raise CaixaInvalido('caixa_indisponivel', 'Escolha um caixa ativo.')
    if not ZERO <= saldo_inicial <= LIMITE_SALDO:
        raise CaixaInvalido('saldo_invalido', 'O saldo inicial está fora do limite permitido.')
    if SessaoCaixa.objects.filter(situacao=ABERTA).filter(Q(caixa_id=caixa_id) | Q(operador=operador)).exists():
        raise CaixaInvalido('sessao_aberta', 'O caixa ou o operador já tem uma sessão aberta.')
    return SessaoCaixa.objects.create(
        caixa=caixa, nome_caixa=caixa.nome, operador=operador, saldo_inicial=saldo_inicial, chave_abertura=chave,
    ), True


def bloquear_sessao(sessao_id, operador):
    sessoes = SessaoCaixa.objects.filter(pk=sessao_id, operador=operador)
    # Todos os caminhos de escrita, inclusive as vendas, adquirem este bloqueio antes de ler o saldo.
    if not sessoes.update(situacao=F('situacao')):
        raise CaixaInvalido('sem_caixa', 'Selecione uma sessão de caixa aberta na sua conta.')
    return sessoes.get()


def exigir_aberta(sessao):
    if sessao.situacao != ABERTA:
        raise CaixaInvalido('sessao_encerrada', 'A sessão foi encerrada. Abra um caixa para continuar.')


def somar_movimentos(sessao):
    totais = dict.fromkeys(TIPO.values, ZERO)
    # O SQLite soma NUMERIC em ponto flutuante. A soma de valores individuais preserva os centavos.
    for tipo, valor in sessao.movimentos.order_by().values_list('tipo', 'valor').iterator():
        totais[tipo] += valor
    return totais


def saldo_fisico(sessao, totais):
    return sessao.saldo_inicial + totais[TIPO.VENDA] + totais[TIPO.SUPRIMENTO] - totais[TIPO.SANGRIA]


@transaction.atomic
def resumo_sessao(sessao):
    sessao.refresh_from_db()
    movimentos = somar_movimentos(sessao)
    vendas = dict.fromkeys(dict(Pedido.METODOS_PDV), ZERO)
    quantidade = 0
    for metodo, total in sessao.vendas.order_by().values_list('metodo_pagamento', 'total').iterator():
        vendas[metodo] += total
        quantidade += 1
    esperado = sessao.saldo_esperado if sessao.situacao == ENCERRADA else saldo_fisico(sessao, movimentos)
    return vendas, quantidade, movimentos, esperado


@transaction.atomic
def registrar_movimento(*, sessao_id, operador, tipo, valor, motivo, chave):
    sessao = bloquear_sessao(sessao_id, operador)
    existente = MovimentoCaixa.objects.filter(chave=chave).first()
    if existente:
        if (existente.sessao_id, existente.responsavel_id, existente.tipo, existente.valor, existente.motivo) == (
            sessao.pk, operador.pk, tipo, valor, motivo,
        ):
            return existente, False
        raise CaixaInvalido('chave_em_uso', 'Identificador de movimentação já utilizado.')
    exigir_aberta(sessao)
    if tipo not in (TIPO.SANGRIA, TIPO.SUPRIMENTO) or not ZERO < valor <= LIMITE_SALDO or not motivo.strip():
        raise CaixaInvalido('movimento_invalido', 'Informe um valor positivo e um motivo.')
    atual = saldo_fisico(sessao, somar_movimentos(sessao))
    posterior = atual - valor if tipo == TIPO.SANGRIA else atual + valor
    validar_saldo(posterior)
    return MovimentoCaixa.objects.create(
        sessao=sessao, tipo=tipo, valor=valor, responsavel=operador, motivo=motivo, chave=chave,
    ), True


def validar_saldo(saldo):
    if saldo < ZERO:
        raise CaixaInvalido('saldo_insuficiente', 'O dinheiro disponível é insuficiente para a retirada.')
    if saldo > LIMITE_SALDO:
        raise CaixaInvalido('limite_saldo', 'O saldo físico ultrapassaria o limite permitido.')


@transaction.atomic
def fechar_caixa(*, sessao_id, operador, valor_contado, justificativa, chave):
    sessao = bloquear_sessao(sessao_id, operador)
    if sessao.chave_fechamento == chave:
        if (sessao.valor_contado, sessao.justificativa) == (valor_contado, justificativa):
            return sessao, False
        raise CaixaInvalido('chave_em_uso', 'Identificador de fechamento já utilizado.')
    exigir_aberta(sessao)
    if SessaoCaixa.objects.filter(chave_fechamento=chave).exists():
        raise CaixaInvalido('chave_em_uso', 'Identificador de fechamento já utilizado.')
    if not ZERO <= valor_contado <= LIMITE_SALDO:
        raise CaixaInvalido('saldo_invalido', 'O valor contado está fora do limite permitido.')
    esperado = saldo_fisico(sessao, somar_movimentos(sessao))
    divergencia = valor_contado - esperado
    if divergencia and not justificativa.strip():
        raise CaixaInvalido('justificativa_necessaria', 'Há divergência na conferência. Informe uma justificativa.')
    sessao.situacao = ENCERRADA
    sessao.fechada_em = timezone.now()
    sessao.fechada_por = operador
    sessao.saldo_esperado = esperado
    sessao.valor_contado = valor_contado
    sessao.divergencia = divergencia
    sessao.justificativa = justificativa
    sessao.chave_fechamento = chave
    sessao.save(update_fields=[
        'situacao', 'fechada_em', 'fechada_por', 'saldo_esperado', 'valor_contado',
        'divergencia', 'justificativa', 'chave_fechamento',
    ])
    return sessao, True


@transaction.atomic
def registrar_venda(*, sessao_id, operador, itens, chave, metodo, total_exibido, valor_recebido):
    sessao = bloquear_sessao(sessao_id, operador)
    existente = Pedido.objects.filter(checkout_token=chave).first()
    if existente:
        if (existente.sessao_caixa_id, existente.total, existente.metodo_pagamento, existente.valor_recebido_pdv) == (
            sessao.pk, total_exibido, metodo, valor_recebido,
        ) and dict(existente.itens.values_list('produto_id', 'quantidade')) == itens:
            return existente, False
        raise CaixaInvalido('chave_em_uso', 'Identificador de venda já utilizado.')
    exigir_aberta(sessao)
    if metodo == 'dinheiro' and (valor_recebido is None or valor_recebido < total_exibido):
        raise CaixaInvalido('valor_recebido_invalido', 'Informe o valor em dinheiro recebido, igual ou superior ao total.')
    pedido = gravar_pedido(
        operador, itens, chave, metodo_pdv=metodo, total_exibido=total_exibido,
        sessao_caixa=sessao, valor_recebido=valor_recebido,
    )
    if metodo == 'dinheiro':
        troco = valor_recebido - pedido.total
        liquido = valor_recebido - troco
        validar_saldo(saldo_fisico(sessao, somar_movimentos(sessao)) + liquido)
        MovimentoCaixa.objects.create(
            sessao=sessao, tipo=TIPO.VENDA, valor=liquido, responsavel=operador, venda=pedido,
            motivo='Venda demonstrativa em dinheiro.', chave=uuid5(NAMESPACE_URL, f'techstore:caixa:venda:{chave}'),
        )
    return pedido, True
