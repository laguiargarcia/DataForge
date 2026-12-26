// @vitest-environment jsdom
import 'fake-indexeddb/auto'
import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, expect, it, vi } from 'vitest'
import { Extratos } from './Extratos'
import { DonoDaCopia } from './leitura'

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
