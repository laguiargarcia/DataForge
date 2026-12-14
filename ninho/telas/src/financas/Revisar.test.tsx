// @vitest-environment jsdom
import { cleanup, render, screen, waitFor } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { Revisar } from './Revisar'

// O aviso "N para revisar" contra um servidor falso.

const resposta = (status: number, corpo: unknown) => new Response(JSON.stringify(corpo), { status, headers: { 'Content-Type': 'application/json' } })

afterEach(() => { cleanup(); vi.unstubAllGlobals() })

describe('Revisar', () => {
  it('mostra "N para revisar" quando há lançamentos esperando', async () => {
    const f = vi.fn(async () => resposta(200, { para_revisar: 3 }))
    vi.stubGlobal('fetch', f)
    render(<Revisar pessoa={null} aplicados={0} />)
    expect(await screen.findByText('3 para revisar')).toBeTruthy()
    expect(f).toHaveBeenCalledWith('api/financas/revisoes', expect.anything())
  })

  it('não mostra nada quando não há nenhum', async () => {
    const f = vi.fn(async () => resposta(200, { para_revisar: 0 }))
    vi.stubGlobal('fetch', f)
    const { container } = render(<Revisar pessoa={null} aplicados={0} />)
    await waitFor(() => expect(f).toHaveBeenCalled())
    expect(container.textContent).toBe('')
  })

  it('uma leitura que falha não mostra nada nem derruba a tela', async () => {
    const f = vi.fn(async () => resposta(500, { detail: 'falhou' }))
    vi.stubGlobal('fetch', f)
    const { container } = render(<Revisar pessoa={null} aplicados={0} />)
    await waitFor(() => expect(f).toHaveBeenCalled())
    expect(container.textContent).toBe('')
    expect(screen.queryByRole('alert')).toBeNull()
  })

  it('o admin olhando outra pessoa manda o id dela e vê a contagem dela', async () => {
    const f = vi.fn(async () => resposta(200, { para_revisar: 5 }))
    vi.stubGlobal('fetch', f)
    render(<Revisar pessoa="p-beto" aplicados={0} />)
    expect(await screen.findByText('5 para revisar')).toBeTruthy()
    expect(f).toHaveBeenCalledWith('api/financas/revisoes?pessoa=p-beto', expect.anything())
  })

  it('"Sem dono" não mostra nada e nem lê', () => {
    const f = vi.fn(async () => resposta(200, { para_revisar: 9 }))
    vi.stubGlobal('fetch', f)
    const { container } = render(<Revisar pessoa="sem-dono" aplicados={0} />)
    expect(container.textContent).toBe('')
    expect(f).not.toHaveBeenCalled()
  })
})
