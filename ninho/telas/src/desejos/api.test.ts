import { afterEach, describe, expect, it, vi } from 'vitest'
import {
  adicionar, anotar, apagar, apagarLista, comAnotacao, comDesejo, comoLink, contagem, criarLista, DEI, desanotar, AINDA_NAO_DEI,
  NAO_VOU_MAIS_DAR, destinos, donoDaLista, editar, editarLista, eLink, escondivelDe, indice, lerDesejos, lerListas, lerTudo,
  meusPresentes, LIMITE_ANOTACAO_NA_FRASE, LIMITE_LINK_VISTO, linkCurto, movido, mudado, ordenar, PARTES, passoDoPresente, presenteNaFila, resumoDosPresentes, semAnotacao,
  semDesejo, VOU_DAR, type Desejo, type Lista,
} from './api'
import { mandar } from '../dados'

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
  id, nome: id, icone: '🎁', cor: '#99b2d9', dono: 'id-beto', escondida_de: null, fixada: false,
  arquivada: false, ...mudancas,
})

const PESSOAS = [{ id: 'id-ana', nome: 'ana' }, { id: 'id-beto', nome: 'beto' }]

afterEach(() => vi.unstubAllGlobals())

describe('api dos desejos', () => {
  it('lê os desejos de todas as listas que quem entrou vê, relativo à página', async () => {
    const f = falso(resposta(200, { desejos: [desejo('bicicleta')] }))
    expect(await lerDesejos()).toEqual([desejo('bicicleta')])
    expect(f.mock.calls[0]).toEqual(['/api/desejos', { method: 'GET' }])
  })

  it('lê tudo o que as telas mostram, cada parte um recurso: os desejos, as listas e as pessoas', async () => {
    const f = falso(resposta(200, { desejos: [desejo('bicicleta')] }), resposta(200, { listas: [lista('l1')] }), resposta(200, { pessoas: PESSOAS }))
    expect(await lerTudo()).toEqual({ desejos: [desejo('bicicleta')], listas: [lista('l1')], pessoas: PESSOAS })
    expect(f.mock.calls.map(c => c[0])).toEqual(['/api/desejos', '/api/desejos/listas', '/api/pessoas'])
    // Na cópia, cada parte tem a sua chave: duas com a mesma guardariam uma por cima da outra.
    expect(Object.keys(PARTES)).toEqual(['desejos', 'listas', 'pessoas'])
    expect(new Set(Object.values(PARTES).map(p => p.chave)).size).toBe(3)
  })

  it('adicionar é a mudança que a fila guarda: o id feito no aparelho, o título e a lista, e a frase para a pessoa', () => {
    expect(adicionar(desejo('livro'))).toEqual({
      metodo: 'POST', rota: 'api/desejos', corpo: { id: 'livro', titulo: 'livro', lista_id: 'l1' }, descricao: 'Acrescentar livro',
    })
  })

  it('cada edição leva só o campo mudado, com o id num segmento só, e diz à pessoa o que era', () => {
    const livro = { ...desejo('livro'), id: 'a/..' }
    expect(editar(livro, { lista_id: 'l2' })).toEqual({
      metodo: 'PATCH', rota: 'api/desejos/a%2F%2E%2E', corpo: { lista_id: 'l2' }, descricao: 'Mover livro para outra lista',
    })
    expect(editar(livro, { titulo: 'gibi' })).toMatchObject({ corpo: { titulo: 'gibi' }, descricao: 'Chamar livro de gibi' })
    expect(editar(livro, { realizado: true })).toMatchObject({ corpo: { realizado: true }, descricao: 'Marcar livro como realizado' })
    expect(editar(livro, { realizado: false })).toMatchObject({ corpo: { realizado: false }, descricao: 'Desmarcar livro' })
    expect(editar(livro, { prioridade: 3 })).toMatchObject({ corpo: { prioridade: 3 }, descricao: 'Dar a livro a prioridade alta' })
    expect(editar(livro, { prioridade: null })).toMatchObject({ corpo: { prioridade: null }, descricao: 'Tirar a prioridade de livro' })
  })

  it('apagar não leva corpo, e o servidor responde 204', async () => {
    expect(apagar(desejo('d1'))).toEqual({ metodo: 'DELETE', rota: 'api/desejos/d1', corpo: undefined, descricao: 'Apagar d1' })
    const f = falso(resposta(204))
    await expect(mandar(apagar(desejo('d1')))).resolves.toBeUndefined()
    expect(f.mock.calls[0]).toEqual(['/api/desejos/d1', { method: 'DELETE' }])
  })

  it('anotar leva o id feito no aparelho e o texto, para o fim do desejo', () => {
    expect(anotar(desejo('d1'), { id: 'n9', texto: 'capa dura', link: false })).toEqual({
      metodo: 'POST', rota: 'api/desejos/d1/anotacoes', corpo: { id: 'n9', texto: 'capa dura' }, descricao: 'Anotar em d1: capa dura',
    })
    // A frase, que a pessoa lê se o servidor recusar, leva só o começo de um texto comprido; o corpo leva-o inteiro.
    const comprido = 'a'.repeat(LIMITE_ANOTACAO_NA_FRASE + 1)
    const longa = anotar(desejo('d1'), { id: 'n9', texto: comprido, link: false })
    expect(longa.descricao).toBe(`Anotar em d1: ${'a'.repeat(LIMITE_ANOTACAO_NA_FRASE - 1)}…`)
    expect(longa.corpo).toEqual({ id: 'n9', texto: comprido })
    expect(anotar(desejo('d1'), { id: 'n9', texto: 'a'.repeat(LIMITE_ANOTACAO_NA_FRASE), link: false }).descricao).toBe(`Anotar em d1: ${'a'.repeat(LIMITE_ANOTACAO_NA_FRASE)}`)
    // O corte não parte um emoji ao meio.
    const comEmoji = `${'a'.repeat(LIMITE_ANOTACAO_NA_FRASE - 2)}🎁${'b'.repeat(5)}`
    expect(anotar(desejo('d1'), { id: 'n9', texto: comEmoji, link: false }).descricao).toBe(`Anotar em d1: ${'a'.repeat(LIMITE_ANOTACAO_NA_FRASE - 2)}🎁…`)
  })

  it('até o servidor dizer, uma anotação é um link quando o texto inteiro parece um endereço http ou https', () => {
    for (const texto of ['https://exemplo.invalid/a', 'http://exemplo.invalid', 'HTTPS://exemplo.invalid?x=1']) expect(eLink(texto)).toBe(true)
    for (const texto of ['exemplo.invalid', 'veja https://exemplo.invalid', 'https://exemplo.invalid/a b', 'https://', 'https:///a', 'ftp://exemplo.invalid', '']) {
      expect(eLink(texto)).toBe(false)
    }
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
    const mudanca = desanotar({ ...desejo('livro'), id: 'd/1' }, { id: 'n.1', texto: 'capa dura', link: false })
    expect(mudanca).toEqual({ metodo: 'DELETE', rota: 'api/desejos/d%2F1/anotacoes/n%2E1', corpo: undefined, descricao: 'Apagar uma anotação de livro' })
    const f = falso(resposta(204))
    await expect(mandar(mudanca)).resolves.toBeUndefined()
    expect(f.mock.calls[0]).toEqual(['/api/desejos/d%2F1/anotacoes/n%2E1', { method: 'DELETE' }])
  })

  it('os quatro pedidos do presente: o rótulo do botão, o método, a rota com o id em segmento, sem corpo, e a frase com o título', () => {
    const livro = { ...desejo('livro', 'id-beto'), id: 'd/1' }
    expect([VOU_DAR, NAO_VOU_MAIS_DAR, DEI, AINDA_NAO_DEI].map(p => [p.rotulo, p.feita(livro)])).toEqual([
      ['Vou dar este', { metodo: 'PUT', rota: 'api/desejos/d%2F1/presente', corpo: undefined, descricao: 'Marcar que vou dar livro' }],
      ['Não vou mais dar', { metodo: 'DELETE', rota: 'api/desejos/d%2F1/presente', corpo: undefined, descricao: 'Desmarcar que vou dar livro' }],
      ['Dei', { metodo: 'PUT', rota: 'api/desejos/d%2F1/presente/dado', corpo: undefined, descricao: 'Marcar que dei livro' }],
      ['Ainda não dei', { metodo: 'DELETE', rota: 'api/desejos/d%2F1/presente/dado', corpo: undefined, descricao: 'Desmarcar que dei livro' }],
    ])
  })

  it('mandado direto, o pedido do presente vai sem corpo; recusado (de outra pessoa), traz a mensagem do servidor', async () => {
    const livro = { ...desejo('livro', 'id-beto'), id: 'd/1' }
    const f = falso(resposta(200, livro), resposta(204), resposta(409, { detail: 'outra pessoa já vai dar' }))
    await mandar(DEI.feita(livro))
    await mandar(NAO_VOU_MAIS_DAR.feita(livro))
    expect(f.mock.calls).toEqual([['/api/desejos/d%2F1/presente/dado', { method: 'PUT' }], ['/api/desejos/d%2F1/presente', { method: 'DELETE' }]])
    await expect(mandar(VOU_DAR.feita(livro))).rejects.toThrow('outra pessoa já vai dar')
  })

  it('o pedido do presente que espera na fila: o rótulo do último que a pessoa fez para aquele desejo, ou null', () => {
    const livro = desejo('livro', 'id-beto')
    const caneta = desejo('caneta', 'id-beto')
    expect(presenteNaFila(livro, [])).toBeNull()
    // O pedido de outro desejo e a outra mudança do mesmo desejo não contam.
    expect(presenteNaFila(livro, [VOU_DAR.feita(caneta), editar(livro, { realizado: true })])).toBeNull()
    expect(presenteNaFila(livro, [VOU_DAR.feita(caneta), VOU_DAR.feita(livro)])).toBe('Vou dar este')
    expect(presenteNaFila(livro, [VOU_DAR.feita(livro), DEI.feita(livro), editar(livro, { realizado: true })])).toBe('Dei')
    expect(presenteNaFila(livro, [DEI.feita(livro), AINDA_NAO_DEI.feita(livro)])).toBe('Ainda não dei')
    expect(presenteNaFila(livro, [VOU_DAR.feita(livro), NAO_VOU_MAIS_DAR.feita(livro)])).toBe('Não vou mais dar')
    // O mesmo caminho com outro método é outro pedido.
    expect(presenteNaFila(caneta, [NAO_VOU_MAIS_DAR.feita(caneta)])).toBe('Não vou mais dar')
  })

  it('a recusa traz a mensagem do servidor', async () => {
    falso(resposta(404, { detail: 'item não encontrado' }))
    await expect(mandar(editar(desejo('x'), { realizado: true }))).rejects.toThrow('item não encontrado')
  })

  it('sem mensagem do servidor, diz o status', async () => {
    falso(new Response('<html>', { status: 503 }))
    await expect(lerDesejos()).rejects.toThrow('HTTP 503')
  })
})

