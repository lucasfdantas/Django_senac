from decimal import Decimal

from django.db import IntegrityError, OperationalError
from django.shortcuts import get_object_or_404
from rest_framework import serializers
from rest_framework.exceptions import APIException, PermissionDenied, ValidationError
from rest_framework.generics import ListCreateAPIView, RetrieveUpdateAPIView
from rest_framework.response import Response

from app import caixa as operacoes
from app.estoque import cliente_do_painel
from app.models import Caixa, MovimentoCaixa, SessaoCaixa
from .api import APIPrivada, Paginacao

GERENCIAR = 'app.gerenciar_caixas'
ABRIR = 'app.abrir_caixa'
VER_PROPRIO = 'app.consultar_caixa_proprio'
VER_OUTROS = 'app.consultar_outros_caixas'
SANGRIA = 'app.registrar_sangria'
SUPRIMENTO = 'app.registrar_suprimento'
FECHAR = 'app.fechar_caixa'
VER_DIVERGENCIAS = 'app.consultar_divergencias_caixa'
VER_RELATORIOS = 'app.consultar_relatorios_caixa'


def permissoes_caixa(usuario):
    habilitado = operacoes.caixa_demonstrativo() and not cliente_do_painel(usuario)
    acesso = {
        'gerenciar': GERENCIAR, 'abrir': ABRIR, 'proprio': VER_PROPRIO, 'outros': VER_OUTROS,
        'sangria': SANGRIA, 'suprimento': SUPRIMENTO, 'fechar': FECHAR,
        'divergencias': VER_DIVERGENCIAS, 'relatorios': VER_RELATORIOS,
    }
    return {nome: habilitado and usuario.has_perm(perm) for nome, perm in acesso.items()}


class ConflitoCaixa(APIException):
    status_code = 409

    def __init__(self, codigo, detalhe):
        super().__init__({'codigo': codigo, 'detail': detalhe})


def executar(operacao, *args, **kwargs):
    try:
        return operacao(*args, **kwargs)
    except operacoes.CaixaInvalido as erro:
        raise ConflitoCaixa(erro.codigo, str(erro)) from erro
    except OperationalError as erro:
        if 'locked' not in str(erro).lower():
            raise
        raise ConflitoCaixa('caixa_ocupado', 'Caixa ocupado. Reenvie a mesma operação.') from erro


class APICaixa(APIPrivada):
    def check_permissions(self, request):
        super().check_permissions(request)
        if not operacoes.caixa_demonstrativo() or cliente_do_painel(request.user):
            raise PermissionDenied()


def moeda(valor):
    return format(valor, '.2f') if valor is not None else None


def nome(usuario):
    return usuario.get_full_name() or usuario.get_username()


def sessao_json(sessao, usuario):
    resultado = {
        'id': sessao.pk, 'caixa_id': sessao.caixa_id, 'caixa': sessao.nome_caixa,
        'operador_id': sessao.operador_id, 'operador': nome(sessao.operador),
        'situacao': sessao.situacao, 'aberta_em': sessao.aberta_em, 'fechada_em': sessao.fechada_em,
        'saldo_inicial': moeda(sessao.saldo_inicial), 'valor_contado': moeda(sessao.valor_contado),
        'fechada_por': nome(sessao.fechada_por) if sessao.fechada_por_id else None,
    }
    if usuario.has_perm(VER_DIVERGENCIAS):
        resultado.update(
            saldo_esperado=moeda(sessao.saldo_esperado), divergencia=moeda(sessao.divergencia),
            justificativa=sessao.justificativa,
        )
    return resultado


def consulta_sessoes(usuario):
    sessoes = SessaoCaixa.objects.select_related('operador', 'fechada_por')
    if usuario.has_perm(VER_OUTROS):
        return sessoes
    if usuario.has_perm(VER_PROPRIO):
        return sessoes.filter(operador=usuario)
    raise PermissionDenied()


