import { useCallback, useState, type FormEvent, type ReactNode } from 'react'
import { Paginacao, useConsulta } from '../componentes/Consulta'
import { api, ErroApi, mensagemErro } from '../servicos/api'
import type { Pagina, Pedido, Permissoes, StatusPedido } from '../tipos/painel'

const situacoes: Record<StatusPedido, string> = {
  pendente: 'Pendente', pago: 'Pago no cadastro legado', cancelado: 'Cancelado', registrado_pdv: 'Registrado no PDV',
}
const metodos: Record<string, string> = { pix: 'Pix', cartao: 'Crédito', boleto: 'Boleto', debito: 'Débito', dinheiro: 'Dinheiro' }
const reais = new Intl.NumberFormat('pt-BR', { style: 'currency', currency: 'BRL' })
const moeda = (valor: string) => reais.format(Number(valor))
const data = (valor: string) => new Date(valor).toLocaleString('pt-BR')
const metodo = (pedido: Pedido) => metodos[pedido.metodo_pagamento ?? ''] ?? 'Não informado'

function Falha({ erro, status }: { erro: string; status?: number }) {
  return <p className="estado" role="alert">{erro}{(status === 401 || status === 403) && <>
    {' '}<a href={'/login/?confirmar_mfa=1&next=' + encodeURIComponent(location.pathname)}>Entrar novamente</a>
  </>}</p>
}

