import { createContext, useContext, useEffect, useRef } from 'react'

// O voltar do celular (decisão df-c0vna, docs/caixas/casa.telasNinho.casca.md, "The phone's back"): o
// botão de voltar do Android e o gesto do iPhone desfazem um passo por vez e só então saem do app. Um
// passo é uma camada aberta do módulo na tela (uma lista, um desejo, um editor, um detalhe: o que tem o
// seu Voltar ou Fechar), da última aberta para a primeira; sem camada, um módulo que não é o inicial
// volta ao inicial. A parte de Finanças e o mês não são passos (nem ficam no endereço, df-ys7ut).
//
// O histórico guarda no máximo uma entrada a mais, a "guarda", acima da entrada da página, enquanto há
// o que desfazer: o voltar tira a guarda (um popstate), este módulo desfaz um passo e, se ainda sobra o
// que desfazer, põe a guarda de volta. Sem nada a desfazer a guarda sai, e o próximo voltar sai do app.
// Trocar de módulo pela barra não empilha nada. Toda mudança do endereço passa por mudarEndereco, que
// mantém a guarda onde ela está.

const GUARDA = 'ninho-voltar'
/** `fechar` devolve false quando a camada não pode fechar agora: ela fica, e o voltar da vez não desfaz nada. */
type Camada = { modulo: string; fechar: () => unknown }
type Casca = { tela: string | null; inicial: string | undefined; irAoInicio: () => void }

const camadas: Camada[] = []
let casca: Casca = { tela: null, inicial: undefined, irAoInicio: () => undefined }
// O endereço como a tela o escreveu por último, que vale para qualquer entrada. Fora de um navegador (o teste de
// um módulo de regras que importa este por tabela) não há endereço (df-q5dcr).
let busca = globalThis.location?.search ?? ''
let tirandoGuarda = false     // um history.back() nosso a caminho: o popstate dele não é um voltar da pessoa
let esperandoToque = false

const naGuarda = () => (history.state as { ninho?: string } | null)?.ninho === GUARDA
const endereco = () => busca || location.pathname
const daTela = () => camadas.filter(c => c.modulo === casca.tela)
const haOQueDesfazer = () => casca.tela !== null && (casca.tela !== casca.inicial || daTela().length > 0)
// O voltar do Chrome pula a entrada posta antes de a pessoa tocar na página (contra páginas que prendem
// quem quer sair): aberta direto num módulo que não é o inicial, a guarda espera o primeiro toque.
const tocou = () => navigator.userActivation?.hasBeenActive ?? true

function aoTocar() {
  esperandoToque = false
  sincronizar()
}

/** Põe a guarda quando há o que desfazer e a tira quando não há. */
function sincronizar() {
  if (tirandoGuarda) return
  const quer = haOQueDesfazer()
  if (quer && !naGuarda() && tocou()) history.pushState({ ninho: GUARDA }, '', endereco())
  else if (quer && !naGuarda() && !esperandoToque) {
    esperandoToque = true
    globalThis.addEventListener('click', aoTocar, { capture: true, once: true })
  } else if (!quer && naGuarda()) {
    tirandoGuarda = true
    history.back()
  }
}

/** Um passo atrás: fecha a última camada do módulo na tela, ou volta ao módulo inicial. */
function desfazer() {
  const camada = daTela().at(-1)
  if (camada) {
    camadas.splice(camadas.indexOf(camada), 1)
    if (camada.fechar() === false) camadas.push(camada)
  } else if (casca.tela !== casca.inicial) {
    casca = { ...casca, tela: casca.inicial ?? null }
    casca.irAoInicio()
  }
}

function aoVoltar() {
  // A entrada a que se chegou pode ter um endereço velho: vale o da tela.
  history.replaceState(history.state, '', endereco())
  if (tirandoGuarda) tirandoGuarda = false
  else if (!naGuarda()) desfazer()   // chegar na guarda é um avançar: nada a desfazer
  sincronizar()
}

/** Muda o ?tela= ou o ?pessoa= sem criar entrada no histórico. */
export function mudarEndereco(mudar: (parametros: URLSearchParams) => void) {
  const parametros = new URLSearchParams(busca)
  mudar(parametros)
  const nova = parametros.toString()
  busca = nova ? `?${nova}` : ''
  history.replaceState(history.state, '', endereco())
}

/** Se o módulo tem uma camada aberta (src/partes.tsx: com ela, deslizar não troca de parte). */
export const temCamada = (modulo: string) => camadas.some(c => c.modulo === modulo)

/** O módulo de cada tela: a casca o dá a cada uma, e as camadas dela são dele. */
export const ModuloDaTela = createContext('')

/** A casca diz qual módulo está na tela, qual é o inicial e como voltar a ele; enquanto montada, ouve o voltar. */
export function useCasca(tela: string | null, inicial: string | undefined, irAoInicio: () => void) {
  useEffect(() => {
    globalThis.addEventListener('popstate', aoVoltar)
    return () => globalThis.removeEventListener('popstate', aoVoltar)
  }, [])
  useEffect(() => {
    casca = { tela, inicial, irAoInicio }
    sincronizar()
  }, [tela, inicial, irAoInicio])
}

/** Enquanto `aberta`, a camada fecha com o voltar do celular, chamando `fechar` (que, devolvendo false, não fecha). A camada é do módulo
 * da tela em que está; a casca, que fica fora delas, diz de que módulo é a sua (`doModulo`). */
export function useVoltar(aberta: boolean, fechar: () => unknown, doModulo?: string | null) {
  const daTelaEmQueEsta = useContext(ModuloDaTela)
  const modulo = doModulo ?? daTelaEmQueEsta
  const atual = useRef(fechar)
  useEffect(() => { atual.current = fechar })
  useEffect(() => {
    if (!aberta) return
    const camada = { modulo, fechar: () => atual.current() }
    camadas.push(camada)
    sincronizar()
    return () => {
      const onde = camadas.indexOf(camada)
      if (onde >= 0) camadas.splice(onde, 1)
      sincronizar()
    }
  }, [aberta, modulo])
}
