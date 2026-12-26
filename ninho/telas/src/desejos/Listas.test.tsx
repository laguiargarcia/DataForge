// @vitest-environment jsdom
import 'fake-indexeddb/auto'
import { act, cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { beforeEach, describe, expect, it } from 'vitest'
import { PARTES, type Desejo, type Lista } from './api'
import { Listas } from './Listas'
import type { Eu } from '../eu'
import { guardaDe } from '../guarda/copia'
import { enviar, pendentes, recusadas } from '../guarda/fila'
import {
  apagaERecusadaSemRede, criaEMudaDireto, fixaRenomeiaEArquivaSemRede, linha, naFilaDe, nomesDe, servidorDeMentira, type Indice,
} from '../test/indice'

// O índice de Desejos com a cópia e a fila (df-4x4ht.14) e o presente que espera nela (df-4x4ht.18). Ninguém liga o envio aqui (quem liga é a casca): o que a
// tela põe na fila fica lá até o teste a mandar.

const lista = (id: string, nome: string, dono: string | null): Lista =>
  ({ id, nome, icone: '🎁', cor: '#addcaa', dono, escondida_de: null, fixada: false, arquivada: false })
const desejo = (titulo: string, lista_id: string): Desejo => ({
  id: `id-${titulo}`, titulo, lista_id, adicionado_por: 'ana', realizado: false, realizado_em: null,
  criado_em: '2026-11-24T10:00:00+00:00', anotacoes: [], presente: null, prioridade: null,
})

// Cada teste com uma pessoa nova: o banco de cada uma é um aparelho vazio.
let pessoas = 0
let eu: Eu
beforeEach(() => {
  eu = { id: `desejos${++pessoas}`, nome: 'ana', modulos: ['desejos'], admin: false }
})
const casa = () => [{ id: eu.id, nome: 'ana' }, { id: 'id-beto', nome: 'beto' }, { id: 'id-caio', nome: 'caio' }]
const LEITURAS: Record<string, () => unknown> = {
  '/api/desejos': () => ({ desejos: servidor.desejos }),
  '/api/desejos/listas': () => ({ listas: servidor.listas }),
  '/api/pessoas': () => ({ pessoas: casa() }),
  '/api/eu': () => eu,
}
const servidor = servidorDeMentira(LEITURAS, () => ({
  listas: [lista('v', 'Viagens', eu.id), lista('s', 'Sonhos', eu.id), lista('l', 'Livros', 'id-beto')], desejos: [desejo('violão', 'v')],
}))

const naFila = () => naFilaDe(eu.id)
const listasDaCopia = async () => (await guardaDe(eu.id).ler<Lista[]>(PARTES.listas.chave, PARTES.listas.versao))?.valor
const descricaoDe = async (nome: string) => document.getElementById((await linha(nome)).getAttribute('aria-describedby')!)?.textContent

const montar = () => { render(<Listas aberta eu={eu} />) }
/** Abre o índice e espera a cópia do que ele leu: é sobre ela que uma mudança da fila se refaz. */
async function abrirIndice() {
  montar()
  await linha('Viagens')
  await waitFor(async () => expect(await listasDaCopia()).toHaveLength(servidor.listas.length))
}

// O índice de Desejos nos casos que ele tem iguais aos de Compras (src/test/indice.ts).
const INDICE: Indice = {
  montar, abrir: abrirIndice, eu: () => eu, servidor, rota: 'api/desejos/listas', copia: listasDaCopia,
  secao: 'De ana', resto: 'De ana', primeira: { id: 'v', nome: 'Viagens' }, segunda: { id: 's', nome: 'Sonhos', fixada: 'Sonhos · ana' },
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

  fixaRenomeiaEArquivaSemRede(INDICE, 'Passeios', () => [
    { ...lista('v', 'Passeios', eu.id), arquivada: true }, { ...lista('s', 'Sonhos', eu.id), fixada: true }, lista('l', 'Livros', 'id-beto'),
  ])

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

  apagaERecusadaSemRede(INDICE, ['v', 'l'], () => { servidor.desejos = [desejo('violão', 'v'), desejo('rede', 's')] })
})

