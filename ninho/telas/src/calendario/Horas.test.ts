import { describe, expect, it } from 'vitest'
import { faixa, type ComHoras } from './Horas'

const DIA = '2026-12-21'
const DEPOIS = '2026-12-22'
let n = 0
const item = (inicio: string, fim: string, de = DIA, ate = DIA): ComHoras => {
  n += 1
  return { id: String(n), tipo: 'compromisso', titulo: `c${n}`, de, ate, inicio, fim, dono: null, etiqueta_id: null, escondido: false, ocorrencia: de, feito: false }
}
const colunas = (itens: ComHoras[]) => faixa(itens, DIA).blocos.map(b => `${b.coluna}/${b.colunas}`)

describe('faixa', () => {
  it('os que se sobrepõem ficam lado a lado, e quem começa quando o outro acaba volta à coluna livre', () => {
    expect(colunas([item('09:00', '10:00'), item('09:30', '11:00'), item('10:00', '10:30')])).toEqual(['0/2', '1/2', '0/2'])
  })
  it('quem não se sobrepõe a ninguém fica com a largura toda', () => {
    expect(colunas([item('09:00', '10:00'), item('09:00', '10:00'), item('10:00', '11:00')])).toEqual(['0/2', '1/2', '0/1'])
  })
  it('um compromisso que passa da meia-noite ocupa em cada dia só a parte dele', () => {
    const jantar = [item('20:00', '00:30', DIA, DEPOIS)]
    expect(faixa(jantar, DIA)).toMatchObject({ blocos: [{ inicio: 1200, fim: 1440 }], primeira: 19, ultima: 24 })
    expect(faixa(jantar, DEPOIS)).toMatchObject({ blocos: [{ inicio: 0, fim: 30 }], primeira: 0, ultima: 4 })
  })
  it('um compromisso curto ocupa meia hora, sem passar do fim do dia', () => {
    expect(faixa([item('10:00', '10:05')], DIA).blocos[0]).toMatchObject({ inicio: 600, fim: 630 })
    expect(faixa([item('23:50', '23:55')], DIA).blocos[0]).toMatchObject({ inicio: 1410, fim: 1440 })
  })
  it('vai de uma hora antes do primeiro a uma depois do último', () => {
    expect(faixa([item('14:15', '16:00'), item('09:30', '10:00')], DIA)).toMatchObject({ primeira: 8, ultima: 17 })
  })
})
