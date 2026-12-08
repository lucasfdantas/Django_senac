import { useCallback, useEffect, useRef, useState, type FormEvent, type ReactNode } from 'react'
import { Paginacao, useConsulta } from '../componentes/Consulta'
import { ErroApi, mensagemErro } from '../servicos/api'
import type { Pagina } from '../tipos/painel'

export const rotaFinanceiro = '/gestao/financeiro/'
export const origens = { manual: 'Manual', compra: 'Compra recebida', pedido: 'Pedido online', pdv: 'PDV' } as const
export const naturezas = { pagar: 'A pagar', receber: 'A receber' } as const
const reais = new Intl.NumberFormat('pt-BR', { style: 'currency', currency: 'BRL' })
export function moeda(valor: string) {
  const negativo = valor.startsWith('-')
  const [parteInteira, centavos = '00'] = (negativo ? valor.slice(1) : valor).split('.')
  const inteiro = BigInt(parteInteira)
  const comSinal = negativo ? (inteiro === 0n ? -0 : -inteiro) : inteiro
  return reais.formatToParts(comSinal).map(parte => parte.type === 'fraction' ? centavos : parte.value).join('')
}
export const dia = (valor: string) => valor.split('-').reverse().join('/')
export const texto = (campos: FormData, nome: string) => String(campos.get(nome) ?? '').trim()

export function FinanceiroTabela({ colunas, children, rotulo }: {
  colunas: string[]; children: ReactNode; rotulo: string
}) {
  return <div className="tabela-scroll" role="region" aria-label={rotulo} tabIndex={0}>
    <table><thead><tr>{colunas.map(coluna => <th scope="col" key={coluna}>{coluna}</th>)}</tr></thead>
      <tbody>{children}</tbody></table>
  </div>
}

export function EnviarFinanceiro<R>({ preparar, gravar, concluir, botao, children, comChave = true }: {
  preparar: (dados: FormData) => object
  gravar: (dados: object) => Promise<R>
  concluir: (resultado: R) => void
  botao: string
  children: ReactNode
  comChave?: boolean
}) {
  const [ocupado, setOcupado] = useState(false)
  const [incerto, setIncerto] = useState(false)
  const [erro, setErro] = useState('')
  const operacao = useRef<object>(null)
  const bloqueado = useRef(false)

  useEffect(() => {
    if (!ocupado && !incerto) return
    const proteger = (evento: BeforeUnloadEvent) => evento.preventDefault()
    window.addEventListener('beforeunload', proteger)
    return () => window.removeEventListener('beforeunload', proteger)
  }, [ocupado, incerto])

  async function enviar(evento: FormEvent<HTMLFormElement>) {
    evento.preventDefault()
    if (bloqueado.current) return
    bloqueado.current = true
    setErro('')
    setOcupado(true)
    try {
      if (!operacao.current) {
        const corpo = preparar(new FormData(evento.currentTarget))
        operacao.current = comChave ? { ...corpo, chave: crypto.randomUUID() } : corpo
      }
      const resposta = await gravar(operacao.current)
      operacao.current = null
      setIncerto(false)
      concluir(resposta)
    } catch (falha) {
      const manter = comChave && operacao.current !== null &&
        (!(falha instanceof ErroApi) || falha.status >= 500 ||
          ['financeiro_ocupado', 'registro_concorrente'].includes(falha.codigo ?? ''))
      if (!manter) operacao.current = null
      setIncerto(manter)
      setErro(mensagemErro(falha) + (manter ? ' Reenvie a mesma operação nesta aba.' : ''))
    } finally {
      bloqueado.current = false
      setOcupado(false)
    }
  }

  return <form className="fin-formulario" onSubmit={enviar}>
    <fieldset disabled={ocupado || incerto}>{children}</fieldset>
    <button className="botao" disabled={ocupado}>{incerto ? 'Reenviar operação' : botao}</button>
    {erro && <p role="alert">{erro}</p>}
  </form>
}

