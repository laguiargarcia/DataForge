import { afterEach, describe, expect, it, vi } from 'vitest'
import {
  adicionar, anotar, apagar, apagarLista, comoLink, contagem, criarLista, darPresente, desanotar, desfazerDado, desmarcarPresente,
  destinos, donoDaLista, editar, editarLista, escondivelDe, indice, lerDesejos, lerListas, marcarPresente, meusPresentes,
  LIMITE_LINK_VISTO, linkCurto, passoDoPresente, resumoDosPresentes, type Desejo, type Lista,
} from './api'

const resposta = (status: number, corpo?: unknown) =>
  new Response(corpo === undefined ? null : JSON.stringify(corpo), { status })

function falso(...respostas: Response[]) {
  const f = vi.fn(async (_url: string, _opcoes?: RequestInit) => respostas.shift()!)
  vi.stubGlobal('fetch', f)
  return f
}

const desejo = (titulo: string, lista_id = 'l1', realizado = false): Desejo => ({
  id: titulo, titulo, lista_id, adicionado_por: 'ana', realizado,
  realizado_em: realizado ? '2026-11-24T11:00:00+00:00' : null, criado_em: '2026-11-24T10:00:00+00:00',
  anotacoes: [{ id: 'n1', texto: 'https://exemplo.invalid/a', link: true }], presente: null, prioridade: null,
})

const lista = (id: string, mudancas: Partial<Lista> = {}): Lista => ({
  id, nome: id, icone: '🎁', cor: '#99b2d9', tipo: 'desejos', dono: 'id-beto', escondida_de: null, fixada: false,
  arquivada: false, ...mudancas,
})

const PESSOAS = [{ id: 'id-ana', nome: 'ana' }, { id: 'id-beto', nome: 'beto' }]

afterEach(() => vi.unstubAllGlobals())

