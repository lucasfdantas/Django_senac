import type { Categoria, Indicadores, Movimento, OperacaoEstoque, Pagina, Permissoes, Produto, ProdutoDetalhe, Saldo, Usuario } from '../tipos/painel'
import type { EventoPedido, IndicadoresPedidos, ItemPedido, Pedido, PedidoDetalhe } from '../tipos/painel'
import type { Compra, CompraDetalhe, DadosCompra, DadosFornecedor, EventoCompra, Fornecedor, IndicadoresCompra, OperacaoCompra } from '../tipos/painel'
import type { ProdutoPDV, VendaPDV, VendaRegistrada } from '../tipos/painel'
import type { CadastroCaixa, Caixa, MovimentoCaixa, ResumoCaixa, SessaoCaixa } from '../tipos/caixa'
import type { CadastroFinanceiro, CategoriaFinanceira, ContaFinanceira, EventoFinanceiro, IndicadoresFinanceiros,
  MovimentoFinanceiro, Natureza, OrigemOpcao, PosicaoConta, TituloFinanceiro } from '../tipos/financeiro'

export class ErroApi extends Error {
  constructor(readonly status: number, readonly codigo?: string, readonly dados?: unknown) {
    super('Falha ao consultar o Django.')
  }
}

async function respostaApi(rota: string, opcoes: RequestInit = {}, accept = 'application/json') {
  const headers = new Headers(opcoes.headers)
  headers.set('Accept', accept)
  const resposta = await fetch('/api/v1/' + rota, {
    ...opcoes, credentials: 'same-origin', headers,
  })
  if (!resposta.ok) {
    const erro: { codigo?: string } | null = await resposta.json().catch(() => null)
    throw new ErroApi(resposta.status, erro?.codigo, erro)
  }
  return resposta
}

async function requisitar<T>(rota: string, opcoes: RequestInit = {}): Promise<T> {
  return (await respostaApi(rota, opcoes)).json()
}

const consultar = <T>(rota: string, signal: AbortSignal) => requisitar<T>(rota, { signal })

async function gravar<T>(rota: string, metodo: 'POST' | 'PATCH', dados: FormData | object) {
  const { token } = await requisitar<{ token: string }>('me/csrf/')
  const headers = new Headers({ 'X-CSRFToken': token })
  const multipart = dados instanceof FormData
  if (!multipart) headers.set('Content-Type', 'application/json')
  return requisitar<T>(rota, { method: metodo, headers, body: multipart ? dados : JSON.stringify(dados) })
}

export function mensagemErro(erro: unknown): string {
  if (erro instanceof ErroApi && erro.status === 403) return 'Acesso negado. Verifique a sessão, o MFA e suas permissões.'
  if (erro instanceof ErroApi && erro.status === 409 && erro.dados && typeof erro.dados === 'object'
    && 'detail' in erro.dados) return String(erro.dados.detail)
  if (erro instanceof ErroApi && erro.status === 400 && erro.dados) {
    if (Array.isArray(erro.dados)) return erro.dados.join(' ')
    if (typeof erro.dados === 'object') return Object.entries(erro.dados).map(([campo, mensagens]) =>
      campo + ': ' + (Array.isArray(mensagens) ? mensagens.join(' ') : String(mensagens))).join(' ')
  }
  return 'Falha ao comunicar com a loja. Tente novamente.'
}

function paginaFinanceira<T>(rota: string, pagina: number, filtros: Record<string, string>, signal: AbortSignal) {
  return consultar<Pagina<T>>('financeiro/' + rota + '/?' + new URLSearchParams({ ...filtros, page: String(pagina) }), signal)
}

export const apiFinanceiro = {
  categorias: (pagina: number, filtros: Record<string, string>, signal: AbortSignal) =>
    paginaFinanceira<CategoriaFinanceira>('categorias', pagina, filtros, signal),
  contas: (pagina: number, filtros: Record<string, string>, signal: AbortSignal) =>
    paginaFinanceira<ContaFinanceira>('contas', pagina, filtros, signal),
  origens: (pagina: number, filtros: Record<string, string>, signal: AbortSignal) =>
    paginaFinanceira<OrigemOpcao>('origens', pagina, filtros, signal),
  salvarCadastro: (tipo: CadastroFinanceiro, dados: object, id?: number) =>
    gravar<unknown>('financeiro/' + tipo + '/' + (id ? id + '/' : ''), id ? 'PATCH' : 'POST', dados),
  titulos: (natureza: Natureza, pagina: number, filtros: Record<string, string>, signal: AbortSignal) =>
    paginaFinanceira<TituloFinanceiro>(natureza, pagina, filtros, signal),
  titulo: (natureza: Natureza, id: number, signal: AbortSignal) =>
    consultar<TituloFinanceiro>('financeiro/' + natureza + '/' + id + '/', signal),
  salvarTitulo: (natureza: Natureza, dados: object, id?: number) =>
    gravar<TituloFinanceiro>('financeiro/' + natureza + '/' + (id ? id + '/' : ''), id ? 'PATCH' : 'POST', dados),
  encerrarTitulo: (natureza: Natureza, id: number, acao: 'liquidar' | 'cancelar', dados: object) =>
    gravar<TituloFinanceiro>('financeiro/' + natureza + '/' + id + '/' + acao + '/', 'POST', dados),
  registrarPDV: (dados: object) => gravar<TituloFinanceiro>('financeiro/pdv/registrar/', 'POST', dados),
  indicadores: (filtros: Record<string, string>, signal: AbortSignal) =>
    consultar<IndicadoresFinanceiros>('financeiro/indicadores/?' + new URLSearchParams(filtros), signal),
  saldos: (pagina: number, signal: AbortSignal) =>
    paginaFinanceira<PosicaoConta>('saldos', pagina, {}, signal),
  fluxo: (pagina: number, filtros: Record<string, string>, signal: AbortSignal) =>
    paginaFinanceira<MovimentoFinanceiro>('fluxo', pagina, filtros, signal),
  historico: (pagina: number, filtros: Record<string, string>, signal: AbortSignal) =>
    paginaFinanceira<EventoFinanceiro>('historico', pagina, filtros, signal),
  exportar: async (modo: 'titulos' | 'fluxo', filtros: Record<string, string>) =>
    (await respostaApi('financeiro/exportar/?' + new URLSearchParams({ ...filtros, modo }), {}, 'text/csv')).blob(),
}

