import { useEffect, useState } from 'react'
import type { Eu } from '../eu'
import { classeDiscreto } from '../listas'
import { aoMudarAFila, dispensar, recusadas, type Recusada } from './fila'

/** As mudanças da pessoa que o servidor recusou ao receber a fila (src/guarda/fila.ts): o que ela quis fazer, o
 * motivo que o servidor deu e Dispensar. Uma de cada vez, a mais antiga primeiro, e a seguinte vem quando a pessoa
 * dispensa a que viu: nenhuma some sem ela ver. Fica no alto, sobre o cabeçalho, como o aviso de versão nova
 * (src/guarda/Versao.tsx), que passa por cima quando os dois aparecem: embaixo ficam o campo e os botões de cada
 * tela. A região existe desde o começo para o leitor de tela anunciar a recusa quando ela entra. */
export function Recusadas({ eu }: Readonly<{ eu: Eu }>) {
  const [lista, setLista] = useState<Recusada[]>([])
  useEffect(() => {
    let vale = true
    const ler = () => {
      recusadas(eu.id).then(lidas => {
        if (vale) setLista(lidas)
      }, () => {})
    }
    ler()
    const parar = aoMudarAFila(ler)
    return () => {
      vale = false
      parar()
    }
  }, [eu.id])
  const primeira = lista.at(0)
  return (
    <div aria-live="assertive" className="fixed inset-x-0 z-20 px-4 pointer-events-none top-[max(8px,env(safe-area-inset-top))]">
      {primeira && (
        <div className="max-w-[480px] mx-auto rounded-[20px] bg-alerta-fundo text-alerta pl-4 pr-1 py-2 flex items-center gap-2 shadow-lg pointer-events-auto">
          <div className="flex-1 min-w-0 break-words">
            <p className="m-0 font-semibold text-texto">{primeira.descricao}</p>
            <p className="m-0">Não foi feito: {primeira.mensagem}</p>
            {lista.length > 1 && <p className="m-0 text-[14px]">E mais {lista.length - 1}.</p>}
          </div>
          <button type="button" onClick={() => { dispensar(eu.id, primeira.op_id).catch(() => undefined) }} className={classeDiscreto}>
            Dispensar
          </button>
        </div>
      )}
    </div>
  )
}
