// @vitest-environment jsdom
import { act, renderHook } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { INTERVALO, useDados } from './dados'

// A releitura pelo carimbo (df-7xeyb): pergunta a cada INTERVALO e lê só quando ele muda.
describe('useDados com carimbo', () => {
  let visivel: DocumentVisibilityState
  beforeEach(() => {
    vi.useFakeTimers()
    visivel = 'visible'
    vi.spyOn(document, 'visibilityState', 'get').mockImplementation(() => visivel)
  })
  afterEach(() => {
    vi.useRealTimers()
    vi.restoreAllMocks()
  })

  const montar = (carimbos: string[]) => {
    let lidas = 0
    const ler = vi.fn(() => Promise.resolve(++lidas))
    const carimbo = vi.fn(() => Promise.resolve(carimbos.shift() ?? 'fim'))
    const tela = renderHook(() => useDados(true, ler, 'a lista', carimbo))
    return { ler, carimbo, tela }
  }
  const passar = (ms: number) => act(() => vi.advanceTimersByTimeAsync(ms))

  it('a primeira volta relê; depois só relê quando o carimbo muda', async () => {
    const { ler, carimbo, tela } = montar(['a', 'a', 'b'])
    await passar(0)
    expect(ler).toHaveBeenCalledTimes(1)
    await passar(INTERVALO)
    expect(ler).toHaveBeenCalledTimes(2)
    await passar(INTERVALO)
    expect(ler).toHaveBeenCalledTimes(2)
    await passar(INTERVALO)
    expect(ler).toHaveBeenCalledTimes(3)
    expect(carimbo).toHaveBeenCalledTimes(3)
    expect(tela.result.current.carga).toEqual({ fase: 'ok', valor: 3 })
  })

  it('com a página escondida não pergunta', async () => {
    const { carimbo } = montar(['a'])
    await passar(0)
    visivel = 'hidden'
    await passar(3 * INTERVALO)
    expect(carimbo).not.toHaveBeenCalled()
  })

  it('com uma mudança no caminho não pergunta, e a mudança relê sozinha', async () => {
    const { ler, carimbo, tela } = montar(['a'])
    await passar(0)
    let terminar = () => {}
    act(() => tela.result.current.alterar(() => new Promise<void>(r => { terminar = r })))
    await passar(2 * INTERVALO)
    expect(carimbo).not.toHaveBeenCalled()
    await act(async () => { terminar() })
    await passar(0)
    expect(ler).toHaveBeenCalledTimes(2)
  })

  it('um carimbo que falha não avisa e a próxima volta tenta de novo', async () => {
    const { ler, carimbo, tela } = montar([])
    carimbo.mockRejectedValueOnce(new Error('sem rede'))
    await passar(0)
    await passar(INTERVALO)
    expect(tela.result.current.falha).toBeNull()
    expect(ler).toHaveBeenCalledTimes(1)
    await passar(INTERVALO)
    expect(ler).toHaveBeenCalledTimes(2)
  })

  it('uma leitura que falha depois de o carimbo mudar é tentada de novo na próxima volta', async () => {
    const { ler, tela } = montar(['a', 'b', 'b'])
    await passar(INTERVALO)   // a primeira volta: lê com o carimbo a
    expect(ler).toHaveBeenCalledTimes(2)
    ler.mockRejectedValueOnce(new Error('sem rede'))
    await passar(INTERVALO)   // b: a leitura falha
    expect(ler).toHaveBeenCalledTimes(3)
    expect(tela.result.current.falha).toBeNull()
    await passar(INTERVALO)   // b de novo: lê outra vez
    expect(ler).toHaveBeenCalledTimes(4)
    expect(tela.result.current.carga).toEqual({ fase: 'ok', valor: 3 })   // a que falhou não contou
  })

  it('um carimbo pedido antes de a leitura mudar não a troca pela de antes', async () => {
    let responder = (_: string) => {}
    const carimbo = () => new Promise<string>(r => { responder = r })
    const [antes, depois] = [vi.fn(() => Promise.resolve('antes')), vi.fn(() => Promise.resolve('depois'))]
    const tela = renderHook(({ ler }) => useDados(true, ler, 'os dias', carimbo), { initialProps: { ler: antes } })
    await passar(INTERVALO)
    tela.rerender({ ler: depois })
    await passar(0)
    await act(async () => responder('a'))
    expect(tela.result.current.carga).toEqual({ fase: 'ok', valor: 'depois' })
    expect(antes).toHaveBeenCalledTimes(1)
  })

  it('sem carimbo, nada de relógio', async () => {
    const ler = vi.fn(() => Promise.resolve(1))
    renderHook(() => useDados(true, ler, 'os desejos'))
    await passar(3 * INTERVALO)
    expect(ler).toHaveBeenCalledTimes(1)
  })
})
