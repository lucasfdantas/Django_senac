import { useCallback, useEffect, useRef, useState, type FormEvent } from 'react'
import { Paginacao, useConsulta } from '../componentes/Consulta'
import { api, ErroApi, mensagemErro } from '../servicos/api'
import type { Caixa, PermissoesCaixa, ResumoCaixa, SessaoCaixa } from '../tipos/caixa'
import './gestao-caixa.css'

const base = '/gestao/caixa/'
const reais = new Intl.NumberFormat('pt-BR', { style: 'currency', currency: 'BRL' })
const moeda = (valor: string) => reais.format(Number(valor))
const data = (valor: string) => new Date(valor).toLocaleString('pt-BR')
const situacao = (sessao: SessaoCaixa) => sessao.situacao === 'aberta' ? 'Aberta' : 'Encerrada'
const texto = (campos: FormData, nome: string) => String(campos.get(nome) ?? '').trim()

function useOperacao<T extends { chave: string }, R>(gravar: (dados: T) => Promise<R>) {
  const envio = useRef<T>(null)
  const emCurso = useRef(false)
  const [ocupado, setOcupado] = useState(false)
  const [incerta, setIncerta] = useState(false)
  const [falha, setFalha] = useState<{ mensagem: string; codigo?: string }>()

  useEffect(() => {
    if (!ocupado && !incerta) return
    const proteger = (evento: BeforeUnloadEvent) => evento.preventDefault()
    window.addEventListener('beforeunload', proteger)
    return () => window.removeEventListener('beforeunload', proteger)
  }, [ocupado, incerta])

  async function executar(dados: Omit<T, 'chave'>, concluir: (resultado: R) => void) {
    if (emCurso.current) return
    envio.current ??= { ...dados, chave: crypto.randomUUID() } as T
    emCurso.current = true
    setOcupado(true)
    setFalha(undefined)
    try {
      const resultado = await gravar(envio.current)
      envio.current = null
      setIncerta(false)
      concluir(resultado)
    } catch (erro) {
      const resposta = erro instanceof ErroApi ? erro : undefined
      const rejeitada = resposta && resposta.status < 500 && resposta.codigo !== 'caixa_ocupado' &&
        (!incerta || resposta.status === 409)
      if (rejeitada) envio.current = null
      setIncerta(!rejeitada)
      setFalha({
        mensagem: mensagemErro(erro) + (rejeitada ? '' : ' Reenvie a mesma operação nesta aba.'),
        codigo: resposta?.codigo,
      })
    } finally {
      emCurso.current = false
      setOcupado(false)
    }
  }

  return { executar, ocupado, incerta, falha }
}

function CampoDinheiro({ nome, rotulo, minimo = '0', padrao }: {
  nome: string; rotulo: string; minimo?: string; padrao?: string
}) {
  return <label>{rotulo}<input name={nome} type="number" inputMode="decimal" min={minimo}
    max="9999999999.99" step="0.01" required defaultValue={padrao} /></label>
}

function ConsultaCaixa({ consulta, carregando, tentar }: {
  consulta?: { erro?: string }; carregando: string; tentar?: () => void
}) {
  if (!consulta) return <p role="status" className="estado">{carregando}</p>
  if (!consulta.erro) return null
  return <p role="alert" className="estado">{consulta.erro}
    {tentar && <> <button type="button" onClick={tentar}>Tentar novamente</button></>}
  </p>
}

