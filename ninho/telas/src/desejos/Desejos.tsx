import { useCallback, useEffect, useMemo, useRef, useState, type FormEvent } from 'react'
import {
  adicionar, anotar, apagar, apagarLista, comAnotacao, comDesejo, comoLink, DEI, desanotar, AINDA_NAO_DEI, NAO_VOU_MAIS_DAR, destinos,
  donoDaLista, editar, editarLista, eLink, ICONES, lerTudo, LIMITE_ANOTACAO, LIMITE_ANOTACOES, LIMITE_TITULO, linkCurto,
  movido, mudado, PARTES, passoDoPresente, presenteNaFila, PRIORIDADES, semAnotacao, semDesejo, type Anotacao, type Dados, type Desejo, type Lista, type Prioridade, VOU_DAR,
} from './api'
import type { Eu } from '../eu'
import { mandar, useDados } from '../dados'
import { novoId, type Mudanca } from '../guarda/fila'
import { usePendentes } from '../guarda/rede'
import { useDesfazer } from '../desfazer'
import { Esqueleto } from '../Esqueleto'
import { Canto } from '../Canto'
import {
  classeBotao, classeDiscreto, classeFolgaDoPolegar, comLista, EdicaoNaTela, IconeQueEdita, mudarListas, PertoDoPolegar, semLista, Voltar,
  type AcoesDaLista, type Aparencia, type Marcas,
} from '../listas'
import { useVoltar } from '../voltar'

// A tela de uma lista do módulo desejos (df-8x0m.23.22.3, df-q0f5n.4), para a tela de um iPhone, no
// molde da Lista: o voltar para o índice e o nome da lista no alto (o ícone com lápis edita a lista,
// df-shar0), os itens da lista, só com o título enquanto fechados (df-haihx), e os realizados
// recolhidos no fim. Tocar num item abre-o só para ver (df-zfrqh): a descrição e os links, cada um na sua parte
// (a anotação que o servidor diz ser um endereço é um link, aberto em outra aba, com o texto encurtado), marcar
// realizado e, numa lista de outra pessoa, "Vou dar este" e depois "Dei" (o presente-surpresa em dois passos,
// df-8x0m.23.23.2, df-yataq). O Editar do item aberto mostra o resto: anotar, apagar uma anotação, mudar o título,
// mover para outra lista, dar a prioridade (df-j8t5v), e apagar (sem perguntar: o aviso
// oferece Desfazer, e o apagar só é feito quando ele termina, df-d0b9v). A lista é lida ao abrir a tela e de novo cada vez que a tela ou a página
// volta a aparecer (src/dados.ts). Quem a monta dá `key` com o id da lista: a tela de outra lista
// começa do zero.
// Sem rede (df-4x4ht.13, df-4x4ht.14) ela mostra a cópia local do que leu (os desejos de todas as listas, as listas e
// as pessoas), e cada mudança num desejo, e na lista pela edição no alto, aparece no toque e espera na fila, que a
// manda quando há rede (src/guarda): a que o servidor recusar aparece na lista das recusadas da casca. O presente
// também espera na fila (df-4x4ht.18), mas a tela não o mostra feito: diz o que a pessoa pediu e que está a enviar.

/** aoApagar: um item foi apagado, talvez já fora desta tela (o apagar espera o aviso de Desfazer): o índice relê
 * as suas contagens. */
type Props = Readonly<{ aberta: boolean; eu: Eu; lista: Lista; aoVoltar: () => void; aoApagar: () => void }>
// Uma mudança nos desejos: `antes` a mostra no toque e a refaz na cópia, e ela vai para a fila. `direto` é como ela
// vai ao servidor no navegador que não guarda (src/guarda/leitura.ts::podeGuardar): se não vier, com `mandar`.
// `depois` é o que a tela faz quando ela está feita (src/dados.ts, `alterar`).
type Mudar = (mudanca: Mudanca, antes: (desejos: Desejo[]) => Desejo[], direto?: () => Promise<unknown>, depois?: () => void) => void
// Um pedido sobre o presente (api.ts::PedidoDoPresente): vai para a fila sem mudar o que a tela mostra do desejo.
type Marcar = (pedido: Mudanca) => void

