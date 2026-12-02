import { useEffect, useState } from 'react'
import { lerAvisos, type Aviso } from './api'
import { mensagem } from './aplicar'
import { textoAviso, tituloAvisos } from './avisos'

// O aviso do pipeline no topo das telas de finanças (df-8x0m.23.68): o que a rodada deixou pendente (um
// dado suspeito, a rodada que falhou e quais tasks), em qualquer parte. A tela não limpa nada: mostra o que o arquivo
// traz, e o pipeline o limpa na rodada boa seguinte. Relê quando a página volta a ficar visível (o app deixado
// aberto vê o aviso da rodada da manhã) e quando um aplicar ou um job de extrato termina.

type Carga = { fase: 'carregando' } | { fase: 'erro'; mensagem: string } | { fase: 'ok'; avisos: Aviso[] }

export function Avisos({ aplicados }: Readonly<{ aplicados: number }>) {
  const [carga, setCarga] = useState<Carga>({ fase: 'carregando' })
  const [voltas, setVoltas] = useState(0)   // quantas vezes a página voltou a ficar visível
  useEffect(() => {
    const aoVoltar = () => { if (document.visibilityState === 'visible') setVoltas(n => n + 1) }
    document.addEventListener('visibilitychange', aoVoltar)
    return () => document.removeEventListener('visibilitychange', aoVoltar)
  }, [])
  useEffect(() => {
    let atual = true   // uma resposta velha, de antes de outra releitura, não troca a que já chegou
    lerAvisos().then(
      avisos => { if (atual) setCarga({ fase: 'ok', avisos }) },
      (e: unknown) => { if (atual) setCarga({ fase: 'erro', mensagem: mensagem(e) }) },
    )
    return () => { atual = false }
  }, [aplicados, voltas])

  if (carga.fase === 'erro') {
    return <p role="alert" className="m-0 text-[14px] text-alerta">Não foi possível ler os avisos do pipeline: {carga.mensagem}</p>
  }
  if (carga.fase !== 'ok' || carga.avisos.length === 0) return null
  return (
    <section aria-label="Avisos do pipeline" className="rounded-[20px] bg-alerta-fundo px-4 py-3 flex flex-col gap-1">
      <h2 className="m-0 text-[16px] font-semibold text-alerta">{tituloAvisos(carga.avisos.length)}</h2>
      <ul className="m-0 p-0 list-none flex flex-col gap-1">
        {carga.avisos.map((a, i) => (
          <li key={`${a.kind}/${a.key}/${i}`} className="text-alerta break-words">{textoAviso(a)}</li>
        ))}
      </ul>
    </section>
  )
}
