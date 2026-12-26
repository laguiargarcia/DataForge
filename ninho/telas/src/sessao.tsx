import { useCallback, useEffect, useRef, useState } from 'react'
import { Aviso } from './Aviso'
import { COM_DEFEITO, Entrar } from './Entrar'
import { Esqueleto } from './Esqueleto'
import { haSaidaPendente, lerEuOuNinguem, sair, type Eu } from './eu'
import { lembrarQuemEntrou, quemEntrouPorUltimo } from './guarda/copia'
import { aoFicarSemSessao, ErroPedido, semResposta, sessaoMudou } from './pedido'

// A sessão de uma casca, a do ninho (src/App.tsx) e a do calendário (src/calendario/Casca.tsx): quem entrou, a
// pergunta "Quem é você?" quando ninguém entrou, e sair. Sem rede, quem entrou por último neste aparelho segue
// dentro (docs/architecture-v2/mobile-client.md): o aparelho lembra quem foi (src/guarda/copia.ts).

// `semRede`: o servidor não respondeu e o aparelho não lembra ninguém; `defeito`: o que veio foi um erro dele (5xx).
type Carga = { fase: 'carregando' } | { fase: 'fora' } | { fase: 'semRede'; defeito: boolean } | { fase: 'erro'; mensagem: string } | { fase: 'ok'; eu: Eu }

/** Quanto a casca espera o aparelho guardar quem entrou: um IndexedDB que não responde não a segura. */
export const PRAZO_DE_LEMBRAR = 1000

// Onde o navegador recusa o IndexedDB a casca segue igual; só não abre sem rede.
const lembrar = (eu: Eu | null): Promise<void> => lembrarQuemEntrou(eu).catch(() => undefined)
const lembrarNoPrazo = (eu: Eu | null): Promise<void> =>
  Promise.race([lembrar(eu), new Promise<void>(pronto => { setTimeout(pronto, PRAZO_DE_LEMBRAR) })])
// Quem saiu e a saída ainda não chegou ao servidor não está mais dentro, mesmo que o aparelho ainda o lembre: a
// página fechada logo depois de sair pode não ter apagado o lembrado, e o apagar é refeito aqui.
function lembrado(): Promise<Eu | null> {
  if (!haSaidaPendente()) return quemEntrouPorUltimo().catch(() => null)
  void lembrar(null)
  return Promise.resolve(null)
}

/** Pergunta quem entrou ao montar e ouve o 401 de qualquer pedido, que devolve a casca à pergunta. Quando o
 * servidor não responde, quem entrou por último neste aparelho segue dentro, e sem ninguém lembrado a casca diz
 * que entrar pede rede; quando a rede volta, pergunta de novo. */
export function useSessao() {
  const [carga, setCarga] = useState<Carga>({ fase: 'carregando' })
  // A pergunta em curso: a resposta de uma anterior, ou de antes de a pessoa sair, não vale mais.
  const pergunta = useRef(0)
  // A última pergunta ficou sem resposta do servidor, e a casca já mostra o que tinha para mostrar sem ela.
  const semRede = useRef(false)
  // O que a casca mostra.
  const mostrada = useRef(carga)
  useEffect(() => {
    mostrada.current = carga
  }, [carga])
  // A rede voltou, ou o app voltou à frente, com a espera na tela: a pergunta em curso pode ter saído antes disso.
  const voltouNaEspera = useRef(false)

  // `calada`: a casca não mostra a espera, e só uma resposta do servidor a muda.
  const perguntar = useCallback((calada: boolean) => {
    pergunta.current += 1
    const esta = pergunta.current
    const seAindaVale = <T,>(fazer: (valor: T) => void) => (valor: T) => {
      if (esta === pergunta.current) fazer(valor)
    }
    if (!calada) {
      // Enquanto a casca mostra a espera, é esta pergunta que decide: uma calada passaria por cima dela, e sem
      // resposta deixaria a espera na tela.
      semRede.current = false
      voltouNaEspera.current = false
      setCarga({ fase: 'carregando' })
    }
    lerEuOuNinguem().then(seAindaVale(eu => {
      semRede.current = false
      // O aparelho guarda quem entrou antes de a casca mostrar as telas dessa pessoa: a página fechada logo depois
      // e aberta sem rede entraria como quem o aparelho lembrava, com as telas e as cópias de quem estava antes.
      void lembrarNoPrazo(eu).then(seAindaVale(() => {
        const antes = mostrada.current
        if (calada && eu && antes.fase === 'ok' && antes.eu.id !== eu.id) {
          // Outra pessoa entrou neste navegador (o cookie é de todas as páginas): a casca passa pela espera, como
          // em qualquer troca de pessoa, para as telas de quem estava não ficarem para quem chega.
          perguntar(false)
          return
        }
        setCarga(eu ? { fase: 'ok', eu } : { fase: 'fora' })
      }))
    }), seAindaVale((e: unknown) => {
      if (calada) {
        semRede.current = semResposta(e)
        return
      }
      if (!semResposta(e)) {
        setCarga({ fase: 'erro', mensagem: e instanceof Error ? e.message : String(e) })
        return
      }
      void lembrado().then(seAindaVale(quem => {
        semRede.current = true
        setCarga(quem ? { fase: 'ok', eu: quem } : { fase: 'semRede', defeito: e instanceof ErroPedido })
        if (voltouNaEspera.current) perguntar(true)
      }))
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
    void lembrar(null)
    setCarga(c => (c.fase === 'ok' ? { fase: 'fora' } : c))
  }), [])
  // A rede voltou, ou o app voltou à frente (o `online` não dispara quando quem estava fora era o servidor): se a
  // última pergunta ficou sem resposta, vai de novo, calada. Um 401 leva ao "Quem é você?".
  useEffect(() => {
    const conferir = () => {
      if (document.visibilityState !== 'visible') return
      if (semRede.current) perguntar(true)
      else if (mostrada.current.fase === 'carregando') voltouNaEspera.current = true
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
    void lembrar(null)
    setCarga({ fase: 'fora' })
  }, [])
  /** Quem entrou mudou o próprio nome. */
  const renomear = useCallback((eu: Eu) => {
    void lembrar(eu)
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
    return <Aviso texto={carga.defeito ? COM_DEFEITO : 'Entrar no ninho pede rede. Confira a rede e tente de novo.'} botao={{ rotulo: 'Tentar de novo', aoTocar: aoEntrar }} />
  }
  return <Aviso texto={`Não foi possível saber quem entrou: ${carga.mensagem}`} botao={{ rotulo: 'Tentar de novo', aoTocar: aoEntrar }} />
}
