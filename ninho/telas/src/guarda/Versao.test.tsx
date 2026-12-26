// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, expect, it, vi } from 'vitest'
import { Versao } from './Versao'

// O registro do service worker, de mentira: o teste diz se há versão nova e vê se pediram a troca.
const registro = vi.hoisted(() => ({ haNova: false, trocar: vi.fn(async () => undefined) }))
vi.mock('virtual:pwa-register/react', () => ({
  useRegisterSW: () => ({
    needRefresh: [registro.haNova, () => undefined],
    offlineReady: [false, () => undefined],
    updateServiceWorker: registro.trocar,
  }),
}))

afterEach(() => {
  cleanup()
  registro.haNova = false
  registro.trocar.mockClear()
})

it('sem versão nova não mostra nada', () => {
  render(<Versao />)
  expect(screen.getByRole('status').textContent).toBe('')
  expect(screen.queryByRole('button')).toBeNull()
})

it('com versão nova avisa, e a troca só é pedida no toque', () => {
  registro.haNova = true
  render(<Versao />)
  expect(screen.getByRole('status').textContent).toContain('Há uma versão nova.')
  expect(registro.trocar).not.toHaveBeenCalled()
  fireEvent.click(screen.getByRole('button', { name: 'Atualizar' }))
  expect(registro.trocar).toHaveBeenCalledTimes(1)
})
