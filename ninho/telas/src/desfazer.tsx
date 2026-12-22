import { useCallback, useEffect, useRef, useState } from 'react'
import { classeBotao } from './listas'

// Desfazer no lugar de confirmar (df-ah1t0): a ação acontece no toque e um aviso embaixo, acima da
// barra dos módulos e do que fica perto do polegar (src/listas.tsx::PertoDoPolegar, que publica a sua
// altura em --altura-do-polegar), oferece desfazê-la por alguns segundos. Comum às telas: a Lista (limpar
// os comprados) e as que trocarem uma confirmação por ele (df-d0b9v). Uma ação que o servidor não sabe
// desfazer (apagar de vez) vai como `fazer`: a tela a mostra feita no toque e ela só vai ao servidor
// quando o aviso termina sem Desfazer.

type Oferta = { mensagem: string; desfazer?: () => void; fazer?: () => void }

/** Quanto tempo o aviso fica na tela. */
export const DURACAO = 8000

/** `oferecer(mensagem, desfazer?, fazer?)` mostra o aviso, trocando o que estiver lá; `aviso` vai na
 * tela. Sem `desfazer`, só diz o que aconteceu, sem botão. A região fica sempre montada, para o leitor de tela anunciar cada aviso que entra nela. O prazo
 * para enquanto o foco ou o ponteiro está no aviso, e recomeça inteiro quando saem. `fazer` roda uma
 * vez quando o aviso termina sem Desfazer: o prazo acabou, outro aviso tomou o lugar ou a tela saiu. */
export function useDesfazer() {
  const [oferta, setOferta] = useState<Oferta | null>(null)
  const [pausado, setPausado] = useState(false)
  // A oferta na tela, para levá-la a cabo quando outra toma o lugar dela ou a tela sai.
  const atual = useRef<Oferta | null>(null)
  const trocar = useCallback((proxima: Oferta | null, desfeita = false) => {
    const anterior = atual.current
    atual.current = proxima
    setOferta(proxima)
    // Um aviso que nasce do nada não começa pausado: o que sumiu com o ponteiro em cima não recebeu a saída
    // do ponteiro, e a pausa dele ficava para este, que nunca terminava (df-haihx).
    if (!anterior) setPausado(false)
    if (anterior && !desfeita) anterior.fazer?.()
  }, [])
  useEffect(() => () => trocar(null), [trocar])
  useEffect(() => {
    if (!oferta || pausado) return
    const prazo = setTimeout(() => trocar(null), DURACAO)
    return () => clearTimeout(prazo)
  }, [oferta, pausado, trocar])
  const oferecer = useCallback((mensagem: string, desfazer?: () => void, fazer?: () => void) =>
    trocar({ mensagem, desfazer, fazer }), [trocar])

  const aviso = (
    <output className="block fixed inset-x-0 z-30 px-4 pointer-events-none bottom-[calc(68px+var(--altura-do-polegar,0px)+env(safe-area-inset-bottom))]">
      {oferta && (
        <div onFocus={() => setPausado(true)} onBlur={() => setPausado(false)}
          onPointerEnter={() => setPausado(true)} onPointerLeave={() => setPausado(false)}
          className="max-w-[480px] mx-auto rounded-[20px] bg-texto text-fundo pl-4 pr-1 py-1 min-h-[52px] flex items-center gap-2 shadow-lg pointer-events-auto">
          <p className="m-0 flex-1 min-w-0 break-words">{oferta.mensagem}</p>
          {oferta.desfazer && (
            <button type="button" onClick={() => { trocar(null, true); setPausado(false); oferta.desfazer?.() }} className={classeBotao}>
              Desfazer
            </button>
          )}
        </div>
      )}
    </output>
  )
  return { aviso, oferecer }
}
