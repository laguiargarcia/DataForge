import { describe, expect, it, vi } from 'vitest'
import { ErroPedido } from '../pedido'
import { type Execucao, type PedidoDeColeta } from './api'
import { ESPERA } from './aplicar'
import { Checagem, type EstadoDaColeta } from './coleta'

const exec = (fim: string | null): Execucao => ({ run_id: 'r1', state: fim ? 'success' : 'running', finished_at: fim })
const FIM = '2026-12-20T10:00:00'

function montar(pedido: PedidoDeColeta | Error, andamentos: (Execucao | Error)[] = []) {
  const vistos: EstadoDaColeta[] = []
  const motor = {
    pedirColeta: vi.fn(async () => { if (pedido instanceof Error) throw pedido; return pedido }),
    andamento: vi.fn(async (_runId: string, _esperar: number) => {
      const r = andamentos.shift()
      if (r === undefined) throw new Error('andamento não esperado')
      if (r instanceof Error) throw r
      return r
    }),
  }
  return { checagem: new Checagem(motor, e => vistos.push(e), async () => {}), motor, vistos }
}

describe('Checagem.checar', () => {
  it('com uma rodada pedida agora, mostra atualizando, segue até o fim e diz que há o que reler', async () => {
    const { checagem, motor, vistos } = montar({ run_id: 'r1', motivo: null }, [exec(null), exec(FIM)])
    expect(await checagem.checar()).toBe(true)
    expect(vistos).toEqual(['atualizando', 'nada'])
    expect(motor.andamento.mock.calls).toEqual([['r1', ESPERA], ['r1', ESPERA]])
  })

  it('a rodada que falha também acaba: a tela relê, e o aviso do pipeline diz a falha', async () => {
    const { checagem } = montar({ run_id: 'r1', motivo: null }, [{ ...exec(FIM), state: 'failed' }])
    expect(await checagem.checar()).toBe(true)
  })

  it('um erro ao seguir tenta de novo a mesma rodada', async () => {
    const { checagem, vistos } = montar({ run_id: 'r1', motivo: null }, [new Error('rede'), exec(FIM)])
    expect(await checagem.checar()).toBe(true)
    expect(vistos).toEqual(['atualizando', 'nada'])
  })

  it('dentro do piso, sem rodada a seguir, não mostra nada nem relê', async () => {
    const { checagem, motor, vistos } = montar({ run_id: null, motivo: 'recente' })
    expect(await checagem.checar()).toBe(false)
    expect(vistos).toEqual(['nada'])
    expect(motor.andamento).not.toHaveBeenCalled()
  })

  it('dentro do piso, a rodada de antes que já acabou não mostra atualizando nem relê', async () => {
    const { checagem, motor, vistos } = montar({ run_id: 'r1', motivo: 'recente' }, [exec(FIM)])
    expect(await checagem.checar()).toBe(false)
    expect(vistos).toEqual(['nada'])
    expect(motor.andamento.mock.calls).toEqual([['r1', 0]])
  })

  it('dentro do piso, a rodada de antes que ainda anda é seguida até o fim', async () => {
    const { checagem, vistos } = montar({ run_id: 'r1', motivo: 'recente' }, [exec(null), exec(FIM)])
    expect(await checagem.checar()).toBe(true)
    expect(vistos).toEqual(['atualizando', 'nada'])
  })

  it('ocupado com outra coisa, diz que entra na próxima coleta', async () => {
    const { checagem, vistos } = montar({ run_id: null, motivo: 'ocupado' })
    expect(await checagem.checar()).toBe(false)
    expect(vistos).toEqual(['depois'])
  })

  it('ocupado com uma coleta, segue a que segura o pipeline', async () => {
    const { checagem, vistos } = montar({ run_id: 'r1', motivo: 'ocupado' }, [exec(FIM)])
    expect(await checagem.checar()).toBe(true)
    expect(vistos).toEqual(['atualizando', 'nada'])
  })

  it('o pedido que falha não mostra nada nem relê', async () => {
    const { checagem, vistos } = montar(new ErroPedido('sem motor', 503))
    expect(await checagem.checar()).toBe(false)
    expect(vistos).toEqual(['nada'])
  })

  it('com uma checagem em curso, a segunda não pede outra', async () => {
    let soltar!: (p: PedidoDeColeta) => void
    const vistos: EstadoDaColeta[] = []
    const motor = { pedirColeta: vi.fn(() => new Promise<PedidoDeColeta>(r => { soltar = r })), andamento: vi.fn(async () => exec(FIM)) }
    const checagem = new Checagem(motor, e => vistos.push(e))
    const primeira = checagem.checar()
    expect(await checagem.checar()).toBe(false)
    soltar({ run_id: 'r1', motivo: null })
    expect(await primeira).toBe(true)
    expect(motor.pedirColeta).toHaveBeenCalledTimes(1)
  })

  it('parada no meio (a tela saiu), não diz que há o que reler', async () => {
    let soltar!: (e: Execucao) => void
    const motor = { pedirColeta: async () => ({ run_id: 'r1', motivo: null }) as PedidoDeColeta, andamento: () => new Promise<Execucao>(r => { soltar = r }) }
    const checagem = new Checagem(motor, () => undefined)
    const fim = checagem.checar()
    await vi.waitFor(() => expect(soltar).toBeDefined())
    checagem.parar()
    soltar(exec(FIM))
    expect(await fim).toBe(false)
  })
})
