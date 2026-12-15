import { useRef, useState, type TouchEvent } from 'react'
import { andar, anosDe, entre, opcoesDeMes, umMes, type Periodo } from './filtro'
import { rotuloMesCurto, rotuloPeriodo } from './formato'
import { useVoltar } from '../voltar'

// A troca de mês do cabeçalho de Finanças (df-ynlyt). As setas e o deslizar do dedo sobre a linha dão um passo
// (src/financas/filtro.ts::andar): um mês só anda para o vizinho, um período só aumenta. Tocar no mês abre a grade
// de meses: com `varios` (o Resumo), o primeiro toque escolhe um mês e o segundo fecha o período entre os dois; sem
// ele, um toque escolhe o mês e fecha. Só os meses que existem (GET /api/financas/meses) se deixam tocar.

/** Quanto o dedo anda de lado (px) para valer um deslizar. */
const DISTANCIA = 40

/** Para onde um deslizar leva: 1 (o dedo foi para a esquerda: o mês seguinte), -1 (para a direita: o anterior),
 * 0 (curto demais, ou mais de pé do que deitado). */
export const sentidoDoGesto = (dx: number, dy: number): -1 | 0 | 1 =>
  Math.abs(dx) >= DISTANCIA && Math.abs(dx) > 2 * Math.abs(dy) ? (dx < 0 ? 1 : -1) : 0

const Seta = ({ d }: { d: string }) => (
  <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d={d} /></svg>
)
const classeSeta = 'w-11 h-11 rounded-[999px] flex items-center justify-center text-secundario disabled:opacity-40'

function classeDoMes(mes: string, { de, ate }: Periodo) {
  if (mes === de || mes === ate) return 'bg-marca font-semibold'
  return mes > de && mes < ate ? 'bg-ativa' : ''
}

type Props = Readonly<{ periodo: Periodo; meses: string[] | null; varios: boolean; aoEscolher: (periodo: Periodo) => void }>

export function SeletorDeMes({ periodo, meses, varios, aoEscolher }: Props) {
  const [aberto, setAberto] = useState(false)
  const [primeiro, setPrimeiro] = useState<string | null>(null)   // o mês do primeiro toque, à espera do segundo
  const fechar = () => { setAberto(false); setPrimeiro(null) }
  useVoltar(aberto, fechar)
  const anterior = andar(periodo, -1, meses)
  const proximo = andar(periodo, 1, meses)

  const inicio = useRef<{ x: number; y: number } | null>(null)
  const aoEncostar = (e: TouchEvent) => {
    const t = e.touches[0]
    inicio.current = e.touches.length === 1 ? { x: t.clientX, y: t.clientY } : null
  }
  const aoSoltar = (e: TouchEvent) => {
    const de = inicio.current
    inicio.current = null
    if (!de) return
    const t = e.changedTouches[0]
    const sentido = sentidoDoGesto(t.clientX - de.x, t.clientY - de.y)
    if (sentido === 0) return
    if (e.cancelable) e.preventDefault()   // o deslizar que acaba sobre um botão não é um toque nele
    const alvo = sentido < 0 ? anterior : proximo
    if (alvo) aoEscolher(alvo)
  }

  const tocar = (mes: string) => {
    if (varios && primeiro === null) {
      setPrimeiro(mes)
      aoEscolher(umMes(mes))
      return
    }
    aoEscolher(varios && primeiro !== null ? entre(primeiro, mes) : umMes(mes))
    fechar()
  }
  const existentes = meses && new Set(opcoesDeMes(meses, periodo.ate).concat(periodo.de))

  return (
    <>
      <nav className="flex items-center justify-between mt-1 touch-pan-y" aria-label="Mês" onTouchStart={aoEncostar} onTouchEnd={aoSoltar}>
        <button type="button" className={classeSeta} aria-label="Mês anterior" disabled={!anterior}
          onClick={() => anterior && aoEscolher(anterior)}>
          <Seta d="M15 18l-6-6 6-6" />
        </button>
        {meses ? (
          <button type="button" aria-expanded={aberto} value={periodo.de === periodo.ate ? periodo.de : `${periodo.de}/${periodo.ate}`}
            onClick={() => (aberto ? fechar() : setAberto(true))}
            className="min-h-11 rounded-[10px] bg-faixa px-3 font-medium text-texto">
            {rotuloPeriodo(periodo.de, periodo.ate)}
          </button>
        ) : <span className="font-medium">{rotuloPeriodo(periodo.de, periodo.ate)}</span>}
        <button type="button" className={classeSeta} aria-label="Próximo mês" disabled={!proximo}
          onClick={() => proximo && aoEscolher(proximo)}>
          <Seta d="M9 18l6-6-6-6" />
        </button>
      </nav>
      {aberto && existentes && (
        <div role="group" aria-label="Meses" className="mt-1 rounded-[20px] bg-cartao border border-linha p-3 flex flex-col gap-3 max-h-[50dvh] overflow-y-auto">
          {anosDe([...existentes]).map(({ ano, meses: doAno }) => (
            <div key={ano} role="group" aria-label={ano} className="flex flex-col gap-1">
              <span className="px-1 text-[14px] text-secundario" aria-hidden="true">{ano}</span>
              <div className="grid grid-cols-4 gap-1">
                {doAno.map(mes => (
                  <button key={mes} type="button" value={mes} disabled={!existentes.has(mes)} aria-pressed={mes >= periodo.de && mes <= periodo.ate}
                    onClick={() => tocar(mes)}
                    className={`h-11 rounded-[999px] text-center text-texto disabled:opacity-40 ${classeDoMes(mes, periodo)}`}>
                    {rotuloMesCurto(mes)}
                  </button>
                ))}
              </div>
            </div>
          ))}
        </div>
      )}
    </>
  )
}
