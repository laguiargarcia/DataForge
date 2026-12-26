// @vitest-environment jsdom
import { act, cleanup, fireEvent, render, screen, within } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import type { Correcao, Edicoes, Execucao, Transacao } from './api'
import { Transacoes } from './Transacoes'
import { redeDoNinho } from '../test/rede'

// A parte Transações renderizada contra um servidor falso: os três avisos do aplicar (andamento, falha,
// edições pendentes), que nunca aparecem juntos, a execução que falha e a retomada do id guardado; a lista em
// grupos por dia, com a seleção que só o dedo segurado liga, a mudança de categoria de várias e o desfazer (df-66255);
// a lista de todos os meses, desenhada aos poucos, com a busca e os filtros no painel (df-65be2); e o "Revisado" com o
// filtro "Só não revisadas" (df-uyqru).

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

const LER = 'GET /api/financas/transacoes'
const EDICOES = 'GET /api/financas/edicoes'
const APLICAR = 'POST /api/financas/aplicar'
const ANDAMENTO = 'GET /api/financas/aplicar/r1?esperar=20'
const exec = (state: string, extra: Partial<Execucao> = {}): Execucao => ({ run_id: 'r1', state, finished_at: null, ...extra })

function mostrar(pessoa: string | null = null) {
  const aoAplicar = vi.fn()
  render(<Transacoes pessoa={pessoa} visivel aoAplicar={aoAplicar} gravacoes={0} coletas={0} />)
  return aoAplicar
}

// A busca fica no painel dos Filtros: abre o painel na primeira vez.
function buscar(texto: string) {
  if (!screen.queryByRole('searchbox', { name: 'Buscar' })) fireEvent.click(screen.getByRole('button', { name: /^Filtros/ }))
  fireEvent.change(screen.getByRole('searchbox', { name: 'Buscar' }), { target: { value: texto } })
}

// A seleção só liga com o dedo segurado (df-uyqru): aqui, o toque longo do Android, que não espera o meio segundo. O
// clique de quando o dedo sai não desmarca a linha.
function segurar(linha: HTMLElement) {
  fireEvent.pointerDown(linha, { pointerType: 'touch' })
  fireEvent.contextMenu(linha)
  fireEvent.pointerUp(linha)
  fireEvent.click(linha)
}

const pendencia = () => screen.queryByText('Há edições não aplicadas')
// O esqueleto da lista que ainda vem também é um status: o do aplicar é o outro.
const andamento = () => screen.queryAllByRole('status').find(s => s.textContent !== 'Carregando…') ?? null