const classeCampo = 'flex-1 min-w-0 h-11 px-4 rounded-[999px] font-sans text-[16px] text-texto placeholder:text-secundario'
const classeDesmarcar = `${classeDiscreto} bg-fundo text-texto`

const Xis = () => (
  <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" aria-hidden="true"><path d="M6 6l12 12M18 6L6 18" /></svg>
)
const Seta = ({ aberto }: Readonly<{ aberto: boolean }>) => (
  <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" aria-hidden="true"
    className={`shrink-0 text-secundario transition-transform ${aberto ? 'rotate-180' : ''}`}><path d="M6 9l6 6 6-6" /></svg>
)

// O texto vai como texto: o link usa o próprio texto no href, nunca HTML montado a partir dele, e mostra
// só o começo do endereço (api.ts::linkCurto). O servidor só diz link para http e https.
function TextoDaAnotacao({ anotacao }: Readonly<{ anotacao: Anotacao }>) {
  return anotacao.link
    ? <a href={anotacao.texto} target="_blank" rel="noopener noreferrer"
      className="block py-2.5 min-h-11 break-all text-acento underline">{linkCurto(anotacao.texto)}</a>
    : <span className="block py-2.5 break-words">{anotacao.texto}</span>
}

// A marca e o botão do presente seguem só o que o servidor manda: para o dono `presente` vem sempre
// null, e a tela nunca adivinha (sem mudança otimista: uma suposição poderia piscar a marca errada).
// Enquanto um pedido da pessoa espera na fila, o cartão diz qual foi e que está a enviar, no lugar dos botões.
// A prioridade, com ícone e rótulo em texto.
function MarcaDaPrioridade({ desejo }: Readonly<{ desejo: Desejo }>) {
  const prioridade = PRIORIDADES.find(p => p.valor === desejo.prioridade)
  if (!prioridade) return null
  return (
    <p className="m-0 px-4 pb-2 text-[14px] text-secundario">
      <span aria-hidden="true" className="text-texto">{prioridade.icone}</span> Prioridade {prioridade.rotulo.toLowerCase()}
    </p>
  )
}

function MarcaDoPresente({ desejo }: Readonly<{ desejo: Desejo }>) {
  if (!desejo.presente) return null
  return (
    <p className="m-0 px-4 pb-2 break-words text-[14px] font-semibold text-entrada">
      {desejo.presente.meu ? 'Você' : desejo.presente.de} {desejo.presente.dado ? 'deu' : 'vai dar'}
    </p>
  )
}

type ParteProps = Readonly<{
  rotulo: string; lista: string; campo: string; botao: string; itens: Anotacao[]; desejo: Desejo; cheio: boolean
  ocupado: boolean; mudar: Mudar; editando: boolean; link?: boolean
}>

