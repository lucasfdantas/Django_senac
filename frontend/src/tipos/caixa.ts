import type { MetodoPDV } from './painel'

export type PermissoesCaixa = Record<
  'gerenciar' | 'abrir' | 'proprio' | 'outros' | 'sangria' | 'suprimento' | 'fechar' | 'divergencias' | 'relatorios',
  boolean
>

export type CadastroCaixa = { nome: string; descricao: string; ativo: boolean }
export type Caixa = CadastroCaixa & { id: number; criado_em: string; atualizado_em: string }

export type SessaoCaixa = {
  id: number
  caixa_id: number
  caixa: string
  operador_id: number
  operador: string
  situacao: 'aberta' | 'encerrada'
  aberta_em: string
  fechada_em: string | null
  fechada_por: string | null
  saldo_inicial: string
  valor_contado: string | null
  saldo_esperado?: string | null
  divergencia?: string | null
  justificativa?: string
}

export type ResumoCaixa = {
  sessao: SessaoCaixa
  quantidade_vendas: number
  vendas: Record<MetodoPDV, string>
  suprimentos: string
  sangrias: string
  saldo_fisico_esperado?: string
}

export type MovimentoCaixa = {
  id: number
  tipo: 'venda' | 'sangria' | 'suprimento'
  valor: string
  motivo: string
  responsavel: string
  criado_em: string
  venda_id: number | null
}
