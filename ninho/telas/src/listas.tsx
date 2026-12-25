import { useEffect, useId, useRef, useState, type FormEvent, type ReactNode } from 'react'
import type { Carga } from './dados'
import { Esqueleto } from './Esqueleto'
import { BotaoVoltar, Canto, CLASSE_TITULO } from './Canto'
import { useVoltar } from './voltar'
import { useSegurar } from './segurar'

// O que o índice de listas de Desejos (src/desejos/Listas.tsx) e o de Compras (src/lista/Indice.tsx)
// têm igual (df-jck71.2): a página do índice, a linha de uma lista (segurar o dedo nela abre a edição;
// df-2cxyr, df-shar0), o formulário da lista nova, a edição (nome, ícone e cor, fixar, arquivar, apagar a
// vazia), o ícone da lista e o ícone com lápis que a edita na tela dela, as cores.
// Cada módulo dá as suas seções, os seus ícones e as chamadas ao seu servidor.

/** O que toda lista tem, como o servidor de cada módulo a manda. */
export type ListaBase = { id: string; nome: string; icone: string; cor: string; fixada: boolean; arquivada: boolean }
export type Aparencia = Pick<ListaBase, 'nome' | 'icone' | 'cor'>
export type Marcas = Partial<Pick<ListaBase, 'fixada' | 'arquivada'>>

/** O tamanho máximo do nome de uma lista (LIMITE_NOME dos dois servidores). */
export const LIMITE_NOME = 60

/** As cores para escolher numa lista ou numa etiqueta do calendário: as de ninho/identidade/README.md. `cor` é clara, de fundo,
 * com o texto escuro por cima; `escura` é o tom dela para uma marca fina sobre o creme ou o cartão. */
export const CORES = [
  { cor: '#99b2d9', escura: '#5b7bb3', nome: 'Azul' }, { cor: '#addcaa', escura: '#589255', nome: 'Verde' },
  { cor: '#f2c6c2', escura: '#ba726a', nome: 'Rosa' }, { cor: '#f3dc9b', escura: '#a28124', nome: 'Amarelo' },
  { cor: '#cfc3e8', escura: '#8d78c4', nome: 'Lilás' }, { cor: '#bfe0e3', escura: '#4e9096', nome: 'Água' },
] as const

type CoresProps = Readonly<{ atual: string; escolher: (cor: string) => void }>

/** As seis cores, um botão cada, com o nome para quem não a vê. */
export const EscolhaDeCor = ({ atual, escolher }: CoresProps) => (
  <fieldset aria-label="Cor" className="m-0 p-0 border-0 min-w-0 flex flex-wrap gap-1">
    {CORES.map(({ cor, nome }) => (
      <button key={cor} type="button" aria-label={nome} aria-pressed={atual === cor} onClick={() => escolher(cor)}
        style={{ backgroundColor: cor }}
        className={`w-11 h-11 rounded-[999px] border-[3px] ${atual === cor ? 'border-texto' : 'border-transparent'}`} />
    ))}
  </fieldset>
)

export const classeBotao = 'h-11 px-5 rounded-[999px] bg-marca text-texto font-semibold shrink-0 disabled:opacity-40'
export const classeDiscreto = 'h-11 px-4 rounded-[999px] font-medium shrink-0 disabled:opacity-40'
const classeCampo = 'w-full min-w-0 h-11 px-4 rounded-[999px] bg-fundo font-sans text-[16px] text-texto placeholder:text-secundario'

const Lapis = () => (
  <svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d="M4 20h4L19 9l-4-4L4 16v4zM13 7l4 4" /></svg>
)
/** Quanto do fundo da janela o teclado (ou outra coisa do navegador) cobre: a altura da janela menos
 * o que a parte visível mostra (`visualViewport`); 0 sem nada cobrindo. */
export const folgaDoTeclado = (alturaDaJanela: number, visivel: { height: number; offsetTop: number }) =>
  Math.max(0, Math.round(alturaDaJanela - visivel.height - visivel.offsetTop))

