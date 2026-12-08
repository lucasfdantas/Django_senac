import { createRoot } from 'react-dom/client'
import { PainelGerencial } from './paginas/PainelGerencial'
import { GestaoCadastro } from './paginas/GestaoCadastro'
import { PontoDeVenda } from './paginas/PontoDeVenda'
import './estilos.css'

const rota = location.pathname.replace(/\/$/, '')
const pedido = /^\/gestao\/pedidos(?:\/(\d+))?$/.exec(rota)
const compra = /^\/gestao\/compras(?:\/(\d+))?$/.exec(rota)
const caixa = /^\/gestao\/caixa(?:\/(historico|cadastros)|\/(\d+)(\/relatorio)?)?$/.exec(rota)
const financeiro = /^\/gestao\/financeiro(?:\/(pagar|receber|categorias|contas|fluxo|historico)(?:\/(\d+|novo|pdv))?)?$/.exec(rota)
const pagina = rota === '/gestao/pdv' ? <PontoDeVenda />
  : financeiro ? <GestaoCadastro secao="financeiro" rotaFinanceiro={financeiro[1]} detalheFinanceiro={financeiro[2]} />
  : caixa ? <GestaoCadastro secao="caixa" rotaCaixa={caixa[1]} sessaoId={caixa[2] ? Number(caixa[2]) : undefined}
    relatorio={Boolean(caixa[3])} />
  : rota === '/gestao/produtos' ? <GestaoCadastro secao="produtos" />
  : rota === '/gestao/categorias' ? <GestaoCadastro secao="categorias" />
  : rota === '/gestao/estoque' ? <GestaoCadastro secao="estoque" />
  : rota === '/gestao/fornecedores' ? <GestaoCadastro secao="fornecedores" />
  : compra ? <GestaoCadastro secao="compras" compraId={compra[1]} />
  : pedido ? <GestaoCadastro secao="pedidos" pedidoId={pedido[1]} /> : <PainelGerencial />
createRoot(document.getElementById('root')!).render(pagina)
