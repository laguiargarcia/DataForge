import { avisoDaCopia } from './deQuem'

// O aviso de uma parte das Finanças que só lê porque o servidor não responde (df-4x4ht.16): de quando é o que está na
// tela e por que o que grava, envia ou aplica está desligado. O "Tentar de novo" pede a leitura da parte outra vez:
// com o app na frente, a rede que volta nem sempre avisa (a Tailscale ligada de novo não dá o `online` do navegador).

type Props = Readonly<{
  /** Quando o servidor respondeu o que a parte mostra; null enquanto ela não leu nada, e o aviso não aparece. */
  lidaEm: string | null
  aoTentar: () => void
  className?: string
}>

export function AvisoDaCopia({ lidaEm, aoTentar, className = '' }: Props) {
  if (lidaEm === null) return null
  return (
    <section aria-label="Cópia do aparelho" className={`rounded-[20px] px-4 py-3 bg-ativa flex flex-col gap-2 items-start ${className}`}>
      <p className="m-0 break-words">{avisoDaCopia(lidaEm)}</p>
      <button type="button" onClick={aoTentar} className="h-11 px-4 rounded-[999px] bg-cartao font-semibold">Tentar de novo</button>
    </section>
  )
}
