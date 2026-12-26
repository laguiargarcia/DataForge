import { type RefObject, useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { COPIA, desfazerExplicacao, explicar, lerConferencia, type DeQuem, type LinhaConferencia } from './api'
import { Esqueleto } from '../Esqueleto'
import { AvisoDaCopia } from './AvisoDaCopia'
import { mensagem } from './aplicar'
import { useLeitura } from './leitura'
import { montarConferencia, type Conferencia as Montada, type Intervalo, type Suspeito } from './conferenciaLogica'
import { useVoltar } from '../voltar'

// A parte Conferência do módulo finanças (df-8x0m.23.19.7), com as regras de conferencia.ts:
// a diferença acumulada de cada conta (sem os explicados, vermelha quando não fecha; df-fjyxz), os intervalos
// entre coletas (os que não fecham primeiro), os lançamentos suspeitos de cada um e a divergência que a pessoa
// sabe explicar. É trabalho de mesa, então
// o desenho parte da tela grande: o resumo (ou o intervalo aberto) ao lado da lista de intervalos. No
// celular uma coluna só: a lista e o resumo; ao abrir um intervalo ele toma o lugar da lista.
// Gravar ou apagar uma explicação muda a versão das edições (`aoGravar`): a faixa de pendência aparece.
// Com os dados de outra pessoa a explicação só se lê: nada se marca nem se desfaz. Sem resposta do servidor
// também, com o aviso de quando é a cópia (df-4x4ht.16).

const botao = 'min-h-11 px-4 rounded-[999px] font-semibold flex items-center disabled:opacity-40'
const cartao = 'rounded-[20px] bg-cartao px-4 py-4 flex flex-col gap-4 min-w-0'

function Selo({ i }: Readonly<{ i: Intervalo }>) {
  let cor = 'bg-faixa text-secundario'
  if (!i.fecha) cor = 'bg-alerta-fundo text-alerta'
  else if (i.estado === 'fecha_com_vizinho') cor = 'bg-ativa text-acento'
  return <span className={`inline-flex px-2.5 py-0.5 rounded-[999px] text-[13px] font-semibold whitespace-nowrap ${cor}`}>{i.rotuloEstado}</span>
}

function Suspeitos({ itens, vazio }: Readonly<{ itens: Suspeito[]; vazio: string }>) {
  if (itens.length === 0) return <p className="m-0 text-secundario">{vazio}</p>
  return (
    <ul className="m-0 p-0 list-none flex flex-col">
      {itens.map(s => (
        <li key={s.id} className="flex justify-between gap-4 py-3 border-t border-linha">
          <span className="flex flex-col min-w-0">
            <span className="break-words">{s.descricao}</span>
            <span className="text-[14px] text-secundario break-words">{s.data} · {s.conta}</span>
            <span className="text-[14px] text-alerta">{s.motivos.join(' · ')}</span>
          </span>
          <span className="font-semibold whitespace-nowrap tabular-nums">{s.valor}</span>
        </li>
      ))}
    </ul>
  )
}

function Resumo({ c, className }: Readonly<{ c: Montada; className: string }>) {
  return (
    <section className={`${cartao} ${className}`} aria-label="Resumo da conferência">
      {c.avisos.map(a => <p key={a} className="m-0 rounded-[16px] bg-faixa px-3 py-2 text-secundario">{a}</p>)}
      {c.contas.map(x => (
        <div key={x.conta} className="flex flex-col gap-1">
          <span className="text-secundario break-words">Diferença acumulada · {x.conta}</span>
          <span className={`text-[40px] leading-none font-semibold tracking-[-0.02em] tabular-nums ${x.naoFecha ? 'text-alerta' : 'text-acento'}`}>{x.valor}</span>
          <span className="text-[14px] text-secundario">Até {x.ate} · {x.rotuloEstado}</span>
        </div>
      ))}
      <div className="flex flex-col gap-1">
        <h2 className="m-0 text-[16px] font-semibold">Suspeitos sem intervalo</h2>
        <Suspeitos itens={c.semIntervalo} vazio="Nenhum." />
      </div>
      <p className="m-0 text-[13px] text-secundario">A diferença acumulada não soma os intervalos explicados. Horários de Brasília.</p>
    </section>
  )
}

const AVISO_DA_MARCA = {
  aplicar: 'Vale depois do Aplicar.',
  desfeita: 'Marca desfeita: deixa de valer depois do Aplicar.',
  mudou: 'A diferença do intervalo mudou desde a marca, e o Aplicar não a aceita: desfaça e marque de novo.',
} as const

function Explicacao({ i, aoMudar, soLeitura }: Readonly<{ i: Intervalo; aoMudar: () => Promise<void>; soLeitura: boolean }>) {
  const [motivo, setMotivo] = useState<string | null>(null)   // null: formulário fechado
  useVoltar(motivo !== null, () => setMotivo(null))
  const [gravando, setGravando] = useState(false)
  const [erro, setErro] = useState<string | null>(null)

  // O botão tocado some ao gravar: o foco vai para o bloco, que diz como ficou.
  const raiz = useRef<HTMLDivElement>(null)
  const executar = (pedido: Promise<unknown>) => {
    setGravando(true)
    setErro(null)
    pedido.then(aoMudar).then(
      () => { setGravando(false); setMotivo(null); raiz.current?.focus({ preventScroll: true }) },
      e => { setGravando(false); setErro(mensagem(e)) },
    )
  }
  const salvar = () => explicar(i.conta, i.ateIso, motivo ?? '')
  const desfazer = () => desfazerExplicacao(i.conta, i.ateIso)

  const podeExplicar = i.podeExplicar && !soLeitura
  let corpo = null
  if (i.explicacao !== null) {
    corpo = (
      <>
        <p className="m-0 break-words">{i.explicacao}</p>
        {i.falta && <p className="m-0 text-[14px] text-secundario">{AVISO_DA_MARCA[i.falta]}</p>}
        {i.marcada && !soLeitura && <button type="button" className={`${botao} self-start text-acento`} disabled={gravando} onClick={() => executar(desfazer())}>Desfazer</button>}
      </>
    )
  } else if (podeExplicar && motivo === null) {
    corpo = <button type="button" className={`${botao} self-start bg-marca text-texto`} onClick={() => { setErro(null); setMotivo('') }}>Marcar como explicado</button>
  } else if (i.podeExplicar && motivo !== null) {
    // O formulário já aberto fica aberto quando a parte passa a só ler: a gravação que caiu com a rede diz o erro nele.
    corpo = (
      <form className="flex flex-col gap-3" onSubmit={e => { e.preventDefault(); if (motivo?.trim() && !gravando) executar(salvar()) }}>
        <label className="flex flex-col gap-1 text-[14px] text-secundario">
          <span>Motivo da divergência</span>
          <input value={motivo ?? ''} disabled={gravando} placeholder="Por que esta diferença está explicada"
            onChange={e => setMotivo(e.target.value)} className="w-full h-11 rounded-[10px] bg-faixa px-3 text-[16px] text-texto" />
        </label>
        <div className="flex flex-wrap gap-2">
          <button type="submit" className={`${botao} bg-marca text-texto`} disabled={gravando || !motivo?.trim()}>Salvar</button>
          <button type="button" className={`${botao} text-secundario`} disabled={gravando} onClick={() => setMotivo(null)}>Cancelar</button>
        </div>
      </form>
    )
  }
  if (corpo === null && erro === null) return null
  return (
    <div ref={raiz} tabIndex={-1} className="flex flex-col gap-2 outline-none">
      <h2 className="m-0 text-[16px] font-semibold">Divergência explicada</h2>
      {corpo}
      {erro && <p role="alert" className="m-0 text-[14px] text-alerta break-words">{erro}</p>}
    </div>
  )
}

function Detalhe({ i, voltar, aoMudar, soLeitura, className }: Readonly<{ i: Intervalo; voltar: () => void; aoMudar: () => Promise<void>; soLeitura: boolean; className: string }>) {
  // O botão tocado na lista some: o detalhe começa do topo, com o foco no caminho de volta.
  const botaoVoltar = useRef<HTMLButtonElement>(null)
  // Lado a lado (PC) a lista fica à vista e o detalhe acompanha: a página não anda nem o foco sai da lista.
  useEffect(() => {
    if (window.matchMedia('(min-width: 1024px)').matches) return
    window.scrollTo(0, 0)
    botaoVoltar.current?.focus({ preventScroll: true })
  }, [i.id])
  return (
    <section className={`${cartao} ${className} lg:sticky lg:top-[calc(var(--cabecalho,180px)+12px)] lg:max-h-[calc(100dvh-var(--cabecalho,180px)-12px-var(--de-quem,0px)-72px-env(safe-area-inset-bottom))] lg:overflow-y-auto`} aria-label="Intervalo">
      <button type="button" ref={botaoVoltar} onClick={voltar}
        className={`${botao} self-start pl-3 bg-faixa text-acento gap-1.5`}>
        <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d="M15 6l-6 6 6 6" /></svg>
        Conferência
      </button>
      <div className="flex flex-col gap-1">
        <span className="text-secundario break-words">{i.conta} · {i.de} → {i.ate}</span>
        <span className={`text-[34px] leading-none font-semibold tracking-[-0.02em] tabular-nums ${i.fecha ? 'text-acento' : 'text-alerta'}`}>{i.diferenca}</span>
        <span><Selo i={i} /></span>
      </div>
      <div className="flex flex-col gap-2">
        {[['Variação do saldo', i.variacao], [`Soma dos lançamentos (${i.lancamentos})`, i.soma]].map(([rotulo, valor]) => (
          <div key={rotulo} className="bg-faixa rounded-[20px] py-3 px-4 flex justify-between gap-4">
            <span className="text-secundario">{rotulo}</span>
            <span className="font-semibold tabular-nums whitespace-nowrap">{valor}</span>
          </div>
        ))}
      </div>
      <Explicacao key={i.id} i={i} aoMudar={aoMudar} soLeitura={soLeitura} />
      <div className="flex flex-col gap-1">
        <h2 className="m-0 text-[16px] font-semibold">Suspeitos</h2>
        <Suspeitos itens={i.suspeitos} vazio="Nenhum lançamento suspeito neste intervalo." />
      </div>
    </section>
  )
}

function Lista({ c, ativo, escolher, escondida, secao }: Readonly<{ c: Montada; ativo: string | null; escolher: (id: string) => void; escondida: boolean; secao: RefObject<HTMLElement | null> }>) {
  return (
    <section ref={secao} aria-label="Intervalos entre coletas" className={`rounded-[20px] bg-cartao py-3 flex flex-col min-w-0 ${escondida ? 'max-lg:hidden' : ''}`}>
      <h2 className="m-0 mx-4 mb-2 text-[16px] font-semibold">Intervalos entre coletas</h2>
      {c.intervalos.length === 0 && <p className="m-0 px-4 py-3 text-secundario">Nenhum intervalo ainda.</p>}
      <ul className="m-0 p-0 list-none">
        {c.intervalos.map(i => (
          <li key={i.id} className="border-t border-linha">
            <button type="button" data-id={i.id} aria-pressed={i.id === ativo} onClick={() => escolher(i.id)}
              className={`w-full min-h-14 px-4 py-2.5 flex flex-col justify-center gap-1 ${i.id === ativo ? 'bg-ativa' : ''}`}>
              <span className="flex justify-between gap-4 items-baseline">
                <span className="font-medium">{i.de} → {i.ate}</span>
                <span className={`font-semibold whitespace-nowrap tabular-nums ${i.fecha ? '' : 'text-alerta'}`}>{i.diferenca}</span>
              </span>
              <span className="flex gap-2 items-center flex-wrap text-[14px] text-secundario">
                <Selo i={i} />
                <span className="break-words min-w-0">{i.conta}</span>
                {i.quantos && <span>· {i.quantos}</span>}
              </span>
            </button>
          </li>
        ))}
      </ul>
    </section>
  )
}

export function Conferencia({ pessoa, aplicados, aoGravar, aoLer }: Readonly<{
  /** De quem é a conferência (null: de quem entrou, a única que marca uma explicação). */
  pessoa: DeQuem
  /** Quantos aplicar e coletas terminaram: a conferência publicada pode ter mudado, relê sem voltar ao esqueleto. */
  aplicados: number
  /** Uma gravação mudou a versão das edições: quem mostra a faixa de pendência relê. */
  aoGravar: () => void
  /** Cada leitura que chega, com os intervalos: a bolinha dos Ajustes (df-fjyxz), só com os dados de quem entrou. */
  aoLer?: (linhas: LinhaConferencia[] | null) => void
}>) {
  // A leitura é a resposta do servidor como veio: é ela que fica na cópia, a mesma que a bolinha dos Ajustes lê.
  const ler = useCallback(() => lerConferencia(pessoa), [pessoa])
  const { carga, carregar, reler, soCopia, lidaEm } = useLeitura(ler, aplicados, COPIA.conferencia(pessoa))
  const lida = carga.fase === 'ok' ? carga.valor : null
  useEffect(() => { if (lida) aoLer?.(lida.intervalos) }, [lida, aoLer])
  const montada = useMemo(() => lida && montarConferencia(lida.intervalos, lida.suspeitos, lida.explicacoes), [lida])
  const [ativo, setAtivo] = useState<string | null>(null)
  // Ao voltar do intervalo (no celular a lista volta no lugar dele), o foco volta ao botão dele na lista.
  const lista = useRef<HTMLElement>(null)
  const voltarPara = useRef<string | null>(null)
  useEffect(() => {
    if (ativo !== null || voltarPara.current === null) return
    const alvo = [...(lista.current?.querySelectorAll<HTMLElement>('button[data-id]') ?? [])].find(b => b.dataset.id === voltarPara.current)
    voltarPara.current = null
    alvo?.focus({ preventScroll: true })
  }, [ativo])
  const voltar = () => { voltarPara.current = ativo; setAtivo(null) }
  useVoltar(ativo !== null, voltar)
  // Gravou: a faixa de pendência e a conferência relêem, sem voltar ao esqueleto.
  const aoMudar = useCallback(async () => {
    aoGravar()
    await carregar(true)
  }, [aoGravar, carregar])

  if (carga.fase === 'erro') {
    return (
      <div role="alert" className="rounded-[20px] bg-cartao px-4 py-6 flex flex-col gap-3 items-start">
        <p className="m-0">Não foi possível carregar a conferência: {carga.mensagem}</p>
        <button type="button" className={`${botao} bg-marca text-texto`} onClick={() => carregar(false)}>Tentar de novo</button>
      </div>
    )
  }

  if (!montada) return <Esqueleto destaque />
  const c = montada
  const intervalo = c.intervalos.find(i => i.id === ativo) ?? null
  // O aviso vem antes de tudo, na tela e para quem ouve a página. Lado a lado (PC) ele fica em cima da lista, e o
  // resumo (ou o intervalo, que acompanha a rolagem) toma a coluna da esquerda desde o alto, para caber acima da barra.
  // A linha do aviso tem a altura dele: um resumo mais alto que o aviso e a lista juntos não abre um vão entre os dois.
  const esquerda = soCopia ? 'lg:col-start-1 lg:row-start-1 lg:row-span-2' : ''
  return (
    <div className={`flex flex-col gap-3 lg:grid lg:grid-cols-2 lg:items-start lg:gap-5 ${soCopia ? 'lg:grid-rows-[auto_1fr]' : ''}`}>
      {soCopia && <AvisoDaCopia lidaEm={lidaEm} aoTentar={reler} className="lg:col-start-2 lg:row-start-1" />}
      {intervalo
        ? <Detalhe i={intervalo} voltar={voltar} aoMudar={aoMudar} soLeitura={pessoa !== null || soCopia} className={esquerda} />
        : <Resumo c={c} className={esquerda} />}
      <Lista c={c} ativo={intervalo?.id ?? null} escolher={id => setAtivo(id === ativo ? null : id)} escondida={intervalo !== null} secao={lista} />
    </div>
  )
}
