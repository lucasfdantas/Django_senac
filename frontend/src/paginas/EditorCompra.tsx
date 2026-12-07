import { useCallback, useRef, useState, type FormEvent } from 'react'
import { Paginacao, useConsulta } from '../componentes/Consulta'
import { api, mensagemErro } from '../servicos/api'
import type { CompraDetalhe, DadosCompra, Pagina } from '../tipos/painel'

type Opcao = { id: number; nome: string }
type BuscarOpcoes = (pagina: number, q: string, signal: AbortSignal) => Promise<Pagina<Opcao>>
const buscarFornecedores: BuscarOpcoes = (pagina, q, signal) => api.opcoesCompra('fornecedores', pagina, q, signal)
const buscarProdutos: BuscarOpcoes = (pagina, q, signal) => api.opcoesCompra('produtos', pagina, q, signal)
const moeda = new Intl.NumberFormat('pt-BR', { style: 'currency', currency: 'BRL' })

export function SelecionarRegistro({ rotulo, selecionado, mudar, buscar }: {
  rotulo: string; selecionado?: Opcao; mudar: (opcao?: Opcao) => void; buscar: BuscarOpcoes
}) {
  const [q, pesquisar] = useState('')
  const [pagina, paginar] = useState(1)
  const consulta = useConsulta(useCallback((signal: AbortSignal) => buscar(pagina, q, signal), [buscar, pagina, q]))
  const opcoes = consulta?.dados?.results ?? []
  return <div>
    <label>Buscar {rotulo.toLowerCase()}
      <input type="search" value={q} maxLength={100} onChange={evento => {
        pesquisar(evento.target.value)
        paginar(1)
      }} />
    </label>
    <label>{rotulo}
      <select required value={selecionado?.id ?? ''} onChange={evento =>
        mudar(opcoes.find(opcao => opcao.id === Number(evento.target.value)))}>
        <option value="">Selecione</option>
        {selecionado && !opcoes.some(opcao => opcao.id === selecionado.id) &&
          <option value={selecionado.id}>{selecionado.nome}</option>}
        {opcoes.map(opcao => <option key={opcao.id} value={opcao.id}>{opcao.nome}</option>)}
      </select>
    </label>
    {!consulta && <small role="status">Carregando opções.</small>}
    {consulta?.erro && <small role="alert">{consulta.erro}</small>}
    {consulta?.dados && (opcoes.length ? <Paginacao dados={consulta.dados} pagina={pagina} mudar={paginar} />
      : <small>Nenhuma opção encontrada.</small>)}
  </div>
}

type Linha = { chave: number; produto?: Opcao; quantidade: string; custo: string }

function dataLocal() {
  const hoje = new Date()
  return new Date(hoje.getTime() - hoje.getTimezoneOffset() * 60_000).toISOString().slice(0, 10)
}

export function EditorCompra({ compra, fechar, salvo }: {
  compra?: CompraDetalhe; fechar: () => void; salvo: (compra: CompraDetalhe) => void
}) {
  const [fornecedor, selecionarFornecedor] = useState<Opcao | undefined>(compra &&
    { id: compra.fornecedor_id, nome: compra.fornecedor_nome })
  const [linhas, setLinhas] = useState<Linha[]>(compra?.itens.map(item => ({
    chave: item.id, produto: { id: item.produto_id, nome: item.produto_nome },
    quantidade: String(item.quantidade), custo: item.custo_unitario ?? '',
  })) ?? [{ chave: 0, quantidade: '1', custo: '' }])
  const proxima = useRef(Math.max(...linhas.map(linha => linha.chave), 0) + 1)
  const [ocupado, setOcupado] = useState(false)
  const [erro, setErro] = useState('')
  const estimativa = (linha: Linha) => Number(linha.quantidade) * Number(linha.custo)

  function editar(chave: number, valores: Partial<Linha>) {
    setLinhas(anteriores => anteriores.map(linha => linha.chave === chave ? { ...linha, ...valores } : linha))
  }

  async function gravar(evento: FormEvent<HTMLFormElement>) {
    evento.preventDefault()
    if (ocupado) return
    setErro('')
    const form = new FormData(evento.currentTarget)
    const produtos = linhas.map(linha => linha.produto?.id ?? 0)
    if (!fornecedor || produtos.includes(0) || new Set(produtos).size !== produtos.length) {
      setErro('Selecione o fornecedor e um produto diferente para cada item.')
      return
    }
    const dados: DadosCompra = {
      fornecedor_id: fornecedor.id, data: String(form.get('data')),
      referencia: String(form.get('referencia')).trim(), observacoes: String(form.get('observacoes')).trim(),
      itens: linhas.map((linha, i) => ({
        produto_id: produtos[i], quantidade: Number(linha.quantidade), custo_unitario: linha.custo,
      })),
    }
    setOcupado(true)
    try {
      salvo(await api.salvarCompra(dados, compra?.id))
    } catch (falha) {
      setErro(mensagemErro(falha))
    } finally {
      setOcupado(false)
    }
  }

  return <form className="secao editor-cadastro" onSubmit={gravar}>
    <h2>{compra ? 'Editar rascunho' : 'Nova compra'}</h2>
    <fieldset disabled={ocupado}>
      <div className="grade-cadastro">
        <SelecionarRegistro rotulo="Fornecedor" selecionado={fornecedor} mudar={selecionarFornecedor}
          buscar={buscarFornecedores} />
        <label>Data<input name="data" type="date" required defaultValue={compra?.data ?? dataLocal()} /></label>
        <label>Referência documental<input name="referencia" maxLength={100} defaultValue={compra?.referencia} /></label>
        <label>Observações<textarea name="observacoes" maxLength={500} defaultValue={compra?.observacoes} /></label>
      </div>
      {linhas.map((linha, i) => <fieldset key={linha.chave} className="grade-cadastro">
        <legend>Item {i + 1}</legend>
        <SelecionarRegistro rotulo="Produto" selecionado={linha.produto} buscar={buscarProdutos}
          mudar={produto => editar(linha.chave, { produto })} />
        <label>Quantidade<input type="number" value={linha.quantidade} required min={1} max={2147483647} step={1}
          onChange={evento => editar(linha.chave, { quantidade: evento.target.value })} /></label>
        <label>Custo unitário<input type="number" value={linha.custo} required min={0} max={99999999.99} step={0.01}
          onChange={evento => editar(linha.chave, { custo: evento.target.value })} /></label>
        <div><p>Subtotal estimado {moeda.format(estimativa(linha))}</p>
          <button type="button" disabled={linhas.length === 1} onClick={() =>
            setLinhas(anteriores => anteriores.filter(item => item.chave !== linha.chave))}>Remover item {i + 1}</button>
        </div>
      </fieldset>)}
      <button type="button" disabled={linhas.length >= 100} onClick={() => {
        const chave = proxima.current++
        setLinhas(anteriores => [...anteriores, { chave, quantidade: '1', custo: '' }])
      }}>Adicionar item</button>
      <p>Total estimado {moeda.format(linhas.reduce((total, linha) => total + estimativa(linha), 0))}</p>
      <div className="acoes-cadastro">
        <button className="botao">{ocupado ? 'Salvando' : 'Salvar rascunho'}</button>
        <button type="button" onClick={fechar}>Fechar formulário</button>
      </div>
    </fieldset>
    {erro && <p role="alert">{erro}</p>}
  </form>
}