export function SelecionarFinanceiro<T extends { id: number }>({ nome, rotulo, carregar, exibir, porId, opcional, inicial }: {
  nome: string; rotulo: string; carregar: (pagina: number, busca: string, signal: AbortSignal) => Promise<Pagina<T>>
  exibir: (item: T) => string; porId?: boolean; opcional?: boolean; inicial?: { id: number; nome: string }
}) {
  const [pagina, setPagina] = useState(1)
  const [busca, setBusca] = useState('')
  const [escolha, setEscolha] = useState(inicial)
  const consulta = useConsulta(useCallback((signal: AbortSignal) => carregar(pagina, busca, signal), [pagina, busca, carregar]))
  const opcoes = consulta?.dados?.results ?? []
  return <div className="fin-seletor">
    <label>{porId ? 'Filtrar por ID' : 'Buscar'} · {rotulo}
      <input type={porId ? 'number' : 'search'} min={porId ? 1 : undefined} maxLength={100} value={busca}
        onChange={evento => { setBusca(evento.target.value); setPagina(1) }} />
    </label>
    <label>{rotulo}<select name={nome} required={!opcional} value={escolha?.id ?? ''}
      onChange={evento => {
        const item = opcoes.find(opcao => opcao.id === Number(evento.target.value))
        setEscolha(item ? { id: item.id, nome: exibir(item) } : undefined)
      }}>
      <option value="">{opcional ? 'Nenhum vínculo' : 'Selecione'}</option>
      {escolha && !opcoes.some(item => item.id === escolha.id) && <option value={escolha.id}>{escolha.nome}</option>}
      {opcoes.map(item => <option key={item.id} value={item.id}>{exibir(item)}</option>)}
    </select></label>
    {!consulta && <small role="status">Carregando opções…</small>}
    {consulta?.erro && <small role="alert">{consulta.erro}</small>}
    {consulta?.dados && <>
      {consulta.dados.count === 0 && <small>Nenhuma opção encontrada.</small>}
      <Paginacao dados={consulta.dados} pagina={pagina} mudar={setPagina} />
    </>}
  </div>
}

export function ValorFinanceiro({ rotulo, nome, inicial, zero }: {
  rotulo: string; nome: string; inicial?: string; zero?: boolean
}) {
  return <label>{rotulo}<input name={nome} type="number" inputMode="decimal" required step="0.01"
    min={zero ? '0' : '0.01'} max="9999999999999.99" defaultValue={inicial} /></label>
}

export function EstadoFinanceiro({ consulta, vazio }: { consulta?: { erro?: string }; vazio?: boolean }) {
  if (!consulta) return <p className="estado" role="status">Carregando…</p>
  if (consulta.erro) return <p className="estado" role="alert">{consulta.erro}</p>
  return vazio ? <p className="estado">Nenhum registro encontrado.</p> : null
}

export function FiltrosFinanceiros({ modo, aplicar }: {
  modo: 'titulos' | 'fluxo' | 'historico'; aplicar: (filtros: Record<string, string>) => void
}) {
  return <form className="barra-secao filtros-cadastro" onSubmit={evento => {
    evento.preventDefault()
    const campos = [...new FormData(evento.currentTarget)].map(([nome, valor]) => [nome, String(valor).trim()] as const)
    aplicar(Object.fromEntries(campos.filter(([, valor]) => valor)))
  }}>
    {modo === 'titulos' && <>
      <label>Buscar descrição ou fornecedor<input name="q" type="search" maxLength={200} /></label>
      <label>Situação<select name="situacao"><option value="">Todas</option><option value="pendente">Pendente</option>
        <option value="vencido">Vencido</option><option value="liquidado">Liquidado</option>
        <option value="cancelado">Cancelado</option></select></label>
      <label>Data de referência<select name="referencia"><option value="vencimento">Vencimento</option>
        <option value="competencia">Competência</option><option value="liquidacao">Liquidação</option></select></label>
    </>}
    <label>Origem<select name="origem"><option value="">Todas</option>{Object.entries(origens).map(([valor, label]) =>
      <option key={valor} value={valor}>{label}</option>)}</select></label>
    <label>ID da categoria<input name="categoria" type="number" min="1" /></label>
    {modo === 'fluxo' && <label>ID da conta financeira<input name="conta" type="number" min="1" /></label>}
    {modo === 'historico' && <label>Evento<select name="tipo"><option value="">Todos</option>
      <option value="cadastrado">Cadastro</option><option value="editado">Edição</option>
      <option value="liquidado">Liquidação</option><option value="cancelado">Cancelamento</option></select></label>}
    {modo !== 'titulos' && <label>Natureza<select name="natureza"><option value="">Todas</option>
      <option value="pagar">A pagar</option><option value="receber">A receber</option></select></label>}
    <label>Início<input name="inicio" type="date" /></label>
    <label>Fim<input name="fim" type="date" /></label>
    <button type="submit">Aplicar filtros</button>
  </form>
}
