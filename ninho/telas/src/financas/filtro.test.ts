import { describe, expect, it } from 'vitest'
import type { Transacao } from './api'
import { andar, anosDe, bancosDe, categoriasDe, contasDe, entre, escolhidosEm, filtrar, haFiltro, maisDeUmAno, opcoesDeMes, SEM_BANCO, SEM_CATEGORIA, SEM_FILTRO, umMes, vizinho } from './filtro'

const t = (id: string, descricao: string, categoria: string | null, conta = 'BANK', banco: string | null = 'Banco Azul',
  date = '2026-06-01'): Transacao => ({
  id, date, anomes_key: 202606, description_normalized: descricao, amount_signed: -1,
  account_type: conta, categoria, subcategoria: null, corrigida: false, banco, revisado: true,
})
const txs = [t('a', 'PADARIA SÃO JOÃO', 'Alimentação', 'BANK', 'Banco Azul', '2026-06-30'),
  t('b', 'Posto Shell', 'Transporte', 'CREDIT', 'Banco Verde', '2026-05-31'),
  t('c', 'Mercado Central', 'Alimentação', 'CREDIT', 'Banco Azul', '2026-05-01T09:00:00'),
  t('d', 'Pix desconhecido', null, 'BANK', null, '2025-12-31')]
const ids = (l: Transacao[]) => l.map(x => x.id)

describe('maisDeUmAno', () => {
  it('é falso com um ano só ou sem linha, e verdadeiro quando a lista junta dois anos', () => {
    expect(maisDeUmAno([])).toBe(false)
    expect(maisDeUmAno(txs.slice(0, 3))).toBe(false)
    expect(maisDeUmAno(txs)).toBe(true)
  })
})

describe('filtrar', () => {
  it('sem filtro devolve tudo, na ordem de entrada', () => {
    expect(ids(filtrar(txs, SEM_FILTRO))).toEqual(['a', 'b', 'c', 'd'])
  })
  it('a busca ignora maiúsculas, acentos e espaços nas pontas', () => {
    expect(ids(filtrar(txs, { ...SEM_FILTRO, busca: '  sao joao ' }))).toEqual(['a'])
    expect(ids(filtrar(txs, { ...SEM_FILTRO, busca: 'MERCADO' }))).toEqual(['c'])
    expect(filtrar(txs, { ...SEM_FILTRO, busca: 'nada' })).toEqual([])
  })
  it('o período inclui os dois dias das pontas, e uma ponta só limita daquele lado', () => {
    expect(ids(filtrar(txs, { ...SEM_FILTRO, de: '2026-05-01', ate: '2026-05-31' }))).toEqual(['b', 'c'])
    expect(ids(filtrar(txs, { ...SEM_FILTRO, de: '2026-05-31' }))).toEqual(['a', 'b'])
    expect(ids(filtrar(txs, { ...SEM_FILTRO, ate: '2026-05-01' }))).toEqual(['c', 'd'])
    expect(filtrar(txs, { ...SEM_FILTRO, de: '2026-07-01' })).toEqual([])
  })
  it('filtra por categoria, com a sem categoria à parte', () => {
    expect(ids(filtrar(txs, { ...SEM_FILTRO, categoria: 'Alimentação' }))).toEqual(['a', 'c'])
    expect(ids(filtrar(txs, { ...SEM_FILTRO, categoria: SEM_CATEGORIA }))).toEqual(['d'])
  })
  it('filtra por banco, com a conta sem banco à parte', () => {
    expect(ids(filtrar(txs, { ...SEM_FILTRO, banco: 'Banco Azul' }))).toEqual(['a', 'c'])
    expect(ids(filtrar(txs, { ...SEM_FILTRO, banco: SEM_BANCO }))).toEqual(['d'])
  })
  it('filtra por tipo de conta', () => {
    expect(ids(filtrar(txs, { ...SEM_FILTRO, conta: 'CREDIT' }))).toEqual(['b', 'c'])
  })
  it('os filtros se somam', () => {
    expect(ids(filtrar(txs, { ...SEM_FILTRO, busca: 'mercado', categoria: 'Alimentação', conta: 'CREDIT', banco: 'Banco Azul' }))).toEqual(['c'])
    expect(filtrar(txs, { ...SEM_FILTRO, busca: 'mercado', categoria: 'Alimentação', conta: 'BANK' })).toEqual([])
    expect(filtrar(txs, { ...SEM_FILTRO, busca: 'mercado', banco: 'Banco Verde' })).toEqual([])
    expect(filtrar(txs, { ...SEM_FILTRO, busca: 'mercado', ate: '2026-04-30' })).toEqual([])
  })
})

