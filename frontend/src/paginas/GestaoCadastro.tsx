import { useEffect, useState } from 'react'
import { LayoutGerencial } from '../layouts/LayoutGerencial'
import { api } from '../servicos/api'
import type { Permissoes, Usuario } from '../tipos/painel'
import { GerenciarProdutos } from './GerenciarProdutos'
import { GerenciarCategorias } from './GerenciarCategorias'
import { GerenciarEstoque } from './GerenciarEstoque'
import { DetalhePedido, ListaPedidos } from './GerenciarPedidos'
import { GerenciarFornecedores } from './GerenciarFornecedores'
import { DetalheCompra, ListaCompras } from './GerenciarCompras'
import { CadastroDeCaixas, CaixaAtual, DetalheCaixa, HistoricoCaixa } from './GestaoCaixa'
import { GestaoFinanceiro } from './GestaoFinanceiro'

const titulos = { produtos: 'Produtos', categorias: 'Categorias', estoque: 'Estoque', pedidos: 'Pedidos',
  fornecedores: 'Fornecedores', compras: 'Compras', caixa: 'Controle de caixa', financeiro: 'Financeiro' }

export function GestaoCadastro({ secao, pedidoId, compraId, rotaCaixa, sessaoId, relatorio, rotaFinanceiro, detalheFinanceiro }: {
  secao: keyof typeof titulos; pedidoId?: string; compraId?: string;
  rotaCaixa?: string; sessaoId?: number; relatorio?: boolean
  rotaFinanceiro?: string; detalheFinanceiro?: string
}) {
  const [acesso, setAcesso] = useState<{ usuario: Usuario; permissoes: Permissoes }>()
  const [erro, setErro] = useState(false)
  useEffect(() => {
    const controle = new AbortController()
    Promise.all([api.usuario(controle.signal), api.permissoes(controle.signal)])
      .then(([usuario, permissoes]) => setAcesso({ usuario, permissoes }))
      .catch(() => { if (!controle.signal.aborted) setErro(true) })
    return () => controle.abort()
  }, [])
  const titulo = titulos[secao]
  const permitido = acesso && (secao === 'caixa' ? Object.values(acesso.permissoes.caixa).some(Boolean)
    : secao === 'financeiro' ? acesso.permissoes.financeiro.consultar
    : acesso.permissoes[secao] || (secao === 'estoque' && acesso.permissoes.historico_estoque))
  const retorno = encodeURIComponent(location.pathname)
  return <LayoutGerencial usuario={acesso?.usuario} permissoes={acesso?.permissoes}>
    <div className="titulo"><h1>{titulo}</h1></div>
    {erro && <div role="alert" className="secao estado"><p>Não foi possível confirmar o acesso.</p>
      <a className="botao" href={'/login/?confirmar_mfa=1&next=' + retorno}>Entrar com Django</a></div>}
    {!acesso && !erro && <p role="status">Confirmando acesso…</p>}
    {acesso && !permitido && <p role="alert">Você não tem permissão para consultar {titulo.toLowerCase()}.</p>}
    {acesso && permitido && secao === 'produtos' && <GerenciarProdutos permissoes={acesso.permissoes} />}
    {acesso && permitido && secao === 'categorias' && <GerenciarCategorias permissoes={acesso.permissoes} />}
    {acesso && permitido && secao === 'estoque' && <GerenciarEstoque permissoes={acesso.permissoes} />}
    {acesso && permitido && secao === 'pedidos' && (pedidoId
      ? <DetalhePedido id={pedidoId} permissoes={acesso.permissoes} />
      : <ListaPedidos permissoes={acesso.permissoes} />)}
    {acesso && permitido && secao === 'fornecedores' && <GerenciarFornecedores permissoes={acesso.permissoes} />}
    {acesso && permitido && secao === 'compras' && (compraId
      ? <DetalheCompra id={compraId} permissoes={acesso.permissoes} />
      : <ListaCompras permissoes={acesso.permissoes} />)}
    {acesso && permitido && secao === 'caixa' &&
      <AreaCaixa permissoes={acesso.permissoes.caixa} rota={rotaCaixa} id={sessaoId} relatorio={relatorio ?? false} />}
    {acesso && permitido && secao === 'financeiro' &&
      <GestaoFinanceiro permissoes={acesso.permissoes} pagina={rotaFinanceiro ?? ''} detalhe={detalheFinanceiro} />}
  </LayoutGerencial>
}

function AreaCaixa({ permissoes, rota, id, relatorio }: {
  permissoes: Permissoes['caixa']; rota?: string; id?: number; relatorio: boolean
}) {
  const consulta = permissoes.proprio || permissoes.outros
  const sessaoAtual = consulta || permissoes.abrir
  const pagina = id ? 'detalhe' : rota ?? (sessaoAtual ? 'atual' : 'cadastros')
  return <>
    <nav className="caixa-nav caixa-acoes" aria-label="Controle de caixa">
      {sessaoAtual && <a href="/gestao/caixa/" aria-current={pagina === 'atual' ? 'page' : undefined}>Sessão atual</a>}
      {consulta && <a href="/gestao/caixa/historico/" aria-current={pagina === 'historico' ? 'page' : undefined}>Histórico</a>}
      {permissoes.gerenciar && <a href="/gestao/caixa/cadastros/" aria-current={pagina === 'cadastros' ? 'page' : undefined}>Cadastros</a>}
    </nav>
    {pagina === 'atual' && sessaoAtual ? <CaixaAtual permissoes={permissoes} />
      : pagina === 'historico' && consulta ? <HistoricoCaixa permissoes={permissoes} />
      : pagina === 'cadastros' && permissoes.gerenciar ? <CadastroDeCaixas />
      : id && consulta && (!relatorio || permissoes.relatorios) ? <DetalheCaixa id={id} relatorio={relatorio} permissoes={permissoes} />
      : <p role="alert" className="estado">Sua conta precisa da permissão correspondente a esta tela de caixa.</p>}
  </>
}