function Abertura({ abrir }: { abrir: (sessao: SessaoCaixa) => void }) {
  const [pagina, setPagina] = useState(1)
  const [busca, setBusca] = useState('')
  const [selecionado, setSelecionado] = useState('')
  const ativos = useConsulta(useCallback((signal: AbortSignal) =>
    api.caixas(pagina, { ativo: '1', q: busca }, signal), [pagina, busca]))
  const operacao = useOperacao(api.abrirCaixa)

  function enviar(evento: FormEvent<HTMLFormElement>) {
    evento.preventDefault()
    const campos = new FormData(evento.currentTarget)
    void operacao.executar({ caixa_id: Number(selecionado), saldo_inicial: texto(campos, 'saldo_inicial') }, abrir)
  }

  return <section className="secao estado">
    <h2>Abrir caixa</h2>
    <p>Selecione um caixa ativo e informe o dinheiro físico inicial.</p>
    <ConsultaCaixa consulta={ativos} carregando="Carregando caixas ativos…" />
    <form className="caixa-formulario" onSubmit={enviar}>
      <fieldset disabled={operacao.ocupado || operacao.incerta}>
        <label>Buscar caixa<input type="search" maxLength={100} value={busca}
          onChange={evento => { setBusca(evento.target.value); setPagina(1); setSelecionado('') }} /></label>
        <label>Caixa<select required value={selecionado} onChange={evento => setSelecionado(evento.target.value)}>
          <option value="">Selecione</option>
          {ativos?.dados?.results.map(caixa => <option key={caixa.id} value={caixa.id}>{caixa.nome}</option>)}
        </select></label>
        {ativos?.dados && <Paginacao dados={ativos.dados} pagina={pagina}
          mudar={numero => { setPagina(numero); setSelecionado('') }} />}
        <CampoDinheiro nome="saldo_inicial" rotulo="Saldo inicial em R$" padrao="0.00" />
      </fieldset>
      {ativos?.dados?.count === 0 && <p>Nenhum caixa ativo encontrado.</p>}
      <button className="botao" disabled={operacao.ocupado || (!selecionado && !operacao.incerta)}>
        {operacao.incerta ? 'Reenviar abertura' : 'Confirmar abertura'}
      </button>
      {operacao.falha && <p role="alert">{operacao.falha.mensagem}</p>}
    </form>
  </section>
}

function IndicadoresCaixa({ resumo }: { resumo: ResumoCaixa }) {
  const sessao = resumo.sessao
  const valores: [string, string][] = [
    ['Saldo inicial', sessao.saldo_inicial], ['Vendas em dinheiro', resumo.vendas.dinheiro],
    ['Vendas em Pix', resumo.vendas.pix], ['Vendas em débito', resumo.vendas.debito],
    ['Vendas em crédito', resumo.vendas.cartao], ['Suprimentos', resumo.suprimentos], ['Sangrias', resumo.sangrias],
  ]
  if (resumo.saldo_fisico_esperado != null) valores.push(['Saldo físico esperado', resumo.saldo_fisico_esperado])
  if (sessao.valor_contado != null) valores.push(['Valor contado', sessao.valor_contado])
  if (sessao.divergencia != null) valores.push(['Divergência', sessao.divergencia])

  return <>
    <p>{resumo.quantidade_vendas} vendas registradas no PDV demonstrativo.</p>
    <dl className="indicadores caixa-indicadores">
      {valores.map(([rotulo, valor]) => <div className="indicador" key={rotulo}>
        <dt>{rotulo}</dt><dd>{moeda(valor)}</dd>
      </div>)}
    </dl>
    {sessao.divergencia != null && <p className="caixa-conciliacao">
      <strong>{Number(sessao.divergencia) === 0 ? 'Caixa conciliado' : Number(sessao.divergencia) < 0 ? 'Falta de caixa' : 'Sobra de caixa'}</strong>
      {sessao.justificativa && <> · {sessao.justificativa}</>}
    </p>}
  </>
}

function MovimentosCaixa({ id, revisao }: { id: number; revisao: number }) {
  const [pagina, setPagina] = useState(1)
  const consulta = useConsulta(useCallback((signal: AbortSignal) => api.movimentosCaixa(id, pagina, signal), [id, pagina]), revisao)
  const rotulos = { venda: 'Venda em dinheiro', sangria: 'Sangria', suprimento: 'Suprimento' }
  return <section className="secao">
    <div className="estado"><h2>Movimentações físicas</h2></div>
    <ConsultaCaixa consulta={consulta} carregando="Carregando movimentações…" />
    {consulta?.dados && (consulta.dados.results.length ? <>
      <div className="tabela-scroll" tabIndex={0} role="region" aria-label="Movimentações físicas">
        <table><thead><tr><th scope="col">Data</th><th scope="col">Tipo</th><th scope="col">Valor</th>
          <th scope="col">Responsável</th><th scope="col">Motivo</th><th scope="col">Venda</th></tr></thead>
          <tbody>{consulta.dados.results.map(item => <tr key={item.id}><td>{data(item.criado_em)}</td>
            <td>{rotulos[item.tipo]}</td><td>{moeda(item.valor)}</td><td>{item.responsavel}</td>
            <td>{item.motivo}</td><td>{item.venda_id ? '#' + item.venda_id : '—'}</td></tr>)}</tbody>
        </table>
      </div>
      <Paginacao dados={consulta.dados} pagina={pagina} mudar={setPagina} />
    </> : <p className="estado">Nenhuma movimentação física registrada.</p>)}
  </section>
}

