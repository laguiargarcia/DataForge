import { describe, expect, it } from 'vitest'
import { type Historico, type Mudanca } from './api'
import { autorDe, frase } from './historicoLogica'

const H: Historico = { historico: [], pessoas: { 'p-ana': 'Ana', 'p-beto': 'Beto' }, contas: { 'conta-falsa': 'Conta Falsa' } }
const mudanca = (o_que: Mudanca['o_que'], antes: Mudanca['antes'], depois: Mudanca['depois']): Mudanca => ({
  id: 1, quando: '2026-12-10T14:32:00+00:00', autor: 'p-ana', o_que, chave: 'conta-falsa', antes, depois,
})
const MERCADO = { subcategoria: 'Mercado', categoria: 'Alimentação', tipo: 'Essencial' }
const FEIRA = { ...MERCADO, subcategoria: 'Feira' }

describe('frase', () => {
  it('diz o que a categoria era e o que ficou', () => {
    expect(frase(mudanca('categoria', null, MERCADO), H)).toBe('Criou a categoria Mercado (Alimentação, Essencial)')
    expect(frase(mudanca('categoria', MERCADO, FEIRA), H)).toBe('Mudou a categoria Mercado (Alimentação, Essencial) → Feira (Alimentação, Essencial)')
    expect(frase(mudanca('categoria', FEIRA, null), H)).toBe('Apagou a categoria Feira (Alimentação, Essencial)')
  })
  it('diz a subcategoria de antes e a de depois de uma correção', () => {
    expect(frase(mudanca('correcao', null, { subcategoria: 'Mercado' }), H)).toBe('Corrigiu um lançamento para Mercado')
    expect(frase(mudanca('correcao', { subcategoria: 'Mercado' }, { subcategoria: 'Feira' }), H)).toBe('Corrigiu um lançamento: Mercado → Feira')
    expect(frase(mudanca('correcao', { subcategoria: 'Feira' }, null), H)).toBe('Desfez a correção de um lançamento (era Feira)')
  })
  it('diz de quem a conta era e de quem ficou, pelo nome da conta e das pessoas', () => {
    expect(frase(mudanca('dono', null, { pessoa: 'p-ana' }), H)).toBe('Dono de Conta Falsa: ninguém → Ana')
    expect(frase(mudanca('dono', { pessoa: 'p-ana' }, { pessoa: 'p-caio' }), H)).toBe('Dono de Conta Falsa: Ana → alguém que saiu do ninho')
    expect(frase({ ...mudanca('dono', { pessoa: 'p-beto' }, null), chave: 'outra' }, H))
      .toBe('Dono de uma conta que não está mais publicada: Beto → ninguém')
  })
})

describe('autorDe', () => {
  it('é o nome, o comando do servidor sem autor, ou quem saiu da casa', () => {
    const m = mudanca('dono', null, { pessoa: 'p-ana' })
    expect(autorDe(m, H)).toBe('Ana')
    expect(autorDe({ ...m, autor: null }, H)).toBe('o comando do servidor')
    expect(autorDe({ ...m, autor: 'p-caio' }, H)).toBe('alguém que saiu do ninho')
  })
})
