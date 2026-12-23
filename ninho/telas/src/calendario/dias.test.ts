import { describe, expect, it } from 'vitest'
import {
  curto, diaLongo, doAparelho, entre, gradeDoMes, hora, horario, mesAoLado, minutos, nomeDoDia, proximaSegunda, semana, somar, tituloDaSemana, tituloDoDia, tituloDoMes,
} from './dias'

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

describe('a semana e o mês', () => {
  it('a semana vai de domingo a sábado, também na virada do ano', () => {
    const virada = ['2026-12-27', '2026-12-28', '2026-12-29', '2026-12-30', '2026-12-31', '2027-01-01', '2027-01-02']
    for (const dia of virada) expect(semana(dia)).toEqual(virada)
  })
  it.each([
    ['quatro', '2026-02-10', '2026-02-01', '2026-02-28', 28],
    ['cinco', '2026-12-21', '2026-11-29', '2027-01-02', 35],
    ['seis', '2027-01-15', '2026-12-27', '2027-02-06', 42],
  ])('um mês de %s semanas', (_, dia, de, ate, quantos) => {
    const grade = gradeDoMes(dia)
    expect([grade[0], grade.at(-1), grade.length]).toEqual([de, ate, quantos])
  })
  it('em trinta anos, a grade é de semanas inteiras e tem o mês todo, sem passar dos 42 dias que o servidor responde', () => {
    for (let mes = '2020-01-01'; mes < '2050-01-01'; mes = mesAoLado(mes, 1)) {
      const grade = gradeDoMes(mes)
      const doMes = grade.filter(d => d.slice(0, 7) === mes.slice(0, 7))
      expect([grade.length % 7, grade.length <= 42, nomeDoDia(grade[0])], mes).toEqual([0, true, 'dom'])
      expect(doMes.length, mes).toBe(entre(mes, mesAoLado(mes, 1)))
      expect(grade.indexOf(mes), mes).toBeLessThan(7)
    }
  })
  it('o mês ao lado passa de ano, e sai do dia 31 sem pular um mês', () => {
    expect(mesAoLado('2026-12-31', 1)).toBe('2027-01-01')
    expect(mesAoLado('2027-01-31', 1)).toBe('2027-02-01')
    expect(mesAoLado('2027-01-31', -1)).toBe('2026-12-01')
  })
  it('o título da semana diz os dois meses quando ela os junta, e o ano quando não é o de hoje', () => {
    expect(tituloDaSemana(HOJE, HOJE)).toBe('20 a 26 de dezembro')
    expect(tituloDaSemana('2026-12-01', HOJE)).toBe('29 de novembro a 5 de dezembro')
    expect(tituloDaSemana('2026-12-31', HOJE)).toBe('27 de dezembro a 2 de janeiro de 2027')
    expect(tituloDaSemana('2026-12-31', '2027-01-01')).toBe('27 de dezembro de 2026 a 2 de janeiro')
    expect(tituloDaSemana('2027-03-10', HOJE)).toBe('7 a 13 de março de 2027')
  })
  it('o título do mês', () => {
    expect(tituloDoMes('2027-03-10')).toBe('Março')
  })
})
