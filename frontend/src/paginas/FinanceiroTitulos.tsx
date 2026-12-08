import { useCallback, useState } from 'react'
import { Paginacao, useConsulta } from '../componentes/Consulta'
import { apiFinanceiro, mensagemErro } from '../servicos/api'
import type { Natureza, OrigemOpcao, TituloFinanceiro } from '../tipos/financeiro'
import type { Permissoes } from '../tipos/painel'
import {
  dia, EnviarFinanceiro, EstadoFinanceiro, FiltrosFinanceiros, FinanceiroTabela, moeda, naturezas,
  origens, rotaFinanceiro, SelecionarFinanceiro, texto, ValorFinanceiro,
} from './FinanceiroComponentes'

export function BotaoExportar({ modo, filtros }: { modo: 'titulos' | 'fluxo'; filtros: Record<string, string> }) {
  const [ocupado, setOcupado] = useState(false)
  const [mensagem, setMensagem] = useState<{ erro: boolean; texto: string }>()
  async function exportar() {
    setOcupado(true)
    setMensagem(undefined)
    try {
      const arquivo = await apiFinanceiro.exportar(modo, filtros)
      const url = URL.createObjectURL(arquivo)
      const link = document.createElement('a')
      link.href = url
      link.download = 'financeiro-' + modo + '.csv'
      link.click()
      setTimeout(() => URL.revokeObjectURL(url), 1000)
      setMensagem({ erro: false, texto: 'CSV preparado para download.' })
    } catch (erro) {
      setMensagem({ erro: true, texto: mensagemErro(erro) })
    } finally {
      setOcupado(false)
    }
  }
  return <div className="fin-acoes">
    <button type="button" disabled={ocupado} onClick={() => void exportar()}>{ocupado ? 'Exportando…' : 'Exportar CSV'}</button>
    {mensagem && <span role={mensagem.erro ? 'alert' : 'status'}>{mensagem.texto}</span>}
  </div>
}

function rotuloSituacao(titulo: TituloFinanceiro) {
  if (titulo.vencido) return 'Vencido'
  if (titulo.situacao === 'liquidado') return titulo.natureza === 'pagar' ? 'Pago' : 'Recebido'
  return titulo.situacao === 'pendente' ? 'Pendente' : 'Cancelado'
}

export function ListaTitulosFinanceiros({ natureza, permissoes }: { natureza: Natureza; permissoes: Permissoes }) {
  const [pagina, setPagina] = useState(1)
  const [filtros, setFiltros] = useState<Record<string, string>>({})
  const consulta = useConsulta(useCallback((signal: AbortSignal) =>
    apiFinanceiro.titulos(natureza, pagina, filtros, signal), [filtros, natureza, pagina]))
  const acesso = permissoes.financeiro
  const base = rotaFinanceiro + natureza + '/'
  return <section className="secao">
    <header className="barra-secao">
      <h2>Contas {naturezas[natureza].toLowerCase()}</h2>
      <div className="fin-acoes">
        {acesso.criar && <a className="botao" href={base + 'novo/'}>Cadastrar compromisso</a>}
        {natureza === 'receber' && acesso.criar && acesso.liquidar && permissoes.pedidos &&
          <a className="botao" href={base + 'pdv/'}>Registrar venda PDV</a>}
        {acesso.exportar && acesso.relatorios && <BotaoExportar modo="titulos" filtros={{ ...filtros, natureza }} />}
      </div>
    </header>
    <FiltrosFinanceiros modo="titulos" aplicar={dados => { setFiltros(dados); setPagina(1) }} />
    <EstadoFinanceiro consulta={consulta} vazio={consulta?.dados?.count === 0} />
    {consulta?.dados && consulta.dados.results.length > 0 && <>
      <FinanceiroTabela rotulo="Compromissos financeiros" colunas={['Descrição', 'Categoria', 'Origem', 'Vencimento', 'Valor', 'Situação']}>
        {consulta.dados.results.map(titulo => <tr key={titulo.id}>
          <th scope="row"><a href={base + titulo.id + '/'}>{titulo.descricao}</a></th>
          <td>{titulo.categoria}</td><td>{origens[titulo.origem]}</td><td>{dia(titulo.vencimento)}</td>
          <td>{moeda(titulo.valor)}</td><td className={titulo.vencido ? 'fin-vencido' : undefined}>{rotuloSituacao(titulo)}</td>
        </tr>)}
      </FinanceiroTabela>
      <Paginacao dados={consulta.dados} pagina={pagina} mudar={setPagina} />
    </>}
  </section>
}

