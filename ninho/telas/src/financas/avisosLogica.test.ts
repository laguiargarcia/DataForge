import { describe, expect, it } from 'vitest'
import { idadeDoDado, textoAviso, tituloAvisos } from './avisosLogica'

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

describe('idadeDoDado', () => {
  // Instantes sem fuso são do fuso de quem roda o teste, como o dia que a frase mostra.
  const FIM = new Date(2026, 0, 15, 6, 3, 11)
  const depois = (horas: number) => new Date(FIM.getTime() + horas * 60 * 60 * 1000)
  const idade = (horas: number) => idadeDoDado(FIM.toISOString(), depois(horas))

  it('no mesmo dia e no dia seguinte, diz de quando é sem alarmar', () => {
    expect(idade(0)).toEqual({ texto: 'Última rodada boa há menos de um dia (15/01).', velho: false })
    expect(idade(23.9)).toEqual({ texto: 'Última rodada boa há menos de um dia (15/01).', velho: false })
    expect(idade(24)).toEqual({ texto: 'Última rodada boa há 1 dia (15/01).', velho: false })
    expect(idade(29.9)).toEqual({ texto: 'Última rodada boa há 1 dia (15/01).', velho: false })
  })
  it('30 horas sem rodada boa (a rodada diária não aconteceu), avisa que o dado pode estar velho', () => {
    const maisDeUmDia = { texto: 'A última rodada boa foi há mais de um dia (15/01): os dados podem estar velhos.', velho: true }
    expect(idade(30)).toEqual(maisDeUmDia)
    expect(idade(47.9)).toEqual(maisDeUmDia)
    expect(idade(48)).toEqual({ texto: 'A última rodada boa foi há 2 dias (15/01): os dados podem estar velhos.', velho: true })
    expect(idade(24 * 9 + 5).texto).toBe('A última rodada boa foi há 9 dias (15/01): os dados podem estar velhos.')
  })
  it('um relógio atrasado em relação ao servidor não dá dias negativos', () => {
    expect(idade(-3)).toEqual({ texto: 'Última rodada boa há menos de um dia (15/01).', velho: false })
  })
  it('sem rodada boa registrada, ou com um texto que não é um instante, diz que não há registro', () => {
    const semRegistro = { texto: 'Ainda sem registro de uma rodada boa do pipeline.', velho: false }
    expect(idadeDoDado(null, FIM)).toEqual(semRegistro)
    expect(idadeDoDado('ontem', FIM)).toEqual(semRegistro)
  })
})
