import { useEffect, useState } from 'react'
import { ErroApi, mensagemErro } from '../servicos/api'
import type { Pagina } from '../tipos/painel'

export function useConsulta<T>(carregar: (signal: AbortSignal) => Promise<T>, revisao = 0) {
  const [resultado, setResultado] = useState<{ fonte: typeof carregar; revisao: number; dados?: T; erro?: string; status?: number }>()
  useEffect(() => {
    const controle = new AbortController()
    carregar(controle.signal).then(dados => {
      if (!controle.signal.aborted) setResultado({ fonte: carregar, revisao, dados })
    }).catch((erro: unknown) => {
      if (!controle.signal.aborted) setResultado({
        fonte: carregar, revisao, erro: mensagemErro(erro), status: erro instanceof ErroApi ? erro.status : undefined,
      })
    })
    return () => controle.abort()
  }, [carregar, revisao])
  return resultado?.fonte === carregar && resultado.revisao === revisao ? resultado : undefined
}

export function Paginacao<T>({ dados, pagina, mudar }: {
  dados: Pagina<T>; pagina: number; mudar: (pagina: number) => void
}) {
  if (!dados.previous && !dados.next) return null
  return <nav className="paginacao" aria-label="Paginação">
    <button type="button" disabled={!dados.previous} onClick={() => mudar(pagina - 1)}>Anterior</button>
    <span>Página {pagina} · {dados.count} registros</span>
    <button type="button" disabled={!dados.next} onClick={() => mudar(pagina + 1)}>Próxima</button>
  </nav>
}