function CategoriaTitulo({ natureza, titulo }: { natureza: Natureza; titulo?: TituloFinanceiro }) {
  const carregar = useCallback((pagina: number, q: string, signal: AbortSignal) =>
    apiFinanceiro.categorias(pagina, { q, natureza, ativa: '1' }, signal), [natureza])
  return <SelecionarFinanceiro nome="categoria_id" rotulo="Categoria financeira" carregar={carregar}
    exibir={item => item.nome} inicial={titulo ? { id: titulo.categoria_id, nome: titulo.categoria } : undefined} />
}

function ContaTitulo() {
  const carregar = useCallback((pagina: number, q: string, signal: AbortSignal) =>
    apiFinanceiro.contas(pagina, { q, ativa: '1' }, signal), [])
  return <SelecionarFinanceiro nome="conta_id" rotulo="Conta financeira" carregar={carregar}
    exibir={item => item.nome + (item.tipo === 'caixa' ? ' · Caixa' : ' · Bancária')} />
}

function Referencia({ tipo, opcional }: { tipo: 'pdv' | 'compra' | 'pedido' | 'fornecedor'; opcional?: boolean }) {
  const carregar = useCallback((pagina: number, numero: string, signal: AbortSignal) =>
    apiFinanceiro.origens(pagina, numero ? { tipo, numero } : { tipo }, signal), [tipo])
  const rotulos = { pdv: 'Venda do PDV', compra: 'Compra recebida', pedido: 'Pedido online', fornecedor: 'Fornecedor' }
  const exibir = (item: OrigemOpcao) => '#' + item.id + (item.nome ? ' · ' + item.nome : '') +
    (item.total ? ' · ' + moeda(item.total) : '') +
    (item.metodo_pagamento ? ' · ' + item.metodo_pagamento : '')
  return <SelecionarFinanceiro nome={tipo === 'pdv' ? 'pedido_id' : tipo + '_id'} rotulo={rotulos[tipo]}
    carregar={carregar} exibir={exibir} porId opcional={opcional} />
}

export function EditorTituloFinanceiro({ natureza, permissoes, titulo }: {
  natureza: Natureza; permissoes: Permissoes; titulo?: TituloFinanceiro
}) {
  const [origem, setOrigem] = useState<'manual' | 'compra' | 'pedido'>('manual')
  const manual = titulo ? titulo.origem === 'manual' : origem === 'manual'
  const base = rotaFinanceiro + natureza + '/'
  function preparar(campos: FormData) {
    const categoria = Number(campos.get('categoria_id'))
    const descricao = texto(campos, 'descricao')
    const competencia = texto(campos, 'competencia')
    const vencimento = texto(campos, 'vencimento')
    const dados: Record<string, string | number> = { descricao, competencia, vencimento }
    if (categoria !== titulo?.categoria_id) dados.categoria_id = categoria
    if (manual) dados.valor = texto(campos, 'valor')
    for (const campo of ['compra_id', 'pedido_id', 'fornecedor_id']) {
      if (campos.get(campo)) dados[campo] = Number(campos.get(campo))
    }
    return dados
  }
  return <section className="secao estado">
    <h2>{titulo ? 'Editar compromisso' : 'Cadastrar compromisso'}</h2>
    <EnviarFinanceiro preparar={preparar}
      gravar={dados => apiFinanceiro.salvarTitulo(natureza, dados, titulo?.id)}
      concluir={registro => { location.href = base + registro.id + '/' }} botao="Salvar compromisso">
      {!titulo && <label>Origem<select value={origem} onChange={evento => {
        const selecionada = evento.target.value
        setOrigem(selecionada === 'compra' || selecionada === 'pedido' ? selecionada : 'manual')
      }}>
        <option value="manual">Manual</option>
        {natureza === 'pagar' && permissoes.compras && permissoes.custos_compra &&
          <option value="compra">Compra recebida</option>}
        {natureza === 'receber' && permissoes.pedidos && <option value="pedido">Pedido online</option>}
      </select></label>}
      {!titulo && origem !== 'manual' && <Referencia key={origem} tipo={origem} />}
      {!titulo && origem === 'manual' && natureza === 'pagar' && permissoes.fornecedores && <Referencia tipo="fornecedor" opcional />}
      <label>Descrição<input name="descricao" required maxLength={200} defaultValue={titulo?.descricao} /></label>
      <CategoriaTitulo natureza={natureza} titulo={titulo} />
      {manual ? <ValorFinanceiro nome="valor" rotulo="Valor em R$" inicial={titulo?.valor} />
        : <p>Valor {titulo ? moeda(titulo.valor) : 'definido pelo total da origem'}.</p>}
      <div className="fin-campos">
        <label>Competência<input type="date" name="competencia" required defaultValue={titulo?.competencia} /></label>
        <label>Vencimento<input type="date" name="vencimento" required defaultValue={titulo?.vencimento} /></label>
      </div>
    </EnviarFinanceiro>
  </section>
}

