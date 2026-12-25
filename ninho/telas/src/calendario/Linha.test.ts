import { expect, it } from 'vitest'
import type { ItemDoDia } from './api'
import { detalhe } from './Linha'

const HOJE = '2026-12-21'
const item = (parte: Partial<ItemDoDia>): ItemDoDia => ({
  id: '1', tipo: 'afazer', titulo: 'x', de: HOJE, ate: HOJE, inicio: null, fim: null, dono: null, etiqueta_id: null, escondido: false, ocorrencia: HOJE, feito: false, ...parte,
})

it('o afazer de um dia não diz nada; o de vários diz até quando, e o último dia se anuncia', () => {
  expect(detalhe(item({}), HOJE, HOJE)).toBe('')
  expect(detalhe(item({ ate: '2026-12-24' }), HOJE, HOJE)).toBe('até qui 24')
  expect(detalhe(item({ de: '2026-12-19' }), HOJE, HOJE)).toBe('último dia, até hoje')
  expect(detalhe(item({ ate: '2026-12-24' }), '2026-12-24', HOJE)).toBe('último dia')
})

it('o lembrete e o dia inteiro dizem o que são', () => {
  expect(detalhe(item({ tipo: 'lembrete' }), HOJE, HOJE)).toBe('lembrete')
  expect(detalhe(item({ tipo: 'compromisso', ate: '2026-12-22' }), HOJE, HOJE)).toBe('dia inteiro · até amanhã')
})

it('um compromisso com horas que toma o dia diz quando começou e quando acaba', () => {
  const viagem = item({ tipo: 'compromisso', de: '2026-12-20', ate: '2026-12-22', inicio: '08:00', fim: '18:00' })
  expect(detalhe(viagem, HOJE, HOJE)).toBe('ontem 08:00 – amanhã 18:00')
})
