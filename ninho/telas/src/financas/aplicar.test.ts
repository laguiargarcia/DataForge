import { afterEach, describe, expect, it, vi } from 'vitest'
import { ErroPedido } from '../pedido'
import { type Execucao } from './api'
import { Aplicador, ESPERA, guardaLocal, PAUSA, textoFim, textoSemContato, textoAndamento, type Guarda, type Motor } from './aplicar'

const FIM = '2026-11-24T10:00:00'
const exec = (state: string, fim: string | null = null, extra: Partial<Execucao> = {}): Execucao =>
  ({ run_id: 'r1', state, finished_at: fim, ...extra })

function guardaFalsa(inicial: string | null = null): Guarda & { id: string | null } {
  const g = {
    id: inicial,
    ler: () => g.id,
    guardar: (id: string) => { g.id = id },
    esquecer: () => { g.id = null },
  }
  return g
}

/** Um pedido que só responde quando o teste manda: o primeiro aplicar fica vivo enquanto o teste age. */
function adiado<T>() {
  let responder!: (v: T) => void
  const promessa = new Promise<T>(r => { responder = r })
  return { promessa, responder }
}

function montar(motor: Motor, guarda = guardaFalsa()) {
  const vistos: string[] = []
  const semContato: unknown[] = []
  const dormir = vi.fn(async (_ms: number) => {})
  const aplicador = new Aplicador(motor, guarda, {
    aoMudar: e => vistos.push(e.state),
    aoPerderContato: erro => semContato.push(erro),
  }, dormir)
  return { aplicador, guarda, vistos, semContato, dormir }
}

describe('Aplicador.seguirPedida', () => {
  it('segue a execução que a tela já tem, sem pedir outra, guarda o id e o esquece no fim', async () => {
    const motor = { pedirAplicar: vi.fn(async () => exec('pending')), andamento: vi.fn(async () => exec('success', FIM)) }
    const { aplicador, guarda, vistos } = montar(motor)
    const guardou = vi.spyOn(guarda, 'guardar')
    expect(await aplicador.seguirPedida('r9')).toEqual({ tipo: 'acabou', execucao: exec('success', FIM) })
    expect(motor.pedirAplicar).not.toHaveBeenCalled()
    expect(motor.andamento).toHaveBeenCalledWith('r9', ESPERA)
    expect(guardou).toHaveBeenCalledWith('r9')
    expect(vistos).toEqual(['success'])
    expect(guarda.id).toBeNull()
  })

  it('não segue uma segunda enquanto a primeira vive', async () => {
    const espera = adiado<Execucao>()
    const motor = { pedirAplicar: vi.fn(async () => exec('pending')), andamento: vi.fn(() => espera.promessa) }
    const { aplicador } = montar(motor)
    const primeira = aplicador.seguirPedida('r1')
    expect(aplicador.seguirPedida('r2')).toBeNull()
    espera.responder(exec('success', FIM))
    await primeira
    expect(motor.andamento).toHaveBeenCalledTimes(1)
  })
})