function Movimento({ id, permissoes, atualizado }: {
  id: number; permissoes: PermissoesCaixa; atualizado: () => void
}) {
  const [tipo, setTipo] = useState<'sangria' | 'suprimento'>(permissoes.suprimento ? 'suprimento' : 'sangria')
  const operacao = useOperacao((dados: { valor: string; motivo: string; chave: string }) => api.movimentarCaixa(id, tipo, dados))
  const [aviso, setAviso] = useState('')

  function enviar(evento: FormEvent<HTMLFormElement>) {
    evento.preventDefault()
    const formulario = evento.currentTarget
    const campos = new FormData(formulario)
    setAviso('')
    void operacao.executar({ valor: texto(campos, 'valor'), motivo: texto(campos, 'motivo') }, () => {
      formulario.reset()
      setAviso('Movimentação registrada.')
      atualizado()
    })
  }

  return <section className="secao estado">
    <h2>Movimentar dinheiro físico</h2>
    <form className="caixa-formulario" onSubmit={enviar}>
      <fieldset disabled={operacao.ocupado || operacao.incerta}>
        <label>Operação<select value={tipo} onChange={evento => setTipo(evento.target.value === 'sangria' ? 'sangria' : 'suprimento')}>
          {permissoes.suprimento && <option value="suprimento">Suprimento</option>}
          {permissoes.sangria && <option value="sangria">Sangria</option>}
        </select></label>
        <CampoDinheiro nome="valor" rotulo="Valor em R$" minimo="0.01" />
        <label>Motivo<textarea name="motivo" maxLength={300} required /></label>
      </fieldset>
      <button className="botao" disabled={operacao.ocupado}>{operacao.incerta ? 'Reenviar' : 'Registrar movimentação'}</button>
      {operacao.falha && <p role="alert">{operacao.falha.mensagem}</p>}
      {aviso && <p role="status">{aviso}</p>}
    </form>
  </section>
}

function Conferencia({ id, voltar, concluida }: {
  id: number; voltar: () => void; concluida: (sessao: SessaoCaixa) => void
}) {
  const operacao = useOperacao((dados: { valor_contado: string; justificativa: string; chave: string }) => api.fecharCaixa(id, dados))
  const [pedirJustificativa, setPedirJustificativa] = useState(false)
  useEffect(() => {
    if (operacao.falha?.codigo === 'justificativa_necessaria') setPedirJustificativa(true)
  }, [operacao.falha])

  function enviar(evento: FormEvent<HTMLFormElement>) {
    evento.preventDefault()
    const campos = new FormData(evento.currentTarget)
    void operacao.executar({
      valor_contado: texto(campos, 'valor_contado'), justificativa: texto(campos, 'justificativa'),
    }, concluida)
  }

  return <section className="secao estado">
    <h2>Conferência cega · Sessão #{id}</h2>
    <p>Conte o dinheiro físico da gaveta e informe o valor encontrado.</p>
    <form className="caixa-formulario" onSubmit={enviar}>
      <fieldset disabled={operacao.ocupado || operacao.incerta}>
        <CampoDinheiro nome="valor_contado" rotulo="Valor contado em R$" />
        {pedirJustificativa && <label>Justificativa da divergência<textarea name="justificativa" maxLength={300} required /></label>}
      </fieldset>
      <div className="caixa-acoes">
        <button className="botao" disabled={operacao.ocupado}>{operacao.incerta ? 'Reenviar fechamento' : 'Confirmar fechamento'}</button>
        <button type="button" disabled={operacao.ocupado || operacao.incerta} onClick={voltar}>Voltar à sessão</button>
      </div>
      {operacao.falha && <p role="alert" className="caixa-conciliacao">{operacao.falha.mensagem}</p>}
    </form>
  </section>
}

