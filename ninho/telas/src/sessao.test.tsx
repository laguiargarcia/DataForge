// @vitest-environment jsdom
import 'fake-indexeddb/auto'
import { act, cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import type { Eu } from './eu'
import { lembrarQuemEntrou, quemEntrouPorUltimo } from './guarda/copia'
import { pedir } from './pedido'
import { PRAZO_DE_LEMBRAR, SemNinguem, useSessao } from './sessao'

// O guardar de quem entrou é o de verdade, e um teste pode segurá-lo.
vi.mock('./guarda/copia', async original => {
  const copia = await original<typeof import('./guarda/copia')>()
  return { ...copia, lembrarQuemEntrou: vi.fn(copia.lembrarQuemEntrou) }
})

// A sessão de uma casca com e sem rede (df-4x4ht.6), sobre um servidor de mentira e o IndexedDB de mentira.
const ANA: Eu = { id: 'p1', nome: 'ana', modulos: ['lista', 'desejos'], admin: false }
const BIA: Eu = { id: 'p2', nome: 'bia', modulos: ['lista', 'desejos'], admin: false }

// O que a casca mostrou, em ordem: o nome de quem está dentro, ou a fase.
let mostrou: string[] = []

/** Uma casca mínima: mostra quem está dentro e os módulos dele, ou o que o SemNinguem disser. */
function Casca() {
  const { carga, entrar, encerrar, renomear } = useSessao()
  const agora = carga.fase === 'ok' ? carga.eu.nome : carga.fase
  if (mostrou.at(-1) !== agora) mostrou.push(agora)
  if (carga.fase !== 'ok') return <SemNinguem carga={carga} aoEntrar={entrar} />
  return (
    <main>
      <p>dentro: {carga.eu.nome}, com {carga.eu.modulos.join(' e ')}</p>
      <button type="button" onClick={encerrar}>Trocar de pessoa</button>
      <button type="button" onClick={() => renomear({ ...carga.eu, nome: 'Ana Clara' })}>Mudar o nome</button>
    </main>
  )
}

/** O servidor de mentira. `rede` falso: nenhum pedido chega. `sessao`: quem o cookie do navegador diz que entrou;
 * a saída (POST /api/sair) a encerra. Guarda os pedidos que chegaram, na ordem. */
const servidor = { rede: true, sessao: null as Eu | null, pedidos: [] as string[] }

function responder(pedido: string): Response {
  if (pedido === 'POST /api/sair') {
    servidor.sessao = null
    return new Response(null, { status: 204 })
  }
  if (pedido === 'GET /api/pessoas') return new Response(JSON.stringify({ pessoas: [{ id: ANA.id, nome: ANA.nome }] }))
  return servidor.sessao ? new Response(JSON.stringify(servidor.sessao)) : new Response('{}', { status: 401 })
}

beforeEach(async () => {
  Object.assign(servidor, { rede: true, sessao: null, pedidos: [] })
  mostrou = []
  vi.stubGlobal('fetch', vi.fn(async (url: string, opcoes?: RequestInit) => {
    await new Promise(pronto => setTimeout(pronto))   // como a rede: a resposta nunca vem na mesma volta do navegador
    if (!servidor.rede) throw new TypeError('Failed to fetch')
    const pedido = `${opcoes?.method} ${url}`
    servidor.pedidos.push(pedido)
    return responder(pedido)
  }))
  await lembrarQuemEntrou(null)
})

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
  vi.restoreAllMocks()
  localStorage.clear()
})

const dentro = (nome = 'ana') => screen.findByText(`dentro: ${nome}, com lista e desejos`)
const quemEVoce = () => screen.findByRole('heading', { name: 'Quem é você?' })
const pedeRede = () => screen.findByText('Entrar no ninho pede rede. Confira a rede e tente de novo.')
const aRedeVolta = () => act(() => { globalThis.dispatchEvent(new Event('online')) })

it('com rede, quem o servidor diz que entrou fica dentro, e o aparelho guarda quem foi', async () => {
  servidor.sessao = ANA
  render(<Casca />)
  await dentro()
  await waitFor(async () => expect(await quemEntrouPorUltimo()).toEqual(ANA))
})

it('a casca só mostra quem entrou depois de o aparelho guardar quem foi: a página fechada logo depois e aberta sem rede não entra como quem o aparelho lembrava antes', async () => {
  servidor.sessao = ANA
  let guardou = () => {}
  vi.mocked(lembrarQuemEntrou).mockImplementationOnce(() => new Promise<void>(pronto => { guardou = pronto }))
  render(<Casca />)
  await waitFor(() => expect(lembrarQuemEntrou).toHaveBeenCalledWith(ANA))
  await act(() => new Promise(pronto => setTimeout(pronto, 20)))
  expect(mostrou).toEqual(['carregando'])
  await act(async () => { guardou() })
  await dentro()
})

