// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import type { Banco, Bancos as Dados } from './api'
import { Bancos } from './Bancos'

// A parte Bancos contra um servidor falso: o que cada conexão mostra, de quem é o interruptor e o Desconectar, a
// casa vazia, o erro e a recusa de uma mudança.

const ANA = { id: 'p-ana', nome: 'Ana', modulos: ['financas'], admin: true }
const PESSOAS = [{ id: 'p-ana', nome: 'Ana' }, { id: 'p-beto', nome: 'Beto' }]
const banco = (p: Partial<Banco>): Banco => ({
  numero: 1, pessoa_id: 'p-ana', banco: 'Banco Falso', estado: 'atualizado', parado_aceito: false, atualizado_em: '2026-12-10T14:32:00',
  contas: [{ account_uuid: 'c-1', nome: 'Conta Falsa', pessoa_id: 'p-ana' }], ...p,
})
const dados = (...bancos: Banco[]): Dados => ({ bancos, atencao: bancos.some(b => b.pessoa_id === ANA.id && b.estado === 'sem_atualizar') })

const resposta = (status: number, corpo?: unknown) => (corpo === undefined
  ? new Response(null, { status })
  : new Response(JSON.stringify(corpo), { status, headers: { 'Content-Type': 'application/json' } }))

/** Um servidor que lista `lista` e guarda cada escrita; `escrita` é o que ele responde a ela. */
function servidor(lista: () => Dados, escrita = () => resposta(204)) {
  const pedidos: string[] = []
  const f = vi.fn(async (caminho: string, opcoes?: RequestInit) => {
    const metodo = opcoes?.method ?? 'GET'
    if (metodo === 'GET') return resposta(200, lista())
    pedidos.push(`${metodo} ${caminho} ${opcoes?.body ?? ''}`.trim())
    return escrita()
  })
  vi.stubGlobal('fetch', f)
  return pedidos
}

afterEach(() => { cleanup(); vi.unstubAllGlobals() })