export function ListaPedidos({ permissoes }: { permissoes: Permissoes }) {
  const [pagina, paginar] = useState(1)
  const [filtros, filtrar] = useState<Record<string, string>>({})
  const [exportando, setExportando] = useState(false)
  const [erroExportacao, setErroExportacao] = useState<{ erro: string; status?: number }>()
  const [mensagem, setMensagem] = useState('')
  const consulta = useConsulta(useCallback((signal: AbortSignal) =>
    api.pedidos(pagina, filtros, signal), [pagina, filtros]))
  const indicadores = useConsulta(useCallback((signal: AbortSignal) =>
    api.indicadoresPedidos(filtros, signal), [filtros]))
  const resumo = indicadores?.dados

  async function exportar() {
    setExportando(true)
    setErroExportacao(undefined)
    setMensagem('')
    try {
      const arquivo = await api.exportarPedidos(filtros)
      const url = URL.createObjectURL(arquivo)
      const link = document.createElement('a')
      link.href = url
      link.download = 'pedidos.csv'
      link.click()
      setTimeout(() => URL.revokeObjectURL(url), 1000)
      setMensagem('Relatório CSV gerado.')
    } catch (erro) {
      setErroExportacao({ erro: mensagemErro(erro), status: erro instanceof ErroApi ? erro.status : undefined })
    } finally {
      setExportando(false)
    }
  }

  return <>
    <form className="filtros-cadastro barra-secao secao" onSubmit={evento => {
      evento.preventDefault()
      const campos = new FormData(evento.currentTarget)
      filtrar(Object.fromEntries([...campos].flatMap(([k, v]) => String(v).trim() ? [[k, String(v).trim()]] : [])))
      paginar(1)
    }}>
      <label>Número<input name="numero" type="search" inputMode="numeric" pattern="[0-9]+" maxLength={19} /></label>
      <label>Situação<select name="status"><option value="">Todas</option>
        {Object.entries(situacoes).map(([key, nome]) => <option value={key} key={key}>{nome}</option>)}</select></label>
      <label>Método<select name="metodo"><option value="">Todos</option><option value="sem_metodo">Sem método</option>
        {Object.entries(metodos).map(([key, nome]) => <option value={key} key={key}>{nome}</option>)}</select></label>
      <label>De<input name="inicio" type="date" /></label>
      <label>Até<input name="fim" type="date" /></label>
      <label>Ordenar<select name="ordem"><option value="-data">Mais recentes</option><option value="data">Mais antigos</option>
        <option value="-valor">Maior valor</option><option value="valor">Menor valor</option></select></label>
      <button>Aplicar filtros</button>
      {permissoes.exportar_pedidos && <button type="button" disabled={exportando} onClick={() => void exportar()}>
        {exportando ? 'Exportando' : 'Exportar CSV'}</button>}
    </form>
    {erroExportacao && <Falha {...erroExportacao} />}
    {mensagem && <p className="estado" role="status">{mensagem}</p>}
    <section className="secao estado" aria-labelledby="resumo-pedidos">
      <h2 id="resumo-pedidos">Indicadores dos pedidos filtrados</h2>
      {!indicadores && <p role="status">Carregando indicadores.</p>}
      {indicadores?.erro && <Falha erro={indicadores.erro} status={indicadores.status} />}
      {resumo && <dl className="indicadores">
        <div><dt>Pedidos realizados</dt><dd>{resumo.total_pedidos} · {moeda(resumo.valor_pedidos)}</dd></div>
        <div><dt>Pendentes</dt><dd>{resumo.pendentes} · {moeda(resumo.valor_pendente)}</dd></div>
        <div><dt>Cancelados</dt><dd>{resumo.cancelados} · {moeda(resumo.valor_cancelado)}</dd></div>
        <div><dt>Pagamentos confirmados</dt><dd>{resumo.pagos_confirmados ?? 'Sem fonte de confirmação'}</dd></div>
        <div><dt>Receita recebida</dt><dd>{resumo.valor_confirmado === null ? 'Indisponível' : moeda(resumo.valor_confirmado)}</dd></div>
      </dl>}
    </section>
    <section className="secao" aria-label="Lista de pedidos">
      {!consulta && <p className="estado" role="status">Carregando pedidos.</p>}
      {consulta?.erro && <Falha erro={consulta.erro} status={consulta.status} />}
      {consulta?.dados && (consulta.dados.results.length ? <>
        <div className="tabela-scroll" tabIndex={0} role="region" aria-label="Tabela de pedidos"><table>
          <thead><tr>{['Número', 'Data', 'Itens', 'Total', 'Método', 'Situação', 'Ações'].map(coluna =>
            <th key={coluna} scope="col">{coluna}</th>)}</tr></thead>
          <tbody>{consulta.dados.results.map(pedido => <tr key={pedido.id}>
            <th scope="row">#{pedido.id}</th><td>{data(pedido.created_at)}</td><td>{pedido.quantidade_itens}</td>
            <td>{moeda(pedido.total)}</td><td>{metodo(pedido)}</td><td>{situacoes[pedido.status]}
              {pedido.pdv_anterior_ao_caixa && <small>Anterior ao controle de caixa</small>}</td>
            <td><a href={'/gestao/pedidos/' + pedido.id + '/'} aria-label={'Ver pedido ' + pedido.id}>Ver detalhes</a></td>
          </tr>)}</tbody>
        </table></div>
        <Paginacao dados={consulta.dados} pagina={pagina} mudar={paginar} />
      </> : <p className="estado">Nenhum pedido encontrado.</p>)}
    </section>
  </>
}

function Registros<T extends { id: number }>({ titulo, carregar, renderizar }: {
  titulo: string; carregar: (pagina: number, signal: AbortSignal) => Promise<Pagina<T>>;
  renderizar: (item: T) => ReactNode
}) {
  const [pagina, paginar] = useState(1)
  const consulta = useConsulta(useCallback((signal: AbortSignal) => carregar(pagina, signal), [carregar, pagina]))
  return <section className="secao estado" aria-label={titulo}>
    <h2>{titulo}</h2>
    {!consulta && <p role="status">Carregando registros.</p>}
    {consulta?.erro && <Falha erro={consulta.erro} status={consulta.status} />}
    {consulta?.dados && (consulta.dados.results.length ? <>
      <ul>{consulta.dados.results.map(item => <li key={item.id}>{renderizar(item)}</li>)}</ul>
      <Paginacao dados={consulta.dados} pagina={pagina} mudar={paginar} />
    </> : <p>Nenhum registro disponível.</p>)}
  </section>
}