it('o guardar que nunca responde não segura a casca: passado o prazo dele, quem entrou fica dentro', async () => {
  servidor.sessao = ANA
  vi.mocked(lembrarQuemEntrou).mockImplementationOnce(() => new Promise<void>(() => undefined))
  vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] })
  try {
    render(<Casca />)
    await act(() => vi.advanceTimersByTimeAsync(PRAZO_DE_LEMBRAR - 1))
    expect(mostrou).toEqual(['carregando'])
    await act(() => vi.advanceTimersByTimeAsync(1))
  } finally {
    vi.useRealTimers()
  }
  await dentro()
})

it('quem saiu sem rede não volta a entrar na página reaberta sem rede, mesmo que o aparelho não tenha chegado a apagar quem era', async () => {
  await lembrarQuemEntrou(ANA)
  servidor.rede = false
  render(<Casca />)
  await dentro()
  vi.mocked(lembrarQuemEntrou).mockImplementationOnce(() => new Promise<void>(() => undefined))
  fireEvent.click(screen.getByRole('button', { name: 'Trocar de pessoa' }))
  await quemEVoce()
  expect(await quemEntrouPorUltimo()).toEqual(ANA)   // a página fechou antes de o aparelho apagar
  cleanup()
  render(<Casca />)
  await pedeRede()
  expect(mostrou).toEqual(['carregando', 'ana', 'fora', 'carregando', 'semRede'])
  // O apagar que não deu tempo é refeito: a saída que chegar ao servidor não deixa a ana lembrada.
  await waitFor(async () => expect(await quemEntrouPorUltimo()).toBeNull())
})

it('onde o navegador recusa guardar, quem o servidor diz que entrou fica dentro do mesmo jeito', async () => {
  servidor.sessao = ANA
  vi.mocked(lembrarQuemEntrou).mockRejectedValueOnce(new Error('o IndexedDB não abre'))
  render(<Casca />)
  expect(await dentro()).toBeTruthy()
})

it('sem resposta do servidor e com alguém lembrado, a casca monta as telas dos módulos dele', async () => {
  await lembrarQuemEntrou(ANA)
  servidor.rede = false
  render(<Casca />)
  expect(await dentro()).toBeTruthy()
})

it('um 5xx (o servidor parado num deploy) também é sem resposta', async () => {
  await lembrarQuemEntrou(ANA)
  vi.stubGlobal('fetch', vi.fn(async () => new Response('<html>', { status: 502 })))
  render(<Casca />)
  expect(await dentro()).toBeTruthy()
})

it('um /api/eu que não responde no prazo conta como sem rede', async () => {
  await lembrarQuemEntrou(ANA)
  const prazo = new AbortController()
  const limite = vi.spyOn(AbortSignal, 'timeout').mockReturnValue(prazo.signal)
  vi.stubGlobal('fetch', vi.fn((_: string, opcoes: RequestInit) => new Promise((_, recusar) => {
    opcoes.signal?.addEventListener('abort', () => recusar(opcoes.signal!.reason))
  })))
  render(<Casca />)
  expect(screen.queryByText(/dentro/)).toBeNull()
  expect(limite).toHaveBeenCalledWith(4000)
  act(() => prazo.abort())
  await dentro()
})

it('sem rede e sem ninguém lembrado, avisa que entrar pede rede, e Tentar de novo pergunta outra vez', async () => {
  servidor.rede = false
  render(<Casca />)
  await pedeRede()
  servidor.rede = true
  servidor.sessao = ANA
  fireEvent.click(screen.getByRole('button', { name: 'Tentar de novo' }))
  expect(await dentro()).toBeTruthy()
})

it('sem ninguém lembrado, um erro do servidor (5xx) não manda conferir a rede', async () => {
  vi.stubGlobal('fetch', vi.fn(async () => new Response('<html>', { status: 502 })))
  render(<Casca />)
  await screen.findByText('O ninho respondeu com um erro. Tente de novo daqui a pouco.')
  expect(screen.getByRole('button', { name: 'Tentar de novo' })).toBeTruthy()
})