describe('api dos desejos', () => {
  it('lê os desejos de uma lista, relativo à página, com o id da lista escapado na query', async () => {
    const f = falso(resposta(200, { desejos: [desejo('bicicleta')] }))
    expect(await lerDesejos('a&b=c d')).toEqual([desejo('bicicleta')])
    expect(f.mock.calls[0]).toEqual(['api/desejos?lista=a%26b%3Dc+d', { method: 'GET' }])
  })

  it('sem lista, lê os desejos de todas as listas que quem entrou vê', async () => {
    const f = falso(resposta(200, { desejos: [] }))
    expect(await lerDesejos()).toEqual([])
    expect(f.mock.calls[0]).toEqual(['api/desejos', { method: 'GET' }])
  })

  it('adiciona com título e lista em JSON, sem anotações', async () => {
    const f = falso(resposta(201, desejo('livro')))
    expect(await adicionar('livro', 'l1')).toEqual(desejo('livro'))
    const [url, opcoes] = f.mock.calls[0]
    expect(url).toBe('api/desejos')
    expect(opcoes).toMatchObject({ method: 'POST', body: JSON.stringify({ titulo: 'livro', lista_id: 'l1' }) })
    expect(new Headers(opcoes!.headers).get('content-type')).toBe('application/json')
  })

  it('move trocando de lista: edita só os campos dados, com o id num segmento só', async () => {
    const f = falso(resposta(200, desejo('livro', 'l2')))
    expect((await editar('a/..', { lista_id: 'l2' })).lista_id).toBe('l2')
    const [url, opcoes] = f.mock.calls[0]
    expect(url).toBe('api/desejos/a%2F%2E%2E')
    expect(opcoes).toMatchObject({ method: 'PATCH', body: JSON.stringify({ lista_id: 'l2' }) })
  })

  it('apagar responde 204, sem corpo', async () => {
    const f = falso(resposta(204))
    await expect(apagar('d1')).resolves.toBeUndefined()
    expect(f.mock.calls[0]).toEqual(['api/desejos/d1', { method: 'DELETE' }])
  })

  it('anota no fim do desejo e devolve o desejo', async () => {
    const f = falso(resposta(201, desejo('livro')))
    expect(await anotar('d1', 'capa dura')).toEqual(desejo('livro'))
    expect(f.mock.calls[0][0]).toBe('api/desejos/d1/anotacoes')
    expect(f.mock.calls[0][1]).toMatchObject({ method: 'POST', body: JSON.stringify({ texto: 'capa dura' }) })
  })

  it('o campo do link põe "https://" no endereço que veio sem, e recusa o que tem espaço', () => {
    expect(comoLink('  exemplo.invalid/a ')).toBe('https://exemplo.invalid/a')
    expect(comoLink('http://exemplo.invalid')).toBe('http://exemplo.invalid')
    expect(comoLink('HTTPS://exemplo.invalid')).toBe('HTTPS://exemplo.invalid')
    expect(comoLink('uma frase')).toBe('')
    expect(comoLink('   ')).toBe('')
  })

  it('mostra o link sem "https://" nem "www.", cortado com "…" passado o limite', () => {
    expect(linkCurto('https://www.exemplo.invalid/a')).toBe('exemplo.invalid/a')
    expect(linkCurto('HTTP://exemplo.invalid')).toBe('exemplo.invalid')
    const longo = linkCurto(`https://exemplo.invalid/${'a'.repeat(300)}`)
    expect(longo).toHaveLength(LIMITE_LINK_VISTO)
    expect(longo).toBe(`exemplo.invalid/${'a'.repeat(LIMITE_LINK_VISTO - 17)}…`)
    const noLimite = `exemplo.invalid/${'a'.repeat(LIMITE_LINK_VISTO - 16)}`
    expect(linkCurto(`https://${noLimite}`)).toBe(noLimite)
  })

  it('apaga uma anotação com os dois ids em segmentos', async () => {
    const f = falso(resposta(204))
    await expect(desanotar('d/1', 'n.1')).resolves.toBeUndefined()
    expect(f.mock.calls[0]).toEqual(['api/desejos/d%2F1/anotacoes/n%2E1', { method: 'DELETE' }])
  })

  it('marca "vou dar" com PUT, sem corpo, e devolve o desejo com a marca', async () => {
    const marcado = { ...desejo('livro', 'id-beto'), presente: { de: 'ana', meu: true, dado: false } }
    const f = falso(resposta(200, marcado))
    expect(await marcarPresente('d/1')).toEqual(marcado)
    expect(f.mock.calls[0]).toEqual(['api/desejos/d%2F1/presente', { method: 'PUT' }])
  })

  it('"dei" com PUT em presente/dado e a volta a "vou dar" com DELETE, cada um devolve o desejo', async () => {
    const dado = { ...desejo('livro', 'id-beto'), presente: { de: 'ana', meu: true, dado: true } }
    const vouDar = { ...dado, presente: { de: 'ana', meu: true, dado: false } }
    const f = falso(resposta(200, dado), resposta(200, vouDar))
    expect(await darPresente('d/1')).toEqual(dado)
    expect(await desfazerDado('d/1')).toEqual(vouDar)
    expect(f.mock.calls).toEqual([['api/desejos/d%2F1/presente/dado', { method: 'PUT' }],
      ['api/desejos/d%2F1/presente/dado', { method: 'DELETE' }]])
  })

  it('desmarca com DELETE, 204 sem corpo', async () => {
    const f = falso(resposta(204))
    await expect(desmarcarPresente('d1')).resolves.toBeUndefined()
    expect(f.mock.calls[0]).toEqual(['api/desejos/d1/presente', { method: 'DELETE' }])
  })

  it('a marca recusada (de outra pessoa, ou o desejo é seu) traz a mensagem do servidor', async () => {
    falso(resposta(409, { detail: 'outra pessoa já vai dar' }), resposta(422, { detail: 'o desejo é seu' }))
    await expect(marcarPresente('d1')).rejects.toThrow('outra pessoa já vai dar')
    await expect(desmarcarPresente('d1')).rejects.toThrow('o desejo é seu')
  })

  it('a recusa traz a mensagem do servidor', async () => {
    falso(resposta(404, { detail: 'desejo não encontrado' }))
    await expect(editar('x', { realizado: true })).rejects.toThrow('desejo não encontrado')
  })

  it('sem mensagem do servidor, diz o status', async () => {
    falso(new Response('<html>', { status: 503 }))
    await expect(lerDesejos('l1')).rejects.toThrow('HTTP 503')
  })
})

