import { useCallback, useEffect, useRef, useState } from 'react'
import { Paginacao, useConsulta } from '../componentes/Consulta'
import { api, ErroApi, mensagemErro } from '../servicos/api'
import type { MetodoPDV, ProdutoPDV, VendaPDV, VendaRegistrada } from '../tipos/painel'
import './ponto-de-venda.css'

const entrar = '/login/?confirmar_mfa=1&next=%2Fgestao%2Fpdv%2F'
const reais = new Intl.NumberFormat('pt-BR', { style: 'currency', currency: 'BRL' })
const metodos: Record<MetodoPDV, string> = { pix: 'Pix', debito: 'Débito', cartao: 'Crédito', dinheiro: 'Dinheiro' }
const emCentavos = (preco: string) => Math.round(Number(preco) * 100)

type Linha = { produto: ProdutoPDV; quantidade: number }
type Falha = { mensagem: string; sessao: boolean }

export function PontoDeVenda() {
  const acesso = useConsulta(useCallback(async (signal: AbortSignal) => {
    const [usuario, permissoes] = await Promise.all([api.usuario(signal), api.permissoes(signal)])
    return { usuario, permissoes }
  }, []))

  return <main className="pdv">
    <header className="pdv-cabecalho">
      <h1>TechStore <span aria-hidden="true">|</span> Ponto de venda</h1>
      {acesso?.dados && <div>
        <span>{acesso.dados.usuario.nome}</span>
        {Object.values(acesso.dados.permissoes.caixa).some(Boolean) && <a href="/gestao/caixa/">Controle de caixa</a>}
        {acesso.dados.permissoes.gerencial && <a href="/gestao/">Voltar à gestão</a>}
      </div>}
    </header>
    {!acesso && <p className="pdv-aviso" role="status">Confirmando acesso…</p>}
    {acesso?.erro && <p className="pdv-aviso" role="alert">{acesso.erro} <a href={entrar}>Entrar no PDV</a></p>}
    {acesso?.dados && (acesso.dados.permissoes.pdv
      ? <Caixa />
      : <p className="pdv-aviso" role="alert">Sua conta não tem permissão para operar o PDV.</p>)}
  </main>
}

