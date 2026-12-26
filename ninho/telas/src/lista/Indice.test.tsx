// @vitest-environment jsdom
import 'fake-indexeddb/auto'
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { beforeEach, describe, expect, it } from 'vitest'
import { PARTES, type Comprado, type Item, type Lista as ListaDeCompras } from './api'
import { Indice } from './Indice'
import type { Eu } from '../eu'
import { guardaDe } from '../guarda/copia'
import { pendentes } from '../guarda/fila'
import {
  apagaERecusadaSemRede, criaEMudaDireto, fixaRenomeiaEArquivaSemRede, linha, naFilaDe, nomesDe, servidorDeMentira, type Indice as IndiceDoCaso,
} from '../test/indice'

// O índice de Compras com a cópia e a fila (df-4x4ht.12). Ninguém liga o envio aqui (quem liga é a casca): o que a
// tela põe na fila fica lá até o teste a mandar.

const lista = (id: string, nome: string): ListaDeCompras => ({ id, nome, icone: '🛒', cor: '#addcaa', fixada: false, arquivada: false })
const item = (texto: string, lista_id: string): Item => ({
  id: `id-${texto}`, texto, comprado: false, adicionado_por: 'Bia', criado_em: '2026-11-24T10:00:00+00:00', comprado_em: null, lista_id,
})

// Cada teste com uma pessoa nova: o banco de cada uma é um aparelho vazio.
let pessoas = 0
let eu: Eu
beforeEach(() => {
  eu = { id: `indice${++pessoas}`, nome: 'Ana', modulos: ['lista'], admin: false }
})
const LEITURAS: Record<string, () => unknown> = {
  '/api/lista/itens': () => ({ itens: servidor.itens }),
  '/api/lista/listas': () => ({ listas: servidor.listas }),
  '/api/lista/historico': () => ({ itens: [] as Comprado[] }),
  '/api/lista/carimbo': () => ({ carimbo: 'a' }),
  '/api/eu': () => eu,
}
const servidor = servidorDeMentira(LEITURAS, () => ({ listas: [lista('m', 'Mercado'), lista('d', 'Diversos')], itens: [item('leite', 'm')] }))

const naFila = () => naFilaDe(eu.id)
const listasDaCopia = async () => (await guardaDe(eu.id).ler<ListaDeCompras[]>(PARTES.listas.chave, PARTES.listas.versao))?.valor

const montar = () => { render(<Indice aberta eu={eu} />) }
/** Abre o índice e espera a cópia do que ele leu: é sobre ela que uma mudança da fila se refaz. */
async function abrirIndice() {
  montar()
  await linha('Mercado')
  await waitFor(async () => expect(await listasDaCopia()).toHaveLength(servidor.listas.length))
}

// O índice de Compras nos casos que ele tem iguais aos de Desejos (src/test/indice.ts).
const INDICE: IndiceDoCaso = {
  montar, abrir: abrirIndice, eu: () => eu, servidor, rota: 'api/lista/listas', copia: listasDaCopia,
  secao: 'Todas', resto: 'Outras', primeira: { id: 'm', nome: 'Mercado' }, segunda: { id: 'd', nome: 'Diversos', fixada: 'Diversos' },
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

  fixaRenomeiaEArquivaSemRede(INDICE, 'Feira', () => [{ ...lista('m', 'Feira'), arquivada: true }, { ...lista('d', 'Diversos'), fixada: true }])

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

  apagaERecusadaSemRede(INDICE, ['m'], () => { servidor.itens = [item('leite', 'm'), item('pilha', 'd')] })
})

describe('o índice de Compras no navegador que não guarda', () => {
  criaEMudaDireto(INDICE, {
    nome: 'Farmácia', criar, noCorpo: () => ({}),
    guardar: corpo => {
      const criada = { ...lista('', ''), ...corpo }
      servidor.listas = [...servidor.listas, criada]
      return criada
    },
  })
})
