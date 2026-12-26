import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState, type ComponentType, type RefObject } from 'react'
import { Painel } from './admin/Painel'
import { Ajustes } from './Ajustes'
import { Aviso } from './Aviso'
import { AjustesDaCasca, type Ajustes as DosAjustes } from './Canto'
import { permitidos, telaAberta, type Eu } from './eu'
import { voltouDoBanco } from './financas/conectar'
import { opcoesDeQuem, useDeQuem, VistaDaCasca } from './financas/deQuem'
import { Financas } from './financas/Financas'
import { Recusadas } from './guarda/Recusadas'
import { Esperam, useEnvio, useEsperam } from './guarda/rede'
import { SemNinguem, useSessao } from './sessao'
import { TelaDeListas } from './TelaDeListas'
import { ModuloDaTela, mudarEndereco, useCasca, useVoltar } from './voltar'

// A casca do ninho (df-8x0m.23.20.2): a barra embaixo troca entre os módulos, cada um com a sua tela
// em src/<modulo>/. Um módulo novo entra acrescentando um item em MODULOS; o primeiro é a tela inicial.
// Cada tela recebe `aberta`: montada o tempo todo, ela sabe quando aparece (a Lista relê ao abrir);
// `escolhida`, se é o módulo da barra, mesmo com os Ajustes por cima (Finanças volta ao padrão ao deixar de ser);
// e `eu`, quem entrou (as Listas oferecem o presente-surpresa a quem não é o dono).
// A casca pergunta quem entrou antes de montar qualquer tela: só os módulos da pessoa aparecem na
// barra e só as telas deles são montadas (df-8x0m.23.6.3). Sem sessão (ninguém entrou, ela venceu ou
// foi encerrada, o que qualquer pedido descobre por um 401), a casca tira as telas e pergunta
// "Quem é você?" (src/sessao.tsx, src/Entrar.tsx, df-szrn9). A barra só tem os módulos (df-kzeez): o Painel do admin (`soAdmin`, pela marca de
// admin, não por um módulo da pessoa; df-8x0m.23.6.8.9), as partes de Finanças de pouco uso e o "Trocar de pessoa",
// que encerra a sessão deste aparelho (df-8x0m.23.31.5), ficam nos Ajustes (src/Ajustes.tsx), que a
// engrenagem do cabeçalho de cada tela abre (src/Canto.tsx). Uma tela marca uma parte dos Ajustes que pede
// atenção (`alertar`; a Conferência, pelas Finanças): a engrenagem e o item dela ganham a bolinha (df-fjyxz).
// Com alguém dentro a casca liga o envio da fila dessa pessoa, diz às telas quantas mudanças esperam (o aviso de
// sem rede, no canto de cada cabeçalho) e mostra as que o servidor recusou (src/guarda; df-4x4ht.4).

// `de`: os módulos do servidor que abrem a tela, quando não é só o dela (as Listas juntam Compras e Desejos).
type Modulo = { id: string; rotulo: string; Tela: ComponentType<{ aberta: boolean; escolhida: boolean; eu: Eu }>; soAdmin?: boolean; de?: readonly string[] }

const MODULOS: Modulo[] = [
  { id: 'financas', rotulo: 'Finanças', Tela: Financas },
  { id: 'listas', rotulo: 'Listas', Tela: TelaDeListas, de: ['lista', 'desejos'] },
  { id: 'admin', rotulo: 'Painel', Tela: Painel, soAdmin: true },
]

const telaPedida = () => new URLSearchParams(location.search).get('tela')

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
            <span className={`px-3 py-1.5 text-[16px] rounded-[999px] whitespace-nowrap ${id === tela ? 'bg-marca' : ''}`}>{rotulo}</span>
          </button>
        </li>
      ))}
    </ul>
  )
}

