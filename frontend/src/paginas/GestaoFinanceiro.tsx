import { useCallback, useState } from 'react'
import { Paginacao, useConsulta } from '../componentes/Consulta'
import { apiFinanceiro } from '../servicos/api'
import type { CadastroFinanceiro, CategoriaFinanceira, ContaFinanceira, Natureza } from '../tipos/financeiro'
import type { Permissoes } from '../tipos/painel'
import {
  dia, EnviarFinanceiro, EstadoFinanceiro, FiltrosFinanceiros, FinanceiroTabela, moeda, naturezas,
  origens, rotaFinanceiro, texto, ValorFinanceiro,
} from './FinanceiroComponentes'
import {
  BotaoExportar, DetalheTituloFinanceiro, EditorTituloFinanceiro, HistoricoFinanceiro,
  ListaTitulosFinanceiros, RegistroFinanceiroPDV,
} from './FinanceiroTitulos'
import './gestao-financeiro.css'

const semFiltros: Record<string, string> = {}
const menu = [
  ['', 'Visão geral'], ['pagar', 'Contas a pagar'], ['receber', 'Contas a receber'],
  ['categorias', 'Categorias financeiras'], ['contas', 'Contas financeiras'],
  ['fluxo', 'Fluxo de caixa'], ['historico', 'Histórico'],
] as const

export function GestaoFinanceiro({ pagina, detalhe, permissoes }: {
  pagina: string; detalhe?: string; permissoes: Permissoes
}) {
  const acesso = permissoes.financeiro
  return <>
    <p className="fin-contexto">Ambiente demonstrativo · Valores em reais</p>
    <nav className="fin-nav" aria-label="Menu financeiro">
      {menu.filter(([slug]) => acesso.relatorios || slug !== 'fluxo').map(([slug, rotulo]) =>
        <a key={slug} href={slug ? rotaFinanceiro + slug + '/' : rotaFinanceiro}
          aria-current={pagina === slug && !detalhe ? 'page' : undefined}>{rotulo}</a>)}
    </nav>
    {pagina === '' && (acesso.relatorios ? <VisaoFinanceira /> :
      <p className="estado">As contas e o histórico estão disponíveis no menu. Os indicadores exigem permissão de relatórios.</p>)}
    {(pagina === 'pagar' || pagina === 'receber') &&
      <AreaTitulos natureza={pagina} detalhe={detalhe} permissoes={permissoes} />}
    {(pagina === 'categorias' || pagina === 'contas') && <CadastrosFinanceiros tipo={pagina} gerenciar={acesso.gerenciar} />}
    {pagina === 'historico' && <HistoricoFinanceiro />}
    {pagina === 'fluxo' && (acesso.relatorios ? <FluxoFinanceiro exportar={acesso.exportar} /> :
      <p role="alert">O fluxo de caixa exige permissão de relatórios.</p>)}
  </>
}

function AreaTitulos({ natureza, detalhe, permissoes }: { natureza: Natureza; detalhe?: string; permissoes: Permissoes }) {
  const acesso = permissoes.financeiro
  if (!detalhe) return <ListaTitulosFinanceiros natureza={natureza} permissoes={permissoes} />
  if (detalhe === 'novo' && acesso.criar) return <EditorTituloFinanceiro natureza={natureza} permissoes={permissoes} />
  if (detalhe === 'pdv' && natureza === 'receber' && acesso.criar && acesso.liquidar && permissoes.pedidos) {
    return <RegistroFinanceiroPDV />
  }
  if (/^\d+$/.test(detalhe) && Number.isSafeInteger(Number(detalhe)) && Number(detalhe) > 0) {
    return <DetalheTituloFinanceiro id={Number(detalhe)} natureza={natureza} permissoes={permissoes} />
  }
  return <p role="alert">Sua conta não tem acesso a esta operação financeira.</p>
}

function Valores({ itens }: { itens: [string, string][] }) {
  return <dl className="indicadores fin-indicadores">
    {itens.map(([titulo, valor]) => <div className="indicador" key={titulo}>
      <dt>{titulo}</dt><dd>{moeda(valor)}</dd>
    </div>)}
  </dl>
}

