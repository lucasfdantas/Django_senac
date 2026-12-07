from .carrinho import quantidades_da_sessao


def carrinho_context(request):
    total = sum(quantidades_da_sessao(request.session).values())
    return {
        'total_itens_carrinho': total,
        'carrinho_badge': '99+' if total > 99 else str(total),
    }
