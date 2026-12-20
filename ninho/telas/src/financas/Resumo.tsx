import { useCallback, useEffect, useRef, useState } from 'react'
import { lerResumo, type CategoriaDoResumo, type DeQuem, type Resumo as DoMes } from './api'
import { Esqueleto } from '../Esqueleto'
import { mensagem } from './aplicar'
import type { Periodo } from './filtro'
import { brl, diaMes, larguraDaBarra, percentual, tipoConta } from './formato'
import { useVoltar } from '../voltar'

// A parte Resumo do módulo finanças (df-8x0m.23.19.3): o que sobrou no
// mês ou no período de meses escolhido (df-ynlyt; as faixas são os saldos do último mês dele), o que entrou e saiu, as três faixas (na conta, investido, próxima fatura) e "Para onde foi",
// a lista por categoria, que ao tocar abre o detalhe com as transações dela. As contas vêm prontas
// do servidor (ninho/financas/leitura.py::resumo); aqui só se mostra, e um número null é "—".

type Carga = { fase: 'carregando' } | { fase: 'erro'; mensagem: string } | { fase: 'ok'; valor: DoMes }

const dinheiro = (valor: number | null) => (valor === null ? '—' : brl(valor))
const chave = (c: CategoriaDoResumo) => `${c.grupo}/${c.categoria}`

function Faixa({ rotulo, valor, nota }: Readonly<{ rotulo: string; valor: number | null; nota?: string }>) {
  return (
    <div className="bg-faixa rounded-[20px] py-3 px-4 flex flex-col gap-1">
      <span className="flex justify-between gap-4">
        <span className="text-secundario">{rotulo}</span>
        <span className="font-semibold tabular-nums">{dinheiro(valor)}</span>
      </span>
      {nota && <span className="text-[14px] text-secundario">{nota}</span>}
    </div>
  )
}

// O saldo que o banco mandou se contradisse e o número é o calculado pelos lançamentos (df-27rx1).
const NOTA_SALDO_CALCULADO = 'Calculado pelos lançamentos: o saldo que o banco mandou não fecha com eles.'
// Um saldo não fecha com os lançamentos e não se sabe qual lado errou: o número é o do banco (df-19vnu).
const NOTA_SALDO_NAO_FECHA = 'O saldo de uma conta não fecha com os lançamentos: pode faltar um lançamento ou o banco pode ter errado.'

// As duas valem juntas quando uma conta foi corrigida e outra não fecha no mesmo mês.
function notaNaConta(r: DoMes) {
  const notas = [r.na_conta_corrigido && NOTA_SALDO_CALCULADO, r.na_conta_nao_fecha && NOTA_SALDO_NAO_FECHA].filter(Boolean)
  return notas.length ? notas.join(' ') : undefined
}

function Detalhe({ categoria: c, voltar, rotuloVoltar }: Readonly<{ categoria: CategoriaDoResumo; voltar: () => void; rotuloVoltar: string }>) {
  const n = c.transacoes.length
  // O botão tocado na lista some: o detalhe começa do topo, com o foco no caminho de volta.
  const botaoVoltar = useRef<HTMLButtonElement>(null)
  useEffect(() => {
    window.scrollTo(0, 0)
    botaoVoltar.current?.focus({ preventScroll: true })
  }, [])
  return (
    <section className="rounded-[20px] bg-cartao px-4 py-4 flex flex-col gap-4" aria-label={`Detalhe de ${c.categoria}`}>
      <button type="button" onClick={voltar} ref={botaoVoltar}
        className="self-start min-h-11 pl-3 pr-4 rounded-[999px] bg-faixa text-acento font-semibold flex items-center gap-1.5">
        <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d="M15 6l-6 6 6 6" /></svg>
        {rotuloVoltar}
      </button>
      <div className="flex flex-col gap-1">
        <h2 className="m-0 text-[16px] font-medium text-secundario">
          {c.categoria} · {c.grupo} · {n === 1 ? '1 transação' : `${n} transações`}
          {c.parcela !== null && ` · ${percentual(c.parcela)} do que saiu`}
        </h2>
        <span className="text-[34px] leading-none font-semibold tracking-[-0.02em] text-acento tabular-nums">{brl(c.valor)}</span>
      </div>
      <ul className="m-0 p-0 list-none flex flex-col">
        {c.transacoes.map(t => (
          <li key={t.id} className="flex justify-between gap-4 py-3 border-t border-linha">
            <span className="flex flex-col min-w-0">
              <span className="break-words">{t.nome}</span>
              <span className="text-[14px] text-secundario">{diaMes(t.date)} · {tipoConta(t.conta)}</span>
            </span>
            <span className="font-semibold whitespace-nowrap tabular-nums">{brl(t.valor)}</span>
          </li>
        ))}
      </ul>
    </section>
  )
}

