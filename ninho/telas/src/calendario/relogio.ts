import { useEffect, useState } from 'react'
import { doAparelho } from './dias'

// O relógio das telas do calendário (df-8j22x.18): quando o dia vira, elas releem.

const TIQUE = 20_000
const ATE_O_DIA_VIRAR = 30_000   // de quanto em quanto tempo relê com o dia do servidor diferente do do aparelho

/** O relógio do aparelho enquanto a tela está aberta: a linha de agora anda, e à meia-noite a tela relê. */
export function useRelogio(aberta: boolean) {
  const [agora, setAgora] = useState(() => doAparelho(new Date()))
  useEffect(() => {
    if (!aberta) return
    const olhar = () => setAgora(doAparelho(new Date()))
    olhar()
    const relogio = setInterval(olhar, TIQUE)
    return () => clearInterval(relogio)
  }, [aberta])
  return agora
}

/** O relógio do servidor atrás do daqui: à meia-noite a leitura ainda disse o dia velho, e o carimbo não muda quando ele vira. */
export function useDiaQueVira(aberta: boolean, hoje: string | null, noAparelho: string, reler: (manterFalha?: boolean) => Promise<boolean>) {
  const desacertado = hoje !== null && hoje !== noAparelho
  useEffect(() => {
    if (!aberta || !desacertado) return
    const espera = setInterval(() => { if (document.visibilityState === 'visible') void reler(true) }, ATE_O_DIA_VIRAR)
    return () => clearInterval(espera)
  }, [aberta, desacertado, reler])
}
