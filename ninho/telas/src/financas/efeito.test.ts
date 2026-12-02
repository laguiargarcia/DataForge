import { describe, expect, it } from 'vitest'
import { textoEfeito } from './efeito'

describe('textoEfeito', () => {
  it('sem transação que case, avisa que nenhuma tem o padrão', () => {
    expect(textoEfeito({ casa: 0, vence: 0, barradas: 0 }, 'Mercado'))
      .toEqual({ resumo: 'Nenhuma transação tem esse padrão por enquanto.', aviso: null })
  })
  it('conta no singular e no plural, e o que vale é o que vence menos o que o portão barra', () => {
    expect(textoEfeito({ casa: 1, vence: 1, barradas: 0 }, 'M').resumo).toBe('Casa 1 transação; vale em 1.')
    expect(textoEfeito({ casa: 5, vence: 4, barradas: 1 }, 'M').resumo).toBe('Casa 5 transações; vale em 3.')
  })
  it('o aviso de direção concorda com o número e cita a subcategoria', () => {
    expect(textoEfeito({ casa: 3, vence: 3, barradas: 1 }, 'Mercado').aviso).toMatch(/^1 delas é do lado oposto ao Tipo de «Mercado»/)
    expect(textoEfeito({ casa: 3, vence: 3, barradas: 2 }, 'Mercado').aviso).toMatch(/^2 delas são do lado/)
  })
})