describe('api das listas', () => {
  it('lê as listas que quem entrou vê', async () => {
    const f = falso(resposta(200, { listas: [lista('l1')] }))
    expect(await lerListas()).toEqual([lista('l1')])
    expect(f.mock.calls[0]).toEqual(['api/desejos/listas', { method: 'GET' }])
  })

  it('cria com os campos dados em JSON', async () => {
    const nova = { nome: 'Filmes', icone: '🎬', cor: '#addcaa', tipo: 'simples', dono: null } as const
    const f = falso(resposta(201, lista('l9', nova)))
    expect(await criarLista(nova)).toEqual(lista('l9', nova))
    const [url, opcoes] = f.mock.calls[0]
    expect(url).toBe('api/desejos/listas')
    expect(opcoes).toMatchObject({ method: 'POST', body: JSON.stringify(nova) })
  })

  it('edita só os campos dados, com o id num segmento só', async () => {
    const f = falso(resposta(200, lista('l1', { fixada: true })))
    expect((await editarLista('l/..', { fixada: true })).fixada).toBe(true)
    const [url, opcoes] = f.mock.calls[0]
    expect(url).toBe('api/desejos/listas/l%2F%2E%2E')
    expect(opcoes).toMatchObject({ method: 'PATCH', body: JSON.stringify({ fixada: true }) })
  })

  it('apaga com DELETE, 204 sem corpo; com itens, a recusa traz a mensagem do servidor', async () => {
    const f = falso(resposta(204), resposta(422, { detail: 'a lista tem itens' }))
    await expect(apagarLista('l1')).resolves.toBeUndefined()
    expect(f.mock.calls[0]).toEqual(['api/desejos/listas/l1', { method: 'DELETE' }])
    await expect(apagarLista('l1')).rejects.toThrow('a lista tem itens')
  })
})

describe('donoDaLista', () => {
  it('o nome da pessoa dona, ou "Nós dois"', () => {
    expect(donoDaLista(lista('l1'), PESSOAS)).toBe('beto')
    expect(donoDaLista(lista('l1', { dono: null }), PESSOAS)).toBe('Nós dois')
  })
  it('de quem não está mais na casa, vazio', () => {
    expect(donoDaLista(lista('l1', { dono: 'id-sumiu' }), PESSOAS)).toBe('')
  })
})

describe('destinos', () => {
  it('a própria lista primeiro, depois as outras não arquivadas, na ordem do servidor', () => {
    const todas = [lista('a'), lista('b', { arquivada: true }), lista('c'), lista('d')]
    expect(destinos(todas, todas[2]).map(l => l.id)).toEqual(['c', 'a', 'd'])
  })
  it('uma lista arquivada aberta continua no topo', () => {
    const todas = [lista('a'), lista('b', { arquivada: true })]
    expect(destinos(todas, todas[1]).map(l => l.id)).toEqual(['b', 'a'])
  })
})

describe('passoDoPresente', () => {
  const comMarca = (meu: boolean, dado = false): Desejo => ({ ...desejo('livro'), presente: { de: 'caio', meu, dado } })
  const deBeto = lista('l1')
  it('numa lista de desejos de outra pessoa, sem marca, livre', () => {
    expect(passoDoPresente(desejo('livro'), deBeto, 'id-ana')).toBe('livre')
  })
  it('com a marca de quem vê, o passo dela; com a de outra pessoa, nada, tenha dado ou não', () => {
    expect(passoDoPresente(comMarca(true), deBeto, 'id-ana')).toBe('vou-dar')
    expect(passoDoPresente(comMarca(true, true), deBeto, 'id-ana')).toBe('dei')
    expect(passoDoPresente(comMarca(false), deBeto, 'id-ana')).toBeNull()
    expect(passoDoPresente(comMarca(false, true), deBeto, 'id-ana')).toBeNull()
  })
  it('na própria lista, numa dos dois e numa simples, nada, com ou sem marca', () => {
    expect(passoDoPresente(desejo('livro'), deBeto, 'id-beto')).toBeNull()
    expect(passoDoPresente(comMarca(true), deBeto, 'id-beto')).toBeNull()
    expect(passoDoPresente(desejo('livro'), lista('l2', { dono: null }), 'id-ana')).toBeNull()
    expect(passoDoPresente(desejo('livro'), lista('l3', { tipo: 'simples' }), 'id-ana')).toBeNull()
    expect(passoDoPresente(comMarca(true), lista('l3', { tipo: 'simples' }), 'id-ana')).toBeNull()
  })
})

describe('indice', () => {
  const ids = (listas: readonly Lista[]) => listas.map(l => l.id)
  it('fixadas no alto, um grupo por pessoa na ordem do servidor, os dois depois, e as arquivadas à parte', () => {
    const todas = [
      lista('dos-dois', { dono: null }), lista('beto-1'), lista('ana-1', { dono: 'id-ana' }), lista('fixa', { fixada: true }),
      lista('velha', { arquivada: true }), lista('fixa-velha', { fixada: true, arquivada: true }), lista('beto-2'),
    ]
    const { fixadas, grupos, arquivadas } = indice(todas, PESSOAS)
    expect(ids(fixadas)).toEqual(['fixa'])
    expect(grupos.map(g => [g.rotulo, ids(g.listas)])).toEqual([
      ['De ana', ['ana-1']], ['De beto', ['beto-1', 'beto-2']], ['Dos dois', ['dos-dois']]])
    expect(ids(arquivadas)).toEqual(['velha', 'fixa-velha'])
  })
  it('cada lista aparece uma vez só, e um grupo sem lista não aparece', () => {
    const todas = [lista('a', { fixada: true }), lista('b', { dono: 'id-sumiu' }), lista('c', { arquivada: true })]
    const { fixadas, grupos, arquivadas } = indice(todas, PESSOAS)
    const vistas = [...fixadas, ...grupos.flatMap(g => g.listas), ...arquivadas]
    expect(ids(vistas).sort()).toEqual(['a', 'b', 'c'])
    expect(grupos.map(g => g.rotulo)).toEqual(['De quem saiu da casa'])
  })
})

