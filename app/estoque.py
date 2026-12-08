from uuid import NAMESPACE_URL, uuid5

from django.db import transaction
from django.db.models import F
from django.utils import timezone

from .models import HistoricoPedido, MovimentacaoEstoque, Pedido, Produto, TituloFinanceiro

Tipo = MovimentacaoEstoque.Tipo
LIMITE_SALDO = 2**31 - 1


def cliente_do_painel(usuario):
    return not usuario.is_superuser and usuario.groups.filter(name='cliente').exists()


class EstoqueInvalido(ValueError):
    pass


class ConflitoMovimentacao(EstoqueInvalido):
    pass


def chave_pedido(pedido_id, produto_id, tipo):
    return uuid5(NAMESPACE_URL, f'techstore:estoque:{pedido_id}:{produto_id}:{tipo}')


@transaction.atomic
def movimentar(*, produto_id, tipo, quantidade, chave, motivo, responsavel=None, pedido=None, item_compra=None):
    """Nos ajustes, quantidade é o saldo contado. O histórico guarda a diferença."""
    motivo = motivo.strip()
    if not motivo or len(motivo) > 300:
        raise EstoqueInvalido('Informe um motivo de até 300 caracteres.')
    if tipo not in Tipo.values or (pedido is not None) != (tipo in (Tipo.PEDIDO, Tipo.CANCELAMENTO)):
        raise EstoqueInvalido('Tipo ou referência de pedido inválida.')
    if (item_compra is not None) != (tipo == Tipo.COMPRA):
        raise EstoqueInvalido('Tipo ou referência de compra inválida.')
    if item_compra is not None and (item_compra.produto_id, item_compra.quantidade) != (produto_id, quantidade):
        raise EstoqueInvalido('Movimentação incompatível com o item da compra.')
    minimo = 0 if tipo == Tipo.AJUSTE else 1
    if type(quantidade) is not int or not minimo <= quantidade <= LIMITE_SALDO:
        raise EstoqueInvalido('Quantidade fora do intervalo permitido.')

    produtos = Produto.objects.filter(pk=produto_id)
    # A primeira instrução é uma escrita. SQLite serializa escritores e
    # PostgreSQL adquire o bloqueio da linha antes da leitura do saldo.
    if not produtos.update(estoque=F('estoque')):
        raise EstoqueInvalido('Produto não encontrado.')
    anterior = MovimentacaoEstoque.objects.filter(chave=chave).first()
    if anterior:
        valor = anterior.saldo_posterior if tipo == Tipo.AJUSTE else anterior.quantidade
        if (anterior.produto_id, anterior.tipo, valor, anterior.motivo, anterior.responsavel_id,
            anterior.pedido_id, anterior.item_compra_id) != (
                produto_id, tipo, quantidade, motivo, getattr(responsavel, 'pk', None),
                getattr(pedido, 'pk', None), getattr(item_compra, 'pk', None),
            ):
            raise ConflitoMovimentacao('Identificador já utilizado em outra movimentação.')
        return anterior, False

    produto = produtos.get()
    if tipo == Tipo.PEDIDO and not produto.ativo:
        raise EstoqueInvalido('O produto do pedido está inativo.')
    if tipo == Tipo.AJUSTE:
        novo = quantidade
    elif tipo in (Tipo.SAIDA, Tipo.PEDIDO):
        novo = produto.estoque - quantidade
    else:
        novo = produto.estoque + quantidade
    if not 0 <= novo <= LIMITE_SALDO:
        raise EstoqueInvalido('Saldo insuficiente ou fora do limite permitido.')
    if novo == produto.estoque:
        raise EstoqueInvalido('O saldo contado já é igual ao saldo atual.')
    produtos.update(estoque=novo, atualizado_em=timezone.now())
    registro = MovimentacaoEstoque.objects.create(
        produto=produto, tipo=tipo, quantidade=abs(novo - produto.estoque),
        saldo_anterior=produto.estoque, saldo_posterior=novo,
        chave=chave, motivo=motivo, responsavel=responsavel, pedido=pedido, item_compra=item_compra,
    )
    return registro, True


@transaction.atomic
def cancelar_pedido(pedido_id, responsavel, motivo='Cancelamento de pedido pendente.'):
    motivo = motivo.strip()
    if not motivo or len(motivo) > 300:
        raise EstoqueInvalido('Informe um motivo de até 300 caracteres.')
    pedidos = Pedido.objects.filter(pk=pedido_id)
    alterado = pedidos.filter(status='pendente').update(status='cancelado')
    pedido = pedidos.get()
    if not alterado and pedido.status != 'cancelado':
        raise EstoqueInvalido('Somente pedidos pendentes podem ser cancelados.')
    if alterado and TituloFinanceiro.objects.filter(pedido=pedido).exclude(situacao=TituloFinanceiro.Situacao.CANCELADO).exists():
        mensagem = 'Há uma restrição para cancelar este pedido. Consulte a gestão.'
        if responsavel.has_perm('app.consultar_financeiro'):
            mensagem = 'Existe um título financeiro ativo para este pedido. Confira a situação no financeiro.'
        raise EstoqueInvalido(mensagem)

    baixas = list(MovimentacaoEstoque.objects.filter(
        pedido=pedido, tipo=Tipo.PEDIDO,
    ).order_by('produto_id'))
    itens = list(pedido.itens.values_list('produto_id', 'quantidade'))
    if not baixas or set(itens) != {(baixa.produto_id, baixa.quantidade) for baixa in baixas} or len(itens) != len(baixas):
        raise EstoqueInvalido('O pedido não possui um histórico completo de baixas. Revise o saldo manualmente.')
    if not alterado:
        if MovimentacaoEstoque.objects.filter(pedido=pedido, tipo=Tipo.CANCELAMENTO).count() != len(baixas):
            raise EstoqueInvalido('O pedido cancelado não possui reposição comprovada.')
        return pedido, False
    for baixa in baixas:
        movimentar(
            produto_id=baixa.produto_id, tipo=Tipo.CANCELAMENTO, quantidade=baixa.quantidade,
            chave=chave_pedido(pedido.pk, baixa.produto_id, Tipo.CANCELAMENTO),
            motivo=motivo, responsavel=responsavel, pedido=pedido,
        )
    HistoricoPedido.objects.create(
        pedido=pedido, anterior='pendente', novo='cancelado', responsavel=responsavel,
        motivo=motivo, chave=uuid5(NAMESPACE_URL, f'techstore:pedido:{pedido.pk}:cancelado'),
    )
    return pedido, True