export function useFolgaDoTeclado() {
  const [folga, setFolga] = useState(0)
  useEffect(() => {
    const visivel = window.visualViewport
    if (!visivel) return
    const medir = () => setFolga(folgaDoTeclado(window.innerHeight, visivel))
    medir()
    visivel.addEventListener('resize', medir)
    visivel.addEventListener('scroll', medir)
    return () => {
      visivel.removeEventListener('resize', medir)
      visivel.removeEventListener('scroll', medir)
    }
  }, [])
  return folga
}

/** Quanto a página de uma lista deixa livre embaixo para o que fica preso perto do polegar: a altura
 * dele (que `PertoDoPolegar` publica na tela) e uma folga. */
export const classeFolgaDoPolegar = 'pb-[calc(var(--altura-do-polegar,60px)+28px)]'

/** O que fica perto do polegar (df-8p78f): preso logo acima da barra dos módulos e, com o teclado aberto,
 * logo acima dele, para continuar à vista enquanto se digita. Quem o usa deixa `classeFolgaDoPolegar`
 * no fim da página, para o último item não ficar por baixo. A altura dele muda (as sugestões da Lista vêm e
 * vão): ele a publica em `--altura-do-polegar` no elemento que o contém, a tela, de onde a folga da página
 * e o aviso de Desfazer (src/desfazer.tsx) a leem. */
export function PertoDoPolegar({ children, oculto = false }: Readonly<{ children: ReactNode; oculto?: boolean }>) {
  const folga = useFolgaDoTeclado()
  const barra = useRef<HTMLDivElement>(null)
  useEffect(() => {
    const caixa = barra.current
    const tela = caixa?.parentElement
    if (!caixa || !tela) return
    const medir = () => tela.style.setProperty('--altura-do-polegar', `${caixa.offsetHeight}px`)
    medir()
    if (typeof ResizeObserver === 'undefined') return () => tela.style.removeProperty('--altura-do-polegar')
    const olho = new ResizeObserver(medir)
    olho.observe(caixa)
    return () => { olho.disconnect(); tela.style.removeProperty('--altura-do-polegar') }
  }, [])
  return (
    <div ref={barra} hidden={oculto} style={{ bottom: `max(calc(56px + env(safe-area-inset-bottom)), ${folga}px)` }}
      className="fixed inset-x-0 z-10 bg-fundo border-t border-linha px-4 py-2">
      <div className="max-w-[480px] mx-auto">{children}</div>
    </div>
  )
}

/** O botão que volta da tela de uma lista para o índice. */
export const Voltar = ({ aoVoltar }: Readonly<{ aoVoltar: () => void }>) => <BotaoVoltar rotulo="Voltar para as listas" aoVoltar={aoVoltar} />

/** O ícone da lista num quadrado arredondado da cor dela (a do índice e a do alto da lista). */
export const IconeDaLista = ({ lista }: Readonly<{ lista: Pick<ListaBase, 'icone' | 'cor'> }>) => (
  <span aria-hidden="true" style={{ backgroundColor: lista.cor }}
    className="w-9 h-9 shrink-0 rounded-[12px] flex items-center justify-center text-[20px]">{lista.icone}</span>
)

const CAMPOS = ['nome', 'icone', 'cor'] as const
const aparenciaDe = (lista: Aparencia): Aparencia => ({ nome: lista.nome, icone: lista.icone, cor: lista.cor })

type IconeQueEditaProps = Readonly<{ lista: ListaBase; editando: boolean; alternar: () => void }>

/** No alto da tela de uma lista, o ícone dela é o botão que abre a edição, com um lápis pequeno no
 * canto: um botão a mais ao lado tiraria largura do título (df-2cxyr). */
export const IconeQueEdita = ({ lista, editando, alternar }: IconeQueEditaProps) => (
  <button type="button" aria-label={`Editar ${lista.nome}`} aria-expanded={editando} onClick={alternar}
    className="relative w-11 h-11 shrink-0 flex items-center justify-center">
    <IconeDaLista lista={lista} />
    <span aria-hidden="true" className="absolute right-0 bottom-0 w-5 h-5 rounded-[999px] bg-cartao border border-linha flex items-center justify-center text-texto">
      <Lapis />
    </span>
  </button>
)