describe('meusPresentes', () => {
  const marcado = (titulo: string, lista_id: string, meu: boolean, dado = false): Desejo =>
    ({ ...desejo(titulo, lista_id), presente: { de: meu ? 'ana' : 'caio', meu, dado } })
  const listas = [lista('do-beto'), lista('da-ana', { dono: 'id-ana' }), lista('de-quem-saiu', { dono: 'id-sumiu' }),
    lista('dos-dois', { dono: null })]
  const titulos = (r: ReturnType<typeof meusPresentes>) => r.grupos.map(g => [g.rotulo, g.promessas.map(p => p.desejo.titulo)])

  it('só os meus, por pessoa na ordem das pessoas, quem saiu no fim, os que faltam dar antes dos dados', () => {
    const desejos = [
      marcado('dado', 'do-beto', true, true), marcado('do caio', 'do-beto', false), desejo('livre', 'do-beto'),
      marcado('a dar', 'do-beto', true), marcado('antigo', 'de-quem-saiu', true), marcado('pra ana', 'da-ana', true),
    ]
    const r = meusPresentes(desejos, listas, PESSOAS)
    expect(titulos(r)).toEqual([['Para ana', ['pra ana']], ['Para beto', ['a dar', 'dado']], ['Para quem saiu da casa', ['antigo']]])
    expect(r.faltam).toBe(3)
    expect(r.grupos[1].promessas[0].lista.id).toBe('do-beto')
  })
  it('um desejo de uma lista que não chegou, ou dos dois, fica de fora; sem marca, nada', () => {
    expect(titulos(meusPresentes([marcado('sumida', 'escondida', true), marcado('dos dois', 'dos-dois', true)], listas, PESSOAS))).toEqual([])
    expect(meusPresentes([], listas, PESSOAS)).toEqual({ grupos: [], faltam: 0 })
  })
})

describe('resumoDosPresentes', () => {
  const grupos = (n: number) => meusPresentes(
    Array.from({ length: n }, (_, i) => ({ ...desejo(`d${i}`, 'b'), presente: { de: 'ana', meu: true, dado: false } })),
    [lista('b')], PESSOAS).grupos
  it('diz como começar, quantos faltam de quantos, ou que já deu todos', () => {
    expect(resumoDosPresentes([], 0)).toMatch(/Nenhum presente marcado/)
    expect(resumoDosPresentes(grupos(3), 1)).toBe('Falta dar 1 de 3.')
    expect(resumoDosPresentes(grupos(3), 2)).toBe('Faltam dar 2 de 3.')
    expect(resumoDosPresentes(grupos(1), 0)).toBe('Você já deu o presente que marcou.')
    expect(resumoDosPresentes(grupos(2), 0)).toBe('Você já deu os 2 presentes que marcou.')
  })
})

describe('contagem', () => {
  it('os itens da lista em aberto e ao todo', () => {
    const desejos = [desejo('a'), desejo('b', 'l1', true), desejo('c', 'l2'), desejo('d')]
    expect(contagem(desejos, 'l1')).toEqual({ abertos: 2, todos: 3 })
    expect(contagem(desejos, 'l9')).toEqual({ abertos: 0, todos: 0 })
  })
})

describe('escondivelDe', () => {
  const CASA = [...PESSOAS, { id: 'id-caio', nome: 'caio' }]
  it('de quem não é o dono nem quem cria', () => {
    expect(escondivelDe(CASA, 'id-beto', 'id-ana').map(p => p.id)).toEqual(['id-caio'])
    expect(escondivelDe(CASA, 'id-ana', 'id-ana').map(p => p.id)).toEqual(['id-beto', 'id-caio'])
  })
  it('uma lista dos dois não se esconde de ninguém', () => {
    expect(escondivelDe(CASA, null, 'id-ana')).toEqual([])
  })
})
