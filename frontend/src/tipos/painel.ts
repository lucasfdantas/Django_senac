export type Usuario = { nome: string }
export type Permissoes = {
  gerencial: boolean; produtos: boolean; categorias: boolean
  criar_produto: boolean; editar_produto: boolean
  criar_categoria: boolean; editar_categoria: boolean
  estoque: boolean; historico_estoque: boolean; movimentar_estoque: boolean
}

export type Indicadores = {
  total_produtos: number
  produtos_ativos: number
  produtos_inativos: number
  estoque_baixo: number
  pedidos_por_status: [situacao: string, quantidade: number][]
}

export type Produto = {
  id: number
  sku: string
  nome: string
  categoria: string
  preco_venda: string
  estoque: number
  estoque_minimo: number
  ativo: boolean
  estoque_baixo: boolean
  descricao: string
  imagem: string | null
}

export type ProdutoDetalhe = Produto & { categoria_id: number }
export type Categoria = { id: number; nome: string; descricao: string }

export type Saldo = Pick<Produto, 'id' | 'nome' | 'sku' | 'ativo' | 'estoque' | 'estoque_minimo'>
export type OperacaoEstoque = 'entradas' | 'saidas' | 'ajustes'
export type Movimento = {
  id: number; produto: number; produto_nome: string; tipo_nome: string; quantidade: number
  saldo_anterior: number; saldo_posterior: number; responsavel: number | null
  motivo: string; pedido: number | null; criado_em: string
}

export type Pagina<T> = {
  count: number
  next: string | null
  previous: string | null
  results: T[]
}
