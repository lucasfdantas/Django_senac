from uuid import UUID

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db import IntegrityError, OperationalError
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from .carrinho import (
    CarrinhoInvalido, criar_pedido, inteiro_positivo, quantidades_da_sessao,
    resumo, salvar_carrinho,
)
from .models import Categoria, Pedido, Produto


def categorias_do_catalogo():
    ativos = Produto.objects.filter(ativo=True).values('categoria_id')
    return Categoria.objects.filter(pk__in=ativos).order_by('nome', 'pk')


@require_GET
def home(request):
    return render(request, 'home/index.html', {'categorias': categorias_do_catalogo()})


@require_GET
def catalogo(request):
    produtos = Produto.objects.filter(ativo=True).select_related('categoria')
    busca = request.GET.get('q', '').strip()[:200]
    categoria = request.GET.get('categoria', '').strip()
    if busca:
        produtos = produtos.filter(nome__icontains=busca)
    if categoria:
        try:
            produtos = produtos.filter(categoria_id=inteiro_positivo(categoria, 2**63 - 1))
        except CarrinhoInvalido:
            produtos = produtos.none()
    pagina = Paginator(produtos.order_by('nome', 'pk'), 12).get_page(request.GET.get('page'))
    return render(request, 'catalogo/catalogo.html', {
        'produtos': pagina, 'categorias': categorias_do_catalogo(),
        'q': busca, 'categoria_selecionada': categoria,
    })


def contato(request):
    return render(request, 'contato/contato.html')


def sobre(request):
    return render(request, 'sobre/sobre.html')


@require_POST
def loja_carrinho(request):
    assincrono = (
        request.headers.get('x-requested-with') == 'XMLHttpRequest'
        or 'application/json' in request.headers.get('Accept', '')
    )
    quantidades = quantidades_da_sessao(request.session)
    try:
        produto_id = inteiro_positivo(request.POST.get('produto_id'), 2**63 - 1)
        acrescimo = inteiro_positivo(request.POST.get('quantidade', 1))
        produto = Produto.objects.filter(pk=produto_id, ativo=True).first()
        quantidade = quantidades.get(str(produto_id), 0) + acrescimo
        if produto is None or quantidade > produto.estoque:
            raise CarrinhoInvalido('Produto ou quantidade indisponível.')
    except CarrinhoInvalido as erro:
        if assincrono:
            return JsonResponse({'sucesso': False, 'erro': str(erro)}, status=400)
        messages.error(request, str(erro))
        return redirect('catalogo')

    quantidades[str(produto_id)] = quantidade
    salvar_carrinho(request.session, quantidades)
    mensagem = f'{produto.nome} adicionado ao carrinho.'
    if assincrono:
        return JsonResponse({
            'sucesso': True, 'mensagem': mensagem, 'total_itens': sum(quantidades.values()),
        })
    messages.success(request, mensagem)
    return redirect('lista_carrinho')


@require_http_methods(['GET', 'POST'])
def lista_carrinho(request):
    quantidades = quantidades_da_sessao(request.session)
    if request.method == 'POST':
        chave = request.POST.get('item_id')
        acao = request.POST.get('acao')
        if chave not in quantidades or acao not in {'mais_item', 'menos_item', 'remover'}:
            messages.error(request, 'Operação de carrinho inválida.')
            return redirect('lista_carrinho')
        if acao == 'mais_item':
            quantidade = quantidades[chave] + 1
            if not Produto.objects.filter(pk=chave, ativo=True, estoque__gte=quantidade).exists():
                messages.error(request, 'Quantidade indisponível em estoque.')
                return redirect('lista_carrinho')
            quantidades[chave] = quantidade
        elif acao == 'remover' or quantidades[chave] == 1:
            del quantidades[chave]
        else:
            quantidades[chave] -= 1
        salvar_carrinho(request.session, quantidades)
        return redirect('lista_carrinho')

    if request.session.get('carrinho', {}) != quantidades:
        messages.info(request, 'Selecione novamente os itens do catálogo de demonstração anterior.')
    itens, total = resumo(quantidades)
    return render(request, 'catalogo/lista_carrinho.html', {
        'itens': itens, 'total': total, 'chave_checkout': request.session.get('chave_checkout'),
        'pode_finalizar': bool(itens) and all(item['disponivel'] for item in itens),
    })


@require_POST
@login_required
def view_checkout(request):
    try:
        chave = UUID(request.POST.get('chave_checkout', ''))
    except ValueError:
        messages.error(request, 'Atualize o carrinho antes de finalizar.')
        return redirect('lista_carrinho')
    pedidos = Pedido.objects.filter(comprador=request.user, checkout_token=chave)
    pedido = pedidos.first()
    if pedido:
        if request.session.get('chave_checkout') == str(chave):
            salvar_carrinho(request.session, {})
        return redirect('pagamento_pedido', pedido_id=pedido.pk)
    quantidades = quantidades_da_sessao(request.session)
    if not quantidades or request.session.get('chave_checkout') != str(chave):
        messages.error(request, 'O carrinho mudou. Confira os itens antes de finalizar.')
        return redirect('lista_carrinho')

    try:
        pedido = criar_pedido(request.user, quantidades, chave)
    except CarrinhoInvalido as erro:
        messages.error(request, str(erro))
        return redirect('lista_carrinho')
    except IntegrityError:
        # Se outra confirmação com a mesma chave venceu, reutilize o pedido.
        pedido = pedidos.first()
        if pedido is None:
            raise
    except OperationalError as erro:
        if 'locked' not in str(erro).lower():
            raise
        messages.error(request, 'Estoque ocupado. Tente confirmar novamente.')
        return redirect('lista_carrinho')

    request.session.pop('carrinho', None)
    request.session.pop('chave_checkout', None)
    request.session.pop('total_carrinho', None)
    return redirect('pagamento_pedido', pedido_id=pedido.pk)


@login_required
@require_http_methods(['GET', 'POST'])
def pagamento_pedido(request, pedido_id):
    pedido = get_object_or_404(Pedido, pk=pedido_id, comprador=request.user)
    if pedido.status != 'pendente':
        return redirect('sucesso_pedido', pedido_id=pedido.pk)
    if request.method == 'POST':
        metodo = request.POST.get('metodo_pagamento')
        if metodo in dict(Pedido.METODOS_PAGAMENTO):
            Pedido.objects.filter(pk=pedido.pk, status='pendente').update(metodo_pagamento=metodo)
            return redirect('sucesso_pedido', pedido_id=pedido.pk)
        messages.error(request, 'Escolha um método de demonstração válido.')
    return render(request, 'pedidos/pagamento.html', {'pedido': pedido})


@login_required
@require_GET
def sucesso_pedido(request, pedido_id):
    pedido = get_object_or_404(Pedido, pk=pedido_id, comprador=request.user)
    return render(request, 'pedidos/sucesso.html', {'pedido': pedido})
