import { afterEach, describe, expect, it, vi } from 'vitest'
import {
  adicionar, apagar, apagarLista, categorizar, chave, criarLista, desfazerLimpeza, editarLista, foraDaLista, indice, lerHistorico, lerItens, lerListas,
  limparComprados, marcar, porCorredor, separar, sugerir, type Comprado, type Item, type Lista,
} from './api'

const resposta = (status: number, corpo?: unknown) =>
  new Response(corpo === undefined ? null : JSON.stringify(corpo), { status })

function falso(...respostas: Response[]) {
  const f = vi.fn(async (_url: string, _opcoes?: RequestInit) => respostas.shift()!)
  vi.stubGlobal('fetch', f)
  return f
}

const item = (texto: string, comprado = false, lista_id = 'm'): Item => ({
  id: texto, texto, comprado, adicionado_por: '', criado_em: '2026-11-24T10:00:00+00:00',
  comprado_em: comprado ? '2026-11-24T11:00:00+00:00' : null, lista_id, categoria: null,
})

const comprado = (texto: string, vezes: number, lista_id = 'm'): Comprado => ({
  lista_id, texto, comprado_em: '2026-11-24T11:00:00+00:00', vezes,
})

describe('por corredor (df-mjn1g)', () => {
  const em = (texto: string, categoria: string | null): Item => ({ ...item(texto), categoria })

  it('agrupa na ordem dos corredores, sem corredor no fim, e cada grupo mantém a ordem que veio', () => {
    const grupos = porCorredor([em('sabão', 'Limpeza'), em('pilha', null), em('alface', 'Hortifrúti'), em('detergente', 'Limpeza')])
    expect(grupos.map(g => [g.corredor, g.itens.map(i => i.texto)])).toEqual([
      ['Hortifrúti', ['alface']], ['Limpeza', ['sabão', 'detergente']], [null, ['pilha']],
    ])
  })

  it('um corredor que a tela não conhece vai para os sem corredor, e nada some', () => {
    expect(porCorredor([em('x', 'Farmácia'), em('y', null)])).toEqual([{ corredor: null, itens: [em('x', 'Farmácia'), em('y', null)] }])
    expect(porCorredor([])).toEqual([])
  })

  it('mudar o corredor manda só a categoria', async () => {
    const f = falso(resposta(200, em('alface', 'Hortifrúti')))
    expect((await categorizar('a/b', 'Hortifrúti')).categoria).toBe('Hortifrúti')
    expect(f.mock.calls[0][0]).toBe('api/lista/itens/a%2Fb')
    expect(f.mock.calls[0][1]).toMatchObject({ method: 'PATCH', body: JSON.stringify({ categoria: 'Hortifrúti' }) })
  })
})

describe('frequentes e sugestões (df-w96xp)', () => {
  it('a chave compara sem acento nem caixa', () => {
    expect(chave('Açúcar')).toBe(chave('acucar'))
    expect(chave('PÃO')).toBe(chave('pão'))
    expect(chave('cafe\u0301')).toBe(chave('café'))
    expect(chave('pão')).not.toBe(chave('pá'))
  })

  it('o histórico de uma lista deixa de fora o que já está nela, sem olhar acento nem caixa', () => {
    const historico = [comprado('Açúcar', 1), comprado('leite', 1), comprado('pilha', 1, 'd')]
    expect(foraDaLista(historico, 'm', [item('acucar')]).map(c => c.texto)).toEqual(['leite'])
  })

  it('com o campo vazio sugere os mais comprados; digitando, os que contêm o digitado sem acento', () => {
    const historico = [comprado('ovo', 1), comprado('açúcar', 3), comprado('pão', 5), comprado('açaí', 3)]
    expect(sugerir(historico, '', 3).map(c => c.texto)).toEqual(['pão', 'açúcar', 'açaí'])
    expect(sugerir(historico, ' acucar ', 8).map(c => c.texto)).toEqual(['açúcar'])
    expect(sugerir(historico, 'AÇ', 8).map(c => c.texto)).toEqual(['açúcar', 'açaí'])
    expect(sugerir(historico, 'xyz', 8)).toEqual([])
    expect(historico.map(c => c.texto)).toEqual(['ovo', 'açúcar', 'pão', 'açaí'])   // não reordena o que recebeu
  })
})

const lista = (id: string, marcas: Partial<Lista> = {}): Lista => ({
  id, nome: id, icone: '🛒', cor: '#addcaa', fixada: false, arquivada: false, ...marcas,
})

afterEach(() => vi.unstubAllGlobals())

