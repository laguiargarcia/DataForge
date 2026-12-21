// @vitest-environment jsdom
import { act, cleanup, renderHook, waitFor } from '@testing-library/react'
import { afterEach, describe, expect, it } from 'vitest'
import { useLeitura } from './leitura'

afterEach(cleanup)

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
