"""Leitura do carrinho de sessão e criação transacional de pedidos."""

from decimal import Decimal
from uuid import uuid4

from django.db import transaction
from .estoque import EstoqueInvalido, Tipo, chave_pedido, movimentar
from .models import HistoricoPedido, ItemPedido, Pedido, Produto


class CarrinhoInvalido(ValueError):
    pass


def inteiro_positivo(valor, limite=2**31 - 1):
    texto = str(valor)
    if len(texto) > 19 or not texto.isascii() or not texto.isdecimal():
        raise CarrinhoInvalido('Identificador ou quantidade inválida.')
    numero = int(texto)
    if not 1 <= numero <= limite:
        raise CarrinhoInvalido('Identificador ou quantidade fora do limite.')
    return numero


def quantidades_da_sessao(sessao):
    itens = sessao.get('carrinho', {})
    if not isinstance(itens, dict):
        return {}
    # Os IDs dos antigos cartões fictícios não identificam produtos do banco.
    # Apenas o formato novo, {id: quantidade inteira}, pode originar pedidos.
    return {
        chave: qtd for chave, qtd in itens.items()
        if isinstance(chave, str) and chave.isascii() and chave.isdecimal()
        and 0 < len(chave) <= 19 and 0 < int(chave) < 2**63
        and str(int(chave)) == chave and type(qtd) is int and 0 < qtd < 2**31
    }


def salvar_carrinho(sessao, quantidades):
    sessao['carrinho'] = quantidades
    sessao['chave_checkout'] = str(uuid4())
    sessao.pop('total_carrinho', None)


def resumo(quantidades):
    produtos = Produto.objects.in_bulk(quantidades.keys())
    itens = []
    total = Decimal('0.00')
    for chave, quantidade in quantidades.items():
        produto = produtos.get(int(chave))
        preco = produto.preco_venda if produto else Decimal('0.00')
        subtotal = quantidade * preco
        estoque = produto.estoque if produto and produto.ativo else 0
        itens.append({
            'id': chave, 'nome': produto.nome if produto else 'Produto removido',
            'preco': preco, 'qtd': quantidade, 'estoque': estoque,
            'disponivel': quantidade <= estoque, 'subtotal': subtotal,
        })
        total += subtotal
    return itens, total


def criar_pedido(comprador, quantidades, chave):
    return gravar_pedido(comprador, quantidades, chave, comprador=comprador)


@transaction.atomic
def gravar_pedido(responsavel, quantidades, chave, *, comprador=None, metodo_pdv=None, total_exibido=None,
                  sessao_caixa=None, valor_recebido=None):
    status = Pedido.REGISTRADO_PDV if metodo_pdv else 'pendente'
    # A primeira operação no SQLite é uma escrita. A restrição única da chave
    # impede que requisições concorrentes confirmem duas vezes o mesmo carrinho.
    pedido = Pedido.objects.create(
        comprador=comprador, usuario=comprador.username if comprador else '',
        checkout_token=chave, total=Decimal('0.00'), status=status, metodo_pagamento=metodo_pdv,
        sessao_caixa=sessao_caixa, valor_recebido_pdv=valor_recebido,
    )
    total = Decimal('0.00')
    itens = []
    for chave_produto in sorted(quantidades, key=int):
        quantidade = quantidades[chave_produto]
        produto_id = int(chave_produto)
        try:
            baixa, _ = movimentar(
                produto_id=produto_id, tipo=Tipo.PEDIDO, quantidade=quantidade,
                chave=chave_pedido(pedido.pk, produto_id, Tipo.PEDIDO),
                motivo='Venda registrada no PDV.' if metodo_pdv else 'Confirmação do pedido.',
                responsavel=responsavel, pedido=pedido,
            )
        except EstoqueInvalido as erro:
            raise CarrinhoInvalido('O estoque mudou. Revise as quantidades no carrinho.') from erro
        produto = baixa.produto
        itens.append(ItemPedido(
            pedido=pedido, produto=produto, nome=produto.nome,
            preco=produto.preco_venda, quantidade=quantidade,
        ))
        total += produto.preco_venda * quantidade
    if total > Decimal('99999999.99'):
        raise CarrinhoInvalido('O total ultrapassa o limite permitido por pedido.')
    if total_exibido is not None and total != total_exibido:
        raise CarrinhoInvalido('O total mudou. Remova e adicione novamente os produtos para revisar os preços.')
    ItemPedido.objects.bulk_create(itens)
    pedido.total = total
    pedido.save(update_fields=['total'])
    HistoricoPedido.objects.create(
        pedido=pedido, anterior='', novo=status, responsavel=responsavel,
        motivo='Venda registrada no PDV.' if metodo_pdv else 'Pedido criado pelo checkout.', chave=chave,
    )
    return pedido
