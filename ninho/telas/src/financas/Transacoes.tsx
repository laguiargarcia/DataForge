import { useCallback, useEffect, useRef, useState } from 'react'
import { andamento, lerEdicoes, lerTransacoes, pedirAplicar, type DeQuem, type Edicoes, type Execucao, type Transacao } from './api'
import { Aplicador, guardaLocal, mensagem, textoAndamento, textoFim, textoSemContato, type Fim } from './aplicar'
import { SEM_DONO } from './deQuem'
import { categoriasDe, contasDe, filtrar, haFiltro, SEM_FILTRO, type Filtro } from './filtro'
import { rotuloMes, tipoConta } from './formato'
import { Linha } from './Linha'
import { Esqueleto } from '../Esqueleto'
import { useVoltar } from '../voltar'

// A parte Transações do módulo finanças (df-8x0m.23.13.5), feita para a tela de um iPhone: as
// transações do mês que a casca do módulo (Financas.tsx) escolheu, busca e filtros no aparelho,
// corrigir a categoria de uma, o aviso de edições não aplicadas e o aplicar com o andamento. Com os dados de
// outra pessoa (o admin escolheu em "De quem") só lê: nenhuma linha abre, o Aplicar não é oferecido e o aplicar
// dele não é seguido nem mostrado. As
// linhas sem dono não têm edições: nem as lê.

type Carga<T> = { fase: 'carregando' } | { fase: 'erro'; mensagem: string } | { fase: 'ok'; valor: T }

const classeBotao = 'h-11 px-5 rounded-[999px] bg-marca text-texto font-semibold shrink-0 disabled:opacity-40'

type Props = Readonly<{
  mes: string
  /** De quem são as transações (null: de quem entrou, a única que grava). */
  pessoa: DeQuem
  /** Falso com outra parte aberta: a lista some, os avisos do aplicar ficam (valem para o módulo todo). */
  visivel: boolean
  /** Um aplicar terminou e as tabelas publicadas podem ter mudado: quem as mostra relê. */
  aoAplicar: () => void
  /** Quantas gravações de outra parte (as Categorias) mudaram a versão das edições: relê, para a faixa de pendência aparecer. */
  gravacoes: number
}>

