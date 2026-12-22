import { describe, expect, it } from 'vitest'
import { curto, diaLongo, doAparelho, entre, hora, horario, minutos, proximaSegunda, somar, tituloDoDia } from './dias'

const HOJE = '2026-12-21'   // segunda

describe('as contas de dia', () => {
  it('somar passa de mês, de ano e do 29 de fevereiro', () => {
    expect(somar('2026-12-31', 1)).toBe('2027-01-01')
    expect(somar('2027-01-01', -1)).toBe('2026-12-31')
    expect(somar('2028-02-28', 1)).toBe('2028-02-29')
  })
  it('entre conta os dias, e é o contrário de somar', () => {
    expect(entre(HOJE, '2026-12-24')).toBe(3)
    expect(entre(HOJE, somar(HOJE, -400))).toBe(-400)
  })
  it('um dia dito a partir de hoje', () => {
    expect([-1, 0, 1, 5].map(n => curto(somar(HOJE, n), HOJE))).toEqual(['ontem', 'hoje', 'amanhã', 'sáb 26'])
    expect(curto('2026-11-28', HOJE)).toBe('sáb 28 de nov')
    expect([-1, 0, 1, 5].map(n => tituloDoDia(somar(HOJE, n), HOJE))).toEqual(['Ontem', 'Hoje', 'Amanhã', 'Sáb 26'])
    expect(diaLongo(HOJE, HOJE)).toBe('seg, 21 de dezembro')
  })
  it('a próxima segunda vem sempre depois do dia, também numa segunda', () => {
    expect([0, 1, 5, 6, 7].map(n => proximaSegunda(somar(HOJE, n)))).toEqual(['2026-12-28', '2026-12-28', '2026-12-28', '2026-12-28', '2027-01-04'])
  })
  it('noutro ano, o dia diz o ano, também no mesmo mês', () => {
    expect(curto('2027-01-02', HOJE)).toBe('sáb 2 de jan de 2027')
    expect(curto('2027-12-26', HOJE)).toBe('dom 26 de dez de 2027')
    expect(tituloDoDia('2027-12-26', HOJE)).toBe('Dom 26, 2027')
    expect(diaLongo('2027-12-26', HOJE)).toBe('dom, 26 de dezembro de 2027')
    expect([tituloDoDia('2027-01-01', '2026-12-31'), diaLongo('2027-01-01', '2026-12-31')]).toEqual(['Amanhã', 'sex, 1 de janeiro de 2027'])
  })
})

describe('as contas de hora', () => {
  it('a hora vira minutos e volta; o fim do dia é 00:00', () => {
    expect(minutos('09:30')).toBe(570)
    expect(hora(570)).toBe('09:30')
    expect(hora(24 * 60)).toBe('00:00')
  })
  it('as horas de um compromisso dizem o dia da ponta que cai noutro', () => {
    const jantar = { de: HOJE, ate: '2026-12-22', inicio: '20:00', fim: '00:30' }
    expect(horario(jantar, HOJE, HOJE)).toBe('20:00 – amanhã 00:30')
    expect(horario(jantar, '2026-12-22', HOJE)).toBe('hoje 20:00 – 00:30')
    expect(horario({ ...jantar, ate: HOJE, fim: '21:00' }, HOJE, HOJE)).toBe('20:00 – 21:00')
  })
  it('acabar à meia-noite é acabar no fim do dia, sem falar do seguinte', () => {
    expect(horario({ de: HOJE, ate: '2026-12-22', inicio: '20:00', fim: '00:00' }, HOJE, HOJE)).toBe('20:00 – 00:00')
  })
})

it('doAparelho lê o dia e o minuto do relógio local', () => {
  expect(doAparelho(new Date(2026, 0, 5, 7, 8))).toEqual({ dia: '2026-01-05', minuto: 428 })
})
