// @vitest-environment jsdom
import 'fake-indexeddb/auto'
import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { PARTES, type Desejo, type Lista } from './api'
import { Listas } from './Listas'
import type { Eu } from '../eu'
import { guardaDe } from '../guarda/copia'
import { enviar, pendentes, recusadas } from '../guarda/fila'

// O índice de Desejos com a cópia e a fila (df-4x4ht.14). Ninguém liga o envio aqui (quem liga é a casca): o que a
// tela põe na fila fica lá até o teste a mandar.

const lista = (id: string, nome: string, dono: string | null): Lista =>
  ({ id, nome, icone: '🎁', cor: '#addcaa', dono, escondida_de: null, fixada: false, arquivada: false })
const desejo = (titulo: string, lista_id: string): Desejo => ({
  id: `id-${titulo}`, titulo, lista_id, adicionado_por: 'ana', realizado: false, realizado_em: null,
  criado_em: '2026-11-24T10:00:00+00:00', anotacoes: [], presente: null, prioridade: null,
})

type Pedido = { metodo: string; caminho: string; corpo: unknown }
// O servidor de mentira: se há rede, o que ele tem, o que responde a uma mudança (o padrão: 204) e as que recebeu.
const servidor = {
  rede: true, mudo: false, listas: [] as Lista[], desejos: [] as Desejo[],
  resposta: (_pedido: Pedido): Response => new Response(null, { status: 204 }), mudancas: [] as Pedido[],
}
// Cada teste com uma pessoa nova: o banco de cada uma é um aparelho vazio.
let pessoas = 0
let eu: Eu
const casa = () => [{ id: eu.id, nome: 'ana' }, { id: 'id-beto', nome: 'beto' }, { id: 'id-caio', nome: 'caio' }]
const LEITURAS: Record<string, () => unknown> = {
  '/api/desejos': () => ({ desejos: servidor.desejos }),
  '/api/desejos/listas': () => ({ listas: servidor.listas }),
  '/api/pessoas': () => ({ pessoas: casa() }),
  '/api/eu': () => eu,
}

