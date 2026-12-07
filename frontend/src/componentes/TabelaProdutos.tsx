import type { ReactNode } from 'react'
import type { Produto } from '../tipos/painel'

const moeda = new Intl.NumberFormat('pt-BR', { style: 'currency', currency: 'BRL' })

export function TabelaProdutos({ produtos, acoes }: {
  produtos: Produto[]; acoes?: (produto: Produto) => ReactNode
}) {
  return <div className="tabela-scroll" tabIndex={0} role="region" aria-label="Tabela de estoque dos produtos">
    <table>
      <thead><tr>
        <th scope="col">Produto</th><th scope="col">Categoria</th><th scope="col">Preço de venda</th>
        <th scope="col">Estoque / mínimo</th><th scope="col">Situação</th>{acoes && <th scope="col">Ações</th>}
      </tr></thead>
      <tbody>{produtos.map(produto => <tr key={produto.id}>
        <th scope="row">{produto.nome}<small>{produto.sku}</small></th>
        <td>{produto.categoria}</td>
        <td>{moeda.format(Number(produto.preco_venda))}</td>
        <td>{produto.estoque} / {produto.estoque_minimo}{produto.estoque_baixo &&
          <small className="baixo">{produto.estoque === 0 ? 'Esgotado' : 'Estoque baixo'}</small>}</td>
        <td><span className={produto.ativo ? 'selo ativo' : 'selo'}>{produto.ativo ? 'Ativo' : 'Inativo'}</span></td>
        {acoes && <td><div className="acoes-cadastro">{acoes(produto)}</div></td>}
      </tr>)}</tbody>
    </table>
  </div>
}