type CamposProps = Readonly<{ valor: Aparencia; mudar: (v: Aparencia) => void; icones: readonly string[] }>

/** Nome, ícone e cor: o que a lista nova pede e a edição muda. Ícone e cor são botões que ficam
 * marcados, com o nome da cor para quem não a vê. */
function CamposDaAparencia({ valor, mudar, icones }: CamposProps) {
  return (
    <>
      <input type="text" aria-label="Nome da lista" placeholder="Nome da lista" value={valor.nome} maxLength={LIMITE_NOME}
        enterKeyHint="done" autoComplete="off" onChange={e => mudar({ ...valor, nome: e.target.value })} className={classeCampo} />
      <fieldset aria-label="Ícone" className="m-0 p-0 border-0 min-w-0 flex flex-wrap gap-1">
        {icones.map(icone => (
          <button key={icone} type="button" aria-pressed={valor.icone === icone} onClick={() => mudar({ ...valor, icone })}
            className={`w-11 h-11 rounded-[12px] text-[20px] ${valor.icone === icone ? 'bg-marca' : 'bg-fundo'}`}>
            {icone}
          </button>
        ))}
      </fieldset>
      <EscolhaDeCor atual={valor.cor} escolher={cor => mudar({ ...valor, cor })} />
    </>
  )
}

type NovaProps = Readonly<{
  icones: readonly string[]; ocupado: boolean; criar: (aparencia: Aparencia) => void; fechar: () => void; children?: ReactNode
}>

/** A lista nova: nome, ícone e cor, e o que o módulo pede a mais (children). `criar` recebe o nome sem
 * os espaços das pontas e fecha o formulário só quando o servidor criou. */
export function FormularioNovaLista({ icones, ocupado, criar, fechar, children }: NovaProps) {
  const [aparencia, setAparencia] = useState<Aparencia>({ nome: '', icone: icones[0], cor: CORES[0].cor })
  const nome = aparencia.nome.trim()
  const enviar = (evento: FormEvent) => {
    evento.preventDefault()
    if (nome) criar({ ...aparencia, nome })
  }
  return (
    <form aria-label="Nova lista" onSubmit={enviar} className="rounded-[20px] bg-cartao px-4 py-4 flex flex-col gap-3">
      <CamposDaAparencia valor={aparencia} mudar={setAparencia} icones={icones} />
      {children}
      <div className="flex flex-wrap justify-end gap-2">
        <button type="button" onClick={fechar} className={`${classeDiscreto} text-secundario`}>Cancelar</button>
        <button type="submit" disabled={ocupado || !nome} className={classeBotao}>Criar lista</button>
      </div>
    </form>
  )
}

type EdicaoProps = Readonly<{
  lista: ListaBase; vazia: boolean; ocupado: boolean; icones: readonly string[]
  salvar: (mudancas: Partial<Aparencia>) => void; marcar: (marcas: Marcas) => void; apagar: () => void; fechar: () => void
}>

/** A edição de uma lista: nome, ícone e cor (salvar manda só o que mudou), fixar e arquivar (já no
 * toque), apagar, que só aparece na lista vazia, e fechar sem salvar. A do índice e a da tela de uma
 * lista (`EdicaoNaTela`). */
