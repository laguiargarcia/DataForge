import { useCallback, useEffect, useState } from 'react'
import { classeBotao } from './listas'

// Desfazer no lugar de confirmar (df-ah1t0): a ação acontece no toque e um aviso embaixo, acima da
// barra dos módulos e do que fica perto do polegar (src/listas.tsx::PertoDoPolegar, que publica a sua
// altura em --altura-do-polegar), oferece desfazê-la por alguns segundos. Comum às telas: a Lista (limpar os
// comprados) e as que trocarem uma confirmação por ele (df-d0b9v).

type Oferta = { mensagem: string; desfazer: () => void }

/** Quanto tempo o aviso fica na tela. */
export const DURACAO = 8000

/** `oferecer(mensagem, desfazer)` mostra o aviso, trocando o que estiver lá; `aviso` vai na tela. A
 * região fica sempre montada, para o leitor de tela anunciar cada aviso que entra nela. O prazo para
 * enquanto o foco ou o ponteiro está no aviso, e recomeça inteiro quando saem. */
export function useDesfazer() {
  const [oferta, setOferta] = useState<Oferta | null>(null)
  const [pausado, setPausado] = useState(false)
  useEffect(() => {
    if (!oferta || pausado) return
    const prazo = setTimeout(() => setOferta(null), DURACAO)
    return () => clearTimeout(prazo)
  }, [oferta, pausado])
  const oferecer = useCallback((mensagem: string, desfazer: () => void) => setOferta({ mensagem, desfazer }), [])

  const aviso = (
    <output className="block fixed inset-x-0 z-30 px-4 pointer-events-none bottom-[calc(68px+var(--altura-do-polegar,0px)+env(safe-area-inset-bottom))]">
      {oferta && (
        <div onFocus={() => setPausado(true)} onBlur={() => setPausado(false)}
          onPointerEnter={() => setPausado(true)} onPointerLeave={() => setPausado(false)}
          className="max-w-[480px] mx-auto rounded-[20px] bg-texto text-fundo pl-4 pr-1 py-1 flex items-center gap-2 shadow-lg pointer-events-auto">
          <p className="m-0 flex-1 min-w-0 break-words">{oferta.mensagem}</p>
          <button type="button" onClick={() => { setOferta(null); setPausado(false); oferta.desfazer() }} className={classeBotao}>
            Desfazer
          </button>
        </div>
      )}
    </output>
  )
  return { aviso, oferecer }
}