beforeEach(() => {
  eu = { id: `desejos${++pessoas}`, nome: 'ana', modulos: ['desejos'], admin: false }
  Object.assign(servidor, {
    rede: true, mudo: false, listas: [lista('v', 'Viagens', eu.id), lista('s', 'Sonhos', eu.id), lista('l', 'Livros', 'id-beto')],
    desejos: [desejo('violão', 'v')], resposta: () => new Response(null, { status: 204 }), mudancas: [],
  })
  vi.stubGlobal('fetch', vi.fn(async (caminho: string, opcoes?: RequestInit) => {
    if (!servidor.rede) throw new TypeError('Failed to fetch')
    if (servidor.mudo) return new Promise<Response>(() => undefined)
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
const listasDaCopia = async () => (await guardaDe(eu.id).ler<Lista[]>(PARTES.listas.chave, PARTES.listas.versao))?.valor
const descricaoDe = async (nome: string) => document.getElementById((await linha(nome)).getAttribute('aria-describedby')!)?.textContent

/** Abre o índice e espera a cópia do que ele leu: é sobre ela que uma mudança da fila se refaz. */
async function abrirIndice() {
  render(<Listas aberta eu={eu} />)
  await linha('Viagens')
  await waitFor(async () => expect(await listasDaCopia()).toHaveLength(servidor.listas.length))
}

/** Segura o dedo na linha da lista até a edição dela abrir. */
async function editar(nome: string) {
  fireEvent.pointerDown(await linha(nome))
  return screen.findByRole('form', { name: `Editar ${nome}` })
}

/** Preenche a lista nova: o nome e, quando dados, o dono e de quem fica escondida (os nomes das opções). */
function criar(nome: string, dono?: string, escondida?: string) {
  fireEvent.click(screen.getByRole('button', { name: '+ Nova lista' }))
  const nova = screen.getByRole('form', { name: 'Nova lista' })
  fireEvent.change(within(nova).getByRole('textbox', { name: 'Nome da lista' }), { target: { value: nome } })
  const escolher = (rotulo: string, opcao: string) => {
    const campo = within(nova).getByRole('combobox', { name: rotulo })
    fireEvent.change(campo, { target: { value: within(campo).getByRole<HTMLOptionElement>('option', { name: opcao }).value } })
  }
  // De quem se esconde vai antes do dono: a escolha que o dono novo não permite não é mandada.
  if (escondida) escolher('Escondida de', escondida)
  if (dono) escolher('De quem', dono)
  fireEvent.click(within(nova).getByRole('button', { name: 'Criar lista' }))
}

describe('o índice de Desejos sem rede', () => {
  it('a lista nova entra no fim do grupo do dono no toque, com o id feito no aparelho, o dono e de quem fica escondida; o formulário fecha, e ela abre e recebe um desejo', async () => {
    await abrirIndice()
    servidor.rede = false

    criar(' Filmes ', 'ana', 'beto')
    expect(nomesDe('De ana')).toEqual(['Viagens', 'Sonhos', 'Filmes'])
    await waitFor(() => expect(screen.queryByRole('form', { name: 'Nova lista' })).toBeNull())   // fecha com ela na fila
    await waitFor(async () => expect(await pendentes(eu.id)).toHaveLength(1))
    const [posta] = await pendentes(eu.id)
    const { id } = posta.corpo as { id: string }
    expect(id).toMatch(/^[0-9a-f]{32}$/)
    expect(posta).toMatchObject({
      metodo: 'POST', rota: 'api/desejos/listas', descricao: 'Criar a lista Filmes', op_id: id,
      corpo: { id, nome: 'Filmes', icone: '🎁', cor: expect.stringMatching(/^#/), dono: eu.id, escondida_de: 'id-beto' },
    })
    expect(Object.keys(posta.corpo as object).sort()).toEqual(['cor', 'dono', 'escondida_de', 'icone', 'id', 'nome'])
    await waitFor(async () => expect((await listasDaCopia())?.map(l => l.id)).toEqual(['v', 's', 'l', id]))
    expect(await descricaoDe('Filmes')).toBe('sem beto0 em aberto')

    fireEvent.click(await linha('Filmes'))
    expect(await screen.findByRole('heading', { name: 'Filmes' })).toBeTruthy()
    const campo = screen.getByRole('textbox', { name: 'Novo item' })
    await waitFor(() => expect((campo as HTMLInputElement).disabled).toBe(false))
    fireEvent.change(campo, { target: { value: 'Amélie' } })
    fireEvent.click(screen.getByRole('button', { name: 'Adicionar' }))
    expect(await within(screen.getByRole('list', { name: 'Abertos' })).findByText('Amélie')).toBeTruthy()
    await waitFor(async () => expect((await naFila()).map(m => m.descricao)).toEqual(['Criar a lista Filmes', 'Acrescentar Amélie']))
    expect((await pendentes(eu.id))[1].corpo).toMatchObject({ titulo: 'Amélie', lista_id: id })

    // De volta ao índice, ainda sem rede, a lista nova conta o desejo dela.
    fireEvent.click(screen.getByRole('button', { name: 'Voltar para as listas' }))
    await waitFor(async () => expect(await descricaoDe('Filmes')).toBe('sem beto1 em aberto'))
    expect(servidor.mudancas).toEqual([])
    expect(screen.queryByRole('alert')).toBeNull()
  })

  it('dois toques seguidos em "Criar lista" criam uma lista só: o formulário ainda está na tela enquanto a fila guarda', async () => {
    await abrirIndice()
    servidor.rede = false
    criar('Filmes')
    fireEvent.click(screen.getByRole('button', { name: 'Criar lista' }))
    await waitFor(() => expect(screen.queryByRole('form', { name: 'Nova lista' })).toBeNull())
    expect(nomesDe('De ana')).toEqual(['Viagens', 'Sonhos', 'Filmes'])
    await new Promise(passou => setTimeout(passou, 50))
    expect((await naFila()).map(m => m.descricao)).toEqual(['Criar a lista Filmes'])
  })

  it('a lista dos dois não leva de quem esconder; a de outra pessoa entra no grupo dela, e não se esconde da dona', async () => {
    await abrirIndice()
    servidor.rede = false
    criar('Casa', 'Nós dois', 'caio')
    expect(nomesDe('Dos dois')).toEqual(['Casa'])
    await waitFor(() => expect(screen.queryByRole('form', { name: 'Nova lista' })).toBeNull())
    criar('Discos', 'beto', 'beto')
    expect(nomesDe('De beto')).toEqual(['Livros', 'Discos'])
    await waitFor(() => expect(screen.queryByRole('form', { name: 'Nova lista' })).toBeNull())
    criar('Fitas', 'beto', 'caio')
    expect(await descricaoDe('Fitas')).toBe('sem caio0 em aberto')
    await waitFor(async () => expect((await naFila()).map(m => m.corpo)).toMatchObject([
      { nome: 'Casa', dono: null, escondida_de: null }, { nome: 'Discos', dono: 'id-beto', escondida_de: null },
      { nome: 'Fitas', dono: 'id-beto', escondida_de: 'id-caio' },
    ]))
  })

  it('fixar, renomear e arquivar pelo índice aparecem no toque, e cada mudança leva só o campo mudado', async () => {
    await abrirIndice()
    servidor.rede = false

    fireEvent.click(within(await editar('Sonhos')).getByRole('button', { name: 'Fixar no alto' }))
    expect(nomesDe('Fixadas')).toEqual(['Sonhos · ana'])
    expect(nomesDe('De ana')).toEqual(['Viagens'])

    const edicao = await editar('Viagens')
    fireEvent.change(within(edicao).getByRole('textbox', { name: 'Nome da lista' }), { target: { value: 'Passeios' } })
    fireEvent.click(within(edicao).getByRole('button', { name: 'Salvar' }))
    expect(nomesDe('De ana')).toEqual(['Passeios'])

    fireEvent.click(within(screen.getByRole('form', { name: 'Editar Passeios' })).getByRole('button', { name: 'Arquivar' }))
    expect(screen.getByText('Arquivadas (1)')).toBeTruthy()
    expect(screen.queryByRole('list', { name: 'De ana' })).toBeNull()

    await waitFor(async () => expect(await naFila()).toEqual([
      { metodo: 'PATCH', rota: 'api/desejos/listas/s', corpo: { fixada: true }, descricao: 'Fixar a lista Sonhos' },
      { metodo: 'PATCH', rota: 'api/desejos/listas/v', corpo: { nome: 'Passeios' }, descricao: 'Chamar de Passeios a lista Viagens' },
      { metodo: 'PATCH', rota: 'api/desejos/listas/v', corpo: { arquivada: true }, descricao: 'Arquivar a lista Passeios' },
    ]))
    // A cópia tem as três: a página recarregada sem rede as mostra.
    await waitFor(async () => expect(await listasDaCopia()).toEqual([
      { ...lista('v', 'Passeios', eu.id), arquivada: true }, { ...lista('s', 'Sonhos', eu.id), fixada: true }, lista('l', 'Livros', 'id-beto'),
    ]))
    expect(servidor.mudancas).toEqual([])
  })

  it('pelo alto da tela da lista: o nome novo aparece e a edição fecha; apagada, a lista vazia não está no índice a que a tela volta, nem depois', async () => {
    await abrirIndice()
    servidor.rede = false
    fireEvent.click(await linha('Sonhos'))
    await screen.findByText('Nenhum item aqui ainda.')
    fireEvent.click(screen.getByRole('button', { name: 'Editar Sonhos' }))
    const edicao = screen.getByRole('form', { name: 'Editar Sonhos' })
    fireEvent.change(within(edicao).getByRole('textbox', { name: 'Nome da lista' }), { target: { value: 'Planos' } })
    fireEvent.click(within(edicao).getByRole('button', { name: 'Salvar' }))
    expect(await screen.findByRole('heading', { name: 'Planos' })).toBeTruthy()
    await waitFor(() => expect(screen.queryByRole('form', { name: /^Editar / })).toBeNull())

    fireEvent.click(screen.getByRole('button', { name: 'Editar Planos' }))
    fireEvent.click(screen.getByRole('button', { name: 'Apagar lista' }))
    await waitFor(() => expect(screen.queryByRole('button', { name: 'Voltar para as listas' })).toBeNull())
    await waitFor(() => expect(nomesDe('De ana')).toEqual(['Viagens']))
    expect(await naFila()).toEqual([
      { metodo: 'PATCH', rota: 'api/desejos/listas/s', corpo: { nome: 'Planos' }, descricao: 'Chamar de Planos a lista Sonhos' },
      { metodo: 'DELETE', rota: 'api/desejos/listas/s', corpo: undefined, descricao: 'Apagar a lista Planos' },
    ])
    // A leitura que o índice faz ao voltar já terminou, da cópia: a lista não reaparece.
    await new Promise(passou => setTimeout(passou, 200))
    expect(nomesDe('De ana')).toEqual(['Viagens'])
    expect(screen.queryByRole('alert')).toBeNull()
  })

  it('antes de a lista chegar, o lápis da tela dela não abre a edição', async () => {
    await abrirIndice()
    servidor.mudo = true   // a tela da lista pede e o servidor não responde: ela ainda não tem o que mostrar
    fireEvent.click(await linha('Sonhos'))
    const lapis = await screen.findByRole<HTMLButtonElement>('button', { name: 'Editar Sonhos' })
    expect(lapis.disabled).toBe(true)
  })

  it('apagar some com a lista no toque e espera na fila; recusada pelo servidor, a lista volta e a recusa fica guardada', async () => {
    await abrirIndice()
    servidor.rede = false
    fireEvent.click(within(await editar('Sonhos')).getByRole('button', { name: 'Apagar lista' }))
    expect(nomesDe('De ana')).toEqual(['Viagens'])
    await waitFor(async () => expect(await naFila()).toEqual([
      { metodo: 'DELETE', rota: 'api/desejos/listas/s', corpo: undefined, descricao: 'Apagar a lista Sonhos' },
    ]))
    await waitFor(async () => expect((await listasDaCopia())?.map(l => l.id)).toEqual(['v', 'l']))

    // A outra pessoa pôs um desejo na lista antes de a rede voltar.
    servidor.desejos = [desejo('violão', 'v'), desejo('rede', 's')]
    servidor.resposta = () => recusa('a lista tem itens: só uma lista vazia se apaga')
    servidor.rede = true
    await enviar(eu)

    await waitFor(() => expect(nomesDe('De ana')).toEqual(['Viagens', 'Sonhos']))
    expect(await recusadas(eu.id)).toMatchObject([
      { descricao: 'Apagar a lista Sonhos', status: 422, mensagem: 'a lista tem itens: só uma lista vazia se apaga' },
    ])
    expect(await pendentes(eu.id)).toEqual([])
  })
})

describe('o índice de Desejos no navegador que não guarda', () => {
  beforeEach(() => {
    Object.defineProperty(navigator, 'standalone', { value: false, configurable: true })
  })

  it('criar vai direto ao servidor, com o id feito no aparelho: recusada, o formulário fica aberto com o aviso; criada, fecha', async () => {
    render(<Listas aberta eu={eu} />)
    await linha('Viagens')
    servidor.resposta = () => recusa('o nome é obrigatório')
    criar('Filmes')
    expect((await screen.findByRole('alert')).textContent).toContain('o nome é obrigatório')
    expect(screen.getByRole('form', { name: 'Nova lista' })).toBeTruthy()
    expect(screen.queryByRole('button', { name: 'Filmes' })).toBeNull()

    servidor.resposta = ({ corpo }) => {
      const criada = { ...lista('', '', null), ...(corpo as object) }
      servidor.listas = [...servidor.listas, criada]
      return new Response(JSON.stringify(criada), { status: 201 })
    }
    fireEvent.click(screen.getByRole('button', { name: 'Criar lista' }))
    await waitFor(() => expect(screen.queryByRole('form', { name: 'Nova lista' })).toBeNull())
    expect(await linha('Filmes')).toBeTruthy()
    expect(servidor.mudancas.map(m => [m.metodo, m.caminho])).toEqual([['POST', '/api/desejos/listas'], ['POST', '/api/desejos/listas']])
    expect(servidor.mudancas[1].corpo).toMatchObject({ id: expect.stringMatching(/^[0-9a-f]{32}$/), dono: eu.id, escondida_de: null })
    expect(await pendentes(eu.id)).toEqual([])
  })

  it('fixar e apagar vão direto ao servidor, só com o que mudou', async () => {
    render(<Listas aberta eu={eu} />)
    await linha('Viagens')
    fireEvent.click(within(await editar('Sonhos')).getByRole('button', { name: 'Fixar no alto' }))
    await waitFor(() => expect(servidor.mudancas).toEqual([{ metodo: 'PATCH', caminho: '/api/desejos/listas/s', corpo: { fixada: true } }]))
    // O servidor de mentira não guarda a mudança: relida, a lista volta ao grupo da dona, e a edição dela abre de novo.
    await waitFor(() => expect(nomesDe('De ana')).toEqual(['Viagens', 'Sonhos']))
    await waitFor(() => expect(screen.getByRole('button', { name: 'Sonhos' }).hasAttribute('disabled')).toBe(false))
    fireEvent.click(within(await editar('Sonhos')).getByRole('button', { name: 'Apagar lista' }))
    await waitFor(() => expect(servidor.mudancas[1]).toEqual({ metodo: 'DELETE', caminho: '/api/desejos/listas/s', corpo: undefined }))
    expect(await pendentes(eu.id)).toEqual([])
  })
})