// O presente (df-4x4ht.18): o pedido espera na fila e a tela diz qual foi, sem mostrar a marca que só o servidor decide.
describe('o presente sem rede', () => {
  const marca = (meu: boolean, dado = false) => ({ de: meu ? 'ana' : 'caio', meu, dado })
  const caneta = (presente: Desejo['presente'] = null): Desejo => ({ ...desejo('caneta', 'l'), adicionado_por: 'id-beto', presente })
  const ROTA = 'api/desejos/id-caneta/presente'
  const canetaDaCopia = async () =>
    (await guardaDe(eu.id).ler<Desejo[]>(PARTES.desejos.chave, PARTES.desejos.versao))?.valor.find(d => d.id === 'id-caneta')
  /** O cartão de um desejo: a linha dele e, aberto, o que ele tem dentro. */
  const cartao = (titulo: string) => within(screen.getByRole('button', { name: titulo }).closest('li')!)

  /** Abre a lista do beto e o cartão da caneta. */
  async function abrirACaneta() {
    fireEvent.click(await linha('Livros'))
    fireEvent.click(await screen.findByRole('button', { name: 'caneta' }))
  }

  beforeEach(() => {
    servidor.desejos = [desejo('violão', 'v'), caneta()]
  })

  it('"Vou dar este" espera na fila: o cartão diz o que foi pedido, sem a marca e sem os botões; a tela reaberta diz o mesmo; com a rede o servidor recebe e a tela mostra a marca que ele mandou', async () => {
    await abrirIndice()
    servidor.rede = false
    await abrirACaneta()
    fireEvent.click(await screen.findByRole('button', { name: 'Vou dar este' }))

    expect(await screen.findByText('Vou dar este: a enviar')).toBeTruthy()
    expect(screen.queryByRole('button', { name: 'Vou dar este' })).toBeNull()
    expect(screen.queryByText(/vai dar$/)).toBeNull()
    expect(screen.queryByRole('alert')).toBeNull()
    expect(await naFila()).toEqual([{ metodo: 'PUT', rota: ROTA, corpo: undefined, descricao: 'Marcar que vou dar caneta' }])
    // A cópia guarda o pedido, e não um resultado: a página reaberta sem rede diz o mesmo.
    await waitFor(async () => expect(await canetaDaCopia()).toEqual({ ...caneta(), pedido: 'Vou dar este' }))
    cleanup()
    montar()
    await abrirACaneta()
    expect(await screen.findByText('Vou dar este: a enviar')).toBeTruthy()
    expect(screen.queryByText(/vai dar$/)).toBeNull()
    expect(screen.queryByRole('button', { name: 'Vou dar este' })).toBeNull()
    expect(servidor.mudancas).toEqual([])   // nada foi ao servidor

    servidor.resposta = () => {
      servidor.desejos = [desejo('violão', 'v'), caneta(marca(true))]
      return new Response(JSON.stringify(caneta(marca(true))))
    }
    servidor.rede = true
    await enviar(eu)
    expect(await screen.findByText('Você vai dar')).toBeTruthy()
    await waitFor(() => expect(screen.queryByText(/a enviar$/)).toBeNull())
    expect(screen.getByRole('button', { name: 'Dei' })).toBeTruthy()
    expect(servidor.mudancas).toEqual([{ metodo: 'PUT', caminho: '/api/desejos/id-caneta/presente', corpo: { op_id: expect.stringMatching(/^[0-9a-f]{32}$/) } }])
    expect(await pendentes(eu.id)).toEqual([])
    // A leitura do servidor tira o pedido da cópia.
    await waitFor(async () => expect(await canetaDaCopia()).toEqual(caneta(marca(true))))
  })

  it('com rede, o pedido que já saiu da fila segue dito no cartão, sem o botão de antes, até o servidor responder à leitura', async () => {
    await abrirIndice()
    await abrirACaneta()
    // O servidor aceita o pedido e cala na leitura que a tela faz a seguir.
    servidor.resposta = () => {
      servidor.desejos = [desejo('violão', 'v'), caneta(marca(true))]
      servidor.mudo = true
      return new Response(JSON.stringify(caneta(marca(true))))
    }
    fireEvent.click(await screen.findByRole('button', { name: 'Vou dar este' }))
    await waitFor(async () => expect(await pendentes(eu.id)).toHaveLength(1))
    await enviar(eu)
    expect(await pendentes(eu.id)).toEqual([])
    expect(servidor.mudancas).toHaveLength(1)
    expect(screen.getByText('Vou dar este: a enviar')).toBeTruthy()
    expect(screen.queryByRole('button', { name: 'Vou dar este' })).toBeNull()
    expect(screen.queryByText('Você vai dar')).toBeNull()

    servidor.mudo = false
    act(() => { document.dispatchEvent(new Event('visibilitychange')) })
    expect(await screen.findByText('Você vai dar')).toBeTruthy()
    expect(screen.queryByText(/a enviar$/)).toBeNull()
    expect(screen.getByRole('button', { name: 'Dei' })).toBeTruthy()
  })

  it('a rede cai no meio da fila: o pedido que o servidor já aceitou segue dito no cartão, sem o botão de antes, também na tela reaberta, até a fila acabar e o servidor responder', async () => {
    const livro = (presente: Desejo['presente'] = null): Desejo => ({ ...desejo('livro', 'l'), adicionado_por: 'id-beto', presente })
    servidor.desejos = [desejo('violão', 'v'), caneta(), livro()]
    await abrirIndice()
    servidor.rede = false
    await abrirACaneta()
    fireEvent.click(await screen.findByRole('button', { name: 'Vou dar este' }))
    fireEvent.click(screen.getByRole('button', { name: 'livro' }))
    fireEvent.click(await screen.findByRole('button', { name: 'Vou dar este' }))
    await waitFor(async () => expect(await pendentes(eu.id)).toHaveLength(2))

    // O servidor aceita o da caneta e a rede cai antes do do livro.
    servidor.resposta = () => {
      servidor.desejos = [desejo('violão', 'v'), caneta(marca(true)), livro()]
      servidor.rede = false
      return new Response(JSON.stringify(caneta(marca(true))))
    }
    servidor.rede = true
    await enviar(eu)
    expect((await naFila()).map(m => m.rota)).toEqual(['api/desejos/id-livro/presente'])
    const osDoisEsperam = () => {
      for (const titulo of ['caneta', 'livro']) {
        expect(cartao(titulo).getByText('Vou dar este: a enviar')).toBeTruthy()
        expect(cartao(titulo).queryByRole('button', { name: 'Vou dar este' })).toBeNull()
      }
      expect(screen.queryByText('Você vai dar')).toBeNull()
    }
    fireEvent.click(screen.getByRole('button', { name: 'caneta' }))
    await cartao('caneta').findByRole('button', { name: 'Realizado' })
    osDoisEsperam()
    cleanup()
    montar()
    await abrirACaneta()
    await cartao('caneta').findByRole('button', { name: 'Realizado' })
    osDoisEsperam()

    servidor.resposta = () => {
      servidor.desejos = [desejo('violão', 'v'), caneta(marca(true)), livro(marca(true))]
      return new Response(JSON.stringify(livro(marca(true))))
    }
    servidor.rede = true
    await enviar(eu)
    await waitFor(() => expect(screen.getAllByText('Você vai dar')).toHaveLength(2))
    expect(screen.queryByText(/a enviar$/)).toBeNull()
    expect(servidor.mudancas.map(m => m.caminho)).toEqual(['/api/desejos/id-caneta/presente', '/api/desejos/id-livro/presente'])
  })

  it('a outra pessoa marcou antes: o servidor recusa, a recusa fica guardada com a frase do pedido, e a tela mostra a marca dela', async () => {
    await abrirIndice()
    servidor.rede = false
    await abrirACaneta()
    fireEvent.click(await screen.findByRole('button', { name: 'Vou dar este' }))
    expect(await screen.findByText('Vou dar este: a enviar')).toBeTruthy()
    await waitFor(async () => expect(await pendentes(eu.id)).toHaveLength(1))

    servidor.desejos = [desejo('violão', 'v'), caneta(marca(false))]
    servidor.resposta = () => new Response(JSON.stringify({ detail: 'outra pessoa já vai dar este item' }), { status: 409 })
    servidor.rede = true
    await enviar(eu)

    expect(await screen.findByText('caio vai dar')).toBeTruthy()
    await waitFor(() => expect(screen.queryByText(/a enviar$/)).toBeNull())
    expect(screen.queryByText('Você vai dar')).toBeNull()
    expect(screen.queryByRole('button', { name: 'Vou dar este' })).toBeNull()
    expect(await recusadas(eu.id)).toMatchObject([
      { descricao: 'Marcar que vou dar caneta', status: 409, mensagem: 'outra pessoa já vai dar este item' },
    ])
    expect(await pendentes(eu.id)).toEqual([])
  })

  it('"Não vou mais dar" espera na fila: o cartão diz o pedido, sem os botões, e a marca que o servidor mandou segue na tela até ele responder', async () => {
    servidor.desejos = [desejo('violão', 'v'), caneta(marca(true))]
    await abrirIndice()
    servidor.rede = false
    await abrirACaneta()
    fireEvent.click(await screen.findByRole('button', { name: 'Não vou mais dar' }))
    expect(await screen.findByText('Não vou mais dar: a enviar')).toBeTruthy()
    expect(screen.getByText('Você vai dar')).toBeTruthy()
    expect(screen.queryByRole('button', { name: 'Dei' })).toBeNull()
    expect(await naFila()).toEqual([{ metodo: 'DELETE', rota: ROTA, corpo: undefined, descricao: 'Desmarcar que vou dar caneta' }])

    servidor.resposta = () => {
      servidor.desejos = [desejo('violão', 'v'), caneta()]
      return new Response(null, { status: 204 })
    }
    servidor.rede = true
    await enviar(eu)
    expect(await screen.findByRole('button', { name: 'Vou dar este' })).toBeTruthy()
    expect(screen.queryByText('Você vai dar')).toBeNull()
    expect(servidor.mudancas).toEqual([
      { metodo: 'DELETE', caminho: expect.stringMatching(/^\/api\/desejos\/id-caneta\/presente\?op_id=[0-9a-f]{32}$/), corpo: undefined },
    ])
  })

  it('em "Meus presentes", "Dei" espera na fila: a linha diz o que foi pedido e segue "Falta dar", e a conta do índice não desce; com a rede, a linha mostra o que o servidor guardou e "Ainda não dei" espera do mesmo jeito', async () => {
    servidor.desejos = [desejo('violão', 'v'), caneta(marca(true))]
    await abrirIndice()
    servidor.rede = false
    fireEvent.click(screen.getByRole('button', { name: 'Meus presentes' }))
    const item = () => within(screen.getByRole('list', { name: 'Para beto' })).getByRole('listitem')
    fireEvent.click(within(item()).getByRole('button', { name: 'Dei caneta' }))

    expect(await within(item()).findByText('Dei: a enviar')).toBeTruthy()
    expect(item().textContent).toContain('Falta dar · Livros')
    expect(within(item()).queryByRole('button')).toBeNull()
    expect(screen.getByText('Falta dar 1 de 1.')).toBeTruthy()
    expect(screen.getByText('1 a dar')).toBeTruthy()   // a entrada do índice, escondido por baixo
    expect(await naFila()).toEqual([{ metodo: 'PUT', rota: `${ROTA}/dado`, corpo: undefined, descricao: 'Marcar que dei caneta' }])
    await waitFor(async () => expect(await canetaDaCopia()).toEqual({ ...caneta(marca(true)), pedido: 'Dei' }))

    servidor.resposta = () => {
      servidor.desejos = [desejo('violão', 'v'), caneta(marca(true, true))]
      return new Response(JSON.stringify(caneta(marca(true, true))))
    }
    servidor.rede = true
    await enviar(eu)
    await waitFor(() => expect(item().textContent).toContain('Dei · Livros'))
    servidor.rede = false
    fireEvent.click(await within(item()).findByRole('button', { name: 'Ainda não dei caneta' }))
    expect(await within(item()).findByText('Ainda não dei: a enviar')).toBeTruthy()
    expect(item().textContent).toContain('Dei · Livros')
    await waitFor(async () => expect((await naFila()).map(m => [m.metodo, m.rota, m.descricao])).toEqual([['DELETE', `${ROTA}/dado`, 'Desmarcar que dei caneta']]))
  })

  it('o pedido do presente é de quem o fez: outra pessoa que entra no aparelho não o vê na tela nem o manda, e ele sai quando quem pediu volta', async () => {
    await abrirIndice()
    servidor.rede = false
    await abrirACaneta()
    fireEvent.click(await screen.findByRole('button', { name: 'Vou dar este' }))
    await waitFor(async () => expect(await pendentes(eu.id)).toHaveLength(1))
    cleanup()

    // O caio entra no mesmo aparelho, com rede: a fila dele está vazia, e o envio dele não leva o pedido da ana.
    const ana = eu
    const caio: Eu = { id: `${ana.id}-caio`, nome: 'caio', modulos: ['desejos'], admin: false }
    eu = caio
    servidor.rede = true
    montar()
    await abrirACaneta()
    expect(await screen.findByRole('button', { name: 'Vou dar este' })).toBeTruthy()
    expect(screen.queryByText(/a enviar$/)).toBeNull()
    await enviar(caio)
    expect(servidor.mudancas).toEqual([])
    cleanup()

    eu = ana
    await enviar(ana)
    expect(servidor.mudancas.map(m => [m.metodo, m.caminho])).toEqual([['PUT', '/api/desejos/id-caneta/presente']])
    expect(await pendentes(ana.id)).toEqual([])
  })
})

