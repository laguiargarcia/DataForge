// @vitest-environment jsdom
import 'fake-indexeddb/auto'
import { act, cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, expect, it, vi } from 'vitest'
import { Extratos } from './Extratos'
import { DonoDaCopia } from './leitura'
import { redeDoNinho } from '../test/rede'

// A lista da parte Extratos com a cópia local (df-4x4ht.15). O envio e o job estão em extratosLogica.test.ts e, no
// navegador, em e2e/tela.spec.ts; a parte aberta sem rede, em e2e/semrede-financas.spec.ts.

afterEach(() => { cleanup(); vi.unstubAllGlobals() })

const GUARDADO = { arquivo: 'extrato-falso-2026-05.pdf', tamanho: 1234, enviado_em: '2026-06-01T12:00:00+00:00', periodo: { de: '2026-05-01', ate: '2026-05-31' } }
const resposta = (status: number, corpo: unknown) =>
  new Response(JSON.stringify(corpo), { status, headers: { 'Content-Type': 'application/json' } })

// A cópia é de antes do envio: mostrá-la como lida esconderia que o PDF novo não está na lista da tela.
it('o PDF guardado cuja releitura fica sem resposta mostra o erro, e não a lista de antes do envio que a cópia tem', async () => {
  let rede = true
  vi.stubGlobal('fetch', vi.fn(async (_caminho: string, opcoes?: RequestInit) => {
    if (opcoes?.method === 'POST') return resposta(502, { detail: 'o PDF ficou guardado, mas o job não pôde ser pedido' })
    if (!rede) throw new TypeError('Failed to fetch')
    return resposta(200, { arquivos: [GUARDADO] })
  }))
  render(<DonoDaCopia value="p-que-envia"><Extratos aoTerminar={() => undefined} /></DonoDaCopia>)
  expect(await screen.findAllByRole('listitem')).toHaveLength(1)

  rede = false   // o servidor ainda responde ao envio, e some antes da releitura
  const pdf = new File(['%PDF-'], 'novo.pdf', { type: 'application/pdf' })
  fireEvent.change(screen.getByLabelText('Arquivo PDF do extrato'), { target: { files: [pdf] } })
  expect(await screen.findByText(/^Não foi possível carregar os extratos/)).toBeTruthy()
  expect(screen.queryAllByRole('listitem')).toHaveLength(0)

  // O "Tentar de novo" sem o servidor de volta também não troca o erro pela cópia; com ele, a lista é a do servidor.
  fireEvent.click(screen.getByRole('button', { name: 'Tentar de novo' }))
  expect(await screen.findByText(/^Não foi possível carregar os extratos/)).toBeTruthy()
  expect(screen.queryAllByRole('listitem')).toHaveLength(0)
  rede = true
  fireEvent.click(screen.getByRole('button', { name: 'Tentar de novo' }))
  expect(await screen.findAllByRole('listitem')).toHaveLength(1)
})

// Depois que o servidor respondeu a releitura do envio, a cópia tem o PDF: a releitura que fica sem resposta a mostra.
it('sem rede o "Pedir o job" fica desligado, e a releitura da rede que volta, sem resposta, deixa a lista do envio na tela', async () => {
  await redeDoNinho(true)
  let rede = true
  const pedidos = vi.fn(async (_caminho: string, opcoes?: RequestInit) => {
    if (opcoes?.method === 'POST') return resposta(502, { detail: 'o PDF ficou guardado, mas o job não pôde ser pedido' })
    if (!rede) throw new TypeError('Failed to fetch')
    return resposta(200, { arquivos: [GUARDADO] })
  })
  vi.stubGlobal('fetch', pedidos)
  render(<DonoDaCopia value="p-do-job"><Extratos aoTerminar={() => undefined} /></DonoDaCopia>)
  expect(await screen.findAllByRole('listitem')).toHaveLength(1)
  const pdf = new File(['%PDF-'], 'novo.pdf', { type: 'application/pdf' })
  fireEvent.change(screen.getByLabelText('Arquivo PDF do extrato'), { target: { files: [pdf] } })
  const pedirJob = await screen.findByRole('button', { name: 'Pedir o job' }) as HTMLButtonElement
  await waitFor(() => expect(pedidos).toHaveBeenCalledTimes(3))   // a leitura, o envio e a releitura dele
  expect(pedirJob.disabled).toBe(false)

  rede = false
  await act(() => redeDoNinho(false))
  expect(pedirJob.disabled).toBe(true)
  await act(() => redeDoNinho(true))
  await waitFor(() => expect(pedidos).toHaveBeenCalledTimes(4))
  expect(await screen.findByRole('region', { name: 'Cópia do aparelho' })).toBeTruthy()
  expect(screen.getAllByRole('listitem')).toHaveLength(1)
  expect(screen.queryByText(/^Não foi possível carregar os extratos/)).toBeNull()
})