function SessaoAberta({ sessao, permissoes, fechado }: {
  sessao: SessaoCaixa; permissoes: PermissoesCaixa; fechado: (sessao: SessaoCaixa) => void
}) {
  const [conferindo, setConferindo] = useState(false)
  const [revisao, atualizar] = useState(0)
  const podeConsultar = permissoes.proprio || permissoes.outros
  const resumo = useConsulta(useCallback((signal: AbortSignal) =>
    podeConsultar ? api.resumoCaixa(sessao.id, false, signal) : Promise.resolve(undefined),
  [podeConsultar, sessao.id]), revisao)
  if (resumo?.dados?.sessao.situacao === 'encerrada') {
    return <section className="secao estado">
      <h2>Sessão #{sessao.id} encerrada</h2>
      <a href={base + sessao.id + '/'}>Ver fechamento</a>
      {' · '}<a href={base}>Consultar sessão atual</a>
    </section>
  }
  if (conferindo) return <Conferencia id={sessao.id} voltar={() => setConferindo(false)} concluida={fechado} />

  return <>
    <section className="secao estado">
      <h2>{sessao.caixa} · Sessão #{sessao.id} aberta</h2>
      <p>{sessao.operador} · Desde {data(sessao.aberta_em)}</p>
      {podeConsultar && <ConsultaCaixa consulta={resumo} carregando="Carregando resumo do caixa…"
        tentar={() => atualizar(valor => valor + 1)} />}
      {resumo?.dados && <IndicadoresCaixa resumo={resumo.dados} />}
      <div className="caixa-acoes">
        <a className="botao" href="/gestao/pdv/">Ir ao PDV</a>
        {podeConsultar && <button type="button" onClick={() => atualizar(valor => valor + 1)}>Atualizar resumo</button>}
        {permissoes.fechar && <button type="button" onClick={() => setConferindo(true)}>Conferir e fechar caixa</button>}
      </div>
    </section>
    {(permissoes.sangria || permissoes.suprimento) &&
      <Movimento id={sessao.id} permissoes={permissoes} atualizado={() => atualizar(valor => valor + 1)} />}
    {podeConsultar && <MovimentosCaixa id={sessao.id} revisao={revisao} />}
  </>
}

export function CaixaAtual({ permissoes }: { permissoes: PermissoesCaixa }) {
  const [revisao, atualizar] = useState(0)
  const [estado, setEstado] = useState<SessaoCaixa>()
  const leSessao = permissoes.proprio || permissoes.outros
  const atual = useConsulta(useCallback((signal: AbortSignal) =>
    leSessao ? api.sessaoCaixaAtual(signal) : Promise.resolve({ sessao: null }), [leSessao]), revisao)
  const sessao = estado?.situacao === 'aberta' ? estado : atual?.dados?.sessao
  const fechado = estado?.situacao === 'encerrada' ? estado : undefined

  return <>
    {fechado && <div className="secao estado" role="status">Sessão #{fechado.id} encerrada.
      {' '}{leSessao && <a href={base + fechado.id + '/'}>Ver fechamento</a>}
    </div>}
    {!estado && <ConsultaCaixa consulta={atual} carregando="Consultando sessão atual…" tentar={() => atualizar(valor => valor + 1)} />}
    {sessao && <SessaoAberta key={sessao.id} sessao={sessao} permissoes={permissoes} fechado={resultado => {
      setEstado(resultado)
      atualizar(valor => valor + 1)
    }} />}
    {atual?.dados && !sessao && <>{permissoes.abrir ? <Abertura abrir={setEstado} />
      : <p className="estado">Nenhuma sessão própria aberta.</p>}</>}
  </>
}

