import { useCallback, useRef, useState, type FormEvent } from 'react'
import { Paginacao, useConsulta } from '../componentes/Consulta'
import { api, mensagemErro } from '../servicos/api'
import type { OperacaoEstoque, Permissoes, Saldo } from '../tipos/painel'

const operacoes = { entradas: 'Entrada', saidas: 'Saída', ajustes: 'Ajuste de inventário' } as const
const tipos = { entrada: 'Entrada', saida: 'Saída', ajuste: 'Ajuste de inventário',
  pedido: 'Saída por pedido', cancelamento: 'Reposição por cancelamento', receb_compra: 'Recebimento de compra' }

export function GerenciarEstoque({ permissoes }: { permissoes: Permissoes }) {
  const [revisao, atualizar] = useState(0)
  const [produto, selecionar] = useState<Saldo>()
  const [mensagem, setMensagem] = useState('')

  return <>
    {mensagem && <p role="status" className="secao estado">{mensagem}</p>}
    {produto && permissoes.movimentar_estoque && <FormularioMovimento
      key={produto.id} produto={produto} cancelar={() => selecionar(undefined)}
      concluir={saldo => {
        setMensagem('Movimentação registrada. Saldo após a operação: ' + saldo + ' unidades.')
        selecionar(undefined)
        atualizar(valor => valor + 1)
      }} />}
    {permissoes.estoque && <Saldos revisao={revisao}
      selecionar={permissoes.movimentar_estoque && !produto ? selecionar : undefined} />}
    {permissoes.historico_estoque && <Historico revisao={revisao} />}
  </>
}

function FormularioMovimento({ produto, cancelar, concluir }: {
  produto: Saldo; cancelar: () => void; concluir: (saldo: number) => void
}) {
  const [tipo, setTipo] = useState<OperacaoEstoque>('entradas')
  const [ocupado, setOcupado] = useState(false)
  const [erro, setErro] = useState('')
  const chaves = useRef(new Map<string, string>())

  async function registrar(evento: FormEvent<HTMLFormElement>) {
    evento.preventDefault()
    if (ocupado) return
    const form = new FormData(evento.currentTarget)
    const quantidade = Number(form.get('quantidade'))
    const motivo = String(form.get('motivo')).trim()
    if (!motivo) {
      setErro('Informe o motivo da movimentação.')
      return
    }
    if (!window.confirm('Confirmar ' + operacoes[tipo].toLowerCase() + ' de ' + quantidade
      + ' unidades para “' + produto.nome + '”?')) return
    const operacao = JSON.stringify([tipo, quantidade, motivo])
    const chave = chaves.current.get(operacao) ?? crypto.randomUUID()
    chaves.current.set(operacao, chave)
    setOcupado(true)
    setErro('')
    try {
      const movimento = await api.movimentar(tipo, { produto_id: produto.id, quantidade, motivo, chave })
      concluir(movimento.saldo_posterior)
    } catch (falha) {
      setErro(mensagemErro(falha))
    } finally {
      setOcupado(false)
    }
  }

  return <form className="secao editor-cadastro" onSubmit={registrar}>
    <h2>Movimentar {produto.nome}</h2>
    <p>Saldo consultado: {produto.estoque} unidades</p>
    <fieldset disabled={ocupado}>
      <div className="grade-cadastro">
        <label>Operação<select value={tipo} onChange={evento => setTipo(evento.currentTarget.value as OperacaoEstoque)}>
          {Object.entries(operacoes).map(([valor, nome]) => <option key={valor} value={valor}>{nome}</option>)}
        </select></label>
        <label>{tipo === 'ajustes' ? 'Saldo contado' : 'Quantidade'}
          <input name="quantidade" type="number" required step="1" min={tipo === 'ajustes' ? 0 : 1} max={2147483647} /></label>
      </div>
      <label>Motivo<textarea name="motivo" required maxLength={300} rows={2} /></label>
      {erro && <p role="alert">{erro}</p>}
      <div className="acoes-cadastro"><button className="botao">{ocupado ? 'Registrando…' : 'Registrar'}</button>
        <button type="button" onClick={cancelar}>Fechar formulário</button></div>
    </fieldset>
  </form>
}