function EdicaoDaLista({ lista, vazia, ocupado, icones, salvar, marcar, apagar, fechar }: EdicaoProps) {
  const [aparencia, setAparencia] = useState(() => aparenciaDe(lista))
  // Cada campo segue o servidor enquanto a pessoa não mexeu nele (a outra pode ter renomeado a lista):
  // salvar manda só o que ela mudou, nunca desfaz a mudança da outra.
  const vista = useRef(aparenciaDe(lista))
  useEffect(() => {
    const agora = aparenciaDe(lista)
    setAparencia(atual => Object.fromEntries(CAMPOS.map(campo =>
      [campo, atual[campo].trim() === vista.current[campo] ? agora[campo] : atual[campo]])) as Aparencia)
    vista.current = agora
  }, [lista])
  const nome = aparencia.nome.trim()
  const nova = { ...aparencia, nome }
  const mudancas = CAMPOS.filter(campo => nova[campo] !== lista[campo])
    .reduce<Partial<Aparencia>>((m, campo) => ({ ...m, [campo]: nova[campo] }), {})
  const enviar = (evento: FormEvent) => {
    evento.preventDefault()
    if (nome && Object.keys(mudancas).length > 0) salvar(mudancas)
  }

  return (
    <form aria-label={`Editar ${lista.nome}`} onSubmit={enviar} className="px-4 pb-4 pt-1 flex flex-col gap-3">
      <CamposDaAparencia valor={aparencia} mudar={setAparencia} icones={icones} />
      <div className="flex flex-wrap items-center gap-2">
        <button type="submit" disabled={ocupado || !nome || Object.keys(mudancas).length === 0} className={classeBotao}>Salvar</button>
        <button type="button" disabled={ocupado} onClick={() => marcar({ fixada: !lista.fixada })} className={`${classeDiscreto} bg-fundo text-texto`}>
          {lista.fixada ? 'Desafixar' : 'Fixar no alto'}
        </button>
        <button type="button" disabled={ocupado} onClick={() => marcar({ arquivada: !lista.arquivada })} className={`${classeDiscreto} bg-fundo text-texto`}>
          {lista.arquivada ? 'Desarquivar' : 'Arquivar'}
        </button>
        {/* Só a lista vazia se apaga (o servidor recusa as outras): nada se perde, sem pedir confirmação. */}
        {vazia && (
          <button type="button" disabled={ocupado} className={`${classeDiscreto} text-alerta`} onClick={apagar}>
            Apagar lista
          </button>
        )}
        <button type="button" onClick={fechar} className={`${classeDiscreto} ml-auto text-secundario`}>Fechar</button>
      </div>
    </form>
  )
}

type EdicaoNaTelaProps<L extends ListaBase, D extends { listas: L[] }> = Readonly<{
  lista: L; vazia: boolean; ocupado: boolean; icones: readonly string[]
  /** O `alterar` de `useDados` da tela: a mudança vai ao servidor e a tela relê. */
  alterar: (acao: () => Promise<unknown>, antes?: (valor: D) => D) => void
  editar: (id: string, mudancas: Partial<Aparencia> & Marcas) => Promise<unknown>
  apagar: (id: string) => Promise<unknown>
  fechar: () => void
  /** A lista foi apagada: a tela volta ao índice. */
  aoApagar: () => void
}>

/** A edição no alto da tela de uma lista, aberta pelo `IconeQueEdita` (df-2cxyr, df-shar0): salvar,
 * fixar ou arquivar fecham a edição; apagar a lista vazia volta ao índice. */
export function EdicaoNaTela<L extends ListaBase, D extends { listas: L[] }>(props: EdicaoNaTelaProps<L, D>) {
  const { lista, vazia, ocupado, icones, alterar, editar, apagar, fechar, aoApagar } = props
  return (
    <div className="rounded-[20px] bg-cartao pt-3">
      <EdicaoDaLista lista={lista} vazia={vazia} ocupado={ocupado} icones={icones}
        salvar={mudancas => alterar(() => editar(lista.id, mudancas).then(fechar))}
        marcar={marcas => { fechar(); alterar(() => editar(lista.id, marcas), comMarcas<L, D>(lista.id, marcas)) }}
        apagar={() => alterar(() => apagar(lista.id).then(aoApagar))} fechar={fechar} />
    </div>
  )
}

/** O que o índice faz com uma lista: as chamadas ao servidor do módulo, cada uma com a mudança
 * otimista que o índice já mostra. */