def dinheiro(**kwargs):
    return serializers.DecimalField(max_digits=12, decimal_places=2, min_value=Decimal('0.00'), **kwargs)


def identificador(**kwargs):
    return serializers.IntegerField(min_value=1, max_value=2**63 - 1, **kwargs)


def entrada(classe, dados):
    serializer = classe(data=dados)
    serializer.is_valid(raise_exception=True)
    return serializer.validated_data


class CaixaSerializer(serializers.ModelSerializer):
    class Meta:
        model = Caixa
        fields = ('id', 'nome', 'descricao', 'ativo', 'criado_em', 'atualizado_em')
        read_only_fields = ('criado_em', 'atualizado_em')

    def validate_nome(self, valor):
        caixas = Caixa.objects.filter(nome__iexact=valor)
        if self.instance:
            caixas = caixas.exclude(pk=self.instance.pk)
        if caixas.exists():
            raise ValidationError('Já existe um caixa com esse nome.')
        return valor


class Caixas(APICaixa, ListCreateAPIView):
    serializer_class = CaixaSerializer
    pagination_class = Paginacao
    permissoes_escrita = (GERENCIAR,)

    def get_queryset(self):
        usuario = self.request.user
        if not any(usuario.has_perm(p) for p in (GERENCIAR, ABRIR, VER_PROPRIO, VER_OUTROS)):
            raise PermissionDenied()
        caixas = Caixa.objects.all()
        if not usuario.has_perm(GERENCIAR):
            caixas = caixas.filter(ativo=True)
        busca = self.request.query_params.get('q', '').strip()[:100]
        ativo = self.request.query_params.get('ativo')
        if ativo is not None:
            if ativo not in ('0', '1'):
                raise ValidationError({'ativo': 'Use 0 ou 1.'})
            caixas = caixas.filter(ativo=ativo == '1')
        return caixas.filter(nome__icontains=busca)

    def perform_create(self, serializer):
        try:
            executar(serializer.save)
        except IntegrityError as erro:
            raise ConflitoCaixa('nome_em_uso', 'Já existe um caixa com esse nome.') from erro


class CaixaIndividual(APICaixa, RetrieveUpdateAPIView):
    permissoes = (GERENCIAR,)
    http_method_names = ['get', 'patch', 'head', 'options']
    serializer_class = CaixaSerializer
    queryset = Caixa.objects.all()

    def perform_update(self, serializer):
        try:
            serializer.instance = executar(operacoes.editar_caixa, serializer.instance.pk, serializer.validated_data)
        except IntegrityError as erro:
            raise ConflitoCaixa('nome_em_uso', 'Já existe um caixa com esse nome.') from erro


class AberturaSerializer(serializers.Serializer):
    caixa_id = identificador()
    saldo_inicial = dinheiro()
    chave = serializers.UUIDField()


class AbrirCaixa(APICaixa):
    permissoes = (ABRIR,)

    def post(self, request):
        dados = entrada(AberturaSerializer, request.data)
        sessao, criada = executar(operacoes.abrir_caixa, operador=request.user, **dados)
        return Response(sessao_json(sessao, request.user), status=201 if criada else 200)


class SessaoAtual(APICaixa):
    def get(self, request):
        sessao = consulta_sessoes(request.user).filter(operador=request.user, situacao=operacoes.ABERTA).first()
        return Response({'sessao': sessao_json(sessao, request.user) if sessao else None})


class FiltroSessoes(serializers.Serializer):
    caixa = identificador(required=False)
    operador = identificador(required=False)
    situacao = serializers.ChoiceField(choices=SessaoCaixa.Situacao.choices, required=False)
    inicio = serializers.DateField(required=False)
    fim = serializers.DateField(required=False)

    def validate(self, dados):
        if 'inicio' in dados and 'fim' in dados and dados['inicio'] > dados['fim']:
            raise ValidationError('A data inicial deve preceder a final.')
        return dados


