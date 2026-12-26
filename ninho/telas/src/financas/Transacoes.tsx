import { useCallback, useEffect, useRef, useState } from 'react'
import { andamento, COPIA, corrigir, desfazer, lerEdicoes, lerTransacoes, pedirAplicar, type DeQuem, type Execucao } from './api'
import { AvisoDaCopia } from './AvisoDaCopia'
import { Aplicador, guardaLocal, mensagem, textoAndamento, textoFim, textoSemContato, type Fim } from './aplicar'
import { SEM_DONO } from './deQuem'
import { bancosDe, categoriasDe, contasDe, escolhidosEm, filtrar, haFiltro, maisDeUmAno, SEM_FILTRO, type Filtro } from './filtro'
import { brl, rotuloDia, tipoConta } from './formato'
import { Linha, OpcoesDeCategoria } from './Linha'
import { useLeitura } from './leitura'
import { useRevisao, type Lote } from './revisao'
import { gravarLote, passosPara, porDia, primeirosDias, textoDoLote, type Passo } from './lote'
import { Esqueleto } from '../Esqueleto'
import { useVoltar } from '../voltar'

// A parte Transações do módulo finanças (df-8x0m.23.13.5), feita para a tela de um iPhone: todas as transações da
// pessoa, de todos os meses (df-65be2), lidas de uma vez e desenhadas aos poucos conforme ela desliza, em grupos por
// dia com a soma do dia; a busca, o período, a categoria, o banco, o tipo de conta e o "só não revisadas" (df-uyqru)
// ficam atrás do botão Filtros e valem no aparelho; corrigir a categoria de uma, ou de várias de uma vez (df-66255:
// segurar o dedo numa linha liga a seleção, e só isso a liga; a barra embaixo muda a categoria das marcadas ou as marca
// como revisadas, e o aviso que fica oferece desfazer), o aviso de edições não aplicadas e o aplicar com o andamento. Com os dados de
// outra pessoa (o admin escolheu em "De quem") só lê: nenhuma linha abre, o Aplicar não é oferecido e o aplicar
// dele não é seguido nem mostrado. Sem resposta do servidor também só lê, com o aviso de quando é a cópia
// (src/financas/AvisoDaCopia.tsx; df-4x4ht.16): só a linha que já estava aberta e a seleção já ligada ficam, e o
// aplicar que já estava em curso segue sendo acompanhado. As
// linhas sem dono não têm edições nem marca de revisado: nem as lê, nem oferece o filtro. Quando a lista junta mais de um ano, cada dia leva o ano.

const classeBotao = 'h-11 px-5 rounded-[999px] bg-marca text-texto font-semibold shrink-0 disabled:opacity-40'
const classeLigacao = 'h-11 px-3 text-acento font-medium shrink-0 disabled:opacity-40'
// Acima da barra de módulos da casca (56 px, src/App.tsx), na coluna do conteúdo.
const classeFlutuante = 'fixed inset-x-0 bottom-[calc(56px+env(safe-area-inset-bottom))] z-20 px-4 pb-3 pointer-events-none'
const classeCartaoFlutuante = 'pointer-events-auto max-w-[448px] mx-auto rounded-[20px] bg-cartao border border-linha shadow-[0_4px_16px_rgb(4_30_66/0.15)] px-4 py-3'


type Props = Readonly<{
  /** De quem são as transações (null: de quem entrou, a única que grava). */
  pessoa: DeQuem
  /** Falso com outra parte aberta: a lista some, os avisos do aplicar ficam (valem para o módulo todo). */
  visivel: boolean
  /** Um aplicar terminou e as tabelas publicadas podem ter mudado: quem as mostra relê. */
  aoAplicar: () => void
  /** Quantas gravações de outra parte (as Categorias) mudaram a versão das edições: relê, para a faixa de pendência aparecer. */
  gravacoes: number
  /** Quantas coletas terminaram com a tela aberta: as transações e as edições relêem, sem voltar ao esqueleto. */
  coletas: number
}>

