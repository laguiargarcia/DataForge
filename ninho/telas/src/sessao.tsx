import { useCallback, useEffect, useState } from 'react'
import { Aviso } from './Aviso'
import { Entrar } from './Entrar'
import { Esqueleto } from './Esqueleto'
import { lerEuOuNinguem, sair, type Eu } from './eu'
import { aoFicarSemSessao, sessaoMudou } from './pedido'

// A sessão de uma casca, a do ninho (src/App.tsx) e a do calendário (src/calendario/Casca.tsx): quem entrou, a
// pergunta "Quem é você?" quando ninguém entrou, e sair.

type Carga = { fase: 'carregando' } | { fase: 'fora' } | { fase: 'erro'; mensagem: string } | { fase: 'ok'; eu: Eu }

/** Pergunta quem entrou ao montar e ouve o 401 de qualquer pedido, que devolve a casca à pergunta. */
export function useSessao() {
  const [carga, setCarga] = useState<Carga>({ fase: 'carregando' })
  const entrar = useCallback(() => {
    sessaoMudou()
    setCarga({ fase: 'carregando' })
    lerEuOuNinguem().then(eu => setCarga(eu ? { fase: 'ok', eu } : { fase: 'fora' }),
      (e: unknown) => setCarga({ fase: 'erro', mensagem: e instanceof Error ? e.message : String(e) }))
  }, [])
  useEffect(entrar, [entrar])
  // Só quem está dentro pode ficar sem sessão: enquanto a casca pergunta quem entrou, é a resposta
  // dessa pergunta que decide.
  useEffect(() => aoFicarSemSessao(() => setCarga(c => (c.fase === 'ok' ? { fase: 'fora' } : c))), [])
  // A tela sai na hora, com ou sem resposta do servidor (sem rede, a sessão fica lá até vencer ou ser encerrada).
  const encerrar = useCallback(() => {
    sair().catch(() => undefined)
    sessaoMudou()
    setCarga({ fase: 'fora' })
  }, [])
  /** Quem entrou mudou o próprio nome. */
  const renomear = useCallback((eu: Eu) => setCarga({ fase: 'ok', eu }), [])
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
  return <Aviso texto={`Não foi possível saber quem entrou: ${carga.mensagem}`} botao={{ rotulo: 'Tentar de novo', aoTocar: aoEntrar }} />
}