export function HistoricoCaixa({ permissoes }: { permissoes: PermissoesCaixa }) {
  const [pagina, setPagina] = useState(1)
  const [filtros, setFiltros] = useState<Record<string, string>>({})
  const consulta = useConsulta(useCallback((signal: AbortSignal) => api.sessoesCaixa(pagina, filtros, signal), [pagina, filtros]))
  return <section className="secao">
    <div className="estado"><h2>Histórico de sessões</h2></div>
    <form className="filtros-cadastro barra-secao" onSubmit={evento => {
      evento.preventDefault()
      const dados = new FormData(evento.currentTarget)
      const campos = [...dados].map(([nome, valor]) => [nome, String(valor).trim()] as const)
      setFiltros(Object.fromEntries(campos.filter(([, valor]) => valor)))
      setPagina(1)
    }}>
      <label>ID do caixa<input name="caixa" type="number" min="1" /></label>
      {permissoes.outros && <label>ID do operador<input name="operador" type="number" min="1" /></label>}
      <label>Situação<select name="situacao"><option value="">Todas</option>
        <option value="aberta">Aberta</option><option value="encerrada">Encerrada</option></select></label>
      <label>Abertura a partir de<input name="inicio" type="date" /></label>
      <label>Abertura até<input name="fim" type="date" /></label>
      <button>Filtrar histórico</button>
    </form>
    <ConsultaCaixa consulta={consulta} carregando="Carregando histórico…" />
    {consulta?.dados && (consulta.dados.results.length ? <>
      <div className="tabela-scroll" tabIndex={0} role="region" aria-label="Sessões de caixa">
        <table><thead><tr><th scope="col">Sessão</th><th scope="col">Caixa</th><th scope="col">Operador</th>
          <th scope="col">Abertura</th><th scope="col">Situação</th></tr></thead>
          <tbody>{consulta.dados.results.map(sessao => <tr key={sessao.id}>
            <th scope="row"><a href={base + sessao.id + '/'}>#{sessao.id}</a></th>
            <td>{sessao.caixa} · #{sessao.caixa_id}</td><td>{sessao.operador} · #{sessao.operador_id}</td>
            <td>{data(sessao.aberta_em)}</td><td>{situacao(sessao)}</td>
          </tr>)}</tbody>
        </table>
      </div>
      <Paginacao dados={consulta.dados} pagina={pagina} mudar={setPagina} />
    </> : <p className="estado">Nenhuma sessão encontrada.</p>)}
  </section>
}

export function DetalheCaixa({ id, relatorio, permissoes }: {
  id: number; relatorio: boolean; permissoes: PermissoesCaixa
}) {
  const consulta = useConsulta(useCallback((signal: AbortSignal) => api.resumoCaixa(id, relatorio, signal), [id, relatorio]))
  const resumo = consulta?.dados
  const sessao = resumo?.sessao
  return <>
    <nav className="caixa-acoes caixa-nao-imprimir" aria-label="Ações do fechamento">
      <a href={base}>Voltar ao caixa</a>
      {relatorio && <a href={base + id + '/'}>Voltar ao detalhe</a>}
      {!relatorio && sessao?.situacao === 'encerrada' && permissoes.relatorios &&
        <a className="botao" href={base + id + '/relatorio/'}>Relatório de fechamento</a>}
      {relatorio && resumo && <button className="botao" type="button" onClick={() => window.print()}>Imprimir relatório</button>}
    </nav>
    <ConsultaCaixa consulta={consulta} carregando="Carregando sessão…" />
    {sessao && <article className={relatorio ? 'caixa-relatorio secao estado' : 'secao estado'}>
      <h2>{relatorio ? 'Relatório de fechamento' : 'Sessão de caixa'} · #{sessao.id}</h2>
      <p>{sessao.caixa} · {situacao(sessao)} · Operador {sessao.operador}</p>
      <p>Abertura {data(sessao.aberta_em)}{sessao.fechada_em &&
        <> · Fechamento {data(sessao.fechada_em)} por {sessao.fechada_por}</>}</p>
      <IndicadoresCaixa resumo={resumo} />
    </article>}
    {sessao && !relatorio && <MovimentosCaixa id={id} revisao={0} />}
  </>
}

