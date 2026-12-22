// @vitest-environment jsdom
import { act, cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { DURACAO, useDesfazer } from './desfazer'

function Tela({ desfazer, fazer = () => undefined }: Readonly<{ desfazer: (qual: string) => void; fazer?: (qual: string) => void }>) {
  const { aviso, oferecer } = useDesfazer()
  return (
    <>
      <button type="button" onClick={() => oferecer('A saiu', () => desfazer('A'), () => fazer('A'))}>A</button>
      <button type="button" onClick={() => oferecer('B saiu', () => desfazer('B'))}>B</button>
      {aviso}
    </>
  )
}

beforeEach(() => { vi.useFakeTimers() })
afterEach(() => { cleanup(); vi.useRealTimers() })

describe('useDesfazer', () => {
  it('o aviso oferece desfazer, desfaz uma vez e some', () => {
    const desfazer = vi.fn()
    render(<Tela desfazer={desfazer} />)
    expect(screen.getByRole('status').textContent).toBe('')
    fireEvent.click(screen.getByRole('button', { name: 'A' }))
    expect(screen.getByRole('status').textContent).toContain('A saiu')
    fireEvent.click(screen.getByRole('button', { name: 'Desfazer' }))
    expect(desfazer).toHaveBeenCalledExactlyOnceWith('A')
    expect(screen.queryByRole('button', { name: 'Desfazer' })).toBeNull()
  })

  it('some sozinho depois do prazo, sem desfazer', () => {
    const desfazer = vi.fn()
    render(<Tela desfazer={desfazer} />)
    fireEvent.click(screen.getByRole('button', { name: 'A' }))
    act(() => { vi.advanceTimersByTime(DURACAO - 1) })
    expect(screen.getByRole('button', { name: 'Desfazer' })).toBeTruthy()
    act(() => { vi.advanceTimersByTime(1) })
    expect(screen.queryByRole('button', { name: 'Desfazer' })).toBeNull()
    expect(desfazer).not.toHaveBeenCalled()
  })

  it('com o foco no aviso o prazo para, e recomeça quando o foco sai', () => {
    render(<Tela desfazer={vi.fn()} />)
    fireEvent.click(screen.getByRole('button', { name: 'A' }))
    fireEvent.focus(screen.getByRole('button', { name: 'Desfazer' }))
    act(() => { vi.advanceTimersByTime(DURACAO * 2) })
    fireEvent.blur(screen.getByRole('button', { name: 'Desfazer' }))
    act(() => { vi.advanceTimersByTime(DURACAO - 1) })
    expect(screen.getByRole('button', { name: 'Desfazer' })).toBeTruthy()
    act(() => { vi.advanceTimersByTime(1) })
    expect(screen.queryByRole('button', { name: 'Desfazer' })).toBeNull()
  })

  it('o ponteiro que entra no aviso quando ele some não deixa o próximo pausado', () => {
    const fazer = vi.fn()
    render(<Tela desfazer={vi.fn()} fazer={fazer} />)
    fireEvent.click(screen.getByRole('button', { name: 'A' }))
    const aviso = screen.getByText('A saiu').parentElement!
    act(() => { vi.advanceTimersByTime(DURACAO); fireEvent.pointerEnter(aviso) })
    expect(screen.queryByRole('button', { name: 'Desfazer' })).toBeNull()
    fireEvent.click(screen.getByRole('button', { name: 'A' }))
    act(() => { vi.advanceTimersByTime(DURACAO) })
    expect(screen.queryByRole('button', { name: 'Desfazer' })).toBeNull()
    expect(fazer).toHaveBeenCalledTimes(2)
  })

  it('fazer roda uma vez quando o prazo acaba, e nunca depois de Desfazer', () => {
    const fazer = vi.fn()
    render(<Tela desfazer={vi.fn()} fazer={fazer} />)
    fireEvent.click(screen.getByRole('button', { name: 'A' }))
    act(() => { vi.advanceTimersByTime(DURACAO - 1) })
    expect(fazer).not.toHaveBeenCalled()
    act(() => { vi.advanceTimersByTime(DURACAO * 2) })
    expect(fazer).toHaveBeenCalledExactlyOnceWith('A')
    fazer.mockClear()
    fireEvent.click(screen.getByRole('button', { name: 'A' }))
    fireEvent.click(screen.getByRole('button', { name: 'Desfazer' }))
    act(() => { vi.advanceTimersByTime(DURACAO * 2) })
    expect(fazer).not.toHaveBeenCalled()
  })

  it('fazer roda quando outro aviso toma o lugar e quando a tela sai', () => {
    const fazer = vi.fn()
    const { unmount } = render(<Tela desfazer={vi.fn()} fazer={fazer} />)
    fireEvent.click(screen.getByRole('button', { name: 'A' }))
    fireEvent.click(screen.getByRole('button', { name: 'B' }))
    expect(fazer).toHaveBeenCalledExactlyOnceWith('A')
    fireEvent.click(screen.getByRole('button', { name: 'A' }))
    unmount()
    expect(fazer).toHaveBeenCalledTimes(2)
  })

  it('sem o que desfazer, só diz o que aconteceu', () => {
    const Simples = () => {
      const { aviso, oferecer } = useDesfazer()
      return <><button type="button" onClick={() => oferecer('Criado')}>C</button>{aviso}</>
    }
    render(<Simples />)
    fireEvent.click(screen.getByRole('button', { name: 'C' }))
    expect(screen.getByRole('status').textContent).toBe('Criado')
    expect(screen.queryByRole('button', { name: 'Desfazer' })).toBeNull()
    act(() => { vi.advanceTimersByTime(DURACAO) })
    expect(screen.getByRole('status').textContent).toBe('')
  })

  it('um aviso novo troca o anterior e conta o prazo do zero', () => {
    const desfazer = vi.fn()
    render(<Tela desfazer={desfazer} />)
    fireEvent.click(screen.getByRole('button', { name: 'A' }))
    act(() => { vi.advanceTimersByTime(DURACAO - 1) })
    fireEvent.click(screen.getByRole('button', { name: 'B' }))
    act(() => { vi.advanceTimersByTime(DURACAO - 1) })
    expect(screen.getByRole('status').textContent).toContain('B saiu')
    fireEvent.click(screen.getByRole('button', { name: 'Desfazer' }))
    expect(desfazer).toHaveBeenCalledExactlyOnceWith('B')
  })
})
