import { useCallback, useState } from 'react'
import { Paginacao, useConsulta } from '../componentes/Consulta'
import { EditorProduto } from '../componentes/EditorProduto'
import { TabelaProdutos } from '../componentes/TabelaProdutos'
import { api, mensagemErro } from '../servicos/api'
import type { Categoria, Permissoes, Produto } from '../tipos/painel'

async function consultarCategorias(signal: AbortSignal) {
  const categorias: Categoria[] = []
  for (let pagina = 1; ; pagina++) {
    const dados = await api.categorias(pagina, '', signal)
    categorias.push(...dados.results)
    if (!dados.next) return categorias
  }
}

export function GerenciarProdutos({ permissoes }: { permissoes: Permissoes }) {
  const [pagina, setPagina] = useState(1)
  const [revisao, atualizar] = useState(0)
  const [filtro, setFiltro] = useState({ q: '', categoria: '', ativo: '', baixo: false })
  const [editor, abrirEditor] = useState<number | 'novo'>()
  const [mensagem, setMensagem] = useState('')
  const [erro, setErro] = useState('')
  const [ocupado, setOcupado] = useState(false)
  const consulta = useConsulta(useCallback((signal: AbortSignal) => api.produtos(
    pagina, filtro.baixo, signal, { q: filtro.q, categoria: filtro.categoria, ativo: filtro.ativo },
  ), [pagina, filtro, revisao]))
  const categorias = useConsulta(useCallback((signal: AbortSignal) =>
    permissoes.categorias ? consultarCategorias(signal) : Promise.resolve([]), [permissoes.categorias, revisao]))

  function concluir(texto: string) {
    setMensagem(texto)
    setPagina(1)
    atualizar(valor => valor + 1)
  }

  async function mudarSituacao(produto: Produto) {
    if (produto.ativo && !window.confirm('Desativar “' + produto.nome + '” e retirar do catálogo?')) return
    setOcupado(true)
    setErro('')
    setMensagem('')
    try {
      await api.salvarProduto({ ativo: !produto.ativo }, produto.id)
      concluir(produto.ativo ? 'Produto desativado.' : 'Produto ativado.')
    } catch (falha) {
      setErro(mensagemErro(falha))
    } finally {
      setOcupado(false)
    }
  }

  return <>
    <div className="barra-cadastro">
      <form className="filtros-cadastro" onSubmit={evento => {
        evento.preventDefault()
        const form = new FormData(evento.currentTarget)
        setFiltro({
          q: String(form.get('q')).trim(), categoria: String(form.get('categoria') ?? ''),
          ativo: String(form.get('ativo')), baixo: form.has('baixo'),
        })
        setPagina(1)
      }}>
        <label>Nome ou SKU<input name="q" type="search" maxLength={200} /></label>
        {permissoes.categorias && <label>Categoria<select name="categoria" disabled={!categorias?.dados}>
          <option value="">Todas</option>
          {categorias?.dados?.map(item => <option value={item.id} key={item.id}>{item.nome}</option>)}
        </select></label>}
        <label>Situação<select name="ativo"><option value="">Todas</option><option value="1">Ativos</option>
          <option value="0">Inativos</option></select></label>
        <label className="filtro"><input type="checkbox" name="baixo" /> Estoque baixo</label>
        <button>Filtrar</button>
      </form>
      {permissoes.criar_produto && <button className="botao" disabled={ocupado || !categorias?.dados?.length}
        onClick={() => abrirEditor('novo')}>Novo produto</button>}
    </div>
    {categorias?.erro && <p role="alert">{categorias.erro} <button onClick={() => atualizar(valor => valor + 1)}>Recarregar</button></p>}
    {permissoes.criar_produto && !permissoes.categorias && <p>O cadastro pelo painel exige acesso à lista de categorias.</p>}
    {permissoes.criar_produto && permissoes.categorias && categorias?.dados?.length === 0 && <p>Cadastre uma categoria para criar produtos.</p>}
    {mensagem && <p role="status" className="secao estado">{mensagem}</p>}
    {erro && <p role="alert" className="secao estado">{erro}</p>}
    {editor && <EditorProduto key={editor} id={editor === 'novo' ? undefined : editor} categorias={categorias?.dados ?? []}
      fechar={() => abrirEditor(undefined)} aoSalvar={() => {
        abrirEditor(undefined)
        concluir('Produto salvo.')
      }} />}
    <section className="secao" aria-label="Lista de produtos">
      {!consulta && <p className="estado" role="status">Carregando produtos…</p>}
      {consulta?.erro && <p className="estado" role="alert">{consulta.erro} <button onClick={() => atualizar(valor => valor + 1)}>Tentar novamente</button></p>}
      {consulta?.dados && (consulta.dados.results.length ? <>
        <TabelaProdutos produtos={consulta.dados.results} acoes={permissoes.editar_produto ? produto => <>
          <button disabled={ocupado} aria-label={'Editar ' + produto.nome} onClick={() => abrirEditor(produto.id)}>Editar</button>
          <button disabled={ocupado || Boolean(editor)} aria-label={(produto.ativo ? 'Desativar ' : 'Ativar ') + produto.nome}
            onClick={() => void mudarSituacao(produto)}>{produto.ativo ? 'Desativar' : 'Ativar'}</button>
        </> : undefined} />
        <Paginacao dados={consulta.dados} pagina={pagina} mudar={setPagina} />
      </> : <p className="estado" role="status">Nenhum produto encontrado.</p>)}
    </section>
  </>
}
