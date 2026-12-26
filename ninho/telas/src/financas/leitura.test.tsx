// @vitest-environment jsdom
import 'fake-indexeddb/auto'
import { act, cleanup, renderHook, waitFor } from '@testing-library/react'
import type { ReactNode } from 'react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { guardaDe } from '../guarda/copia'
import { PRAZO } from '../guarda/leitura'
import { ErroPedido, SemResposta } from '../pedido'
import { COPIA } from './api'
import { DonoDaCopia, ENTRE_VOLTAS, lerGuardando, useLeitura } from './leitura'
import { redeDoNinho } from '../test/rede'

afterEach(() => { cleanup(); vi.unstubAllGlobals(); vi.useRealTimers(); vi.restoreAllMocks() })

describe('useLeitura', () => {
  it('lê ao montar com o esqueleto, e relê em silêncio quando um aplicar ou uma coleta termina', async () => {
    const soltar: ((v: string) => void)[] = []
    const ler = () => new Promise<string>(r => { soltar.push(r) })
    const { result, rerender } = renderHook(({ aplicados }) => useLeitura(ler, aplicados), { initialProps: { aplicados: 0 } })
    expect(result.current.carga).toEqual({ fase: 'carregando' })
    await act(async () => soltar[0]('antes'))
    expect(result.current.carga).toEqual({ fase: 'ok', valor: 'antes' })

    rerender({ aplicados: 1 })
    await waitFor(() => expect(soltar).toHaveLength(2))
    expect(result.current.carga).toEqual({ fase: 'ok', valor: 'antes' })   // o que estava na tela fica até a resposta
    await act(async () => soltar[1]('depois'))
    expect(result.current.carga).toEqual({ fase: 'ok', valor: 'depois' })
  })

  /** Uma leitura que responde quando o teste manda, já lida uma vez: a tela mostra 'antes'. */
  async function lida() {
    const pedidos: { responder: (v: string) => void; falhar: (e: Error) => void }[] = []
    const ler = () => new Promise<string>((responder, falhar) => { pedidos.push({ responder, falhar }) })
    const tela = renderHook(({ aplicados }) => useLeitura(ler, aplicados), { initialProps: { aplicados: 0 } })
    await act(async () => pedidos[0].responder('antes'))
    return { ...tela, pedidos }
  }
  const ANTES = { fase: 'ok', valor: 'antes' }
  const FALHA = { fase: 'erro', mensagem: 'sem rede' }

  it('a releitura de segundo plano que falha deixa na tela o que estava', async () => {
    const { result, rerender, pedidos } = await lida()
    rerender({ aplicados: 1 })
    await act(async () => pedidos[1].falhar(new Error('sem rede')))
    expect(result.current.carga).toEqual(ANTES)
  })

  it('a releitura depois de uma gravação que falha mostra o erro, e a de segundo plano seguinte o tira', async () => {
    const { result, rerender, pedidos } = await lida()
    act(() => { void result.current.carregar(true) })
    expect(result.current.carga).toEqual(ANTES)
    await act(async () => pedidos[1].falhar(new Error('sem rede')))
    expect(result.current.carga).toEqual(FALHA)
    rerender({ aplicados: 1 })
    await act(async () => pedidos[2].responder('depois'))
    expect(result.current.carga).toEqual({ fase: 'ok', valor: 'depois' })
  })

  it('a de segundo plano que toma o lugar da de uma gravação ainda no ar mostra o erro se falhar', async () => {
    const { result, rerender, pedidos } = await lida()
    act(() => { void result.current.carregar(true) })
    rerender({ aplicados: 1 })
    await act(async () => pedidos[2].falhar(new Error('sem rede')))
    expect(result.current.carga).toEqual(FALHA)
  })

  it('quem espera uma leitura que perdeu o lugar espera pela que vale; fora da tela, não espera mais', async () => {
    const { result, rerender, unmount, pedidos } = await lida()
    let voltou = 0
    act(() => { void result.current.carregar(true).then(() => { voltou++ }) })
    rerender({ aplicados: 1 })
    await act(async () => pedidos[1].responder('perdeu o lugar'))
    expect(voltou).toBe(0)
    await act(async () => pedidos[2].responder('a que vale'))
    expect(voltou).toBe(1)
    expect(result.current.carga).toEqual({ fase: 'ok', valor: 'a que vale' })

    act(() => { void result.current.carregar(true).then(() => { voltou++ }) })
    unmount()
    await act(async () => pedidos[3].falhar(new Error('sem rede')))
    expect(voltou).toBe(2)
  })

  it('a primeira leitura que falha mostra o erro, mesmo se um aplicar terminou enquanto ela estava no ar', async () => {
    const pedidos: ((e: Error) => void)[] = []
    const ler = () => new Promise<string>((_, falhar) => { pedidos.push(falhar) })
    const { result, rerender } = renderHook(({ aplicados }) => useLeitura(ler, aplicados), { initialProps: { aplicados: 0 } })
    rerender({ aplicados: 1 })
    await act(async () => pedidos[1](new Error('sem rede')))
    expect(result.current.carga).toEqual(FALHA)
  })

  it('a leitura no ar quando a tela muda o valor é pedida de novo, e a resposta velha não desfaz a mudança', async () => {
    const { result, rerender, pedidos } = await lida()
    rerender({ aplicados: 1 })
    act(() => result.current.alterar(v => `${v} e mudado`))
    await act(async () => pedidos[1].responder('antes'))
    expect(result.current.carga).toEqual({ fase: 'ok', valor: 'antes e mudado' })
    expect(pedidos).toHaveLength(3)
    await act(async () => pedidos[2].responder('do servidor, com a mudança'))
    expect(result.current.carga).toEqual({ fase: 'ok', valor: 'do servidor, com a mudança' })
  })
})

