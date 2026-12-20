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
})