it.each([
  ['a rede volta', () => globalThis.dispatchEvent(new Event('online'))],
  ['o app volta à frente', () => document.dispatchEvent(new Event('visibilitychange'))],
])('se %s durante o Tentar de novo e o servidor segue mudo, o aviso volta com o botão', async (_, acontecer) => {
  servidor.rede = false
  render(<Casca />)
  await pedeRede()
  // O Tentar de novo fica em voo até o teste recusar o pedido.
  const recusar: (() => void)[] = []
  vi.stubGlobal('fetch', vi.fn(() => new Promise<Response>((_, falhar) => { recusar.push(() => falhar(new TypeError('Failed to fetch'))) })))
  fireEvent.click(screen.getByRole('button', { name: 'Tentar de novo' }))
  expect(screen.queryByRole('button', { name: 'Tentar de novo' })).toBeNull()
  act(() => { acontecer() })
  expect(recusar).toHaveLength(1)   // com a espera na tela, nenhuma pergunta calada passa por cima da que a pessoa pediu
  await act(async () => { recusar[0]() })
  await pedeRede()
  // O que aconteceu durante a espera vale uma pergunta calada depois dela, e sem resposta o aviso fica.
  expect(recusar).toHaveLength(2)
  await act(async () => { recusar[1]() })
  expect(screen.getByRole('button', { name: 'Tentar de novo' })).toBeTruthy()
  expect(recusar).toHaveLength(2)
})

it('a rede que volta com a primeira pergunta ainda em voo não se perde: sem resposta, a casca pergunta mais uma vez', async () => {
  await lembrarQuemEntrou(ANA)
  // A primeira pergunta fica em voo até o teste a recusar; a rede volta antes disso.
  let recusar = () => {}
  const comRede = vi.mocked(fetch).getMockImplementation()!
  vi.mocked(fetch).mockImplementationOnce(() => new Promise<Response>((_, falhar) => { recusar = () => falhar(new TypeError('Failed to fetch')) }))
  servidor.sessao = { ...ANA, nome: 'Ana Clara' }
  render(<Casca />)
  aRedeVolta()
  expect(fetch).toHaveBeenCalledTimes(1)   // com a espera na tela, nenhuma pergunta passa por cima da primeira
  await act(async () => { recusar() })
  await dentro('Ana Clara')
  expect(vi.mocked(fetch).getMockImplementation()).toBe(comRede)
  expect(mostrou).toEqual(['carregando', 'ana', 'Ana Clara'])
})

it('quando a rede volta com outra pessoa na sessão, a casca passa pela espera antes de mostrá-la', async () => {
  await lembrarQuemEntrou(ANA)
  servidor.rede = false
  render(<Casca />)
  await dentro()
  servidor.rede = true
  servidor.sessao = BIA   // outra página deste navegador trocou de pessoa
  aRedeVolta()
  await dentro('bia')
  expect(mostrou).toEqual(['carregando', 'ana', 'carregando', 'bia'])
  expect(await quemEntrouPorUltimo()).toEqual(BIA)
})

it('mudar o nome guarda no aparelho quem a pessoa passou a ser', async () => {
  servidor.sessao = ANA
  render(<Casca />)
  await dentro()
  fireEvent.click(screen.getByRole('button', { name: 'Mudar o nome' }))
  await dentro('Ana Clara')
  await waitFor(async () => expect((await quemEntrouPorUltimo())?.nome).toBe('Ana Clara'))
})

it('Trocar de pessoa apaga o lembrado: sem rede depois, ninguém entra', async () => {
  servidor.sessao = ANA
  render(<Casca />)
  await dentro()
  fireEvent.click(screen.getByRole('button', { name: 'Trocar de pessoa' }))
  await quemEVoce()
  await waitFor(async () => expect(await quemEntrouPorUltimo()).toBeNull())
  cleanup()
  servidor.rede = false
  render(<Casca />)
  await pedeRede()
})

it('um 401 de qualquer pedido leva ao "Quem é você?" e apaga o lembrado', async () => {
  servidor.sessao = ANA
  render(<Casca />)
  await dentro()
  await waitFor(async () => expect(await quemEntrouPorUltimo()).toEqual(ANA))
  servidor.sessao = null   // a sessão venceu
  await act(() => pedir('GET', 'api/lista/itens').catch(() => undefined))
  await quemEVoce()
  await waitFor(async () => expect(await quemEntrouPorUltimo()).toBeNull())
})

it('quando a rede volta a casca pergunta de novo: quem entrou segue dentro, com o que o servidor diz agora', async () => {
  await lembrarQuemEntrou(ANA)
  servidor.rede = false
  render(<Casca />)
  await dentro()
  servidor.rede = true
  servidor.sessao = { ...ANA, nome: 'Ana Clara' }
  aRedeVolta()
  await dentro('Ana Clara')
  expect(servidor.pedidos).toEqual(['GET /api/eu'])
})

