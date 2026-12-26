// @vitest-environment jsdom
import { act, cleanup, render, screen, waitFor } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { Conferencia } from './Conferencia'

afterEach(() => { cleanup(); vi.unstubAllGlobals() })

describe('Conferencia', () => {
  it('relê em silêncio quando um aplicar ou uma coleta termina: o que estava na tela fica até a resposta', async () => {
    const soltar: (() => void)[] = []
    const f = vi.fn(() => new Promise<Response>(r => { soltar.push(() => r(Response.json({ intervalos: null, suspeitos: null, explicacoes: [] }))) }))
    vi.stubGlobal('fetch', f)
    const { container, rerender } = render(<Conferencia pessoa={null} aplicados={0} aoGravar={vi.fn()} />)
    expect(screen.getByText('Carregando…')).toBeTruthy()
    await act(async () => soltar[0]())
    expect(screen.queryByText('Carregando…')).toBeNull()
    const lida = container.innerHTML

    rerender(<Conferencia pessoa={null} aplicados={1} aoGravar={vi.fn()} />)
    await waitFor(() => expect(f).toHaveBeenCalledTimes(2))
    expect(container.innerHTML).toBe(lida)
    await act(async () => soltar[1]())
    expect(container.innerHTML).toBe(lida)

    // A rede que cai bem no fim da rodada: os números que estavam na tela ficam, e o aviso diz que a parte só lê.
    f.mockImplementation(() => Promise.reject(new TypeError('Failed to fetch')))
    rerender(<Conferencia pessoa={null} aplicados={2} aoGravar={vi.fn()} />)
    await waitFor(() => expect(f).toHaveBeenCalledTimes(3))
    const aviso = await screen.findByRole('region', { name: 'Cópia do aparelho' })
    expect(aviso.textContent).toContain('Mudar, enviar e aplicar pedem rede')
    expect(container.innerHTML.replace(aviso.outerHTML, '')).toBe(lida)
  })
})
