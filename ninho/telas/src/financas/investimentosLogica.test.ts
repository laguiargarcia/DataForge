import { describe, expect, it } from 'vitest'
import { type Holding } from './api'
import { APELIDO_MAXIMO, apelidoValido, detalhe, dia, esperaAplicar, titulo } from './investimentosLogica'

const HOLDING: Holding = {
  holding_uuid: 'uuid-falso', nome: 'CDB FALSO 110% CDI', apelido: null, instituicao: 'Banco Falso', subtipo: 'CDB',
  vencimento: '2027-01-15', valor: 1000, conta_no_investido: true,
}

describe('titulo', () => {
  it('é o apelido da pessoa, senão o nome publicado, senão um texto fixo', () => {
    expect(titulo({ ...HOLDING, apelido: 'Reserva' })).toBe('Reserva')
    expect(titulo(HOLDING)).toBe('CDB FALSO 110% CDI')
    expect(titulo({ ...HOLDING, nome: null })).toBe('Sem nome')
  })
})

describe('detalhe', () => {
  it('junta a instituição, o tipo e o vencimento', () => {
    expect(dia('2027-01-15')).toBe('15/01/2027')
    expect(detalhe(HOLDING)).toBe('Banco Falso · CDB · vence 15/01/2027')
  })
  it('pula o que o holding não tem e diz quando ele fica fora do Investido', () => {
    expect(detalhe({ ...HOLDING, instituicao: null, vencimento: null })).toBe('CDB')
    expect(detalhe({ ...HOLDING, subtipo: null, vencimento: null, conta_no_investido: false })).toBe('Banco Falso · fora do Investido')
    expect(detalhe({ ...HOLDING, instituicao: null, subtipo: null, vencimento: null })).toBe('')
  })
})

describe('esperaAplicar', () => {
  it('só quando há apelido e ele ainda não é o nome publicado', () => {
    expect(esperaAplicar(HOLDING)).toBe(false)
    expect(esperaAplicar({ ...HOLDING, apelido: 'Reserva' })).toBe(true)
    expect(esperaAplicar({ ...HOLDING, apelido: 'Reserva', nome: 'Reserva' })).toBe(false)
  })
})

describe('apelidoValido', () => {
  it('tira as pontas e recusa o vazio e o longo demais', () => {
    expect(apelidoValido('  Reserva ')).toBe('Reserva')
    expect(apelidoValido('   ')).toBeNull()
    expect(apelidoValido('x'.repeat(APELIDO_MAXIMO))).toBe('x'.repeat(APELIDO_MAXIMO))
    expect(apelidoValido('x'.repeat(APELIDO_MAXIMO + 1))).toBeNull()
  })
})