// Uma parte do item aberto (df-haihx): a descrição ou os links. Só para ver, a parte vazia nem aparece; ao
// editar, cada anotação ganha o seu apagar e a parte o seu campo. No campo do link o endereço vai sem espaço e ganha "https://" quando vem sem (api.ts::comoLink); quem diz
// em que parte a anotação fica é o servidor (até ele responder, api.ts::eLink). A anotação nova leva o id feito aqui
// e aparece no toque; se foi direto ao servidor e ele recusou, o texto volta ao campo.
function Parte({ rotulo, lista, campo, botao, itens, desejo, cheio, ocupado, mudar, editando, link = false }: ParteProps) {
  const [nota, setNota] = useState('')
  const entrada = useRef<HTMLInputElement>(null)
  const texto = link ? comoLink(nota) : nota.trim()
  const enviar = (evento: FormEvent) => {
    evento.preventDefault()
    if (!texto) return
    entrada.current?.focus()
    setNota('')
    const anotacao: Anotacao = { id: novoId(), texto, link: eLink(texto) }
    const mudanca = anotar(desejo, anotacao)
    mudar(mudanca, comAnotacao(desejo.id, anotacao), () => mandar(mudanca).catch((e: unknown) => {
      setNota(atual => atual || texto)
      throw e
    }))
  }
  if (!editando && itens.length === 0) return null
  return (
    <div className="flex flex-col gap-1">
      <span className="text-[14px] text-secundario">{rotulo}</span>
      {itens.length > 0 && (
        <ul aria-label={`${lista} de ${desejo.titulo}`} className="m-0 p-0 list-none flex flex-col">
          {itens.map(a => (
            <li key={a.id} className="flex items-center gap-1 min-w-0">
              <div className="flex-1 min-w-0"><TextoDaAnotacao anotacao={a} /></div>
              {editando && <button type="button" aria-label={`Apagar a anotação ${a.texto}`} disabled={ocupado}
                onClick={() => mudar(desanotar(desejo, a), semAnotacao(desejo.id, a.id))}
                className="w-11 h-11 shrink-0 rounded-[999px] flex items-center justify-center text-secundario disabled:opacity-40">
                <Xis />
              </button>}
            </li>
          ))}
        </ul>
      )}
      {editando && <form className="flex gap-2" onSubmit={enviar}>
        <input ref={entrada} type="text" inputMode={link ? 'url' : undefined} autoCapitalize={link ? 'none' : undefined}
          aria-label={campo} value={nota} maxLength={LIMITE_ANOTACAO}
          placeholder={cheio ? `No máximo ${LIMITE_ANOTACOES} anotações` : rotulo} disabled={cheio}
          enterKeyHint="done" autoComplete="off" onChange={e => setNota(e.target.value)} className={`${classeCampo} bg-fundo`} />
        <button type="submit" className={classeBotao} disabled={cheio || !texto}>{botao}</button>
      </form>}
    </div>
  )
}

type CartaoProps = Readonly<{
  desejo: Desejo; lista: Lista; eu: string; aberto: boolean; alternar: () => void; fechar: () => void
  opcoes: readonly { id: string; rotulo: string }[]; ocupado: boolean; mudar: Mudar; marcar: Marcar; moverPara: (lista_id: string) => void
  apagar: () => void
  /** O pedido sobre o presente que espera na fila (api.ts::presenteNaFila), ou null. */
  naFila: string | null
}>

// Os botões de cada passo da marca: o que leva adiante, cheio; o que volta, discreto.
const BOTOES_DO_PRESENTE = {
  livre: [{ pedido: VOU_DAR, classe: classeBotao }],
  'vou-dar': [{ pedido: DEI, classe: classeBotao }, { pedido: NAO_VOU_MAIS_DAR, classe: classeDesmarcar }],
  dei: [{ pedido: AINDA_NAO_DEI, classe: classeDesmarcar }],
} as const

