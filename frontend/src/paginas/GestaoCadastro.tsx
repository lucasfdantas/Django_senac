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

const titulos = { produtos: 'Produtos', categorias: 'Categorias', estoque: 'Estoque', pedidos: 'Pedidos',
  fornecedores: 'Fornecedores', compras: 'Compras' }

export function GestaoCadastro({ secao, pedidoId, compraId }: { secao: keyof typeof titulos; pedidoId?: string; compraId?: string }) {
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
  const permitido = acesso && (acesso.permissoes[secao] ||
    (secao === 'estoque' && acesso.permissoes.historico_estoque))
  const id = pedidoId ?? compraId
  const retorno = encodeURIComponent('/gestao/' + secao + '/' + (id ? id + '/' : ''))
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
  </LayoutGerencial>
}
