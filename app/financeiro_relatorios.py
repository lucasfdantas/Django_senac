from collections import defaultdict
from django.db import transaction
from django.utils import timezone

from .financeiro import ZERO, Situacao
from .models import ContaFinanceira, LiquidacaoFinanceira, NaturezaFinanceira, TituloFinanceiro


def moeda(valor):
    return format(valor, '.2f')


def totais_por_natureza():
    return dict.fromkeys(NaturezaFinanceira.values, ZERO)


def totais_liquidados(liquidacoes):
    totais = defaultdict(totais_por_natureza)
    for conta_id, natureza, valor in liquidacoes.order_by().values_list('conta_id', 'titulo__natureza', 'titulo__valor').iterator():
        totais[conta_id][natureza] += valor
    return totais


@transaction.atomic
def saldos_contas(contas):
    contas = list(contas)
    totais = totais_liquidados(LiquidacaoFinanceira.objects.filter(conta__in=contas, data__lte=timezone.localdate()))
    return [{
        'id': conta.pk, 'nome': conta.nome, 'tipo': conta.tipo, 'ativa': conta.ativa,
        'saldo_inicial': moeda(conta.saldo_inicial),
        'entradas': moeda(totais[conta.pk][NaturezaFinanceira.RECEBER]),
        'saidas': moeda(totais[conta.pk][NaturezaFinanceira.PAGAR]),
        'saldo': moeda(conta.saldo_inicial + totais[conta.pk][NaturezaFinanceira.RECEBER]
                       - totais[conta.pk][NaturezaFinanceira.PAGAR]),
    } for conta in contas]


@transaction.atomic
def indicadores(liquidacoes):
    hoje = timezone.localdate()
    base = sum(ContaFinanceira.objects.filter(inicio_em__lte=hoje).values_list('saldo_inicial', flat=True), ZERO)
    atuais = totais_por_natureza()
    # O SQLite usa ponto flutuante em SUM(NUMERIC). Somar Decimals individuais preserva os centavos.
    for natureza, valor in LiquidacaoFinanceira.objects.filter(data__lte=hoje).order_by().values_list(
        'titulo__natureza', 'titulo__valor',
    ).iterator():
        atuais[natureza] += valor
    previstos = totais_por_natureza()
    vencidos = totais_por_natureza()
    pendentes = TituloFinanceiro.objects.filter(situacao=Situacao.PENDENTE)
    for natureza, valor, vencimento in pendentes.order_by().values_list('natureza', 'valor', 'vencimento').iterator():
        previstos[natureza] += valor
        if vencimento < hoje:
            vencidos[natureza] += valor
    periodo = totais_por_natureza()
    serie = defaultdict(totais_por_natureza)
    for dia, natureza, valor in liquidacoes.order_by().values_list('data', 'titulo__natureza', 'titulo__valor').iterator():
        periodo[natureza] += valor
        serie[dia][natureza] += valor
    pagar, receber = NaturezaFinanceira.PAGAR, NaturezaFinanceira.RECEBER
    saldo = base + atuais[receber] - atuais[pagar]
    return {
        'demonstrativo': True, 'data_referencia': hoje,
        'saldo_inicial': moeda(base), 'entradas': moeda(atuais[receber]), 'saidas': moeda(atuais[pagar]),
        'saldo': moeda(saldo), 'a_pagar': moeda(previstos[pagar]), 'a_receber': moeda(previstos[receber]),
        'vencido_a_pagar': moeda(vencidos[pagar]), 'vencido_a_receber': moeda(vencidos[receber]),
        'saldo_projetado': moeda(saldo + previstos[receber] - previstos[pagar]),
        'entradas_periodo': moeda(periodo[receber]), 'saidas_periodo': moeda(periodo[pagar]),
        'serie_diaria': [{'data': dia, 'entradas': moeda(totais[receber]), 'saidas': moeda(totais[pagar])}
                        for dia, totais in sorted(serie.items())],
    }
