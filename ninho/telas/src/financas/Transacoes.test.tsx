// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import type { Edicoes, Execucao, Transacao } from './api'
import { Transacoes } from './Transacoes'

// A parte Transações renderizada contra um servidor falso: os três avisos do aplicar (andamento, falha,
// edições pendentes), que nunca aparecem juntos, a execução que falha e a retomada do id guardado.

const transacao: Transacao = {
  id: 'a', date: '2026-06-30', anomes_key: 202606, description_normalized: 'Mercado Central',
  amount_signed: -10, account_type: 'Conta', categoria: 'Essencial', subcategoria: 'Mercado', corrigida: false,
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

const LER = 'GET api/financas/transacoes?mes=2026-06'
const EDICOES = 'GET api/financas/edicoes'
const APLICAR = 'POST api/financas/aplicar'
const ANDAMENTO = 'GET api/financas/aplicar/r1?esperar=20'
const exec = (state: string, extra: Partial<Execucao> = {}): Execucao => ({ run_id: 'r1', state, finished_at: null, ...extra })

function mostrar(pessoa: string | null = null) {
  const aoAplicar = vi.fn()
  render(<Transacoes mes="2026-06" pessoa={pessoa} visivel aoAplicar={aoAplicar} gravacoes={0} />)
  return aoAplicar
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
      [LER]: () => Response.json({ mes: '2026-06', transacoes: [transacao] }),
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
      [LER]: () => Response.json({ mes: '2026-06', transacoes: [transacao] }),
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
      [LER]: () => Response.json({ mes: '2026-06', transacoes: [transacao] }),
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
      [LER]: () => Response.json({ mes: '2026-06', transacoes: [transacao] }),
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
      'GET api/financas/transacoes?mes=2026-06&pessoa=p2': () => Response.json({ mes: '2026-06', transacoes: [transacao] }),
      'GET api/financas/edicoes?pessoa=p2': () => Response.json(edicoes(true)),
    })
    mostrar('p2')
    expect(await screen.findByText('Há edições não aplicadas')).toBeTruthy()
    expect(screen.queryByRole('button', { name: 'Aplicar' })).toBeNull()
    expect(andamento()).toBeNull()
    expect(screen.queryByRole('button', { name: /Mercado Central/ })).toBeNull()
  })
})
