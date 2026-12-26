// @vitest-environment jsdom
import { act, cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { Conferencia } from './Conferencia'
import { redeDoNinho } from '../test/rede'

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
    const textoLido = container.textContent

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
    expect(container.textContent).toBe(`${aviso.textContent}${textoLido}`)   // o aviso antes de tudo, para quem ouve a página
  })

  const intervalo = {
    account_uuid: 'conta-falsa', de: '2026-09-06T12:00:00.000000+00:00', ate: '2026-09-08T15:30:00.123456+00:00', coletado_em: '2026-09-08',
    saldo_de: 100, saldo_ate: 80, variacao_saldo: -20, soma_lancamentos: -140, n_lancamentos: 2, diferenca: 120,
    diferenca_acumulada: 120, estado: 'nao_fecha', explicacao: null,
  }
  /** A Conferência com um intervalo que não fecha, aberto; `gravar` responde ao pedido de marcar. */
  async function comIntervaloAberto(gravar: () => Promise<Response>) {
    await redeDoNinho(true)
    vi.stubGlobal('fetch', vi.fn((_url: string, opcoes?: RequestInit) => (opcoes?.method === 'PUT'
      ? gravar() : Promise.resolve(Response.json({ intervalos: [intervalo], suspeitos: [], explicacoes: [] })))))
    render(<Conferencia pessoa={null} aplicados={0} aoGravar={vi.fn()} />)
    const lista = await screen.findByRole('region', { name: 'Intervalos entre coletas' })
    fireEvent.click(lista.querySelector('button')!)
  }

  it('sem rede o intervalo aberto não oferece "Marcar como explicado" (df-4x4ht.16)', async () => {
    await comIntervaloAberto(() => Promise.reject(new TypeError('Failed to fetch')))
    expect(screen.getByRole('button', { name: 'Marcar como explicado' })).toBeTruthy()

    await act(() => redeDoNinho(false))
    expect(screen.getByRole('region', { name: 'Cópia do aparelho' })).toBeTruthy()
    expect(screen.getByRole('region', { name: 'Intervalo' })).toBeTruthy()
    expect(screen.queryByRole('button', { name: 'Marcar como explicado' })).toBeNull()
  })

  it('a marca que cai junto com a rede diz o erro no formulário, que fica aberto com o motivo digitado', async () => {
    await comIntervaloAberto(() => Promise.reject(new TypeError('Failed to fetch')))
    fireEvent.click(screen.getByRole('button', { name: 'Marcar como explicado' }))
    fireEvent.change(screen.getByLabelText('Motivo da divergência'), { target: { value: 'tarifa do banco' } })
    fireEvent.click(screen.getByRole('button', { name: 'Salvar' }))

    expect((await screen.findByRole('alert')).textContent).toContain('Failed to fetch')
    expect(screen.getByRole('region', { name: 'Cópia do aparelho' })).toBeTruthy()
    expect((screen.getByLabelText('Motivo da divergência') as HTMLInputElement).value).toBe('tarifa do banco')
    expect((screen.getByRole('button', { name: 'Salvar' }) as HTMLButtonElement).disabled).toBe(false)
  })
})