export function DetalhePedido({ id, permissoes }: { id: string; permissoes: Permissoes }) {
  const [revisao, atualizar] = useState(0)
  const [motivo, setMotivo] = useState('')
  const [ocupado, setOcupado] = useState(false)
  const [aviso, setAviso] = useState('')
  const [erro, setErro] = useState<{ erro: string; status?: number }>()
  const consulta = useConsulta(useCallback((signal: AbortSignal) => api.pedido(id, signal), [id, revisao]))
  const itens = useCallback((pagina: number, signal: AbortSignal) => api.itensPedido(id, pagina, signal), [id])
  const historico = useCallback((pagina: number, signal: AbortSignal) => api.historicoPedido(id, pagina, signal), [id])
  const estoque = useCallback((pagina: number, signal: AbortSignal) => api.estoquePedido(id, pagina, signal), [id])
  const pedido = consulta?.dados

  async function confirmar(evento: FormEvent<HTMLFormElement>) {
    evento.preventDefault()
    if (ocupado || !motivo.trim() || !window.confirm('Cancelar o pedido #' + id + '?')) return
    setOcupado(true)
    setErro(undefined)
    try {
      const resultado = await api.cancelarPedido(id, motivo)
      setAviso(resultado.alterado ? 'Pedido cancelado e estoque reposto.' : 'Pedido já cancelado.')
      atualizar(valor => valor + 1)
    } catch (falha) {
      setErro({ erro: mensagemErro(falha), status: falha instanceof ErroApi ? falha.status : undefined })
    } finally {
      setOcupado(false)
    }
  }

  return <>
    <a href="/gestao/pedidos/">Voltar aos pedidos</a>
    {aviso && <p role="status" className="estado">{aviso}</p>}
    {!consulta && <p role="status" className="estado">Carregando pedido.</p>}
    {consulta?.erro && <Falha erro={consulta.erro} status={consulta.status} />}
    {pedido && <>
      <section className="secao estado">
        <h2>Pedido #{pedido.id}</h2>
        <dl className="indicadores">
          <div><dt>Data</dt><dd>{data(pedido.created_at)}</dd></div>
          {pedido.status !== 'registrado_pdv' &&
            <div><dt>Cliente</dt><dd>{pedido.cliente_id === null ? 'Vínculo indisponível' : '#' + pedido.cliente_id}</dd></div>}
          <div><dt>Valor do pedido</dt><dd>{moeda(pedido.total)}</dd></div>
          <div><dt>Situação</dt><dd>{situacoes[pedido.status]}</dd></div>
          {pedido.pdv_anterior_ao_caixa && <div><dt>Origem</dt><dd>PDV anterior ao controle de caixa</dd></div>}
          <div><dt>Método</dt><dd>{metodo(pedido)}</dd></div>
          <div><dt>Pagamento</dt><dd>{pedido.pagamento_confirmado ? 'Confirmado' : 'Sem confirmação financeira'}</dd></div>
        </dl>
      </section>
      {permissoes.cancelar_pedidos && pedido.status === 'pendente' && <form className="secao editor-cadastro" onSubmit={confirmar}>
        <h2>Cancelar pedido</h2>
        <label>Motivo<textarea value={motivo} required maxLength={300} onChange={evento => setMotivo(evento.target.value)} /></label>
        <button className="botao" disabled={ocupado || !motivo.trim()}>{ocupado ? 'Cancelando' : 'Cancelar pedido'}</button>
        {erro && <Falha {...erro} />}
      </form>}
      <Registros titulo="Itens do pedido" carregar={itens} renderizar={item =>
        <>{item.nome} · {item.quantidade} × {moeda(item.preco)} · Subtotal {moeda(item.subtotal)}</>} />
      {permissoes.historico_pedidos && <Registros key={'historico-' + revisao} titulo="Histórico de situações" carregar={historico}
        renderizar={item => <>{data(item.criado_em)} · {item.anterior ? situacoes[item.anterior] + ' → ' : ''}
          {situacoes[item.novo]} · {item.motivo} · {item.responsavel ? 'Usuário #' + item.responsavel : 'Sistema'}</>} />}
      {permissoes.historico_estoque && <Registros key={'estoque-' + revisao} titulo="Movimentações de estoque" carregar={estoque}
        renderizar={item => <>{data(item.criado_em)} · {item.produto_nome} · {item.tipo_nome} ·
          Saldo {item.saldo_anterior} → {item.saldo_posterior}</>} />}
    </>}
  </>
}
