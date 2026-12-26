import { useState } from 'react'
import { avisoDaCopia } from './deQuem'

// O aviso de uma parte das Finanças que só lê porque o servidor não responde (df-4x4ht.16): de quando é o que está na
// tela e por que o que grava, envia ou aplica está desligado. O "Tentar de novo" pede a leitura da parte outra vez:
// com o app na frente, a rede que volta nem sempre avisa (a Tailscale ligada de novo não dá o `online` do navegador).
// A parte segue na tela enquanto ele tenta, com o que a pessoa tem aberto: o botão é que fica desligado até a resposta.

type Props = Readonly<{
  /** Quando o servidor respondeu o que a parte mostra; null enquanto ela não leu nada, e o aviso não aparece. */
  lidaEm: string | null
  /** Relê a parte sem tirá-la da tela; termina quando a resposta chega ou quando fica claro que não vem. */
  aoTentar: () => Promise<unknown>
  className?: string
}>

export function AvisoDaCopia({ lidaEm, aoTentar, className = '' }: Props) {
  const [tentando, setTentando] = useState(false)
  if (lidaEm === null) return null
  const tentar = () => {
    const terminou = () => setTentando(false)
    setTentando(true)
    aoTentar().then(terminou, terminou)
  }
  return (
    <section aria-label="Cópia do aparelho" className={`rounded-[20px] px-4 py-3 bg-ativa flex flex-col gap-2 items-start ${className}`}>
      <p className="m-0 break-words">{avisoDaCopia(lidaEm)}</p>
      <button type="button" disabled={tentando} onClick={tentar} className="h-11 px-4 rounded-[999px] bg-cartao font-semibold disabled:opacity-40">Tentar de novo</button>
    </section>
  )
}
