import { useCallback, useState } from 'react'
import { apelidar, COPIA, lerInvestimentos, tirarApelido, type DeQuem, type Holding } from './api'
import { Esqueleto } from '../Esqueleto'
import { AvisoDaCopia } from './AvisoDaCopia'
import { mensagem } from './aplicar'
import { brl } from './formato'
import { APELIDO_MAXIMO, apelidoValido, detalhe, esperaAplicar, titulo } from './investimentosLogica'
import { useLeitura } from './leitura'
import { useVoltar } from '../voltar'

// A parte Investimentos do módulo finanças (df-jppv.6): o Investido e cada holding ativo com o
// valor, o maior primeiro (o servidor só manda os ativos, df-5tb8h). Tocar num holding abre o apelido, o nome que a pessoa
// dá a ele: gravar e tirar valem na hora no servidor, o nome publicado só muda no próximo Aplicar
// (a faixa "Há edições não aplicadas", em Transacoes.tsx, aparece por `aoGravar`), e até lá a linha
// mostra o apelido com "vale depois do Aplicar". Com os dados de outra pessoa só lê: nenhum holding abre. Sem
// resposta do servidor também, com o aviso de quando é a cópia (df-4x4ht.16); o que já estava aberto fica, e a
// gravação que não chega diz ali por quê.

const botao = 'h-11 px-5 rounded-[999px] bg-marca text-texto font-semibold disabled:opacity-40'
const botaoLeve = 'h-11 px-4 rounded-[999px] text-acento font-medium disabled:opacity-40'

function Apelido({ holding: h, gravar, fechar }: Readonly<{
  holding: Holding
  /** Grava (ou, com null, tira) o apelido e relê a lista. */
  gravar: (apelido: string | null) => Promise<void>
  fechar: () => void
}>) {
  const [texto, setTexto] = useState(h.apelido ?? '')
  const [gravando, setGravando] = useState(false)
  const [erro, setErro] = useState<string | null>(null)
  const valido = apelidoValido(texto)
  const executar = (apelido: string | null) => {
    setGravando(true)
    setErro(null)
    gravar(apelido).then(fechar, e => { setGravando(false); setErro(mensagem(e)) })
  }
  return (
    <form className="px-4 pb-4 flex flex-col gap-3"
      onSubmit={e => { e.preventDefault(); if (valido !== null && !gravando) executar(valido) }}>
      <label className="flex flex-col gap-1 text-[14px] text-secundario">
        <span>Apelido</span>
        <input value={texto} disabled={gravando} maxLength={APELIDO_MAXIMO} onChange={e => setTexto(e.target.value)}
          className="w-full h-11 rounded-[10px] bg-faixa px-3 text-[16px] text-texto" />
      </label>
      {h.apelido !== null && h.nome !== null && h.nome !== h.apelido && (
        <p className="m-0 text-[14px] text-secundario break-words">Nome publicado: {h.nome}</p>
      )}
      {erro && <p role="alert" className="m-0 text-[14px] text-alerta break-words">{erro}</p>}
      <div className="flex gap-3 flex-wrap">
        <button type="submit" disabled={gravando || valido === null} className={botao}>Salvar</button>
        <button type="button" disabled={gravando} onClick={fechar} className={botaoLeve}>Cancelar</button>
        {h.apelido !== null && (
          <button type="button" disabled={gravando} onClick={() => executar(null)}
            className="h-11 px-4 rounded-[999px] text-alerta font-medium disabled:opacity-40">Tirar apelido</button>
        )}
      </div>
    </form>
  )
}

const classeLinha = 'w-full min-h-14 px-4 py-2.5 flex justify-between items-center gap-4 text-left'

/** O que a linha de um holding mostra: o nome, o detalhe e o valor. */
function Conteudo({ h }: Readonly<{ h: Holding }>) {
  return (
    <>
      <span className="flex flex-col min-w-0">
        <span className="font-medium break-words">{titulo(h)}</span>
        <span className="text-[14px] text-secundario break-words">{detalhe(h)}</span>
        {esperaAplicar(h) && <span className="text-[14px] text-acento">vale depois do Aplicar</span>}
      </span>
      <span className="font-semibold whitespace-nowrap tabular-nums">{brl(h.valor)}</span>
    </>
  )
}

export function Investimentos({ pessoa, aplicados, aoGravar }: Readonly<{
  /** De quem são os investimentos (null: de quem entrou, a única que dá apelido). */
  pessoa: DeQuem
  /** Quantos aplicar terminaram: os nomes e os valores publicados podem ter mudado, relê. */
  aplicados: number
  /** Uma gravação mudou a versão das edições: quem mostra a faixa de pendência relê. */
  aoGravar: () => void
}>) {
  const ler = useCallback(() => lerInvestimentos(pessoa), [pessoa])
  const { carga, carregar, soCopia, lidaEm } = useLeitura(ler, aplicados, COPIA.investimentos(pessoa))
  const soLeitura = pessoa !== null || soCopia
  const [aberto, setAberto] = useState<string | null>(null)   // o holding_uuid da linha aberta
  useVoltar(aberto !== null, () => setAberto(null))

  if (carga.fase === 'carregando') return <Esqueleto destaque />
  if (carga.fase === 'erro') {
    return (
      <div role="alert" className="rounded-[20px] bg-cartao px-4 py-6 flex flex-col gap-3 items-start">
        <p className="m-0">Não foi possível carregar os investimentos: {carga.mensagem}</p>
        <button type="button" className={botao} onClick={() => carregar(false)}>Tentar de novo</button>
      </div>
    )
  }

  const { holdings, investido } = carga.valor
  // Gravou: a faixa de pendência relê e a lista também, sem voltar ao esqueleto.
  const gravar = async (holding_uuid: string, apelido: string | null) => {
    await (apelido === null ? tirarApelido(holding_uuid) : apelidar(holding_uuid, apelido))
    aoGravar()
    await carregar(true)
  }

  return (
    <div className="flex flex-col gap-3">
      {soCopia && <AvisoDaCopia lidaEm={lidaEm} aoTentar={() => carregar(false)} />}
      <section className="rounded-[20px] bg-cartao px-4 py-5 flex flex-col gap-1" aria-label="Total investido">
        <span className="text-secundario">Investido</span>
        <span className="text-[40px] leading-none font-semibold tracking-[-0.03em] text-acento tabular-nums">{brl(investido)}</span>
      </section>
      <section className="rounded-[20px] bg-cartao py-3 flex flex-col" aria-label="Investimentos">
        <h2 className="m-0 mx-4 mb-1 text-[16px] font-semibold">Cada investimento</h2>
        {holdings.length === 0 && <p className="m-0 px-4 py-3 text-secundario">Nenhum investimento ativo.</p>}
        <ul className="m-0 p-0 list-none">
          {holdings.map(h => (
            <li key={h.holding_uuid} className="border-t border-linha">
              {soLeitura && aberto !== h.holding_uuid ? <div className={classeLinha}><Conteudo h={h} /></div> : (
                <button type="button" aria-expanded={aberto === h.holding_uuid}
                  onClick={() => setAberto(aberto === h.holding_uuid ? null : h.holding_uuid)} className={classeLinha}>
                  <Conteudo h={h} />
                </button>
              )}
              {aberto === h.holding_uuid && (
                <Apelido holding={h} gravar={apelido => gravar(h.holding_uuid, apelido)} fechar={() => setAberto(null)} />
              )}
            </li>
          ))}
        </ul>
      </section>
    </div>
  )
}
