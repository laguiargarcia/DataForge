import { describe, expect, it } from 'vitest'
import { diaEHora, horaLocal } from './quando'

describe('quando', () => {
  it('diz o dia e a hora no fuso do aparelho, com dois dígitos', () => {
    expect(diaEHora(new Date(2026, 11, 10, 14, 32))).toBe('10/12 às 14:32')
    expect(diaEHora(new Date(2026, 0, 5, 0, 7))).toBe('05/01 às 00:07')
    expect(horaLocal(new Date(2026, 0, 5, 9, 0))).toBe('09:00')
  })
})