// Quantas linhas a lista desenha a mais a cada vez que a pessoa chega perto do fim: o iPhone não desenha bem as
// quase duas mil de uma vez.
const PASSO = 40
// A que distância do fim da lista o próximo passo é desenhado, para ele já estar pronto quando o dedo chegar.
const ANTES_DO_FIM = '800px'
const classeCampo = 'w-full h-11 rounded-[10px] bg-faixa px-3 text-[16px] text-texto'

// O botão que abre a busca e os filtros, com quantos estão escolhidos.
function BotaoFiltros({ escolhidos, aberto, aoTocar }: Readonly<{ escolhidos: number; aberto: boolean; aoTocar: () => void }>) {
  return (
    <button type="button" aria-expanded={aberto} aria-controls="filtros-das-transacoes" onClick={aoTocar}
      className={`h-11 px-4 rounded-[999px] font-semibold shrink-0 ${escolhidos > 0 ? 'bg-marca' : 'bg-cartao'} text-texto`}>
      {escolhidos > 0 ? `Filtros (${escolhidos})` : 'Filtros'}
    </button>
  )
}

export function Transacoes({ pessoa, visivel, aoAplicar, gravacoes, coletas }: Props) {
  const deOutraPessoa = pessoa !== null
  const lerAsTransacoes = useCallback(() => lerTransacoes(pessoa), [pessoa])
  const lidas = useLeitura(lerAsTransacoes, coletas, COPIA.transacoes(pessoa))
  const { carga: transacoes, carregar: carregarTransacoes, alterar: alterarTransacoes } = lidas
  // null: as linhas sem dono, que não têm edições.
  const lerAsEdicoes = useCallback(() => (pessoa === SEM_DONO ? Promise.resolve(null) : lerEdicoes(pessoa)), [pessoa])
  const lidasAsEdicoes = useLeitura(lerAsEdicoes, coletas, pessoa === SEM_DONO ? undefined : COPIA.edicoes(pessoa))
  const { carga: edicoes, carregar: carregarEdicoes } = lidasAsEdicoes
  // Sem resposta do servidor a uma das duas leituras, nada se grava; a cópia na tela é tão velha quanto a mais velha.
  const soCopia = lidas.soCopia || lidasAsEdicoes.soCopia
  const copiaDe = lidasAsEdicoes.lidaEm !== null && lidas.lidaEm !== null && lidasAsEdicoes.lidaEm < lidas.lidaEm ? lidasAsEdicoes.lidaEm : lidas.lidaEm
  const soLeitura = deOutraPessoa || soCopia
  const gravacoesLidas = useRef(gravacoes)
  useEffect(() => {
    if (gravacoesLidas.current === gravacoes) return
    gravacoesLidas.current = gravacoes
    void carregarEdicoes(true)
  }, [carregarEdicoes, gravacoes])
  const [filtro, setFiltro] = useState<Filtro>(SEM_FILTRO)
  // A busca e os filtros ficam atrás do botão Filtros, que conta os escolhidos (df-j54dc, df-65be2).
  const [filtrosAbertos, setFiltrosAbertos] = useState(false)
  // Quantas linhas a lista desenha (em dias inteiros); um filtro novo volta ao começo.
  const [limite, setLimite] = useState(PASSO)
  const filtrarPor = (novo: Filtro) => { setFiltro(novo); setLimite(PASSO) }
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
  // Na cópia nenhuma linha abre nem se marca. A que já estava aberta, e a seleção já ligada, ficam: a gravação que
  // não chega diz por quê na linha, com o que a pessoa escolheu, e a do lote no aviso dele, com a seleção desfeita.
  const parada = (id: string) => deOutraPessoa || (soCopia && aberta !== id && marcadas === null)
  // Do toque em "Aplicar" (ou da página aberta com um aplicar em curso) até as leituras voltarem.
  const [aplicando, setAplicando] = useState(false)
  const [execucao, setExecucao] = useState<Execucao | null>(null)
  const [semContato, setSemContato] = useState<string | null>(null)
  const [falhaAplicar, setFalhaAplicar] = useState<string | null>(null)
  const [aplicador] = useState(() => new Aplicador({ pedirAplicar, andamento }, guardaLocal('ninho.aplicar.run_id'), {
    aoMudar: e => { setExecucao(e); setSemContato(null) },
    aoPerderContato: e => setSemContato(textoSemContato(e)),
  }))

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
        : Promise.all([carregarTransacoes(true), carregarEdicoes(true)]).then(() => { aoAplicar(); return fim })))
      .then(fim => encerrar(textoFim(fim)),
        (e: unknown) => encerrar(`Erro na tela ao acompanhar o aplicar: ${mensagem(e)}`))
  }, [carregarTransacoes, carregarEdicoes, aoAplicar])
  const iniciarAplicar = () => acompanhar(aplicador.iniciar())
  // A página aberta (ou recarregada) com um aplicar guardado volta a segui-lo em vez de oferecer outro.
  // Quando a tela sai (a pessoa saiu, a sessão acabou), ninguém fica acompanhando por trás. O aplicar é de quem
  // entrou: na tela de outra pessoa ele não aparece, e volta a ser seguido quando o admin volta aos dados dele.
  useEffect(() => {
    if (deOutraPessoa) return
    acompanhar(aplicador.retomar())
    return () => aplicador.parar()
  }, [aplicador, acompanhar, deOutraPessoa])

  const valorEdicoes = edicoes.fase === 'ok' ? edicoes.valor : null
  const lista = transacoes.fase === 'ok' ? transacoes.valor : []
  // Com "só não revisadas", o que acaba de ser revisado sai da lista na hora, e o desfazer o traz de volta ao lugar.
  const visiveis = filtrar(lista, filtro)
  const dias = porDia(visiveis)
  const comAno = maisDeUmAno(visiveis)
  const desenhados = primeirosDias(dias, limite)
  const haMais = desenhados.length < dias.length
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
  }, [flutuante, lote])
  const { revisando, revisarUma, revisarVarias } = useRevisao({ alterarTransacoes, setLote, setAberta, setMarcadas })
  const ocupado = gravandoLote || revisando
  const escolhidas = marcadas ? visiveis.filter(t => marcadas.has(t.id)) : []

  // Perto do fim do que está desenhado, a lista desenha mais um passo. O vigia é refeito a cada passo: se o fim
  // ainda estiver perto (uma tela alta), ele avisa de novo na hora. Escondida, a lista não tem fim à vista.
  const maisAbaixo = useRef<HTMLButtonElement>(null)
  useEffect(() => {
    const alvo = maisAbaixo.current
    if (!alvo || !visivel) return
    const vigia = new IntersectionObserver(vistos => {
      if (vistos.some(v => v.isIntersecting)) setLimite(l => l + PASSO)
    }, { rootMargin: `0px 0px ${ANTES_DO_FIM} 0px` })
    vigia.observe(alvo)
    return () => vigia.disconnect()
  }, [limite, haMais, visivel])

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
  // Um lote (ou o desfazer dele) grava, relê as edições e deixa o aviso com o que foi feito.
  const gravar = (passos: Passo[], aviso: (volta: Passo[], erro: string | null) => Lote | null) => {
    setGravandoLote(true)
    void gravarLote(passos, valorEdicoes?.correcoes ?? [], { corrigir, desfazer })
      .then(gravado => carregarEdicoes(true).then(() => {
        setGravandoLote(false)
        setMarcadas(null)
        setLote(aviso(gravado.volta, gravado.erro))
      }))
  }
  const revisarEscolhidas = () => revisarVarias(escolhidas.filter(t => !t.revisado).map(t => t.id))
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
            {!soLeitura && <button type="button" className={classeBotao} onClick={iniciarAplicar}>Tentar de novo</button>}
          </div>
        )}
        {!aplicando && !falhaAplicar && valorEdicoes?.pendente && (
          <div className="rounded-[20px] bg-cartao px-4 py-3 flex items-center gap-3">
            <p className="m-0 flex-1">Há edições não aplicadas{soCopia && !deOutraPessoa && '. Aplicar pede rede.'}</p>
            {!soLeitura && <button type="button" className={classeBotao} onClick={iniciarAplicar}>Aplicar</button>}
          </div>
        )}
        <div className={visivel ? 'contents' : 'hidden'}>
        {soCopia && transacoes.fase === 'ok' && (
          <AvisoDaCopia lidaEm={copiaDe} aoTentar={() => Promise.all([lidas.reler(), lidasAsEdicoes.reler()])} />
        )}
        {edicoes.fase === 'erro' && (
          <p role="alert" className="m-0 text-[14px] text-alerta">Não foi possível ler as edições: {edicoes.mensagem}</p>
        )}

        {transacoes.fase === 'ok' && lista.length > 0 && (
          <search className="flex flex-col gap-2" aria-label="Busca e filtros">
            <div className="flex items-center gap-3">
              <BotaoFiltros escolhidos={escolhidosEm(filtro)} aberto={filtrosAbertos} aoTocar={() => setFiltrosAbertos(!filtrosAbertos)} />
              <span className="flex-1 min-w-0 text-[14px] text-secundario">
                {visiveis.length === 1 ? '1 transação' : `${visiveis.length} transações`}
              </span>
            </div>
            {filtrosAbertos && (
              <div id="filtros-das-transacoes" className="rounded-[20px] bg-cartao px-4 py-3 flex flex-col gap-3">
                <input type="search" aria-label="Buscar" placeholder="Buscar pela descrição" value={filtro.busca}
                  onChange={e => filtrarPor({ ...filtro, busca: e.target.value })}
                  className={`${classeCampo} placeholder:text-secundario`} />
                <div className="flex gap-3">
                  <label className="flex-1 min-w-0 flex flex-col gap-1 text-[14px] text-secundario">
                    De
                    <input type="date" value={filtro.de} max={filtro.ate || undefined} className={classeCampo}
                      onChange={e => filtrarPor({ ...filtro, de: e.target.value })} />
                  </label>
                  <label className="flex-1 min-w-0 flex flex-col gap-1 text-[14px] text-secundario">
                    Até
                    <input type="date" value={filtro.ate} min={filtro.de || undefined} className={classeCampo}
                      onChange={e => filtrarPor({ ...filtro, ate: e.target.value })} />
                  </label>
                </div>
                <select aria-label="Categoria" value={filtro.categoria ?? ''} className={classeCampo}
                  onChange={e => filtrarPor({ ...filtro, categoria: e.target.value || null })}>
                  <option value="">Todas as categorias</option>
                  {categoriasDe(lista).map(c => <option key={c} value={c}>{c}</option>)}
                </select>
                <select aria-label="Banco" value={filtro.banco ?? ''} className={classeCampo}
                  onChange={e => filtrarPor({ ...filtro, banco: e.target.value || null })}>
                  <option value="">Todos os bancos</option>
                  {bancosDe(lista).map(b => <option key={b} value={b}>{b}</option>)}
                </select>
                <select aria-label="Tipo de conta" value={filtro.conta ?? ''} className={classeCampo}
                  onChange={e => filtrarPor({ ...filtro, conta: e.target.value || null })}>
                  <option value="">Todas as contas</option>
                  {contasDe(lista).map(c => <option key={c} value={c}>{tipoConta(c)}</option>)}
                </select>
                {pessoa !== SEM_DONO && (
                  <label className="min-h-11 flex items-center gap-3">
                    <input type="checkbox" checked={filtro.naoRevisadas} className="size-5 accent-acento"
                      onChange={e => filtrarPor({ ...filtro, naoRevisadas: e.target.checked })} />
                    <span>Só não revisadas</span>
                  </label>
                )}
                {haFiltro(filtro) && (
                  <button type="button" className={`${classeLigacao} self-start -ml-3`} onClick={() => filtrarPor(SEM_FILTRO)}>Limpar filtros</button>
                )}
              </div>
            )}
          </search>
        )}

        {/* Cada dia: o título em cima, as linhas num cartão. */}
        <section ref={regiaoLista} tabIndex={-1} className="flex flex-col gap-2 outline-none" aria-label="Transações">
          {transacoes.fase === 'carregando' && <Esqueleto linhas={6} />}
          {transacoes.fase === 'erro' && (
            <div className="rounded-[20px] bg-cartao px-4 py-6 flex flex-col gap-3 items-start">
              <p className="m-0">Não foi possível carregar as transações: {transacoes.mensagem}</p>
              <button type="button" className={classeBotao} onClick={() => carregarTransacoes(false)}>Tentar de novo</button>
            </div>
          )}
          {transacoes.fase === 'ok' && lista.length === 0 && (
            <p className="m-0 rounded-[20px] bg-cartao px-4 py-6 text-secundario">Nenhuma transação ainda.</p>
          )}
          {transacoes.fase === 'ok' && lista.length > 0 && visiveis.length === 0 && (
            <p className="m-0 rounded-[20px] bg-cartao px-4 py-6 text-secundario">Nenhuma transação com esses filtros.</p>
          )}
          {transacoes.fase === 'ok' && desenhados.map(({ dia, soma, transacoes: doDia }) => (
            <div key={dia} className="flex flex-col gap-2">
              <h2 id={`dia-${dia}`} className="m-0 pt-2 px-1 flex justify-between gap-3 text-[16px] font-semibold text-acento">
                <span>{rotuloDia(dia, comAno)}</span>
                <span className="tabular-nums text-secundario">{brl(soma)}</span>
              </h2>
              <ul className="m-0 p-0 list-none rounded-[20px] bg-cartao overflow-hidden" aria-labelledby={`dia-${dia}`}>
                {doDia.map(t => (
                  <Linha key={t.id} transacao={t} correcao={correcao(t.id)} categorias={valorEdicoes?.categorias ?? []} soLeitura={parada(t.id)}
                    aberta={aberta === t.id} marcada={marcadas?.has(t.id)}
                    alternar={() => tocar(t.id)}
                    segurar={soLeitura || marcadas || ocupado ? undefined : () => ligarSelecao([t.id])}
                    revisar={revisarUma}
                    gravado={() => { setAberta(null); setLote(null); void carregarEdicoes(true) }} />
                ))}
              </ul>
            </div>
          ))}
          {/* Chegar perto dele desenha mais (o vigia acima); o toque faz o mesmo, para quem não desliza. */}
          {transacoes.fase === 'ok' && haMais && (
            <button ref={maisAbaixo} type="button" className={`${classeLigacao} self-center`} onClick={() => setLimite(l => l + PASSO)}>
              Mostrar mais
            </button>
          )}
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
                <button type="button" className={classeLigacao} disabled={ocupado} onClick={() => setMarcadas(null)}>Cancelar</button>
              </div>
              <div className="flex gap-3">
                <select aria-label="Nova categoria" value={paraOnde} disabled={ocupado} onChange={e => setParaOnde(e.target.value)}
                  className="flex-1 min-w-0 h-11 rounded-[10px] bg-faixa px-3 text-texto">
                  <option value="" disabled>Nova categoria</option>
                  <OpcoesDeCategoria categorias={valorEdicoes?.categorias ?? []} />
                </select>
                <button type="button" className={classeBotao} disabled={ocupado || !paraOnde || escolhidas.length === 0} onClick={mudarCategoria}>
                  {gravandoLote ? 'Mudando…' : 'Mudar'}
                </button>
              </div>
              <button type="button" className={`${classeLigacao} self-start`} onClick={revisarEscolhidas}
                disabled={ocupado || escolhidas.every(t => t.revisado)}>Revisado</button>
            </section>
          </div>
        )}
        {!marcadas && lote && (
          <div className={classeFlutuante}>
            <section ref={regiaoLote} tabIndex={-1} aria-label="Lote" className={`${classeCartaoFlutuante} flex items-center gap-1`}>
              <p className={`m-0 flex-1 min-w-0 break-words ${lote.falhou ? 'text-alerta' : ''}`}>{lote.texto}</p>
              {lote.desfazer && (
                <button type="button" className={classeLigacao} disabled={ocupado || soLeitura} onClick={lote.desfazer}>Desfazer</button>
              )}
              <button type="button" className={classeLigacao} disabled={ocupado} onClick={() => setLote(null)}>Fechar</button>
            </section>
          </div>
        )}
        </div>
      </div>
  )
}
