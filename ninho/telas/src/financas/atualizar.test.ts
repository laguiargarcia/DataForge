import { describe, expect, it, vi } from 'vitest'
import { type Execucao, type PedidoDeColeta } from './api'
import { Espera, PAUSA, PRAZO } from './atualizar'

const ANTES = '2026-12-20T10:00:00'
const DEPOIS = '2026-12-20T10:05:00'
const fim = (state = 'success'): Execucao => ({ run_id: 'r', state, finished_at: '2026-12-20T10:06:00' })
const pedida: PedidoDeColeta = { run_id: 'r', motivo: null }
const ocupado: PedidoDeColeta = { run_id: null, motivo: 'ocupado' }

/** Uma espera com relógio falso: cada pausa anda o relógio. `pedidos` e `atualizados` são o que o servidor responde, em ordem
 * (o último se repete); o primeiro de `atualizados` é o que ele diz no toque. */
function montar(pedidos: (PedidoDeColeta | Error)[], atualizados: (string | null)[] = [ANTES], andamentos: Execucao[] = [fim()]) {
  let agora = 0
  const proximo = <T,>(fila: T[]) => (fila.length > 1 ? fila.shift()! : fila[0])
  const motor = {
    pedirColeta: vi.fn(async () => { const p = proximo(pedidos); if (p instanceof Error) throw p; return p }),
    andamento: vi.fn(async (_runId: string, _esperar: number) => proximo(andamentos)),
    atualizadoEm: vi.fn(async () => proximo(atualizados)),
  }
  const pausas: number[] = []
  const espera = new Espera(motor, async ms => { pausas.push(ms); agora += ms }, () => agora)
  return { espera, motor, pausas }
}

describe('Espera.esperar', () => {
  it('pede a coleta depois de uma pausa, e acaba quando o banco diz uma atualização que não é a de antes', async () => {
    const { espera, motor, pausas } = montar([pedida], [ANTES, ANTES, ANTES, DEPOIS])
    expect(await espera.esperar()).toBe('chegou')
    expect(motor.pedirColeta).toHaveBeenCalledTimes(3)
    expect(pausas).toEqual([PAUSA, PAUSA, PAUSA])
  })

  it('sem dado novo até o prazo, diz que nada chegou', async () => {
    const { espera, motor } = montar([pedida])
    expect(await espera.esperar()).toBe('nada')
    expect(motor.pedirColeta).toHaveBeenCalledTimes(PRAZO / PAUSA)
  })

  it('o de antes é o que o servidor diz no toque: o dado que uma coleta trouxe com a tela aberta não conta como novo', async () => {
    const { espera, motor } = montar([pedida], [DEPOIS])   // a tela, aberta desde ontem, ainda mostra ANTES
    expect(await espera.esperar()).toBe('nada')
    expect(motor.atualizadoEm).toHaveBeenCalledTimes(1 + PRAZO / PAUSA)
  })

  it('um banco que nunca trouxe dado chega quando traz o primeiro', async () => {
    const { espera } = montar([pedida], [null, DEPOIS])
    expect(await espera.esperar()).toBe('chegou')
  })

  it('com o pipeline ocupado por outra coisa, tenta de novo; ocupado até o fim, o dado entra na próxima coleta', async () => {
    const depois = montar([ocupado])
    expect(await depois.espera.esperar()).toBe('depois')
    expect(depois.motor.andamento).not.toHaveBeenCalled()
    const chegou = montar([ocupado, pedida], [ANTES, DEPOIS])
    expect(await chegou.espera.esperar()).toBe('chegou')
  })

  it('a rodada que falha acaba a espera, sem ler a lista de novo', async () => {
    const { espera, motor } = montar([pedida], [ANTES, DEPOIS], [fim('failed')])
    expect(await espera.esperar()).toBe('falhou')
    expect(motor.atualizadoEm).toHaveBeenCalledTimes(1)
  })

  it('o pedido que o servidor recusa sai como erro, e a espera seguinte vale', async () => {
    const { espera } = montar([new Error('sem motor'), pedida], [ANTES, ANTES, DEPOIS])
    await expect(espera.esperar()).rejects.toThrow('sem motor')
    expect(await espera.esperar()).toBe('chegou')
  })

  it('com uma espera em curso não começa outra, e parar acaba a que anda sem mais pedidos', async () => {
    let soltar: () => void = () => undefined
    const motor = { pedirColeta: vi.fn(async () => pedida), andamento: vi.fn(async () => fim()), atualizadoEm: vi.fn(async () => ANTES) }
    const dormir = vi.fn(() => new Promise<void>(r => { soltar = r }))
    const espera = new Espera(motor, dormir, () => 0)
    const primeira = espera.esperar()
    expect(await espera.esperar()).toBe('parada')
    await vi.waitFor(() => expect(dormir).toHaveBeenCalled())
    espera.parar()
    soltar()
    expect(await primeira).toBe('parada')
    expect(motor.pedirColeta).not.toHaveBeenCalled()
  })
})
