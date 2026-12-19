import { describe, expect, it } from 'vitest'
import type { Banco } from './api'
import { ofereceParado, pedeAtencao, rotuloDoEstado } from './bancosLogica'

const AGORA = new Date('2026-06-20T12:00:00Z')
const banco = (p: Partial<Banco>): Banco => ({
  numero: 1, pessoa_id: 'p-ana', banco: 'Banco Falso', estado: 'atualizado', parado_aceito: false, atualizado_em: '2026-06-20T05:00:00Z', contas: [], ...p,
})

describe('rotuloDoEstado', () => {
  it('diz cada estado em palavras', () => {
    expect(rotuloDoEstado(banco({}), AGORA)).toBe('Atualizado')
    expect(rotuloDoEstado(banco({ estado: 'reconectar' }), AGORA)).toBe('Precisa reconectar')
    expect(rotuloDoEstado(banco({ estado: 'esperando', atualizado_em: null }), AGORA)).toBe('Esperando a primeira coleta')
  })

  it('conta os dias inteiros desde a última atualização de um banco parado, aceito ou não', () => {
    expect(rotuloDoEstado(banco({ estado: 'sem_atualizar', atualizado_em: '2026-06-11T11:00:00Z' }), AGORA)).toBe('Parado há 9 dias')
    expect(rotuloDoEstado(banco({ estado: 'parado', atualizado_em: '2026-06-19T11:00:00Z' }), AGORA)).toBe('Parado há 1 dia')
    expect(rotuloDoEstado(banco({ estado: 'parado', atualizado_em: '2026-06-11T13:00:00Z' }), AGORA)).toBe('Parado há 8 dias')
  })

  it('sem a data, um banco parado é só Parado', () => {
    expect(rotuloDoEstado(banco({ estado: 'sem_atualizar', atualizado_em: null }), AGORA)).toBe('Parado')
  })
})

describe('pedeAtencao e ofereceParado', () => {
  it('pedem atenção o que parou sem a pessoa saber e o que precisa reconectar', () => {
    const pedem = (['atualizado', 'parado', 'sem_atualizar', 'reconectar', 'esperando'] as const).filter(estado => pedeAtencao(banco({ estado })))
    expect(pedem).toEqual(['sem_atualizar', 'reconectar'])
  })

  it('o interruptor aparece no banco parado e onde a marca já existe', () => {
    const oferecem = (['atualizado', 'parado', 'sem_atualizar', 'reconectar', 'esperando'] as const).filter(estado => ofereceParado(banco({ estado })))
    expect(oferecem).toEqual(['parado', 'sem_atualizar'])
    expect(ofereceParado(banco({ estado: 'atualizado', parado_aceito: true }))).toBe(true)   // voltou a atualizar: a marca se tira
  })
})
