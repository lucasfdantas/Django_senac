import type { ReactNode } from 'react'
import type { Permissoes, Usuario } from '../tipos/painel'

export function LayoutGerencial({ usuario, permissoes, children }: {
  usuario?: Usuario; permissoes?: Permissoes; children: ReactNode
}) {
  return <div className="layout">
    <a className="atalho" href="#conteudo">Ir ao conteúdo</a>
    <aside className="lateral">
      <a className="marca" href="/gestao/"><span aria-hidden="true">T</span>TechStore</a>
      {usuario && <nav aria-label="Menu gerencial">
        <a href="/gestao/">Visão geral</a>
        {permissoes?.produtos && <a href="/gestao/produtos/">Produtos</a>}
        {permissoes?.categorias && <a href="/gestao/categorias/">Categorias</a>}
        {(permissoes?.estoque || permissoes?.historico_estoque) && <a href="/gestao/estoque/">Estoque</a>}
        {permissoes?.pedidos && <a href="/gestao/pedidos/">Pedidos</a>}
        {permissoes?.pdv && <a href="/gestao/pdv/">Ponto de venda</a>}
        {permissoes && Object.values(permissoes.caixa).some(Boolean) && <a href="/gestao/caixa/">Caixa</a>}
        {permissoes?.financeiro.consultar && <a href="/gestao/financeiro/">Financeiro</a>}
        {permissoes?.fornecedores && <a href="/gestao/fornecedores/">Fornecedores</a>}
        {permissoes?.compras && <a href="/gestao/compras/">Compras</a>}
      </nav>}
    </aside>
    <div className="corpo">
      <header className="cabecalho">
        <span>Gestão da loja</span>
        {usuario && <span className="usuario"><span aria-hidden="true">{usuario.nome.charAt(0).toUpperCase()}</span>{usuario.nome}</span>}
      </header>
      <main id="conteudo" tabIndex={-1}>{children}</main>
    </div>
  </div>
}