export const api = {
  caixaPDV: (signal: AbortSignal) =>
    consultar<{ sessao: { id: number; nome_caixa: string } | null }>('pdv/caixa/', signal),
  caixas: (pagina: number, filtros: Record<string, string>, signal: AbortSignal) => consultar<Pagina<Caixa>>(
    'caixa/caixas/?' + new URLSearchParams({ ...filtros, page: String(pagina) }), signal),
  salvarCaixa: (dados: CadastroCaixa, id?: number) =>
    gravar<Caixa>(id ? 'caixa/caixas/' + id + '/' : 'caixa/caixas/', id ? 'PATCH' : 'POST', dados),
  sessaoCaixaAtual: (signal: AbortSignal) =>
    consultar<{ sessao: SessaoCaixa | null }>('caixa/sessoes/atual/', signal),
  sessoesCaixa: (pagina: number, filtros: Record<string, string>, signal: AbortSignal) => consultar<Pagina<SessaoCaixa>>(
    'caixa/sessoes/?' + new URLSearchParams({ ...filtros, page: String(pagina) }), signal),
  resumoCaixa: (id: number, relatorio: boolean, signal: AbortSignal) =>
    consultar<ResumoCaixa>('caixa/sessoes/' + id + (relatorio ? '/relatorio/' : '/resumo/'), signal),
  movimentosCaixa: (id: number, pagina: number, signal: AbortSignal) =>
    consultar<Pagina<MovimentoCaixa>>('caixa/sessoes/' + id + '/movimentos/?page=' + pagina, signal),
  abrirCaixa: (dados: { caixa_id: number; saldo_inicial: string; chave: string }) =>
    gravar<SessaoCaixa>('caixa/sessoes/abrir/', 'POST', dados),
  movimentarCaixa: (id: number, tipo: 'sangria' | 'suprimento', dados: { valor: string; motivo: string; chave: string }) =>
    gravar<MovimentoCaixa>('caixa/sessoes/' + id + '/' + tipo + '/', 'POST', dados),
  fecharCaixa: (id: number, dados: { valor_contado: string; justificativa: string; chave: string }) =>
    gravar<SessaoCaixa>('caixa/sessoes/' + id + '/fechar/', 'POST', dados),
  produtosPDV: (pagina: number, q: string, categoria: string, signal: AbortSignal) => {
    const parametros = new URLSearchParams({ page: String(pagina), q })
    if (categoria) parametros.set('categoria', categoria)
    return consultar<Pagina<ProdutoPDV>>('pdv/produtos/?' + parametros, signal)
  },
  categoriasPDV: (pagina: number, signal: AbortSignal) =>
    consultar<Pagina<Pick<Categoria, 'id' | 'nome'>>>('pdv/categorias/?page=' + pagina, signal),
  registrarVenda: (dados: VendaPDV) => gravar<VendaRegistrada>('pdv/vendas/', 'POST', dados),
  fornecedores: (pagina: number, filtros: Record<string, string>, signal: AbortSignal) => consultar<Pagina<Fornecedor>>(
    'fornecedores/?' + new URLSearchParams({ ...filtros, page: String(pagina) }), signal),
  fornecedor: (id: number, signal: AbortSignal) => consultar<Fornecedor & DadosFornecedor>('fornecedores/' + id + '/', signal),
  salvarFornecedor: (dados: Partial<DadosFornecedor>, id?: number) => gravar<Fornecedor & DadosFornecedor>(
    id ? 'fornecedores/' + id + '/' : 'fornecedores/', id ? 'PATCH' : 'POST', dados),
  compras: (pagina: number, filtros: Record<string, string>, signal: AbortSignal) => consultar<Pagina<Compra>>(
    'compras/?' + new URLSearchParams({ ...filtros, page: String(pagina) }), signal),
  compra: (id: string, signal: AbortSignal) => consultar<CompraDetalhe>('compras/' + id + '/', signal),
  opcoesCompra: (tipo: 'fornecedores' | 'produtos', pagina: number, q: string, signal: AbortSignal) =>
    consultar<Pagina<{ id: number; nome: string }>>('compras/opcoes/' + tipo + '/?' +
      new URLSearchParams({ page: String(pagina), q }), signal),
  salvarCompra: (dados: DadosCompra, id?: number) => gravar<CompraDetalhe>(
    id ? 'compras/' + id + '/' : 'compras/', id ? 'PATCH' : 'POST', dados),
  historicoCompra: (id: string, pagina: number, signal: AbortSignal) =>
    consultar<Pagina<EventoCompra>>('compras/' + id + '/historico/?page=' + pagina, signal),
  transicaoCompra: (id: string, operacao: OperacaoCompra, motivo: string) => gravar<{ alterada: boolean }>(
    'compras/' + id + '/' + operacao + '/', 'POST', operacao === 'cancelar' ? { motivo } : {}),
  indicadoresCompras: (filtros: Record<string, string>, signal: AbortSignal) =>
    consultar<IndicadoresCompra>('compras/indicadores/?' + new URLSearchParams(filtros), signal),
  usuario: (signal: AbortSignal) => consultar<Usuario>('me/', signal),
  permissoes: (signal: AbortSignal) => consultar<Permissoes>('me/permissoes/', signal),
  indicadores: (signal: AbortSignal) => consultar<Indicadores>('gerencial/indicadores/', signal),
  produtos: (pagina: number, baixo: boolean, signal: AbortSignal, filtros: Record<string, string> = {}) => {
    const parametros = new URLSearchParams({ page: String(pagina) })
    for (const [campo, valor] of Object.entries(filtros)) if (valor) parametros.set(campo, valor)
    if (baixo) parametros.set('estoque_baixo', '1')
    return consultar<Pagina<Produto>>('produtos/?' + parametros, signal)
  },
  produto: (id: number, signal: AbortSignal) => consultar<ProdutoDetalhe>('produtos/' + id + '/', signal),
  salvarProduto: (dados: FormData | { ativo: boolean }, id?: number) => gravar<Produto>(
    id ? 'produtos/' + id + '/' : 'produtos/', id ? 'PATCH' : 'POST', dados),
  categorias: (pagina: number, busca: string, signal: AbortSignal) => consultar<Pagina<Categoria>>(
    'categorias/?' + new URLSearchParams({ page: String(pagina), q: busca }), signal),
  salvarCategoria: (dados: { nome: string; descricao: string }, id?: number) => gravar<Categoria>(
    id ? 'categorias/' + id + '/' : 'categorias/', id ? 'PATCH' : 'POST', dados),
  saldos: (pagina: number, q: string, baixo: boolean, signal: AbortSignal) => consultar<Pagina<Saldo>>(
    (baixo ? 'estoque/baixo/' : 'estoque/') + '?' + new URLSearchParams({ page: String(pagina), q }), signal),
  movimentos: (pagina: number, filtros: Record<string, string>, signal: AbortSignal) => {
    const parametros = new URLSearchParams({ page: String(pagina) })
    for (const [nome, valor] of Object.entries(filtros)) if (valor) parametros.set(nome, valor)
    return consultar<Pagina<Movimento>>('estoque/movimentacoes/?' + parametros, signal)
  },
  movimentar: (tipo: OperacaoEstoque, dados: {
    produto_id: number; quantidade: number; motivo: string; chave: string
  }) => gravar<Movimento>('estoque/' + tipo + '/', 'POST', dados),
  pedidos: (pagina: number, filtros: Record<string, string>, signal: AbortSignal) => consultar<Pagina<Pedido>>(
    'pedidos/?' + new URLSearchParams({ ...filtros, page: String(pagina) }), signal),
  indicadoresPedidos: (filtros: Record<string, string>, signal: AbortSignal) => consultar<IndicadoresPedidos>(
    'pedidos/indicadores/?' + new URLSearchParams(filtros), signal),
  pedido: (id: string, signal: AbortSignal) => consultar<PedidoDetalhe>('pedidos/' + id + '/', signal),
  itensPedido: (id: string, pagina: number, signal: AbortSignal) =>
    consultar<Pagina<ItemPedido>>('pedidos/' + id + '/itens/?page=' + pagina, signal),
  historicoPedido: (id: string, pagina: number, signal: AbortSignal) =>
    consultar<Pagina<EventoPedido>>('pedidos/' + id + '/historico/?page=' + pagina, signal),
  estoquePedido: (id: string, pagina: number, signal: AbortSignal) =>
    consultar<Pagina<Movimento>>('pedidos/' + id + '/estoque/?page=' + pagina, signal),
  cancelarPedido: (id: string, motivo: string) => gravar<{ alterado: boolean }>(
    'pedidos/' + id + '/cancelar/', 'POST', { motivo }),
  exportarPedidos: async (filtros: Record<string, string>) =>
    (await respostaApi('pedidos/exportar/?' + new URLSearchParams(filtros))).blob(),
}
