import { useCallback, useState, type FormEvent } from 'react'
import { Paginacao, useConsulta } from '../componentes/Consulta'
import { api, mensagemErro } from '../servicos/api'
import type { Categoria, Permissoes } from '../tipos/painel'

export function GerenciarCategorias({ permissoes }: { permissoes: Permissoes }) {
  const [pagina, setPagina] = useState(1)
  const [busca, setBusca] = useState('')
  const [revisao, atualizar] = useState(0)
  const [editor, abrirEditor] = useState<Categoria | 'novo'>()
  const [mensagem, setMensagem] = useState('')
  const [erro, setErro] = useState('')
  const [ocupado, setOcupado] = useState(false)
  const consulta = useConsulta(useCallback(
    (signal: AbortSignal) => api.categorias(pagina, busca, signal), [pagina, busca, revisao]))

  async function salvar(evento: FormEvent<HTMLFormElement>) {
    evento.preventDefault()
    const form = new FormData(evento.currentTarget)
    setOcupado(true)
    setErro('')
    try {
      await api.salvarCategoria({
        nome: String(form.get('nome')).trim(), descricao: String(form.get('descricao')),
      }, editor === 'novo' ? undefined : editor?.id)
      abrirEditor(undefined)
      setMensagem('Categoria salva.')
      setPagina(1)
      atualizar(valor => valor + 1)
    } catch (falha) {
      setErro(mensagemErro(falha))
    } finally {
      setOcupado(false)
    }
  }

  const categoria = editor === 'novo' ? undefined : editor
  return <>
    <div className="barra-cadastro">
      <form className="filtros-cadastro" onSubmit={evento => {
        evento.preventDefault()
        setBusca(String(new FormData(evento.currentTarget).get('q')).trim())
        setPagina(1)
      }}><label>Buscar por nome<input name="q" type="search" maxLength={100} /></label><button>Pesquisar</button></form>
      {permissoes.criar_categoria && <button className="botao" disabled={ocupado} onClick={() => { setErro(''); abrirEditor('novo') }}>Nova categoria</button>}
    </div>
    {mensagem && <p role="status" className="secao estado">{mensagem}</p>}
    {editor && <form key={categoria?.id ?? 'novo'} className="secao editor-cadastro" onSubmit={salvar}>
      <h2>{categoria ? 'Editar categoria' : 'Nova categoria'}</h2>
      <fieldset disabled={ocupado}>
        <label>Nome<input name="nome" required maxLength={100} defaultValue={categoria?.nome} /></label>
        <label>Descrição<textarea name="descricao" rows={3} defaultValue={categoria?.descricao} /></label>
        {erro && <p role="alert">{erro}</p>}
        <div className="acoes-cadastro"><button className="botao">{ocupado ? 'Salvando…' : 'Salvar'}</button>
          <button type="button" onClick={() => abrirEditor(undefined)}>Cancelar</button></div>
      </fieldset>
    </form>}
    <section className="secao" aria-label="Lista de categorias">
      {!consulta && <p className="estado" role="status">Carregando categorias…</p>}
      {consulta?.erro && <p className="estado" role="alert">{consulta.erro} <button onClick={() => atualizar(valor => valor + 1)}>Tentar novamente</button></p>}
      {consulta?.dados && (consulta.dados.results.length ? <>
        <div className="tabela-scroll" tabIndex={0} role="region" aria-label="Tabela de categorias"><table>
          <thead><tr><th scope="col">Nome</th><th scope="col">Descrição</th>{permissoes.editar_categoria && <th scope="col">Ações</th>}</tr></thead>
          <tbody>{consulta.dados.results.map(item => <tr key={item.id}><th scope="row">{item.nome}</th>
            <td>{item.descricao || '—'}</td>{permissoes.editar_categoria && <td>
              <button disabled={ocupado} onClick={() => { setErro(''); abrirEditor(item) }}>Editar <span className="sr-only">{item.nome}</span></button></td>}</tr>)}</tbody>
        </table></div><Paginacao dados={consulta.dados} pagina={pagina} mudar={setPagina} />
      </> : <p className="estado" role="status">Nenhuma categoria encontrada.</p>)}
    </section>
  </>
}
