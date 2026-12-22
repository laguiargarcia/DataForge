// @vitest-environment jsdom
import { cleanup, createEvent, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { useState } from 'react'
import { afterEach, beforeEach, describe, expect, it } from 'vitest'
import { Folha } from './Folha'
import { completarOJsdom } from './servidorFalso'

function Tela() {
  const [aberta, setAberta] = useState(false)
  const [presa, setPresa] = useState(false)
  return (
    <>
      <button type="button" onClick={() => setAberta(true)}>Abrir</button>
      {aberta && <Folha rotulo="Uma folha" presa={presa} aoFechar={() => setAberta(false)}>
        <button type="button" onClick={() => setPresa(p => !p)}>Prender</button>
      </Folha>}
    </>
  )
}

// O voltar do celular fechando a folha é do navegador: e2e/calendario.spec.ts.
const folha = () => screen.queryByRole('dialog', { name: 'Uma folha' })
/** O dedo pousa na alça, desce `dy` e solta. */
function puxar(dy: number) {
  const alca = screen.getByTestId('alca')
  fireEvent.pointerDown(alca, { clientY: 100 })
  fireEvent.pointerMove(alca, { clientY: 100 + dy })
  fireEvent.pointerUp(alca, { clientY: 100 + dy })
}

beforeEach(() => {
  completarOJsdom()
  render(<Tela />)
  screen.getByRole('button', { name: 'Abrir' }).focus()
  fireEvent.click(screen.getByRole('button', { name: 'Abrir' }))
})
afterEach(cleanup)

describe('Folha', () => {
  it('um toque fora fecha, e o foco volta a quem a abriu', async () => {
    expect(folha()).toBeTruthy()
    expect(document.documentElement.style.overflow).toBe('hidden')
    fireEvent.click(screen.getByRole('button', { name: 'Fechar' }))
    await waitFor(() => expect(document.documentElement.style.overflow).toBe(''))
    expect(folha()).toBeNull()
    expect(document.activeElement).toBe(screen.getByRole('button', { name: 'Abrir' }))
  })

  it('desce com o dedo: pouco volta ao lugar, bastante fecha', async () => {
    puxar(60)
    await Promise.resolve()
    expect(folha()).toBeTruthy()
    expect(screen.getByTestId('alca').parentElement!.style.transform).toBe('')
    puxar(120)
    await waitFor(() => expect(folha()).toBeNull())
  })

  it('presa, nada a fecha: nem o toque fora, nem o dedo, nem Esc, nem o navegador; solta, volta a fechar', async () => {
    const dialogo = folha() as HTMLDialogElement
    fireEvent.click(screen.getByRole('button', { name: 'Prender' }))
    fireEvent.click(screen.getByRole('button', { name: 'Fechar' }))
    puxar(200)
    expect(screen.getByTestId('alca').parentElement!.style.transform).toBe('')   // voltou ao lugar
    fireEvent(dialogo, createEvent('cancel', dialogo, { cancelable: true }))
    dialogo.open = false   // um segundo Esc: o navegador fecha sem perguntar
    fireEvent(dialogo, createEvent('close', dialogo))
    await new Promise(r => setTimeout(r))
    expect([folha(), dialogo.open]).toEqual([dialogo, true])
    fireEvent.click(screen.getByRole('button', { name: 'Prender' }))
    fireEvent.click(screen.getByRole('button', { name: 'Fechar' }))
    await waitFor(() => expect(folha()).toBeNull())
  })

  it('Esc fecha', async () => {
    const dialogo = folha()!
    fireEvent(dialogo, createEvent('cancel', dialogo, { cancelable: true }))
    await waitFor(() => expect(folha()).toBeNull())
  })
})
