import type { Carga } from '../dados'
import { classeBotao } from '../listas'

// O que toda tela do calendário tem igual: o "+" e o que ela diz quando não conseguiu ler.

/** O "+", acima da barra. A tela dele tem `classeDoMais`, que põe o aviso acima dele. */
export const BotaoCriar = ({ aoTocar }: Readonly<{ aoTocar: () => void }>) => (
  <button type="button" aria-label="Criar" onClick={aoTocar}
    className="fixed z-20 right-[max(18px,calc(50vw-222px))] bottom-[calc(80px+env(safe-area-inset-bottom))] size-[60px] rounded-[22px] bg-marca grid place-items-center shadow-[0_6px_18px_rgb(4_30_66/.25)] motion-safe:transition-transform active:scale-90">
    <svg width="28" height="28" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" aria-hidden="true"><path d="M12 5v14M5 12h14" /></svg>
  </button>
)

/** O aviso de Desfazer fica acima do "+", que ocupa este tanto a partir da barra. */
export const classeDoMais = '[--altura-do-polegar:76px]'

type Props = Readonly<{
  carga: Carga<unknown>
  /** O que uma releitura disse. */
  falha: string | null
  /** Não há o que mostrar do que se pediu: oferece reler. */
  falta?: boolean
  reler: () => void
  /** Lê de novo depois de a primeira carga falhar. */
  tentar: () => void
}>

/** O que não se conseguiu ler: numa releitura, por cima do que já se tinha; na primeira, no lugar de tudo. */
export const NaoLeu = ({ carga, falha, falta = false, reler, tentar }: Props) => (
  <>
    {falha && (
      <div role="alert" className="rounded-[18px] bg-alerta-fundo px-4 py-3 text-alerta">
        <p className="m-0 break-words">{falha}</p>
        {falta && <button type="button" onClick={reler} className="h-11 font-semibold underline">Tentar de novo</button>}
      </div>
    )}
    {carga.fase === 'erro' && (
      <div className="rounded-[18px] bg-cartao px-4 py-6 flex flex-col gap-3 items-start">
        <p className="m-0 break-words">Não foi possível carregar o calendário: {carga.mensagem}</p>
        <button type="button" onClick={tentar} className={classeBotao}>Tentar de novo</button>
      </div>
    )}
  </>
)
