import { describe, expect, it } from 'vitest'
import { textoAviso, tituloAvisos } from './avisos'

const DADO = { kind: 'data', key: 'raw.x: regra falsa', check: 'raw.x', rule: 'regra falsa', count: 3, date: '2026-01-15' }

describe('textoAviso', () => {
  it('o aviso de dado diz a checagem, a regra, a contagem e o dia da rodada', () => {
    expect(textoAviso(DADO)).toBe('Dado suspeito em raw.x: regra falsa (3), rodada de 15/01')
  })
  it('sem contagem ou sem dia, a frase fica sem eles', () => {
    expect(textoAviso({ ...DADO, count: undefined })).toBe('Dado suspeito em raw.x: regra falsa, rodada de 15/01')
    expect(textoAviso({ ...DADO, date: undefined })).toBe('Dado suspeito em raw.x: regra falsa (3)')
    expect(textoAviso({ ...DADO, date: 'ontem' })).toBe('Dado suspeito em raw.x: regra falsa (3)')
  })
  it('uma contagem zero aparece', () => {
    expect(textoAviso({ ...DADO, count: 0, date: undefined })).toBe('Dado suspeito em raw.x: regra falsa (0)')
  })
  it('sem a checagem ou sem a regra, vale a chave', () => {
    expect(textoAviso({ kind: 'data', key: 'chave falsa' })).toBe('Dado suspeito em chave falsa')
    expect(textoAviso({ kind: 'data', key: 'chave falsa', check: 'raw.x' })).toBe('Dado suspeito em chave falsa')
  })
  it('o aviso da rodada que falhou diz o dia e as tasks que falharam', () => {
    expect(textoAviso({ kind: 'run', key: 'failed', tasks: 'fetch, transform', date: '2026-01-16' }))
      .toBe('A rodada de 16/01 falhou: fetch, transform')
    expect(textoAviso({ kind: 'run', key: 'failed', tasks: 'fetch' })).toBe('A rodada falhou: fetch')
    expect(textoAviso({ kind: 'run', key: 'failed', date: '2026-01-16' })).toBe('A rodada de 16/01 falhou')
    expect(textoAviso({ kind: 'run', key: 'failed', date: 'ontem' })).toBe('A rodada falhou')
  })
  it('o aviso de outro tipo mostra a chave como veio', () => {
    expect(textoAviso({ kind: 'novo', key: 'chave falsa', date: '2026-01-16' })).toBe('chave falsa, rodada de 16/01')
    expect(textoAviso({ kind: 'novo', key: 'chave falsa' })).toBe('chave falsa')
  })
})

describe('tituloAvisos', () => {
  it('conta no singular e no plural', () => {
    expect(tituloAvisos(1)).toBe('1 aviso do pipeline')
    expect(tituloAvisos(2)).toBe('2 avisos do pipeline')
  })
})