it('quando a rede volta e a sessão acabou, a casca pergunta "Quem é você?"', async () => {
  await lembrarQuemEntrou(ANA)
  servidor.rede = false
  render(<Casca />)
  await dentro()
  servidor.rede = true
  aRedeVolta()
  await quemEVoce()
  await waitFor(async () => expect(await quemEntrouPorUltimo()).toBeNull())
})

it('quando a rede não voltou de verdade, quem estava dentro segue dentro', async () => {
  await lembrarQuemEntrou(ANA)
  servidor.rede = false
  render(<Casca />)
  await dentro()
  aRedeVolta()
  await act(async () => { await new Promise(pronto => setTimeout(pronto, 20)) })
  expect(screen.getByText(/dentro: ana/)).toBeTruthy()
})

it('quem saiu sem rede segue no "Quem é você?" enquanto a rede não volta de verdade', async () => {
  await lembrarQuemEntrou(ANA)
  servidor.rede = false
  render(<Casca />)
  await dentro()
  fireEvent.click(screen.getByRole('button', { name: 'Trocar de pessoa' }))
  await quemEVoce()
  aRedeVolta()
  await act(async () => { await new Promise(pronto => setTimeout(pronto, 20)) })
  expect(screen.getByRole('heading', { name: 'Quem é você?' })).toBeTruthy()
})

it('o app que volta à frente também pergunta de novo, se a última pergunta ficou sem resposta', async () => {
  await lembrarQuemEntrou(ANA)
  servidor.rede = false
  render(<Casca />)
  await dentro()
  servidor.rede = true
  servidor.sessao = { ...ANA, nome: 'Ana Clara' }
  act(() => { document.dispatchEvent(new Event('visibilitychange')) })
  expect(await dentro('Ana Clara')).toBeTruthy()
})

it('com a rede boa desde o começo, o online não pergunta de novo', async () => {
  servidor.sessao = ANA
  render(<Casca />)
  await dentro()
  aRedeVolta()
  expect(servidor.pedidos).toEqual(['GET /api/eu'])
})

it('quem saiu sem rede não volta a entrar quando a rede volta: a saída pendente vai antes da pergunta', async () => {
  await lembrarQuemEntrou(ANA)
  servidor.sessao = ANA   // o cookie segue valendo no servidor
  servidor.rede = false
  render(<Casca />)
  await dentro()
  fireEvent.click(screen.getByRole('button', { name: 'Trocar de pessoa' }))
  await quemEVoce()
  servidor.rede = true
  aRedeVolta()
  await waitFor(() => expect(servidor.pedidos).toContain('GET /api/eu'))
  const [sair, eu] = [servidor.pedidos.indexOf('POST /api/sair'), servidor.pedidos.indexOf('GET /api/eu')]
  expect(sair).toBeGreaterThanOrEqual(0)
  expect(sair).toBeLessThan(eu)
  await quemEVoce()
  expect(screen.queryByText(/dentro/)).toBeNull()
})

it('quem saiu sem rede e reabre o app com rede também não entra de novo', async () => {
  servidor.sessao = ANA
  render(<Casca />)
  await dentro()
  servidor.rede = false
  fireEvent.click(screen.getByRole('button', { name: 'Trocar de pessoa' }))
  await quemEVoce()
  cleanup()
  servidor.rede = true
  servidor.pedidos = []
  render(<Casca />)
  await quemEVoce()
  expect(servidor.pedidos.slice(0, 2)).toEqual(['POST /api/sair', 'GET /api/eu'])
})

it('a resposta de uma pergunta que estava em voo quando a pessoa saiu não a põe de volta', async () => {
  await lembrarQuemEntrou(ANA)
  servidor.rede = false
  render(<Casca />)
  await dentro()
  // A rede volta, e a pergunta calada fica em voo até o teste soltar a resposta.
  let soltar = () => {}
  vi.stubGlobal('fetch', vi.fn((url: string) => (url === '/api/eu'
    ? new Promise<Response>(pronto => { soltar = () => pronto(new Response(JSON.stringify(ANA))) })
    : Promise.resolve(new Response(null, { status: 204 })))))
  aRedeVolta()
  fireEvent.click(screen.getByRole('button', { name: 'Trocar de pessoa' }))
  await quemEVoce()
  await act(async () => { soltar() })
  expect(screen.queryByText(/dentro/)).toBeNull()
  expect(await quemEntrouPorUltimo()).toBeNull()
})
