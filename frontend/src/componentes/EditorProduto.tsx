import { useCallback, useEffect, useState, type FormEvent } from 'react'
import { api, mensagemErro } from '../servicos/api'
import type { Categoria } from '../tipos/painel'
import { useConsulta } from './Consulta'

export function EditorProduto({ id, categorias, fechar, aoSalvar }: {
  id?: number; categorias: Categoria[]; fechar: () => void; aoSalvar: () => void
}) {
  const [arquivo, setArquivo] = useState<File>()
  const [preview, setPreview] = useState('')
  const [erro, setErro] = useState('')
  const [ocupado, setOcupado] = useState(false)
  const consulta = useConsulta(useCallback((signal: AbortSignal) =>
    id ? api.produto(id, signal) : Promise.resolve(undefined), [id]))
  const produto = consulta?.dados

  useEffect(() => {
    if (!arquivo) {
      setPreview('')
      return
    }
    const url = URL.createObjectURL(arquivo)
    setPreview(url)
    return () => URL.revokeObjectURL(url)
  }, [arquivo])

  async function salvar(evento: FormEvent<HTMLFormElement>) {
    evento.preventDefault()
    setErro('')
    const dados = new FormData(evento.currentTarget)
    if (!arquivo) dados.delete('imagem')
    if (!dados.get('preco_custo')) dados.delete('preco_custo')
    if (!dados.get('categoria_id')) dados.delete('categoria_id')
    setOcupado(true)
    try {
      await api.salvarProduto(dados, id)
      aoSalvar()
    } catch (falha) {
      setErro(mensagemErro(falha))
    } finally {
      setOcupado(false)
    }
  }

  const foto = preview || produto?.imagem
  return <form className="secao editor-cadastro" onSubmit={salvar}>
    <h2>{id ? 'Editar produto' : 'Novo produto'}</h2>
    {id && !consulta && <p role="status">Carregando produto…</p>}
    {consulta?.erro && <p role="alert">{consulta.erro}</p>}
    {(!id || produto) && <fieldset disabled={ocupado}>
      <div className="grade-cadastro">
        <label>Nome<input name="nome" required maxLength={200} defaultValue={produto?.nome} /></label>
        <label>SKU<input name="sku" required maxLength={64} defaultValue={produto?.sku} /></label>
        <label>Categoria<select name="categoria_id" defaultValue={produto?.categoria_id ?? ''} required disabled={!categorias.length}>
          <option value="">Selecione</option>
          {produto && !categorias.some(item => item.id === produto.categoria_id) &&
            <option value={produto.categoria_id}>{produto.categoria}</option>}
          {categorias.map(item => <option key={item.id} value={item.id}>{item.nome}</option>)}
        </select></label>
        <label>Preço de venda (R$)<input name="preco_venda" type="number" required min=".01" max="99999999.99" step=".01"
          defaultValue={produto?.preco_venda} /></label>
        <label>{id ? 'Novo preço de custo (R$)' : 'Preço de custo (R$)'}<input name="preco_custo" type="number" required={!id}
          min="0" max="99999999.99" step=".01" />{id && <small>Deixe em branco para manter o valor.</small>}</label>
        <label>Estoque mínimo<input name="estoque_minimo" type="number" required min="0" max="2147483647" step="1"
          defaultValue={produto?.estoque_minimo ?? 0} /></label>
      </div>
      <p>Saldo de estoque: {produto?.estoque ?? 0} unidades</p>
      <label>Descrição<textarea name="descricao" rows={3} defaultValue={produto?.descricao} /></label>
      <label>Imagem<input name="imagem" type="file" accept=".jpg,.jpeg,.png,.webp" onChange={evento => {
        const imagem = evento.target.files?.[0]
        const invalida = imagem && (imagem.size > 4 * 1024 * 1024 || !/\.(jpe?g|png|webp)$/i.test(imagem.name))
        evento.target.setCustomValidity(invalida ? 'Escolha JPEG, PNG ou WebP de até 4 MiB.' : '')
        setArquivo(invalida ? undefined : imagem)
      }} /><small>JPEG, PNG ou WebP, até 4 MiB.</small></label>
      {foto && <img className="preview-produto" src={foto} alt="Pré-visualização do produto" />}
      {erro && <p role="alert">{erro}</p>}
      <div className="acoes-cadastro"><button className="botao">{ocupado ? 'Salvando…' : 'Salvar'}</button></div>
    </fieldset>}
    <button type="button" disabled={ocupado} onClick={fechar}>Fechar formulário</button>
  </form>
}
