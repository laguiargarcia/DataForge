import { useEffect, useState } from 'react'

// Um botão que só age no segundo toque (df-szrn9, df-qrc49.9): o primeiro pede a confirmação no próprio botão, que
// volta ao normal sozinho. Para o que não tem Desfazer: o Trocar de pessoa, o Desconectar de um banco.

/** Quanto (ms) o botão espera pelo segundo toque antes de voltar ao normal. */
export const PRAZO_DO_SEGUNDO_TOQUE = 4000

type Props = Readonly<{
  rotulo: string
  /** O que o botão diz depois do primeiro toque ("Trocar?"). */
  confirmar: string
  /** Para quem ouve a tela: o que o segundo toque faz. */
  aviso: string
  aoConfirmar: () => void
  disabled?: boolean
}>

export function DoisToques({ rotulo, confirmar, aviso, aoConfirmar, disabled = false }: Props) {
  const [pedindo, setPedindo] = useState(false)
  useEffect(() => {
    if (!pedindo) return
    const prazo = setTimeout(() => setPedindo(false), PRAZO_DO_SEGUNDO_TOQUE)
    return () => clearTimeout(prazo)
  }, [pedindo])
  const tocar = () => {
    setPedindo(!pedindo)
    if (pedindo) aoConfirmar()
  }
  return (
    <>
      <button type="button" disabled={disabled} onClick={tocar}
        className={`h-11 px-5 rounded-[999px] font-semibold shrink-0 disabled:opacity-40 ${pedindo ? 'bg-alerta-fundo text-alerta' : 'bg-fundo text-texto'}`}>
        {pedindo ? confirmar : rotulo}
      </button>
      <span aria-live="polite" className="sr-only">{pedindo ? aviso : ''}</span>
    </>
  )
}
