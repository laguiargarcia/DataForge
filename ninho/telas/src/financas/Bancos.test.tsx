// @vitest-environment jsdom
import 'fake-indexeddb/auto'
import { act, cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { PAUSA } from './atualizar'
import type { Banco, Bancos as Dados, ContaDaCasa, Donos } from './api'
import { Bancos } from './Bancos'
import { DonoDaCopia } from './leitura'
import { redeDoNinho } from '../test/rede'

// A parte Bancos contra um servidor falso: o que cada conexão mostra, de quem é o interruptor e o Desconectar, a
// casa vazia, o erro e a recusa de uma mudança; de quem é cada conta, que só o admin troca (df-qrc49.11); e o
// Atualizar agora de um banco, com o link dele no Meu Pluggy (df-qrc49.13).

const ANA = { id: 'p-ana', nome: 'Ana', modulos: ['financas'], admin: true }
const BETO = { id: 'p-beto', nome: 'Beto', modulos: ['financas'], admin: false }
const PESSOAS = [{ id: 'p-ana', nome: 'Ana' }, { id: 'p-beto', nome: 'Beto' }]
const solta = (p: Partial<ContaDaCasa> = {}): ContaDaCasa =>
  ({ account_uuid: 'c-9', nome: 'Conta Solta', instituicao: 'Banco Antigo', tipo: 'BANK', pessoa_id: null, pessoa_do_item: null, ...p })
const banco = (p: Partial<Banco>): Banco => ({
  numero: 1, pessoa_id: 'p-ana', banco: 'Banco Falso', estado: 'atualizado', parado_aceito: false, atualizado_em: '2026-12-10T14:32:00', link: false,
  contas: [{ account_uuid: 'c-1', nome: 'Conta Falsa', pessoa_id: 'p-ana' }], ...p,
})
const dados = (...bancos: Banco[]): Dados => ({ bancos, atencao: bancos.some(b => b.pessoa_id === ANA.id && b.estado === 'sem_atualizar') })

const resposta = (status: number, corpo?: unknown) => (corpo === undefined
  ? new Response(null, { status })
  : new Response(JSON.stringify(corpo), { status, headers: { 'Content-Type': 'application/json' } }))

/** Um servidor que lista `lista`, as pessoas e, ao admin, os donos (`donos`); guarda cada escrita, e `escrita` é o
 * que ele responde a ela. */
function servidor(lista: () => Dados, escrita = () => resposta(204), donos: () => Donos | Response = () => ({ contas: [], pendente: false })) {
  const pedidos: string[] = []
  const f = vi.fn(async (caminho: string, opcoes?: RequestInit) => {
    const metodo = opcoes?.method ?? 'GET'
    if (metodo === 'GET' && caminho === '/api/pessoas') return resposta(200, { pessoas: PESSOAS })
    if (metodo === 'GET' && caminho === '/api/admin/contas') {
      const lidos = donos()
      return lidos instanceof Response ? lidos : resposta(200, lidos)
    }
    if (metodo === 'GET') return resposta(200, lista())
    pedidos.push(`${metodo} ${caminho} ${opcoes?.body ?? ''}`.trim())
    return escrita()
  })
  vi.stubGlobal('fetch', f)
  return pedidos
}

afterEach(() => { cleanup(); vi.unstubAllGlobals(); vi.useRealTimers() })

describe('Bancos', () => {
  it('mostra o banco, o estado, a última atualização e as contas, e diz ao que montou se algum pede atenção', async () => {
    servidor(() => dados(banco({ estado: 'sem_atualizar' })))
    const aoLer = vi.fn()
    render(<Bancos eu={ANA} aoLer={aoLer} />)
    const cartao = (await screen.findAllByRole('listitem'))[0]
    expect(within(cartao).getByRole('heading', { name: 'Banco Falso' })).toBeTruthy()
    expect(cartao.textContent).toContain('Parado há')
    expect(cartao.textContent).toContain('Atualizado em 10/12 às 14:32')
    expect(within(cartao).getByRole('list', { name: 'Contas de Banco Falso' }).querySelector('li > span')!.textContent).toBe('Conta Falsa')
    expect(cartao.textContent).not.toContain('De ')   // a conexão é de quem entrou
    await waitFor(() => expect(aoLer).toHaveBeenLastCalledWith(true))   // o aviso sai num efeito, depois de a lista aparecer
  })

  it('a conexão de outra pessoa mostra de quem é e não tem interruptor nem Desconectar', async () => {
    servidor(() => dados(banco({ numero: 2, pessoa_id: 'p-beto', estado: 'sem_atualizar' })))
    render(<Bancos eu={ANA} />)
    expect((await screen.findAllByRole('listitem'))[0].textContent).toContain('De Beto')
    expect(screen.queryByRole('switch')).toBeNull()
    expect(screen.queryByRole('button', { name: 'Desconectar' })).toBeNull()
  })

  it('um banco que ainda não trouxe contas é um Banco novo esperando a primeira coleta, sem interruptor', async () => {
    servidor(() => dados(banco({ banco: null, estado: 'esperando', atualizado_em: null, contas: [] })))
    render(<Bancos eu={ANA} />)
    const cartao = await screen.findByRole('listitem')
    expect(cartao.textContent).toBe('Banco novoEsperando a primeira coletaAtualizar agoraColar o link do Meu PluggyDesconectar')
    expect(screen.queryByRole('switch')).toBeNull()
  })

  it('o Sei que está parado grava a marca e relê a lista, e o banco que voltou a atualizar deixa tirá-la', async () => {
    let atual = banco({ estado: 'sem_atualizar' })
    const pedidos = servidor(() => dados(atual))
    const aoLer = vi.fn()
    render(<Bancos eu={ANA} aoLer={aoLer} />)
    const interruptor = await screen.findByRole('switch', { name: 'Sei que está parado' }) as HTMLInputElement
    expect(interruptor.checked).toBe(false)
    atual = banco({ estado: 'atualizado', parado_aceito: true })
    fireEvent.click(interruptor)
    await waitFor(() => expect((screen.getByRole('switch') as HTMLInputElement).checked).toBe(true))
    expect(pedidos).toEqual(['PUT /api/financas/bancos/1/parado {"parado":true}'])
    await waitFor(() => expect(aoLer).toHaveBeenLastCalledWith(false))   // sai num efeito, depois de a lista aparecer
    await waitFor(() => expect((screen.getByRole('switch') as HTMLInputElement).disabled).toBe(false))
    fireEvent.click(screen.getByRole('switch'))
    await waitFor(() => expect(pedidos).toHaveLength(2))
    expect(pedidos[1]).toBe('PUT /api/financas/bancos/1/parado {"parado":false}')
  })

  it('o Desconectar só pede ao servidor no segundo toque, e a conexão sai da lista', async () => {
    let lista = dados(banco({}))
    const pedidos = servidor(() => lista)
    render(<Bancos eu={ANA} />)
    fireEvent.click(await screen.findByRole('button', { name: 'Desconectar' }))
    expect(pedidos).toEqual([])
    lista = dados()
    fireEvent.click(screen.getByRole('button', { name: 'Desconectar?' }))
    expect(await screen.findByText('Nenhum banco conectado.')).toBeTruthy()
    expect(pedidos).toEqual(['DELETE /api/financas/bancos/1'])
  })

  // Com a cópia local (df-4x4ht.15): ela é de antes do toque, e mostrá-la diria que o banco segue conectado.
  it('o Desconectar aceito cuja releitura fica sem resposta mostra o erro, e não o banco que a cópia ainda tem', async () => {
    let rede = true
    const pedidos = servidor(() => {
      if (!rede) throw new TypeError('Failed to fetch')
      return dados(banco({}))
    })
    render(<DonoDaCopia value="p-ana-que-desconecta"><Bancos eu={ANA} /></DonoDaCopia>)
    fireEvent.click(await screen.findByRole('button', { name: 'Desconectar' }))
    rede = false   // o servidor ainda responde ao toque, e some antes da releitura
    fireEvent.click(screen.getByRole('button', { name: 'Desconectar?' }))
    expect((await screen.findByRole('alert')).textContent).toContain('Não foi possível carregar os bancos')
    expect(pedidos).toEqual(['DELETE /api/financas/bancos/1'])
    expect(screen.queryByRole('heading', { name: 'Banco Falso' })).toBeNull()
  })

  it('sem rede a parte só mostra: o aviso, e nada do que muda um banco se oferece; com a rede de volta, tudo liga (df-4x4ht.16)', async () => {
    await redeDoNinho(true)
    servidor(() => dados(banco({ estado: 'sem_atualizar', link: true })))
    render(<Bancos eu={ANA} />)
    await screen.findByRole('heading', { name: 'Banco Falso' })
    const controles = () => [
      screen.getByRole('switch', { name: 'Sei que está parado' }),
      screen.getByRole('combobox', { name: 'De quem é Conta Falsa' }),
      screen.getByRole('button', { name: 'Trocar o link do Meu Pluggy' }),
      screen.getByRole('button', { name: 'Desconectar' }),
      screen.getByRole('button', { name: 'Conectar um banco' }),
    ] as HTMLButtonElement[]
    expect(controles().map(c => c.disabled)).toEqual([false, false, false, false, false])

    await act(() => redeDoNinho(false))
    expect(screen.getByRole('region', { name: 'Cópia do aparelho' }).textContent).toContain('Mudar, enviar e aplicar pedem rede')
    expect(controles().map(c => c.disabled)).toEqual([true, true, true, true, true])
    // O Atualizar agora é uma ligação para o Meu Pluggy, que não se desliga: um botão desligado fica no lugar dela.
    expect(screen.queryByRole('link', { name: 'Atualizar agora' })).toBeNull()
    expect((screen.getByRole('button', { name: 'Atualizar agora' }) as HTMLButtonElement).disabled).toBe(true)

    await act(() => redeDoNinho(true))
    await waitFor(() => expect(screen.queryByRole('region', { name: 'Cópia do aparelho' })).toBeNull())
    expect(controles().map(c => c.disabled)).toEqual([false, false, false, false, false])
    expect(screen.getByRole('link', { name: 'Atualizar agora' })).toBeTruthy()
  })

  it('a recusa do servidor fica no cartão do banco, que continua na lista', async () => {
    servidor(() => dados(banco({})), () => resposta(502, { detail: 'o Pluggy não respondeu' }))
    render(<Bancos eu={ANA} />)
    fireEvent.click(await screen.findByRole('button', { name: 'Desconectar' }))
    fireEvent.click(screen.getByRole('button', { name: 'Desconectar?' }))
    expect((await screen.findByRole('alert')).textContent).toContain('o Pluggy não respondeu')
    expect(screen.getByRole('heading', { name: 'Banco Falso' })).toBeTruthy()
  })

  it('um banco que já foi desconectado em outro aparelho sai da lista quando o servidor recusa o toque', async () => {
    let lista = dados(banco({}), banco({ numero: 2, banco: 'Outro Banco Falso' }))
    servidor(() => lista, () => resposta(404, { detail: 'esse banco não está conectado' }))
    render(<Bancos eu={ANA} />)
    const cartoes = () => screen.getAllByRole('heading').map(h => h.textContent)
    fireEvent.click((await screen.findAllByRole('button', { name: 'Desconectar' }))[0])
    lista = dados(banco({ numero: 2, banco: 'Outro Banco Falso' }))
    fireEvent.click(screen.getByRole('button', { name: 'Desconectar?' }))
    await waitFor(() => expect(cartoes()).toEqual(['Outro Banco Falso']))
  })

  it('mostra o erro da leitura e lê de novo ao tentar de novo', async () => {
    const f = vi.fn(async () => resposta(503, { detail: 'fora do ar' }))
    vi.stubGlobal('fetch', f)
    render(<Bancos eu={ANA} />)
    expect((await screen.findByRole('alert')).textContent).toContain('Não foi possível carregar os bancos')
    servidor(() => dados())
    fireEvent.click(screen.getByRole('button', { name: 'Tentar de novo' }))
    expect(await screen.findByText('Nenhum banco conectado.')).toBeTruthy()
  })
})

describe('de quem é cada conta', () => {
  it('o admin troca o dono da conta de um banco entre as pessoas da casa, sem "Sem dono", e escolher quem conectou tira a marca', async () => {
    let dono = 'p-ana'
    const pedidos = servidor(
      () => dados(banco({ contas: [{ account_uuid: 'c-1', nome: 'Conta Falsa', pessoa_id: dono }] })),
      () => resposta(200, { account_uuid: 'c-1', pessoa_id: dono }),
      () => ({ contas: [solta({ account_uuid: 'c-1', nome: 'Conta Falsa', pessoa_id: dono })], pendente: dono !== 'p-ana' }))
    render(<Bancos eu={ANA} />)
    const seletor = await screen.findByRole<HTMLSelectElement>('combobox', { name: 'De quem é Conta Falsa' })
    expect([...seletor.options].map(o => o.text)).toEqual(['Ana', 'Beto'])
    expect(screen.queryByRole('status')).toBeNull()
    expect(screen.queryByRole('region', { name: 'Contas sem banco' })).toBeNull()   // a conta é de um banco

    dono = 'p-beto'
    fireEvent.change(seletor, { target: { value: 'p-beto' } })
    await waitFor(() => expect(screen.getByRole('status').textContent).toBe('Há trocas de dono não aplicadas.'))
    expect(screen.getByRole<HTMLSelectElement>('combobox').value).toBe('p-beto')
    dono = 'p-ana'
    fireEvent.change(screen.getByRole('combobox'), { target: { value: 'p-ana' } })   // quem conectou: a marca sai
    await waitFor(() => expect(screen.queryByRole('status')).toBeNull())
    // A conta vai no corpo, nunca no caminho, que o log de acesso guarda.
    expect(pedidos.filter(p => p.startsWith('PUT'))).toEqual([
      'PUT /api/admin/contas {"account_uuid":"c-1","pessoa_id":"p-beto"}', 'PUT /api/admin/contas {"account_uuid":"c-1","pessoa_id":null}'])
  })

  it('a conta que nenhum banco trouxe fica num cartão do admin, com "Sem dono", e a recusa do servidor aparece ali', async () => {
    const pedidos = servidor(() => dados(), () => resposta(404, { detail: 'essa pessoa não existe' }), () => ({ contas: [solta()], pendente: false }))
    render(<Bancos eu={ANA} />)
    const cartao = await screen.findByRole('region', { name: 'Contas sem banco' })
    expect(cartao.textContent).toContain('Conta Solta')
    expect(cartao.textContent).toContain('Banco Antigo · BANK')
    const seletor = within(cartao).getByRole<HTMLSelectElement>('combobox', { name: 'De quem é Conta Solta' })
    expect([[...seletor.options].map(o => o.text), seletor.value]).toEqual([['Sem dono', 'Ana', 'Beto'], ''])
    fireEvent.change(seletor, { target: { value: 'p-beto' } })
    expect((await within(cartao).findByRole('alert')).textContent).toBe('essa pessoa não existe')
    expect(pedidos.filter(p => p.startsWith('PUT'))).toEqual(['PUT /api/admin/contas {"account_uuid":"c-9","pessoa_id":"p-beto"}'])
  })

  it('a conta de um banco já desconectado volta a quem o conectou: sem "Sem dono", e escolher essa pessoa tira a marca', async () => {
    const pedidos = servidor(() => dados(), () => resposta(200, { account_uuid: 'c-9', pessoa_id: 'p-beto' }),
      () => ({ contas: [solta({ pessoa_id: 'p-ana', pessoa_do_item: 'p-beto' })], pendente: false }))
    render(<Bancos eu={ANA} />)
    const seletor = await screen.findByRole<HTMLSelectElement>('combobox', { name: 'De quem é Conta Solta' })
    expect([[...seletor.options].map(o => o.text), seletor.value]).toEqual([['Ana', 'Beto'], 'p-ana'])
    fireEvent.change(seletor, { target: { value: 'p-beto' } })
    await waitFor(() => expect(pedidos).toEqual(['PUT /api/admin/contas {"account_uuid":"c-9","pessoa_id":null}']))
  })

  it('sem a leitura dos donos o admin segue com os bancos e o Conectar um banco, e a parte diz o que faltou', async () => {
    servidor(() => dados(banco({})), undefined, () => resposta(503, { detail: 'as contas ainda não foram publicadas' }))
    render(<Bancos eu={ANA} />)
    expect((await screen.findByRole('alert')).textContent).toBe('Não foi possível carregar de quem é cada conta: as contas ainda não foram publicadas')
    expect(screen.getByRole('heading', { name: 'Banco Falso' })).toBeTruthy()
    expect(screen.getByRole('button', { name: 'Conectar um banco' })).toBeTruthy()
    expect(screen.queryByRole('combobox')).toBeNull()
  })

  it('quem não é admin não pede os donos nem tem seletor: lê de quem é só a conta que não é dele', async () => {
    servidor(() => dados(banco({ pessoa_id: 'p-beto', contas: [
      { account_uuid: 'c-1', nome: 'Conta Falsa', pessoa_id: 'p-beto' }, { account_uuid: 'c-2', nome: 'Cartão Falso', pessoa_id: 'p-ana' }] })))
    render(<Bancos eu={BETO} />)
    const linhas = within(await screen.findByRole('list', { name: 'Contas de Banco Falso' })).getAllByRole('listitem')
    expect(linhas.map(l => l.textContent)).toEqual(['Conta Falsa', 'Cartão FalsoDe Ana'])
    expect(screen.queryByRole('combobox')).toBeNull()
    expect(vi.mocked(fetch).mock.calls.map(([caminho]) => caminho).sort()).toEqual(['/api/financas/bancos', '/api/pessoas'])
  })
})

describe('atualizar agora', () => {
  it('o banco de quem entrou tem o Atualizar agora, que abre em outra aba o endereço do servidor; o de outra pessoa não', async () => {
    servidor(() => dados(banco({}), banco({ numero: 2, pessoa_id: 'p-beto' })))
    render(<Bancos eu={ANA} />)
    const atalhos = await screen.findAllByRole('link', { name: 'Atualizar agora' })
    expect(atalhos.map(a => [a.getAttribute('href'), a.getAttribute('target'), a.getAttribute('rel')])).toEqual([['api/financas/bancos/1/pluggy', '_blank', 'noreferrer']])
  })

  /** O servidor de uma espera: lista `listas` em ordem (a última se repete), responde `coleta` ao pedido da coleta e
   * diz que a rodada pedida acabou bem; guarda os pedidos de coleta. */
  function servidorDaEspera(listas: Dados[], coleta: () => Response = () => resposta(202, { run_id: 'r', motivo: null })) {
    const coletas: string[] = []
    vi.stubGlobal('fetch', vi.fn(async (caminho: string, opcoes?: RequestInit) => {
      if (caminho === '/api/pessoas') return resposta(200, { pessoas: PESSOAS })
      if (caminho === '/api/admin/contas') return resposta(200, { contas: [], pendente: false })
      if (caminho.startsWith('/api/financas/aplicar/')) return resposta(200, { run_id: 'r', state: 'success', finished_at: '2026-12-10T15:00:00' })
      if ((opcoes?.method ?? 'GET') === 'GET') return resposta(200, listas.length > 1 ? listas.shift()! : listas[0])
      coletas.push(`${opcoes?.method} ${caminho} ${opcoes?.body}`)
      return coleta()
    }))
    return coletas
  }
  /** Monta a tela com o relógio falso e toca no Atualizar agora `toques` vezes. */
  async function tocar(aoColetar = vi.fn(), toques = 1) {
    vi.useFakeTimers({ shouldAdvanceTime: true })
    const tela = render(<Bancos eu={ANA} aoColetar={aoColetar} />)
    const atalho = await screen.findByRole('link', { name: 'Atualizar agora' })
    atalho.addEventListener('click', e => e.preventDefault())   // o jsdom não navega
    for (let i = 0; i < toques; i++) fireEvent.click(atalho)
    await screen.findByText('Esperando o banco atualizar…')
    return tela
  }
  const NOVO = '2026-12-10T15:00:00'

  it('o toque espera o dado novo: quando ele chega a tela diz Atualizado, relê a lista e avisa as outras partes', async () => {
    const coletas = servidorDaEspera([dados(banco({})), dados(banco({})), dados(banco({ atualizado_em: NOVO }))])
    const aoColetar = vi.fn()
    await tocar(aoColetar)
    expect(coletas).toEqual([])   // a primeira pausa ainda não passou
    await vi.advanceTimersByTimeAsync(PAUSA)
    expect(await screen.findByText('Atualizado.')).toBeTruthy()
    expect(coletas).toEqual(['POST /api/financas/coleta {"origem":"banco"}'])
    expect(aoColetar).toHaveBeenCalledTimes(1)
    await waitFor(() => expect(screen.getAllByRole('listitem')[0].textContent).toContain('Atualizado em 10/12 às 15:00'))
  })

  it('um segundo toque não começa outra espera', async () => {
    const coletas = servidorDaEspera([dados(banco({})), dados(banco({})), dados(banco({ atualizado_em: NOVO }))])
    await tocar(vi.fn(), 2)
    await vi.advanceTimersByTimeAsync(PAUSA)
    await screen.findByText('Atualizado.')
    expect(coletas).toHaveLength(1)
  })

  it('o pedido que o servidor recusa acaba a espera com o que ele disse, sem avisar as outras partes', async () => {
    servidorDaEspera([dados(banco({}))], () => resposta(503, { detail: 'o DataForge não respondeu' }))
    const aoColetar = vi.fn()
    await tocar(aoColetar)
    await vi.advanceTimersByTimeAsync(PAUSA)
    expect((await screen.findByRole('alert')).textContent).toBe('o DataForge não respondeu')
    expect(aoColetar).not.toHaveBeenCalled()
  })

  it('ao sair da tela a espera para, sem pedir a coleta', async () => {
    const coletas = servidorDaEspera([dados(banco({}))])
    const tela = await tocar()
    tela.unmount()
    await vi.advanceTimersByTimeAsync(3 * PAUSA)
    expect(coletas).toEqual([])
  })

  it('guardar o link com a espera em curso não a esconde', async () => {
    servidorDaEspera([dados(banco({}))], () => resposta(204))
    await tocar()
    fireEvent.click(screen.getByRole('button', { name: 'Colar o link do Meu Pluggy' }))
    fireEvent.change(screen.getByLabelText('Link deste banco no Meu Pluggy'), { target: { value: 'https://passport.pluggy.ai/connections/falsa-0001' } })
    fireEvent.click(screen.getByRole('button', { name: 'Guardar' }))
    await waitFor(() => expect(screen.queryByLabelText('Link deste banco no Meu Pluggy')).toBeNull())
    expect(screen.getByText('Esperando o banco atualizar…')).toBeTruthy()
  })

  it('colar o link grava no servidor e relê a lista; com link, dá para trocar ou tirar', async () => {
    let lista = dados(banco({}))
    const pedidos = servidor(() => lista)
    render(<Bancos eu={ANA} />)
    fireEvent.click(await screen.findByRole('button', { name: 'Colar o link do Meu Pluggy' }))
    fireEvent.change(screen.getByLabelText('Link deste banco no Meu Pluggy'), { target: { value: ' https://passport.pluggy.ai/connections/falsa-0001 ' } })
    expect(screen.queryByRole('button', { name: 'Tirar o link' })).toBeNull()
    lista = dados(banco({ link: true }))
    fireEvent.click(screen.getByRole('button', { name: 'Guardar' }))
    fireEvent.click(await screen.findByRole('button', { name: 'Trocar o link do Meu Pluggy' }))
    expect(pedidos).toEqual(['PUT /api/financas/bancos/1/conexao {"link":"https://passport.pluggy.ai/connections/falsa-0001"}'])
    lista = dados(banco({}))
    fireEvent.click(screen.getByRole('button', { name: 'Tirar o link' }))
    await screen.findByRole('button', { name: 'Colar o link do Meu Pluggy' })
    expect(pedidos[1]).toBe('PUT /api/financas/bancos/1/conexao {"link":null}')
  })

  it('o link que o servidor recusa fica dito no cartão, com o campo ainda aberto', async () => {
    servidor(() => dados(banco({})), () => resposta(422, { detail: 'esse não é o link de uma conexão do Meu Pluggy' }))
    render(<Bancos eu={ANA} />)
    fireEvent.click(await screen.findByRole('button', { name: 'Colar o link do Meu Pluggy' }))
    fireEvent.change(screen.getByLabelText('Link deste banco no Meu Pluggy'), { target: { value: 'https://exemplo.invalid/x' } })
    fireEvent.click(screen.getByRole('button', { name: 'Guardar' }))
    expect((await screen.findByRole('alert')).textContent).toBe('esse não é o link de uma conexão do Meu Pluggy')
    expect(screen.getByLabelText('Link deste banco no Meu Pluggy')).toBeTruthy()
  })
})