describe('os desejos com a mudança já feita, para a tela e para a cópia', () => {
  const em = (titulo: string, criado_em: string, mudancas: Partial<Desejo> = {}): Desejo => ({ ...desejo(titulo), criado_em, ...mudancas })
  const titulos = (desejos: readonly Desejo[]) => desejos.map(d => d.titulo)

  it('a ordem é a do servidor: os que faltam por prioridade (sem prioridade conta como média) e do mais novo ao mais velho, depois os realizados, do último ao primeiro', () => {
    const desejos = [
      em('velho', '2026-11-01T10:00:00+00:00'),
      em('baixa', '2026-11-05T10:00:00+00:00', { prioridade: 1 }),
      em('feito antes', '2026-11-06T10:00:00+00:00', { realizado: true, realizado_em: '2026-11-07T10:00:00+00:00', prioridade: 3 }),
      em('média', '2026-11-02T10:00:00+00:00', { prioridade: 2 }),
      em('alta', '2026-10-01T10:00:00+00:00', { prioridade: 3 }),
      em('feito depois', '2026-10-02T10:00:00+00:00', { realizado: true, realizado_em: '2026-11-08T10:00:00.000Z' }),
      em('novo', '2026-11-03T10:00:00.000Z'),
    ]
    expect(titulos(ordenar(desejos))).toEqual(['alta', 'novo', 'média', 'velho', 'baixa', 'feito depois', 'feito antes'])
    expect(titulos(desejos)[0]).toBe('velho')   // não reordena o que recebeu
  })

  it('o desejo novo entra no lugar dele, e o apagado sai', () => {
    const desejos = [em('alta', '2026-11-01T10:00:00+00:00', { prioridade: 3 }), em('velho', '2026-11-01T10:00:00+00:00')]
    const novo = em('novo', '2026-11-09T10:00:00.000Z')
    expect(titulos(comDesejo(novo)(desejos))).toEqual(['alta', 'novo', 'velho'])
    expect(titulos(semDesejo('alta')(desejos))).toEqual(['velho'])
  })

  it('mudado troca só o que a mudança traz, só no desejo dela, e o põe no lugar novo', () => {
    const desejos = [em('a', '2026-11-02T10:00:00+00:00'), em('b', '2026-11-01T10:00:00+00:00')]
    const feito = mudado('a', { realizado: true, realizado_em: '2026-11-09T10:00:00.000Z' })(desejos)
    expect(feito.map(d => [d.titulo, d.realizado])).toEqual([['b', false], ['a', true]])
    expect(feito[0]).toBe(desejos[1])
    expect(titulos(mudado('b', { prioridade: 3 })(desejos))).toEqual(['b', 'a'])
    expect(mudado('b', { titulo: 'bê' })(desejos)[1]).toEqual({ ...desejos[1], titulo: 'bê' })
  })

  it('a anotação nova vai para o fim das do desejo dela, e a apagada sai só dele', () => {
    const desejos = [desejo('a'), desejo('b')]
    const nota = { id: 'n2', texto: 'capa dura', link: false }
    const anotado = comAnotacao('a', nota)(desejos)
    expect(anotado.map(d => d.anotacoes.map(a => a.id))).toEqual([['n1', 'n2'], ['n1']])
    expect(semAnotacao('a', 'n1')(anotado).map(d => d.anotacoes.map(a => a.id))).toEqual([['n2'], ['n1']])
  })

  it('movido para a lista de outro dono, o desejo não leva a marca de presente, como no servidor; para outra do mesmo dono, leva a que tinha', () => {
    const deBeto = lista('l1', { dono: 'id-beto' })
    expect(movido(deBeto, lista('l2', { dono: 'id-beto' }))).toEqual({ lista_id: 'l2' })
    expect(movido(deBeto, lista('l2', { dono: 'id-caio' }))).toEqual({ lista_id: 'l2', presente: null })
    expect(movido(deBeto, lista('l2', { dono: null }))).toEqual({ lista_id: 'l2', presente: null })
    expect(movido(lista('l1', { dono: null }), lista('l2', { dono: null }))).toEqual({ lista_id: 'l2' })
    expect(movido(lista('l1', { dono: null }), deBeto)).toEqual({ lista_id: 'l1', presente: null })
  })
})