export function App() {
  const sessao = useSessao()
  const carga = sessao.carga
  // A volta do login de um banco no celular recarrega a página com o id no endereço (src/financas/conectar.ts): a
  // casca abre os Bancos, que registram a conexão, e o id sai do endereço.
  const [escolhida, setEscolhida] = useState(() => (voltouDoBanco() ? 'financas' : telaPedida()))
  useEffect(() => mudarEndereco(endereco => endereco.delete('itemId')), [])

  // As partes dos Ajustes que pedem atenção, das telas montadas: cada sessão começa sem nenhuma.
  const [alertas, setAlertas] = useState<ReadonlySet<string>>(() => new Set())
  const alertar = useCallback((parte: string, sim: boolean) => setAlertas(atuais => {
    if (atuais.has(parte) === sim) return atuais
    const novas = new Set(atuais)
    if (sim) novas.add(parte)
    else novas.delete(parte)
    return novas
  }), [])

  const entrar = () => {
    setAlertas(new Set())
    sessao.entrar()
  }

  const dentro = carga.fase === 'ok' ? carga.eu : null
  useEnvio(dentro)
  const esperam = useEsperam(dentro?.id ?? null)
  const vista = useDeQuem(dentro)
  const [ajustes, setAjustes] = useState(false)
  const [pedida, setPedida] = useState<DosAjustes['parte']>(() => (voltouDoBanco() ? { id: 'bancos', vez: 1 } : null))
  // Quem sai não leva a sua tela nem o seu mês para quem entrar depois.
  const encerrar = () => {
    setEscolhida(null)
    setAjustes(false)
    setPedida(null)
    setAlertas(new Set())
    vista.escolher(null)
    // As chaves, copiadas antes: apagar enquanto o iterador do endereço anda pularia algumas.
    mudarEndereco(endereco => { for (const chave of new Set(endereco.keys())) endereco.delete(chave) })
    sessao.encerrar()
  }

  const modulos = carga.fase === 'ok' ? permitidos(MODULOS, carga.eu) : []
  // Um ?tela= de um módulo que a pessoa não tem cai no primeiro que ela tem.
  const tela = telaAberta(modulos, escolhida)
  const inicial = modulos[0]?.id

  // Só o ?tela= é da casca: o resto do endereço (o ?pessoa= das finanças) fica como está.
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
  // Os Ajustes são uma camada do módulo sobre o qual abriram: o voltar os fecha e devolve a tela.
  useVoltar(ajustes, () => setAjustes(false), tela)
  // Fechar os Ajustes devolve a tela onde estava; o que se abre por eles começa do alto.
  const rolagem = useRef(0)
  const dosAjustes = useMemo<DosAjustes>(() => ({
    inicial,
    abrir: () => { rolagem.current = window.scrollY; setAjustes(true) },
    voltarAosAjustes: () => { rolagem.current = 0; setEscolhida(inicial ?? null); setAjustes(true) },
    parte: pedida,
    alertas,
    alertar,
  }), [inicial, pedida, alertas, alertar])
  const estavaAberto = useRef(false)
  useLayoutEffect(() => {
    if (ajustes || estavaAberto.current) window.scrollTo(0, ajustes ? 0 : rolagem.current)
    estavaAberto.current = ajustes
  }, [ajustes])
  const abrirParte = (id: string) => {
    rolagem.current = 0
    setPedida(p => ({ id, vez: (p?.vez ?? 0) + 1 }))
    setEscolhida('financas')
    setAjustes(false)
  }
  const abrirPainel = () => {
    rolagem.current = 0
    setEscolhida('admin')
    setAjustes(false)
  }

  if (carga.fase !== 'ok') return <SemNinguem carga={carga} aoEntrar={entrar} />
  if (tela === null) {
    return <Aviso texto={`${carga.eu.nome}, você ainda não tem acesso a nenhuma parte do ninho.`}
      botao={{ rotulo: 'Trocar de pessoa', aoTocar: encerrar }} />
  }

  const naBarra = modulos.filter(m => !m.soAdmin)
  const eu = carga.eu
  const financas = modulos.some(m => m.id === 'financas')
  return (
    <Esperam value={esperam}><AjustesDaCasca value={dosAjustes}><VistaDaCasca value={vista}>
      <Recusadas eu={eu} />
      {ajustes && (
        <Ajustes nome={eu.nome} financas={financas} painel={modulos.some(m => m.id === 'admin')} alertas={alertas}
          verComo={eu.admin && financas ? { opcoes: opcoesDeQuem(eu, vista.pessoas ?? null, vista.deQuem), valor: vista.deQuem ?? '', escolher: valor => vista.escolher(valor || null) } : undefined}
          fechar={() => setAjustes(false)} abrirParte={abrirParte} abrirPainel={abrirPainel} sair={encerrar}
          aoRenomear={sessao.renomear} />
      )}
      {/* As telas ficam montadas e só a aberta aparece: trocar de módulo não perde o que a outra tinha
          (uma lista aberta, um aplicar em curso); Finanças volta, por escolha, ao Resumo do mês de hoje. Com os
          Ajustes abertos, nenhuma aparece. */}
      <div hidden={ajustes} className="overflow-x-clip pb-[calc(56px+env(safe-area-inset-bottom))]">
        {modulos.map(({ id, Tela }) => (
          <div key={id} hidden={id !== tela}><ModuloDaTela value={id}><Tela aberta={id === tela && !ajustes} escolhida={id === tela} eu={eu} /></ModuloDaTela></div>
        ))}
      </div>
      {!ajustes && naBarra.length > 0 && (
        <nav aria-label="Módulos"
          className="fixed bottom-0 inset-x-0 z-20 bg-cartao border-t border-linha pb-[env(safe-area-inset-bottom)]">
          <div className="max-w-[480px] mx-auto flex">
            <ListaDeslizante modulos={naBarra} tela={tela} aoEscolher={setEscolhida} />
          </div>
        </nav>
      )}
    </VistaDaCasca></AjustesDaCasca></Esperam>
  )
}