// A releitura que a rede de volta pede toma o lugar da que fecharia o envio: se ela falha, a falha é a do envio, e aparece.
it('a releitura da rede que volta, no lugar da que fecharia um envio, mostra o erro quando fica sem resposta', async () => {
  await redeDoNinho(true)
  let leituras = 0
  vi.stubGlobal('fetch', vi.fn((_caminho: string, opcoes?: RequestInit) => {
    if (opcoes?.method === 'POST') return Promise.resolve(resposta(502, { detail: 'o PDF ficou guardado, mas o job não pôde ser pedido' }))
    leituras += 1
    if (leituras === 1) return Promise.resolve(resposta(200, { arquivos: [GUARDADO] }))
    return leituras === 2 ? new Promise<Response>(() => undefined) : Promise.reject(new TypeError('Failed to fetch'))
  }))
  render(<Extratos aoTerminar={() => undefined} />)
  expect(await screen.findAllByRole('listitem')).toHaveLength(1)
  const pdf = new File(['%PDF-'], 'novo.pdf', { type: 'application/pdf' })
  fireEvent.change(screen.getByLabelText('Arquivo PDF do extrato'), { target: { files: [pdf] } })
  await waitFor(() => expect(leituras).toBe(2))   // a releitura do envio, que fica sem resposta

  await act(() => redeDoNinho(false))
  await act(() => redeDoNinho(true))
  expect(await screen.findByText(/^Não foi possível carregar os extratos/)).toBeTruthy()
  expect(screen.queryAllByRole('listitem')).toHaveLength(0)
})

// O Safari fora da tela de início não guarda nada (src/guarda/leitura.ts::podeGuardar): sem cópia para onde cair, a
// releitura que ninguém pediu não troca a lista boa pelo erro.
it('sem cópia, a releitura da rede que volta e cai de novo deixa na tela a lista que estava', async () => {
  await redeDoNinho(true)
  let rede = true
  const pedidos = vi.fn(async () => {
    if (!rede) throw new TypeError('Failed to fetch')
    return resposta(200, { arquivos: [GUARDADO] })
  })
  vi.stubGlobal('fetch', pedidos)
  render(<Extratos aoTerminar={() => undefined} />)
  expect(await screen.findAllByRole('listitem')).toHaveLength(1)

  rede = false
  await act(() => redeDoNinho(false))
  await act(() => redeDoNinho(true))
  await waitFor(() => expect(pedidos).toHaveBeenCalledTimes(2))
  await act(() => redeDoNinho(false))   // o pedido sem resposta acende o aviso de novo
  expect(screen.getAllByRole('listitem')).toHaveLength(1)
  expect(screen.queryByText(/^Não foi possível carregar os extratos/)).toBeNull()
})

it('sem rede o envio fica desligado, com o aviso de quando é a lista; a rede que volta relê e liga o envio (df-4x4ht.16)', async () => {
  await redeDoNinho(true)
  const pedidos = vi.fn(async () => resposta(200, { arquivos: [GUARDADO] }))
  vi.stubGlobal('fetch', pedidos)
  render(<DonoDaCopia value="p-sem-rede"><Extratos aoTerminar={() => undefined} /></DonoDaCopia>)
  expect(await screen.findAllByRole('listitem')).toHaveLength(1)
  const escolher = screen.getByRole('button', { name: 'Escolher PDF' }) as HTMLButtonElement
  expect(escolher.disabled).toBe(false)

  await act(() => redeDoNinho(false))
  expect(escolher.disabled).toBe(true)
  expect(screen.getByRole('region', { name: 'Cópia do aparelho' }).textContent).toContain('Mudar, enviar e aplicar pedem rede')
  expect(screen.getAllByRole('listitem')).toHaveLength(1)

  await act(() => redeDoNinho(true))
  await waitFor(() => expect(escolher.disabled).toBe(false))
  expect(screen.queryByRole('region', { name: 'Cópia do aparelho' })).toBeNull()
  expect(pedidos).toHaveBeenCalledTimes(2)
})
