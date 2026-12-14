import { useCallback, useEffect, useRef, useState, type ComponentType, type RefObject } from 'react'
import { Painel } from './admin/Painel'
import { Agenda } from './agenda/Agenda'
import { Listas } from './desejos/Listas'
import { Entrar } from './Entrar'
import { Esqueleto } from './Esqueleto'
import { lerEuOuNinguem, permitidos, sair, telaAberta, type Eu } from './eu'
import { Financas } from './financas/Financas'
import { Indice as Compras } from './lista/Indice'
import { aoFicarSemSessao, sessaoMudou } from './pedido'
import { ModuloDaTela, mudarEndereco, useCasca } from './voltar'

// A casca do ninho (df-8x0m.23.20.2): a barra embaixo troca entre os módulos, cada um com a sua tela
// em src/<modulo>/. Um módulo novo entra acrescentando um item em MODULOS; o primeiro é a tela inicial.
// Cada tela recebe `aberta`: montada o tempo todo, ela sabe quando aparece (a Lista relê ao abrir);
// e `eu`, quem entrou (as Listas oferecem o presente-surpresa a quem não é o dono).
// A casca pergunta quem entrou antes de montar qualquer tela: só os módulos da pessoa aparecem na
// barra e só as telas deles são montadas (df-8x0m.23.6.3). Sem sessão (ninguém entrou, ela venceu ou
// foi encerrada, o que qualquer pedido descobre por um 401), a casca tira as telas e mostra o
// formulário de login; o "Sair" da barra encerra a sessão deste aparelho (df-8x0m.23.31.5).
// O painel do admin (`soAdmin`) entra na barra pela marca de admin, não por um módulo da pessoa
// (df-8x0m.23.6.8.9).

type Modulo = { id: string; rotulo: string; Tela: ComponentType<{ aberta: boolean; eu: Eu }>; soAdmin?: boolean }
type Carga = { fase: 'carregando' } | { fase: 'fora' } | { fase: 'erro'; mensagem: string } | { fase: 'ok'; eu: Eu }

const MODULOS: Modulo[] = [
  { id: 'financas', rotulo: 'Finanças', Tela: Financas },
  { id: 'lista', rotulo: 'Compras', Tela: Compras },
  { id: 'desejos', rotulo: 'Listas', Tela: Listas },
  { id: 'agenda', rotulo: 'Agenda', Tela: Agenda },
  { id: 'admin', rotulo: 'Painel', Tela: Painel, soAdmin: true },
]

const telaPedida = () => new URLSearchParams(location.search).get('tela')
/** Quanto (ms) o "Sair?" espera pelo segundo toque antes de voltar a "Sair". */
const PRAZO_SAIR = 4000

function Aviso({ texto, botao }: Readonly<{ texto: string; botao?: { rotulo: string; aoTocar: () => void } }>) {
  return (
    <main className="min-h-dvh bg-fundo font-sans text-[16px] text-texto px-4 pt-[max(24px,env(safe-area-inset-top))]">
      <div className="max-w-[480px] mx-auto rounded-[14px] bg-cartao px-4 py-6 flex flex-col gap-3 items-start">
        <p className="m-0 break-words">{texto}</p>
        {botao && (
          <button type="button" onClick={botao.aoTocar} className="h-11 px-5 rounded-[999px] bg-marca text-texto font-semibold">
            {botao.rotulo}
          </button>
        )}
      </div>
    </main>
  )
}

/** Quanto (px) um item fica longe da borda da lista ao ser trazido à vista: livre do esmaecido (index.css). */
const FOLGA = 32

/** Rola a lista, e só ela (nunca a página), até o item aparecer inteiro e fora do esmaecido. */
function trazer(lista: HTMLElement, item: Element, suave: boolean) {
  const fora = lista.getBoundingClientRect(), dentro = item.getBoundingClientRect()
  const inicio = dentro.left - fora.left + lista.scrollLeft
  const minimo = inicio + dentro.width + FOLGA - lista.clientWidth   // abaixo disto o fim do item some
  const maximo = inicio - FOLGA                                      // acima disto o começo some
  const alvo = Math.min(Math.max(lista.scrollLeft, minimo), maximo)
  const movimento = suave && !matchMedia('(prefers-reduced-motion: reduce)').matches ? 'smooth' : 'auto'
  if (Math.abs(alvo - lista.scrollLeft) > 1) lista.scrollTo({ left: alvo, behavior: movimento })
}

