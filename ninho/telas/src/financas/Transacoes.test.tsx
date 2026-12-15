// @vitest-environment jsdom
import { act, cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import type { Correcao, Edicoes, Execucao, Transacao } from './api'
import { Transacoes } from './Transacoes'

// A parte Transações renderizada contra um servidor falso: os três avisos do aplicar (andamento, falha,
// edições pendentes), que nunca aparecem juntos, a execução que falha e a retomada do id guardado; a lista em
// grupos por dia, com a seleção que o dedo segurado liga, a mudança de categoria de várias e o desfazer (df-66255);
// e a lista de todos os meses, desenhada aos poucos, com a busca e os filtros no painel (df-65be2).

const transacao: Transacao = {
  id: 'a', date: '2026-06-30', anomes_key: 202606, description_normalized: 'Mercado Central',
  amount_signed: -10, account_type: 'Conta', categoria: 'Essencial', subcategoria: 'Mercado', corrigida: false, banco: 'Banco Azul', revisado: true,
}
const edicoes = (pendente: boolean): Edicoes => ({
  versao: 2, versao_aplicada: pendente ? 1 : 2, pendente, correcoes: [], categorias: [], regras: [], tipos: [],
})
const FIM = '2026-06-30T10:00:00'

/** Uma resposta que só chega quando o teste manda: o aplicar fica em curso enquanto o teste olha a tela. */
function adiado() {
  let responder!: (r: Response) => void
  const promessa = new Promise<Response>(r => { responder = r })
  return { promessa, responder }
}

/** O servidor falso: cada rota (método e endereço) com a resposta da vez; uma rota sem resposta é erro do teste. */
function servidor(rotas: Record<string, () => Response | Promise<Response>>) {
  const f = vi.fn(async (url: string, opcoes?: RequestInit) => {
    const rota = rotas[`${opcoes?.method} ${url}`]
    if (!rota) throw new Error(`rota não esperada: ${opcoes?.method} ${url}`)
    return rota()
  })
  vi.stubGlobal('fetch', f)
  return f
}

const LER = 'GET api/financas/transacoes'
const EDICOES = 'GET api/financas/edicoes'
const APLICAR = 'POST api/financas/aplicar'
const ANDAMENTO = 'GET api/financas/aplicar/r1?esperar=20'
const exec = (state: string, extra: Partial<Execucao> = {}): Execucao => ({ run_id: 'r1', state, finished_at: null, ...extra })

function mostrar(pessoa: string | null = null) {
  const aoAplicar = vi.fn()
  render(<Transacoes pessoa={pessoa} visivel aoAplicar={aoAplicar} gravacoes={0} fila={false} aoSairDaFila={() => {}} aoRevisar={() => {}} />)
  return aoAplicar
}

// A busca fica no painel dos Filtros: abre o painel na primeira vez.
function buscar(texto: string) {
  if (!screen.queryByRole('searchbox', { name: 'Buscar' })) fireEvent.click(screen.getByRole('button', { name: /^Filtros/ }))
  fireEvent.change(screen.getByRole('searchbox', { name: 'Buscar' }), { target: { value: texto } })
}

const pendencia = () => screen.queryByText('Há edições não aplicadas')
// O esqueleto da lista que ainda vem também é um status: o do aplicar é o outro.
const andamento = () => screen.queryAllByRole('status').find(s => s.textContent !== 'Carregando…') ?? null

beforeEach(() => localStorage.clear())
afterEach(() => { cleanup(); vi.unstubAllGlobals() })

describe('Transacoes: o aplicar', () => {
  it('com edições pendentes, avisa e oferece aplicar; aplicado, o aviso some e a tela relê', async () => {
    let pendente = true
    const execucao = adiado()
    servidor({
      [LER]: () => Response.json({ transacoes: [transacao] }),
      [EDICOES]: () => Response.json(edicoes(pendente)),
      [APLICAR]: () => Response.json(exec('pending')),
      [ANDAMENTO]: () => execucao.promessa,
    })
    const aoAplicar = mostrar()
    expect(await screen.findByText('Há edições não aplicadas')).toBeTruthy()
    fireEvent.click(screen.getByRole('button', { name: 'Aplicar' }))

    // Em curso: só a faixa de andamento, com o id guardado para a página recarregada retomar.
    await vi.waitFor(() => expect(andamento()?.textContent).toBe('Aplicando: na fila…'))
    expect(pendencia()).toBeNull()
    expect(localStorage.getItem('ninho.aplicar.run_id')).toBe('r1')

    pendente = false
    execucao.responder(Response.json(exec('success', { finished_at: FIM })))
    await vi.waitFor(() => expect(aoAplicar).toHaveBeenCalledOnce())
    expect(andamento()).toBeNull()
    expect(pendencia()).toBeNull()
    expect(screen.queryByRole('alert')).toBeNull()
    expect(localStorage.getItem('ninho.aplicar.run_id')).toBeNull()
  })

  it('a execução que falha mostra a tarefa e o motivo no lugar da pendência, e tentar de novo pede outra', async () => {
    const f = servidor({
      [LER]: () => Response.json({ transacoes: [transacao] }),
      [EDICOES]: () => Response.json(edicoes(true)),
      [APLICAR]: () => Response.json(exec('pending')),
      [ANDAMENTO]: () => Response.json(exec('failed', { finished_at: FIM, failed_task: 'classify', reason: 'regra inválida' })),
    })
    mostrar()
    fireEvent.click(await screen.findByRole('button', { name: 'Aplicar' }))

    const falha = await screen.findByRole('alert')
    expect(falha.textContent).toContain('O aplicar falhou na tarefa classify: regra inválida')
    expect(pendencia()).toBeNull()
    expect(andamento()).toBeNull()

    fireEvent.click(screen.getByRole('button', { name: 'Tentar de novo' }))
    await vi.waitFor(() => expect(f.mock.calls.filter(([url, o]) => o?.method === 'POST' && url === 'api/financas/aplicar')).toHaveLength(2))
  })

  it('o pedido recusado diz que o aplicar não começou', async () => {
    servidor({
      [LER]: () => Response.json({ transacoes: [transacao] }),
      [EDICOES]: () => Response.json(edicoes(true)),
      [APLICAR]: () => Response.json({ detail: 'O motor não respondeu' }, { status: 503 }),
    })
    mostrar()
    fireEvent.click(await screen.findByRole('button', { name: 'Aplicar' }))
    expect((await screen.findByRole('alert')).textContent).toContain('O aplicar não começou: O motor não respondeu')
    expect(pendencia()).toBeNull()
  })

  it('a página aberta com um aplicar guardado volta a segui-lo em vez de oferecer outro', async () => {
    localStorage.setItem('ninho.aplicar.run_id', 'r1')
    const execucao = adiado()
    servidor({
      [LER]: () => Response.json({ transacoes: [transacao] }),
      [EDICOES]: () => Response.json(edicoes(true)),
      'GET api/financas/aplicar/r1?esperar=0': () => execucao.promessa,
    })
    mostrar()
    expect(andamento()?.textContent).toBe('Aplicando…')
    await screen.findByText('Mercado Central')
    expect(screen.queryByRole('button', { name: 'Aplicar' })).toBeNull()
  })

  it('com os dados de outra pessoa, avisa a pendência mas não oferece aplicar nem segue o aplicar guardado', async () => {
    localStorage.setItem('ninho.aplicar.run_id', 'r1')
    servidor({
      'GET api/financas/transacoes?pessoa=p2': () => Response.json({ transacoes: [transacao] }),
      'GET api/financas/edicoes?pessoa=p2': () => Response.json(edicoes(true)),
    })
    mostrar('p2')
    expect(await screen.findByText('Há edições não aplicadas')).toBeTruthy()
    expect(screen.queryByRole('button', { name: 'Aplicar' })).toBeNull()
    expect(andamento()).toBeNull()
    expect(screen.queryByRole('button', { name: /Mercado Central/ })).toBeNull()
  })
})

describe('Transacoes: os dias e o lote', () => {
  const b: Transacao = { ...transacao, id: 'b', description_normalized: 'Farmácia', amount_signed: 4.5 }
  const c: Transacao = { ...transacao, id: 'c', date: '2026-06-29', description_normalized: 'Padaria', amount_signed: -1 }
  const CORRECOES = 'api/financas/correcoes'
  const categorias = [
    { subcategoria: 'Mercado', categoria: 'Essencial', tipo: 'saida' },
    { subcategoria: 'Saúde', categoria: 'Essencial', tipo: 'saida' },
  ]
  const linha = (nome: string) => screen.getByRole('button', { name: new RegExp(nome) })
  const selecao = () => screen.findByRole('region', { name: 'Seleção' })
  // Não há "Todas" (Lucas, 2026-12-15; df-ifc8e): cada linha se marca com o toque.
  const marcarAs3 = () => { for (const nome of ['Mercado Central', 'Farmácia', 'Padaria']) fireEvent.click(linha(nome)) }

  /** O servidor que guarda as correções: cada PUT e DELETE muda o que a leitura das edições devolve. */
  let recusar: string | undefined   // a transação cuja gravação o servidor recusa
  function comCorrecoes(iniciais: Correcao[], recusada?: string) {
    let correcoes = iniciais
    const gravados: string[] = []
    recusar = recusada
    const gravar = (metodo: string) => async (opcoes?: RequestInit) => {
      const { transacao_id, subcategoria } = JSON.parse(String(opcoes?.body))
      if (transacao_id === recusar) return Response.json({ detail: 'essa transação não existe' }, { status: 404 })
      gravados.push(`${metodo} ${transacao_id} ${subcategoria ?? ''}`.trim())
      correcoes = correcoes.filter(x => x.transacao_id !== transacao_id).concat(metodo === 'PUT' ? [{ transacao_id, subcategoria }] : [])
      return metodo === 'PUT' ? Response.json({ transacao_id, subcategoria }) : new Response(null, { status: 204 })
    }
    const rotas: Record<string, (opcoes?: RequestInit) => Response | Promise<Response>> = {
      [LER]: () => Response.json({ transacoes: [transacao, b, c] }),
      [EDICOES]: () => Response.json({ ...edicoes(false), correcoes, categorias }),
      [`PUT ${CORRECOES}`]: gravar('PUT'),
      [`DELETE ${CORRECOES}`]: gravar('DELETE'),
    }
    vi.stubGlobal('fetch', vi.fn(async (url: string, opcoes?: RequestInit) => rotas[`${opcoes?.method} ${url}`](opcoes)))
    return gravados
  }

  it('cada dia tem o seu cabeçalho com a soma das linhas que os filtros mostram', async () => {
    comCorrecoes([])
    mostrar()
    await screen.findByText('Mercado Central')
    const dias = () => screen.getAllByRole('heading').map(h => h.textContent?.replace(/\xa0/g, ' '))
    expect(dias()).toEqual(['ter., 30/06-R$ 5,50', 'seg., 29/06-R$ 1,00'])
    expect(screen.getByRole('list', { name: /30\/06/ }).children).toHaveLength(2)

    buscar('farm')
    expect(dias()).toEqual(['ter., 30/06R$ 4,50'])
  })

  it('o toque abre a linha; o dedo segurado liga a seleção, muda a categoria das marcadas e o aviso desfaz', async () => {
    const gravados = comCorrecoes([{ transacao_id: 'b', subcategoria: 'Mercado' }])
    mostrar()
    await screen.findByText('Mercado Central')

    // Um toque curto abre a correção da linha, como antes.
    fireEvent.pointerDown(linha('Padaria'))
    fireEvent.pointerUp(linha('Padaria'))
    fireEvent.click(linha('Padaria'))
    expect(linha('Padaria').getAttribute('aria-expanded')).toBe('true')

    fireEvent.pointerDown(linha('Mercado Central'))
    const barra = await selecao()
    // O clique que chega quando o dedo sai não desmarca a linha, e a linha que estava aberta fechou.
    fireEvent.pointerUp(linha('Mercado Central'))
    fireEvent.click(linha('Mercado Central'))
    expect(barra.textContent).toContain('1 selecionada')
    expect(linha('Mercado Central').getAttribute('aria-pressed')).toBe('true')
    expect(linha('Padaria').getAttribute('aria-pressed')).toBe('false')
    expect(screen.queryByRole('button', { name: 'Salvar' })).toBeNull()

    // Com a seleção ligada o toque marca e desmarca.
    fireEvent.click(linha('Padaria'))
    fireEvent.click(linha('Farmácia'))
    fireEvent.click(linha('Padaria'))
    expect(barra.textContent).toContain('2 selecionadas')
    const mudar = screen.getByRole('button', { name: 'Mudar' }) as HTMLButtonElement
    expect(mudar.disabled).toBe(true)
    fireEvent.change(screen.getByRole('combobox', { name: 'Nova categoria' }), { target: { value: 'Saúde' } })
    fireEvent.click(mudar)

    const aviso = await screen.findByRole('region', { name: 'Lote' })
    expect(aviso.textContent).toContain('2 transações mudadas para Saúde.')
    expect(document.activeElement).toBe(aviso)   // o leitor de tela lê o aviso, e o foco não cai no começo da página
    expect(gravados).toEqual(['PUT a Saúde', 'PUT b Saúde'])
    expect(screen.queryByRole('region', { name: 'Seleção' })).toBeNull()
    expect(screen.getAllByText('→ Saúde (falta aplicar)')).toHaveLength(2)

    // Desfazer devolve a cada uma o que tinha: a sem correção fica sem, a outra volta à dela.
    fireEvent.click(screen.getByRole('button', { name: 'Desfazer' }))
    await vi.waitFor(() => expect(screen.queryByRole('region', { name: 'Lote' })).toBeNull())
    expect(gravados.slice(2)).toEqual(['DELETE a', 'PUT b Mercado'])
    expect(screen.queryByText('→ Saúde (falta aplicar)')).toBeNull()
    expect(document.activeElement).toBe(screen.getByRole('region', { name: 'Transações' }))
  })

  it('"Selecionar" liga a seleção sem o dedo, não há "Todas", e "Cancelar" a desliga', async () => {
    comCorrecoes([])
    mostrar()
    await screen.findByText('Mercado Central')
    buscar('a')   // Mercado Central, Farmácia e Padaria
    fireEvent.click(screen.getByRole('button', { name: 'Selecionar' }))
    const barra = await selecao()
    expect(barra.textContent).toContain('0 selecionadas')
    expect(screen.queryByRole('button', { name: 'Todas' })).toBeNull()
    marcarAs3()
    expect(barra.textContent).toContain('3 selecionadas')
    // A marcada que um filtro esconde não conta, nem muda.
    buscar('farm')
    expect(barra.textContent).toContain('1 selecionada')
    fireEvent.click(screen.getByRole('button', { name: 'Cancelar' }))
    expect(screen.queryByRole('region', { name: 'Seleção' })).toBeNull()
    expect(linha('Farmácia').getAttribute('aria-expanded')).toBe('false')
  })

  it('o lote que para no meio diz quantas mudou e por quê, e desfaz as que mudou', async () => {
    const gravados = comCorrecoes([], 'b')
    mostrar()
    await screen.findByText('Mercado Central')
    fireEvent.click(screen.getByRole('button', { name: 'Selecionar' }))
    marcarAs3()
    fireEvent.change(screen.getByRole('combobox', { name: 'Nova categoria' }), { target: { value: 'Saúde' } })
    fireEvent.click(screen.getByRole('button', { name: 'Mudar' }))

    const aviso = await screen.findByRole('region', { name: 'Lote' })
    expect(aviso.textContent).toContain('1 de 3 mudadas para Saúde: essa transação não existe')
    fireEvent.click(screen.getByRole('button', { name: 'Desfazer' }))
    await vi.waitFor(() => expect(screen.queryByRole('region', { name: 'Lote' })).toBeNull())
    expect(gravados).toEqual(['PUT a Saúde', 'DELETE a'])
  })

  it('a transação que já está na categoria não é gravada, e o desfazer que para no meio só tenta de novo o que faltou', async () => {
    const gravados = comCorrecoes([])
    mostrar()
    await screen.findByText('Mercado Central')
    fireEvent.click(screen.getByRole('button', { name: 'Selecionar' }))
    marcarAs3()
    fireEvent.change(screen.getByRole('combobox', { name: 'Nova categoria' }), { target: { value: 'Saúde' } })
    fireEvent.click(screen.getByRole('button', { name: 'Mudar' }))
    expect((await screen.findByRole('region', { name: 'Lote' })).textContent).toContain('3 transações mudadas para Saúde.')

    recusar = 'b'
    fireEvent.click(screen.getByRole('button', { name: 'Desfazer' }))
    await vi.waitFor(() => expect(screen.getByRole('region', { name: 'Lote' }).textContent)
      .toContain('Não foi possível desfazer tudo: essa transação não existe'))
    recusar = undefined
    fireEvent.click(screen.getByRole('button', { name: 'Desfazer' }))
    await vi.waitFor(() => expect(screen.queryByRole('region', { name: 'Lote' })).toBeNull())
    expect(gravados.slice(3)).toEqual(['DELETE a', 'DELETE b', 'DELETE c'])

    // Mudar de novo para a categoria que as regras já dão não grava nada nem deixa aviso.
    fireEvent.click(screen.getByRole('button', { name: 'Selecionar' }))
    marcarAs3()
    fireEvent.change(screen.getByRole('combobox', { name: 'Nova categoria' }), { target: { value: 'Mercado' } })
    fireEvent.click(screen.getByRole('button', { name: 'Mudar' }))
    await vi.waitFor(() => expect(screen.queryByRole('region', { name: 'Seleção' })).toBeNull())
    expect(screen.queryByRole('region', { name: 'Lote' })).toBeNull()
    expect(gravados).toHaveLength(6)
  })

  it('o dedo que anda ou que o navegador cancela não liga a seleção; o toque longo do Android (menu de contexto) liga', async () => {
    comCorrecoes([])
    mostrar()
    await screen.findByText('Mercado Central')
    const dedo = { pointerType: 'touch', clientX: 100, clientY: 100 }
    const meioSegundo = () => new Promise(passou => setTimeout(passou, 600))

    fireEvent.pointerDown(linha('Padaria'), dedo)
    fireEvent.pointerMove(linha('Padaria'), { ...dedo, clientY: 130 })   // está rolando a página
    await meioSegundo()
    expect(screen.queryByRole('region', { name: 'Seleção' })).toBeNull()

    fireEvent.pointerDown(linha('Padaria'), dedo)
    fireEvent.pointerMove(linha('Padaria'), { ...dedo, clientY: 104 })   // o dedo parado treme
    fireEvent.pointerCancel(linha('Padaria'), dedo)
    await meioSegundo()
    expect(screen.queryByRole('region', { name: 'Seleção' })).toBeNull()

    fireEvent.pointerDown(linha('Padaria'), dedo)
    expect(fireEvent.contextMenu(linha('Padaria'))).toBe(false)   // o menu do navegador não abre
    expect((await selecao()).textContent).toContain('1 selecionada')
    await meioSegundo()   // o relógio do segurar não dispara de novo
    expect(linha('Padaria').getAttribute('aria-pressed')).toBe('true')
  })

  it('com os dados de outra pessoa não há seleção: nem o botão, nem o dedo segurado', async () => {
    servidor({
      'GET api/financas/transacoes?pessoa=p2': () => Response.json({ transacoes: [transacao] }),
      'GET api/financas/edicoes?pessoa=p2': () => Response.json(edicoes(false)),
    })
    mostrar('p2')
    fireEvent.pointerDown(await screen.findByText('Mercado Central'))
    await new Promise(passou => setTimeout(passou, 600))
    expect(screen.queryByRole('region', { name: 'Seleção' })).toBeNull()
    expect(screen.queryByRole('button', { name: 'Selecionar' })).toBeNull()
  })
})

describe('Transacoes: todos os meses', () => {
  // Uma transação por dia, do mais novo ao mais antigo, em dois bancos e dois meses.
  const muitas = (n: number): Transacao[] => Array.from({ length: n }, (_, i) => {
    const dia = new Date(Date.UTC(2026, 5, 30) - i * 86_400_000).toISOString().slice(0, 10)
    return { ...transacao, id: `t${i}`, date: dia, anomes_key: Number(dia.slice(0, 7).replace('-', '')),
      description_normalized: `Compra ${i}`, banco: i % 2 ? 'Banco Verde' : 'Banco Azul' }
  })
  const desenhadas = () => screen.getByRole('region', { name: 'Transações' }).querySelectorAll('li').length
  const contagem = () => screen.getByText(/^\d+ transaç(ão|ões)$/).textContent

  /** O vigia do fim da lista, que o jsdom não tem: o teste diz quando o fim está à vista. */
  function vigiaFalso() {
    const vigias: { avisar: IntersectionObserverCallback; alvos: Element[] }[] = []
    vi.stubGlobal('IntersectionObserver', class {
      readonly vigia: { avisar: IntersectionObserverCallback; alvos: Element[] }
      constructor(avisar: IntersectionObserverCallback) { this.vigia = { avisar, alvos: [] }; vigias.push(this.vigia) }
      observe(alvo: Element) { this.vigia.alvos.push(alvo) }
      disconnect() { this.vigia.alvos = [] }
    })
    // A resposta do servidor chega fora do act: o efeito que liga o vigia pode rodar depois de a linha aparecer.
    return async () => {
      await vi.waitFor(() => expect(vigias.some(v => v.alvos.length > 0)).toBe(true))
      act(() => {
        const ativo = vigias.filter(v => v.alvos.length > 0).at(-1)!
        ativo.avisar(ativo.alvos.map(alvo => ({ isIntersecting: true, target: alvo }) as IntersectionObserverEntry), {} as IntersectionObserver)
      })
    }
  }

  it('lê todos os meses de uma vez e desenha aos poucos: chegar ao fim ou tocar em "Mostrar mais" desenha mais', async () => {
    const chegarAoFim = vigiaFalso()
    servidor({ [LER]: () => Response.json({ transacoes: muitas(100) }), [EDICOES]: () => Response.json(edicoes(false)) })
    mostrar()
    await screen.findByText('Compra 0')
    expect(contagem()).toContain('100 transações')
    expect(desenhadas()).toBe(40)

    await chegarAoFim()
    expect(desenhadas()).toBe(80)
    fireEvent.click(screen.getByRole('button', { name: 'Mostrar mais' }))
    expect(desenhadas()).toBe(100)
    expect(screen.queryByRole('button', { name: 'Mostrar mais' })).toBeNull()
    expect(screen.getByText('Compra 99')).toBeTruthy()   // a mais antiga, de março

    // Um filtro novo volta a desenhar do começo.
    buscar('compra')
    expect(desenhadas()).toBe(40)
  })

  it('o período, o banco e a busca ficam no painel dos Filtros, que conta os escolhidos e os limpa', async () => {
    servidor({ [LER]: () => Response.json({ transacoes: muitas(30) }), [EDICOES]: () => Response.json(edicoes(false)) })
    mostrar()
    await screen.findByText('Compra 0')
    expect(screen.queryByRole('searchbox', { name: 'Buscar' })).toBeNull()
    const filtros = screen.getByRole('button', { name: 'Filtros' })
    fireEvent.click(filtros)
    expect(filtros.getAttribute('aria-expanded')).toBe('true')

    fireEvent.change(screen.getByLabelText('De'), { target: { value: '2026-06-21' } })
    fireEvent.change(screen.getByLabelText('Até'), { target: { value: '2026-06-30' } })
    expect(contagem()).toContain('10 transações')
    fireEvent.change(screen.getByRole('combobox', { name: 'Banco' }), { target: { value: 'Banco Verde' } })
    expect(contagem()).toContain('5 transações')
    buscar('compra 1')   // Compra 1, 3, 5, 7 e 9 são do Verde; só a 1 casa
    expect(contagem()).toContain('1 transação')
    expect(filtros.textContent).toBe('Filtros (3)')

    fireEvent.click(screen.getByRole('button', { name: 'Limpar filtros' }))
    expect(contagem()).toContain('30 transações')
    expect(filtros.textContent).toBe('Filtros')
    expect((screen.getByLabelText('De') as HTMLInputElement).value).toBe('')
  })

  it('sem transação nenhuma, diz que elas chegam com a rodada', async () => {
    servidor({ [LER]: () => Response.json({ transacoes: [] }), [EDICOES]: () => Response.json(edicoes(false)) })
    mostrar()
    expect(await screen.findByText('Nenhuma transação ainda.')).toBeTruthy()
  })
})

describe('Transacoes: revisar (df-8ghce.6)', () => {
  const a: Transacao = { ...transacao, revisado: false }
  const b: Transacao = { ...transacao, id: 'b', description_normalized: 'Farmácia', revisado: true }
  const c: Transacao = { ...transacao, id: 'c', description_normalized: 'Padaria', revisado: false }
  const antigo: Transacao = { ...transacao, id: 'd', date: '2026-03-02', anomes_key: 202603, description_normalized: 'Livraria', revisado: false }
  const REVISOES = 'api/financas/revisoes'
  const FILA = 'GET api/financas/revisoes/transacoes'
  const linha = (nome: string) => screen.getByRole('button', { name: new RegExp(nome) })
  const pontos = () => screen.queryAllByText('Não revisada.')

  /** O servidor que guarda as marcas: devolve os pedidos de marcar e desmarcar; `recusa` faz o servidor responder 500 a esse método. */
  function comRevisoes(recusa?: 'PUT' | 'DELETE') {
    const pedidos: string[] = []
    const rotas: Record<string, (opcoes?: RequestInit) => Response> = {
      [LER]: () => Response.json({ transacoes: [a, b, c] }),
      [FILA]: () => Response.json({ transacoes: [a, c, antigo] }),
      [EDICOES]: () => Response.json(edicoes(false)),
    }
    for (const metodo of ['PUT', 'DELETE']) {
      rotas[`${metodo} ${REVISOES}`] = opcoes => {
        if (metodo === recusa) return Response.json({ detail: 'banco fora do ar' }, { status: 500 })
        pedidos.push(`${metodo} ${JSON.parse(String(opcoes?.body)).transacao_ids.join(',')}`)
        return new Response(null, { status: 204 })
      }
    }
    vi.stubGlobal('fetch', vi.fn(async (url: string, opcoes?: RequestInit) => rotas[`${opcoes?.method} ${url}`](opcoes)))
    return pedidos
  }
  const mostrarRevisar = (extra: { fila?: boolean; pessoa?: string | null } = {}) => {
    const aoRevisar = vi.fn()
    const aoSair = vi.fn()
    render(<Transacoes pessoa={extra.pessoa ?? null} visivel aoAplicar={() => {}} gravacoes={0}
      fila={extra.fila ?? false} aoSairDaFila={aoSair} aoRevisar={aoRevisar} />)
    return { aoRevisar, aoSair }
  }

  it('a lista marca só os não revisados com o ponto, e a linha revisada não oferece "Revisado"', async () => {
    comRevisoes()
    mostrarRevisar()
    await screen.findByText('Padaria')
    expect(pontos()).toHaveLength(2)
    fireEvent.click(linha('Padaria'))
    expect(screen.getByRole('button', { name: 'Revisado' })).toBeTruthy()
    fireEvent.click(linha('Padaria'))
    fireEvent.click(linha('Farmácia'))
    expect(screen.queryByRole('button', { name: 'Revisado' })).toBeNull()
  })

  it('a fila lista só os não revisados, e quem sai dela volta a todas', async () => {
    comRevisoes()
    const { aoSair } = mostrarRevisar({ fila: true })
    await screen.findByText('Livraria')
    expect(screen.getByText('Padaria')).toBeTruthy()
    expect(screen.queryByText('Farmácia')).toBeNull()   // a já revisada não está na fila
    expect(screen.getAllByRole('heading').map(h => h.textContent).join(' ')).toContain('02/03/2026')   // o dia de outro mês, com o ano
    expect(screen.getByRole('region', { name: 'Fila para revisar' })).toBeTruthy()
    fireEvent.click(screen.getByRole('button', { name: 'Voltar a todas' }))
    expect(aoSair).toHaveBeenCalledOnce()
  })

  it('"Voltar a todas" deixa o foco na lista, não no começo da página', async () => {
    comRevisoes()
    const aoSair = vi.fn()
    const tela = (fila: boolean) => <Transacoes pessoa={null} visivel aoAplicar={() => {}} gravacoes={0} fila={fila} aoSairDaFila={aoSair} aoRevisar={() => {}} />
    const { rerender } = render(tela(true))
    await screen.findByText('Livraria')
    rerender(tela(false))
    await screen.findByRole('region', { name: 'Transações' })
    await vi.waitFor(() => expect(document.activeElement).toBe(screen.getByRole('region', { name: 'Transações' })))
  })

  it('na fila, "Revisado" tira o lançamento da fila e da contagem, e o aviso o devolve', async () => {
    const pedidos = comRevisoes()
    const { aoRevisar } = mostrarRevisar({ fila: true })
    await screen.findByText('Livraria')
    fireEvent.click(linha('Livraria'))
    fireEvent.click(screen.getByRole('button', { name: 'Revisado' }))
    const aviso = await screen.findByRole('region', { name: 'Lote' })
    expect(aviso.textContent).toContain('1 transação revisada.')
    expect(pedidos).toEqual(['PUT d'])
    expect(aoRevisar).toHaveBeenCalledTimes(1)
    expect(screen.queryByText('Livraria')).toBeNull()

    fireEvent.click(screen.getByRole('button', { name: 'Desfazer' }))
    await vi.waitFor(() => expect(screen.queryByRole('region', { name: 'Lote' })).toBeNull())
    expect(pedidos).toEqual(['PUT d', 'DELETE d'])
    expect(aoRevisar).toHaveBeenCalledTimes(2)
    expect(screen.getByText('Livraria')).toBeTruthy()
  })

  it('a fila toda revisada diz que não há nada para revisar', async () => {
    comRevisoes()
    mostrarRevisar({ fila: true })
    await screen.findByText('Livraria')
    fireEvent.click(screen.getByRole('button', { name: 'Selecionar' }))
    for (const nome of ['Mercado Central', 'Padaria', 'Livraria']) fireEvent.click(linha(nome))
    fireEvent.click(screen.getByRole('button', { name: 'Revisado' }))
    expect(await screen.findByText(/Nada para revisar/)).toBeTruthy()
  })

  it('a barra de seleção marca vários de uma vez, só os que faltam, e o aviso desfaz', async () => {
    const pedidos = comRevisoes()
    mostrarRevisar()
    await screen.findByText('Padaria')
    fireEvent.click(screen.getByRole('button', { name: 'Selecionar' }))
    for (const nome of ['Mercado Central', 'Farmácia', 'Padaria']) fireEvent.click(linha(nome))
    fireEvent.click(screen.getByRole('button', { name: 'Revisado' }))
    const aviso = await screen.findByRole('region', { name: 'Lote' })
    expect(aviso.textContent).toContain('2 transações revisadas.')
    expect(pedidos).toEqual(['PUT a,c'])
    expect(pontos()).toHaveLength(0)
    fireEvent.click(screen.getByRole('button', { name: 'Desfazer' }))
    await vi.waitFor(() => expect(pedidos).toEqual(['PUT a,c', 'DELETE a,c']))
    await vi.waitFor(() => expect(pontos()).toHaveLength(2))
  })

  it('o botão da categoria não diz "Mudando…" enquanto é o "Revisado" que grava', async () => {
    const lento = adiado()
    comRevisoes()
    const base = vi.mocked(fetch).getMockImplementation()!
    vi.stubGlobal('fetch', vi.fn(async (url: string, opcoes?: RequestInit) => (opcoes?.method === 'PUT' ? lento.promessa : base(url, opcoes))))
    mostrarRevisar()
    await screen.findByText('Padaria')
    fireEvent.click(screen.getByRole('button', { name: 'Selecionar' }))
    for (const nome of ['Mercado Central', 'Farmácia', 'Padaria']) fireEvent.click(linha(nome))
    fireEvent.click(screen.getByRole('button', { name: 'Revisado' }))
    expect((screen.getByRole('button', { name: 'Mudar' }) as HTMLButtonElement).disabled).toBe(true)
    expect(screen.queryByText('Mudando…')).toBeNull()
    lento.responder(new Response(null, { status: 204 }))
    await screen.findByRole('region', { name: 'Lote' })
  })

  it('um segundo "Revisado" seguido leva o foco ao aviso de novo', async () => {
    comRevisoes()
    mostrarRevisar()
    await screen.findByText('Padaria')
    fireEvent.click(linha('Mercado Central'))
    fireEvent.click(screen.getByRole('button', { name: 'Revisado' }))
    const aviso = await screen.findByRole('region', { name: 'Lote' })
    expect(document.activeElement).toBe(aviso)
    ;(document.activeElement as HTMLElement).blur()
    fireEvent.click(linha('Padaria'))
    fireEvent.click(screen.getByRole('button', { name: 'Revisado' }))
    await vi.waitFor(() => expect(screen.queryByRole('button', { name: 'Revisado' })).toBeNull())
    await vi.waitFor(() => expect(document.activeElement).toBe(screen.getByRole('region', { name: 'Lote' })))
  })

  it('a marca que o servidor recusa fica na linha, sem aviso e sem baixar a contagem', async () => {
    comRevisoes('PUT')
    const { aoRevisar } = mostrarRevisar()
    await screen.findByText('Padaria')
    fireEvent.click(linha('Padaria'))
    fireEvent.click(screen.getByRole('button', { name: 'Revisado' }))
    expect((await screen.findByRole('alert')).textContent).toContain('banco fora do ar')
    expect(screen.queryByRole('region', { name: 'Lote' })).toBeNull()
    expect(aoRevisar).not.toHaveBeenCalled()
    expect(pontos()).toHaveLength(2)
  })

  it('a marca em lote que o servidor recusa diz isso no aviso, sem desfazer', async () => {
    comRevisoes('PUT')
    const { aoRevisar } = mostrarRevisar()
    await screen.findByText('Padaria')
    fireEvent.click(screen.getByRole('button', { name: 'Selecionar' }))
    for (const nome of ['Mercado Central', 'Farmácia', 'Padaria']) fireEvent.click(linha(nome))
    fireEvent.click(screen.getByRole('button', { name: 'Revisado' }))
    const aviso = await screen.findByRole('region', { name: 'Lote' })
    expect(aviso.textContent).toContain('Não foi possível marcar como revisadas: banco fora do ar')
    expect(screen.queryByRole('button', { name: 'Desfazer' })).toBeNull()
    expect(aoRevisar).not.toHaveBeenCalled()
    expect(pontos()).toHaveLength(2)
  })

  it('o desfazer que o servidor recusa mantém a marca e oferece tentar de novo', async () => {
    const respostas = { recusar: false }
    const pedidos = comRevisoes()
    const base = vi.mocked(fetch).getMockImplementation()!
    vi.stubGlobal('fetch', vi.fn(async (url: string, opcoes?: RequestInit) => (opcoes?.method === 'DELETE' && respostas.recusar
      ? Response.json({ detail: 'banco fora do ar' }, { status: 500 }) : base(url, opcoes))))
    mostrarRevisar()
    await screen.findByText('Padaria')
    fireEvent.click(linha('Padaria'))
    fireEvent.click(screen.getByRole('button', { name: 'Revisado' }))
    await screen.findByRole('region', { name: 'Lote' })
    respostas.recusar = true
    fireEvent.click(screen.getByRole('button', { name: 'Desfazer' }))
    await vi.waitFor(() => expect(screen.getByRole('region', { name: 'Lote' }).textContent).toContain('Não foi possível desfazer: banco fora do ar'))
    expect(pontos()).toHaveLength(1)
    respostas.recusar = false
    fireEvent.click(screen.getByRole('button', { name: 'Desfazer' }))
    await vi.waitFor(() => expect(pedidos).toEqual(['PUT c', 'DELETE c']))
  })

  it('o lote que termina depois de abrir a fila não deixa aviso nela', async () => {
    const lento = adiado()
    comRevisoes()
    const base = vi.mocked(fetch).getMockImplementation()!
    vi.stubGlobal('fetch', vi.fn(async (url: string, opcoes?: RequestInit) => (opcoes?.method === 'PUT' ? lento.promessa : base(url, opcoes))))
    const aoRevisar = vi.fn()
    const tela = (fila: boolean) => <Transacoes pessoa={null} visivel aoAplicar={() => {}} gravacoes={0} fila={fila} aoSairDaFila={() => {}} aoRevisar={aoRevisar} />
    const { rerender } = render(tela(false))
    await screen.findByText('Padaria')
    fireEvent.click(screen.getByRole('button', { name: 'Selecionar' }))
    for (const nome of ['Mercado Central', 'Farmácia', 'Padaria']) fireEvent.click(linha(nome))
    fireEvent.click(screen.getByRole('button', { name: 'Revisado' }))
    rerender(tela(true))
    await screen.findByText('Livraria')
    lento.responder(new Response(null, { status: 204 }))
    await vi.waitFor(() => expect(aoRevisar).toHaveBeenCalled())
    await new Promise(passou => setTimeout(passou, 50))
    expect(screen.queryByRole('region', { name: 'Lote' })).toBeNull()
  })

  it('as contas sem dono não levam o ponto', async () => {
    servidor({
      'GET api/financas/transacoes?pessoa=sem-dono': () => Response.json({ transacoes: [a] }),
    })
    mostrarRevisar({ pessoa: 'sem-dono' })
    await screen.findByText('Mercado Central')
    expect(pontos()).toHaveLength(0)
  })

  it('com os dados de outra pessoa a linha mostra o ponto e não há controle de revisar', async () => {
    servidor({
      'GET api/financas/transacoes?pessoa=p2': () => Response.json({ transacoes: [a] }),
      'GET api/financas/edicoes?pessoa=p2': () => Response.json(edicoes(false)),
    })
    mostrarRevisar({ pessoa: 'p2' })
    await screen.findByText('Mercado Central')
    expect(pontos()).toHaveLength(1)
    expect(screen.queryByRole('button', { name: 'Revisado' })).toBeNull()
    expect(screen.queryByRole('button', { name: 'Selecionar' })).toBeNull()
  })
})