beforeEach(() => localStorage.clear())
// O teste que deixa a rede caída não a deixa caída para o seguinte, que releria ao vê-la voltar.
beforeEach(() => redeDoNinho(true))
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
    await vi.waitFor(() => expect(andamento()?.textContent).toBe('Aplicando: esperando a atualização em curso terminar…'))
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

  it('a releitura de depois do aplicar que falha mostra o erro no lugar da lista de antes', async () => {
    let semRede = false
    const ler = (corpo: object) => () => (semRede ? Promise.reject(new TypeError('Failed to fetch')) : Response.json(corpo))
    servidor({
      [LER]: ler({ transacoes: [transacao] }),
      [EDICOES]: ler(edicoes(true)),
      [APLICAR]: () => { semRede = true; return Response.json(exec('pending')) },
      [ANDAMENTO]: () => Response.json(exec('success', { finished_at: FIM })),
    })
    mostrar()
    fireEvent.click(await screen.findByRole('button', { name: 'Aplicar' }))
    expect(await screen.findByText(/Não foi possível carregar as transações/)).toBeTruthy()
    expect(screen.getByText(/Não foi possível ler as edições/)).toBeTruthy()
    expect(screen.queryByText('Mercado Central')).toBeNull()
  })

  it('uma coleta que termina relê as transações e as edições, sem voltar ao esqueleto', async () => {
    let lista = [transacao]
    const pedidos = servidor({
      [LER]: () => Response.json({ transacoes: lista }),
      [EDICOES]: () => Response.json(edicoes(false)),
    })
    const { rerender } = render(<Transacoes pessoa={null} visivel aoAplicar={vi.fn()} gravacoes={0} coletas={0} />)
    await screen.findByText('Mercado Central')
    lista = [transacao, { ...transacao, id: 'b', description_normalized: 'Padaria Nova' }]
    const releitura = adiado()
    const servidas = pedidos.getMockImplementation()!
    pedidos.mockImplementation(async (url, opcoes) => (url.endsWith('transacoes') ? (await releitura.promessa, servidas(url, opcoes)) : servidas(url, opcoes)))
    rerender(<Transacoes pessoa={null} visivel aoAplicar={vi.fn()} gravacoes={0} coletas={1} />)
    expect(screen.getByText('Mercado Central')).toBeTruthy()   // o que estava na tela fica até a resposta
    await act(async () => releitura.responder(new Response()))
    expect(await screen.findByText('Padaria Nova')).toBeTruthy()
    expect(pedidos.mock.calls.map(([url]) => url)).toEqual(['/api/financas/transacoes', '/api/financas/edicoes', '/api/financas/transacoes', '/api/financas/edicoes'])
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
    await vi.waitFor(() => expect(f.mock.calls.filter(([url, o]) => o?.method === 'POST' && url === '/api/financas/aplicar')).toHaveLength(2))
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
      'GET /api/financas/aplicar/r1?esperar=0': () => execucao.promessa,
    })
    mostrar()
    expect(andamento()?.textContent).toBe('Aplicando…')
    await screen.findByText('Mercado Central')
    expect(screen.queryByRole('button', { name: 'Aplicar' })).toBeNull()
  })

  it('com os dados de outra pessoa, avisa a pendência mas não oferece aplicar nem segue o aplicar guardado', async () => {
    localStorage.setItem('ninho.aplicar.run_id', 'r1')
    servidor({
      'GET /api/financas/transacoes?pessoa=p2': () => Response.json({ transacoes: [transacao] }),
      'GET /api/financas/edicoes?pessoa=p2': () => Response.json(edicoes(true)),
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
  const CORRECOES = '/api/financas/correcoes'
  const categorias = [
    { subcategoria: 'Mercado', categoria: 'Essencial', tipo: 'saida' },
    { subcategoria: 'Saúde', categoria: 'Essencial', tipo: 'saida' },
  ]
  const linha = (nome: string) => screen.getByRole('button', { name: new RegExp(nome) })
  const selecao = () => screen.findByRole('region', { name: 'Seleção' })
  // Não há "Todas" (Lucas, 2026-12-15; df-ifc8e): a primeira se marca ao segurar, as outras com o toque.
  const marcarAs3 = () => { segurar(linha('Mercado Central')); for (const nome of ['Farmácia', 'Padaria']) fireEvent.click(linha(nome)) }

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
    await vi.waitFor(() => expect(document.activeElement).toBe(aviso))   // o leitor de tela lê o aviso, e o foco não cai no começo da página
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

  it('não há "Selecionar" nem "Todas": só segurar liga a seleção, e "Cancelar" a desliga', async () => {
    comCorrecoes([])
    mostrar()
    await screen.findByText('Mercado Central')
    buscar('a')   // Mercado Central, Farmácia e Padaria
    expect(screen.queryByRole('button', { name: 'Selecionar' })).toBeNull()
    marcarAs3()
    const barra = await selecao()
    expect(screen.queryByRole('button', { name: 'Todas' })).toBeNull()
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
      'GET /api/financas/transacoes?pessoa=p2': () => Response.json({ transacoes: [transacao] }),
      'GET /api/financas/edicoes?pessoa=p2': () => Response.json(edicoes(false)),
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

describe('Transacoes: revisar (df-8ghce.6, df-uyqru)', () => {
  const a: Transacao = { ...transacao, revisado: false }
  const b: Transacao = { ...transacao, id: 'b', description_normalized: 'Farmácia', revisado: true }
  const c: Transacao = { ...transacao, id: 'c', description_normalized: 'Padaria', revisado: false }
  const REVISOES = '/api/financas/revisoes'
  const linha = (nome: string) => screen.getByRole('button', { name: new RegExp(nome) })
  const contagem = () => screen.getByText(/^\d+ transaç(ão|ões)$/).textContent
  const soNaoRevisadas = () => {
    if (!screen.queryByRole('checkbox', { name: 'Só não revisadas' })) fireEvent.click(screen.getByRole('button', { name: /^Filtros/ }))
    fireEvent.click(screen.getByRole('checkbox', { name: 'Só não revisadas' }))
  }
  const selecionarAs3 = () => { segurar(linha('Mercado Central')); for (const nome of ['Farmácia', 'Padaria']) fireEvent.click(linha(nome)) }

  /** O servidor que guarda as marcas: devolve os pedidos de marcar e desmarcar; `recusa` faz o servidor responder 500 a esse método. */
  function comRevisoes(recusa?: 'PUT' | 'DELETE') {
    const pedidos: string[] = []
    const rotas: Record<string, (opcoes?: RequestInit) => Response> = {
      [LER]: () => Response.json({ transacoes: [a, b, c] }),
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

  it('nenhuma linha leva marca de não revisada, e só a não revisada oferece "Revisado" ao abrir', async () => {
    comRevisoes()
    mostrar()
    await screen.findByText('Padaria')
    expect(screen.queryByText(/não revisada/i)).toBeNull()
    fireEvent.click(linha('Padaria'))
    expect(screen.getByRole('button', { name: 'Revisado' })).toBeTruthy()
    fireEvent.click(linha('Padaria'))
    fireEvent.click(linha('Farmácia'))
    expect(screen.queryByRole('button', { name: 'Revisado' })).toBeNull()
  })

  it('o filtro "Só não revisadas" lista só elas e conta como um filtro', async () => {
    comRevisoes()
    mostrar()
    await screen.findByText('Padaria')
    expect(contagem()).toBe('3 transações')
    soNaoRevisadas()
    expect(contagem()).toBe('2 transações')
    expect(screen.queryByText('Farmácia')).toBeNull()   // a já revisada
    expect(screen.getByRole('button', { name: /^Filtros/ }).textContent).toBe('Filtros (1)')
    fireEvent.click(screen.getByRole('button', { name: 'Limpar filtros' }))
    expect(contagem()).toBe('3 transações')
    expect((screen.getByRole('checkbox', { name: 'Só não revisadas' }) as HTMLInputElement).checked).toBe(false)
  })

  it('com o filtro, "Revisado" tira o lançamento da lista e o aviso o devolve', async () => {
    const pedidos = comRevisoes()
    mostrar()
    await screen.findByText('Padaria')
    soNaoRevisadas()
    fireEvent.click(linha('Padaria'))
    fireEvent.click(screen.getByRole('button', { name: 'Revisado' }))
    const aviso = await screen.findByRole('region', { name: 'Lote' })
    expect(aviso.textContent).toContain('1 transação revisada.')
    expect(pedidos).toEqual(['PUT c'])
    expect(screen.queryByText('Padaria')).toBeNull()

    fireEvent.click(screen.getByRole('button', { name: 'Desfazer' }))
    await vi.waitFor(() => expect(screen.queryByRole('region', { name: 'Lote' })).toBeNull())
    expect(pedidos).toEqual(['PUT c', 'DELETE c'])
    expect(screen.getByText('Padaria')).toBeTruthy()
  })

  it('a barra de seleção marca vários de uma vez, só os que faltam, e o aviso desfaz', async () => {
    const pedidos = comRevisoes()
    mostrar()
    await screen.findByText('Padaria')
    selecionarAs3()
    fireEvent.click(screen.getByRole('button', { name: 'Revisado' }))
    const aviso = await screen.findByRole('region', { name: 'Lote' })
    expect(aviso.textContent).toContain('2 transações revisadas.')
    expect(pedidos).toEqual(['PUT a,c'])
    soNaoRevisadas()
    expect(screen.getByText('Nenhuma transação com esses filtros.')).toBeTruthy()
    fireEvent.click(screen.getByRole('button', { name: 'Desfazer' }))
    await vi.waitFor(() => expect(pedidos).toEqual(['PUT a,c', 'DELETE a,c']))
    await vi.waitFor(() => expect(contagem()).toBe('2 transações'))
  })

  it('o botão da categoria não diz "Mudando…" enquanto é o "Revisado" que grava', async () => {
    const lento = adiado()
    comRevisoes()
    const base = vi.mocked(fetch).getMockImplementation()!
    vi.stubGlobal('fetch', vi.fn(async (url: string, opcoes?: RequestInit) => (opcoes?.method === 'PUT' ? lento.promessa : base(url, opcoes))))
    mostrar()
    await screen.findByText('Padaria')
    selecionarAs3()
    fireEvent.click(screen.getByRole('button', { name: 'Revisado' }))
    expect((screen.getByRole('button', { name: 'Mudar' }) as HTMLButtonElement).disabled).toBe(true)
    expect(screen.queryByText('Mudando…')).toBeNull()
    lento.responder(new Response(null, { status: 204 }))
    await screen.findByRole('region', { name: 'Lote' })
  })

  it('um segundo "Revisado" seguido leva o foco ao aviso de novo', async () => {
    comRevisoes()
    mostrar()
    await screen.findByText('Padaria')
    fireEvent.click(linha('Mercado Central'))
    fireEvent.click(screen.getByRole('button', { name: 'Revisado' }))
    const aviso = await screen.findByRole('region', { name: 'Lote' })
    await vi.waitFor(() => expect(document.activeElement).toBe(aviso))   // o foco vem num efeito, depois de o aviso aparecer
    ;(document.activeElement as HTMLElement).blur()
    fireEvent.click(linha('Padaria'))
    fireEvent.click(screen.getByRole('button', { name: 'Revisado' }))
    await vi.waitFor(() => expect(screen.queryByRole('button', { name: 'Revisado' })).toBeNull())
    await vi.waitFor(() => expect(document.activeElement).toBe(screen.getByRole('region', { name: 'Lote' })))
  })

  it('a marca que o servidor recusa fica na linha, sem aviso, e o lançamento segue não revisado', async () => {
    comRevisoes('PUT')
    mostrar()
    await screen.findByText('Padaria')
    fireEvent.click(linha('Padaria'))
    fireEvent.click(screen.getByRole('button', { name: 'Revisado' }))
    expect((await screen.findByRole('alert')).textContent).toContain('banco fora do ar')
    expect(screen.queryByRole('region', { name: 'Lote' })).toBeNull()
    soNaoRevisadas()
    expect(contagem()).toBe('2 transações')
  })

  it('a marca em lote que o servidor recusa diz isso no aviso, sem desfazer', async () => {
    comRevisoes('PUT')
    mostrar()
    await screen.findByText('Padaria')
    selecionarAs3()
    fireEvent.click(screen.getByRole('button', { name: 'Revisado' }))
    const aviso = await screen.findByRole('region', { name: 'Lote' })
    expect(aviso.textContent).toContain('Não foi possível marcar como revisadas: banco fora do ar')
    expect(screen.queryByRole('button', { name: 'Desfazer' })).toBeNull()
    soNaoRevisadas()
    expect(contagem()).toBe('2 transações')
  })

  it('o desfazer que o servidor recusa mantém a marca e oferece tentar de novo', async () => {
    const respostas = { recusar: false }
    const pedidos = comRevisoes()
    const base = vi.mocked(fetch).getMockImplementation()!
    vi.stubGlobal('fetch', vi.fn(async (url: string, opcoes?: RequestInit) => (opcoes?.method === 'DELETE' && respostas.recusar
      ? Response.json({ detail: 'banco fora do ar' }, { status: 500 }) : base(url, opcoes))))
    mostrar()
    await screen.findByText('Padaria')
    soNaoRevisadas()
    fireEvent.click(linha('Padaria'))
    fireEvent.click(screen.getByRole('button', { name: 'Revisado' }))
    await screen.findByRole('region', { name: 'Lote' })
    respostas.recusar = true
    fireEvent.click(screen.getByRole('button', { name: 'Desfazer' }))
    await vi.waitFor(() => expect(screen.getByRole('region', { name: 'Lote' }).textContent).toContain('Não foi possível desfazer: banco fora do ar'))
    expect(contagem()).toBe('1 transação')
    respostas.recusar = false
    fireEvent.click(screen.getByRole('button', { name: 'Desfazer' }))
    await vi.waitFor(() => expect(pedidos).toEqual(['PUT c', 'DELETE c']))
  })

  it('o "Revisado" tocado com uma releitura no ar fica: a resposta lida antes dele não o desfaz', async () => {
    comRevisoes()
    const base = vi.mocked(fetch).getMockImplementation()!
    const leituras: ((r: Response) => void)[] = []
    const { rerender } = render(<Transacoes pessoa={null} visivel aoAplicar={vi.fn()} gravacoes={0} coletas={0} />)
    await screen.findByText('Padaria')
    soNaoRevisadas()
    vi.stubGlobal('fetch', vi.fn((url: string, opcoes?: RequestInit) => (url.endsWith('transacoes')
      ? new Promise<Response>(r => { leituras.push(r) }) : base(url, opcoes))))
    rerender(<Transacoes pessoa={null} visivel aoAplicar={vi.fn()} gravacoes={0} coletas={1} />)
    fireEvent.click(linha('Padaria'))
    fireEvent.click(screen.getByRole('button', { name: 'Revisado' }))
    await screen.findByRole('region', { name: 'Lote' })

    await act(async () => leituras[0](Response.json({ transacoes: [a, b, c] })))   // lida antes da marca
    expect(screen.queryByText('Padaria')).toBeNull()
    // A coleta não se perde: a lista é pedida de novo, já com a marca e com o que chegou.
    const nova: Transacao = { ...a, id: 'd', description_normalized: 'Livraria' }
    await act(async () => leituras[1](Response.json({ transacoes: [a, b, { ...c, revisado: true }, nova] })))
    expect(screen.getByText('Livraria')).toBeTruthy()
    expect(screen.queryByText('Padaria')).toBeNull()
  })

  it('a categoria corrigida com uma releitura no ar fica: a resposta lida antes dela não a desfaz', async () => {
    const categorias = [{ subcategoria: 'Saúde', categoria: 'Essencial', tipo: 'saida' }]
    const lidas = (correcoes: Correcao[]) => Response.json({ ...edicoes(false), categorias, correcoes })
    const leituras: ((r: Response) => void)[] = []
    let segurarLeituras = false
    servidor({
      [LER]: () => Response.json({ transacoes: [a] }),
      [EDICOES]: () => (segurarLeituras ? new Promise<Response>(r => { leituras.push(r) }) : lidas([])),
      'PUT /api/financas/correcoes': () => Response.json({ transacao_id: 'a', subcategoria: 'Saúde' }),
    })
    const { rerender } = render(<Transacoes pessoa={null} visivel aoAplicar={vi.fn()} gravacoes={0} coletas={0} />)
    await screen.findByText('Mercado Central')
    fireEvent.click(linha('Mercado Central'))
    segurarLeituras = true
    rerender(<Transacoes pessoa={null} visivel aoAplicar={vi.fn()} gravacoes={0} coletas={1} />)
    fireEvent.change(screen.getByRole('combobox'), { target: { value: 'Saúde' } })
    fireEvent.click(screen.getByRole('button', { name: 'Salvar' }))
    await vi.waitFor(() => expect(leituras).toHaveLength(2))   // a da coleta e a de depois de gravar

    await act(async () => leituras[1](lidas([{ transacao_id: 'a', subcategoria: 'Saúde' }])))
    await act(async () => leituras[0](lidas([])))
    expect(screen.getByText('→ Saúde (falta aplicar)')).toBeTruthy()
  })

  it('a releitura do fim de uma coleta que falha deixa a lista e as edições na tela', async () => {
    comRevisoes()
    const { rerender } = render(<Transacoes pessoa={null} visivel aoAplicar={vi.fn()} gravacoes={0} coletas={0} />)
    await screen.findByText('Padaria')
    const semRede = vi.fn(() => Promise.reject(new TypeError('Failed to fetch')))
    vi.stubGlobal('fetch', semRede)
    rerender(<Transacoes pessoa={null} visivel aoAplicar={vi.fn()} gravacoes={0} coletas={1} />)
    await vi.waitFor(() => expect(semRede).toHaveBeenCalledTimes(2))
    await act(async () => undefined)
    expect(screen.getByText('Padaria')).toBeTruthy()
    expect(screen.queryByRole('alert')).toBeNull()

    // Depois de uma gravação de outra parte, a falha das edições aparece: a pendência pode ter mudado.
    rerender(<Transacoes pessoa={null} visivel aoAplicar={vi.fn()} gravacoes={1} coletas={1} />)
    expect((await screen.findByRole('alert')).textContent).toContain('Não foi possível ler as edições')
    expect(screen.getByText('Padaria')).toBeTruthy()
  })

  it('as contas sem dono não oferecem o filtro "Só não revisadas"', async () => {
    servidor({
      'GET /api/financas/transacoes?pessoa=sem-dono': () => Response.json({ transacoes: [a] }),
    })
    mostrar('sem-dono')
    await screen.findByText('Mercado Central')
    fireEvent.click(screen.getByRole('button', { name: /^Filtros/ }))
    expect(screen.getByRole('searchbox', { name: 'Buscar' })).toBeTruthy()
    expect(screen.queryByRole('checkbox', { name: 'Só não revisadas' })).toBeNull()
  })

  it('com os dados de outra pessoa o filtro vale e não há controle de revisar', async () => {
    servidor({
      'GET /api/financas/transacoes?pessoa=p2': () => Response.json({ transacoes: [a, b] }),
      'GET /api/financas/edicoes?pessoa=p2': () => Response.json(edicoes(false)),
    })
    mostrar('p2')
    await screen.findByText('Mercado Central')
    soNaoRevisadas()
    expect(contagem()).toBe('1 transação')
    expect(screen.queryByRole('button', { name: 'Revisado' })).toBeNull()
  })
})

describe('Transacoes: sem rede (df-4x4ht.16)', () => {
  const linha = (nome = 'Mercado Central') => within(screen.getByText(nome).closest('li')!)

  it('a lista só se lê, com o aviso e sem o Aplicar; a rede que volta relê as duas leituras e liga tudo de novo', async () => {
    const pedidos = servidor({
      [LER]: () => Response.json({ transacoes: [transacao] }),
      [EDICOES]: () => Response.json(edicoes(true)),
    })
    mostrar()
    await screen.findByRole('button', { name: 'Aplicar' })
    expect(linha().getAllByRole('button')).toHaveLength(1)

    await act(() => redeDoNinho(false))
    expect(screen.getByRole('region', { name: 'Cópia do aparelho' }).textContent).toContain('Mudar, enviar e aplicar pedem rede')
    expect(linha().queryByRole('button')).toBeNull()   // a linha não abre
    expect(screen.getByText('Há edições não aplicadas. Aplicar pede rede.')).toBeTruthy()
    expect(screen.queryByRole('button', { name: 'Aplicar' })).toBeNull()
    expect(pedidos).toHaveBeenCalledTimes(2)

    await act(() => redeDoNinho(true))
    expect(await screen.findByRole('button', { name: 'Aplicar' })).toBeTruthy()
    expect(screen.queryByRole('region', { name: 'Cópia do aparelho' })).toBeNull()
    expect(screen.getByText('Há edições não aplicadas')).toBeTruthy()
    expect(linha().getAllByRole('button')).toHaveLength(1)
    expect(pedidos.mock.calls.map(([url]) => url)).toEqual([LER, EDICOES, LER, EDICOES].map(rota => rota.replace('GET ', '')))
  })

  // O pedido que fica sem resposta é o que acende o "Sem rede": a linha em que a pessoa mexia não pode sumir com ele.
  it('a gravação que cai junto com a rede diz o erro na linha aberta, que fica com o que a pessoa escolheu; as outras não abrem', async () => {
    const outra = { ...transacao, id: 'b', description_normalized: 'Padaria' }
    servidor({
      [LER]: () => Response.json({ transacoes: [transacao, outra] }),
      [EDICOES]: () => Response.json({ ...edicoes(false), categorias: [{ subcategoria: 'Saúde', categoria: 'Essencial', tipo: 'saida' }] }),
      'PUT /api/financas/correcoes': () => Promise.reject(new TypeError('Failed to fetch')),
    })
    mostrar()
    await screen.findByText('Padaria')
    fireEvent.click(linha().getAllByRole('button')[0])
    fireEvent.change(linha().getByRole('combobox'), { target: { value: 'Saúde' } })
    fireEvent.click(linha().getByRole('button', { name: 'Salvar' }))

    expect((await linha().findByRole('alert')).textContent).toContain('Failed to fetch')
    expect(screen.getByRole('region', { name: 'Cópia do aparelho' })).toBeTruthy()
    expect((linha().getByRole('combobox') as HTMLSelectElement).value).toBe('Saúde')
    expect((linha().getByRole('button', { name: 'Salvar' }) as HTMLButtonElement).disabled).toBe(false)
    expect(linha('Padaria').queryByRole('button')).toBeNull()

    // O "Tentar de novo" do aviso relê sem levar a linha aberta: as leituras respondem, e a escolha segue lá.
    fireEvent.click(screen.getByRole('button', { name: 'Tentar de novo' }))
    await vi.waitFor(() => expect(screen.queryByRole('region', { name: 'Cópia do aparelho' })).toBeNull())
    expect((linha().getByRole('combobox') as HTMLSelectElement).value).toBe('Saúde')
    expect(linha('Padaria').getAllByRole('button')).toHaveLength(1)
  })

  it('o "Desfazer" do aviso de um lote fica desligado enquanto a rede não volta', async () => {
    servidor({
      [LER]: () => Response.json({ transacoes: [{ ...transacao, revisado: false }] }),
      [EDICOES]: () => Response.json(edicoes(false)),
      'PUT /api/financas/revisoes': () => new Response(null, { status: 204 }),
    })
    mostrar()
    await screen.findByText('Mercado Central')
    fireEvent.click(linha().getAllByRole('button')[0])
    fireEvent.click(linha().getByRole('button', { name: 'Revisado' }))
    const desfazer = await screen.findByRole('button', { name: 'Desfazer' }) as HTMLButtonElement
    expect(desfazer.disabled).toBe(false)

    await act(() => redeDoNinho(false))
    expect(desfazer.disabled).toBe(true)
  })
})
