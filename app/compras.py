from decimal import Decimal
from uuid import NAMESPACE_URL, uuid5

from django.db import transaction
from django.db.models import F

from .estoque import LIMITE_SALDO, EstoqueInvalido, Tipo, movimentar
from .models import Compra, Fornecedor, HistoricoCompra, ItemCompra

Situacao = Compra.Situacao
# Preserva os centavos no SQLite, que trabalha com 15 dígitos significativos.
MAX_TOTAL = Decimal('9999999999999.99')


class CompraInvalida(EstoqueInvalido):
    pass


def conferir_fornecedor(fornecedor_id):
    if not Fornecedor.objects.filter(pk=fornecedor_id, ativo=True).update(ativo=F('ativo')):
        raise CompraInvalida('Selecione um fornecedor ativo.')


@transaction.atomic
def salvar_rascunho(responsavel, dados, pk=None):
    itens = dados.get('itens')
    campos = {chave: valor for chave, valor in dados.items() if chave != 'itens'}
    if pk is not None:
        alvo = Compra.objects.filter(pk=pk)
        if not alvo.filter(situacao=Situacao.RASCUNHO).update(situacao=F('situacao')):
            alvo.get()
            raise CompraInvalida('Somente rascunhos podem ser editados.')
        compra = alvo.get()
    fornecedor_id = campos.get('fornecedor_id') if pk is None else campos.get('fornecedor_id', compra.fornecedor_id)
    conferir_fornecedor(fornecedor_id)

    if itens is not None:
        campos['total'], registros = calcular_itens(itens)
    if pk is None:
        compra = Compra.objects.create(**campos, responsavel=responsavel)
    else:
        for campo, valor in campos.items():
            setattr(compra, campo, valor)
        compra.save(update_fields=campos)
    if itens is not None:
        compra.itens.exclude(produto_id__in=[item['produto_id'] for item in itens]).update(ativo=False)
        ItemCompra.objects.bulk_create(
            [ItemCompra(compra=compra, **item) for item in registros],
            update_conflicts=True, unique_fields=['compra', 'produto'],
            update_fields=['quantidade', 'custo_unitario', 'subtotal', 'ativo'],
        )
    HistoricoCompra.objects.create(
        compra=compra, responsavel=responsavel, anterior='' if pk is None else Situacao.RASCUNHO,
        nova=Situacao.RASCUNHO, operacao='criar' if pk is None else 'editar',
    )
    return compra


def calcular_itens(itens):
    if not 1 <= len(itens) <= 100:
        raise CompraInvalida('Informe de 1 a 100 itens.')
    if any(type(item['quantidade']) is not int or not 1 <= item['quantidade'] <= LIMITE_SALDO
           for item in itens):
        raise CompraInvalida('Quantidade de item inválida.')
    produtos = [item['produto_id'] for item in itens]
    if len(produtos) != len(set(produtos)):
        raise CompraInvalida('Cada produto deve aparecer apenas uma vez.')
    subtotais = [item['quantidade'] * item['custo_unitario'] for item in itens]
    total = sum(subtotais, Decimal('0.00'))
    if total > MAX_TOTAL:
        raise CompraInvalida('O total ultrapassa o limite da compra.')
    return total, [
        {**item, 'subtotal': subtotal}
        for item, subtotal in zip(itens, subtotais, strict=True)
    ]


TRANSICOES = {
    'confirmar': ((Situacao.RASCUNHO,), Situacao.AGUARDANDO),
    'receber': ((Situacao.AGUARDANDO,), Situacao.RECEBIDA),
    'cancelar': ((Situacao.RASCUNHO, Situacao.AGUARDANDO), Situacao.CANCELADA),
}


@transaction.atomic
def transicionar_compra(pk, operacao, responsavel, motivo=''):
    origens, destino = TRANSICOES[operacao]
    motivo = motivo.strip()
    if operacao == 'cancelar' and not 1 <= len(motivo) <= 300:
        raise CompraInvalida('Informe o motivo do cancelamento.')
    alvo = Compra.objects.filter(pk=pk)
    # Primeira consulta é uma escrita, que serializa edição e transição no SQLite.
    if not alvo.update(situacao=F('situacao')):
        raise Compra.DoesNotExist
    compra = alvo.get()
    anterior = compra.situacao
    if anterior == destino:
        return compra, False
    if anterior not in origens:
        raise CompraInvalida('A situação atual não permite esta operação.')
    if operacao == 'confirmar':
        conferir_fornecedor(compra.fornecedor_id)
    if operacao == 'receber':
        itens = list(compra.itens.filter(ativo=True).order_by('produto_id'))
        if not itens:
            raise CompraInvalida('A compra não tem itens para receber.')
        for item in itens:
            movimentar(
                produto_id=item.produto_id, tipo=Tipo.COMPRA, quantidade=item.quantidade,
                chave=uuid5(NAMESPACE_URL, f'techstore:recebimento:compra:{compra.pk}:item:{item.pk}'),
                motivo='Recebimento integral de compra.', responsavel=responsavel, item_compra=item,
            )
    compra.situacao = destino
    compra.save(update_fields=['situacao'])
    HistoricoCompra.objects.create(
        compra=compra, responsavel=responsavel, anterior=anterior, nova=destino,
        operacao=operacao, motivo=motivo,
    )
    return compra, True