export type AcoesDaLista<L extends ListaBase> = {
  salvar: (lista: L, mudancas: Partial<Aparencia>) => void
  marcar: (lista: L, marcas: Marcas) => void
  apagar: (lista: L) => void
}

/** A mudança otimista de fixar ou arquivar: a lista <id> já com as marcas novas. */
export const comMarcas = <L extends ListaBase, D extends { listas: L[] }>(id: string, marcas: Marcas) =>
  (v: D): D => ({ ...v, listas: v.listas.map(l => (l.id === id ? { ...l, ...marcas } : l)) })

/** Uma lista no índice: o que o módulo mostra dela (a contagem em aberto e o que mais quiser). */
type Linha = { abertos: number; todos: number; rotulo?: string; sub?: string; selo?: string }

type LinhaProps<L extends ListaBase> = Readonly<{
  lista: L; linha: Linha; editando: boolean; alternar: () => void; fechar: () => void; abrir: () => void
  ocupado: boolean; icones: readonly string[]; acoes: AcoesDaLista<L>
}>

function LinhaDaLista<L extends ListaBase>(props: LinhaProps<L>) {
  const { lista, linha, editando, alternar, fechar, abrir, ocupado, icones, acoes } = props
  const descricao = useId()
  // O dedo segurado na linha abre a edição, e o clique de quando ele sobe não abre a lista.
  const { toques, segurou } = useSegurar(() => { if (!editando) alternar() })
  // O nome do botão é o da lista (com o que o módulo põe nele, como o dono); o selo e quantos itens
  // tem em aberto vão na descrição.
  return (
    <li className="border-b border-linha last:border-b-0">
      {/* Sem seleção de texto nem o balão do iPhone: segurar abre a edição. */}
      <button type="button" onClick={() => { if (!segurou()) abrir() }} aria-label={linha.rotulo ?? lista.nome} aria-describedby={descricao}
        {...toques} className="w-full min-h-14 px-4 py-2 flex items-center gap-3 text-left select-none [-webkit-touch-callout:none]">
        <IconeDaLista lista={lista} />
        <span className="flex-1 min-w-0 flex flex-col">
          <span className="break-words font-semibold">{lista.nome}</span>
          {linha.sub && <span className="text-[14px] text-secundario truncate">{linha.sub}</span>}
        </span>
        <span id={descricao} className="shrink-0 flex items-center gap-2 text-secundario">
          {linha.selo && <span className="rounded-[8px] bg-faixa px-2 text-[13px]">{linha.selo}</span>}
          <span>{linha.abertos}<span className="sr-only"> em aberto</span></span>
        </span>
      </button>
      {editando && (
        <EdicaoDaLista lista={lista} vazia={linha.todos === 0} ocupado={ocupado} icones={icones}
          salvar={mudancas => acoes.salvar(lista, mudancas)}
          marcar={marcas => { fechar(); acoes.marcar(lista, marcas) }}
          apagar={() => { fechar(); acoes.apagar(lista) }} fechar={fechar} />
      )}
    </li>
  )
}

/** Uma seção do índice: as fixadas, um grupo, as soltas. `chave` volta a `linha`. */
type Secao<L> = { chave: string; rotulo: string; listas: L[] }

type IndiceProps<L extends ListaBase> = Readonly<{
  /** A tela está à vista: escondida (pela outra parte das Listas), a lista em edição não é um passo do voltar. */
  aberta: boolean
  titulo: string; oculto: boolean; carga: Carga<unknown>; falha: string | null; ocupado: boolean; tentar: () => void
  secoes: Secao<L>[]; arquivadas: L[]; linha: (lista: L, chave: string) => Linha; icones: readonly string[]
  acoes: AcoesDaLista<L>; abrir: (lista: L) => void
  criando: boolean; aoCriar: () => void; novaLista: ReactNode
  /** O que o módulo põe no alto, antes das seções, quando as listas chegaram (em Desejos, "Meus presentes"). */
  topo?: ReactNode
  /** A linha dos tipos de lista, abaixo do título (src/TelaDeListas.tsx). */
  partes?: ReactNode
}>