class Sessoes(APICaixa):
    def get(self, request):
        sessoes = consulta_sessoes(request.user)
        filtros = entrada(FiltroSessoes, request.query_params)
        campos = {
            'caixa': 'caixa_id', 'operador': 'operador_id', 'situacao': 'situacao',
            'inicio': 'aberta_em__date__gte', 'fim': 'aberta_em__date__lte',
        }
        sessoes = sessoes.filter(**{campos[chave]: valor for chave, valor in filtros.items()})
        paginacao = Paginacao()
        registros = paginacao.paginate_queryset(sessoes, request)
        return paginacao.get_paginated_response([sessao_json(registro, request.user) for registro in registros])


def sessao_consultavel(usuario, pk):
    return get_object_or_404(consulta_sessoes(usuario), pk=pk)


class SessaoIndividual(APICaixa):
    def get(self, request, pk):
        return Response(sessao_json(sessao_consultavel(request.user, pk), request.user))


def resumo_json(sessao, usuario):
    vendas, quantidade, movimentos, esperado = executar(operacoes.resumo_sessao, sessao)
    dados = {
        'sessao': sessao_json(sessao, usuario), 'quantidade_vendas': quantidade,
        'vendas': {metodo: moeda(total) for metodo, total in vendas.items()},
        'suprimentos': moeda(movimentos[operacoes.TIPO.SUPRIMENTO]),
        'sangrias': moeda(movimentos[operacoes.TIPO.SANGRIA]),
    }
    if usuario.has_perm(VER_DIVERGENCIAS):
        dados['saldo_fisico_esperado'] = moeda(esperado)
    return dados


class ResumoSessao(APICaixa):
    def get(self, request, pk):
        return Response(resumo_json(sessao_consultavel(request.user, pk), request.user))


class RelatorioFechamento(APICaixa):
    permissoes = (VER_RELATORIOS,)

    def get(self, request, pk):
        sessao = sessao_consultavel(request.user, pk)
        if sessao.situacao != operacoes.ENCERRADA:
            raise ConflitoCaixa('sessao_aberta', 'O relatório está disponível após o fechamento.')
        return Response(resumo_json(sessao, request.user))


class MovimentoSerializer(serializers.ModelSerializer):
    responsavel = serializers.CharField(source='responsavel.get_username')

    class Meta:
        model = MovimentoCaixa
        fields = ('id', 'tipo', 'valor', 'responsavel', 'motivo', 'criado_em', 'venda_id')


class Movimentos(APICaixa):
    def get(self, request, pk):
        sessao = sessao_consultavel(request.user, pk)
        paginacao = Paginacao()
        registros = paginacao.paginate_queryset(sessao.movimentos.select_related('responsavel'), request)
        return paginacao.get_paginated_response(MovimentoSerializer(registros, many=True).data)


class MovimentoEntrada(serializers.Serializer):
    chave = serializers.UUIDField()
    valor = serializers.DecimalField(max_digits=12, decimal_places=2, min_value=Decimal('0.01'))
    motivo = serializers.CharField(max_length=300)


class RegistrarMovimento(APICaixa):
    tipo = None

    def post(self, request, pk):
        dados = entrada(MovimentoEntrada, request.data)
        movimento, criado = executar(operacoes.registrar_movimento, sessao_id=pk, operador=request.user,
                                     tipo=self.tipo, **dados)
        return Response(MovimentoSerializer(movimento).data, status=201 if criado else 200)


class FechamentoEntrada(serializers.Serializer):
    chave = serializers.UUIDField()
    valor_contado = dinheiro()
    justificativa = serializers.CharField(max_length=300, required=False, allow_blank=True, default='')


class FecharCaixa(APICaixa):
    permissoes = (FECHAR,)

    def post(self, request, pk):
        dados = entrada(FechamentoEntrada, request.data)
        sessao, _ = executar(operacoes.fechar_caixa, sessao_id=pk, operador=request.user, **dados)
        return Response(sessao_json(sessao, request.user))
