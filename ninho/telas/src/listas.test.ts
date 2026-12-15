import { describe, expect, it } from 'vitest'
import { folgaDoTeclado } from './listas'

describe('folgaDoTeclado', () => {
  it('sem teclado, a parte visível é a janela inteira: nada cobre', () => {
    expect(folgaDoTeclado(852, { height: 852, offsetTop: 0 })).toBe(0)
  })
  it('com o teclado aberto, cobre o que falta da parte visível até o fim da janela', () => {
    expect(folgaDoTeclado(852, { height: 516.4, offsetTop: 0 })).toBe(336)
  })
  it('com a página rolada por baixo do teclado, desconta o quanto a parte visível desceu', () => {
    expect(folgaDoTeclado(852, { height: 516, offsetTop: 120 })).toBe(216)
  })
  it('nunca negativa (a parte visível maior que a janela, num zoom)', () => {
    expect(folgaDoTeclado(852, { height: 900, offsetTop: 0 })).toBe(0)
  })
})
