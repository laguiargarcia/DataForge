// @vitest-environment jsdom
import 'fake-indexeddb/auto'
import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { PARTES, type Comprado, type Item, type Lista as ListaDeCompras } from './api'
import { Lista } from './Lista'
import type { Eu } from '../eu'
import { guardaDe } from '../guarda/copia'
import { enviar, pendentes } from '../guarda/fila'

// A tela de uma lista com a cópia e a fila (df-4x4ht.11). Ninguém liga o envio aqui (quem liga é a casca): o que a
// tela põe na fila fica lá, e o teste lê.

const MERCADO: ListaDeCompras = { id: 'm', nome: 'Mercado', icone: '🛒', cor: '#addcaa', fixada: false, arquivada: false }
const item = (texto: string, comprado = false, lista_id = 'm'): Item => ({
  id: `id-${texto}`, texto, comprado, adicionado_por: 'Bia', criado_em: '2026-11-24T10:00:00+00:00',
  comprado_em: comprado ? '2026-11-24T11:00:00+00:00' : null, lista_id,
})

type Pedido = { metodo: string; caminho: string; corpo: unknown }
// O servidor de mentira: se há rede, o que ele tem, o que responde a uma mudança (o padrão: 204) e as que recebeu.
const servidor = {
  rede: true, mudo: false, itens: [] as Item[], historico: [] as Comprado[],
  resposta: (): Response | Promise<Response> => new Response(null, { status: 204 }), mudancas: [] as Pedido[],
}
const LEITURAS: Record<string, () => unknown> = {
  '/api/lista/itens': () => ({ itens: servidor.itens }),
  '/api/lista/listas': () => ({ listas: [MERCADO] }),
  '/api/lista/historico': () => ({ itens: servidor.historico }),
  '/api/lista/carimbo': () => ({ carimbo: 'a' }),
  '/api/eu': () => eu,
}
// Cada teste com uma pessoa nova: o banco de cada uma é um aparelho vazio.
let pessoas = 0
let eu: Eu

beforeEach(() => {
  Object.assign(servidor, { rede: true, mudo: false, itens: [], historico: [], resposta: () => new Response(null, { status: 204 }), mudancas: [] })
  eu = { id: `lista${++pessoas}`, nome: 'Ana', modulos: ['lista'], admin: false }
  vi.stubGlobal('fetch', vi.fn(async (caminho: string, opcoes?: RequestInit) => {
    if (!servidor.rede) throw new TypeError('Failed to fetch')
    const metodo = opcoes?.method ?? 'GET'
    if (metodo === 'GET') return servidor.mudo ? new Promise<Response>(() => undefined) : new Response(JSON.stringify(LEITURAS[caminho]()))
    servidor.mudancas.push({ metodo, caminho, corpo: typeof opcoes?.body === 'string' ? JSON.parse(opcoes.body) : undefined })
    return servidor.resposta()
  }))
})

afterEach(() => {
  cleanup()
  vi.useRealTimers()
  vi.restoreAllMocks()
  vi.unstubAllGlobals()
  Reflect.deleteProperty(navigator, 'standalone')
})

const abrir = () => render(<Lista aberta eu={eu} lista={MERCADO} aoVoltar={() => undefined} />)
const caixa = (texto: string) => screen.findByRole('checkbox', { name: texto })
const lista = (nome: string) => within(screen.getByRole('list', { name: nome })).getAllByRole('checkbox').map(c => c.getAttribute('aria-label'))
// O que a fila da pessoa tem, sem o que a fila põe (o op_id, de quem é e a hora).
const naFila = async () => (await pendentes(eu.id)).map(({ metodo, rota, corpo, descricao }) => ({ metodo, rota, corpo, descricao }))
const itensDaCopia = async () => (await guardaDe(eu.id).ler<Item[]>(PARTES.itens.chave, PARTES.itens.versao))?.valor.map(i => i.texto)

