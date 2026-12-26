// @vitest-environment jsdom
import { act, cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { Versao } from './Versao'

// O registro do service worker, de mentira: o teste diz se há versão nova, vê se pediram a troca e faz as vezes
// do service worker que trocou (onNeedReload, que o registro de verdade guarda da primeira vez).
type Opcoes = { onNeedReload?: () => void }
const registro = vi.hoisted(() => ({ haNova: false, trocar: vi.fn(async () => undefined), opcoes: null as Opcoes | null }))
vi.mock('virtual:pwa-register/react', async () => {
  const { useState } = await import('react')
  return {
    useRegisterSW: (opcoes: Opcoes) => {
      registro.opcoes ??= opcoes
      return { needRefresh: useState(registro.haNova), offlineReady: [false, () => undefined], updateServiceWorker: registro.trocar }
    },
  }
})

const recarregar = vi.fn()
const oServiceWorkerTrocou = () => act(() => registro.opcoes!.onNeedReload!())
const aviso = () => screen.queryByText('Há uma versão nova.')

// O service worker que controla a página, ou null numa página aberta antes de ele existir.
function controle(sw: object | null) {
  Object.defineProperty(navigator, 'serviceWorker', { value: { controller: sw }, configurable: true })
}

beforeEach(() => {
  vi.stubGlobal('location', { reload: recarregar })
  controle({})
})

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
  registro.haNova = false
  registro.opcoes = null
  registro.trocar.mockClear()
  recarregar.mockClear()
})

it('sem versão nova não mostra nada', () => {
  render(<Versao />)
  expect(aviso()).toBeNull()
  expect(screen.queryByRole('button')).toBeNull()
})

it('com versão nova avisa, a troca só é pedida no toque e a página recarrega quando o service worker troca', () => {
  registro.haNova = true
  render(<Versao />)
  expect(aviso()).not.toBeNull()
  expect(registro.trocar).not.toHaveBeenCalled()
  fireEvent.click(screen.getByRole('button', { name: 'Atualizar' }))
  expect(registro.trocar).toHaveBeenCalledTimes(1)
  expect(recarregar).not.toHaveBeenCalled()
  oServiceWorkerTrocou()
  expect(recarregar).toHaveBeenCalledTimes(1)
})

it('numa página que o service worker ainda não controla, o toque pede a troca e recarrega sem esperar o aviso dele', async () => {
  controle(null)
  registro.haNova = true
  render(<Versao />)
  fireEvent.click(screen.getByRole('button', { name: 'Atualizar' }))
  await vi.waitFor(() => expect(recarregar).toHaveBeenCalledTimes(1))
  expect(registro.trocar).toHaveBeenCalledTimes(1)
})

it('Depois tira o aviso sem pedir a troca', () => {
  registro.haNova = true
  render(<Versao />)
  fireEvent.click(screen.getByRole('button', { name: 'Depois' }))
  expect(aviso()).toBeNull()
  expect(registro.trocar).not.toHaveBeenCalled()
  expect(recarregar).not.toHaveBeenCalled()
})

it('a troca pedida em outra página não recarrega esta: o aviso fica, também depois de um Depois, e o toque só recarrega', () => {
  registro.haNova = true
  render(<Versao />)
  fireEvent.click(screen.getByRole('button', { name: 'Depois' }))
  oServiceWorkerTrocou()
  expect(recarregar).not.toHaveBeenCalled()
  expect(aviso()).not.toBeNull()
  fireEvent.click(screen.getByRole('button', { name: 'Atualizar' }))
  expect(recarregar).toHaveBeenCalledTimes(1)
  expect(registro.trocar).not.toHaveBeenCalled()
})
