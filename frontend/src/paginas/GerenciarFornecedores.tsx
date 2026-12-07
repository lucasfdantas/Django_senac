import { useCallback, useState, type FormEvent } from 'react'
import { Paginacao, useConsulta } from '../componentes/Consulta'
import { api, mensagemErro } from '../servicos/api'
import type { DadosFornecedor, Permissoes } from '../tipos/painel'

const campos = [
  { nome: 'nome', rotulo: 'Nome ou razão social', max: 160 },
  { nome: 'fantasia', rotulo: 'Nome fantasia', max: 160 },
  { nome: 'documento', rotulo: 'CPF ou CNPJ', max: 24 },
  { nome: 'email', rotulo: 'E-mail', max: 254, tipo: 'email' },
  { nome: 'telefone', rotulo: 'Telefone', max: 24, tipo: 'tel' },
  { nome: 'endereco', rotulo: 'Endereço', max: 300 },
  { nome: 'observacoes', rotulo: 'Observações', max: 500 },
] as const

export function GerenciarFornecedores({ permissoes }: { permissoes: Permissoes }) {
  const [pagina, paginar] = useState(1)
  const [q, buscar] = useState('')
  const [revisao, atualizar] = useState(0)
  const [aberto, abrir] = useState<number>()
  const [mensagem, setMensagem] = useState('')
  const lista = useConsulta(useCallback((signal: AbortSignal) => api.fornecedores(pagina, { q }, signal),
    [pagina, q, revisao]))
  return <>
    <form className="secao barra-secao filtros-cadastro" onSubmit={evento => {
      evento.preventDefault()
      buscar(String(new FormData(evento.currentTarget).get('q')).trim())
      paginar(1)
    }}>
      <label>Nome ou fantasia<input type="search" name="q" maxLength={160} /></label>
      <button>Pesquisar</button>
      {permissoes.criar_fornecedor && <button type="button" onClick={() => abrir(0)}>Novo fornecedor</button>}
    </form>
    {mensagem && <p role="status" className="estado">{mensagem}</p>}
    {aberto !== undefined && <FormularioFornecedor key={aberto} id={aberto}
      editavel={aberto ? permissoes.editar_fornecedor : permissoes.criar_fornecedor}
      fechar={() => abrir(undefined)} salvo={() => {
        abrir(undefined)
        setMensagem('Fornecedor salvo.')
        atualizar(n => n + 1)
      }} />}
    <section className="secao" aria-label="Fornecedores cadastrados">
      {!lista && <p role="status" className="estado">Carregando fornecedores.</p>}
      {lista?.erro && <p role="alert" className="estado">{lista.erro}</p>}
      {lista?.dados && (lista.dados.results.length ? <>
        <div className="tabela-scroll" tabIndex={0} role="region" aria-label="Tabela de fornecedores"><table>
          <thead><tr><th scope="col">Nome</th><th scope="col">Fantasia</th><th scope="col">Situação</th><th scope="col">Ações</th></tr></thead>
          <tbody>{lista.dados.results.map(item => <tr key={item.id}>
            <th scope="row">{item.nome}</th><td>{item.fantasia || '—'}</td>
            <td>{item.ativo ? 'Ativo' : 'Inativo'}</td>
            <td><button onClick={() => abrir(item.id)} aria-label={'Abrir ' + item.nome}>Abrir</button></td>
          </tr>)}</tbody>
        </table></div>
        <Paginacao dados={lista.dados} pagina={pagina} mudar={paginar} />
      </> : <p className="estado">Nenhum fornecedor encontrado.</p>)}
    </section>
  </>
}

function FormularioFornecedor({ id, editavel, fechar, salvo }: {
  id: number; editavel: boolean; fechar: () => void; salvo: () => void
}) {
  const [erro, setErro] = useState('')
  const [ocupado, setOcupado] = useState(false)
  const consulta = useConsulta(useCallback((signal: AbortSignal) =>
    id ? api.fornecedor(id, signal) : Promise.resolve(undefined), [id]))
  const dados = consulta?.dados
  async function gravar(evento: FormEvent<HTMLFormElement>) {
    evento.preventDefault()
    const form = new FormData(evento.currentTarget)
    const ativo = form.has('ativo')
    if (dados?.ativo && !ativo && !window.confirm('Desativar este fornecedor?')) return
    const valores: Partial<DadosFornecedor> = { ativo }
    for (const campo of campos) valores[campo.nome] = String(form.get(campo.nome) ?? '').trim()
    setOcupado(true)
    setErro('')
    try {
      await api.salvarFornecedor(valores, id || undefined)
      salvo()
    } catch (falha) {
      setErro(mensagemErro(falha))
    } finally {
      setOcupado(false)
    }
  }
  return <form className="secao editor-cadastro" onSubmit={gravar}>
    <h2>{id ? 'Ficha do fornecedor' : 'Novo fornecedor'}</h2>
    {id !== 0 && !consulta && <p role="status">Carregando ficha.</p>}
    {consulta?.erro && <p role="alert">{consulta.erro}</p>}
    {(!id || dados) && <fieldset disabled={ocupado || !editavel}>
      <div className="grade-cadastro">{campos.map(campo => <label key={campo.nome}>{campo.rotulo}
        <input name={campo.nome} required={campo.nome === 'nome'} maxLength={campo.max}
          type={'tipo' in campo ? campo.tipo : 'text'} defaultValue={dados?.[campo.nome]} />
      </label>)}</div>
      <label className="filtro"><input type="checkbox" name="ativo" defaultChecked={dados?.ativo ?? true} /> Ativo</label>
      {editavel && <div><button className="botao">{ocupado ? 'Salvando' : 'Salvar'}</button></div>}
    </fieldset>}
    {erro && <p role="alert">{erro}</p>}
    <button type="button" disabled={ocupado} onClick={fechar}>Fechar ficha</button>
  </form>
}
