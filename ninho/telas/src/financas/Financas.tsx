import { useCallback, useEffect, useRef, useState } from 'react'
import { andamento, lerEdicoes, lerMeses, lerTransacoes, pedirAplicar, type Edicoes, type Execucao, type Transacao } from './api'
import { Aplicador, guardaLocal, mensagem, textoAndamento, textoFim, textoSemContato, type Fim } from './aplicar'
import { categoriasDe, contasDe, filtrar, haFiltro, opcoesDeMes, SEM_FILTRO, vizinho, type Filtro } from './filtro'
import { deslocar, mesDe, mesValido, rotuloMes, tipoConta } from './formato'
import { Linha } from './Linha'
import { Logo } from '../Logo'

// A tela do módulo finanças (df-8x0m.23.13.5), feita para a tela de um iPhone: as transações do mês,
// busca e filtros no aparelho, a troca entre os meses que existem, corrigir a categoria de uma, o aviso de edições não aplicadas e o aplicar com o andamento.

type Carga<T> = { fase: 'carregando' } | { fase: 'erro'; mensagem: string } | { fase: 'ok'; valor: T }

/** O mês do endereço (?mes=AAAA-MM), para recarregar a página no mesmo mês; senão, o mês de hoje. */
function mesInicial(): string {
  const pedido = new URLSearchParams(location.search).get('mes')
  return mesValido(pedido) ? pedido : mesDe(new Date())
}

const Seta = ({ d }: { d: string }) => (
  <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d={d} /></svg>
)
const classeSeta = 'w-11 h-11 rounded-[999px] flex items-center justify-center text-secundario disabled:opacity-40'
const classeBotao = 'h-11 px-5 rounded-[999px] bg-marca text-texto font-semibold shrink-0 disabled:opacity-40'

