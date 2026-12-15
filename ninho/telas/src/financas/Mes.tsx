import { useRef, useState, type TouchEvent } from 'react'
import { andar, anosDe, entre, opcoesDeMes, umMes, type Periodo } from './filtro'
import { rotuloMesCurto, rotuloPeriodo } from './formato'
import { useVoltar } from '../voltar'

// A troca de mês do cabeçalho de Finanças (df-ynlyt). As setas e o deslizar do dedo sobre a linha dão um passo
// (src/financas/filtro.ts::andar): um mês só anda para o vizinho, um período só aumenta. Tocar no mês abre a grade
// de meses: com `varios` (o Resumo), o primeiro toque marca um mês e o segundo escolhe o período entre os dois; sem
// ele, um toque escolhe o mês. A escolha fecha a grade; fechá-la depois do primeiro toque escolhe o mês marcado.
// Só os meses que existem (GET /api/financas/meses) se deixam tocar.

/** Quanto o dedo anda de lado (px) para valer um deslizar. */
const DISTANCIA = 40
const GRADE = 'grade-de-meses'

/** Para onde um deslizar leva: 1 (o dedo foi para a esquerda: o mês seguinte), -1 (para a direita: o anterior),
 * 0 (curto demais, ou mais de pé do que deitado). */
export function sentidoDoGesto(dx: number, dy: number): -1 | 0 | 1 {
  if (Math.abs(dx) < DISTANCIA || Math.abs(dx) <= 2 * Math.abs(dy)) return 0
  return dx < 0 ? 1 : -1
}

/** O deslizar de um dedo sobre o elemento que recebe estes dois ouvintes. */
function useDeslizar(aoDeslizar: (sentido: -1 | 1) => void) {
  const inicio = useRef<{ x: number; y: number } | null>(null)
  return {
    onTouchStart: (e: TouchEvent) => {
      const t = e.touches[0]
      inicio.current = e.touches.length === 1 ? { x: t.clientX, y: t.clientY } : null
    },
    onTouchEnd: (e: TouchEvent) => {
      const de = inicio.current
      inicio.current = null
      const t = e.changedTouches[0]
      const sentido = de ? sentidoDoGesto(t.clientX - de.x, t.clientY - de.y) : 0
      if (sentido === 0) return
      if (e.cancelable) e.preventDefault()   // o deslizar que acaba sobre um botão não é um toque nele
      aoDeslizar(sentido)
    },
  }
}

type Props = Readonly<{ periodo: Periodo; meses: string[] | null; varios: boolean; aoEscolher: (periodo: Periodo) => void }>

/** A grade aberta ou fechada e o mês do primeiro toque, que fica marcado à espera do segundo. */
function useEscolha({ periodo, varios, aoEscolher }: Pick<Props, 'periodo' | 'varios' | 'aoEscolher'>) {
  const [aberto, setAberto] = useState(false)
  const [primeiro, setPrimeiro] = useState<string | null>(null)
  const botao = useRef<HTMLButtonElement>(null)
  const escolher = (escolha: Periodo) => {
    setPrimeiro(null)
    aoEscolher(escolha)
  }
  // O foco volta ao botão do mês: a grade, que o tinha, some.
  const sair = () => {
    setAberto(false)
    botao.current?.focus()
  }
  const fechar = () => {
    if (primeiro !== null) escolher(umMes(primeiro))
    sair()
  }
  useVoltar(aberto, fechar)
  const tocar = (mes: string) => {
    if (varios && primeiro === null) return setPrimeiro(mes)
    escolher(entre(primeiro ?? mes, mes))
    sair()
  }
  const alternar = () => (aberto ? fechar() : setAberto(true))
  return { aberto, marcado: primeiro === null ? periodo : umMes(primeiro), botao, escolher, tocar, alternar }
}

const Seta = ({ d }: { d: string }) => (
  <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d={d} /></svg>
)

function Passo({ rotulo, d, alvo, aoEscolher }: Readonly<{ rotulo: string; d: string; alvo: Periodo | null; aoEscolher: (periodo: Periodo) => void }>) {
  return (
    <button type="button" aria-label={rotulo} disabled={alvo === null} onClick={() => alvo && aoEscolher(alvo)}
      className="w-11 h-11 rounded-[999px] flex items-center justify-center text-secundario disabled:opacity-40">
      <Seta d={d} />
    </button>
  )
}

function classeDoMes(mes: string, { de, ate }: Periodo) {
  if (mes === de || mes === ate) return 'bg-marca font-semibold'
  return mes > de && mes < ate ? 'bg-ativa' : ''
}

function Grade({ meses, marcado, aoTocar }: Readonly<{ meses: string[]; marcado: Periodo; aoTocar: (mes: string) => void }>) {
  const existentes = new Set(opcoesDeMes(meses, marcado.ate).concat(marcado.de))
  return (
    <div id={GRADE} role="group" aria-label="Meses" className="mt-1 rounded-[20px] bg-cartao border border-linha p-3 flex flex-col gap-3 max-h-[50dvh] overflow-y-auto">
      {anosDe([...existentes]).map(({ ano, meses: doAno }) => (
        <div key={ano} role="group" aria-label={ano} className="flex flex-col gap-1">
          <span className="px-1 text-[14px] text-secundario" aria-hidden="true">{ano}</span>
          <div className="grid grid-cols-4 gap-1">
            {doAno.map(mes => (
              <button key={mes} type="button" value={mes} disabled={!existentes.has(mes)} aria-pressed={mes >= marcado.de && mes <= marcado.ate}
                onClick={() => aoTocar(mes)}
                className={`h-11 rounded-[999px] text-center text-texto disabled:opacity-40 ${classeDoMes(mes, marcado)}`}>
                {rotuloMesCurto(mes)}
              </button>
            ))}
          </div>
        </div>
      ))}
    </div>
  )
}

const valorDe = ({ de, ate }: Periodo) => (de === ate ? de : `${de}/${ate}`)

export function SeletorDeMes({ periodo, meses, varios, aoEscolher }: Props) {
  const { aberto, marcado, botao, escolher, tocar, alternar } = useEscolha({ periodo, varios, aoEscolher })
  const anterior = andar(marcado, -1, meses)
  const proximo = andar(marcado, 1, meses)
  const deslizar = useDeslizar(sentido => {
    const alvo = sentido < 0 ? anterior : proximo
    if (alvo) escolher(alvo)
  })
  const rotulo = rotuloPeriodo(marcado.de, marcado.ate)
  return (
    <>
      <nav className="flex items-center justify-between mt-1 touch-pan-y" aria-label="Mês" {...deslizar}>
        <Passo rotulo="Mês anterior" d="M15 18l-6-6 6-6" alvo={anterior} aoEscolher={escolher} />
        {meses ? (
          <button ref={botao} type="button" aria-label={`Mês: ${rotulo}`} aria-expanded={aberto} aria-controls={GRADE} value={valorDe(marcado)}
            onClick={alternar} className="min-h-11 rounded-[10px] bg-faixa px-3 font-medium text-texto">
            {rotulo}
          </button>
        ) : <span className="font-medium">{rotulo}</span>}
        <Passo rotulo="Próximo mês" d="M9 18l6-6-6-6" alvo={proximo} aoEscolher={escolher} />
      </nav>
      {aberto && meses && <Grade meses={meses} marcado={marcado} aoTocar={tocar} />}
    </>
  )
}