function VisaoFinanceira() {
  const consulta = useConsulta(useCallback((signal: AbortSignal) => apiFinanceiro.indicadores(semFiltros, signal), []))
  const dados = consulta?.dados
  return <>
    <section className="secao estado">
      <h2>Posição de caixa</h2>
      <EstadoFinanceiro consulta={consulta} />
      {dados && <>
        <p>Posição em {dia(dados.data_referencia)} por data de liquidação.</p>
        <Valores itens={[
          ['Saldo financeiro', dados.saldo], ['Saldo inicial das contas', dados.saldo_inicial],
          ['Entradas liquidadas', dados.entradas], ['Saídas liquidadas', dados.saidas],
        ]} />
      </>}
    </section>
    {dados && <section className="secao estado">
      <h2>Compromissos e saldo projetado</h2>
      <Valores itens={[
        ['A receber', dados.a_receber], ['A pagar', dados.a_pagar],
        ['Recebimentos vencidos', dados.vencido_a_receber], ['Pagamentos vencidos', dados.vencido_a_pagar],
        ['Saldo após todos os compromissos em aberto', dados.saldo_projetado],
      ]} />
    </section>}
    <SaldosFinanceiros />
  </>
}

function SaldosFinanceiros() {
  const [pagina, setPagina] = useState(1)
  const consulta = useConsulta(useCallback((signal: AbortSignal) => apiFinanceiro.saldos(pagina, signal), [pagina]))
  return <section className="secao">
    <div className="estado"><h2>Saldos por conta</h2></div>
    <EstadoFinanceiro consulta={consulta} vazio={consulta?.dados?.count === 0} />
    {consulta?.dados && consulta.dados.results.length > 0 && <>
      <FinanceiroTabela rotulo="Saldos por conta" colunas={['Conta', 'Saldo inicial', 'Entradas', 'Saídas', 'Saldo']}>
        {consulta.dados.results.map(conta => <tr key={conta.id}>
          <th scope="row">#{conta.id} · {conta.nome}{!conta.ativa && <small>Inativa</small>}</th>
          <td>{moeda(conta.saldo_inicial)}</td><td>{moeda(conta.entradas)}</td>
          <td>{moeda(conta.saidas)}</td><td>{moeda(conta.saldo)}</td>
        </tr>)}
      </FinanceiroTabela>
      <Paginacao dados={consulta.dados} pagina={pagina} mudar={setPagina} />
    </>}
  </section>
}

function FluxoFinanceiro({ exportar }: { exportar: boolean }) {
  const [pagina, setPagina] = useState(1)
  const [filtros, setFiltros] = useState<Record<string, string>>({})
  const consulta = useConsulta(useCallback((signal: AbortSignal) =>
    apiFinanceiro.fluxo(pagina, filtros, signal), [pagina, filtros]))
  const indicadores = useConsulta(useCallback((signal: AbortSignal) =>
    apiFinanceiro.indicadores(filtros, signal), [filtros]))
  return <section className="secao">
    <header className="barra-secao"><h2>Fluxo de caixa</h2>
      {exportar && <BotaoExportar modo="fluxo" filtros={filtros} />}</header>
    <FiltrosFinanceiros modo="fluxo" aplicar={novos => { setFiltros(novos); setPagina(1) }} />
    <div className="estado">
      <p>Movimentações por data de liquidação. O mês atual é aplicado quando o período está vazio.</p>
      {indicadores?.dados && <Valores itens={[
        ['Entradas no período', indicadores.dados.entradas_periodo], ['Saídas no período', indicadores.dados.saidas_periodo],
      ]} />}
    </div>
    <EstadoFinanceiro consulta={consulta} vazio={consulta?.dados?.count === 0} />
    {consulta?.dados && consulta.dados.results.length > 0 && <>
      <FinanceiroTabela rotulo="Movimentações liquidadas" colunas={['Data', 'Descrição', 'Categoria', 'Origem', 'Conta', 'Natureza', 'Valor']}>
        {consulta.dados.results.map(item => <tr key={item.id}>
          <td>{dia(item.data)}</td><th scope="row">
            <a href={rotaFinanceiro + item.natureza + '/' + item.titulo_id + '/'}>{item.descricao}</a></th>
          <td>{item.categoria}</td><td>{origens[item.origem]}</td><td>{item.conta}</td>
          <td>{item.natureza === 'pagar' ? 'Saída' : 'Entrada'}</td><td>{moeda(item.valor)}</td>
        </tr>)}
      </FinanceiroTabela>
      <Paginacao dados={consulta.dados} pagina={pagina} mudar={setPagina} />
    </>}
  </section>
}