describe('a tela de uma lista sem rede', () => {
  it('reaberta sem rede, mostra a cópia do que leu: os itens e os frequentes do histórico', async () => {
    servidor.itens = [item('leite'), item('ovo', true), item('pilha', false, 'd')]
    servidor.historico = [{ lista_id: 'm', texto: 'café', comprado_em: '2026-11-20T10:00:00+00:00', vezes: 3 }]
    const tela = abrir()
    await caixa('leite')
    await waitFor(async () => expect(await itensDaCopia()).toEqual(['leite', 'ovo', 'pilha']))
    tela.unmount()

    servidor.rede = false
    abrir()
    await caixa('leite')
    expect(lista('A comprar')).toEqual(['leite'])
    expect(lista('Comprados')).toEqual(['ovo'])
    expect(within(screen.getByRole('list', { name: 'Frequentes' })).getByRole('button', { name: 'café' })).toBeTruthy()
    expect(screen.queryByRole('alert')).toBeNull()
  })

  it('acrescentar põe o item no alto no toque, de quem está vendo, e a mudança na fila com o id feito no aparelho', async () => {
    servidor.itens = [item('leite')]
    abrir()
    await caixa('leite')
    servidor.rede = false
    const campo = screen.getByRole('textbox', { name: 'Novo item' })
    fireEvent.change(campo, { target: { value: ' pão ' } })
    fireEvent.click(screen.getByRole('button', { name: 'Adicionar' }))

    expect(lista('A comprar')).toEqual(['pão', 'leite'])
    expect((campo as HTMLInputElement).value).toBe('')
    expect(screen.queryByText('Ana')).toBeNull()   // o nome de quem pôs só aparece quando é outra pessoa
    await waitFor(async () => expect(await pendentes(eu.id)).toHaveLength(1))
    const [posta] = await pendentes(eu.id)
    const corpo = posta.corpo as { id: string }
    expect(corpo.id).toMatch(/^[0-9a-f]{32}$/)
    expect(posta).toMatchObject({
      metodo: 'POST', rota: 'api/lista/itens', corpo: { id: corpo.id, texto: 'pão', lista_id: 'm' }, descricao: 'Acrescentar pão', op_id: corpo.id,
    })
    // A cópia tem a mudança: a página recarregada sem rede a mostra.
    await waitFor(async () => expect(await itensDaCopia()).toEqual(['pão', 'leite']))
    expect(servidor.mudancas).toEqual([])
  })

  it('um frequente e o Comprar de novo do histórico põem o item pela fila, sem mexer no que se digita', async () => {
    servidor.historico = [
      { lista_id: 'm', texto: 'café', comprado_em: '2026-11-20T10:00:00+00:00', vezes: 3 },
      { lista_id: 'm', texto: 'sal', comprado_em: '2026-11-19T10:00:00+00:00', vezes: 1 },
    ]
    abrir()
    fireEvent.click(await screen.findByRole('button', { name: 'café' }))
    expect(lista('A comprar')).toEqual(['café'])
    expect(screen.queryByRole('button', { name: 'café' })).toBeNull()   // já está na lista: sai dos frequentes
    const campo = screen.getByRole('textbox', { name: 'Novo item' })
    fireEvent.change(campo, { target: { value: 'meio digitado' } })
    fireEvent.click(screen.getByRole('button', { name: 'Comprar de novo sal' }))
    expect(lista('A comprar')).toEqual(['sal', 'café'])
    expect((campo as HTMLInputElement).value).toBe('meio digitado')
    await waitFor(async () => expect((await naFila()).map(m => m.descricao)).toEqual(['Acrescentar café', 'Acrescentar sal']))
  })

  it('marcar, desmarcar e apagar aparecem no toque e ficam na fila com o valor final', async () => {
    servidor.itens = [item('leite'), item('ovo', true)]
    abrir()
    fireEvent.click(await caixa('leite'))
    expect(lista('Comprados')).toEqual(['leite', 'ovo'])
    fireEvent.click(await caixa('ovo'))
    expect(lista('A comprar')).toEqual(['ovo'])
    fireEvent.click(screen.getByRole('button', { name: 'Apagar ovo' }))
    expect(screen.queryByRole('list', { name: 'A comprar' })).toBeNull()

    await waitFor(async () => expect(await naFila()).toEqual([
      { metodo: 'PATCH', rota: 'api/lista/itens/id-leite', corpo: { comprado: true }, descricao: 'Marcar leite como comprado' },
      { metodo: 'PATCH', rota: 'api/lista/itens/id-ovo', corpo: { comprado: false }, descricao: 'Desmarcar ovo' },
      { metodo: 'DELETE', rota: 'api/lista/itens/id-ovo', corpo: undefined, descricao: 'Apagar ovo' },
    ]))
    await waitFor(async () => expect(await itensDaCopia()).toEqual(['leite']))
    expect(servidor.mudancas).toEqual([])
    expect(screen.queryByRole('alert')).toBeNull()
  })

  it('desmarcado, o item volta ao lugar da sua data, e o marcado por último sobe nos comprados, como o servidor os dará', async () => {
    servidor.itens = [item('arroz'), item('leite'), { ...item('ovo', true), criado_em: '2026-11-25T10:00:00+00:00' }]
    vi.useFakeTimers({ toFake: ['Date'] })   // só a hora: o IndexedDB de mentira e o waitFor andam em relógios de verdade
    vi.setSystemTime('2026-12-01T10:00:00Z')
    abrir()
    fireEvent.click(await caixa('ovo'))
    expect(lista('A comprar')).toEqual(['ovo', 'arroz', 'leite'])
    fireEvent.click(await caixa('arroz'))
    vi.setSystemTime('2026-12-01T10:00:01Z')
    fireEvent.click(await caixa('leite'))
    expect(lista('Comprados')).toEqual(['leite', 'arroz'])
    await waitFor(async () => expect(await itensDaCopia()).toEqual(['ovo', 'leite', 'arroz']))
  })

  it('antes de a lista chegar, o campo não aceita texto, o lápis não abre a edição e nada é mandado nem enfileirado', async () => {
    servidor.mudo = true
    abrir()
    const campo = await screen.findByRole<HTMLInputElement>('textbox', { name: 'Novo item' })
    expect(campo.disabled).toBe(true)
    const lapis = screen.getByRole<HTMLButtonElement>('button', { name: 'Editar Mercado' })
    expect(lapis.disabled).toBe(true)
    fireEvent.click(lapis)
    expect(screen.queryByRole('form', { name: 'Editar Mercado' })).toBeNull()
    // Nem um envio que o navegador não deixaria fazer põe o item.
    fireEvent.change(campo, { target: { value: 'pão' } })
    fireEvent.submit(campo.closest('form') as HTMLFormElement)
    await new Promise(depois => setTimeout(depois, 50))
    expect(await naFila()).toEqual([])
    expect(servidor.mudancas).toEqual([])
  })

  it('no aparelho que não consegue guardar a fila, a limpeza vai direto e o desfazer é oferecido uma vez só, no toque', async () => {
    vi.spyOn(indexedDB, 'open').mockImplementation(() => { throw new DOMException('o navegador recusou', 'SecurityError') })
    servidor.itens = [item('leite', true)]
    let responder!: (resposta: Response) => void
    servidor.resposta = () => new Promise<Response>(ok => { responder = ok })
    abrir()
    await caixa('leite')
    fireEvent.click(screen.getByRole('button', { name: 'Limpar comprados' }))
    await waitFor(() => expect(servidor.mudancas.map(m => m.caminho)).toEqual(['/api/lista/limpar-comprados']))
    // Desfeita antes de o servidor responder à limpeza: a resposta não traz o aviso de volta.
    servidor.resposta = () => new Response(JSON.stringify({ devolvidos: 1 }))
    fireEvent.click(screen.getByRole('button', { name: 'Desfazer' }))
    expect(screen.queryByText(/para o histórico/)).toBeNull()
    responder(new Response(JSON.stringify({ limpos: ['id-leite'] })))
    await waitFor(() => expect(servidor.mudancas.map(m => m.caminho)).toEqual(['/api/lista/limpar-comprados', '/api/lista/desfazer-limpeza']))
    await caixa('leite')
    expect(screen.queryByText(/para o histórico/)).toBeNull()
  })

  it('limpar leva só os comprados que a pessoa via nesta lista e oferece desfazer no toque; desfeita, eles voltam', async () => {
    servidor.itens = [item('pão'), item('leite', true), item('ovo', true), { ...item('pilha', true, 'd'), comprado_em: '2026-11-23T11:00:00+00:00' }]
    abrir()
    await caixa('leite')
    fireEvent.click(screen.getByRole('button', { name: 'Limpar comprados' }))
    expect(screen.queryByRole('list', { name: 'Comprados' })).toBeNull()
    expect(screen.getByText('2 itens foram para o histórico')).toBeTruthy()
    await waitFor(async () => expect(await naFila()).toEqual([{
      metodo: 'POST', rota: 'api/lista/limpar-comprados', corpo: { lista_id: 'm', ids: ['id-leite', 'id-ovo'] }, descricao: 'Limpar os comprados de Mercado',
    }]))
    await waitFor(async () => expect(await itensDaCopia()).toEqual(['pão', 'pilha']))

    fireEvent.click(screen.getByRole('button', { name: 'Desfazer' }))
    expect(lista('Comprados')).toEqual(['leite', 'ovo'])
    await waitFor(async () => expect((await naFila())[1]).toEqual({
      metodo: 'POST', rota: 'api/lista/desfazer-limpeza', corpo: { ids: ['id-leite', 'id-ovo'] }, descricao: 'Devolver a Mercado os comprados limpos',
    }))
    await waitFor(async () => expect(await itensDaCopia()).toEqual(['pão', 'leite', 'ovo', 'pilha']))   // na ordem do servidor
  })

  it('desfazer a limpeza que o servidor recusou, com os itens já de volta na tela, não os põe duas vezes', async () => {
    servidor.itens = [item('leite', true)]
    servidor.resposta = () => new Response(JSON.stringify({ detail: 'lista não encontrada' }), { status: 404 })
    abrir()
    await caixa('leite')
    fireEvent.click(screen.getByRole('button', { name: 'Limpar comprados' }))
    await waitFor(async () => expect(await itensDaCopia()).toEqual([]))
    // A fila sai, o servidor recusa a limpeza, e a tela relê dele com o aviso de desfazer ainda na tela.
    await enviar(eu)
    await caixa('leite')
    fireEvent.click(screen.getByRole('button', { name: 'Desfazer' }))
    expect(screen.getAllByRole('checkbox', { name: 'leite' })).toHaveLength(1)
  })

  it('a edição no alto: o nome novo aparece no toque e a edição fecha, a lista vazia apagada volta ao índice, e as duas mudanças ficam na fila', async () => {
    const aoVoltar = vi.fn()
    render(<Lista aberta eu={eu} lista={MERCADO} aoVoltar={aoVoltar} />)
    await screen.findByText('A lista está vazia.')
    await waitFor(async () => expect(await itensDaCopia()).toEqual([]))
    servidor.rede = false

    fireEvent.click(screen.getByRole('button', { name: 'Editar Mercado' }))
    const edicao = screen.getByRole('form', { name: 'Editar Mercado' })
    fireEvent.change(within(edicao).getByRole('textbox', { name: 'Nome da lista' }), { target: { value: 'Feira' } })
    fireEvent.click(within(edicao).getByRole('button', { name: 'Salvar' }))
    expect(screen.getByRole('heading', { name: 'Feira' })).toBeTruthy()
    await waitFor(() => expect(screen.queryByRole('form')).toBeNull())   // fecha com a mudança na fila

    fireEvent.click(screen.getByRole('button', { name: 'Editar Feira' }))
    expect(aoVoltar).not.toHaveBeenCalled()
    fireEvent.click(screen.getByRole('button', { name: 'Apagar lista' }))
    // Volta ao índice com a mudança já na fila e na cópia: é de lá que o índice lê.
    await waitFor(() => expect(aoVoltar).toHaveBeenCalledTimes(1))
    expect((await naFila()).map(m => m.descricao)).toEqual(['Chamar de Feira a lista Mercado', 'Apagar a lista Feira'])
    expect((await guardaDe(eu.id).ler(PARTES.listas.chave, PARTES.listas.versao))?.valor).toEqual([])

    await waitFor(async () => expect(await naFila()).toEqual([
      { metodo: 'PATCH', rota: 'api/lista/listas/m', corpo: { nome: 'Feira' }, descricao: 'Chamar de Feira a lista Mercado' },
      { metodo: 'DELETE', rota: 'api/lista/listas/m', corpo: undefined, descricao: 'Apagar a lista Feira' },
    ]))
    // A cópia das listas, a mesma do índice, fica sem ela.
    await waitFor(async () => expect((await guardaDe(eu.id).ler(PARTES.listas.chave, PARTES.listas.versao))?.valor).toEqual([]))
    expect(servidor.mudancas).toEqual([])
  })
})