// Cada teste num aparelho seu: o banco é o de quem entrou, e cada teste entra como outra pessoa.
let aparelhos = 0
const outraPessoa = () => `pessoa-${++aparelhos}`
const semRede = () => Promise.reject(new SemResposta('Failed to fetch'))
const ONDE = COPIA.transacoes(null)
const guardado = (dono: string, onde = ONDE) => guardaDe(dono).ler<string>(onde.chave, onde.versao)
const pausa = (ms: number) => new Promise(pronto => { setTimeout(pronto, ms) })
const soOPrazo = () => vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] })   // o IndexedDB de mentira segue andando
/** Espera a leitura ler a cópia e armar o prazo, sem andar o relógio de mentira (o waitFor espera por setTimeout). */
const prazoArmado = () => new Promise<void>(armado => {
  const olhar = setInterval(() => {
    if (vi.getTimerCount() === 0) return
    clearInterval(olhar)
    armado()
  }, 1)
})

/** Uma leitura de `dono` que passou do prazo e devolveu a cópia; o que volta responde por ela, atrasada. A pausa
 * de antes: a hora da cópia e a do pedido só se comparam em milissegundos, e no teste o prazo não gasta tempo. */
async function atrasada(dono: string, mudou?: () => boolean) {
  await pausa(5)
  soOPrazo()
  let responder: (valor: string) => void = () => undefined
  const lenta = lerGuardando(dono, COPIA.avisos, () => new Promise<string>(r => { responder = r }), mudou)
  await prazoArmado()
  await vi.advanceTimersByTimeAsync(PRAZO)
  const lida = await lenta
  vi.useRealTimers()
  expect(lida.daCopia).toBe(true)
  return responder
}

/** A parte aberta por `dono`, lendo com `ler` e guardando em `onde`. */
function parte(dono: string | null, ler: () => Promise<string>, onde: typeof ONDE | null = ONDE) {
  const quemEntrou = ({ children }: { children: ReactNode }) => <DonoDaCopia value={dono}>{children}</DonoDaCopia>
  return renderHook(({ lendo, aplicados }) => useLeitura(lendo, aplicados, onde ?? undefined), { initialProps: { lendo: ler, aplicados: 0 }, wrapper: quemEntrou })
}
/** A parte já aberta uma vez com rede, que leu 'do servidor', e fechada. */
async function jaAberta(dono: string, onde = ONDE) {
  const tela = parte(dono, async () => 'do servidor', onde)
  await waitFor(() => expect(tela.result.current.carga).toEqual({ fase: 'ok', valor: 'do servidor' }))
  const lidaEm = tela.result.current.lidaEm
  tela.unmount()
  return lidaEm
}