export function RegistroFinanceiroPDV() {
  return <section className="secao estado">
    <h2>Registrar venda demonstrativa do PDV</h2>
    <p>Selecione uma venda com sessão de caixa. Dinheiro usa uma conta financeira do tipo caixa. Pix, débito e crédito usam uma conta bancária demonstrativa.</p>
    <EnviarFinanceiro preparar={campos => ({
      conta_id: Number(campos.get('conta_id')), pedido_id: Number(campos.get('pedido_id')),
      categoria_id: Number(campos.get('categoria_id')), motivo: texto(campos, 'motivo'),
    })} gravar={apiFinanceiro.registrarPDV} concluir={titulo => { location.href = rotaFinanceiro + 'receber/' + titulo.id + '/' }}
    botao="Registrar recebimento demonstrativo">
      <Referencia tipo="pdv" />
      <CategoriaTitulo natureza="receber" />
      <ContaTitulo />
      <label>Motivo<textarea name="motivo" required maxLength={300} /></label>
      <label className="filtro"><input type="checkbox" required /> Conferi a venda e a conta financeira.</label>
    </EnviarFinanceiro>
  </section>
}

export function HistoricoFinanceiro({ titulo }: { titulo?: number }) {
  const [pagina, setPagina] = useState(1)
  const [filtros, setFiltros] = useState<Record<string, string>>({})
  const consulta = useConsulta(useCallback((signal: AbortSignal) =>
    apiFinanceiro.historico(pagina, titulo ? { titulo: String(titulo), ...filtros } : filtros, signal),
  [pagina, filtros, titulo]))
  const rotulos = { cadastrado: 'Cadastro', editado: 'Edição', liquidado: 'Liquidação', cancelado: 'Cancelamento' }
  const campos: Record<string, string> = { descricao: 'Descrição', valor: 'Valor', competencia: 'Competência',
    vencimento: 'Vencimento', categoria_id: 'ID da categoria' }
  return <section className="secao">
    <div className="estado"><h2>Histórico {titulo ? 'do compromisso' : 'financeiro'}</h2></div>
    {!titulo && <FiltrosFinanceiros modo="historico" aplicar={dados => { setFiltros(dados); setPagina(1) }} />}
    <EstadoFinanceiro consulta={consulta} vazio={consulta?.dados?.count === 0} />
    {consulta?.dados && consulta.dados.results.length > 0 && <>
      <FinanceiroTabela rotulo="Histórico de operações" colunas={['Data e hora', 'Título', 'Operação', 'Responsável', 'Motivo e alterações']}>
        {consulta.dados.results.map(evento => <tr key={evento.id}>
          <td>{new Date(evento.criado_em).toLocaleString('pt-BR')}</td>
          <th scope="row"><a href={rotaFinanceiro + evento.natureza + '/' + evento.titulo_id + '/'}>#{evento.titulo_id}</a></th>
          <td>{rotulos[evento.tipo]}</td><td>Usuário #{evento.responsavel_id}</td>
          <td>{evento.motivo || '—'}{evento.alteracoes.depois && <details>
            <summary>Ver campos editados</summary><ul>{Object.entries(evento.alteracoes.depois).map(([campo, valor]) =>
              <li key={campo}>{campos[campo] ?? campo} · {String(evento.alteracoes.antes?.[campo] ?? '—')} → {String(valor)}</li>
            )}</ul></details>}</td>
        </tr>)}
      </FinanceiroTabela>
      <Paginacao dados={consulta.dados} pagina={pagina} mudar={setPagina} />
    </>}
  </section>
}