export function Financas() {
  const [mes, setMes] = useState(mesInicial)
  const mesAtual = useRef(mes)
  const [transacoes, setTransacoes] = useState<Carga<Transacao[]>>({ fase: 'carregando' })
  const [edicoes, setEdicoes] = useState<Carga<Edicoes>>({ fase: 'carregando' })
  const [meses, setMeses] = useState<string[] | null>(null)   // null: ainda não veio, ou não veio (a troca anda um mês por vez)
  const [filtro, setFiltro] = useState<Filtro>(SEM_FILTRO)
  const [aberta, setAberta] = useState<string | null>(null)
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
    lerTransacoes(m).then(
      valor => { if (mesAtual.current === m) setTransacoes({ fase: 'ok', valor }) },
      e => { if (mesAtual.current === m) setTransacoes({ fase: 'erro', mensagem: mensagem(e) }) },
    ), [])
  const carregarEdicoes = useCallback(() =>
    lerEdicoes().then(valor => setEdicoes({ fase: 'ok', valor }), e => setEdicoes({ fase: 'erro', mensagem: mensagem(e) })), [])

  useEffect(() => {
    mesAtual.current = mes
    // Só o ?mes= é desta tela: o resto do endereço (o ?tela= da casca) fica como está.
    const endereco = new URLSearchParams(location.search)
    endereco.set('mes', mes)
    history.replaceState(null, '', `?${endereco}`)
    setTransacoes({ fase: 'carregando' })
    setAberta(null)
    setFiltro(SEM_FILTRO)
    carregarTransacoes(mes)
  }, [mes, carregarTransacoes])
  useEffect(() => { carregarEdicoes() }, [carregarEdicoes])
  useEffect(() => { lerMeses().then(setMeses, () => setMeses(null)) }, [])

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
        : Promise.all([carregarTransacoes(mesAtual.current), carregarEdicoes()]).then(() => fim)))
      .then(fim => encerrar(textoFim(fim)),
        (e: unknown) => encerrar(`Erro na tela ao acompanhar o aplicar: ${mensagem(e)}`))
  }, [carregarTransacoes, carregarEdicoes])
  const iniciarAplicar = () => acompanhar(aplicador.iniciar())
  // A página aberta (ou recarregada) com um aplicar guardado volta a segui-lo em vez de oferecer outro.
  // Quando a tela sai (a pessoa saiu, a sessão acabou), ninguém fica acompanhando por trás.
  useEffect(() => {
    acompanhar(aplicador.retomar())
    return () => aplicador.parar()
  }, [aplicador, acompanhar])

  const valorEdicoes = edicoes.fase === 'ok' ? edicoes.valor : null
  const anterior = meses ? vizinho(meses, mes, -1) : deslocar(mes, -1)
  const proximo = meses ? vizinho(meses, mes, 1) : deslocar(mes, 1)
  const lista = transacoes.fase === 'ok' ? transacoes.valor : []
  const visiveis = filtrar(lista, filtro)
  const correcao = (id: string) => valorEdicoes?.correcoes.find(c => c.transacao_id === id)

  return (
    <div className="min-h-dvh bg-fundo font-sans text-[16px] text-texto">
      <header className="sticky top-0 z-10 bg-fundo pt-[max(12px,env(safe-area-inset-top))] pb-2 px-4">
        <div className="max-w-[480px] mx-auto">
          <div className="flex items-center justify-between gap-3">
            <h1 className="m-0 font-titulo text-[30px] leading-tight font-bold text-acento">Transações</h1>
            <Logo />
          </div>
          <nav className="flex items-center justify-between mt-1" aria-label="Mês">
            <button type="button" className={classeSeta} aria-label="Mês anterior" disabled={!anterior}
              onClick={() => anterior && setMes(anterior)}>
              <Seta d="M15 18l-6-6 6-6" />
            </button>
            {meses ? (
              <select aria-label="Mês" value={mes} onChange={e => setMes(e.target.value)}
                className="h-11 rounded-[10px] bg-faixa px-3 font-medium text-texto">
                {opcoesDeMes(meses, mes).map(m => <option key={m} value={m}>{rotuloMes(m)}</option>)}
              </select>
            ) : <span className="font-medium">{rotuloMes(mes)}</span>}
            <button type="button" className={classeSeta} aria-label="Próximo mês" disabled={!proximo}
              onClick={() => proximo && setMes(proximo)}>
              <Seta d="M9 18l6-6-6-6" />
            </button>
          </nav>
        </div>
      </header>

      <main className="max-w-[480px] mx-auto px-4 pb-[max(24px,env(safe-area-inset-bottom))] flex flex-col gap-3">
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
            <button type="button" className={classeBotao} onClick={iniciarAplicar}>Aplicar</button>
          </div>
        )}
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
          {transacoes.fase === 'carregando' && <p className="m-0 px-4 py-6 text-secundario">Carregando…</p>}
          {transacoes.fase === 'erro' && (
            <div className="px-4 py-6 flex flex-col gap-3 items-start">
              <p className="m-0">Não foi possível carregar as transações: {transacoes.mensagem}</p>
              <button type="button" className={classeBotao} onClick={() => carregarTransacoes(mes)}>Tentar de novo</button>
            </div>
          )}
          {transacoes.fase === 'ok' && transacoes.valor.length === 0 && (
            <p className="m-0 px-4 py-6 text-secundario">Nenhuma transação em {rotuloMes(mes)}.</p>
          )}
          {transacoes.fase === 'ok' && lista.length > 0 && visiveis.length === 0 && (
            <p className="m-0 px-4 py-6 text-secundario">Nenhuma transação com esses filtros.</p>
          )}
          {transacoes.fase === 'ok' && visiveis.length > 0 && (
            <ul className="m-0 p-0 list-none">
              {visiveis.map(t => (
                <Linha key={t.id} transacao={t} correcao={correcao(t.id)} categorias={valorEdicoes?.categorias ?? []}
                  aberta={aberta === t.id} alternar={() => setAberta(aberta === t.id ? null : t.id)}
                  gravado={() => { setAberta(null); carregarEdicoes() }} />
              ))}
            </ul>
          )}
        </section>
      </main>
    </div>
  )
}
