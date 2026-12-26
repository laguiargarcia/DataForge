import { describe, expect, it, vi } from 'vitest'
import { comLista, folgaDoTeclado, mudarListas, oQueMudaNaLista, semLista, type ListaBase } from './listas'

const lista = (id: string, marcas: Partial<ListaBase> = {}): ListaBase => ({
  id, nome: id, icone: '🛒', cor: '#addcaa', fixada: false, arquivada: false, ...marcas,
})

describe('folgaDoTeclado', () => {
  it('sem teclado, a parte visível é a janela inteira: nada cobre', () => {
    expect(folgaDoTeclado(852, { height: 852, offsetTop: 0 })).toBe(0)
  })
  it('com o teclado aberto, cobre o que falta da parte visível até o fim da janela', () => {
    expect(folgaDoTeclado(852, { height: 516.4, offsetTop: 0 })).toBe(336)
  })
  it('com a página rolada por baixo do teclado, desconta o quanto a parte visível desceu', () => {
    expect(folgaDoTeclado(852, { height: 516, offsetTop: 120 })).toBe(216)
  })
  it('nunca negativa (a parte visível maior que a janela, num zoom)', () => {
    expect(folgaDoTeclado(852, { height: 900, offsetTop: 0 })).toBe(0)
  })
})

describe('as mudanças nas listas', () => {
  it('a frase de uma edição: o nome novo, fixar, desafixar, arquivar e desarquivar; sem nome novo, editar', () => {
    expect([{ nome: 'Remédios', cor: '#99b2d9' }, { fixada: true }, { fixada: false }, { arquivada: true }, { arquivada: false }, { icone: '💊' }]
      .map(oQueMudaNaLista)).toEqual(['Chamar de Remédios', 'Fixar', 'Desafixar', 'Arquivar', 'Desarquivar', 'Editar'])
  })

  it('as listas com uma mudada, e sem uma: as outras ficam como estavam, na mesma ordem', () => {
    const listas = [lista('m'), lista('d')]
    expect(comLista('d', { fixada: true, nome: 'Diversos' })(listas)).toEqual([lista('m'), lista('d', { fixada: true, nome: 'Diversos' })])
    expect(semLista('m')(listas)).toEqual([lista('d')])
  })

  it('uma mudança nas listas vai ao alterar da tela: mandada direto, mostrada nas listas do que a tela lê, para a fila, e com o depois', async () => {
    const f = vi.fn(async (_url: string, _opcoes?: RequestInit) => new Response(null, { status: 204 }))
    vi.stubGlobal('fetch', f)
    const alterar = vi.fn()
    const depois = vi.fn()
    const feita = { metodo: 'DELETE', rota: 'api/lista/listas/m', descricao: 'Apagar a lista m' }
    mudarListas(alterar, feita, semLista('m'), depois)
    const [direto, antes, naFila, aoFim] = alterar.mock.calls[0] as [() => Promise<unknown>, (v: object) => object, unknown, unknown]
    expect(antes({ listas: [lista('m'), lista('d')], itens: ['a'] })).toEqual({ listas: [lista('d')], itens: ['a'] })
    expect(naFila).toBe(feita)
    expect(aoFim).toBe(depois)
    await direto()
    expect(f.mock.calls.map(([url, opcoes]) => [url, opcoes?.method])).toEqual([['/api/lista/listas/m', 'DELETE']])
    expect(depois).not.toHaveBeenCalled()   // quem o chama é o alterar, quando a mudança está feita
    vi.unstubAllGlobals()
  })
})
