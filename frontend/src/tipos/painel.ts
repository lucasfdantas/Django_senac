export type Usuario = { nome: string }
export type Permissoes = {
  gerencial: boolean; produtos: boolean; categorias: boolean
  criar_produto: boolean; editar_produto: boolean
  criar_categoria: boolean; editar_categoria: boolean
  estoque: boolean; historico_estoque: boolean; movimentar_estoque: boolean
  pedidos: boolean; cancelar_pedidos: boolean; historico_pedidos: boolean; exportar_pedidos: boolean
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

export type StatusPedido = 'pendente' | 'pago' | 'cancelado'
export type Pedido = {
  id: number; created_at: string; quantidade_itens: number; total: string
  status: StatusPedido; metodo_pagamento: string | null; pagamento_confirmado: boolean
}
export type PedidoDetalhe = Pedido & { cliente_id: number | null }
export type ItemPedido = { id: number; nome: string; quantidade: number; preco: string; subtotal: string }
export type EventoPedido = {
  id: number; anterior: StatusPedido | ''; novo: StatusPedido; responsavel: number | null
  motivo: string; criado_em: string
}
export type IndicadoresPedidos = {
  total_pedidos: number; pendentes: number; cancelados: number; valor_pedidos: string
  valor_pendente: string; valor_cancelado: string; pagos_confirmados: number | null; valor_confirmado: string | null
}

export type Pagina<T> = {
  count: number
  next: string | null
  previous: string | null
  results: T[]
}
