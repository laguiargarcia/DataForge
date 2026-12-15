import { useCallback, useEffect, useRef, useState } from 'react'
import { andamento, corrigir, desfazer, desmarcarRevisados, lerEdicoes, lerTransacoes, marcarRevisados, pedirAplicar, type DeQuem, type Edicoes, type Execucao, type Transacao } from './api'
import { Aplicador, guardaLocal, mensagem, textoAndamento, textoFim, textoSemContato, type Fim } from './aplicar'
import { SEM_DONO } from './deQuem'
import { categoriasDe, contasDe, escolhidosEm, filtrar, haFiltro, SEM_FILTRO, type Filtro } from './filtro'
import { brl, rotuloDia, rotuloMes, tipoConta } from './formato'
import { Linha, OpcoesDeCategoria } from './Linha'
import { gravarLote, passosPara, porDia, textoDoLote, type Passo } from './lote'
import { Esqueleto } from '../Esqueleto'
import { useVoltar } from '../voltar'

// A parte Transações do módulo finanças (df-8x0m.23.13.5), feita para a tela de um iPhone: as
// transações do mês que a casca do módulo (Financas.tsx) escolheu, em grupos por dia com a soma do dia, busca e
// filtros no aparelho, corrigir a categoria de uma, ou de várias de uma vez (df-66255: segurar o dedo numa linha
// liga a seleção, a barra embaixo muda a categoria das marcadas e o aviso que fica oferece desfazer), o aviso de edições não aplicadas e o aplicar com o andamento. Com os dados de
// outra pessoa (o admin escolheu em "De quem") só lê: nenhuma linha abre, o Aplicar não é oferecido e o aplicar
// dele não é seguido nem mostrado. As
// linhas sem dono não têm edições: nem as lê.

type Carga<T> = { fase: 'carregando' } | { fase: 'erro'; mensagem: string } | { fase: 'ok'; valor: T }

const classeBotao = 'h-11 px-5 rounded-[999px] bg-marca text-texto font-semibold shrink-0 disabled:opacity-40'
const classeLigacao = 'h-11 px-3 text-acento font-medium shrink-0 disabled:opacity-40'
// Acima da barra de módulos da casca (56 px, src/App.tsx), na coluna do conteúdo.
const classeFlutuante = 'fixed inset-x-0 bottom-[calc(56px+env(safe-area-inset-bottom))] z-20 px-4 pb-3 pointer-events-none'
const classeCartaoFlutuante = 'pointer-events-auto max-w-[448px] mx-auto rounded-[20px] bg-cartao border border-linha shadow-[0_4px_16px_rgb(4_30_66/0.15)] px-4 py-3'

/** O que o último lote fez e os passos que o desfazem. */
type Lote = { texto: string; desfazer: (() => void) | null; falhou: boolean }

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
  /** Quantas vezes a pessoa tocou em "N para revisar": cada toque liga o filtro dos não revisados. */
  pedidosDeRevisar: number
  /** Uma marca de revisado foi gravada ou desfeita: a contagem do topo relê. */
  aoRevisar: () => void
}>

// O botão que abre a categoria e o tipo de conta, com quantos estão escolhidos.
function BotaoFiltros({ escolhidos, aberto, aoTocar }: Readonly<{ escolhidos: number; aberto: boolean; aoTocar: () => void }>) {
  return (
    <button type="button" aria-expanded={aberto} aria-controls="filtros-do-mes" onClick={aoTocar}
      className={`h-11 px-4 rounded-[999px] font-semibold shrink-0 ${escolhidos > 0 ? 'bg-marca' : 'bg-cartao'} text-texto`}>
      {escolhidos > 0 ? `Filtros (${escolhidos})` : 'Filtros'}
    </button>
  )
}