export function Resumo({ periodo: { de, ate }, pessoa, aplicados }: Readonly<{ periodo: Periodo; pessoa: DeQuem; aplicados: number }>) {
  const [carga, setCarga] = useState<Carga>({ fase: 'carregando' })
  const [aberta, setAberta] = useState<string | null>(null)
  useVoltar(aberta !== null, () => setAberta(null))

  // Cada leitura (a primeira, a de outro mês ou período, a de "Tentar de novo", a de depois de um aplicar ou de uma
  // coleta) tem o seu número: só a última vale, e sair da tela invalida a que estiver no ar. A `silenciosa` mantém
  // na tela o que já está, até a resposta chegar.
  const leitura = useRef(0)
  const carregar = useCallback((silenciosa: boolean) => {
    const minha = ++leitura.current
    if (!silenciosa) {
      setCarga({ fase: 'carregando' })
      setAberta(null)
    }
    lerResumo(de, ate, pessoa).then(
      valor => {
        if (leitura.current !== minha) return
        setCarga({ fase: 'ok', valor })
        // O detalhe aberto de uma categoria que a releitura não trouxe fecha, em vez de ficar aberto sem nada na tela.
        setAberta(a => (valor.categorias.some(c => chave(c) === a) ? a : null))
      },
      e => { if (leitura.current === minha) setCarga({ fase: 'erro', mensagem: mensagem(e) }) },
    )
  }, [de, ate, pessoa])
  // Um aplicar ou uma coleta que termina muda as tabelas publicadas: relê, sem voltar ao esqueleto.
  const lidos = useRef(aplicados)
  useEffect(() => {
    carregar(lidos.current !== aplicados)
    lidos.current = aplicados
    return () => { leitura.current++ }
  }, [carregar, aplicados])

  if (carga.fase === 'carregando') return <Esqueleto destaque />
  if (carga.fase === 'erro') {
    return (
      <div role="alert" className="rounded-[20px] bg-cartao px-4 py-6 flex flex-col gap-3 items-start">
        <p className="m-0">Não foi possível carregar o resumo: {carga.mensagem}</p>
        <button type="button" className="h-11 px-5 rounded-[999px] bg-marca text-texto font-semibold" onClick={() => carregar(false)}>
          Tentar de novo
        </button>
      </div>
    )
  }

  const r = carga.valor
  const doQue = de === ate ? 'mês' : 'período'
  const escolhida = r.categorias.find(c => chave(c) === aberta)
  if (escolhida) return <Detalhe categoria={escolhida} voltar={() => setAberta(null)} rotuloVoltar={`Resumo do ${doQue}`} />

  return (
    <div className="flex flex-col gap-3">
      <section className="rounded-[20px] bg-cartao px-4 py-5 flex flex-col gap-4" aria-label={`Totais do ${doQue}`}>
        <div className="flex flex-col gap-1">
          <span className="text-secundario">{de === ate ? 'Sobrou este mês' : 'Sobrou no período'}</span>
          <span className="text-[40px] leading-none font-semibold tracking-[-0.03em] text-acento tabular-nums">{dinheiro(r.sobrou)}</span>
          <div className="flex gap-5 flex-wrap text-secundario mt-1">
            <span>Entrou <b className="text-texto font-semibold tabular-nums">{dinheiro(r.entrou)}</b></span>
            <span>Saiu <b className="text-texto font-semibold tabular-nums">{dinheiro(r.saiu)}</b></span>
          </div>
        </div>
        <div className="flex flex-col gap-2">
          <Faixa rotulo="Na conta" valor={r.na_conta} nota={notaNaConta(r)} />
          <Faixa rotulo="Investido" valor={r.investido} />
          <Faixa rotulo="Próxima fatura" valor={r.fatura} />
        </div>
      </section>

      <section className="rounded-[20px] bg-cartao py-3 px-2 flex flex-col" aria-label="Para onde foi">
        <h2 className="m-0 mx-2 mb-2 text-[16px] font-semibold">Para onde foi</h2>
        {r.categorias.length === 0 && <p className="m-0 px-2 py-3 text-secundario">Nada saiu neste {doQue}.</p>}
        {r.categorias.map(c => (
          <button key={chave(c)} type="button" onClick={() => setAberta(chave(c))}
            className="w-full min-h-14 py-2.5 px-2 rounded-[16px] flex flex-col justify-center gap-2">
            <span className="flex justify-between gap-4 items-baseline">
              <span className="font-medium break-words min-w-0">{c.categoria}</span>
              <span className="font-semibold whitespace-nowrap tabular-nums">{brl(c.valor)}</span>
            </span>
            <span className="block h-2 rounded-[999px] bg-linha overflow-hidden">
              <span className="block h-2 rounded-[999px] bg-acento" style={{ width: larguraDaBarra(c.largura) }} />
            </span>
          </button>
        ))}
      </section>
    </div>
  )
}