function Cartao({ desejo, lista, eu, aberto, alternar, fechar, opcoes, ocupado, mudar, marcar, moverPara, apagar, naFila }: CartaoProps) {
  // Aberto, o item só mostra; o Editar traz os campos, e fechar o item ou o voltar do celular os recolhe.
  const [editando, setEditando] = useState(false)
  useVoltar(editando, () => setEditando(false))
  useEffect(() => { if (!aberto) setEditando(false) }, [aberto])
  const [titulo, setTitulo] = useState(desejo.titulo)
  // O campo do título segue o título do servidor enquanto a pessoa não mexeu nele (a outra pode
  // tê-lo mudado); o que ela digitou e ainda não salvou fica, também quando salvar falha.
  const tituloVisto = useRef(desejo.titulo)
  useEffect(() => {
    setTitulo(atual => (atual.trim() === tituloVisto.current ? desejo.titulo : atual))
    tituloVisto.current = desejo.titulo
  }, [desejo.titulo])
  useEffect(() => { if (editando) setTitulo(tituloVisto.current) }, [editando])

  const novoTitulo = titulo.trim()
  const salvarTitulo = (evento: FormEvent) => {
    evento.preventDefault()
    if (!novoTitulo || novoTitulo === desejo.titulo) return
    // O título novo aparece no toque. Se foi direto ao servidor e ele recusou, o cartão volta ao título de antes e
    // o campo guarda o texto: ele deixa de seguir o título novo, que não ficou.
    const deAntes = desejo.titulo
    const mudanca = editar(desejo, { titulo: novoTitulo })
    mudar(mudanca, mudado(desejo.id, { titulo: novoTitulo }), () => mandar(mudanca).catch((e: unknown) => {
      tituloVisto.current = deAntes
      throw e
    }))
  }
  // Movido, o item sai desta lista já no toque.
  const mover = (lista_id: string) => {
    fechar()
    moverPara(lista_id)
  }
  // A hora da marca é tirada no toque, uma vez: a mudança é refeita na cópia e tem de dar o mesmo lá.
  const realizar = () => {
    fechar()
    const realizado = !desejo.realizado
    mudar(editar(desejo, { realizado }), mudado(desejo.id, { realizado, realizado_em: realizado ? new Date().toISOString() : null }))
  }
  // Sobe ou desce na lista já no toque (api.ts::ordenar).
  const priorizar = (valor: string) => {
    const prioridade = valor === '' ? null : Number(valor) as Prioridade
    mudar(editar(desejo, { prioridade }), mudado(desejo.id, { prioridade }))
  }
  const cheio = desejo.anotacoes.length >= LIMITE_ANOTACOES
  const passo = passoDoPresente(desejo, lista, eu)

  return (
    <li className="border-b border-linha last:border-b-0">
      <button type="button" aria-expanded={aberto} onClick={alternar}
        className="w-full min-h-14 px-4 py-2 flex items-center gap-3">
        <span className={`flex-1 min-w-0 break-words font-semibold ${desejo.realizado ? 'line-through text-secundario' : ''}`}>
          {desejo.titulo}
        </span>
        <Seta aberto={aberto} />
      </button>
      <MarcaDaPrioridade desejo={desejo} />
      <MarcaDoPresente desejo={desejo} />
      {naFila && <p className="m-0 px-4 pb-2 break-words text-[14px] text-secundario">{naFila}: a enviar</p>}
      {aberto && (
        <div className="px-4 pb-4 pt-1 flex flex-col gap-3">
          <Parte rotulo="Descrição" lista="Descrição" campo="Nova descrição" botao="Anotar" itens={desejo.anotacoes.filter(a => !a.link)}
            desejo={desejo} cheio={cheio} ocupado={ocupado} mudar={mudar} editando={editando} />
          <Parte rotulo="Link" lista="Links" campo="Novo link" botao="Incluir" itens={desejo.anotacoes.filter(a => a.link)}
            desejo={desejo} cheio={cheio} ocupado={ocupado} mudar={mudar} editando={editando} link />
          {editando && <form className="flex gap-2" onSubmit={salvarTitulo}>
            <input type="text" aria-label="Título" value={titulo} maxLength={LIMITE_TITULO} enterKeyHint="done"
              autoComplete="off" onChange={e => setTitulo(e.target.value)} className={`${classeCampo} bg-fundo`} />
            <button type="submit" className={classeBotao} disabled={ocupado || !novoTitulo || novoTitulo === desejo.titulo}>
              Salvar
            </button>
          </form>}
          {editando && <label className="flex items-center gap-3">
            <span className="shrink-0 text-secundario">Mover para</span>
            <select value={desejo.lista_id} disabled={ocupado} onChange={e => mover(e.target.value)}
              className="flex-1 min-w-0 h-11 px-4 rounded-[999px] bg-fundo text-texto disabled:opacity-40">
              {opcoes.map(o => <option key={o.id} value={o.id}>{o.rotulo}</option>)}
            </select>
          </label>}
          {editando && (
            <label className="flex items-center gap-3">
              <span className="shrink-0 text-secundario">Prioridade</span>
              <select value={desejo.prioridade ?? ''} disabled={ocupado} onChange={e => priorizar(e.target.value)}
                className="flex-1 min-w-0 h-11 px-4 rounded-[999px] bg-fundo text-texto disabled:opacity-40">
                <option value="">Sem prioridade</option>
                {PRIORIDADES.map(p => <option key={p.valor} value={p.valor}>{p.icone} {p.rotulo}</option>)}
              </select>
            </label>
          )}
          {passo && !naFila && (
            <div className="flex flex-wrap items-center gap-2">
              {BOTOES_DO_PRESENTE[passo].map(b => (
                <button key={b.pedido.rotulo} type="button" disabled={ocupado} onClick={() => marcar(b.pedido.feita(desejo))}
                  className={b.classe}>
                  {b.pedido.rotulo}
                </button>
              ))}
            </div>
          )}
          <div className="flex flex-wrap items-center gap-2">
            <button type="button" disabled={ocupado} onClick={realizar} className={classeBotao}>
              {desejo.realizado ? 'Desmarcar realizado' : 'Realizado'}
            </button>
            {editando && (
              <button type="button" disabled={ocupado} onClick={() => { fechar(); apagar() }}
                className={`${classeDiscreto} text-alerta`}>
                Apagar item
              </button>
            )}
            <button type="button" aria-expanded={editando} onClick={() => setEditando(e => !e)}
              className={`${classeDiscreto} bg-fundo text-texto`}>
              {editando ? 'Pronto' : 'Editar'}
            </button>
          </div>
        </div>
      )}
    </li>
  )
}