/** A página do índice: o título, as seções, "+ Nova lista" e as arquivadas recolhidas no fim (dá para
 * abrir, desarquivar ou apagar a vazia). Uma lista editada por vez; abrir uma lista fecha a edição.
 * Quem a monta guarda se a lista nova está aberta (`criando`) e dá o formulário dela (`novaLista`). */
export function IndiceDeListas<L extends ListaBase>(props: IndiceProps<L>) {
  const { aberta, titulo, oculto, carga, falha, ocupado, tentar, secoes, arquivadas, linha, icones, acoes, abrir, criando, aoCriar, novaLista, topo, partes } = props
  const [editando, setEditando] = useState<string | null>(null)
  useVoltar(aberta && editando !== null, () => setEditando(null))

  const linhas = (listas: readonly L[], chave: string, rotulo: string) => (
    <ul aria-label={rotulo} className="m-0 p-0 list-none rounded-[20px] bg-cartao overflow-hidden">
      {listas.map(l => (
        <LinhaDaLista key={l.id} lista={l} linha={linha(l, chave)} editando={editando === l.id}
          alternar={() => setEditando(e => (e === l.id ? null : l.id))} fechar={() => setEditando(null)}
          abrir={() => { setEditando(null); abrir(l) }} ocupado={ocupado} icones={icones} acoes={acoes} />
      ))}
    </ul>
  )

  // Aberta, a lista nova vem à vista: o botão que a abre fica embaixo, longe de onde ela aparece.
  const formulario = useRef<HTMLDivElement>(null)
  useEffect(() => { if (criando) formulario.current?.scrollIntoView({ block: 'nearest' }) }, [criando])

  return (
    <div hidden={oculto} className="min-h-dvh bg-fundo font-sans text-[16px] text-texto">
      <header className="sticky top-0 z-10 bg-fundo pt-[max(12px,env(safe-area-inset-top))] pb-3 px-4">
        <div className="max-w-[480px] mx-auto">
          <div className="flex items-center justify-between gap-3">
            <h1 className={CLASSE_TITULO}>{titulo}</h1>
            <Canto />
          </div>
          {partes}
        </div>
      </header>

      <main className={`max-w-[480px] mx-auto px-4 ${classeFolgaDoPolegar} flex flex-col gap-4`}>
        {falha && <p role="alert" className="m-0 rounded-[20px] bg-alerta-fundo px-4 py-3 text-alerta break-words">{falha}</p>}
        {carga.fase === 'carregando' && <Esqueleto />}
        {carga.fase === 'erro' && (
          <div className="rounded-[20px] bg-cartao px-4 py-6 flex flex-col gap-3 items-start">
            <p className="m-0 break-words">Não foi possível carregar as listas: {carga.mensagem}</p>
            <button type="button" className={classeBotao} onClick={tentar}>Tentar de novo</button>
          </div>
        )}
        {carga.fase === 'ok' && topo}
        {secoes.filter(s => s.listas.length > 0).map(s => (
          <section key={s.chave} aria-label={s.rotulo} className="flex flex-col gap-1">
            <h2 className="m-0 px-1 text-[14px] font-semibold text-secundario">{s.rotulo}</h2>
            {linhas(s.listas, s.chave, s.rotulo)}
          </section>
        ))}
        {carga.fase === 'ok' && criando && <div ref={formulario}>{novaLista}</div>}
        {arquivadas.length > 0 && (
          <details className="flex flex-col gap-3">
            <summary className="cursor-pointer py-3 font-semibold text-secundario">Arquivadas ({arquivadas.length})</summary>
            {linhas(arquivadas, 'arquivadas', 'Arquivadas')}
          </details>
        )}
      </main>
      <PertoDoPolegar oculto={oculto || carga.fase !== 'ok' || criando}>
        <button type="button" onClick={() => { aoCriar(); setEditando(null) }} className={`${classeBotao} w-full`}>
          + Nova lista
        </button>
      </PertoDoPolegar>
    </div>
  )
}
