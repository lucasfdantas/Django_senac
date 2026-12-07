import { useCallback, useState, type FormEvent } from 'react'
import { Paginacao, useConsulta } from '../componentes/Consulta'
import { api, mensagemErro } from '../servicos/api'
import type { CompraDetalhe, OperacaoCompra, Permissoes, SituacaoCompra } from '../tipos/painel'
import { EditorCompra } from './EditorCompra'

const situacoes: Record<SituacaoCompra, string> = {
  rascunho: 'Rascunho', aguardando: 'Aguardando recebimento', recebida: 'Recebida', cancelada: 'Cancelada',
}
const operacoes: Record<string, string> = {
  criar: 'Criação', editar: 'Edição', confirmar: 'Confirmação', receber: 'Recebimento', cancelar: 'Cancelamento',
}
const moeda = new Intl.NumberFormat('pt-BR', { style: 'currency', currency: 'BRL' })
const valor = (quantia?: string) => quantia === undefined ? '—' : moeda.format(Number(quantia))
const data = (iso: string) => new Date(iso + 'T00:00:00').toLocaleDateString('pt-BR')

export function ListaCompras({ permissoes }: { permissoes: Permissoes }) {
  const [pagina, paginar] = useState(1)
  const [filtros, setFiltros] = useState<Record<string, string>>({})
  const [criando, setCriando] = useState(false)
  const lista = useConsulta(useCallback((signal: AbortSignal) => api.compras(pagina, filtros, signal), [pagina, filtros]))
  const indicadores = useConsulta(useCallback((signal: AbortSignal) => api.indicadoresCompras(filtros, signal), [filtros]))

  function filtrar(evento: FormEvent<HTMLFormElement>) {
    evento.preventDefault()
    const dados = new FormData(evento.currentTarget)
    setFiltros(Object.fromEntries([...dados].filter(([, item]) => item).map(([campo, item]) => [campo, String(item)])))
    paginar(1)
  }

  return <>
    <form className="secao barra-secao filtros-cadastro" onSubmit={filtrar}>
      <label>Código do fornecedor<input name="fornecedor" type="number" min={1} step={1} /></label>
      <label>Situação<select name="situacao"><option value="">Todas</option>
        {Object.entries(situacoes).map(([codigo, nome]) => <option key={codigo} value={codigo}>{nome}</option>)}
      </select></label>
      <label>De<input type="date" name="inicio" /></label>
      <label>Até<input type="date" name="fim" /></label>
      <button>Filtrar</button>
      {permissoes.criar_compra && <button type="button" onClick={() => setCriando(true)}>Nova compra</button>}
    </form>
    {criando && <EditorCompra fechar={() => setCriando(false)}
      salvo={compra => { window.location.assign('/gestao/compras/' + compra.id + '/') }} />}
    <section className="secao" aria-label="Indicadores de compras">
      <h2>Indicadores</h2>
      {!indicadores && <p role="status">Carregando indicadores.</p>}
      {indicadores?.erro && <p role="alert">{indicadores.erro}</p>}
      {indicadores?.dados && <div className="indicadores">
        {indicadores.dados.fornecedores_ativos !== undefined &&
          <div className="indicador"><h3>Fornecedores ativos</h3><p>{indicadores.dados.fornecedores_ativos}</p></div>}
        {indicadores.dados.situacoes.map(item => <div className="indicador" key={item.situacao}>
          <h3>{situacoes[item.situacao]}</h3><p>{item.quantidade} compras</p>
          {item.total !== undefined && <p>Valor das ordens {valor(item.total)}</p>}
        </div>)}
      </div>}
      {indicadores?.dados && permissoes.custos_compra && <p>Os valores representam ordens de compra. Pagamentos não são registrados neste módulo.</p>}
    </section>
    <section className="secao" aria-label="Compras">
      {!lista && <p className="estado" role="status">Carregando compras.</p>}
      {lista?.erro && <p className="estado" role="alert">{lista.erro}</p>}
      {lista?.dados && (lista.dados.results.length ? <>
        <div className="tabela-scroll" tabIndex={0} role="region" aria-label="Tabela de compras"><table>
          <thead><tr><th scope="col">Compra</th><th scope="col">Fornecedor</th><th scope="col">Data</th>
            <th scope="col">Situação</th>{permissoes.custos_compra && <th scope="col">Total</th>}</tr></thead>
          <tbody>{lista.dados.results.map(compra => <tr key={compra.id}>
            <th scope="row"><a href={'/gestao/compras/' + compra.id + '/'}>Compra #{compra.id}</a></th>
            <td>{compra.fornecedor_nome} (#{compra.fornecedor_id})</td>
            <td>{data(compra.data)}</td><td>{situacoes[compra.situacao]}</td>
            {permissoes.custos_compra && <td>{valor(compra.total)}</td>}
          </tr>)}</tbody>
        </table></div>
        <Paginacao dados={lista.dados} pagina={pagina} mudar={paginar} />
      </> : <p className="estado">Nenhuma compra encontrada.</p>)}
    </section>
  </>
}

export function DetalheCompra({ id, permissoes }: { id: string; permissoes: Permissoes }) {
  const [revisao, atualizar] = useState(0)
  const [editando, setEditando] = useState(false)
  const [cancelando, setCancelando] = useState(false)
  const [ocupado, setOcupado] = useState(false)
  const [mensagem, setMensagem] = useState('')
  const [erro, setErro] = useState('')
  const consulta = useConsulta(useCallback((signal: AbortSignal) => api.compra(id, signal), [id, revisao]))
  const compra = consulta?.dados

  async function transicionar(acao: OperacaoCompra, motivo = '') {
    const confirmacao = {
      confirmar: 'Confirmar esta ordem de compra?',
      receber: 'Confirmar o recebimento integral e registrar as entradas em estoque?',
      cancelar: 'Cancelar esta compra?',
    }
    if (ocupado || !window.confirm(confirmacao[acao])) return
    setOcupado(true)
    setMensagem('')
    setErro('')
    try {
      const resposta = await api.transicaoCompra(id, acao, motivo)
      setMensagem(resposta.alterada ? 'Operação registrada.' : 'Operação já registrada.')
      setCancelando(false)
      setEditando(false)
      atualizar(n => n + 1)
    } catch (falha) {
      setErro(mensagemErro(falha))
    } finally {
      setOcupado(false)
    }
  }

  return <>
    <a href="/gestao/compras/">Voltar às compras</a>
    {mensagem && <p role="status">{mensagem}</p>}
    {erro && <p role="alert">{erro}</p>}
    {!consulta && <p role="status">Carregando compra.</p>}
    {consulta?.erro && <p role="alert">{consulta.erro}</p>}
    {compra && <>
      <ResumoCompra compra={compra} mostrarCustos={permissoes.custos_compra} />
      <div className="acoes-cadastro">
        {compra.situacao === 'rascunho' && permissoes.editar_compra &&
          <button disabled={ocupado} onClick={() => { setCancelando(false); setEditando(true) }}>Editar rascunho</button>}
        {compra.situacao === 'rascunho' && permissoes.confirmar_compra &&
          <button disabled={ocupado || editando} onClick={() => void transicionar('confirmar')}>Confirmar ordem</button>}
        {compra.situacao === 'aguardando' && permissoes.receber_compra &&
          <button disabled={ocupado} onClick={() => void transicionar('receber')}>Confirmar recebimento integral</button>}
        {['rascunho', 'aguardando'].includes(compra.situacao) && permissoes.cancelar_compra &&
          <button disabled={ocupado || editando} onClick={() => setCancelando(true)}>Cancelar compra</button>}
      </div>
      {ocupado && <p role="status">Registrando operação.</p>}
      {editando && <EditorCompra compra={compra} fechar={() => setEditando(false)} salvo={() => {
        setEditando(false)
        setMensagem('Rascunho salvo.')
        atualizar(n => n + 1)
      }} />}
      {cancelando && <form className="secao editor-cadastro" onSubmit={evento => {
        evento.preventDefault()
        const motivo = String(new FormData(evento.currentTarget).get('motivo')).trim()
        if (motivo) void transicionar('cancelar', motivo)
        else setErro('Informe o motivo do cancelamento.')
      }}>
        <h2>Cancelar compra</h2>
        <label>Motivo<textarea required name="motivo" maxLength={300} disabled={ocupado} /></label>
        <button disabled={ocupado}>Confirmar cancelamento</button>
        <button type="button" disabled={ocupado} onClick={() => setCancelando(false)}>Fechar</button>
      </form>}
      <HistoricoCompra id={id} revisao={revisao} />
    </>}
  </>
}

function ResumoCompra({ compra, mostrarCustos }: { compra: CompraDetalhe; mostrarCustos: boolean }) {
  return <section className="secao" aria-label="Dados da compra">
    <h2>Compra #{compra.id}</h2>
    <p>{compra.fornecedor_nome} · {data(compra.data)} · {situacoes[compra.situacao]}</p>
    <p>Responsável pelo cadastro #{compra.responsavel_id}</p>
    {compra.referencia && <p>Referência {compra.referencia}</p>}
    {compra.observacoes && <p>{compra.observacoes}</p>}
    {mostrarCustos && <p><strong>Total {valor(compra.total)}</strong></p>}
    <div className="tabela-scroll" tabIndex={0} role="region" aria-label="Itens da compra"><table>
      <thead><tr><th scope="col">Produto</th><th scope="col">Quantidade</th>
        {mostrarCustos && <><th scope="col">Custo unitário</th><th scope="col">Subtotal</th></>}
        <th scope="col">Movimentação</th></tr></thead>
      <tbody>{compra.itens.map(item => <tr key={item.id}>
        <th scope="row">{item.produto_nome}</th><td>{item.quantidade}</td>
        {mostrarCustos && <><td>{valor(item.custo_unitario)}</td><td>{valor(item.subtotal)}</td></>}
        <td>{item.movimento_id ? '#' + item.movimento_id : '—'}</td>
      </tr>)}</tbody>
    </table></div>
  </section>
}

function HistoricoCompra({ id, revisao }: { id: string; revisao: number }) {
  const [pagina, paginar] = useState(1)
  const historico = useConsulta(useCallback((signal: AbortSignal) => api.historicoCompra(id, pagina, signal),
    [id, pagina, revisao]))
  return <section className="secao">
    <h2>Histórico de operações</h2>
    {!historico && <p role="status">Carregando histórico.</p>}
    {historico?.erro && <p role="alert">{historico.erro}</p>}
    {historico?.dados && (historico.dados.results.length ? <>
      <ol>{historico.dados.results.map(evento => <li key={evento.id}>
        <strong>{operacoes[evento.operacao] ?? evento.operacao}</strong>
        {' · '}{new Date(evento.criado_em).toLocaleString('pt-BR')}
        {' · Responsável #'}{evento.responsavel_id}
        {' · '}{evento.anterior ? situacoes[evento.anterior] + ' → ' : ''}{situacoes[evento.nova]}
        {evento.motivo && <p>{evento.motivo}</p>}
      </li>)}</ol>
      <Paginacao dados={historico.dados} pagina={pagina} mudar={paginar} />
    </> : <p>Nenhuma operação registrada.</p>)}
  </section>
}