function CadastrosFinanceiros({ tipo, gerenciar }: { tipo: CadastroFinanceiro; gerenciar: boolean }) {
  const [pagina, setPagina] = useState(1)
  const [busca, setBusca] = useState('')
  const [revisao, atualizar] = useState(0)
  const [edicao, setEdicao] = useState<CategoriaFinanceira | ContaFinanceira>()
  const [aviso, setAviso] = useState('')
  const ehCategoria = tipo === 'categorias'
  const consulta = useConsulta(useCallback(async (signal: AbortSignal) =>
    ehCategoria ? apiFinanceiro.categorias(pagina, { q: busca }, signal)
      : apiFinanceiro.contas(pagina, { q: busca }, signal), [ehCategoria, pagina, busca]), revisao)

  return <>
    {gerenciar && <section className="secao estado">
      <h2>{edicao ? 'Editar' : 'Cadastrar'} {ehCategoria ? 'categoria financeira' : 'conta financeira'}</h2>
      <EnviarFinanceiro key={edicao?.id ?? 'novo-' + revisao} comChave={false}
        gravar={dados => apiFinanceiro.salvarCadastro(tipo, dados, edicao?.id)}
        preparar={campos => {
          const base = { nome: texto(campos, 'nome'), ativa: campos.has('ativa') }
          return edicao ? base : ehCategoria ? { ...base, natureza: texto(campos, 'natureza') }
            : { ...base, tipo: texto(campos, 'tipo'), inicio_em: texto(campos, 'inicio_em'), saldo_inicial: texto(campos, 'saldo_inicial') }
        }} concluir={() => {
          setEdicao(undefined)
          setAviso('Cadastro salvo.')
          setPagina(1)
          atualizar(valor => valor + 1)
        }} botao="Salvar cadastro">
        <label>Nome<input name="nome" required maxLength={100} defaultValue={edicao?.nome} autoFocus={Boolean(edicao)} /></label>
        {!edicao && (ehCategoria ?
          <label>Natureza<select name="natureza"><option value="pagar">A pagar</option><option value="receber">A receber</option></select></label>
          : <>
            <label>Tipo de conta<select name="tipo"><option value="caixa">Caixa demonstrativo</option>
              <option value="bancaria">Conta bancária demonstrativa</option></select></label>
            <label>Data inicial<input type="date" name="inicio_em" required /></label>
            <ValorFinanceiro nome="saldo_inicial" rotulo="Saldo inicial em R$" inicial="0.00" zero />
          </>)}
        <label className="filtro"><input name="ativa" type="checkbox" defaultChecked={edicao?.ativa ?? true} /> Ativa</label>
      </EnviarFinanceiro>
      {edicao && <div className="fin-acoes"><button type="button" onClick={() => setEdicao(undefined)}>Voltar ao cadastro</button></div>}
      {aviso && <p role="status">{aviso}</p>}
    </section>}
    <section className="secao">
      <header className="barra-secao"><h2>{ehCategoria ? 'Categorias financeiras' : 'Contas financeiras'}</h2>
        <label>Buscar pelo nome <input type="search" maxLength={100} value={busca}
          onChange={evento => { setBusca(evento.target.value); setPagina(1) }} /></label>
      </header>
      <EstadoFinanceiro consulta={consulta} vazio={consulta?.dados?.count === 0} />
      {consulta?.dados && consulta.dados.results.length > 0 && <>
        <FinanceiroTabela rotulo={ehCategoria ? 'Categorias financeiras' : 'Contas financeiras'}
          colunas={['Nome', ehCategoria ? 'Natureza' : 'Tipo', ...(!ehCategoria ? ['Saldo inicial', 'Data inicial'] : []),
            'Situação', ...(gerenciar ? ['Ações'] : [])]}>
          {consulta.dados.results.map(item => <tr key={item.id}>
            <th scope="row">#{item.id} · {item.nome}</th>
            {'natureza' in item ? <td>{naturezas[item.natureza]}</td> : <>
              <td>{item.tipo === 'caixa' ? 'Caixa' : 'Bancária'}</td>
              <td>{moeda(item.saldo_inicial)}</td><td>{dia(item.inicio_em)}</td></>}
            <td>{item.ativa ? 'Ativa' : 'Inativa'}</td>
            {gerenciar && <td><button type="button" aria-label={'Editar ' + item.nome} onClick={() => {
              setEdicao(item)
              setAviso('')
            }}>Editar</button></td>}
          </tr>)}
        </FinanceiroTabela>
        <Paginacao<ContaFinanceira | CategoriaFinanceira> dados={consulta.dados} pagina={pagina} mudar={setPagina} />
      </>}
    </section>
  </>
}
