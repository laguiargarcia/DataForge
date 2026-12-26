import { useContext, useEffect, useState } from 'react'
import { COPIA, lerAvisos, type AvisosDoPipeline } from './api'
import { mensagem } from './aplicar'
import { idadeDoDado, textoAviso, tituloAvisos } from './avisosLogica'
import { TEXTO_DA_COLETA, type EstadoDaColeta } from './coleta'
import { DonoDaCopia, lerGuardando, useRede } from './leitura'

// O aviso do pipeline no topo das telas de finanças (df-8x0m.23.68): o que a rodada deixou pendente (um
// dado suspeito, a rodada que falhou e quais tasks), em qualquer parte. A tela não limpa nada: mostra o que o arquivo
// traz, e o pipeline o limpa na rodada boa seguinte. Relê quando a página volta a ficar visível (o app deixado
// aberto vê o aviso da rodada da manhã), quando um aplicar ou um job de extrato termina e quando a rede volta. Depois dele, de
// quando é o dado (df-8x0m.23.69): a rodada que nem começou não deixa aviso, então a tela diz há quantos dias
// foi a última rodada boa, e avisa quando passa do limite. Em dia, essa linha discreta vai para o fim do conteúdo
// (order-last; df-j54dc); o alerta de dado velho fica no alto. Ao lado dela, no fim, a checagem da coleta que a tela
// pediu ao abrir diz que está atualizando, em poucas palavras (df-7p0bm.4). Sem resposta do servidor, o aviso e a
// idade do dado são os da cópia de quem entrou (src/financas/leitura.ts).

type Carga = { fase: 'carregando' } | { fase: 'erro'; mensagem: string } | ({ fase: 'ok' } & AvisosDoPipeline)

export function Avisos({ aplicados, coleta }: Readonly<{ aplicados: number; coleta: EstadoDaColeta }>) {
  const [carga, setCarga] = useState<Carga>({ fase: 'carregando' })
  const [voltas, setVoltas] = useState(0)   // quantas vezes a página voltou a ficar visível
  useEffect(() => {
    const aoVoltar = () => { if (document.visibilityState === 'visible') setVoltas(n => n + 1) }
    document.addEventListener('visibilitychange', aoVoltar)
    return () => document.removeEventListener('visibilitychange', aoVoltar)
  }, [])
  const dono = useContext(DonoDaCopia)
  const { voltas: redeVoltou } = useRede()
  useEffect(() => {
    let atual = true   // uma resposta velha, de antes de outra releitura, não troca a que já chegou
    lerGuardando(dono, COPIA.avisos, lerAvisos).then(
      lida => { if (atual) setCarga({ fase: 'ok', ...lida.valor }) },
      (e: unknown) => { if (atual) setCarga({ fase: 'erro', mensagem: mensagem(e) }) },
    )
    return () => { atual = false }
  }, [aplicados, voltas, redeVoltou, dono])

  if (carga.fase === 'erro') {
    return <p role="alert" className="m-0 text-[14px] text-alerta">Não foi possível ler os avisos do pipeline: {carga.mensagem}</p>
  }
  if (carga.fase !== 'ok') return null
  const idade = idadeDoDado(carga.ultima_rodada_boa, new Date())
  const emDia = !idade.velho
  return (
    <>
      {carga.avisos.length > 0 && (
        <section aria-label="Avisos do pipeline" className="rounded-[20px] bg-alerta-fundo px-4 py-3 flex flex-col gap-1">
          <h2 className="m-0 text-[16px] font-semibold text-alerta">{tituloAvisos(carga.avisos.length)}</h2>
          <ul className="m-0 p-0 list-none flex flex-col gap-1">
            {carga.avisos.map((a, i) => (
              <li key={`${a.kind}/${a.key}/${i}`} className="text-alerta break-words">{textoAviso(a)}</li>
            ))}
          </ul>
        </section>
      )}
      {/* O alerta é outro parágrafo, que entra inteiro quando o dado passa do limite, para o leitor de tela o anunciar. */}
      {emDia ? null : <p role="alert" className="m-0 rounded-[20px] bg-alerta-fundo px-4 py-3 text-alerta">{idade.texto}</p>}
      {/* A coleta fica ao lado da idade do dado: no fim do conteúdo com o dado em dia, logo abaixo do alerta com ele velho. */}
      {(emDia || coleta !== 'nada') && (
        <div className={`${emDia ? 'order-last ' : ''}px-1 text-[14px] text-secundario flex flex-wrap gap-x-2`}>
          {emDia && <p className="m-0">{idade.texto}</p>}
          {coleta !== 'nada' && <output>{TEXTO_DA_COLETA[coleta]}</output>}
        </div>
      )}
    </>
  )
}
