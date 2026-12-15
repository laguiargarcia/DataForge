// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { useState } from 'react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { ladoDoGesto, LinhaDePartes, useTrocaDePartes } from './partes'
import { ModuloDaTela, useVoltar } from './voltar'

describe('ladoDoGesto', () => {
  it('o dedo para a esquerda leva à seguinte; para a direita, à anterior', () => {
    expect(ladoDoGesto(-80, 10)).toBe(1)
    expect(ladoDoGesto(80, -10)).toBe(-1)
  })
  it('curto demais, ou mais de pé do que deitado, não é deslizar', () => {
    expect(ladoDoGesto(-59, 0)).toBe(0)
    expect(ladoDoGesto(-100, 60)).toBe(0)
    expect(ladoDoGesto(0, 0)).toBe(0)
  })
})

const PARTES = [{ id: 'a', rotulo: 'Uma' }, { id: 'b', rotulo: 'Outra' }] as const

function Tela({ camada = false }: Readonly<{ camada?: boolean }>) {
  const [atual, setAtual] = useState<'a' | 'b'>('a')
  const { conteudo, gesto } = useTrocaDePartes(PARTES, atual, setAtual)
  useVoltar(camada, () => undefined)
  return (
    <>
      <LinhaDePartes rotulo="Partes" partes={PARTES} atual={atual} escolher={setAtual} />
      <main ref={conteudo} {...gesto}>
        <p>{atual}</p>
        <input aria-label="Campo" />
        <div data-testid="larga" style={{ overflowX: 'auto' }}><span>larga</span></div>
      </main>
    </>
  )
}

const montar = (camada?: boolean) =>
  render(<ModuloDaTela value="teste"><Tela camada={camada} /></ModuloDaTela>)

/** Um dedo que pousa em `alvo` e anda dx de lado. */
function deslizar(alvo: Element, dx: number) {
  fireEvent.touchStart(alvo, { touches: [{ clientX: 200, clientY: 100 }] })
  fireEvent.touchEnd(alvo, { changedTouches: [{ clientX: 200 + dx, clientY: 105 }] })
}

// O jsdom não rola: a página e a linha só fingem.
beforeEach(() => {
  vi.stubGlobal('scrollTo', () => undefined)
  Element.prototype.scrollIntoView = () => undefined
})
afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

describe('useTrocaDePartes', () => {
  it('deslizar troca para a vizinha, e não passa das pontas', () => {
    montar()
    const conteudo = screen.getByRole('main')
    deslizar(conteudo, 100)
    expect(screen.getByText('a')).toBeTruthy()
    deslizar(conteudo, -100)
    expect(screen.getByText('b')).toBeTruthy()
    expect(screen.getByRole('button', { name: 'Outra' }).getAttribute('aria-current')).toBe('page')
    deslizar(conteudo, -100)
    expect(screen.getByText('b')).toBeTruthy()
    deslizar(conteudo, 100)
    expect(screen.getByText('a')).toBeTruthy()
  })
  it('não troca a partir de um campo, de dentro do que rola de lado, nem com uma camada aberta no módulo', () => {
    montar()
    deslizar(screen.getByRole('textbox', { name: 'Campo' }), -100)
    expect(screen.getByText('a')).toBeTruthy()
    const larga = screen.getByTestId('larga')   // o jsdom não mede: a largura que passa da caixa é dada aqui
    Object.defineProperties(larga, { scrollWidth: { value: 500 }, clientWidth: { value: 300 } })
    deslizar(screen.getByText('larga'), -100)
    expect(screen.getByText('a')).toBeTruthy()
    cleanup()
    montar(true)
    deslizar(screen.getByRole('main'), -100)
    expect(screen.getByText('a')).toBeTruthy()
  })
  it('a linha troca de parte num toque', () => {
    montar()
    fireEvent.click(screen.getByRole('button', { name: 'Outra' }))
    expect(screen.getByText('b')).toBeTruthy()
  })
})