describe('Aplicador.iniciar', () => {
  it('pede, guarda o id, segue com espera até a hora do fim, avisa cada estado e esquece o id', async () => {
    const estados = [exec('running'), exec('success', FIM)]
    const motor = { pedirAplicar: vi.fn(async () => exec('pending')), andamento: vi.fn(async () => estados.shift()!) }
    const guarda = guardaFalsa()
    const guardou = vi.spyOn(guarda, 'guardar')
    const { aplicador, vistos } = montar(motor, guarda)
    const fim = await aplicador.iniciar()
    expect(fim).toEqual({ tipo: 'acabou', execucao: exec('success', FIM) })
    expect(vistos).toEqual(['pending', 'running', 'success'])
    expect(guardou).toHaveBeenCalledWith('r1')
    expect(motor.andamento).toHaveBeenCalledTimes(2)
    expect(motor.andamento).toHaveBeenCalledWith('r1', ESPERA)
    expect(guarda.id).toBeNull()
  })

  it('para numa falha, que também tem hora do fim', async () => {
    const motor = {
      pedirAplicar: async () => exec('pending'),
      andamento: async () => exec('failed', FIM, { failed_task: 'classify', reason: 'x' }),
    }
    const fim = await montar(motor).aplicador.iniciar()
    expect(fim?.tipo === 'acabou' && fim.execucao.state).toBe('failed')
  })

  it('não segue uma execução que já acabou na resposta do pedido, nem guarda o id', async () => {
    const andamento = vi.fn()
    const { aplicador, guarda } = montar({ pedirAplicar: async () => exec('success', FIM), andamento })
    await aplicador.iniciar()
    expect(andamento).not.toHaveBeenCalled()
    expect(guarda.id).toBeNull()
  })

  it('um erro do próprio pedido diz que não começou, e libera um novo pedido', async () => {
    const motor = { pedirAplicar: vi.fn(async () => { throw new Error('502') }), andamento: vi.fn() }
    const { aplicador, guarda } = montar(motor)
    const fim = await aplicador.iniciar()
    expect(fim?.tipo).toBe('naoComecou')
    expect(textoFim(fim!)).toBe('O aplicar não começou: 502')
    expect(guarda.id).toBeNull()
    await aplicador.iniciar()
    expect(motor.pedirAplicar).toHaveBeenCalledTimes(2)
  })

  // A resposta do pedido se perdeu (rede caiu) e a execução começou: ao tentar de novo, o servidor
  // devolve a que já roda e a tela segue essa.
  it('resposta perdida, tentar de novo: segue a execução que o servidor diz que já roda', async () => {
    const motor = {
      pedirAplicar: vi.fn().mockRejectedValueOnce(new TypeError('Load failed')).mockResolvedValue(exec('running')),
      andamento: vi.fn(async (_id: string, _esperar: number) => exec('success', FIM)),
    }
    const { aplicador, guarda, vistos } = montar(motor)
    const guardou = vi.spyOn(guarda, 'guardar')
    expect((await aplicador.iniciar())?.tipo).toBe('naoComecou')
    expect(guarda.id).toBeNull()
    expect(await aplicador.iniciar()).toEqual({ tipo: 'acabou', execucao: exec('success', FIM) })
    expect(guardou).toHaveBeenCalledWith('r1')
    expect(motor.andamento.mock.calls).toEqual([['r1', ESPERA]])
    expect(vistos).toEqual(['running', 'success'])
  })

  it('o pedido que o servidor não fez (502) diz o que o servidor disse e deixa tentar de novo', async () => {
    const semMotor = new ErroPedido('o DataForge não respondeu; o motivo está no log do servidor', 502)
    const motor = { pedirAplicar: vi.fn().mockRejectedValueOnce(semMotor).mockResolvedValue(exec('success', FIM)), andamento: vi.fn() }
    const { aplicador, guarda } = montar(motor)
    const fim = await aplicador.iniciar()
    expect(textoFim(fim!)).toBe('O aplicar não começou: o DataForge não respondeu; o motivo está no log do servidor')
    expect(guarda.id).toBeNull()
    expect((await aplicador.iniciar())?.tipo).toBe('acabou')
  })

  // Caso 1: toque duplo em "Aplicar" ou em "Tentar de novo".
  it('um segundo toque antes de o pedido responder não pede outra execução', async () => {
    const pedido = adiado<Execucao>()
    const motor = { pedirAplicar: vi.fn(() => pedido.promessa), andamento: vi.fn(async () => exec('success', FIM)) }
    // Com um id guardado, o retomar só pode voltar null pela trava.
    const { aplicador } = montar(motor, guardaFalsa('r0'))
    const primeiro = aplicador.iniciar()
    expect(aplicador.iniciar()).toBeNull()
    expect(aplicador.retomar()).toBeNull()
    pedido.responder(exec('pending'))
    await primeiro
    expect(motor.pedirAplicar).toHaveBeenCalledTimes(1)
  })

  it('enquanto segue a execução, outro toque também não pede outra', async () => {
    const consulta = adiado<Execucao>()
    const motor = { pedirAplicar: vi.fn(async () => exec('pending')), andamento: vi.fn(() => consulta.promessa) }
    const { aplicador } = montar(motor)
    const primeiro = aplicador.iniciar()
    await vi.waitFor(() => expect(motor.andamento).toHaveBeenCalled())
    expect(aplicador.iniciar()).toBeNull()
    consulta.responder(exec('success', FIM))
    await primeiro
    expect(motor.pedirAplicar).toHaveBeenCalledTimes(1)
  })

  it('um 401 ao acompanhar para de acompanhar, sem insistir, e mantém o id para depois', async () => {
    const motor = { pedirAplicar: vi.fn(async () => exec('pending')),
      andamento: vi.fn(async (_id: string, _esperar: number): Promise<Execucao> => { throw new ErroPedido('sem sessão', 401) }) }
    const { aplicador, guarda, semContato, dormir } = montar(motor)
    expect(await aplicador.iniciar()).toEqual({ tipo: 'parada' })
    expect(motor.andamento).toHaveBeenCalledTimes(1)
    expect(semContato).toEqual([])
    expect(dormir).not.toHaveBeenCalled()
    expect(guarda.id).toBe('r1')
    expect(textoFim({ tipo: 'parada' })).toBeNull()
    // Quem entrar depois retoma a mesma execução, sem pedir outra.
    motor.andamento.mockImplementation(async () => exec('success', FIM))
    expect((await aplicador.retomar())?.tipo).toBe('acabou')
    expect(motor.pedirAplicar).toHaveBeenCalledTimes(1)
  })

  it('parar encerra quem está acompanhando no passo seguinte, sem novo pedido, e libera retomar', async () => {
    const primeiro = adiado<Execucao>()
    const motor = { pedirAplicar: vi.fn(async () => exec('pending')),
      andamento: vi.fn((_id: string, _esperar: number) => primeiro.promessa) }
    const { aplicador, guarda, vistos } = montar(motor)
    const seguindo = aplicador.iniciar()!
    await vi.waitFor(() => expect(motor.andamento).toHaveBeenCalledTimes(1))
    aplicador.parar()
    // Já livre para a tela seguinte, mesmo com o pedido antigo ainda em voo.
    const segundo = adiado<Execucao>()
    motor.andamento.mockImplementation(() => segundo.promessa)
    const retomado = aplicador.retomar()
    expect(retomado).not.toBeNull()
    primeiro.responder(exec('running'))
    expect(await seguindo).toEqual({ tipo: 'parada' })
    expect(vistos).toEqual(['pending'])          // o estado que chegou depois de parar não é avisado
    expect(aplicador.iniciar()).toBeNull()       // o fim do antigo não destrava o que segue agora
    segundo.responder(exec('success', FIM))
    expect((await retomado)?.tipo).toBe('acabou')
    expect(motor.andamento).toHaveBeenCalledTimes(2)
    expect(guarda.id).toBeNull()
  })

  it('parar com o pedido do aplicar a caminho não segue a execução, e guarda o id para a tela seguinte', async () => {
    const pedido = adiado<Execucao>()
    const motor = { pedirAplicar: vi.fn(() => pedido.promessa), andamento: vi.fn(async () => exec('running')) }
    const { aplicador, guarda, vistos } = montar(motor)
    const seguindo = aplicador.iniciar()!
    aplicador.parar()
    pedido.responder(exec('pending'))
    expect(await seguindo).toEqual({ tipo: 'parada' })
    expect(motor.andamento).not.toHaveBeenCalled()
    expect(vistos).toEqual([])
    expect(guarda.id).toBe('r1')
  })

  it('parar durante a pausa de um erro não volta a pedir', async () => {
    const pausa = adiado<void>()
    const motor = { pedirAplicar: vi.fn(async () => exec('pending')),
      andamento: vi.fn(async (_id: string, _esperar: number): Promise<Execucao> => { throw new TypeError('Load failed') }) }
    const guarda = guardaFalsa()
    const aplicador = new Aplicador(motor, guarda, { aoMudar: () => {}, aoPerderContato: () => {} }, () => pausa.promessa)
    const seguindo = aplicador.iniciar()!
    await vi.waitFor(() => expect(motor.andamento).toHaveBeenCalledTimes(1))
    aplicador.parar()
    pausa.responder()
    expect(await seguindo).toEqual({ tipo: 'parada' })
    expect(motor.andamento).toHaveBeenCalledTimes(1)
    expect(guarda.id).toBe('r1')
  })

  // Caso 2: um erro ao acompanhar (rede caiu, 502, aba suspensa pelo Safari).
  it('um erro ao acompanhar avisa que o aplicar segue e volta a acompanhar o mesmo id, sem novo pedido', async () => {
    const respostas: (() => Execucao)[] = [
      () => { throw new TypeError('Load failed') },
      () => { throw new ErroPedido('o DataForge não respondeu', 502) },
      () => exec('success', FIM),
    ]
    const motor = { pedirAplicar: vi.fn(async () => exec('pending')), andamento: vi.fn(async (_id: string, _esperar: number) => respostas.shift()!()) }
    const { aplicador, guarda, semContato, dormir } = montar(motor)
    const fim = await aplicador.iniciar()
    expect(fim?.tipo).toBe('acabou')
    expect(motor.pedirAplicar).toHaveBeenCalledTimes(1)
    expect(motor.andamento.mock.calls.map(c => c[0])).toEqual(['r1', 'r1', 'r1'])
    expect(semContato.map(e => textoSemContato(e))).toEqual([
      'O aplicar segue, mas o servidor não respondeu (Load failed). Tentando acompanhar de novo…',
      'O aplicar segue, mas o servidor não respondeu (o DataForge não respondeu). Tentando acompanhar de novo…',
    ])
    expect(dormir).toHaveBeenCalledWith(PAUSA)
    expect(guarda.id).toBeNull()
  })

  it('enquanto não há contato, guarda o id e um toque não pede outra execução', async () => {
    const pausa = adiado<void>()
    const motor = {
      pedirAplicar: vi.fn(async () => exec('pending')),
      andamento: vi.fn().mockRejectedValueOnce(new TypeError('offline')).mockResolvedValue(exec('success', FIM)),
    }
    const guarda = guardaFalsa()
    const semContato: unknown[] = []
    const aplicador = new Aplicador(motor, guarda, { aoMudar: () => {}, aoPerderContato: e => semContato.push(e) },
      () => pausa.promessa)
    const primeiro = aplicador.iniciar()
    await vi.waitFor(() => expect(semContato).toHaveLength(1))
    expect(guarda.id).toBe('r1')
    expect(aplicador.iniciar()).toBeNull()
    pausa.responder()
    await primeiro
    expect(motor.pedirAplicar).toHaveBeenCalledTimes(1)
  })
})

