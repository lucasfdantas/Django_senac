import { useEffect, useState } from 'react'
import { CardIndicador } from '../componentes/CardIndicador'
import { TabelaProdutos } from '../componentes/TabelaProdutos'
import { LayoutGerencial } from '../layouts/LayoutGerencial'
import { api, ErroApi } from '../servicos/api'
import type { Indicadores, Pagina, Permissoes, Produto, Usuario } from '../tipos/painel'

const proximo = encodeURIComponent('/gestao/')
const login = '/login/?confirmar_mfa=1&next=' + proximo

type Painel = { usuario: Usuario; indicadores: Indicadores; permissoes: Permissoes }
type Falha = 'sessao' | 'mfa' | 'permissao' | 'rede'

export function PainelGerencial() {
  const [painel, setPainel] = useState<Painel>()
  const [falha, setFalha] = useState<Falha>()
  const [tentativa, repetir] = useState(0)
  const [pagina, setPagina] = useState(1)
  const [baixo, setBaixo] = useState(false)
  const [lista, setLista] = useState<Pagina<Produto>>()
  const [falhaProdutos, setFalhaProdutos] = useState(false)
  const [tentativaProdutos, repetirProdutos] = useState(0)
  const habilitado = Boolean(painel)

  useEffect(() => {
    const controle = new AbortController()
    const { signal } = controle
    async function carregar() {
      let identidade = false
      try {
        const usuario = await api.usuario(signal)
        identidade = true
        const permissoes = await api.permissoes(signal)
        if (signal.aborted) return
        if (!permissoes.gerencial) {
          if (permissoes.pdv) {
            location.replace('/gestao/pdv/')
            return
          }
          if (Object.values(permissoes.caixa).some(Boolean)) {
            location.replace('/gestao/caixa/')
            return
          }
          if (permissoes.financeiro.consultar) {
            location.replace('/gestao/financeiro/')
            return
          }
          setFalha('permissao')
          return
        }
        const indicadores = await api.indicadores(signal)
        if (!signal.aborted) setPainel({ usuario, indicadores, permissoes })
      } catch (erro) {
        if (signal.aborted) return
        if (erro instanceof ErroApi && erro.codigo === 'mfa_necessario') setFalha('mfa')
        else if (erro instanceof ErroApi && [401, 403].includes(erro.status)) {
          setFalha(identidade ? 'permissao' : 'sessao')
        } else setFalha('rede')
      }
    }
    void carregar()
    return () => controle.abort()
  }, [tentativa])

  useEffect(() => {
    if (!habilitado) return
    const controle = new AbortController()
    const { signal } = controle
    api.produtos(pagina, baixo, signal).then(dados => {
      if (!signal.aborted) setLista(dados)
    }).catch((erro: unknown) => {
      if (signal.aborted) return
      if (erro instanceof ErroApi && [401, 403].includes(erro.status)) {
        setPainel(undefined)
        setLista(undefined)
        repetir(valor => valor + 1)
      } else setFalhaProdutos(true)
    })
    return () => controle.abort()
  }, [habilitado, pagina, baixo, tentativaProdutos])

  function atualizarLista(numero: number, somenteBaixo = baixo) {
    setLista(undefined)
    setFalhaProdutos(false)
    setPagina(numero)
    setBaixo(somenteBaixo)
    repetirProdutos(valor => valor + 1)
  }

  const indicadores = painel?.indicadores
  return <LayoutGerencial usuario={painel?.usuario} permissoes={painel?.permissoes}>
    <div className="titulo" id="visao"><h1>Visão geral</h1><p>Acompanhe o catálogo, o estoque e os pedidos da loja.</p></div>
    {falha && <div className="secao estado" role="alert">
      {falha === 'sessao' && <><h2>Entre para acessar o painel</h2><a className="botao" href={login}>Entrar com Django</a></>}
      {falha === 'mfa' && <><h2>Confirme a autenticação em duas etapas</h2><a className="botao" href={login}>Confirmar acesso</a></>}
      {falha === 'permissao' && <h2>Seu usuário não tem permissão para visualizar o painel.</h2>}
      {falha === 'rede' && <><h2>Falha ao carregar o painel</h2><button className="botao" onClick={() => {
        setFalha(undefined)
        repetir(valor => valor + 1)
      }}>Tentar novamente</button></>}
    </div>}
    {!falha && !painel && <p className="secao estado" role="status">Carregando painel…</p>}
    {indicadores && <>
      <dl className="indicadores" aria-label="Indicadores de produtos">
        <CardIndicador titulo="Total de produtos" valor={indicadores.total_produtos} />
        <CardIndicador titulo="Produtos ativos" valor={indicadores.produtos_ativos} />
        <CardIndicador titulo="Produtos inativos" valor={indicadores.produtos_inativos} />
        <CardIndicador titulo="Estoque baixo" valor={indicadores.estoque_baixo} alerta={indicadores.estoque_baixo > 0} />
      </dl>
      <section className="secao pedidos" id="pedidos" aria-labelledby="titulo-pedidos">
        <h2 id="titulo-pedidos">Pedidos por situação</h2>
        {indicadores.pedidos_por_status.every(([, quantidade]) => quantidade === 0) && <p>Nenhum pedido registrado.</p>}
        <dl>{indicadores.pedidos_por_status.map(([situacao, quantidade]) =>
          <div key={situacao}><dt>{situacao}</dt><dd>{quantidade.toLocaleString('pt-BR')}</dd></div>
        )}</dl>
      </section>
      <section className="secao produtos" id="produtos" aria-labelledby="titulo-produtos">
        <header className="barra-secao">
          <h2 id="titulo-produtos">Produtos</h2>
          <label className="filtro"><input type="checkbox" checked={baixo}
            onChange={evento => atualizarLista(1, evento.target.checked)} /> Somente estoque baixo</label>
        </header>
        {falhaProdutos && <div className="estado" role="alert"><p>Falha ao carregar produtos.</p>
          <button className="botao" onClick={() => atualizarLista(1)}>Tentar novamente</button></div>}
        {!falhaProdutos && !lista && <p className="estado" role="status">Carregando produtos…</p>}
        {lista && (lista.results.length ? <TabelaProdutos produtos={lista.results} />
          : <p className="estado" role="status">{baixo ? 'Nenhum produto com estoque baixo.' : 'Nenhum produto cadastrado.'}</p>)}
        {lista && (lista.previous || lista.next) && <nav className="paginacao" aria-label="Páginas de produtos">
          <button disabled={!lista.previous} onClick={() => atualizarLista(pagina - 1)}>Anterior</button>
          <span>Página {pagina} · {lista.count} produtos</span>
          <button disabled={!lista.next} onClick={() => atualizarLista(pagina + 1)}>Próxima</button>
        </nav>}
      </section>
    </>}
  </LayoutGerencial>
}