describe('api das listas', () => {
  it('lê as listas que quem entrou vê', async () => {
    const f = falso(resposta(200, { listas: [lista('l1')] }))
    expect(await lerListas()).toEqual([lista('l1')])
    expect(f.mock.calls[0]).toEqual(['/api/desejos/listas', { method: 'GET' }])
  })

  it('a lista nova é a mudança que a fila guarda: o id feito no aparelho, a aparência, o dono e de quem fica escondida, sem as marcas', () => {
    const filmes = lista('l9', { nome: 'Filmes', icone: '🎬', cor: '#addcaa', dono: 'id-ana', escondida_de: 'id-beto', fixada: true })
    expect(criarLista(filmes)).toEqual({
      metodo: 'POST', rota: 'api/desejos/listas', descricao: 'Criar a lista Filmes',
      corpo: { id: 'l9', nome: 'Filmes', icone: '🎬', cor: '#addcaa', dono: 'id-ana', escondida_de: 'id-beto' },
    })
    expect(criarLista(lista('l8', { dono: null })).corpo).toMatchObject({ dono: null, escondida_de: null })
  })

  it('editar leva só os campos mudados, com o id num segmento só, e a frase diz o que a pessoa fez', () => {
    const filmes = lista('l/..', { nome: 'Filmes' })
    expect(editarLista(filmes, { cor: '#addcaa' })).toEqual({
      metodo: 'PATCH', rota: 'api/desejos/listas/l%2F%2E%2E', corpo: { cor: '#addcaa' }, descricao: 'Editar a lista Filmes',
    })
    expect([{ nome: 'Cinema', icone: '🎬' }, { fixada: true }, { arquivada: true }].map(mudancas => editarLista(filmes, mudancas)))
      .toMatchObject([
        { corpo: { nome: 'Cinema', icone: '🎬' }, descricao: 'Chamar de Cinema a lista Filmes' },
        { corpo: { fixada: true }, descricao: 'Fixar a lista Filmes' },
        { corpo: { arquivada: true }, descricao: 'Arquivar a lista Filmes' },
      ])
  })

  it('apagar não leva corpo; mandada direto a uma lista com itens, a recusa traz a mensagem do servidor', async () => {
    const filmes = lista('l1', { nome: 'Filmes' })
    expect(apagarLista(filmes)).toEqual({ metodo: 'DELETE', rota: 'api/desejos/listas/l1', corpo: undefined, descricao: 'Apagar a lista Filmes' })
    const f = falso(resposta(204), resposta(422, { detail: 'a lista tem itens' }))
    await expect(mandar(apagarLista(filmes))).resolves.toBeUndefined()
    expect(f.mock.calls[0]).toEqual(['/api/desejos/listas/l1', { method: 'DELETE' }])
    await expect(mandar(apagarLista(filmes))).rejects.toThrow('a lista tem itens')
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
  it('numa lista de outra pessoa, sem marca, livre', () => {
    expect(passoDoPresente(desejo('livro'), deBeto, 'id-ana')).toBe('livre')
  })
  it('com a marca de quem vê, o passo dela; com a de outra pessoa, nada, tenha dado ou não', () => {
    expect(passoDoPresente(comMarca(true), deBeto, 'id-ana')).toBe('vou-dar')
    expect(passoDoPresente(comMarca(true, true), deBeto, 'id-ana')).toBe('dei')
    expect(passoDoPresente(comMarca(false), deBeto, 'id-ana')).toBeNull()
    expect(passoDoPresente(comMarca(false, true), deBeto, 'id-ana')).toBeNull()
  })
  it('na própria lista e numa dos dois, nada, com ou sem marca', () => {
    expect(passoDoPresente(desejo('livro'), deBeto, 'id-beto')).toBeNull()
    expect(passoDoPresente(comMarca(true), deBeto, 'id-beto')).toBeNull()
    expect(passoDoPresente(desejo('livro'), lista('l2', { dono: null }), 'id-ana')).toBeNull()
    expect(passoDoPresente(comMarca(true), lista('l2', { dono: null }), 'id-ana')).toBeNull()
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