describe('o índice de Desejos no navegador que não guarda', () => {
  criaEMudaDireto(INDICE, {
    nome: 'Filmes', criar, noCorpo: () => ({ dono: eu.id, escondida_de: null }),
    guardar: corpo => {
      const criada = { ...lista('', '', null), ...corpo }
      servidor.listas = [...servidor.listas, criada]
      return criada
    },
  })

  it('o presente vai direto ao servidor, sem corpo, e a tela mostra a marca que ele respondeu, sem dizer que espera', async () => {
    const caneta: Desejo = { ...desejo('caneta', 'l'), adicionado_por: 'id-beto' }
    servidor.desejos = [desejo('violão', 'v'), caneta]
    montar()
    fireEvent.click(await linha('Livros'))
    fireEvent.click(await screen.findByRole('button', { name: 'caneta' }))
    servidor.resposta = () => {
      servidor.desejos = [desejo('violão', 'v'), { ...caneta, presente: { de: 'ana', meu: true, dado: false } }]
      return new Response(JSON.stringify(servidor.desejos[1]))
    }
    fireEvent.click(await screen.findByRole('button', { name: 'Vou dar este' }))
    expect(await screen.findByText('Você vai dar')).toBeTruthy()
    expect(screen.queryByText(/a enviar$/)).toBeNull()
    expect(servidor.mudancas).toEqual([{ metodo: 'PUT', caminho: '/api/desejos/id-caneta/presente', corpo: undefined }])
    expect(await pendentes(eu.id)).toEqual([])
  })

  it('em "Meus presentes", o "Dei" que o servidor recusa mostra o aviso ali mesmo, e a linha volta a ter o botão', async () => {
    servidor.desejos = [desejo('violão', 'v'), { ...desejo('caneta', 'l'), adicionado_por: 'id-beto', presente: { de: 'ana', meu: true, dado: false } }]
    montar()
    fireEvent.click(await screen.findByRole('button', { name: 'Meus presentes' }))
    servidor.resposta = () => new Response(JSON.stringify({ detail: 'este presente não é seu' }), { status: 409 })
    fireEvent.click(await screen.findByRole('button', { name: 'Dei caneta' }))
    const avisos = await screen.findAllByRole('alert')
    expect(avisos.map(a => a.textContent)).toContain('este presente não é seu')
    expect(avisos.some(a => a.closest('[hidden]') === null)).toBe(true)
    expect(await screen.findByRole('button', { name: 'Dei caneta' })).toBeTruthy()
    expect(screen.queryByText(/a enviar$/)).toBeNull()
  })
})