export function CadastroDeCaixas() {
  const [pagina, setPagina] = useState(1)
  const [busca, setBusca] = useState('')
  const [ativo, setAtivo] = useState('')
  const [revisao, atualizar] = useState(0)
  const [edicao, setEdicao] = useState<Caixa>()
  const [erro, setErro] = useState('')
  const [aviso, setAviso] = useState('')
  const [ocupado, setOcupado] = useState(false)
  const consulta = useConsulta(useCallback((signal: AbortSignal) =>
    api.caixas(pagina, ativo ? { q: busca, ativo } : { q: busca }, signal), [pagina, busca, ativo]), revisao)

  async function salvar(evento: FormEvent<HTMLFormElement>) {
    evento.preventDefault()
    if (ocupado) return
    const campos = new FormData(evento.currentTarget)
    setOcupado(true)
    setErro('')
    setAviso('')
    try {
      await api.salvarCaixa({
        nome: texto(campos, 'nome'), descricao: texto(campos, 'descricao'), ativo: campos.get('ativo') === 'on',
      }, edicao?.id)
      setEdicao(undefined)
      setAviso('Cadastro salvo.')
      setPagina(1)
      atualizar(valor => valor + 1)
    } catch (falha) {
      setErro(mensagemErro(falha))
    } finally {
      setOcupado(false)
    }
  }

  return <>
    <section className="secao estado">
      <h2>{edicao ? 'Editar caixa' : 'Cadastrar caixa'}</h2>
      <form className="caixa-formulario" key={edicao?.id ?? 'novo-' + revisao} onSubmit={salvar}>
        <fieldset disabled={ocupado}>
          <label>Nome ou código<input name="nome" required maxLength={100} defaultValue={edicao?.nome} /></label>
          <label>Descrição<textarea name="descricao" maxLength={300} defaultValue={edicao?.descricao} /></label>
          <label className="filtro"><input name="ativo" type="checkbox" defaultChecked={edicao?.ativo ?? true} /> Ativo</label>
        </fieldset>
        <div className="caixa-acoes">
          <button className="botao" disabled={ocupado}>Salvar caixa</button>
          {edicao && <button type="button" disabled={ocupado} onClick={() => { setEdicao(undefined); setErro('') }}>Cancelar edição</button>}
        </div>
        {aviso && <p role="status">{aviso}</p>}
        {erro && <p role="alert">{erro}</p>}
      </form>
    </section>
    <section className="secao">
      <div className="estado"><h2>Caixas cadastrados</h2></div>
      <div className="filtros-cadastro barra-secao">
        <label>Buscar caixa<input type="search" maxLength={100} value={busca}
          onChange={evento => { setBusca(evento.target.value); setPagina(1) }} /></label>
        <label>Situação<select value={ativo} onChange={evento => { setAtivo(evento.target.value); setPagina(1) }}>
          <option value="">Todos</option><option value="1">Ativos</option><option value="0">Inativos</option>
        </select></label>
      </div>
      <ConsultaCaixa consulta={consulta} carregando="Carregando caixas…" />
      {consulta?.dados && (consulta.dados.results.length ? <>
        <div className="tabela-scroll" tabIndex={0} role="region" aria-label="Caixas cadastrados">
          <table><thead><tr><th scope="col">Caixa</th><th scope="col">Descrição</th><th scope="col">Situação</th>
            <th scope="col">Ações</th></tr></thead>
            <tbody>{consulta.dados.results.map(caixa => <tr key={caixa.id}>
              <th scope="row">{caixa.nome} · #{caixa.id}</th><td>{caixa.descricao || '—'}</td>
              <td>{caixa.ativo ? 'Ativo' : 'Inativo'}</td><td><button type="button" disabled={ocupado}
                aria-label={'Editar ' + caixa.nome} onClick={() => { setEdicao(caixa); setErro(''); setAviso('') }}>Editar</button></td>
            </tr>)}</tbody>
          </table>
        </div>
        <Paginacao dados={consulta.dados} pagina={pagina} mudar={setPagina} />
      </> : <p className="estado">Nenhum caixa encontrado.</p>)}
    </section>
  </>
}
