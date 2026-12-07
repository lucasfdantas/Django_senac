import { createRoot } from 'react-dom/client'
import { PainelGerencial } from './paginas/PainelGerencial'
import { GestaoCadastro } from './paginas/GestaoCadastro'
import { PontoDeVenda } from './paginas/PontoDeVenda'
import './estilos.css'

const rota = location.pathname.replace(/\/$/, '')
const pedido = /^\/gestao\/pedidos(?:\/(\d+))?$/.exec(rota)
const compra = /^\/gestao\/compras(?:\/(\d+))?$/.exec(rota)
const pagina = rota === '/gestao/pdv' ? <PontoDeVenda />
  : rota === '/gestao/produtos' ? <GestaoCadastro secao="produtos" />
  : rota === '/gestao/categorias' ? <GestaoCadastro secao="categorias" />
  : rota === '/gestao/estoque' ? <GestaoCadastro secao="estoque" />
  : rota === '/gestao/fornecedores' ? <GestaoCadastro secao="fornecedores" />
  : compra ? <GestaoCadastro secao="compras" compraId={compra[1]} />
  : pedido ? <GestaoCadastro secao="pedidos" pedidoId={pedido[1]} /> : <PainelGerencial />
createRoot(document.getElementById('root')!).render(pagina)
