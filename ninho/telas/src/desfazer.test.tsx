// @vitest-environment jsdom
import { act, cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { DURACAO, useDesfazer } from './desfazer'

function Tela({ desfazer }: Readonly<{ desfazer: (qual: string) => void }>) {
  const { aviso, oferecer } = useDesfazer()
  return (
    <>
      <button type="button" onClick={() => oferecer('A saiu', () => desfazer('A'))}>A</button>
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
