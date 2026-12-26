import { describe, expect, it } from 'vitest'
import type { Eu } from '../eu'
import { avisoDaCopia, avisoSoLeitura, deQuemInicial, deQuemValido, extratosSoLeitura, opcoesDeQuem, SEM_DONO } from './deQuem'

const admin: Eu = { id: 'id-ana', nome: 'ana', modulos: ['financas'], admin: true }
const outra: Eu = { id: 'id-beto', nome: 'beto', modulos: ['financas'], admin: false }
const pessoas = [{ id: 'id-ana', nome: 'ana' }, { id: 'id-beto', nome: 'beto' }]

describe('deQuemInicial', () => {
  it('sem ?pessoa= é quem entrou', () => {
    expect(deQuemInicial(admin, null)).toBeNull()
  })
  it('o admin abre na pessoa do endereço, ou nas linhas sem dono', () => {
    expect(deQuemInicial(admin, 'id-beto')).toBe('id-beto')
    expect(deQuemInicial(admin, SEM_DONO)).toBe(SEM_DONO)
  })
  it('o próprio id é o mesmo que não pedir', () => {
    expect(deQuemInicial(admin, 'id-ana')).toBeNull()
  })
  it('quem não é admin nunca olha outra pessoa, nem pelo endereço', () => {
    expect(deQuemInicial(outra, 'id-ana')).toBeNull()
    expect(deQuemInicial(outra, SEM_DONO)).toBeNull()
  })
  it('um ?pessoa= vazio é como não pedir', () => {
    expect(deQuemInicial(admin, '')).toBeNull()
  })
})

describe('deQuemValido', () => {
  it('fica com uma pessoa da casa e com as linhas sem dono', () => {
    expect(deQuemValido('id-beto', pessoas)).toBe('id-beto')
    expect(deQuemValido(SEM_DONO, pessoas)).toBe(SEM_DONO)
    expect(deQuemValido(null, pessoas)).toBeNull()
  })
  it('uma pessoa que a casa não tem volta para quem entrou', () => {
    expect(deQuemValido('id-que-ninguem-tem', pessoas)).toBeNull()
  })
})

describe('opcoesDeQuem', () => {
  it('quem entrou primeiro, as outras pessoas, e por fim as linhas sem dono', () => {
    expect(opcoesDeQuem(admin, pessoas, null)).toEqual([
      { valor: '', rotulo: 'ana (você)' },
      { valor: 'id-beto', rotulo: 'beto' },
      { valor: SEM_DONO, rotulo: 'Sem dono' },
    ])
  })
  it('sem a lista de pessoas, a escolhida ainda aparece, para o seletor mostrar o que a tela mostra', () => {
    expect(opcoesDeQuem(admin, null, 'id-beto')).toEqual([
      { valor: '', rotulo: 'ana (você)' },
      { valor: 'id-beto', rotulo: 'Outra pessoa' },
      { valor: SEM_DONO, rotulo: 'Sem dono' },
    ])
    expect(opcoesDeQuem(admin, null, SEM_DONO)).toHaveLength(2)
  })
})

describe('avisoSoLeitura', () => {
  it('diz de quem são os dados e que nada se grava em nome dela', () => {
    expect(avisoSoLeitura('id-beto', pessoas)).toBe(
      'Você está vendo as finanças de beto, só para ler.')
  })
  it('sem a lista de pessoas, não sabe o nome', () => {
    expect(avisoSoLeitura('id-beto', null)).toContain('de outra pessoa, só para ler')
  })
  it('as linhas sem dono dizem onde se marca o dono', () => {
    expect(avisoSoLeitura(SEM_DONO, pessoas)).toBe(
      'Você está vendo as contas sem dono, só para ler.')
  })
})

describe('avisoDaCopia', () => {
  it('diz de quando é o que o aparelho leu, na hora do aparelho, e o que pede rede', () => {
    expect(avisoDaCopia(new Date(2026, 11, 25, 14, 32).toISOString())).toBe(
      'O ninho não respondeu: você vê o que este aparelho leu em 25/12 às 14:32. Mudar, enviar e aplicar pedem rede.')
  })
})

describe('extratosSoLeitura', () => {
  it('de outra pessoa, os extratos são dela; das contas sem dono, se enviam nos do admin', () => {
    expect(extratosSoLeitura('id-beto')).toContain('ficam com quem os enviou')
    expect(extratosSoLeitura(SEM_DONO)).toContain('se envia nos seus Extratos: nos Ajustes')
  })
})