describe('useLeitura com cópia', () => {
  it('com rede, a cópia é regravada a cada leitura, e a tela sabe que o valor veio do servidor', async () => {
    const dono = outraPessoa()
    let resposta = 'antes'
    const ler = async () => resposta
    const { result, rerender } = parte(dono, ler)
    await waitFor(() => expect(result.current.carga).toEqual({ fase: 'ok', valor: 'antes' }))
    expect(result.current.daCopia).toBe(false)
    expect((await guardado(dono))?.valor).toBe('antes')

    resposta = 'depois'
    rerender({ lendo: ler, aplicados: 1 })
    await waitFor(() => expect(result.current.carga).toEqual({ fase: 'ok', valor: 'depois' }))
    expect(await guardado(dono)).toEqual({ valor: 'depois', lidaEm: result.current.lidaEm })
  })

  it('a leitura sem resposta e com cópia mostra a cópia, e a tela sabe que é cópia e de quando', async () => {
    const dono = outraPessoa()
    const lidaEm = await jaAberta(dono)
    const { result } = parte(dono, semRede)
    await waitFor(() => expect(result.current.carga).toEqual({ fase: 'ok', valor: 'do servidor' }))
    expect(result.current.daCopia).toBe(true)
    expect(result.current.soCopia).toBe(true)   // com a cópia na tela a parte só lê, mesmo sem um pedido ter dito que a rede caiu
    expect(result.current.lidaEm).toBe(lidaEm)
    expect(lidaEm).toMatch(/^\d{4}-\d\d-\d\dT/)
  })

  // df-4x4ht.16: sem rede, nada do que a parte grava teria como chegar, mesmo com o valor do servidor na tela.
  it('sem rede a parte só lê, mesmo com o que o servidor respondeu na tela, e a rede que volta a faz reler', async () => {
    await redeDoNinho(true)
    let resposta = 'do servidor'
    const ler = vi.fn(async () => resposta)
    const { result } = parte(outraPessoa(), ler)
    await waitFor(() => expect(result.current.carga).toEqual({ fase: 'ok', valor: 'do servidor' }))
    expect(result.current.soCopia).toBe(false)

    await act(() => redeDoNinho(false))
    expect(result.current.soCopia).toBe(true)
    expect(result.current.daCopia).toBe(false)
    expect(ler).toHaveBeenCalledTimes(1)

    resposta = 'mais novo'
    await act(() => redeDoNinho(true))
    await waitFor(() => expect(result.current.carga).toEqual({ fase: 'ok', valor: 'mais novo' }))
    expect(result.current.soCopia).toBe(false)
    expect(ler).toHaveBeenCalledTimes(2)
  })

  // Uma rota que quebra com um 500 sem `detail`, respondida antes das outras, acende o "Sem rede" a cada releitura, e
  // a resposta seguinte o apaga: sem o mínimo entre duas voltas, a parte releria sem parar.
  it('a volta da rede que vem logo depois de outra não pede outra releitura; passado o mínimo, pede', async () => {
    await redeDoNinho(true)
    const relogio = vi.spyOn(performance, 'now').mockReturnValue(50_000)
    const cairEVoltar = async () => {
      await act(() => redeDoNinho(false))
      await act(() => redeDoNinho(true))
    }
    const ler = vi.fn(async () => 'do servidor')
    const { result } = parte(outraPessoa(), ler)
    await waitFor(() => expect(result.current.carga.fase).toBe('ok'))

    await cairEVoltar()
    await waitFor(() => expect(ler).toHaveBeenCalledTimes(2))
    await cairEVoltar()
    await cairEVoltar()
    expect(result.current.soCopia).toBe(false)
    expect(ler).toHaveBeenCalledTimes(2)

    relogio.mockReturnValue(50_000 + ENTRE_VOLTAS)
    await cairEVoltar()
    await waitFor(() => expect(ler).toHaveBeenCalledTimes(3))
  })

  // Numa rede lenta as transações passam do prazo a cada leitura: sem isto a parte ficaria só lendo para sempre.
  it('a resposta que passou do prazo toma o lugar da cópia na tela, e a parte deixa de só ler', async () => {
    await redeDoNinho(true)
    const dono = outraPessoa()
    await jaAberta(dono)
    await pausa(5)
    soOPrazo()
    let responder: (valor: string) => void = () => undefined
    const { result } = parte(dono, () => new Promise<string>(r => { responder = r }))
    await prazoArmado()
    await act(() => vi.advanceTimersByTimeAsync(PRAZO))
    vi.useRealTimers()
    await waitFor(() => expect(result.current.daCopia).toBe(true))
    expect(result.current.soCopia).toBe(true)

    responder('mais novo')
    await waitFor(() => expect(result.current.carga).toEqual({ fase: 'ok', valor: 'mais novo' }))
    expect(result.current.daCopia).toBe(false)
    expect(result.current.soCopia).toBe(false)
    expect((await guardado(dono))?.valor).toBe('mais novo')
  })

  // O "Tentar de novo" do aviso da cópia: a parte fica na tela, com o que a pessoa tem aberto nela.
  it('reler pede a leitura de novo sem tirar da tela o que está nela, responda o servidor ou não', async () => {
    let rede = false
    const dono = outraPessoa()
    await jaAberta(dono)
    const { result } = parte(dono, () => (rede ? Promise.resolve('mais novo') : semRede()))
    await waitFor(() => expect(result.current.daCopia).toBe(true))
    const fases: string[] = []
    const olhar = setInterval(() => fases.push(result.current.carga.fase), 1)

    await act(() => result.current.reler())
    expect(result.current.carga).toEqual({ fase: 'ok', valor: 'do servidor' })
    expect(result.current.daCopia).toBe(true)
    rede = true
    await act(() => result.current.reler())
    clearInterval(olhar)
    expect(result.current.carga).toEqual({ fase: 'ok', valor: 'mais novo' })
    expect(result.current.daCopia).toBe(false)
    expect(new Set(fases)).toEqual(new Set(['ok']))
  })

  it('a parte aberta que relê sem resposta passa a saber que mostra a cópia, e com a rede de volta, que não', async () => {
    let rede = true
    let resposta = 'do servidor'
    const lendo = () => (rede ? Promise.resolve(resposta) : semRede())
    const { result, rerender } = parte(outraPessoa(), lendo)
    await waitFor(() => expect(result.current.carga.fase).toBe('ok'))
    expect(result.current.daCopia).toBe(false)

    rede = false
    rerender({ lendo, aplicados: 1 })   // a releitura de segundo plano, de um aplicar ou de uma coleta que terminou
    await waitFor(() => expect(result.current.daCopia).toBe(true))
    expect(result.current.carga).toEqual({ fase: 'ok', valor: 'do servidor' })

    rede = true
    resposta = 'mais novo'
    rerender({ lendo, aplicados: 2 })
    await waitFor(() => expect(result.current.carga).toEqual({ fase: 'ok', valor: 'mais novo' }))
    expect(result.current.daCopia).toBe(false)
  })

  // A cópia é de antes da gravação: mostrá-la como lida diria que o banco desconectado segue lá (df-4x4ht.15).
  it('a releitura depois de uma gravação que fica sem resposta mostra o erro, e não a cópia de antes da gravação', async () => {
    let rede = true
    const lendo = () => (rede ? Promise.resolve('do servidor') : semRede())
    const { result, rerender } = parte(outraPessoa(), lendo)
    await waitFor(() => expect(result.current.carga.fase).toBe('ok'))

    rede = false
    await act(() => result.current.carregar(true))
    expect(result.current.carga).toEqual({ fase: 'erro', mensagem: 'Failed to fetch' })

    // Até o servidor responder, nem o "Tentar de novo" nem a de segundo plano trocam o erro pela cópia.
    await act(() => result.current.carregar(false))
    expect(result.current.carga).toEqual({ fase: 'erro', mensagem: 'Failed to fetch' })
    rerender({ lendo, aplicados: 1 })
    await act(() => pausa(30))
    expect(result.current.carga).toEqual({ fase: 'erro', mensagem: 'Failed to fetch' })

    rede = true
    await act(() => result.current.carregar(false))
    expect(result.current.carga).toEqual({ fase: 'ok', valor: 'do servidor' })
    expect(result.current.daCopia).toBe(false)
    // Fechada a gravação, a de segundo plano que fica sem resposta volta a mostrar a cópia.
    rede = false
    rerender({ lendo, aplicados: 2 })
    await waitFor(() => expect(result.current.daCopia).toBe(true))
    expect(result.current.carga).toEqual({ fase: 'ok', valor: 'do servidor' })
  })

  it('outro dado (outra pessoa, outro período) não herda a gravação por fechar: sem resposta, mostra a cópia dele', async () => {
    const dono = outraPessoa()
    const outroPeriodo = COPIA.resumo('2026-05', '2026-05', null)
    await jaAberta(dono, outroPeriodo)
    let rede = true
    const lendo = () => (rede ? Promise.resolve('do servidor') : semRede())
    const quemEntrou = ({ children }: { children: ReactNode }) => <DonoDaCopia value={dono}>{children}</DonoDaCopia>
    const { result, rerender } = renderHook(({ ler, onde }) => useLeitura(ler, 0, onde), { initialProps: { ler: lendo, onde: ONDE }, wrapper: quemEntrou })
    await waitFor(() => expect(result.current.carga.fase).toBe('ok'))
    rede = false
    await act(() => result.current.carregar(true))
    expect(result.current.carga.fase).toBe('erro')

    rerender({ ler: () => semRede(), onde: outroPeriodo })
    await waitFor(() => expect(result.current.carga).toEqual({ fase: 'ok', valor: 'do servidor' }))
    expect(result.current.daCopia).toBe(true)
  })

  it('a resposta atrasada de uma leitura não desfaz na cópia o que a tela mudou depois dela', async () => {
    const dono = outraPessoa()
    await jaAberta(dono)
    await pausa(5)
    soOPrazo()
    let responder: (valor: string) => void = () => undefined
    const { result } = parte(dono, () => new Promise<string>(r => { responder = r }))
    await prazoArmado()
    await act(() => vi.advanceTimersByTimeAsync(PRAZO))
    vi.useRealTimers()
    await waitFor(() => expect(result.current.daCopia).toBe(true))

    act(() => result.current.alterar(valor => `${valor}, revisado`))
    await waitFor(async () => expect((await guardado(dono))?.valor).toBe('do servidor, revisado'))
    responder('do servidor')   // de antes da marca
    await pausa(30)
    expect((await guardado(dono))?.valor).toBe('do servidor, revisado')
    expect(result.current.carga).toEqual({ fase: 'ok', valor: 'do servidor, revisado' })   // nem na tela
  })

  it('a de segundo plano que toma o lugar da de uma gravação ainda no ar e fica sem resposta também mostra o erro', async () => {
    const pedidos: { responder: (v: string) => void; falhar: (e: Error) => void }[] = []
    const lendo = () => new Promise<string>((responder, falhar) => { pedidos.push({ responder, falhar }) })
    const { result, rerender } = parte(outraPessoa(), lendo)
    await waitFor(() => expect(pedidos).toHaveLength(1))
    await act(async () => pedidos[0].responder('do servidor'))
    await waitFor(() => expect(result.current.carga.fase).toBe('ok'))

    act(() => { void result.current.carregar(true) })
    rerender({ lendo, aplicados: 1 })
    await waitFor(() => expect(pedidos).toHaveLength(3))
    await act(async () => pedidos[2].falhar(new SemResposta('Failed to fetch')))
    await waitFor(() => expect(result.current.carga).toEqual({ fase: 'erro', mensagem: 'Failed to fetch' }))
  })

  it('sem cópia, o erro de hoje', async () => {
    const { result } = parte(outraPessoa(), semRede)
    await waitFor(() => expect(result.current.carga).toEqual({ fase: 'erro', mensagem: 'Failed to fetch' }))
  })

  it('uma recusa do servidor não cai na cópia: é o erro dela que a parte mostra', async () => {
    const dono = outraPessoa()
    await jaAberta(dono)
    const { result } = parte(dono, () => Promise.reject(new ErroPedido('você não tem o módulo financas', 403)))
    await waitFor(() => expect(result.current.carga).toEqual({ fase: 'erro', mensagem: 'você não tem o módulo financas' }))
  })

  it('a cópia dos dados de uma pessoa não aparece quando o admin olha os de outra, nem os do período de outro período', async () => {
    const admin = outraPessoa()
    await jaAberta(admin, COPIA.transacoes(null))
    await jaAberta(admin, COPIA.resumo('2026-05', '2026-05', null))
    for (const onde of [COPIA.transacoes('outra-pessoa'), COPIA.transacoes('sem-dono'), COPIA.resumo('2026-06', '2026-06', null), COPIA.resumo('2026-05', '2026-06', null), COPIA.resumo('2026-05', '2026-05', 'outra-pessoa')]) {
      const { result, unmount } = parte(admin, semRede, onde)
      await waitFor(() => expect(result.current.carga).toEqual({ fase: 'erro', mensagem: 'Failed to fetch' }))
      unmount()
    }
    // O que o admin leu dos dados de outra pessoa fica noutra chave, e é o que ele vê dela sem rede.
    const daOutra = parte(admin, async () => 'da outra pessoa', COPIA.transacoes('outra-pessoa'))
    await waitFor(() => expect(daOutra.result.current.carga.fase).toBe('ok'))
    daOutra.unmount()
    const semRedeDaOutra = parte(admin, semRede, COPIA.transacoes('outra-pessoa'))
    await waitFor(() => expect(semRedeDaOutra.result.current.carga).toEqual({ fase: 'ok', valor: 'da outra pessoa' }))
    expect((await guardado(admin))?.valor).toBe('do servidor')
  })

  it('a cópia é de quem entrou: outra pessoa no mesmo aparelho, sem rede, não a vê', async () => {
    await jaAberta(outraPessoa())
    const { result } = parte(outraPessoa(), semRede)
    await waitFor(() => expect(result.current.carga).toEqual({ fase: 'erro', mensagem: 'Failed to fetch' }))
  })

  it('alterar muda a cópia também, com a hora da leitura que ela tinha', async () => {
    const dono = outraPessoa()
    const { result, unmount } = parte(dono, async () => 'do servidor')
    await waitFor(() => expect(result.current.carga.fase).toBe('ok'))
    const lidaEm = result.current.lidaEm
    act(() => result.current.alterar(valor => `${valor}, revisado`))
    await waitFor(async () => expect(await guardado(dono)).toEqual({ valor: 'do servidor, revisado', lidaEm }))
    unmount()
    const semRedeDepois = parte(dono, semRede)
    await waitFor(() => expect(semRedeDepois.result.current.carga).toEqual({ fase: 'ok', valor: 'do servidor, revisado' }))
  })

  it('no navegador que não guarda (o Safari do iPhone fora da tela de início), nada vai para a cópia nem vem dela', async () => {
    const dono = outraPessoa()
    await jaAberta(dono)
    vi.stubGlobal('navigator', { standalone: false })
    const comRede = parte(dono, async () => 'mais novo')
    await waitFor(() => expect(comRede.result.current.carga).toEqual({ fase: 'ok', valor: 'mais novo' }))
    act(() => comRede.result.current.alterar(valor => `${valor}, revisado`))
    comRede.unmount()
    const { result } = parte(dono, semRede)
    await waitFor(() => expect(result.current.carga).toEqual({ fase: 'erro', mensagem: 'Failed to fetch' }))
    expect((await guardado(dono))?.valor).toBe('do servidor')
  })

  it('sem dizer onde guardar, ou fora da tela de Finanças (sem dono), a leitura vai só ao servidor', async () => {
    const dono = outraPessoa()
    await jaAberta(dono)
    const semOnde = parte(dono, semRede, null)
    await waitFor(() => expect(semOnde.result.current.carga).toEqual({ fase: 'erro', mensagem: 'Failed to fetch' }))
    await expect(lerGuardando(null, ONDE, semRede)).rejects.toThrow('Failed to fetch')
    expect(await lerGuardando(null, ONDE, async () => 'lido')).toMatchObject({ valor: 'lido', daCopia: false })
  })
})

