from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import IntegrityError, transaction
from django.db.models import F, Q
from django.middleware.csrf import get_token
from django.utils.cache import add_never_cache_headers
from rest_framework import serializers
from rest_framework.authentication import SessionAuthentication
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.generics import ListCreateAPIView, RetrieveUpdateAPIView
from rest_framework.pagination import PageNumberPagination
from rest_framework.permissions import IsAuthenticated
from rest_framework.renderers import JSONRenderer
from rest_framework.response import Response
from rest_framework.views import APIView

from app.models import Categoria, Produto
from app.estoque import cliente_do_painel
from app.imagens import preparar_imagem
from login.sessao import mfa_confirmado
from .views import PERMISSOES_GERENCIAIS, indicadores_gerenciais


class APIPrivada(APIView):
    authentication_classes = [SessionAuthentication]
    permission_classes = [IsAuthenticated]
    renderer_classes = [JSONRenderer]
    permissoes = ()
    permissoes_escrita = ()

    def check_permissions(self, request):
        super().check_permissions(request)
        if not mfa_confirmado(request):
            raise PermissionDenied({'codigo': 'mfa_necessario', 'detail': 'Confirme o segundo fator.'})
        exigidas = self.permissoes
        if request.method in ('POST', 'PUT', 'PATCH'):
            exigidas = (*exigidas, *self.permissoes_escrita)
        if not request.user.has_perms(exigidas):
            raise PermissionDenied()

    def finalize_response(self, request, response, *args, **kwargs):
        resposta = super().finalize_response(request, response, *args, **kwargs)
        add_never_cache_headers(resposta)
        return resposta


class Identidade(APIPrivada):
    def get(self, request):
        return Response({'nome': request.user.get_full_name() or request.user.get_username()})


class Permissoes(APIPrivada):
    def get(self, request):
        from app.caixa import caixa_demonstrativo
        from .api_caixa import permissoes_caixa
        from .api_compras import permissoes_compras
        from .api_estoque import REGISTRAR, VER_HISTORICO, VER_SALDO
        from .api_financeiro import permissoes_financeiro
        from .api_pdv import OPERAR_PDV

        estoque_permitido = not cliente_do_painel(request.user)
        pedidos = estoque_permitido and request.user.has_perm('app.view_pedido')
        return Response({
            'gerencial': request.user.has_perms(PERMISSOES_GERENCIAIS),
            'produtos': request.user.has_perm('app.view_produto'),
            'categorias': request.user.has_perm('app.view_categoria'),
            'criar_produto': request.user.has_perms(('app.view_produto', 'app.add_produto')),
            'editar_produto': request.user.has_perms(('app.view_produto', 'app.change_produto')),
            'criar_categoria': request.user.has_perms(('app.view_categoria', 'app.add_categoria')),
            'editar_categoria': request.user.has_perms(('app.view_categoria', 'app.change_categoria')),
            'estoque': estoque_permitido and request.user.has_perm(VER_SALDO),
            'historico_estoque': estoque_permitido and request.user.has_perm(VER_HISTORICO),
            'movimentar_estoque': estoque_permitido and request.user.has_perms((VER_SALDO, REGISTRAR)),
            'pedidos': pedidos,
            'pdv': estoque_permitido and caixa_demonstrativo() and request.user.has_perm(OPERAR_PDV),
            'caixa': permissoes_caixa(request.user),
            'financeiro': permissoes_financeiro(request.user),
            'historico_pedidos': pedidos and request.user.has_perm('app.view_historicopedido'),
            'cancelar_pedidos': pedidos and request.user.has_perm('app.cancelar_pedido_estoque'),
            'exportar_pedidos': pedidos and request.user.has_perm('app.exportar_pedidos'),
            **permissoes_compras(request.user),
        })


class TokenCSRF(APIPrivada):
    def get(self, request):
        return Response({'token': get_token(request)})


class Indicadores(APIPrivada):
    permissoes = PERMISSOES_GERENCIAIS

    def get(self, request):
        return Response(indicadores_gerenciais())


class Paginacao(PageNumberPagination):
    page_size = 12