describe('o que a tela oferece', () => {
  it('categorias em ordem, com a sem categoria primeiro só se houver', () => {
    expect(categoriasDe(txs)).toEqual([SEM_CATEGORIA, 'Alimentação', 'Transporte'])
    expect(categoriasDe(txs.slice(0, 2))).toEqual(['Alimentação', 'Transporte'])
  })
  it('bancos em ordem, com o sem banco primeiro só se houver', () => {
    expect(bancosDe(txs)).toEqual([SEM_BANCO, 'Banco Azul', 'Banco Verde'])
    expect(bancosDe(txs.slice(0, 2))).toEqual(['Banco Azul', 'Banco Verde'])
  })
  it('tipos de conta sem repetir', () => {
    expect(contasDe(txs)).toEqual(['BANK', 'CREDIT'])
  })
  it('"só não revisadas" tira as que a pessoa já revisou', () => {
    const marcadas = txs.map(t => ({ ...t, revisado: t.id === 'b' }))
    expect(ids(filtrar(marcadas, { ...SEM_FILTRO, naoRevisadas: true }))).toEqual(['a', 'c', 'd'])
    expect(ids(filtrar(marcadas, { ...SEM_FILTRO, naoRevisadas: true, conta: 'CREDIT' }))).toEqual(['c'])
  })
  it('escolhidosEm conta a busca, o período (uma vez, com uma ponta ou duas), a categoria, o banco, a conta e o "só não revisadas"', () => {
    expect(escolhidosEm(SEM_FILTRO)).toBe(0)
    expect(escolhidosEm({ ...SEM_FILTRO, busca: '  ' })).toBe(0)
    expect(escolhidosEm({ ...SEM_FILTRO, busca: 'mercado' })).toBe(1)
    expect(escolhidosEm({ ...SEM_FILTRO, de: '2026-05-01' })).toBe(1)
    expect(escolhidosEm({ ...SEM_FILTRO, ate: '2026-05-31' })).toBe(1)
    expect(escolhidosEm({ ...SEM_FILTRO, de: '2026-05-01', ate: '2026-05-31' })).toBe(1)
    expect(escolhidosEm({ busca: 'x', de: '2026-05-01', ate: '', categoria: 'Groceries', banco: 'Banco Azul', conta: 'BANK', naoRevisadas: true })).toBe(6)
  })

  it('haFiltro vê busca só de espaços como nenhuma, e qualquer outro filtro como filtro', () => {
    expect(haFiltro(SEM_FILTRO)).toBe(false)
    expect(haFiltro({ ...SEM_FILTRO, busca: '  ' })).toBe(false)
    expect(haFiltro({ ...SEM_FILTRO, conta: 'BANK' })).toBe(true)
    expect(haFiltro({ ...SEM_FILTRO, banco: SEM_BANCO })).toBe(true)
    expect(haFiltro({ ...SEM_FILTRO, ate: '2026-05-31' })).toBe(true)
  })
})

describe('meses', () => {
  const meses = ['2026-06', '2026-03', '2025-12']
  it('o vizinho é o mês existente mais perto, mesmo com buraco', () => {
    expect(vizinho(meses, '2026-06', -1)).toBe('2026-03')
    expect(vizinho(meses, '2026-03', 1)).toBe('2026-06')
    expect(vizinho(meses, '2026-04', -1)).toBe('2026-03')
    expect(vizinho(meses, '2026-04', 1)).toBe('2026-06')
  })
  it('nas pontas não há vizinho', () => {
    expect(vizinho(meses, '2026-06', 1)).toBeNull()
    expect(vizinho(meses, '2025-12', -1)).toBeNull()
    expect(vizinho([], '2026-06', -1)).toBeNull()
  })
  it('o seletor tem os meses que existem e o aberto, do mais recente ao mais antigo', () => {
    expect(opcoesDeMes(meses, '2026-03')).toEqual(meses)
    expect(opcoesDeMes(meses, '2026-07')).toEqual(['2026-07', ...meses])
  })
  it('um mês só anda para o vizinho que existe, e para nas pontas', () => {
    expect(andar(umMes('2026-06'), -1, meses)).toEqual(umMes('2026-03'))
    expect(andar(umMes('2026-03'), 1, meses)).toEqual(umMes('2026-06'))
    expect(andar(umMes('2026-06'), 1, meses)).toBeNull()
    expect(andar(umMes('2025-12'), -1, meses)).toBeNull()
  })
  it('um período só aumenta: para trás recua o inicial, para a frente avança o final', () => {
    const periodo = { de: '2026-03', ate: '2026-03' }
    const maior = { de: '2025-12', ate: '2026-03' }
    expect(andar({ de: '2026-03', ate: '2026-06' }, -1, meses)).toEqual({ de: '2025-12', ate: '2026-06' })
    expect(andar(maior, 1, meses)).toEqual({ de: '2025-12', ate: '2026-06' })
    expect(andar(maior, -1, meses)).toBeNull()
    expect(andar({ de: '2025-12', ate: '2026-06' }, 1, meses)).toBeNull()
    expect(andar(periodo, 1, meses)).toEqual(umMes('2026-06'))
  })
  it('sem a lista de meses anda um mês do calendário', () => {
    expect(andar(umMes('2026-01'), -1, null)).toEqual(umMes('2025-12'))
    expect(andar({ de: '2026-01', ate: '2026-02' }, -1, null)).toEqual({ de: '2025-12', ate: '2026-02' })
    expect(andar({ de: '2026-01', ate: '2026-12' }, 1, null)).toEqual({ de: '2026-01', ate: '2027-01' })
  })
  it('o período entre dois meses não depende da ordem dos toques', () => {
    expect(entre('2026-06', '2026-03')).toEqual({ de: '2026-03', ate: '2026-06' })
    expect(entre('2026-03', '2026-06')).toEqual({ de: '2026-03', ate: '2026-06' })
    expect(entre('2026-03', '2026-03')).toEqual(umMes('2026-03'))
  })
  it('a grade tem os doze meses de cada ano tocado, o ano mais recente primeiro', () => {
    const grade = anosDe(meses)
    expect(grade.map(a => a.ano)).toEqual(['2026', '2025'])
    expect(grade[0].meses).toHaveLength(12)
    expect([grade[0].meses[0], grade[1].meses[11]]).toEqual(['2026-01', '2025-12'])
  })
})