describe('lerGuardando', () => {
  it('guarda o que o servidor respondeu e, sem resposta, devolve a cópia de quem entrou', async () => {
    const dono = outraPessoa()
    const lida = await lerGuardando(dono, COPIA.avisos, async () => 'do servidor')
    expect(lida).toMatchObject({ valor: 'do servidor', daCopia: false })
    expect(await lerGuardando(dono, COPIA.avisos, semRede)).toMatchObject({ valor: 'do servidor', daCopia: true, lidaEm: lida.lidaEm })
    await expect(lerGuardando(dono, COPIA.extratos, semRede)).rejects.toThrow('Failed to fetch')
  })

  // Numa rede lenta as transações passam do prazo a cada abertura: sem isto a cópia nunca andaria.
  it('a resposta que chega depois do prazo não muda o que foi devolvido, mas fica na cópia para a leitura seguinte', async () => {
    const dono = outraPessoa()
    await lerGuardando(dono, COPIA.avisos, async () => 'de antes')
    const responder = await atrasada(dono)
    responder('atrasada')
    await waitFor(async () => expect((await guardado(dono, COPIA.avisos))?.valor).toBe('atrasada'))
    expect(await lerGuardando(dono, COPIA.avisos, semRede)).toMatchObject({ valor: 'atrasada', daCopia: true })
  })

  // O aparelho sem espaço: a cópia fica a de antes, e a parte não fica presa nela.
  it('a resposta atrasada que a cópia não consegue guardar é entregue à tela mesmo assim', async () => {
    const dono = outraPessoa()
    await lerGuardando<unknown>(dono, COPIA.avisos, async () => 'de antes')
    await pausa(5)
    soOPrazo()
    let responder: (valor: unknown) => void = () => undefined
    const tardia = vi.fn()
    const lenta = lerGuardando<unknown>(dono, COPIA.avisos, () => new Promise(r => { responder = r }), undefined, tardia)
    await prazoArmado()
    await vi.advanceTimersByTimeAsync(PRAZO)
    await lenta
    vi.useRealTimers()
    const semComoGuardar = () => 'o IndexedDB não guarda uma função'
    responder(semComoGuardar)
    await waitFor(() => expect(tardia).toHaveBeenCalledWith(expect.objectContaining({ valor: semComoGuardar, daCopia: false })))
    expect((await guardado(dono, COPIA.avisos))?.valor).toBe('de antes')
  })

  it('a resposta atrasada não passa por cima do que um pedido que saiu depois dela deixou na cópia', async () => {
    const dono = outraPessoa()
    await lerGuardando(dono, COPIA.avisos, async () => 'de antes')
    const responder = await atrasada(dono)
    await pausa(5)
    await lerGuardando(dono, COPIA.avisos, async () => 'mais nova')
    responder('atrasada')
    await pausa(30)
    expect((await guardado(dono, COPIA.avisos))?.valor).toBe('mais nova')
  })

  it('de duas respostas atrasadas, a do pedido que saiu por último é a que fica, em qualquer ordem de chegada', async () => {
    const dono = outraPessoa()
    await lerGuardando(dono, COPIA.avisos, async () => 'de antes')
    const primeira = await atrasada(dono)
    const segunda = await atrasada(dono)
    primeira('do primeiro pedido')
    await waitFor(async () => expect((await guardado(dono, COPIA.avisos))?.valor).toBe('do primeiro pedido'))
    segunda('do segundo pedido')
    await waitFor(async () => expect((await guardado(dono, COPIA.avisos))?.valor).toBe('do segundo pedido'))

    const terceira = await atrasada(dono)
    const quarta = await atrasada(dono)
    quarta('do quarto pedido')
    await waitFor(async () => expect((await guardado(dono, COPIA.avisos))?.valor).toBe('do quarto pedido'))
    terceira('do terceiro pedido')
    await pausa(30)
    expect((await guardado(dono, COPIA.avisos))?.valor).toBe('do quarto pedido')
  })

  it('a resposta atrasada não entra na cópia que a tela mudou depois de o pedido sair', async () => {
    const dono = outraPessoa()
    await lerGuardando(dono, COPIA.avisos, async () => 'de antes')
    const responder = await atrasada(dono, () => true)
    responder('atrasada')
    await pausa(30)
    expect((await guardado(dono, COPIA.avisos))?.valor).toBe('de antes')
  })
})

describe('COPIA', () => {
  it('a chave leva a rota e o que a leitura pede: de quem são os dados e o período', () => {
    expect(COPIA.transacoes(null)).toEqual({ chave: 'financas/transacoes', versao: 1 })
    expect(COPIA.transacoes('b2').chave).toBe('financas/transacoes?pessoa=b2')
    expect(COPIA.resumo('2026-05', '2026-05', null).chave).toBe('financas/resumo?mes=2026-05')
    expect(COPIA.resumo('2026-05', '2026-06', 'b2').chave).toBe('financas/resumo?mes=2026-05&ate=2026-06&pessoa=b2')
    const chaves = [COPIA.transacoes(null), COPIA.meses(null), COPIA.edicoes(null), COPIA.resumo('2026-05', '2026-05', null),
      COPIA.investimentos(null), COPIA.conferencia(null), COPIA.historico(null), COPIA.avisos, COPIA.extratos, COPIA.bancos].map(onde => onde.chave)
    expect(new Set(chaves).size).toBe(chaves.length)
  })
})