describe('Bancos', () => {
  it('mostra o banco, o estado, a última atualização e as contas, e diz ao que montou se algum pede atenção', async () => {
    servidor(() => dados(banco({ estado: 'sem_atualizar' })))
    const aoLer = vi.fn()
    render(<Bancos eu={ANA} pessoas={PESSOAS} aoLer={aoLer} />)
    const cartao = (await screen.findAllByRole('listitem'))[0]
    expect(within(cartao).getByRole('heading', { name: 'Banco Falso' })).toBeTruthy()
    expect(cartao.textContent).toContain('Parado há')
    expect(cartao.textContent).toContain('Atualizado em 10/12 às 14:32')
    expect(within(cartao).getByRole('list', { name: 'Contas de Banco Falso' }).textContent).toBe('Conta Falsa')
    expect(cartao.textContent).not.toContain('De ')   // a conexão é de quem entrou
    expect(aoLer).toHaveBeenLastCalledWith(true)
  })

  it('a conexão de outra pessoa mostra de quem é e não tem interruptor nem Desconectar', async () => {
    servidor(() => dados(banco({ numero: 2, pessoa_id: 'p-beto', estado: 'sem_atualizar' })))
    render(<Bancos eu={ANA} pessoas={PESSOAS} />)
    expect((await screen.findAllByRole('listitem'))[0].textContent).toContain('De Beto')
    expect(screen.queryByRole('switch')).toBeNull()
    expect(screen.queryByRole('button', { name: 'Desconectar' })).toBeNull()
  })

  it('um banco que ainda não trouxe contas é um Banco novo esperando a primeira coleta, sem interruptor', async () => {
    servidor(() => dados(banco({ banco: null, estado: 'esperando', atualizado_em: null, contas: [] })))
    render(<Bancos eu={ANA} pessoas={null} />)
    const cartao = await screen.findByRole('listitem')
    expect(cartao.textContent).toBe('Banco novoEsperando a primeira coletaDesconectar')
    expect(screen.queryByRole('switch')).toBeNull()
  })

  it('o Sei que está parado grava a marca e relê a lista, e o banco que voltou a atualizar deixa tirá-la', async () => {
    let atual = banco({ estado: 'sem_atualizar' })
    const pedidos = servidor(() => dados(atual))
    const aoLer = vi.fn()
    render(<Bancos eu={ANA} pessoas={PESSOAS} aoLer={aoLer} />)
    const interruptor = await screen.findByRole('switch', { name: 'Sei que está parado' }) as HTMLInputElement
    expect(interruptor.checked).toBe(false)
    atual = banco({ estado: 'atualizado', parado_aceito: true })
    fireEvent.click(interruptor)
    await waitFor(() => expect((screen.getByRole('switch') as HTMLInputElement).checked).toBe(true))
    expect(pedidos).toEqual(['PUT api/financas/bancos/1/parado {"parado":true}'])
    expect(aoLer).toHaveBeenLastCalledWith(false)
    fireEvent.click(screen.getByRole('switch'))
    await waitFor(() => expect(pedidos).toHaveLength(2))
    expect(pedidos[1]).toBe('PUT api/financas/bancos/1/parado {"parado":false}')
  })

  it('o Desconectar só pede ao servidor no segundo toque, e a conexão sai da lista', async () => {
    let lista = dados(banco({}))
    const pedidos = servidor(() => lista)
    render(<Bancos eu={ANA} pessoas={PESSOAS} />)
    fireEvent.click(await screen.findByRole('button', { name: 'Desconectar' }))
    expect(pedidos).toEqual([])
    lista = dados()
    fireEvent.click(screen.getByRole('button', { name: 'Desconectar?' }))
    expect(await screen.findByText('Nenhum banco conectado.')).toBeTruthy()
    expect(pedidos).toEqual(['DELETE api/financas/bancos/1'])
  })

  it('a recusa do servidor fica no cartão do banco, que continua na lista', async () => {
    servidor(() => dados(banco({})), () => resposta(502, { detail: 'o Pluggy não respondeu' }))
    render(<Bancos eu={ANA} pessoas={PESSOAS} />)
    fireEvent.click(await screen.findByRole('button', { name: 'Desconectar' }))
    fireEvent.click(screen.getByRole('button', { name: 'Desconectar?' }))
    expect((await screen.findByRole('alert')).textContent).toContain('o Pluggy não respondeu')
    expect(screen.getByRole('heading', { name: 'Banco Falso' })).toBeTruthy()
  })

  it('um banco que já foi desconectado em outro aparelho sai da lista quando o servidor recusa o toque', async () => {
    let lista = dados(banco({}), banco({ numero: 2, banco: 'Outro Banco Falso' }))
    servidor(() => lista, () => resposta(404, { detail: 'esse banco não está conectado' }))
    render(<Bancos eu={ANA} pessoas={PESSOAS} />)
    const cartoes = () => screen.getAllByRole('heading').map(h => h.textContent)
    fireEvent.click((await screen.findAllByRole('button', { name: 'Desconectar' }))[0])
    lista = dados(banco({ numero: 2, banco: 'Outro Banco Falso' }))
    fireEvent.click(screen.getByRole('button', { name: 'Desconectar?' }))
    await waitFor(() => expect(cartoes()).toEqual(['Outro Banco Falso']))
  })

  it('mostra o erro da leitura e lê de novo ao tentar de novo', async () => {
    const f = vi.fn(async () => resposta(503, { detail: 'fora do ar' }))
    vi.stubGlobal('fetch', f)
    render(<Bancos eu={ANA} pessoas={null} />)
    expect((await screen.findByRole('alert')).textContent).toContain('Não foi possível carregar os bancos')
    f.mockImplementation(async () => resposta(200, dados()))
    fireEvent.click(screen.getByRole('button', { name: 'Tentar de novo' }))
    expect(await screen.findByText('Nenhum banco conectado.')).toBeTruthy()
  })
})
