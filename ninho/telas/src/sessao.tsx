import { useCallback, useEffect, useRef, useState } from 'react'
import { Aviso } from './Aviso'
import { Entrar } from './Entrar'
import { Esqueleto } from './Esqueleto'
import { lerEuOuNinguem, sair, type Eu } from './eu'
import { lembrarQuemEntrou, quemEntrouPorUltimo } from './guarda/copia'
import { aoFicarSemSessao, semResposta, sessaoMudou } from './pedido'

// A sessão de uma casca, a do ninho (src/App.tsx) e a do calendário (src/calendario/Casca.tsx): quem entrou, a
// pergunta "Quem é você?" quando ninguém entrou, e sair. Sem rede, quem entrou por último neste aparelho segue
// dentro (docs/architecture-v2/mobile-client.md): o aparelho lembra quem foi (src/guarda/copia.ts).

type Carga = { fase: 'carregando' } | { fase: 'fora' } | { fase: 'semRede' } | { fase: 'erro'; mensagem: string } | { fase: 'ok'; eu: Eu }

// Onde o navegador recusa o IndexedDB a casca segue igual; só não abre sem rede.
function lembrar(eu: Eu | null): void {
  lembrarQuemEntrou(eu).catch(() => undefined)
}

/** Pergunta quem entrou ao montar e ouve o 401 de qualquer pedido, que devolve a casca à pergunta. Quando o
 * servidor não responde, quem entrou por último neste aparelho segue dentro, e sem ninguém lembrado a casca diz
 * que entrar pede rede; quando a rede volta, pergunta de novo. */
export function useSessao() {
  const [carga, setCarga] = useState<Carga>({ fase: 'carregando' })
  // A pergunta em curso: a resposta de uma anterior, ou de antes de a pessoa sair, não vale mais.
  const pergunta = useRef(0)
  // A última pergunta ficou sem resposta do servidor.
  const semRede = useRef(false)

  // `calada`: a casca não mostra a espera, e só uma resposta do servidor a muda.
  const perguntar = useCallback((calada: boolean) => {
    pergunta.current += 1
    const esta = pergunta.current
    const seAindaVale = <T,>(fazer: (valor: T) => void) => (valor: T) => {
      if (esta === pergunta.current) fazer(valor)
    }
    if (!calada) setCarga({ fase: 'carregando' })
    lerEuOuNinguem().then(seAindaVale(eu => {
      semRede.current = false
      lembrar(eu)
      setCarga(eu ? { fase: 'ok', eu } : { fase: 'fora' })
    }), seAindaVale((e: unknown) => {
      semRede.current = semResposta(e)
      if (calada) return
      if (!semRede.current) {
        setCarga({ fase: 'erro', mensagem: e instanceof Error ? e.message : String(e) })
        return
      }
      quemEntrouPorUltimo().catch(() => null)
        .then(seAindaVale(lembrado => setCarga(lembrado ? { fase: 'ok', eu: lembrado } : { fase: 'semRede' })))
    }))
  }, [])

  const entrar = useCallback(() => {
    sessaoMudou()
    perguntar(false)
  }, [perguntar])
  useEffect(entrar, [entrar])
  // Só quem está dentro pode ficar sem sessão: enquanto a casca pergunta quem entrou, é a resposta
  // dessa pergunta que decide. O aparelho deixa de lembrar quem era.
  useEffect(() => aoFicarSemSessao(() => {
    lembrar(null)
    setCarga(c => (c.fase === 'ok' ? { fase: 'fora' } : c))
  }), [])
  // A rede voltou, ou o app voltou à frente (o `online` não dispara quando quem estava fora era o servidor): se a
  // última pergunta ficou sem resposta, vai de novo, calada. Um 401 leva ao "Quem é você?".
  useEffect(() => {
    const conferir = () => {
      if (semRede.current && document.visibilityState === 'visible') perguntar(true)
    }
    globalThis.addEventListener('online', conferir)
    document.addEventListener('visibilitychange', conferir)
    return () => {
      globalThis.removeEventListener('online', conferir)
      document.removeEventListener('visibilitychange', conferir)
    }
  }, [perguntar])
  // A tela sai na hora, com ou sem resposta do servidor, e o aparelho deixa de lembrar quem era. Sem rede a sessão
  // fica no servidor, e a saída fica pendente no aparelho até chegar lá (src/eu.ts).
  const encerrar = useCallback(() => {
    pergunta.current += 1
    sair().catch(() => undefined)
    sessaoMudou()
    lembrar(null)
    setCarga({ fase: 'fora' })
  }, [])
  /** Quem entrou mudou o próprio nome. */
  const renomear = useCallback((eu: Eu) => {
    lembrar(eu)
    setCarga({ fase: 'ok', eu })
  }, [])
  return { carga, entrar, encerrar, renomear }
}

/** O que a casca mostra enquanto ninguém está dentro. */
export function SemNinguem({ carga, aoEntrar }: Readonly<{ carga: Exclude<Carga, { fase: 'ok' }>; aoEntrar: () => void }>) {
  if (carga.fase === 'carregando') {
    return (
      <main className="min-h-dvh bg-fundo px-4 pt-[max(24px,env(safe-area-inset-top))]">
        <Esqueleto className="max-w-[480px] mx-auto rounded-[14px] bg-cartao" />
      </main>
    )
  }
  if (carga.fase === 'fora') return <Entrar aoEntrar={aoEntrar} />
  if (carga.fase === 'semRede') {
    return <Aviso texto="Entrar no ninho pede rede. Confira a rede e tente de novo." botao={{ rotulo: 'Tentar de novo', aoTocar: aoEntrar }} />
  }
  return <Aviso texto={`Não foi possível saber quem entrou: ${carga.mensagem}`} botao={{ rotulo: 'Tentar de novo', aoTocar: aoEntrar }} />
}