describe('a tela de uma lista no Safari do iPhone sem o ninho instalado', () => {
  beforeEach(() => {
    Object.defineProperty(navigator, 'standalone', { value: false, configurable: true })
  })

  it('acrescentar vai direto ao servidor, com o id feito no aparelho; recusado, o texto volta ao campo', async () => {
    servidor.resposta = () => new Response(JSON.stringify({ detail: 'o item não pode ser vazio' }), { status: 422 })
    abrir()
    const campo = await screen.findByRole('textbox', { name: 'Novo item' })
    await screen.findByText('A lista está vazia.')
    fireEvent.change(campo, { target: { value: 'pão' } })
    fireEvent.click(screen.getByRole('button', { name: 'Adicionar' }))
    expect(lista('A comprar')).toEqual(['pão'])

    await waitFor(() => expect(screen.getByRole('alert').textContent).toBe('o item não pode ser vazio'))
    expect(servidor.mudancas).toEqual([{ metodo: 'POST', caminho: '/api/lista/itens', corpo: { id: expect.stringMatching(/^[0-9a-f]{32}$/), texto: 'pão', lista_id: 'm' } }])
    await waitFor(() => expect((campo as HTMLInputElement).value).toBe('pão'))
    await screen.findByText('A lista está vazia.')   // a releitura desfez o que o toque mostrou
  })

  it('limpar vai direto ao servidor com os ids vistos, e o desfazer só é oferecido quando ele responde, com os que limpou', async () => {
    servidor.itens = [item('leite', true), item('ovo', true)]
    servidor.resposta = () => {
      servidor.itens = [item('ovo', true)]
      return new Response(JSON.stringify({ limpos: ['id-leite'] }))
    }
    abrir()
    await caixa('leite')
    fireEvent.click(screen.getByRole('button', { name: 'Limpar comprados' }))
    expect(screen.queryByText(/para o histórico/)).toBeNull()
    await screen.findByText('1 item foi para o histórico')
    expect(servidor.mudancas).toEqual([{ metodo: 'POST', caminho: '/api/lista/limpar-comprados', corpo: { lista_id: 'm', ids: ['id-leite', 'id-ovo'] } }])

    servidor.resposta = () => new Response(JSON.stringify({ devolvidos: 1 }))
    fireEvent.click(screen.getByRole('button', { name: 'Desfazer' }))
    await waitFor(() => expect(servidor.mudancas[1]).toEqual({ metodo: 'POST', caminho: '/api/lista/desfazer-limpeza', corpo: { ids: ['id-leite'] } }))
  })

  it('a edição no alto vai direto ao servidor: recusado o apagar, a tela fica na lista com o aviso; salvo o nome, só então a edição fecha', async () => {
    const aoVoltar = vi.fn()
    render(<Lista aberta eu={eu} lista={MERCADO} aoVoltar={aoVoltar} />)
    await screen.findByText('A lista está vazia.')
    servidor.resposta = () => new Response(JSON.stringify({ detail: 'a lista tem itens: só uma lista vazia se apaga' }), { status: 422 })
    fireEvent.click(screen.getByRole('button', { name: 'Editar Mercado' }))
    fireEvent.click(screen.getByRole('button', { name: 'Apagar lista' }))
    await waitFor(() => expect(screen.getByRole('alert').textContent).toBe('a lista tem itens: só uma lista vazia se apaga'))
    expect(aoVoltar).not.toHaveBeenCalled()

    let responder = (_resposta: Response) => {}
    servidor.resposta = () => new Promise<Response>(feito => { responder = feito })
    const edicao = screen.getByRole('form', { name: 'Editar Mercado' })
    fireEvent.change(within(edicao).getByRole('textbox', { name: 'Nome da lista' }), { target: { value: 'Feira' } })
    await waitFor(() => expect(within(edicao).getByRole('button', { name: 'Salvar' }).hasAttribute('disabled')).toBe(false))
    fireEvent.click(within(edicao).getByRole('button', { name: 'Salvar' }))
    await waitFor(() => expect(servidor.mudancas[1]).toEqual({ metodo: 'PATCH', caminho: '/api/lista/listas/m', corpo: { nome: 'Feira' } }))
    expect(screen.getByRole('form', { name: 'Editar Feira' })).toBeTruthy()   // o nome novo já aparece; a edição espera o servidor
    responder(new Response(null, { status: 204 }))
    await waitFor(() => expect(screen.queryByRole('form')).toBeNull())
    expect(await pendentes(eu.id)).toEqual([])
  })
})
