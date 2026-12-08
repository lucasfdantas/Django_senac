import type { MetodoPDV } from './painel'

export type FinanceiroPermissoes = Record<
  'consultar' | 'gerenciar' | 'criar' | 'editar' | 'liquidar' | 'cancelar' | 'relatorios' | 'exportar', boolean
>
export type Natureza = 'pagar' | 'receber'
export type OrigemFinanceira = 'manual' | 'compra' | 'pedido' | 'pdv'
export type CadastroFinanceiro = 'categorias' | 'contas'
export type CategoriaFinanceira = { id: number; nome: string; natureza: Natureza; ativa: boolean }
export type ContaFinanceira = {
  id: number; nome: string; tipo: 'caixa' | 'bancaria'; saldo_inicial: string; inicio_em: string; ativa: boolean
}
export type TituloFinanceiro = {
  id: number; demonstrativo: true; descricao: string; natureza: Natureza; origem: OrigemFinanceira
  situacao: 'pendente' | 'liquidado' | 'cancelado'; categoria_id: number; categoria: string; valor: string
  competencia: string; vencimento: string; vencido: boolean; fornecedor: string | null; fornecedor_id: number | null
  compra_id: number | null; pedido_id: number | null; responsavel_id: number
  liquidacao: { data: string; conta_id: number; conta: string; responsavel_id: number } | null
}
export type OrigemOpcao = { id: number; nome?: string; total?: string; metodo_pagamento?: MetodoPDV }
export type IndicadoresFinanceiros = {
  demonstrativo: true; data_referencia: string; saldo_inicial: string; saldo: string; entradas: string; saidas: string
  a_pagar: string; a_receber: string; vencido_a_pagar: string; vencido_a_receber: string; saldo_projetado: string
  entradas_periodo: string; saidas_periodo: string; serie_diaria: { data: string; entradas: string; saidas: string }[]
}
export type PosicaoConta = Pick<ContaFinanceira, 'id' | 'nome' | 'tipo' | 'ativa' | 'saldo_inicial'> & {
  entradas: string; saidas: string; saldo: string
}
export type MovimentoFinanceiro = {
  id: number; titulo_id: number; descricao: string; natureza: Natureza; categoria: string; origem: OrigemFinanceira
  data: string; conta: string; valor: string; demonstrativo: true
}
export type EventoFinanceiro = {
  id: number; titulo_id: number; natureza: Natureza; tipo: 'cadastrado' | 'editado' | 'liquidado' | 'cancelado'
  motivo: string; responsavel_id: number; criado_em: string
  alteracoes: Partial<Record<'antes' | 'depois', Record<string, string | number>>>
}