// Caso 3: recarregar a página (ou o Safari reabrir a aba) durante um aplicar.
describe('Aplicador.retomar', () => {
  it('com um id guardado, acompanha esse id e não pede outra execução', async () => {
    const estados = [exec('running'), exec('success', FIM)]
    const motor = { pedirAplicar: vi.fn(), andamento: vi.fn(async () => estados.shift()!) }
    const { aplicador, guarda, vistos } = montar(motor, guardaFalsa('r1'))
    const fim = aplicador.retomar()
    expect(aplicador.iniciar()).toBeNull()
    expect(aplicador.retomar()).toBeNull()   // o efeito que roda duas vezes (StrictMode) não segue duas
    expect(await fim).toEqual({ tipo: 'acabou', execucao: exec('success', FIM) })
    expect(motor.pedirAplicar).not.toHaveBeenCalled()
    expect(motor.andamento.mock.calls).toEqual([['r1', 0], ['r1', ESPERA]])
    expect(vistos).toEqual(['running', 'success'])
    expect(guarda.id).toBeNull()
  })

  it('sem id guardado, não faz nada', () => {
    const motor = { pedirAplicar: vi.fn(), andamento: vi.fn() }
    expect(montar(motor).aplicador.retomar()).toBeNull()
    expect(motor.andamento).not.toHaveBeenCalled()
  })

  it.each([404, 422])('um id que o servidor não conhece (%i) é esquecido e a tela volta ao normal', async status => {
    const motor = { pedirAplicar: vi.fn(), andamento: vi.fn(async () => { throw new ErroPedido('x', status) }) }
    const { aplicador, guarda, semContato } = montar(motor, guardaFalsa('r1'))
    const fim = await aplicador.retomar()
    expect(fim).toEqual({ tipo: 'esquecida' })
    expect(textoFim(fim!)).toBeNull()
    expect(guarda.id).toBeNull()
    expect(semContato).toEqual([])
    expect(motor.pedirAplicar).not.toHaveBeenCalled()
  })
})