function Saldos({ revisao, selecionar }: { revisao: number; selecionar?: (produto: Saldo) => void }) {
  const [pagina, setPagina] = useState(1)
  const [filtro, setFiltro] = useState({ q: '', baixo: false })
  const consulta = useConsulta(useCallback((signal: AbortSignal) =>
    api.saldos(pagina, filtro.q, filtro.baixo, signal), [pagina, filtro, revisao]))
  const alertas = useConsulta(useCallback((signal: AbortSignal) => api.saldos(1, '', true, signal), [revisao]))

  return <section className="secao" aria-labelledby="tit-saldos">
    <div className="barra-secao">
      <div><h2 id="tit-saldos">Saldos de estoque</h2>
        {alertas?.dados && <p className={alertas.dados.count ? 'baixo' : ''} role="status">
          {alertas.dados.count} produto(s) com estoque no mínimo ou abaixo</p>}</div>
      <form className="filtros-cadastro" onSubmit={evento => {
        evento.preventDefault()
        const form = new FormData(evento.currentTarget)
        setFiltro({ q: String(form.get('q')).trim(), baixo: form.has('baixo') })
        setPagina(1)
      }}>
        <label>Nome ou SKU<input name="q" type="search" maxLength={200} /></label>
        <label className="filtro"><input name="baixo" type="checkbox" /> Somente estoque baixo</label>
        <button>Filtrar</button>
      </form>
    </div>
    {!consulta && <p className="estado" role="status">Carregando saldos…</p>}
    {consulta?.erro && <p className="estado" role="alert">{consulta.erro}</p>}
    {consulta?.dados && (consulta.dados.results.length ? <>
      <div className="tabela-scroll" tabIndex={0} role="region" aria-label="Saldos dos produtos"><table>
        <thead><tr><th scope="col">Produto</th><th scope="col">Saldo</th><th scope="col">Mínimo</th>
          <th scope="col">Situação</th>{selecionar && <th scope="col">Ações</th>}</tr></thead>
        <tbody>{consulta.dados.results.map(item => <tr key={item.id}>
          <th scope="row">{item.nome}<small>{item.sku}</small></th><td>{item.estoque}</td><td>{item.estoque_minimo}</td>
          <td>{item.ativo ? 'Ativo' : 'Inativo'}{item.estoque <= item.estoque_minimo &&
            <small className="baixo">{item.estoque ? 'Estoque baixo' : 'Esgotado'}</small>}</td>
          {selecionar && <td><button onClick={() => selecionar(item)} aria-label={'Movimentar ' + item.nome}>Movimentar</button></td>}
        </tr>)}</tbody>
      </table></div><Paginacao dados={consulta.dados} pagina={pagina} mudar={setPagina} />
    </> : <p className="estado" role="status">Nenhum produto corresponde ao filtro.</p>)}
  </section>
}

function Historico({ revisao }: { revisao: number }) {
  const [pagina, setPagina] = useState(1)
  const [filtros, setFiltros] = useState<Record<string, string>>({})
  const consulta = useConsulta(useCallback((signal: AbortSignal) =>
    api.movimentos(pagina, filtros, signal), [pagina, filtros, revisao]))

  return <section className="secao" aria-labelledby="tit-historico">
    <div className="barra-secao">
      <h2 id="tit-historico">Histórico de movimentações</h2>
      <form className="filtros-cadastro" onSubmit={evento => {
        evento.preventDefault()
        const form = new FormData(evento.currentTarget)
        setFiltros(Object.fromEntries([...form].map(([nome, valor]) => [nome, String(valor).trim()])))
        setPagina(1)
      }}>
        <label>Produto ou SKU<input name="q" type="search" maxLength={200} /></label>
        <label>Tipo<select name="tipo"><option value="">Todos</option>
          {Object.entries(tipos).map(([valor, nome]) => <option key={valor} value={valor}>{nome}</option>)}
        </select></label>
        <label>De<input name="inicio" type="date" /></label>
        <label>Até<input name="fim" type="date" /></label>
        <button>Filtrar</button>
      </form>
    </div>
    {!consulta && <p className="estado" role="status">Carregando movimentações…</p>}
    {consulta?.erro && <p className="estado" role="alert">{consulta.erro}</p>}
    {consulta?.dados && (consulta.dados.results.length ? <>
      <div className="tabela-scroll" tabIndex={0} role="region" aria-label="Movimentações de estoque"><table>
        <thead><tr><th scope="col">Produto</th><th scope="col">Operação</th><th scope="col">Quantidade</th>
          <th scope="col">Saldo</th><th scope="col">Motivo</th><th scope="col">Data</th></tr></thead>
        <tbody>{consulta.dados.results.map(item => <tr key={item.id}>
          <th scope="row">{item.produto_nome}</th><td>{item.tipo_nome}</td><td>{item.quantidade}</td>
          <td>{item.saldo_anterior} → {item.saldo_posterior}</td>
          <td>{item.motivo}<small>{item.pedido && 'Pedido #' + item.pedido + ' · '}
            {item.responsavel ? 'Usuário #' + item.responsavel : 'Sistema'}</small></td>
          <td>{new Date(item.criado_em).toLocaleString('pt-BR')}</td>
        </tr>)}</tbody>
      </table></div><Paginacao dados={consulta.dados} pagina={pagina} mudar={setPagina} />
    </> : <p className="estado" role="status">Nenhuma movimentação encontrada.</p>)}
  </section>
}