/** Quais bordas da lista têm itens escondidos: só nelas o esmaecido aparece. Quando a largura muda (girar
 * o aparelho), mede de novo e traz o item ativo de volta à vista. */
function useBordas(lista: RefObject<HTMLUListElement | null>, itens: number) {
  const [bordas, setBordas] = useState({ esquerda: false, direita: false })
  const medir = useCallback(() => {
    const el = lista.current
    if (!el) return
    const esquerda = el.scrollLeft > 1
    const direita = el.scrollLeft + el.clientWidth < el.scrollWidth - 1
    setBordas(b => (b.esquerda === esquerda && b.direita === direita ? b : { esquerda, direita }))
  }, [lista])
  useEffect(() => {
    const el = lista.current
    if (!el) return
    const observador = new ResizeObserver(() => {
      const ativo = el.querySelector('[aria-current]')
      if (ativo) trazer(el, ativo, false)
      medir()
    })
    observador.observe(el)
    return () => observador.disconnect()
  }, [lista, medir, itens])
  return { bordas, medir }
}

/** Os módulos da barra: cada item tem pelo menos a largura natural e a letra de 16 px. Cabendo, dividem a
 * largura que sobra, como sempre; quando não cabem, a lista rola de lado, esmaecida nas bordas que escondem
 * itens, e a cada tela aberta, ou item focado pelo teclado, rola até ele aparecer inteiro (sem animação
 * para quem pede menos movimento). */
function ListaDeslizante({ modulos, tela, aoEscolher }: Readonly<{ modulos: Modulo[]; tela: string | null; aoEscolher: (id: string) => void }>) {
  const lista = useRef<HTMLUListElement>(null)
  const { bordas, medir } = useBordas(lista, modulos.length)
  useEffect(() => {
    const ativo = lista.current?.querySelector('[aria-current]')
    if (lista.current && ativo) trazer(lista.current, ativo, true)
  }, [tela])
  return (
    <ul ref={lista} onScroll={medir} data-esquerda={bordas.esquerda} data-direita={bordas.direita}
      className="barra-deslizante m-0 p-0 list-none flex-1 min-w-0 flex overflow-x-auto">
      {modulos.map(({ id, rotulo }) => (
        <li key={id} className="flex-[1_0_auto]">
          <button type="button" aria-current={id === tela ? 'page' : undefined} onClick={() => aoEscolher(id)}
            onFocus={e => lista.current && trazer(lista.current, e.currentTarget, true)}
            className={`w-full h-14 px-1 flex items-center justify-center font-semibold ${id === tela ? 'text-texto' : 'text-secundario'}`}>
            {/* O item ativo ganha o azul da marca de fundo, numa pílula: o texto fica no tom escuro. */}
            <span className={`px-4 py-1.5 text-[16px] rounded-[999px] whitespace-nowrap ${id === tela ? 'bg-marca' : ''}`}>{rotulo}</span>
          </button>
        </li>
      ))}
    </ul>
  )
}

/** O Sair fica fora da rolagem, sempre à vista na ponta direita. */
function BotaoSair({ saindo, aoTocar }: Readonly<{ saindo: boolean; aoTocar: () => void }>) {
  return (
    <div className="shrink-0">
      <button type="button" onClick={aoTocar}
        className={`h-14 px-3 min-[360px]:px-4 flex items-center justify-center text-[14px] font-semibold ${saindo ? 'text-alerta' : 'text-secundario'}`}>
        {saindo ? 'Sair?' : 'Sair'}
      </button>
      {/* Para quem ouve a tela: o que o "Sair?" quer dizer. */}
      <span aria-live="polite" className="sr-only">{saindo ? 'Toque em Sair de novo para confirmar.' : ''}</span>
    </div>
  )
}

