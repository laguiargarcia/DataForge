import { afterEach, describe, expect, it, vi } from 'vitest'
import {
  adicionar, apagar, apagarLista, chave, comLista, criarLista, desfazerLimpeza, editarLista, foraDaLista, indice, lerHistorico, lerItens, lerListas,
  lerCompras, limparComprados, mandar, marcar, mudarListas, semLista, separar, sugerir, type Comprado, type Item, type Lista,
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
  comprado_em: comprado ? '2026-11-24T11:00:00+00:00' : null, lista_id,
})

const comprado = (texto: string, vezes: number, lista_id = 'm'): Comprado => ({
  lista_id, texto, comprado_em: '2026-11-24T11:00:00+00:00', vezes,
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
    expect(f.mock.calls[0][0]).toBe('/api/lista/itens')
    expect(f.mock.calls[0][1]).toEqual({ method: 'GET' })
  })

  it('adicionar é a mudança que a fila guarda: o id feito no aparelho, o texto e a lista, e a frase para a pessoa', () => {
    expect(adicionar(item('leite'))).toEqual({
      metodo: 'POST', rota: 'api/lista/itens', corpo: { id: 'leite', texto: 'leite', lista_id: 'm' }, descricao: 'Acrescentar leite',
    })
  })

  it('mandar leva a mudança já ao servidor, em JSON, e devolve o que ele respondeu', async () => {
    const f = falso(resposta(201, item('leite')))
    expect(await mandar(adicionar(item('leite')))).toEqual(item('leite'))
    const [url, opcoes] = f.mock.calls[0]
    expect(url).toBe('/api/lista/itens')
    expect(opcoes).toMatchObject({ method: 'POST', body: JSON.stringify({ id: 'leite', texto: 'leite', lista_id: 'm' }) })
    expect(new Headers(opcoes!.headers).get('content-type')).toBe('application/json')
  })

  it('marcar e desmarcar levam o valor final, com o id num segmento só', () => {
    const ovos = { ...item('ovos'), id: 'a/..' }
    expect(marcar(ovos, true)).toEqual({
      metodo: 'PATCH', rota: 'api/lista/itens/a%2F%2E%2E', corpo: { comprado: true }, descricao: 'Marcar ovos como comprado',
    })
    expect(marcar(ovos, false)).toMatchObject({ corpo: { comprado: false }, descricao: 'Desmarcar ovos' })
  })

  it('apagar não leva corpo, e o servidor responde 204', async () => {
    expect(apagar(item('x1'))).toEqual({ metodo: 'DELETE', rota: 'api/lista/itens/x1', corpo: undefined, descricao: 'Apagar x1' })
    const f = falso(resposta(204))
    await expect(mandar(apagar(item('x1')))).resolves.toBeUndefined()
    expect(f.mock.calls[0]).toEqual(['/api/lista/itens/x1', { method: 'DELETE' }])
  })

  it('limpar os comprados leva só os ids que a pessoa via, e desfazer os devolve', () => {
    expect(limparComprados(lista('m', { nome: 'Mercado' }), ['a', 'b'])).toEqual({
      metodo: 'POST', rota: 'api/lista/limpar-comprados', corpo: { lista_id: 'm', ids: ['a', 'b'] }, descricao: 'Limpar os comprados de Mercado',
    })
    expect(desfazerLimpeza(lista('m', { nome: 'Mercado' }), ['a', 'b'])).toEqual({
      metodo: 'POST', rota: 'api/lista/desfazer-limpeza', corpo: { ids: ['a', 'b'] }, descricao: 'Devolver a Mercado os comprados limpos',
    })
  })

  it('lê o histórico de todas as listas', async () => {
    const comprado = { lista_id: 'm', texto: 'pão', comprado_em: '2026-01-01T00:00:00+00:00' }
    const f = falso(resposta(200, { itens: [comprado] }))
    expect(await lerHistorico()).toEqual([comprado])
    expect(f.mock.calls[0][0]).toBe('/api/lista/historico')
  })

  it('lê as listas', async () => {
    const f = falso(resposta(200, { listas: [lista('m')] }))
    expect(await lerListas()).toEqual([lista('m')])
    expect(f.mock.calls[0][0]).toBe('/api/lista/listas')
  })

  it('criar, editar e apagar uma lista são mudanças para a fila: o id feito no aparelho, só os campos mudados, o id num segmento só', () => {
    const farmacia = lista('a/..', { nome: 'Farmácia', fixada: true })
    expect(criarLista(farmacia)).toEqual({
      metodo: 'POST', rota: 'api/lista/listas', corpo: { id: 'a/..', nome: 'Farmácia', icone: '🛒', cor: '#addcaa' }, descricao: 'Criar a lista Farmácia',
    })
    expect(editarLista(farmacia, { cor: '#99b2d9' })).toEqual({
      metodo: 'PATCH', rota: 'api/lista/listas/a%2F%2E%2E', corpo: { cor: '#99b2d9' }, descricao: 'Editar a lista Farmácia',
    })
    expect(apagarLista(farmacia)).toEqual({ metodo: 'DELETE', rota: 'api/lista/listas/a%2F%2E%2E', corpo: undefined, descricao: 'Apagar a lista Farmácia' })
  })

  it('a edição de uma lista diz o que a pessoa fez: o nome novo, fixar, desafixar, arquivar e desarquivar', () => {
    const farmacia = lista('f', { nome: 'Farmácia' })
    expect([{ nome: 'Remédios', cor: '#99b2d9' }, { fixada: true }, { fixada: false }, { arquivada: true }, { arquivada: false }]
      .map(mudancas => editarLista(farmacia, mudancas).descricao)).toEqual([
      'Chamar de Remédios a lista Farmácia', 'Fixar a lista Farmácia', 'Desafixar a lista Farmácia', 'Arquivar a lista Farmácia',
      'Desarquivar a lista Farmácia',
    ])
  })

  it('as listas com uma mudada, e sem uma: as outras ficam como estavam, na mesma ordem', () => {
    const listas = [lista('m'), lista('d')]
    expect(comLista('d', { fixada: true, nome: 'Diversos' })(listas)).toEqual([lista('m'), lista('d', { fixada: true, nome: 'Diversos' })])
    expect(semLista('m')(listas)).toEqual([lista('d')])
  })

  it('uma mudança nas listas vai ao alterar da tela: mandada direto, mostrada nas listas do que a tela lê, para a fila, e com o depois', async () => {
    const f = falso(resposta(204))
    const alterar = vi.fn()
    const depois = vi.fn()
    const feita = apagarLista(lista('m'))
    mudarListas(alterar, feita, semLista('m'), depois)
    const [direto, antes, naFila, aoFim] = alterar.mock.calls[0] as [() => Promise<unknown>, (v: object) => object, unknown, unknown]
    expect(antes({ listas: [lista('m'), lista('d')], itens: [item('a')] })).toEqual({ listas: [lista('d')], itens: [item('a')] })
    expect(naFila).toBe(feita)
    expect(aoFim).toBe(depois)
    await direto()
    expect(f.mock.calls.map(([url, opcoes]) => [url, opcoes?.method])).toEqual([['/api/lista/listas/m', 'DELETE']])
    expect(depois).not.toHaveBeenCalled()   // quem o chama é o alterar, quando a mudança está feita
  })

  it('lê as três partes de Compras juntas', async () => {
    const comprado = { lista_id: 'm', texto: 'pão', comprado_em: '2026-01-01T00:00:00+00:00', vezes: 1 }
    const f = vi.fn(async (url: string) => resposta(200, {
      '/api/lista/listas': { listas: [lista('m')] }, '/api/lista/itens': { itens: [item('a')] }, '/api/lista/historico': { itens: [comprado] },
    }[url]))
    vi.stubGlobal('fetch', f)
    expect(await lerCompras()).toEqual({ listas: [lista('m')], itens: [item('a')], historico: [comprado] })
  })

  it('a recusa traz a mensagem do servidor', async () => {
    falso(resposta(404, { detail: 'item não encontrado' }))
    await expect(mandar(marcar(item('x'), false))).rejects.toThrow('item não encontrado')
  })

  it('sem mensagem do servidor, diz o status', async () => {
    falso(new Response('<html>', { status: 503 }))
    await expect(lerItens()).rejects.toThrow('HTTP 503')
  })

  it('uma mensagem que não é texto também vira o status', async () => {
    falso(resposta(422, { detail: [{ msg: 'campo faltando' }] }))
    await expect(mandar(adicionar(item('')))).rejects.toThrow('HTTP 422')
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