export function Transacoes({ mes, pessoa, visivel, aoAplicar, gravacoes, pedidosDeRevisar, aoRevisar }: Props) {
  const soLeitura = pessoa !== null
  const mesAtual = useRef(mes)
  const [transacoes, setTransacoes] = useState<Carga<Transacao[]>>({ fase: 'carregando' })
  // null: as linhas sem dono, que não têm edições.
  const [edicoes, setEdicoes] = useState<Carga<Edicoes | null>>({ fase: 'carregando' })
  const [filtro, setFiltro] = useState<Filtro>(SEM_FILTRO)
  // A categoria e o tipo de conta ficam atrás do botão Filtros, que conta os escolhidos (df-j54dc).
  const [filtrosAbertos, setFiltrosAbertos] = useState(false)
  const [aberta, setAberta] = useState<string | null>(null)
  // null: a seleção desligada; ligada, os ids marcados (só os que os filtros mostram contam).
  const [marcadas, setMarcadas] = useState<ReadonlySet<string> | null>(null)
  const [paraOnde, setParaOnde] = useState('')
  const [gravandoLote, setGravandoLote] = useState(false)
  const [lote, setLote] = useState<Lote | null>(null)
  // Escondida (outra parte de Finanças na tela), a linha aberta não é um passo do voltar: a pessoa não a vê.
  useVoltar(visivel && aberta !== null, () => setAberta(null))
  // A seleção ligada é um passo do voltar, como o "Cancelar" dela.
  useVoltar(visivel && marcadas !== null, () => setMarcadas(null))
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
    setMarcadas(null)
    setLote(null)
    setFiltro(SEM_FILTRO)
    carregarTransacoes(mes)
  }, [mes, carregarTransacoes])
  useEffect(() => { carregarEdicoes() }, [carregarEdicoes, gravacoes])
  // O toque em "N para revisar" (no aviso do topo, em qualquer parte) liga o filtro dos não revisados.
  useEffect(() => {
    if (pedidosDeRevisar > 0) setFiltro(f => ({ ...f, naoRevisadas: true }))
  }, [pedidosDeRevisar])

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

  // O foco de quem usa leitor de tela ou teclado: o aviso do lote o recebe ao aparecer (e é lido), e quando a barra
  // ou o aviso somem com o botão que o tinha, ele volta para a lista em vez de cair no começo da página.
  const regiaoLista = useRef<HTMLElement>(null)
  const regiaoLote = useRef<HTMLElement>(null)
  const flutuante = marcadas ? 'selecao' : lote?.texto ?? null
  const flutuanteAntes = useRef(flutuante)
  useEffect(() => {
    const sumiu = flutuante === null && flutuanteAntes.current !== null
    flutuanteAntes.current = flutuante
    if (sumiu && document.activeElement === document.body) regiaoLista.current?.focus({ preventScroll: true })
    else if (flutuante !== null && flutuante !== 'selecao') regiaoLote.current?.focus()
  }, [flutuante])
  const escolhidas = marcadas ? visiveis.filter(t => marcadas.has(t.id)) : []

  const ligarSelecao = (ids: string[]) => { setAberta(null); setLote(null); setParaOnde(''); setMarcadas(new Set(ids)) }
  // O toque numa linha: com a seleção ligada marca ou desmarca; senão abre ou fecha a correção dela.
  const tocar = (id: string) => {
    if (marcadas) marcar(id)
    else setAberta(aberta === id ? null : id)
  }
  const marcar = (id: string) => setMarcadas(atuais => {
    const novas = new Set(atuais)
    if (!novas.delete(id)) novas.add(id)
    return novas
  })
  // Um lote (ou o desfazer dele) grava, relê as edições e deixa o aviso com o que foi feito. Se a pessoa trocou de
  // mês enquanto ele gravava, o aviso não aparece no mês novo (o que foi gravado aparece nas linhas, ao voltar).
  const gravar = (passos: Passo[], aviso: (volta: Passo[], erro: string | null) => Lote | null) => {
    const doMes = mesAtual.current
    setGravandoLote(true)
    void gravarLote(passos, valorEdicoes?.correcoes ?? [], { corrigir, desfazer })
      .then(gravado => carregarEdicoes().then(() => {
        setGravandoLote(false)
        if (mesAtual.current !== doMes) return
        setMarcadas(null)
        setLote(aviso(gravado.volta, gravado.erro))
      }))
  }
  // Marcar (ou tirar a marca de) revisado grava, mostra na lista e avisa a contagem do topo, sem reler a lista.
  const gravarRevisao = (ids: string[], revisado: boolean) =>
    (revisado ? marcarRevisados(ids) : desmarcarRevisados(ids)).then(() => {
      const mudadas = new Set(ids)
      setTransacoes(atual => (atual.fase === 'ok'
        ? { fase: 'ok', valor: atual.valor.map(t => (mudadas.has(t.id) ? { ...t, revisado } : t)) } : atual))
      aoRevisar()
    })
  const desfazerRevisao = (ids: string[]) => {
    setGravandoLote(true)
    gravarRevisao(ids, false)
      .then(() => setLote(null), (e: unknown) => setLote({ texto: `Não foi possível desfazer: ${mensagem(e)}`, falhou: true, desfazer: () => desfazerRevisao(ids) }))
      .finally(() => setGravandoLote(false))
  }
  const avisoDeRevisadas = (ids: string[]): Lote =>
    ({ texto: ids.length === 1 ? '1 transação revisada.' : `${ids.length} transações revisadas.`, falhou: false, desfazer: () => desfazerRevisao(ids) })
  const revisarUma = (id: string) => gravarRevisao([id], true).then(() => { setAberta(null); setLote(avisoDeRevisadas([id])) })
  const revisarEscolhidas = () => {
    const ids = escolhidas.filter(t => !t.revisado).map(t => t.id)
    setGravandoLote(true)
    gravarRevisao(ids, true)
      .then(() => setLote(avisoDeRevisadas(ids)), (e: unknown) => setLote({ texto: `Não foi possível marcar como revisadas: ${mensagem(e)}`, falhou: true, desfazer: null }))
      .finally(() => { setGravandoLote(false); setMarcadas(null) })
  }
  const mudarCategoria = () => {
    const passos = passosPara(escolhidas, paraOnde, valorEdicoes?.correcoes ?? [])
    gravar(passos, (volta, erro) => (passos.length === 0 ? null
      : { texto: textoDoLote({ volta, erro }, passos.length, paraOnde), desfazer: volta.length > 0 ? () => desfazerLote(volta) : null, falhou: erro !== null }))
  }
  // O que não deu para desfazer fica no aviso, para tentar de novo.
  const desfazerLote = (passos: Passo[]) => gravar(passos, (volta, erro) => (erro === null ? null
    : { texto: `Não foi possível desfazer tudo: ${erro}`, desfazer: passos.length > volta.length ? () => desfazerLote(passos.slice(volta.length)) : null, falhou: true }))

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
          <search className="flex flex-col gap-2" aria-label="Busca e filtros">
            <div className="flex gap-2">
              <input type="search" aria-label="Buscar" placeholder="Buscar pela descrição" value={filtro.busca}
                onChange={e => setFiltro({ ...filtro, busca: e.target.value })}
                className="flex-1 min-w-0 h-11 rounded-[10px] bg-cartao px-3 text-texto placeholder:text-secundario" />
              <BotaoFiltros escolhidos={escolhidosEm(filtro)} aberto={filtrosAbertos} aoTocar={() => setFiltrosAbertos(!filtrosAbertos)} />
            </div>
            {filtrosAbertos && (
              <div id="filtros-do-mes" className="rounded-[20px] bg-cartao px-4 py-3 flex flex-col gap-3">
                <select aria-label="Categoria" value={filtro.categoria ?? ''} className="w-full h-11 rounded-[10px] bg-faixa px-3 text-texto"
                  onChange={e => setFiltro({ ...filtro, categoria: e.target.value || null })}>
                  <option value="">Todas as categorias</option>
                  {categoriasDe(lista).map(c => <option key={c} value={c}>{c}</option>)}
                </select>
                <select aria-label="Tipo de conta" value={filtro.conta ?? ''} className="w-full h-11 rounded-[10px] bg-faixa px-3 text-texto"
                  onChange={e => setFiltro({ ...filtro, conta: e.target.value || null })}>
                  <option value="">Todas as contas</option>
                  {contasDe(lista).map(c => <option key={c} value={c}>{tipoConta(c)}</option>)}
                </select>
              </div>
            )}
            <div className="flex items-center justify-between gap-3 px-1 text-[14px] text-secundario">
              <span>{visiveis.length === 1 ? '1 transação' : `${visiveis.length} transações`}</span>
              <span className="flex">
                {haFiltro(filtro) && (
                  <button type="button" className={classeLigacao} onClick={() => setFiltro(SEM_FILTRO)}>Limpar filtros</button>
                )}
                {!soLeitura && !marcadas && visiveis.length > 0 && (
                  <button type="button" className={classeLigacao} disabled={gravandoLote} onClick={() => ligarSelecao([])}>Selecionar</button>
                )}
              </span>
            </div>
          </search>
        )}

        {/* Cada dia no molde da Agenda: o título em cima, as linhas num cartão. */}
        <section ref={regiaoLista} tabIndex={-1} className="flex flex-col gap-2 outline-none" aria-label="Transações do mês">
          {transacoes.fase === 'carregando' && <Esqueleto linhas={6} />}
          {transacoes.fase === 'erro' && (
            <div className="rounded-[20px] bg-cartao px-4 py-6 flex flex-col gap-3 items-start">
              <p className="m-0">Não foi possível carregar as transações: {transacoes.mensagem}</p>
              <button type="button" className={classeBotao} onClick={() => carregarTransacoes(mes)}>Tentar de novo</button>
            </div>
          )}
          {transacoes.fase === 'ok' && transacoes.valor.length === 0 && (
            <p className="m-0 rounded-[20px] bg-cartao px-4 py-6 text-secundario">Nenhuma transação em {rotuloMes(mes)}. Elas chegam com a rodada das finanças.</p>
          )}
          {transacoes.fase === 'ok' && lista.length > 0 && visiveis.length === 0 && (
            <p className="m-0 rounded-[20px] bg-cartao px-4 py-6 text-secundario">Nenhuma transação com esses filtros. Apague a busca ou mude os filtros acima.</p>
          )}
          {transacoes.fase === 'ok' && porDia(visiveis).map(({ dia, soma, transacoes: doDia }) => (
            <div key={dia} className="flex flex-col gap-2">
              <h2 id={`dia-${dia}`} className="m-0 pt-2 px-1 flex justify-between gap-3 text-[16px] font-semibold text-acento">
                <span>{rotuloDia(dia)}</span>
                <span className="tabular-nums text-secundario">{brl(soma)}</span>
              </h2>
              <ul className="m-0 p-0 list-none rounded-[20px] bg-cartao overflow-hidden" aria-labelledby={`dia-${dia}`}>
                {doDia.map(t => (
                  <Linha key={t.id} transacao={t} correcao={correcao(t.id)} categorias={valorEdicoes?.categorias ?? []} soLeitura={soLeitura}
                    aberta={aberta === t.id} marcada={marcadas?.has(t.id)}
                    alternar={() => tocar(t.id)}
                    segurar={soLeitura || marcadas || gravandoLote ? undefined : () => ligarSelecao([t.id])}
                    revisar={revisarUma}
                    gravado={() => { setAberta(null); setLote(null); carregarEdicoes() }} />
                ))}
              </ul>
            </div>
          ))}
        </section>

        {/* O fim da lista não fica debaixo da barra nem do aviso. */}
        {(marcadas || lote) && <div className="h-48" aria-hidden="true" />}
        {marcadas && (
          <div className={classeFlutuante}>
            <section aria-label="Seleção" className={`${classeCartaoFlutuante} flex flex-col gap-2`}>
              <div className="flex items-center justify-between gap-3">
                <p className="m-0 font-semibold" aria-live="polite">
                  {escolhidas.length === 1 ? '1 selecionada' : `${escolhidas.length} selecionadas`}
                </p>
                <span className="flex">
                  <button type="button" className={classeLigacao} disabled={gravandoLote || escolhidas.length === visiveis.length}
                    onClick={() => setMarcadas(new Set(visiveis.map(t => t.id)))}>Todas</button>
                  <button type="button" className={classeLigacao} disabled={gravandoLote} onClick={() => setMarcadas(null)}>Cancelar</button>
                </span>
              </div>
              <div className="flex gap-3">
                <select aria-label="Nova categoria" value={paraOnde} disabled={gravandoLote} onChange={e => setParaOnde(e.target.value)}
                  className="flex-1 min-w-0 h-11 rounded-[10px] bg-faixa px-3 text-texto">
                  <option value="" disabled>Nova categoria</option>
                  <OpcoesDeCategoria categorias={valorEdicoes?.categorias ?? []} />
                </select>
                <button type="button" className={classeBotao} disabled={gravandoLote || !paraOnde || escolhidas.length === 0} onClick={mudarCategoria}>
                  {gravandoLote ? 'Mudando…' : 'Mudar'}
                </button>
              </div>
              <button type="button" className={`${classeLigacao} self-start`} onClick={revisarEscolhidas}
                disabled={gravandoLote || escolhidas.every(t => t.revisado)}>Revisado</button>
            </section>
          </div>
        )}
        {!marcadas && lote && (
          <div className={classeFlutuante}>
            <section ref={regiaoLote} tabIndex={-1} aria-label="Lote" className={`${classeCartaoFlutuante} flex items-center gap-1`}>
              <p className={`m-0 flex-1 min-w-0 break-words ${lote.falhou ? 'text-alerta' : ''}`}>{lote.texto}</p>
              {lote.desfazer && (
                <button type="button" className={classeLigacao} disabled={gravandoLote} onClick={lote.desfazer}>Desfazer</button>
              )}
              <button type="button" className={classeLigacao} disabled={gravandoLote} onClick={() => setLote(null)}>Fechar</button>
            </section>
          </div>
        )}
        </div>
      </div>
  )
}
