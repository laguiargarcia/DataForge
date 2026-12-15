import { useEffect, useState } from 'react'
import { lerAvisos, type AvisosDoPipeline } from './api'
import { mensagem } from './aplicar'
import { textoParaRevisar } from './paraRevisar'
import { idadeDoDado, textoAviso, tituloAvisos } from './avisosLogica'

// O aviso do pipeline no topo das telas de finanças (df-8x0m.23.68): o que a rodada deixou pendente (um
// dado suspeito, a rodada que falhou e quais tasks), em qualquer parte. A tela não limpa nada: mostra o que o arquivo
// traz, e o pipeline o limpa na rodada boa seguinte. Relê quando a página volta a ficar visível (o app deixado
// aberto vê o aviso da rodada da manhã) e quando um aplicar ou um job de extrato termina. Depois dele, de
// quando é o dado (df-8x0m.23.69): a rodada que nem começou não deixa aviso, então a tela diz há quantos dias
// foi a última rodada boa, e avisa quando passa do limite. Em dia, essa linha discreta vai para o fim do conteúdo
// (order-last; df-j54dc); o alerta de dado velho fica no alto.

type Carga = { fase: 'carregando' } | { fase: 'erro'; mensagem: string } | ({ fase: 'ok' } & AvisosDoPipeline)

type Props = Readonly<{
  aplicados: number
  paraRevisar: number
  /** O toque na contagem (df-8ghce.6); sem ele (os dados de outra pessoa) a contagem só se lê. */
  aoTocarParaRevisar?: () => void
}>

export function Avisos({ aplicados, paraRevisar, aoTocarParaRevisar }: Props) {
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
      lidos => { if (atual) setCarga({ fase: 'ok', ...lidos }) },
      (e: unknown) => { if (atual) setCarga({ fase: 'erro', mensagem: mensagem(e) }) },
    )
    return () => { atual = false }
  }, [aplicados, voltas])

  if (carga.fase === 'erro') {
    return <p role="alert" className="m-0 text-[14px] text-alerta">Não foi possível ler os avisos do pipeline: {carga.mensagem}</p>
  }
  if (carga.fase !== 'ok') return null
  const idade = idadeDoDado(carga.ultima_rodada_boa, new Date())
  const revisar = textoParaRevisar(paraRevisar)   // df-8ghce.5: a contagem dos lançamentos a revisar, sem linha própria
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
      {/* A contagem fica ao lado do parágrafo, não dentro dele: o alerta continua dizendo só a frase dele. */}
      <div className={`flex flex-wrap items-baseline gap-x-2 ${idade.velho ? '' : 'order-last'}`}>
        {/* A chave troca o parágrafo inteiro quando o dado envelhece, para o leitor de tela anunciar o alerta. */}
        <p key={idade.velho ? 'alerta' : 'em-dia'} role={idade.velho ? 'alert' : undefined}
          className={idade.velho
            ? 'm-0 w-full rounded-[20px] bg-alerta-fundo px-4 py-3 text-alerta'
            : 'm-0 px-1 text-[14px] text-secundario'}>{idade.texto}</p>
        {revisar && (aoTocarParaRevisar
          ? <button type="button" onClick={aoTocarParaRevisar} className="min-h-11 text-[14px] font-medium text-acento">{revisar}</button>
          : <span className="text-[14px] font-medium text-secundario">{revisar}</span>)}
      </div>
    </>
  )
}
