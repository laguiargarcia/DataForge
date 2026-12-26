// @vitest-environment jsdom
import 'fake-indexeddb/auto'
import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { PARTES, type Comprado, type Item, type Lista as ListaDeCompras } from './api'
import { Indice } from './Indice'
import type { Eu } from '../eu'
import { guardaDe } from '../guarda/copia'
import { enviar, pendentes, recusadas } from '../guarda/fila'

// O índice de Compras com a cópia e a fila (df-4x4ht.12). Ninguém liga o envio aqui (quem liga é a casca): o que a
// tela põe na fila fica lá até o teste a mandar.

const lista = (id: string, nome: string): ListaDeCompras => ({ id, nome, icone: '🛒', cor: '#addcaa', fixada: false, arquivada: false })
const item = (texto: string, lista_id: string): Item => ({
  id: `id-${texto}`, texto, comprado: false, adicionado_por: 'Bia', criado_em: '2026-11-24T10:00:00+00:00', comprado_em: null, lista_id,
})

type Pedido = { metodo: string; caminho: string; corpo: unknown }
// O servidor de mentira: se há rede, o que ele tem, o que responde a uma mudança (o padrão: 204) e as que recebeu.
const servidor = {
  rede: true, listas: [] as ListaDeCompras[], itens: [] as Item[],
  resposta: (_pedido: Pedido): Response => new Response(null, { status: 204 }), mudancas: [] as Pedido[],
}
const LEITURAS: Record<string, () => unknown> = {
  '/api/lista/itens': () => ({ itens: servidor.itens }),
  '/api/lista/listas': () => ({ listas: servidor.listas }),
  '/api/lista/historico': () => ({ itens: [] as Comprado[] }),
  '/api/lista/carimbo': () => ({ carimbo: 'a' }),
  '/api/eu': () => eu,
}
// Cada teste com uma pessoa nova: o banco de cada uma é um aparelho vazio.
let pessoas = 0
let eu: Eu

beforeEach(() => {
  Object.assign(servidor, {
    rede: true, listas: [lista('m', 'Mercado'), lista('d', 'Diversos')], itens: [item('leite', 'm')],
    resposta: () => new Response(null, { status: 204 }), mudancas: [],
  })
  eu = { id: `indice${++pessoas}`, nome: 'Ana', modulos: ['lista'], admin: false }
  vi.stubGlobal('fetch', vi.fn(async (caminho: string, opcoes?: RequestInit) => {
    if (!servidor.rede) throw new TypeError('Failed to fetch')
    const metodo = opcoes?.method ?? 'GET'
    if (metodo === 'GET') return new Response(JSON.stringify(LEITURAS[caminho]()))
    const pedido = { metodo, caminho, corpo: typeof opcoes?.body === 'string' ? JSON.parse(opcoes.body) : undefined }
    servidor.mudancas.push(pedido)
    return servidor.resposta(pedido)
  }))
  window.scrollTo = () => undefined
  Element.prototype.scrollIntoView = () => undefined
})

afterEach(() => {
  cleanup()
  vi.restoreAllMocks()
  vi.unstubAllGlobals()
  Reflect.deleteProperty(navigator, 'standalone')
})

const recusa = (detail: string) => new Response(JSON.stringify({ detail }), { status: 422 })
const linha = (nome: string) => screen.findByRole('button', { name: nome })
// Os nomes das listas de uma seção, na ordem: o botão de cada linha, sem os da edição aberta nela.
const nomesDe = (rotulo: string) =>
  Array.from(screen.getByRole('list', { name: rotulo }).querySelectorAll(':scope > li > button'), b => b.getAttribute('aria-label'))
// O que a fila da pessoa tem, sem o que a fila põe (o op_id, de quem é e a hora).
const naFila = async () => (await pendentes(eu.id)).map(({ metodo, rota, corpo, descricao }) => ({ metodo, rota, corpo, descricao }))
const listasDaCopia = async () => (await guardaDe(eu.id).ler<ListaDeCompras[]>(PARTES.listas.chave, PARTES.listas.versao))?.valor

/** Abre o índice e espera a cópia do que ele leu: é sobre ela que uma mudança da fila se refaz. */
async function abrirIndice() {
  render(<Indice aberta eu={eu} />)
  await linha('Mercado')
  await waitFor(async () => expect(await listasDaCopia()).toHaveLength(servidor.listas.length))
}

/** Segura o dedo na linha da lista até a edição dela abrir. */
async function editar(nome: string) {
  fireEvent.pointerDown(await linha(nome))
  return screen.findByRole('form', { name: `Editar ${nome}` })
}

function criar(nome: string) {
  fireEvent.click(screen.getByRole('button', { name: '+ Nova lista' }))
  const nova = screen.getByRole('form', { name: 'Nova lista' })
  fireEvent.change(within(nova).getByRole('textbox', { name: 'Nome da lista' }), { target: { value: nome } })
  fireEvent.click(within(nova).getByRole('button', { name: 'Criar lista' }))
}