export function Transacoes({ mes, pessoa, visivel, aoAplicar, gravacoes }: Props) {
  const soLeitura = pessoa !== null
  const mesAtual = useRef(mes)
  const [transacoes, setTransacoes] = useState<Carga<Transacao[]>>({ fase: 'carregando' })
  // null: as linhas sem dono, que não têm edições.
  const [edicoes, setEdicoes] = useState<Carga<Edicoes | null>>({ fase: 'carregando' })
  const [filtro, setFiltro] = useState<Filtro>(SEM_FILTRO)
  const [aberta, setAberta] = useState<string | null>(null)
  // Escondida (outra parte de Finanças na tela), a linha aberta não é um passo do voltar: a pessoa não a vê.
  useVoltar(visivel && aberta !== null, () => setAberta(null))
  // Do toque em "Aplicar" (ou da página aberta com um aplicar em curso) até as leituras voltarem.
  const [aplicando, setAplicando] = useState(false)
  const [execucao, setExecucao] = useState<Execucao | null>(null)
  const [semContato, setSemContato] = useState<string | null>(null)
  const [falhaAplicar, setFalhaAplicar] = useState<string | null>(null)
  const [aplicador] = useState(() => new Aplicador({ pedirAplicar, andamento }, guardaLocal('ninho.aplicar.run_id'), {
    aoMudar: e => { setExecucao(e); setSemContato(null) },
    aoPerderContato: e => setSemContato(textoSemContato(e)),
  }))

  const carregarTransacoes = useCallback((m: string) =>
    lerTransacoes(m, pessoa).then(
      valor => { if (mesAtual.current === m) setTransacoes({ fase: 'ok', valor }) },
      e => { if (mesAtual.current === m) setTransacoes({ fase: 'erro', mensagem: mensagem(e) }) },
    ), [pessoa])
  const carregarEdicoes = useCallback(() =>
    (pessoa === SEM_DONO ? Promise.resolve(null) : lerEdicoes(pessoa))
      .then(valor => setEdicoes({ fase: 'ok', valor }), e => setEdicoes({ fase: 'erro', mensagem: mensagem(e) })), [pessoa])

  useEffect(() => {
    mesAtual.current = mes
    setTransacoes({ fase: 'carregando' })
    setAberta(null)
    setFiltro(SEM_FILTRO)
    carregarTransacoes(mes)
  }, [mes, carregarTransacoes])
  useEffect(() => { carregarEdicoes() }, [carregarEdicoes, gravacoes])

  const acompanhar = useCallback((execucaoInteira: Promise<Fim> | null) => {
    if (!execucaoInteira) return   // um aplicar já está em curso: o toque não pede outro
    setAplicando(true)
    setFalhaAplicar(null)
    // Com fim ou com erro, a tela sai do "Aplicando" e mostra o aviso, se houver.
    const encerrar = (aviso: string | null) => {
      setAplicando(false)
      setExecucao(null)
      setSemContato(null)
      setFalhaAplicar(aviso)
    }
    execucaoInteira
      // A faixa de andamento fica até as duas leituras voltarem, para o aviso não piscar. Parada (a
      // tela saiu ou a sessão acabou), não há o que reler.
      .then<Fim>(fim => (fim.tipo === 'parada' ? fim
        : Promise.all([carregarTransacoes(mesAtual.current), carregarEdicoes()]).then(() => { aoAplicar(); return fim })))
      .then(fim => encerrar(textoFim(fim)),
        (e: unknown) => encerrar(`Erro na tela ao acompanhar o aplicar: ${mensagem(e)}`))
  }, [carregarTransacoes, carregarEdicoes, aoAplicar])
  const iniciarAplicar = () => acompanhar(aplicador.iniciar())
  // A página aberta (ou recarregada) com um aplicar guardado volta a segui-lo em vez de oferecer outro.
  // Quando a tela sai (a pessoa saiu, a sessão acabou), ninguém fica acompanhando por trás. O aplicar é de quem
  // entrou: na tela de outra pessoa ele não aparece, e volta a ser seguido quando o admin volta aos dados dele.
  useEffect(() => {
    if (soLeitura) return
    acompanhar(aplicador.retomar())
    return () => aplicador.parar()
  }, [aplicador, acompanhar, soLeitura])

  const valorEdicoes = edicoes.fase === 'ok' ? edicoes.valor : null
  const lista = transacoes.fase === 'ok' ? transacoes.valor : []
  const visiveis = filtrar(lista, filtro)
  const correcao = (id: string) => valorEdicoes?.correcoes.find(c => c.transacao_id === id)

  // Sem caixa própria (contents): os avisos e a lista são itens da coluna da casca, e a lista escondida
  // não deixa espaço.
  return (
      <div className="contents">
        {aplicando && (
          <output className="block rounded-[20px] bg-ativa px-4 py-3">
            {semContato ?? (execucao ? textoAndamento(execucao) : 'Aplicando…')}
          </output>
        )}
        {!aplicando && falhaAplicar && (
          <div role="alert" className="rounded-[20px] bg-alerta-fundo px-4 py-3 flex items-center gap-3">
            <p className="m-0 flex-1 text-alerta break-words min-w-0">{falhaAplicar}</p>
            <button type="button" className={classeBotao} onClick={iniciarAplicar}>Tentar de novo</button>
          </div>
        )}
        {!aplicando && !falhaAplicar && valorEdicoes?.pendente && (
          <div className="rounded-[20px] bg-cartao px-4 py-3 flex items-center gap-3">
            <p className="m-0 flex-1">Há edições não aplicadas</p>
            {!soLeitura && <button type="button" className={classeBotao} onClick={iniciarAplicar}>Aplicar</button>}
          </div>
        )}
        <div className={visivel ? 'contents' : 'hidden'}>
        {edicoes.fase === 'erro' && (
          <p role="alert" className="m-0 text-[14px] text-alerta">Não foi possível ler as edições: {edicoes.mensagem}</p>
        )}

        {transacoes.fase === 'ok' && lista.length > 0 && (
          <search className="rounded-[20px] bg-cartao px-4 py-3 flex flex-col gap-3" aria-label="Busca e filtros">
            <input type="search" aria-label="Buscar" placeholder="Buscar pela descrição" value={filtro.busca}
              onChange={e => setFiltro({ ...filtro, busca: e.target.value })}
              className="w-full h-11 rounded-[10px] bg-faixa px-3 text-texto placeholder:text-secundario" />
            <div className="flex gap-3">
              <select aria-label="Categoria" value={filtro.categoria ?? ''} className="flex-1 min-w-0 h-11 rounded-[10px] bg-faixa px-3 text-texto"
                onChange={e => setFiltro({ ...filtro, categoria: e.target.value || null })}>
                <option value="">Todas as categorias</option>
                {categoriasDe(lista).map(c => <option key={c} value={c}>{c}</option>)}
              </select>
              <select aria-label="Tipo de conta" value={filtro.conta ?? ''} className="flex-1 min-w-0 h-11 rounded-[10px] bg-faixa px-3 text-texto"
                onChange={e => setFiltro({ ...filtro, conta: e.target.value || null })}>
                <option value="">Todas as contas</option>
                {contasDe(lista).map(c => <option key={c} value={c}>{tipoConta(c)}</option>)}
              </select>
            </div>
            <div className="flex items-center justify-between gap-3 text-[14px] text-secundario">
              <span>{visiveis.length === 1 ? '1 transação' : `${visiveis.length} transações`}</span>
              {haFiltro(filtro) && (
                <button type="button" className="h-11 px-3 text-acento font-medium" onClick={() => setFiltro(SEM_FILTRO)}>Limpar filtros</button>
              )}
            </div>
          </search>
        )}

        <section className="rounded-[20px] bg-cartao overflow-hidden" aria-label="Transações do mês">
          {transacoes.fase === 'carregando' && <Esqueleto linhas={6} className="" />}
          {transacoes.fase === 'erro' && (
            <div className="px-4 py-6 flex flex-col gap-3 items-start">
              <p className="m-0">Não foi possível carregar as transações: {transacoes.mensagem}</p>
              <button type="button" className={classeBotao} onClick={() => carregarTransacoes(mes)}>Tentar de novo</button>
            </div>
          )}
          {transacoes.fase === 'ok' && transacoes.valor.length === 0 && (
            <p className="m-0 px-4 py-6 text-secundario">Nenhuma transação em {rotuloMes(mes)}. Elas chegam com a rodada das finanças.</p>
          )}
          {transacoes.fase === 'ok' && lista.length > 0 && visiveis.length === 0 && (
            <p className="m-0 px-4 py-6 text-secundario">Nenhuma transação com esses filtros. Apague a busca ou mude os filtros acima.</p>
          )}
          {transacoes.fase === 'ok' && visiveis.length > 0 && (
            <ul className="m-0 p-0 list-none">
              {visiveis.map(t => (
                <Linha key={t.id} transacao={t} correcao={correcao(t.id)} categorias={valorEdicoes?.categorias ?? []} soLeitura={soLeitura}
                  aberta={aberta === t.id} alternar={() => setAberta(aberta === t.id ? null : t.id)}
                  gravado={() => { setAberta(null); carregarEdicoes() }} />
              ))}
            </ul>
          )}
        </section>
        </div>
      </div>
  )
}
