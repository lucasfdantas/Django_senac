export type Usuario = { nome: string }
import type { PermissoesCaixa } from './caixa'
import type { FinanceiroPermissoes } from './financeiro'

export type Permissoes = {
  caixa: PermissoesCaixa
  financeiro: FinanceiroPermissoes
  pdv: boolean
  gerencial: boolean; produtos: boolean; categorias: boolean
  criar_produto: boolean; editar_produto: boolean
  criar_categoria: boolean; editar_categoria: boolean
  estoque: boolean; historico_estoque: boolean; movimentar_estoque: boolean
  pedidos: boolean; cancelar_pedidos: boolean; historico_pedidos: boolean; exportar_pedidos: boolean
  fornecedores: boolean; criar_fornecedor: boolean; editar_fornecedor: boolean
  compras: boolean; custos_compra: boolean; criar_compra: boolean; editar_compra: boolean
  confirmar_compra: boolean; receber_compra: boolean; cancelar_compra: boolean
}

export type Fornecedor = { id: number; nome: string; fantasia: string; ativo: boolean }
export type DadosFornecedor = Omit<Fornecedor, 'id'> & {
  documento: string; email: string; telefone: string; endereco: string; observacoes: string
}
export type SituacaoCompra = 'rascunho' | 'aguardando' | 'recebida' | 'cancelada'
export type OperacaoCompra = 'confirmar' | 'receber' | 'cancelar'
export type Compra = {
  id: number; fornecedor_id: number; fornecedor_nome: string; data: string; situacao: SituacaoCompra; total?: string
}
export type ItemCompra = {
  id: number; produto_id: number; produto_nome: string; quantidade: number
  custo_unitario?: string; subtotal?: string; movimento_id: number | null
}
export type CompraDetalhe = Compra & { responsavel_id: number; referencia: string; observacoes: string; itens: ItemCompra[] }
export type DadosCompra = {
  fornecedor_id: number; data: string; referencia: string; observacoes: string
  itens: { produto_id: number; quantidade: number; custo_unitario: string }[]
}
export type EventoCompra = {
  id: number; operacao: string; anterior: SituacaoCompra | ''; nova: SituacaoCompra
  responsavel_id: number; motivo: string; criado_em: string
}
export type IndicadoresCompra = {
  fornecedores_ativos?: number
  situacoes: { situacao: SituacaoCompra; quantidade: number; total?: string }[]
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

export type StatusPedido = 'pendente' | 'pago' | 'cancelado' | 'registrado_pdv'

export type ProdutoPDV = Pick<Produto, 'id' | 'nome' | 'sku' | 'preco_venda' | 'estoque' | 'imagem'>
export type MetodoPDV = 'pix' | 'debito' | 'cartao' | 'dinheiro'
export type VendaPDV = {
  chave: string
  metodo: MetodoPDV
  sessao_id: number
  valor_recebido: string | null
  total_exibido: string
  itens: { produto: number; quantidade: number }[]
}
export type VendaRegistrada = { id: number; total: string; metodo: MetodoPDV; troco: string | null }
export type Pedido = {
  id: number; created_at: string; quantidade_itens: number; total: string
  status: StatusPedido; metodo_pagamento: string | null; pagamento_confirmado: boolean; pdv_anterior_ao_caixa: boolean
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
