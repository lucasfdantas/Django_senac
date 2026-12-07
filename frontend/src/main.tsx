import { createRoot } from 'react-dom/client'
import { PainelGerencial } from './paginas/PainelGerencial'
import { GestaoCadastro } from './paginas/GestaoCadastro'
import './estilos.css'

const rota = location.pathname.replace(/\/$/, '')
const pedido = /^\/gestao\/pedidos(?:\/(\d+))?$/.exec(rota)
const pagina = rota === '/gestao/produtos' ? <GestaoCadastro secao="produtos" />
  : rota === '/gestao/categorias' ? <GestaoCadastro secao="categorias" />
  : rota === '/gestao/estoque' ? <GestaoCadastro secao="estoque" />
  : pedido ? <GestaoCadastro secao="pedidos" pedidoId={pedido[1]} /> : <PainelGerencial />
createRoot(document.getElementById('root')!).render(pagina)