describe('guardaLocal', () => {
  afterEach(() => vi.unstubAllGlobals())

  it('guarda, lê e esquece o id no armazenamento do aparelho', () => {
    const itens = new Map<string, string>()
    vi.stubGlobal('localStorage', {
      getItem: (k: string) => itens.get(k) ?? null,
      setItem: (k: string, v: string) => { itens.set(k, v) },
      removeItem: (k: string) => { itens.delete(k) },
    })
    const g = guardaLocal('chave')
    expect(g.ler()).toBeNull()
    g.guardar('r1')
    expect([g.ler(), itens.get('chave')]).toEqual(['r1', 'r1'])
    g.esquecer()
    expect(g.ler()).toBeNull()
  })

  it('sem armazenamento (aba privada, bloqueado), não quebra: só não lembra', () => {
    vi.stubGlobal('localStorage', {
      getItem: () => { throw new Error('SecurityError') },
      setItem: () => { throw new Error('QuotaExceeded') },
      removeItem: () => { throw new Error('SecurityError') },
    })
    const g = guardaLocal('chave')
    expect(() => { g.guardar('r1'); g.esquecer() }).not.toThrow()
    expect(g.ler()).toBeNull()
  })
})

describe('textos', () => {
  it('textoAndamento diz a tarefa e o motivo da falha', () => {
    expect(textoAndamento(exec('failed', 'x', { failed_task: 'classify', reason: 'saldo' })))
      .toBe('O aplicar falhou na tarefa classify: saldo')
    expect(textoAndamento(exec('failed', 'x'))).toBe('O aplicar falhou.')
  })

  it('textoAndamento diz se está na fila ou rodando', () => {
    for (const estado of ['pending', 'waiting']) {
      expect(textoAndamento(exec(estado))).toBe('Aplicando: esperando a atualização em curso terminar…')
    }
    expect(textoAndamento(exec('running'))).toMatch(/recalculando/)
    expect(textoAndamento(exec('success', 'x'))).toBe('Aplicado.')
  })

  it('textoFim só tem texto para falha ou para o pedido que não começou', () => {
    expect(textoFim({ tipo: 'acabou', execucao: exec('success', FIM) })).toBeNull()
    expect(textoFim({ tipo: 'acabou', execucao: exec('failed', FIM) })).toBe('O aplicar falhou.')
    expect(textoFim({ tipo: 'naoComecou', erro: 'sem rede' })).toBe('O aplicar não começou: sem rede')
  })
})