export function DetalheTituloFinanceiro({ id, natureza, permissoes }: {
  id: number; natureza: Natureza; permissoes: Permissoes
}) {
  const consulta = useConsulta(useCallback((signal: AbortSignal) => apiFinanceiro.titulo(natureza, id, signal), [natureza, id]))
  const [acao, setAcao] = useState<'editar' | 'liquidar' | 'cancelar'>()
  const titulo = consulta?.dados
  const acesso = permissoes.financeiro
  const base = rotaFinanceiro + natureza + '/'
  return <>
    <p className="fin-acoes"><a href={base}>Voltar à lista</a></p>
    <EstadoFinanceiro consulta={consulta} />
    {titulo && <>
      <section className="secao estado">
        <h2>#{titulo.id} · {titulo.descricao}</h2>
        <dl className="indicadores fin-detalhes">
          <div><dt>Valor</dt><dd>{moeda(titulo.valor)}</dd></div>
          <div><dt>Situação</dt><dd className={titulo.vencido ? 'fin-vencido' : undefined}>{rotuloSituacao(titulo)}</dd></div>
          <div><dt>Origem</dt><dd>{origens[titulo.origem]}{(titulo.compra_id || titulo.pedido_id)
            ? ' #' + (titulo.compra_id ?? titulo.pedido_id) : ''}</dd></div>
          <div><dt>Categoria</dt><dd>{titulo.categoria}</dd></div>
          <div><dt>Competência</dt><dd>{dia(titulo.competencia)}</dd></div>
          <div><dt>Vencimento</dt><dd>{dia(titulo.vencimento)}</dd></div>
          {titulo.fornecedor && <div><dt>Fornecedor</dt><dd>{titulo.fornecedor}</dd></div>}
          <div><dt>Cadastro</dt><dd>Usuário #{titulo.responsavel_id}</dd></div>
          {titulo.liquidacao && <div><dt>Liquidação</dt><dd>{dia(titulo.liquidacao.data)} · {titulo.liquidacao.conta}
            {' · '}Usuário #{titulo.liquidacao.responsavel_id}</dd></div>}
        </dl>
        {titulo.situacao === 'pendente' && !acao && <div className="fin-acoes">
          {acesso.editar && <button type="button" onClick={() => setAcao('editar')}>Editar</button>}
          {acesso.liquidar && <button type="button" onClick={() => setAcao('liquidar')}>Liquidar integralmente</button>}
          {acesso.cancelar && <button type="button" onClick={() => setAcao('cancelar')}>Cancelar compromisso</button>}
        </div>}
      </section>
      {acao && <p className="fin-acoes"><a href={base + id + '/'}>Voltar ao detalhe</a></p>}
      {acao === 'editar' && <EditorTituloFinanceiro natureza={natureza} titulo={titulo} permissoes={permissoes} />}
      {(acao === 'liquidar' || acao === 'cancelar') && <section className="secao estado">
        <h2>{acao === 'liquidar' ? 'Confirmar liquidação demonstrativa' : 'Confirmar cancelamento'}</h2>
        <EnviarFinanceiro preparar={campos => ({
          motivo: texto(campos, 'motivo'), ...(acao === 'liquidar' ? { conta_id: Number(campos.get('conta_id')) } : {}),
        })} gravar={dados => apiFinanceiro.encerrarTitulo(natureza, id, acao, dados)}
        concluir={() => { location.reload() }} botao={acao === 'liquidar' ? 'Confirmar liquidação' : 'Confirmar cancelamento'}>
          {acao === 'liquidar' && <ContaTitulo />}
          <label>Motivo<textarea name="motivo" maxLength={300} required /></label>
          <label className="filtro"><input type="checkbox" required /> Confirmo a operação de {moeda(titulo.valor)}.</label>
        </EnviarFinanceiro>
      </section>}
      <HistoricoFinanceiro titulo={id} />
    </>}
  </>
}