function Caixa() {
  const [busca, setBusca] = useState('')
  const [categoria, setCategoria] = useState('')
  const [pagina, setPagina] = useState(1)
  const [paginaCategorias, setPaginaCategorias] = useState(1)
  const [revisao, atualizar] = useState(0)
  const [linhas, setLinhas] = useState<Linha[]>([])
  const [metodo, setMetodo] = useState<MetodoPDV>()
  const [recebido, setRecebido] = useState('')
  const [pendente, setPendente] = useState<VendaPDV>()
  const [ocupado, setOcupado] = useState(false)
  const enviando = useRef(false)
  const [venda, setVenda] = useState<VendaRegistrada>()
  const [falha, setFalha] = useState<Falha>()
  const produtos = useConsulta(useCallback((signal: AbortSignal) =>
    api.produtosPDV(pagina, busca, categoria, signal), [pagina, busca, categoria, revisao]))
  const categorias = useConsulta(useCallback((signal: AbortSignal) =>
    api.categoriasPDV(paginaCategorias, signal), [paginaCategorias, revisao]))
  const [revisaoCaixa, atualizarCaixa] = useState(0)
  const estadoCaixa = useConsulta(api.caixaPDV, revisaoCaixa)
  const sessao = estadoCaixa?.dados?.sessao
  const total = linhas.reduce((soma, { produto, quantidade }) => soma + emCentavos(produto.preco_venda) * quantidade, 0)
  const recebidoValido = metodo !== 'dinheiro' || (/^\d{1,8}(?:\.\d{1,2})?$/.test(recebido) && emCentavos(recebido) >= total)

  useEffect(() => {
    if (!pendente) return
    const protegerEnvio = (evento: BeforeUnloadEvent) => evento.preventDefault()
    window.addEventListener('beforeunload', protegerEnvio)
    return () => window.removeEventListener('beforeunload', protegerEnvio)
  }, [pendente])

  function selecionarCategoria(id: string) {
    setCategoria(id)
    setPagina(1)
  }

  function adicionar(produto: ProdutoPDV) {
    if (enviando.current || pendente) return
    const linha = linhas.find(item => item.produto.id === produto.id)
    if (linha && linha.produto.preco_venda !== produto.preco_venda) {
      setFalha({ mensagem: 'O preço mudou. Remova o item e adicione-o novamente para conferir o novo valor.', sessao: false })
      return
    }
    if ((!linha && linhas.length >= 100) || total + emCentavos(produto.preco_venda) > 9999999999) {
      setFalha({ mensagem: 'A venda atingiu o limite de itens ou de valor.', sessao: false })
      return
    }
    setVenda(undefined)
    setFalha(undefined)
    setLinhas(atuais => linha ? atuais.map(item => item.produto.id === produto.id
      ? { produto, quantidade: item.quantidade + 1 } : item) : [...atuais, { produto, quantidade: 1 }])
  }

  function reduzir(produto: number) {
    setLinhas(atuais => atuais.flatMap(item => {
      if (item.produto.id !== produto) return [item]
      return item.quantidade > 1 ? [{ ...item, quantidade: item.quantidade - 1 }] : []
    }))
  }

  function limpar() {
    setLinhas([])
    setMetodo(undefined)
    setRecebido('')
    setFalha(undefined)
  }

  function recarregarCatalogo() {
    setPagina(1)
    setPaginaCategorias(1)
    atualizar(valor => valor + 1)
  }

  async function finalizar() {
    const sessaoId = pendente?.sessao_id ?? sessao?.id
    if (enviando.current || !metodo || !linhas.length || !sessaoId || (!pendente && !recebidoValido)) return
    const dados = pendente ?? {
      chave: crypto.randomUUID(), metodo, total_exibido: (total / 100).toFixed(2),
      sessao_id: sessaoId, valor_recebido: metodo === 'dinheiro' ? recebido : null,
      itens: linhas.map(({ produto, quantidade }) => ({ produto: produto.id, quantidade })),
    }
    enviando.current = true
    setOcupado(true)
    setPendente(dados)
    setFalha(undefined)
    try {
      setVenda(await api.registrarVenda(dados))
      limpar()
      setPendente(undefined)
      selecionarCategoria('')
      recarregarCatalogo()
    } catch (erro) {
      const rejeitada = erro instanceof ErroApi && (erro.status === 400 ||
        ['revisar_venda', 'sem_caixa', 'sessao_encerrada', 'valor_recebido_invalido', 'limite_saldo'].includes(erro.codigo ?? ''))
      if (rejeitada) {
        setPendente(undefined)
        recarregarCatalogo()
        if (erro.codigo === 'sem_caixa' || erro.codigo === 'sessao_encerrada') atualizarCaixa(valor => valor + 1)
      }
      setFalha({
        mensagem: rejeitada ? mensagemErro(erro) : mensagemErro(erro) + ' Reenvie nesta aba com a conta que iniciou a venda.',
        sessao: erro instanceof ErroApi && (erro.status === 401 || erro.status === 403),
      })
    } finally {
      enviando.current = false
      setOcupado(false)
    }
  }

  return <div className="pdv-corpo">
    <section className="pdv-catalogo" aria-label="Catálogo do PDV">
      <input type="search" aria-label="Pesquisar produto, SKU ou código" placeholder="Pesquisar produto, SKU ou código…"
        maxLength={200} value={busca} onChange={evento => { setBusca(evento.target.value); setPagina(1) }} />
      <div className="pdv-categorias" role="group" aria-label="Categorias">
        <button type="button" aria-pressed={categoria === ''} onClick={() => selecionarCategoria('')}>Todos</button>
        {categorias?.dados?.results.map(item => <button key={item.id} type="button"
          aria-pressed={categoria === String(item.id)} onClick={() => selecionarCategoria(String(item.id))}>{item.nome}</button>)}
      </div>
      {categorias?.dados && <Paginacao dados={categorias.dados} pagina={paginaCategorias}
        mudar={numero => { setPaginaCategorias(numero); selecionarCategoria('') }} />}
      {(produtos?.erro || categorias?.erro) && <p className="pdv-aviso" role="alert">
        {produtos?.erro ?? categorias?.erro} <button type="button" onClick={recarregarCatalogo}>Recarregar</button>
      </p>}
      {!produtos && <p className="pdv-aviso" role="status">Carregando produtos…</p>}
      {produtos?.dados && (produtos.dados.results.length ? <>
        <div className="pdv-grade">
          {produtos.dados.results.map(produto => {
            const quantidade = linhas.find(linha => linha.produto.id === produto.id)?.quantidade ?? 0
            return <button key={produto.id} className="pdv-produto" type="button"
              aria-label={produto.nome + ', ' + reais.format(Number(produto.preco_venda)) + ', adicionar à venda'}
              disabled={Boolean(pendente) || quantidade >= produto.estoque} onClick={() => adicionar(produto)}>
              {produto.imagem ? <img src={produto.imagem} alt="" /> : <span className="pdv-icone" aria-hidden="true">📦</span>}
              <span>{produto.nome}</span>
              <strong>{reais.format(Number(produto.preco_venda))}</strong>
            </button>
          })}
        </div>
        <Paginacao dados={produtos.dados} pagina={pagina} mudar={setPagina} />
      </> : <p className="pdv-aviso" role="status">Nenhum produto disponível para esta busca.</p>)}
    </section>
    <section className="pdv-venda" aria-labelledby="venda-atual">
      <h2 id="venda-atual">Venda atual</h2>
      {!estadoCaixa && <p role="status">Consultando sessão de caixa…</p>}
      {sessao && <p className="pdv-nota">Caixa aberto · {sessao.nome_caixa} · Sessão #{sessao.id}</p>}
      {estadoCaixa?.dados && !sessao && <p className="pdv-nota" role="status">
        Abra uma sessão em <a href="/gestao/caixa/">Controle de caixa</a> para finalizar vendas.
        {' '}<button type="button" onClick={() => atualizarCaixa(valor => valor + 1)}>Verificar novamente</button>
      </p>}
      {estadoCaixa?.erro && <p role="alert">{estadoCaixa.erro}
        {' '}<button type="button" onClick={() => atualizarCaixa(valor => valor + 1)}>Verificar novamente</button>
      </p>}
      {linhas.length ? <ul className="pdv-itens">
        {linhas.map(({ produto, quantidade }) => <li key={produto.id}>
          <button type="button" disabled={Boolean(pendente)} onClick={() => reduzir(produto.id)}
            aria-label={'Reduzir quantidade de ' + produto.nome}>−</button>
          <span>{quantidade}× {produto.nome}</span>
          <span>{reais.format(emCentavos(produto.preco_venda) * quantidade / 100)}</span>
        </li>)}
      </ul> : <p className="pdv-vazio">Adicione um produto para começar.</p>}
      <p className="pdv-total" aria-live="polite">Total <strong>{reais.format(total / 100)}</strong></p>
      <div className="pdv-metodos" role="group" aria-label="Método de pagamento informado">
        {(Object.entries(metodos) as [MetodoPDV, string][]).map(([id, nome]) => <button key={id} type="button"
          disabled={Boolean(pendente)} aria-pressed={metodo === id} onClick={() => setMetodo(id)}>{nome}</button>)}
      </div>
      <p className="pdv-nota">Registre o método usado para receber a venda.</p>
      {metodo === 'dinheiro' && <label className="pdv-nota">Valor recebido em dinheiro
        <input type="number" inputMode="decimal" min="0.01" max="99999999.99" step="0.01" value={recebido}
          disabled={Boolean(pendente)} onChange={evento => setRecebido(evento.target.value)} />
        {recebido && !recebidoValido && <span> Informe um valor válido, igual ou maior que o total.</span>}
      </label>}
      <button className="pdv-finalizar" type="button"
        disabled={ocupado || !linhas.length || !metodo || (!pendente && (!sessao || !recebidoValido))}
        onClick={() => void finalizar()}>{ocupado ? 'Registrando…' : pendente ? 'Reenviar venda' : 'Finalizar venda'}</button>
      <button className="pdv-limpar" type="button" disabled={!linhas.length || Boolean(pendente)}
        onClick={limpar}>Limpar venda</button>
      {venda && <p className="pdv-confirmacao" role="status">
        Venda #{venda.id} registrada · {metodos[venda.metodo]} · {reais.format(Number(venda.total))}
        {venda.troco !== null && <> · Troco {reais.format(Number(venda.troco))}</>}
      </p>}
      {falha && <p className="pdv-erro" role="alert">{falha.mensagem}
        {falha.sessao && <> <a href={entrar} target="_blank" rel="noopener">Renovar sessão em outra aba</a></>}
      </p>}
    </section>
  </div>
}
