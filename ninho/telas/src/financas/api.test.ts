import { afterEach, describe, expect, it, vi } from 'vitest'
import { ErroPedido } from '../pedido'
import { andamento, andamentoExtrato, enviarPdf, lerExtratos, pedirJobExtrato, apagarCategoria, desfazerExplicacao, explicar, lerConferencia, apagarRegra, corrigir, desfazer, salvarCategoria, salvarRegra, lerAvisos, lerEdicoes, lerInvestimentos, lerMeses, lerResumo, lerTransacoes } from './api'

const resposta = (status: number, corpo?: unknown) =>
  new Response(corpo === undefined ? null : JSON.stringify(corpo), { status })

function falso(...respostas: Response[]) {
  const f = vi.fn(async (_url: string, _opcoes?: RequestInit) => respostas.shift()!)
  vi.stubGlobal('fetch', f)
  return f
}

afterEach(() => vi.unstubAllGlobals())

describe('api', () => {
  it('pede as transações do mês, relativo à página', async () => {
    const f = falso(resposta(200, { mes: '2026-06', transacoes: [{ id: 'a' }] }))
    expect(await lerTransacoes('2026-06', null)).toEqual([{ id: 'a' }])
    expect(f.mock.calls[0][0]).toBe('api/financas/transacoes?mes=2026-06')
  })

  it('as seis leituras levam a pessoa escolhida pelo admin, e as linhas sem dono, no endereço', async () => {
    const f = falso(...Array.from({ length: 12 }, () => resposta(200, { transacoes: [], meses: [] })))
    for (const pessoa of ['id beto/1', 'sem-dono']) {
      await lerTransacoes('2026-06', pessoa)
      await lerMeses(pessoa)
      await lerResumo('2026-06', '2026-06', pessoa)
      await lerEdicoes(pessoa)
      await lerInvestimentos(pessoa)
      await lerConferencia(pessoa)
    }
    expect(f.mock.calls.map(([u]) => u)).toEqual(['id%20beto%2F1', 'sem-dono'].flatMap(p => [
      `api/financas/transacoes?mes=2026-06&pessoa=${p}`, `api/financas/meses?pessoa=${p}`,
      `api/financas/resumo?mes=2026-06&pessoa=${p}`, `api/financas/edicoes?pessoa=${p}`,
      `api/financas/investimentos?pessoa=${p}`, `api/financas/conferencia?pessoa=${p}`,
    ]))
  })

  it('pede os avisos pendentes do pipeline', async () => {
    const corpo = { avisos: [{ kind: 'data', key: 'raw.x: regra falsa' }], ultima_rodada_boa: '2026-01-15T09:03:11+00:00' }
    const f = falso(resposta(200, corpo))
    expect(await lerAvisos()).toEqual(corpo)
    expect(f.mock.calls[0][0]).toBe('api/financas/avisos')
  })

  it('pede os meses que existem', async () => {
    const f = falso(resposta(200, { meses: ['2026-06', '2026-05'] }))
    expect(await lerMeses(null)).toEqual(['2026-06', '2026-05'])
    expect(f.mock.calls[0][0]).toBe('api/financas/meses')
  })

  it('grava e desfaz a correção com o id no corpo, nunca no endereço', async () => {
    const f = falso(resposta(200, { transacao_id: 'a/..', subcategoria: 'Mercado' }), resposta(204))
    await corrigir('a/..', 'Mercado')
    await desfazer('a/..')
    expect(f.mock.calls.map(([u]) => u)).toEqual(['api/financas/correcoes', 'api/financas/correcoes'])
    expect(f.mock.calls[0][1]).toMatchObject({ method: 'PUT', body: JSON.stringify({ transacao_id: 'a/..', subcategoria: 'Mercado' }) })
    expect(f.mock.calls[1][1]).toMatchObject({ method: 'DELETE', body: JSON.stringify({ transacao_id: 'a/..' }) })
  })

  it('um 204 não tem corpo', async () => {
    falso(resposta(204))
    await expect(desfazer('a')).resolves.toBeUndefined()
  })

  it('a recusa traz a mensagem do servidor e o status', async () => {
    falso(resposta(422, { detail: 'categoria desconhecida' }))
    const erro = await corrigir('a', 'x').catch(e => e)
    expect(erro).toBeInstanceOf(ErroPedido)
    expect([erro.message, erro.status]).toEqual(['categoria desconhecida', 422])
  })

  it('sem mensagem do servidor, diz o status', async () => {
    falso(new Response('<html>', { status: 502 }))
    await expect(andamento('r1', 20)).rejects.toThrow('HTTP 502')
  })

  it('o andamento pede a espera', async () => {
    const f = falso(resposta(200, { run_id: 'r1', state: 'running' }))
    await andamento('r1', 20)
    expect(f.mock.calls[0][0]).toBe('api/financas/aplicar/r1?esperar=20')
  })

  it('pede o resumo do mês, relativo à página', async () => {
    const f = falso(resposta(200, { mes: '2026-06', entrou: null, categorias: [] }))
    expect((await lerResumo('2026-06', '2026-06', null)).categorias).toEqual([])
    expect(f.mock.calls[0][0]).toBe('api/financas/resumo?mes=2026-06')
  })

  it('pede o resumo de um período com o mês final em ?ate=, antes da pessoa', async () => {
    const f = falso(resposta(200, { mes: '2026-03', categorias: [] }), resposta(200, { mes: '2026-03', categorias: [] }))
    await lerResumo('2026-03', '2026-06', null)
    await lerResumo('2026-03', '2026-06', 'beto')
    expect(f.mock.calls.map(([u]) => u)).toEqual(['api/financas/resumo?mes=2026-03&ate=2026-06', 'api/financas/resumo?mes=2026-03&ate=2026-06&pessoa=beto'])
  })

  it('cria e muda categorias e regras, com o nome antigo num segmento só', async () => {
    const f = falso(resposta(201, {}), resposta(200, {}), resposta(204), resposta(200, { regra: {}, efeito: null }), resposta(200, {}), resposta(204))
    await salvarCategoria(null, { subcategoria: 'a', categoria: 'b', tipo: 'Fixo' })
    await salvarCategoria('a/..', { subcategoria: 'c', categoria: 'b', tipo: 'Fixo' })
    await apagarCategoria('c d')
    await salvarRegra(null, { padrao: 'x', subcategoria: 'a' })
    await salvarRegra('x/y', { padrao: 'z', subcategoria: 'a' })
    await apagarRegra('z')
    expect(f.mock.calls.map(([u, o]) => `${o?.method} ${u}`)).toEqual([
      'POST api/financas/categorias', 'PUT api/financas/categorias/a%2F%2E%2E', 'DELETE api/financas/categorias/c%20d',
      'POST api/financas/regras', 'PUT api/financas/regras/x%2Fy', 'DELETE api/financas/regras/z',
    ])
    expect(JSON.parse(f.mock.calls[0][1]!.body as string)).toEqual({ subcategoria: 'a', categoria: 'b', tipo: 'Fixo' })
  })

  it('lê a conferência: cada tabela pode vir null', async () => {
    const corpo = { intervalos: null, suspeitos: [], explicacoes: [] }
    const f = falso(resposta(200, corpo))
    expect(await lerConferencia(null)).toEqual(corpo)
    expect(f.mock.calls[0][0]).toBe('api/financas/conferencia')
  })

  it('grava e apaga a explicação com a conta e o instante no corpo, nunca no endereço', async () => {
    const f = falso(resposta(200, { conta: 'conta 1+x', ate: 'x', diferenca: 1, motivo: 'tarifa' }), resposta(204))
    const ate = '2026-09-08T15:30:00.123456+00:00'
    await explicar('conta 1+x', ate, 'tarifa')
    await desfazerExplicacao('conta 1+x', ate)
    expect(f.mock.calls.map(([u]) => u)).toEqual(['api/financas/explicacoes', 'api/financas/explicacoes'])
    expect(f.mock.calls[0][1]).toMatchObject({ method: 'PUT', body: JSON.stringify({ conta: 'conta 1+x', ate, motivo: 'tarifa' }) })
    expect(f.mock.calls[1][1]).toMatchObject({ method: 'DELETE', body: JSON.stringify({ conta: 'conta 1+x', ate }) })
  })

  it('lê os extratos enviados', async () => {
    const f = falso(resposta(200, { arquivos: [{ arquivo: 'a.pdf' }] }))
    expect(await lerExtratos()).toEqual([{ arquivo: 'a.pdf' }])
    expect(f.mock.calls[0][0]).toBe('api/financas/extratos')
  })

  it('envia o PDF cru, com o nome na consulta e o tipo application/pdf', async () => {
    const f = falso(resposta(201, { arquivo: 'meu extrato&1.pdf' }))
    const pdf = new Blob(['%PDF-falso'], { type: 'application/pdf' })
    await enviarPdf(pdf, 'meu extrato&1.pdf')
    const [url, opcoes] = f.mock.calls[0]
    expect(url).toBe('api/financas/extratos?nome=meu%20extrato%261.pdf')
    expect(opcoes).toMatchObject({ method: 'POST', body: pdf })
    expect(new Headers(opcoes!.headers).get('content-type')).toBe('application/pdf')
  })

  it('pede o job de novo e acompanha a execução pelo id num segmento só', async () => {
    const f = falso(resposta(202, { run_id: 'r1', state: 'pending' }), resposta(200, { run_id: 'r1', state: 'running' }))
    await pedirJobExtrato()
    await andamentoExtrato('r1', 20)
    expect(f.mock.calls.map(c => [c[1]?.method, c[0]])).toEqual([
      ['POST', 'api/financas/extratos/job'], ['GET', 'api/financas/extratos/r1?esperar=20']])
  })
})
