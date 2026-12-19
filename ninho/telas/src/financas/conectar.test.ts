import { afterEach, describe, expect, it, vi } from 'vitest'
import { PAUSA } from './aplicar'
import { abrirConnect, enderecoDeRetorno, registrar, TENTATIVAS } from './conectar'

type Opcoes = {
  connectToken: string; connectorIds: number[]
  onSuccess: (d: { item: { id: string; outro: string } }) => void
  onError: (e: { message: string; code?: string }) => void
  onClose: () => void
}
const sdk = vi.hoisted(() => ({ abertos: [] as { opcoes: unknown; iniciou: boolean }[] }))
vi.mock('pluggy-connect-sdk', () => ({
  PluggyConnect: class {
    private readonly aberto: { opcoes: unknown; iniciou: boolean }
    constructor(opcoes: unknown) { this.aberto = { opcoes, iniciou: false }; sdk.abertos.push(this.aberto) }
    async init() { this.aberto.iniciou = true }
  },
}))

// Mandar o id ao servidor: o 425 (o banco ainda não listou as contas no Pluggy) espera e manda de novo.

const ITEM = 'aaaaaaaa-0000-4000-8000-000000000001'   // inventado
const json = (status: number, corpo: unknown) => new Response(JSON.stringify(corpo), { status, headers: { 'Content-Type': 'application/json' } })
const cedo = () => json(425, { detail: 'o banco ainda está carregando' })

afterEach(() => vi.unstubAllGlobals())

describe('registrar', () => {
  it('espera e manda de novo enquanto o servidor responde 425, e devolve o que ele guardou', async () => {
    const respostas = [cedo(), cedo(), json(200, { numero: 3, trocou: true, coleta: 'depois' })]
    const f = vi.fn(async () => respostas.shift()!)
    vi.stubGlobal('fetch', f)
    const pausas: number[] = []
    expect(await registrar(ITEM, async ms => { pausas.push(ms) })).toEqual({ numero: 3, trocou: true, coleta: 'depois' })
    expect([f.mock.calls.length, pausas]).toEqual([3, [PAUSA, PAUSA]])
  })

  it('desiste depois de TENTATIVAS, com a mensagem do servidor', async () => {
    const f = vi.fn(async () => cedo())
    vi.stubGlobal('fetch', f)
    await expect(registrar(ITEM, async () => undefined)).rejects.toThrow('o banco ainda está carregando')
    expect(f).toHaveBeenCalledTimes(TENTATIVAS)
  })

  it('outra recusa não é tentada de novo', async () => {
    const f = vi.fn(async () => json(404, { detail: 'o Pluggy não tem um item seu com esse id' }))
    vi.stubGlobal('fetch', f)
    await expect(registrar(ITEM, async () => undefined)).rejects.toThrow('o Pluggy não tem um item seu')
    expect(f).toHaveBeenCalledOnce()
  })
})

describe('abrirConnect', () => {
  it('abre o Connect com o token e só com o MeuPluggy, e repassa a conexão criada, o fechar e só o erro de abrir', async () => {
    const avisos = { conectar: vi.fn(), fechar: vi.fn(), falhar: vi.fn() }
    await abrirConnect('token-falso', avisos)
    const { opcoes, iniciou } = sdk.abertos.at(-1) as { opcoes: Opcoes; iniciou: boolean }
    expect([iniciou, opcoes.connectToken, opcoes.connectorIds]).toEqual([true, 'token-falso', [200]])
    opcoes.onSuccess({ item: { id: ITEM, outro: 'não é o id' } })
    expect(avisos.conectar.mock.calls).toEqual([[ITEM]])
    opcoes.onError({ message: 'a senha do banco foi recusada' })   // o Connect mostra, e a pessoa tenta de novo ali
    expect(avisos.falhar).not.toHaveBeenCalled()
    opcoes.onError({ message: 'o Connect não abriu', code: 'CONNECT_CONFIG_UNAVAILABLE' })
    expect(avisos.falhar.mock.calls).toEqual([['o Connect não abriu']])
    opcoes.onClose()
    expect(avisos.fechar).toHaveBeenCalledOnce()
  })
})

describe('enderecoDeRetorno', () => {
  it('é esta tela sem o que o endereço leva, e só em HTTPS', () => {
    expect(enderecoDeRetorno({ protocol: 'https:', origin: 'https://ninho.exemplo', pathname: '/' })).toBe('https://ninho.exemplo/')
    expect(enderecoDeRetorno({ protocol: 'http:', origin: 'http://localhost:8100', pathname: '/' })).toBeNull()
  })
})