export function App() {
  const [carga, setCarga] = useState<Carga>({ fase: 'carregando' })
  const [escolhida, setEscolhida] = useState(telaPedida)

  const entrar = useCallback(() => {
    sessaoMudou()
    setCarga({ fase: 'carregando' })
    lerEuOuNinguem().then(eu => setCarga(eu ? { fase: 'ok', eu } : { fase: 'fora' }),
      (e: unknown) => setCarga({ fase: 'erro', mensagem: e instanceof Error ? e.message : String(e) }))
  }, [])
  useEffect(entrar, [entrar])
  // Só quem está dentro pode ficar sem sessão: enquanto a casca pergunta quem entrou, é a resposta
  // dessa pergunta que decide.
  useEffect(() => aoFicarSemSessao(() => setCarga(c => (c.fase === 'ok' ? { fase: 'fora' } : c))), [])

  // O primeiro toque pede a confirmação no próprio botão, que volta ao normal sozinho; o segundo sai.
  const [saindo, setSaindo] = useState(false)
  const dentro = carga.fase === 'ok'
  useEffect(() => {
    if (!dentro) return setSaindo(false)   // quem entrar depois acha o botão no estado normal
    if (!saindo) return
    const prazo = setTimeout(() => setSaindo(false), PRAZO_SAIR)
    return () => clearTimeout(prazo)
  }, [saindo, dentro])
  // A tela sai na hora, com ou sem resposta do servidor (sem rede, a sessão fica lá até vencer ou
  // ser encerrada), e não leva a tela nem o mês desta pessoa para quem entrar depois.
  const encerrar = () => {
    sair().catch(() => undefined)
    sessaoMudou()
    setEscolhida(null)
    mudarEndereco(endereco => { for (const chave of [...endereco.keys()]) endereco.delete(chave) })
    setCarga({ fase: 'fora' })
  }
  const tocarSair = () => {
    setSaindo(!saindo)
    if (saindo) encerrar()
  }

  const modulos = carga.fase === 'ok' ? permitidos(MODULOS, carga.eu) : []
  // Um ?tela= de um módulo que a pessoa não tem cai no primeiro que ela tem.
  const tela = telaAberta(modulos, escolhida)
  const inicial = modulos[0]?.id

  // Só o ?tela= é da casca: o resto do endereço (o ?mes= das finanças) fica, e a volta acha o mesmo mês.
  useEffect(() => {
    if (tela === null) return
    mudarEndereco(endereco => {
      if (tela === inicial) endereco.delete('tela')
      else endereco.set('tela', tela)
    })
  }, [tela, inicial])
  // O voltar do celular: de um módulo que não é o inicial, volta ao inicial (src/voltar.ts).
  const irAoInicio = useCallback(() => setEscolhida(inicial ?? null), [inicial])
  useCasca(tela, inicial, irAoInicio)

  if (carga.fase === 'carregando') {
    return (
      <main className="min-h-dvh bg-fundo px-4 pt-[max(24px,env(safe-area-inset-top))]">
        <Esqueleto className="max-w-[480px] mx-auto rounded-[14px] bg-cartao" />
      </main>
    )
  }
  if (carga.fase === 'fora') return <Entrar aoEntrar={entrar} />
  if (carga.fase === 'erro') return <Aviso texto={`Não foi possível saber quem entrou: ${carga.mensagem}`} botao={{ rotulo: 'Tentar de novo', aoTocar: entrar }} />
  if (tela === null) {
    return <Aviso texto={`${carga.eu.nome}, você ainda não tem acesso a nenhuma parte do ninho.`}
      botao={{ rotulo: 'Sair', aoTocar: encerrar }} />
  }

  return (
    <>
      {/* As telas ficam montadas e só a aberta aparece: trocar de módulo não perde o que a outra tinha
          (o mês, uma linha aberta, um aplicar em curso). */}
      <div className="pb-[calc(56px+env(safe-area-inset-bottom))]">
        {modulos.map(({ id, Tela }) => (
          <div key={id} hidden={id !== tela}><ModuloDaTela value={id}><Tela aberta={id === tela} eu={carga.eu} /></ModuloDaTela></div>
        ))}
      </div>
      <nav aria-label="Módulos"
        className="fixed bottom-0 inset-x-0 z-20 bg-cartao border-t border-linha pb-[env(safe-area-inset-bottom)]">
        <div className="max-w-[480px] mx-auto flex">
          <ListaDeslizante modulos={modulos} tela={tela} aoEscolher={setEscolhida} />
          <BotaoSair saindo={saindo} aoTocar={tocarSair} />
        </div>
      </nav>
    </>
  )
}