describe('api da lista', () => {
  it('lê os itens, relativo à página', async () => {
    const f = falso(resposta(200, { itens: [item('pão')] }))
    expect(await lerItens()).toEqual([item('pão')])
    expect(f.mock.calls[0][0]).toBe('api/lista/itens')
    expect(f.mock.calls[0][1]).toEqual({ method: 'GET' })
  })

  it('adiciona com o texto e a lista em JSON', async () => {
    const f = falso(resposta(201, item('leite')))
    expect(await adicionar('leite', 'm')).toEqual(item('leite'))
    const [url, opcoes] = f.mock.calls[0]
    expect(url).toBe('api/lista/itens')
    expect(opcoes).toMatchObject({ method: 'POST', body: JSON.stringify({ texto: 'leite', lista_id: 'm' }) })
    expect(new Headers(opcoes!.headers).get('content-type')).toBe('application/json')
  })

  it('marca com o id num segmento só', async () => {
    const f = falso(resposta(200, item('ovos', true)))
    expect((await marcar('a/..', true)).comprado).toBe(true)
    const [url, opcoes] = f.mock.calls[0]
    expect(url).toBe('api/lista/itens/a%2F%2E%2E')
    expect(opcoes).toMatchObject({ method: 'PATCH', body: JSON.stringify({ comprado: true }) })
  })

  it('apagar responde 204, sem corpo', async () => {
    const f = falso(resposta(204))
    await expect(apagar('x1')).resolves.toBeUndefined()
    expect(f.mock.calls[0]).toEqual(['api/lista/itens/x1', { method: 'DELETE' }])
  })

  it('limpar os comprados de uma lista responde os ids que foram ao histórico, e desfazer os devolve', async () => {
    const f = falso(resposta(200, { limpos: ['a', 'b'] }), resposta(200, { devolvidos: 2 }))
    expect(await limparComprados('m')).toEqual(['a', 'b'])
    expect(f.mock.calls[0][0]).toBe('api/lista/limpar-comprados')
    expect(f.mock.calls[0][1]).toMatchObject({ method: 'POST', body: JSON.stringify({ lista_id: 'm' }) })
    expect(await desfazerLimpeza(['a', 'b'])).toEqual({ devolvidos: 2 })
    expect(f.mock.calls[1][0]).toBe('api/lista/desfazer-limpeza')
    expect(f.mock.calls[1][1]).toMatchObject({ method: 'POST', body: JSON.stringify({ ids: ['a', 'b'] }) })
  })

  it('lê o histórico de todas as listas', async () => {
    const comprado = { lista_id: 'm', texto: 'pão', comprado_em: '2026-01-01T00:00:00+00:00' }
    const f = falso(resposta(200, { itens: [comprado] }))
    expect(await lerHistorico()).toEqual([comprado])
    expect(f.mock.calls[0][0]).toBe('api/lista/historico')
  })

  it('lê, cria, edita e apaga as listas, com o id num segmento só', async () => {
    const f = falso(resposta(200, { listas: [lista('m')] }), resposta(201, lista('n')), resposta(200, lista('n', { fixada: true })),
      resposta(204))
    expect(await lerListas()).toEqual([lista('m')])
    expect(await criarLista({ nome: 'n', icone: '🛒', cor: '#addcaa' })).toEqual(lista('n'))
    expect(await editarLista('a/..', { fixada: true })).toEqual(lista('n', { fixada: true }))
    await expect(apagarLista('a/..')).resolves.toBeUndefined()
    expect(f.mock.calls.map(([url, opcoes]) => [url, opcoes?.method, opcoes?.body])).toEqual([
      ['api/lista/listas', 'GET', undefined],
      ['api/lista/listas', 'POST', JSON.stringify({ nome: 'n', icone: '🛒', cor: '#addcaa' })],
      ['api/lista/listas/a%2F%2E%2E', 'PATCH', JSON.stringify({ fixada: true })],
      ['api/lista/listas/a%2F%2E%2E', 'DELETE', undefined],
    ])
  })

  it('a recusa traz a mensagem do servidor', async () => {
    falso(resposta(404, { detail: 'item não encontrado' }))
    await expect(marcar('x', false)).rejects.toThrow('item não encontrado')
  })

  it('sem mensagem do servidor, diz o status', async () => {
    falso(new Response('<html>', { status: 503 }))
    await expect(lerItens()).rejects.toThrow('HTTP 503')
  })

  it('uma mensagem que não é texto também vira o status', async () => {
    falso(resposta(422, { detail: [{ msg: 'campo faltando' }] }))
    await expect(adicionar('', 'm')).rejects.toThrow('HTTP 422')
  })
})

describe('separar', () => {
  it('põe os que faltam e os comprados da lista à parte, mantendo a ordem, sem os de outra lista', () => {
    const itens = [item('a'), item('b', true), item('x', false, 'd'), item('c'), item('d', true), item('y', true, 'd')]
    const { faltam, comprados } = separar(itens, 'm')
    expect(faltam.map(i => i.texto)).toEqual(['a', 'c'])
    expect(comprados.map(i => i.texto)).toEqual(['b', 'd'])
  })

  it('lista vazia, duas partes vazias', () => {
    expect(separar([], 'm')).toEqual({ faltam: [], comprados: [] })
  })
})

describe('indice', () => {
  it('fixadas no alto, depois as outras, arquivadas à parte; cada lista uma vez, na ordem do servidor', () => {
    const listas = [lista('a'), lista('b', { fixada: true }), lista('c', { arquivada: true }),
      lista('d', { fixada: true, arquivada: true }), lista('e')]
    const { fixadas, outras, arquivadas } = indice(listas)
    expect([fixadas, outras, arquivadas].map(l => l.map(x => x.id))).toEqual([['b'], ['a', 'e'], ['c', 'd']])
  })
})