export function Desejos({ aberta, eu, lista: doIndice, aoVoltar, aoApagar }: Props) {
  const copia = useMemo(() => ({ pessoa: eu.id, partes: PARTES }), [eu.id])
  const { carga, ocupado, falha, alterar, tentar } = useDados<Dados>(aberta, lerTudo, 'a lista', undefined, copia)
  const [aberto, setAberto] = useState<string | null>(null)
  useVoltar(aberto !== null, () => setAberto(null))
  const [editando, setEditando] = useState(false)
  useVoltar(editando, () => setEditando(false))
  const [texto, setTexto] = useState('')
  const campo = useRef<HTMLInputElement>(null)
  // As mudanças dos cartões mexem só nos desejos.
  const mudar = useCallback<Mudar>((mudanca, antes, direto, depois) =>
    alterar(direto ?? (() => mandar(mudanca)), v => ({ ...v, desejos: antes(v.desejos) }), mudanca, depois), [alterar])

  // O presente vai para a fila como as outras mudanças, atrás do desejo criado agora há pouco, e sai na sessão de
  // quem o pediu. A tela não muda o desejo (`antes` devolve o que recebeu): mostra o pedido que espera
  // (`pendentes`) e, quando a fila esvazia, relê a marca que o servidor decidiu.
  const marcar = useCallback<Marcar>(pedido => mudar(pedido, desejos => desejos), [mudar])
  const pendentes = usePendentes(eu.id)

  const dados = carga.fase === 'ok' ? carga.valor : null
  // A lista como o servidor a manda agora (a outra pessoa pode tê-la renomeado); até lá, a que o índice deu (doIndice).
  const lista = dados?.listas.find(l => l.id === doIndice.id) ?? doIndice
  // A edição no alto mexe só nas listas. Salva, ela fecha; apagada a lista, a tela volta ao índice, que lê da cópia
  // já sem ela (src/listas.tsx::mudarListas). Como o campo do item novo, o lápis espera a lista chegar: sem ela na
  // tela a mudança iria direto ao servidor, sem fila nem prazo.
  const fecharEdicao = () => setEditando(false)
  const editarALista = (l: Lista, mudancas: Partial<Aparencia> & Marcas, depois?: () => void) =>
    mudarListas(alterar, editarLista(l, mudancas), comLista(l.id, mudancas), depois)
  const acoesDaLista: AcoesDaLista<Lista> = {
    salvar: (l, mudancas) => editarALista(l, mudancas, fecharEdicao),
    marcar: (l, marcas) => editarALista(l, marcas),
    apagar: l => mudarListas(alterar, apagarLista(l), semLista(l.id), aoVoltar),
  }
  const pessoas = dados?.pessoas ?? []
  const dono = donoDaLista(lista, pessoas)
  const opcoes = destinos(dados?.listas ?? [lista], lista).map(l => {
    const de = donoDaLista(l, pessoas)
    return { id: l.id, rotulo: de ? `${l.nome} · ${de}` : l.nome }
  })
  // Apagar some na hora e só é feito quando o aviso termina sem Desfazer (df-d0b9v): o servidor apaga de vez, com
  // as anotações e a marca de presente da outra pessoa, e o Desfazer devolve tudo. Feito (guardado na fila e na
  // cópia, ou aceito pelo servidor) ou recusado, o item deixa de estar escondido à parte e o índice relê.
  const { aviso, oferecer } = useDesfazer()
  const [apagados, setApagados] = useState<ReadonlySet<string>>(new Set())
  const voltar = (id: string) => setApagados(s => new Set([...s].filter(x => x !== id)))
  const apagarDesejo = (d: Desejo) => {
    setApagados(s => new Set(s).add(d.id))
    const acabou = () => {
      voltar(d.id)
      aoApagar()
    }
    oferecer(`“${d.titulo}” foi apagado`, () => voltar(d.id), () => {
      const mudanca = apagar(d)
      mudar(mudanca, semDesejo(d.id), () => mandar(mudanca).catch((e: unknown) => {
        acabou()
        throw e
      }), acabou)
    })
  }
  // Movido para a lista de outro dono, o item não leva a marca de presente que mostrava.
  const moverDesejo = (d: Desejo, lista_id: string) => {
    const destino = dados?.listas.find(l => l.id === lista_id)
    if (destino) mudar(editar(d, { lista_id }), mudado(d.id, movido(lista, destino)))
  }
  const daLista = dados?.desejos.filter(d => d.lista_id === lista.id) ?? []
  const visiveis = daLista.filter(d => !apagados.has(d.id))
  const abertos = visiveis.filter(d => !d.realizado)
  const realizados = visiveis.filter(d => d.realizado)

  // O item novo leva o id feito aqui e aparece no toque; se foi direto ao servidor e ele recusou, o texto volta ao
  // campo. Como em Compras, o campo espera a lista chegar: sem ela na tela a mudança não teria como ir para a fila
  // e iria direto ao servidor, sem prazo.
  const enviar = (evento: FormEvent) => {
    evento.preventDefault()
    const novo = texto.trim()
    if (!dados || !novo) return
    campo.current?.focus()
    setTexto('')
    const desejo: Desejo = {
      id: novoId(), titulo: novo, lista_id: lista.id, adicionado_por: eu.nome, realizado: false, realizado_em: null,
      criado_em: new Date().toISOString(), anotacoes: [], presente: null, prioridade: null,
    }
    const mudanca = adicionar(desejo)
    mudar(mudanca, comDesejo(desejo), () => mandar(mudanca).catch((e: unknown) => {
      setTexto(atual => atual || novo)
      throw e
    }))
  }

  // O cartão aberto vale para o item onde ele estava: realizado pela outra pessoa, ele vai para o
  // arquivo fechado, não aberto lá dentro.
  const chave = (d: Desejo) => `${d.id}:${d.realizado}`
  const cartao = (d: Desejo) => (
    <Cartao key={d.id} desejo={d} lista={lista} eu={eu.id} aberto={aberto === chave(d)} opcoes={opcoes}
      ocupado={ocupado} mudar={mudar} marcar={marcar} moverPara={lista_id => moverDesejo(d, lista_id)} apagar={() => apagarDesejo(d)}
      naFila={presenteNaFila(d, pendentes)}
      alternar={() => setAberto(a => (a === chave(d) ? null : chave(d)))} fechar={() => setAberto(null)} />
  )

  return (
    <div className="min-h-dvh bg-fundo font-sans text-[16px] text-texto">
      <header className="sticky top-0 z-10 bg-fundo pt-[max(12px,env(safe-area-inset-top))] pb-3 px-4">
        <div className="max-w-[480px] mx-auto flex flex-col gap-2">
          <div className="flex items-center gap-2">
            <Voltar aoVoltar={aoVoltar} />
            <IconeQueEdita lista={lista} editando={editando} alternar={() => setEditando(e => !e)} desligado={!dados} />
            <div className="flex-1 min-w-0">
              <h1 className="m-0 font-titulo text-[26px] leading-tight font-bold text-acento break-words">{lista.nome}</h1>
              {dono && <p className="m-0 text-[14px] text-secundario truncate">{dono}</p>}
            </div>
            <Canto />
          </div>
        </div>
      </header>

      <PertoDoPolegar>
        <form className="flex gap-2" onSubmit={enviar}>
          <input ref={campo} type="text" aria-label="Novo item" placeholder="Novo item" value={texto}
            maxLength={LIMITE_TITULO} enterKeyHint="done" autoComplete="off" disabled={!dados} onChange={e => setTexto(e.target.value)}
            className={`${classeCampo} bg-cartao disabled:opacity-40`} />
          <button type="submit" className={classeBotao} disabled={!texto.trim()}>Adicionar</button>
        </form>
      </PertoDoPolegar>

      <main className={`max-w-[480px] mx-auto px-4 ${classeFolgaDoPolegar} flex flex-col gap-3`}>
        {falha && <p role="alert" className="m-0 rounded-[20px] bg-alerta-fundo px-4 py-3 text-alerta break-words">{falha}</p>}
        {editando && (
          <EdicaoNaTela lista={lista} vazia={dados !== null && daLista.length === 0} ocupado={ocupado} icones={ICONES}
            acoes={acoesDaLista} fechar={fecharEdicao} />
        )}

        <section className="flex flex-col gap-3" aria-label="Itens da lista">
          {carga.fase === 'carregando' && <Esqueleto />}
          {carga.fase === 'erro' && (
            <div className="rounded-[20px] bg-cartao px-4 py-6 flex flex-col gap-3 items-start">
              <p className="m-0 break-words">Não foi possível carregar a lista: {carga.mensagem}</p>
              <button type="button" className={classeBotao} onClick={tentar}>
                Tentar de novo
              </button>
            </div>
          )}
          {dados && abertos.length === 0 && (
            <p className="m-0 rounded-[20px] bg-cartao px-4 py-6 text-secundario">
              {realizados.length === 0 ? 'Nenhum item aqui ainda.' : 'Nenhum item em aberto.'}
            </p>
          )}
          {abertos.length > 0 && (
            <ul aria-label="Abertos" className="m-0 p-0 list-none rounded-[20px] bg-cartao overflow-hidden">
              {abertos.map(cartao)}
            </ul>
          )}
          {/* Os realizados ficam em arquivo, recolhidos no fim da lista: dá para desmarcar ou apagar. */}
          {realizados.length > 0 && (
            <details className="flex flex-col gap-3">
              <summary className="cursor-pointer py-3 font-semibold text-secundario">Realizados ({realizados.length})</summary>
              <ul aria-label="Realizados" className="m-0 p-0 list-none rounded-[20px] bg-cartao overflow-hidden">
                {realizados.map(cartao)}
              </ul>
            </details>
          )}
        </section>
      </main>
      {aviso}
    </div>
  )
}