describe('o índice de Compras sem rede', () => {
  it('a lista nova entra no fim no toque, com o id feito no aparelho, o formulário fecha, e ela abre e recebe um item', async () => {
    // O aparelho só abriu o índice com rede, nunca uma lista: o índice guarda também o histórico, que a tela de uma
    // lista mostra.
    await abrirIndice()
    servidor.rede = false

    criar(' Farmácia ')
    expect(nomesDe('Todas')).toEqual(['Mercado', 'Diversos', 'Farmácia'])
    await waitFor(() => expect(screen.queryByRole('form', { name: 'Nova lista' })).toBeNull())   // fecha com ela na fila
    await waitFor(async () => expect(await pendentes(eu.id)).toHaveLength(1))
    const [posta] = await pendentes(eu.id)
    const { id } = posta.corpo as { id: string }
    expect(id).toMatch(/^[0-9a-f]{32}$/)
    expect(posta).toMatchObject({
      metodo: 'POST', rota: 'api/lista/listas', corpo: { id, nome: 'Farmácia', icone: '🛒', cor: expect.stringMatching(/^#/) },
      descricao: 'Criar a lista Farmácia', op_id: id,
    })
    expect(Object.keys(posta.corpo as object).sort()).toEqual(['cor', 'icone', 'id', 'nome'])
    await waitFor(async () => expect((await listasDaCopia())?.map(l => l.id)).toEqual(['m', 'd', id]))

    fireEvent.click(await linha('Farmácia'))
    expect(await screen.findByRole('heading', { name: 'Farmácia' })).toBeTruthy()
    const campo = screen.getByRole('textbox', { name: 'Novo item' })
    await waitFor(() => expect((campo as HTMLInputElement).disabled).toBe(false))
    fireEvent.change(campo, { target: { value: 'dipirona' } })
    fireEvent.click(screen.getByRole('button', { name: 'Adicionar' }))
    expect(await screen.findByRole('checkbox', { name: 'dipirona' })).toBeTruthy()
    await waitFor(async () => expect((await naFila()).map(m => m.descricao)).toEqual(['Criar a lista Farmácia', 'Acrescentar dipirona']))
    expect((await pendentes(eu.id))[1].corpo).toMatchObject({ texto: 'dipirona', lista_id: id })

    // De volta ao índice, ainda sem rede, a lista nova conta o item dela.
    fireEvent.click(screen.getByRole('button', { name: 'Voltar para as listas' }))
    await waitFor(async () => expect((await linha('Farmácia')).getAttribute('aria-describedby')).toBeTruthy())
    await waitFor(async () => {
      const descricao = document.getElementById((await linha('Farmácia')).getAttribute('aria-describedby')!)
      expect(descricao?.textContent).toBe('1 em aberto')
    })
    expect(servidor.mudancas).toEqual([])
    expect(screen.queryByRole('alert')).toBeNull()
  })

  it('fixar, renomear e arquivar pelo índice aparecem no toque, e cada mudança leva só o campo mudado', async () => {
    await abrirIndice()
    servidor.rede = false

    fireEvent.click(within(await editar('Diversos')).getByRole('button', { name: 'Fixar no alto' }))
    expect(nomesDe('Fixadas')).toEqual(['Diversos'])
    expect(nomesDe('Outras')).toEqual(['Mercado'])

    const edicao = await editar('Mercado')
    fireEvent.change(within(edicao).getByRole('textbox', { name: 'Nome da lista' }), { target: { value: 'Feira' } })
    fireEvent.click(within(edicao).getByRole('button', { name: 'Salvar' }))
    expect(nomesDe('Outras')).toEqual(['Feira'])

    fireEvent.click(within(screen.getByRole('form', { name: 'Editar Feira' })).getByRole('button', { name: 'Arquivar' }))
    expect(screen.getByText('Arquivadas (1)')).toBeTruthy()
    expect(screen.queryByRole('list', { name: 'Outras' })).toBeNull()

    await waitFor(async () => expect(await naFila()).toEqual([
      { metodo: 'PATCH', rota: 'api/lista/listas/d', corpo: { fixada: true }, descricao: 'Fixar a lista Diversos' },
      { metodo: 'PATCH', rota: 'api/lista/listas/m', corpo: { nome: 'Feira' }, descricao: 'Chamar de Feira a lista Mercado' },
      { metodo: 'PATCH', rota: 'api/lista/listas/m', corpo: { arquivada: true }, descricao: 'Arquivar a lista Feira' },
    ]))
    // A cópia tem as três: a página recarregada sem rede as mostra.
    await waitFor(async () => expect(await listasDaCopia()).toEqual([
      { ...lista('m', 'Feira'), arquivada: true }, { ...lista('d', 'Diversos'), fixada: true },
    ]))
    expect(servidor.mudancas).toEqual([])
  })

  it('apagada pelo alto da tela dela, a lista vazia não está no índice a que a tela volta, nem depois', async () => {
    await abrirIndice()
    servidor.rede = false
    fireEvent.click(await linha('Diversos'))
    await screen.findByText('A lista está vazia.')
    fireEvent.click(screen.getByRole('button', { name: 'Editar Diversos' }))
    fireEvent.click(screen.getByRole('button', { name: 'Apagar lista' }))

    await waitFor(() => expect(screen.queryByRole('button', { name: 'Voltar para as listas' })).toBeNull())
    await waitFor(() => expect(nomesDe('Todas')).toEqual(['Mercado']))
    expect(await naFila()).toEqual([{ metodo: 'DELETE', rota: 'api/lista/listas/d', corpo: undefined, descricao: 'Apagar a lista Diversos' }])
    // A leitura que o índice faz ao voltar já terminou, da cópia: a lista não reaparece.
    await new Promise(passou => setTimeout(passou, 200))
    expect(nomesDe('Todas')).toEqual(['Mercado'])
    expect(screen.queryByRole('alert')).toBeNull()
  })

  it('apagar some com a lista no toque e espera na fila; recusada pelo servidor, a lista volta e a recusa fica guardada', async () => {
    await abrirIndice()
    servidor.rede = false
    fireEvent.click(within(await editar('Diversos')).getByRole('button', { name: 'Apagar lista' }))
    expect(nomesDe('Todas')).toEqual(['Mercado'])
    await waitFor(async () => expect(await naFila()).toEqual([
      { metodo: 'DELETE', rota: 'api/lista/listas/d', corpo: undefined, descricao: 'Apagar a lista Diversos' },
    ]))
    await waitFor(async () => expect((await listasDaCopia())?.map(l => l.id)).toEqual(['m']))

    // A outra pessoa pôs um item na lista antes de a rede voltar.
    servidor.itens = [item('leite', 'm'), item('pilha', 'd')]
    servidor.resposta = () => recusa('a lista tem itens: só uma lista vazia se apaga')
    servidor.rede = true
    await enviar(eu)

    await waitFor(() => expect(nomesDe('Todas')).toEqual(['Mercado', 'Diversos']))
    expect(await recusadas(eu.id)).toMatchObject([
      { descricao: 'Apagar a lista Diversos', status: 422, mensagem: 'a lista tem itens: só uma lista vazia se apaga' },
    ])
    expect(await pendentes(eu.id)).toEqual([])
  })
})

describe('o índice de Compras no navegador que não guarda', () => {
  beforeEach(() => {
    Object.defineProperty(navigator, 'standalone', { value: false, configurable: true })
  })

  it('criar vai direto ao servidor, com o id feito no aparelho: recusada, o formulário fica aberto com o aviso; criada, fecha', async () => {
    render(<Indice aberta eu={eu} />)
    await linha('Mercado')
    servidor.resposta = () => recusa('o nome é obrigatório')
    criar('Farmácia')
    expect((await screen.findByRole('alert')).textContent).toContain('o nome é obrigatório')
    expect(screen.getByRole('form', { name: 'Nova lista' })).toBeTruthy()
    expect(screen.queryByRole('button', { name: 'Farmácia' })).toBeNull()

    servidor.resposta = ({ corpo }) => {
      const criada = { ...lista('', ''), ...(corpo as object) }
      servidor.listas = [...servidor.listas, criada]
      return new Response(JSON.stringify(criada), { status: 201 })
    }
    fireEvent.click(screen.getByRole('button', { name: 'Criar lista' }))
    await waitFor(() => expect(screen.queryByRole('form', { name: 'Nova lista' })).toBeNull())
    expect(await linha('Farmácia')).toBeTruthy()
    expect(servidor.mudancas.map(m => [m.metodo, m.caminho])).toEqual([['POST', '/api/lista/listas'], ['POST', '/api/lista/listas']])
    expect((servidor.mudancas[1].corpo as { id: string }).id).toMatch(/^[0-9a-f]{32}$/)
    expect(await pendentes(eu.id)).toEqual([])
  })

  it('fixar e apagar vão direto ao servidor, só com o que mudou', async () => {
    render(<Indice aberta eu={eu} />)
    await linha('Mercado')
    fireEvent.click(within(await editar('Diversos')).getByRole('button', { name: 'Fixar no alto' }))
    await waitFor(() => expect(servidor.mudancas).toEqual([{ metodo: 'PATCH', caminho: '/api/lista/listas/d', corpo: { fixada: true } }]))
    await waitFor(() => expect(screen.getByRole('button', { name: 'Diversos' }).hasAttribute('disabled')).toBe(false))
    fireEvent.click(within(await editar('Diversos')).getByRole('button', { name: 'Apagar lista' }))
    await waitFor(() => expect(servidor.mudancas[1]).toEqual({ metodo: 'DELETE', caminho: '/api/lista/listas/d', corpo: undefined }))
    expect(await pendentes(eu.id)).toEqual([])
  })
})