class ProdutoSerializer(serializers.ModelSerializer):
    categoria = serializers.CharField(source='categoria.nome', read_only=True)
    estoque_baixo = serializers.SerializerMethodField()
    imagem = serializers.FileField(required=False)

    def validate_imagem(self, arquivo):
        try:
            return preparar_imagem(arquivo)
        except DjangoValidationError as erro:
            raise serializers.ValidationError(erro.messages) from erro

    def get_estoque_baixo(self, produto):
        return produto.estoque <= produto.estoque_minimo

    def validate_sku(self, sku):
        produtos = Produto.objects.filter(sku__iexact=sku)
        if self.instance is not None:
            produtos = produtos.exclude(pk=self.instance.pk)
        if produtos.exists():
            raise serializers.ValidationError('Já existe um produto com esse SKU.')
        return sku

    class Meta:
        model = Produto
        fields = ('id', 'sku', 'nome', 'categoria', 'preco_venda', 'estoque',
                  'estoque_minimo', 'ativo', 'estoque_baixo', 'descricao', 'imagem')
        read_only_fields = ('estoque',)


class ProdutoCadastroSerializer(ProdutoSerializer):
    categoria_id = serializers.PrimaryKeyRelatedField(
        queryset=Categoria.objects.all(), source='categoria',
    )

    class Meta(ProdutoSerializer.Meta):
        fields = (*ProdutoSerializer.Meta.fields, 'categoria_id', 'preco_custo')
        extra_kwargs = {'preco_custo': {'write_only': True}}

    def validate(self, dados):
        if 'estoque' in self.initial_data:
            raise serializers.ValidationError({'estoque': 'O saldo de estoque não pode ser informado.'})
        return dados

    def update(self, instancia, valores):
        # Uma alteração simultânea do saldo pelo checkout não deve ser sobrescrita.
        for campo, valor in valores.items():
            setattr(instancia, campo, valor)
        instancia.save(update_fields=[*valores, 'atualizado_em'])
        return instancia


class CategoriaSerializer(serializers.ModelSerializer):
    class Meta:
        model = Categoria
        fields = ('id', 'nome', 'descricao')


class CadastroAPI(APIPrivada):
    def gravar(self, serializer):
        try:
            with transaction.atomic():
                serializer.save()
        except IntegrityError as erro:
            raise ValidationError('Cadastro em conflito com dados existentes.') from erro

    perform_create = gravar
    perform_update = gravar


def produtos_com_estoque():
    return Produto.objects.select_related('categoria').order_by('nome', 'pk')


class Produtos(CadastroAPI, ListCreateAPIView):
    permissoes = ('app.view_produto',)
    permissoes_escrita = ('app.add_produto',)
    pagination_class = Paginacao

    def get_serializer_class(self):
        return ProdutoCadastroSerializer if self.request.method == 'POST' else ProdutoSerializer

    def get_queryset(self):
        produtos = produtos_com_estoque()
        params = self.request.query_params
        busca = params.get('q', '').strip()[:200]
        if busca:
            produtos = produtos.filter(Q(nome__icontains=busca) | Q(sku__icontains=busca))
        categoria = params.get('categoria')
        if categoria:
            if not (categoria.isascii() and categoria.isdecimal() and len(categoria) <= 19
                    and 0 < int(categoria) < 2**63):
                raise ValidationError({'categoria': 'Categoria inválida.'})
            produtos = produtos.filter(categoria_id=int(categoria))
        ativo = params.get('ativo')
        if ativo:
            if ativo not in ('0', '1'):
                raise ValidationError({'ativo': 'Use 1 para ativo ou 0 para inativo.'})
            produtos = produtos.filter(ativo=ativo == '1')
        if params.get('estoque_baixo') == '1':
            produtos = produtos.filter(estoque__lte=F('estoque_minimo'))
        return produtos


class ProdutoDetalhe(CadastroAPI, RetrieveUpdateAPIView):
    http_method_names = ['get', 'patch', 'head', 'options']
    permissoes = ('app.view_produto',)
    permissoes_escrita = ('app.change_produto',)
    queryset = produtos_com_estoque()

    def get_serializer_class(self):
        return ProdutoCadastroSerializer


class Categorias(CadastroAPI, ListCreateAPIView):
    permissoes = ('app.view_categoria',)
    permissoes_escrita = ('app.add_categoria',)
    serializer_class = CategoriaSerializer
    pagination_class = Paginacao

    def get_queryset(self):
        busca = self.request.query_params.get('q', '').strip()[:100]
        return Categoria.objects.filter(nome__icontains=busca).order_by('nome', 'pk')


class CategoriaDetalhe(CadastroAPI, RetrieveUpdateAPIView):
    http_method_names = ['get', 'patch', 'head', 'options']
    permissoes = ('app.view_categoria',)
    permissoes_escrita = ('app.change_categoria',)
    serializer_class = CategoriaSerializer
    queryset = Categoria.objects.order_by('nome', 'pk')
