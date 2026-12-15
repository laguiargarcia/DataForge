// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { useState } from 'react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { umMes, type Periodo } from './filtro'
import { SeletorDeMes, sentidoDoGesto } from './Mes'

afterEach(cleanup)

const MESES = ['2026-06', '2026-05', '2026-04', '2026-03', '2025-12']

function Tela({ inicial, varios = true }: Readonly<{ inicial: Periodo; varios?: boolean }>) {
  const [periodo, setPeriodo] = useState(inicial)
  return <SeletorDeMes periodo={periodo} meses={MESES} varios={varios} aoEscolher={setPeriodo} />
}
const escolhido = () => screen.getByRole('button', { expanded: undefined, name: /\d{4}$/ }).getAttribute('value')
const abrir = () => fireEvent.click(screen.getByRole('button', { name: /\d{4}$/ }))
const grade = () => screen.queryByRole('group', { name: 'Meses' })
const mes = (nome: string, ano: string) => screen.getByRole('group', { name: ano }).querySelector<HTMLButtonElement>(`button[value$="${nome}"]`)!
/** Desliza sobre `onde` (a linha, ou um botão dela) e diz se o navegador ainda faria do gesto um toque. */
function deslizar(dx: number, dy = 0, onde: Element = screen.getByRole('navigation', { name: 'Mês' })) {
  fireEvent.touchStart(onde, { touches: [{ clientX: 200, clientY: 20 }] })
  return fireEvent.touchEnd(onde, { changedTouches: [{ clientX: 200 + dx, clientY: 20 + dy }] })
}

describe('sentidoDoGesto', () => {
  it('o dedo para a esquerda é o mês seguinte, para a direita o anterior', () => {
    expect(sentidoDoGesto(-60, 5)).toBe(1)
    expect(sentidoDoGesto(60, -5)).toBe(-1)
  })
  it('curto demais ou mais de pé do que deitado não é um deslizar', () => {
    expect(sentidoDoGesto(-20, 0)).toBe(0)
    expect(sentidoDoGesto(-60, 40)).toBe(0)
  })
})

describe('SeletorDeMes', () => {
  it('dois toques na grade escolhem o período entre eles, em qualquer ordem, e fecham a grade', () => {
    render(<Tela inicial={umMes('2026-06')} />)
    expect(grade()).toBeNull()
    abrir()
    fireEvent.click(mes('-05', '2026'))
    expect(escolhido()).toBe('2026-05')
    expect(grade()).not.toBeNull()
    fireEvent.click(mes('-03', '2026'))
    expect(escolhido()).toBe('2026-03/2026-05')
    expect(grade()).toBeNull()
    expect(screen.getByRole('button', { name: 'Mês: mar – mai 2026' }).textContent).toBe('mar – mai 2026')
  })

  it('o primeiro toque só marca o mês: a escolha sai no segundo toque, ou ao fechar a grade, e o foco volta ao botão', () => {
    const aoEscolher = vi.fn()
    render(<SeletorDeMes periodo={umMes('2026-06')} meses={MESES} varios aoEscolher={aoEscolher} />)
    abrir()
    fireEvent.click(mes('-05', '2026'))
    expect(aoEscolher).not.toHaveBeenCalled()
    expect(escolhido()).toBe('2026-05')
    mes('-03', '2026').focus()
    fireEvent.click(mes('-03', '2026'))
    expect(aoEscolher.mock.calls).toEqual([[{ de: '2026-03', ate: '2026-05' }]])
    expect(document.activeElement).toBe(screen.getByRole('button', { name: /^Mês: / }))
    abrir()
    fireEvent.click(mes('-04', '2026'))
    abrir()   // fecha
    expect(aoEscolher.mock.calls.at(-1)).toEqual([umMes('2026-04')])
  })

  it('um passo com um mês marcado na grade parte dele, e o toque seguinte é de novo o primeiro', () => {
    render(<Tela inicial={umMes('2026-06')} />)
    abrir()
    fireEvent.click(mes('-05', '2026'))
    deslizar(60)
    expect(escolhido()).toBe('2026-04')
    fireEvent.click(mes('-12', '2025'))
    expect(escolhido()).toBe('2025-12')
    expect(grade()).not.toBeNull()
  })

  it('o deslizar que acaba sobre um botão da linha não vira um toque nele; um gesto curto vira', () => {
    render(<Tela inicial={umMes('2026-05')} />)
    const botao = screen.getByRole('button', { name: /^Mês: / })
    expect(deslizar(60, 0, botao)).toBe(false)   // preventDefault: sem o clique que abriria a grade
    expect(escolhido()).toBe('2026-04')
    expect(deslizar(5, 0, botao)).toBe(true)
    expect(escolhido()).toBe('2026-04')
  })

  it('a grade marca os meses do período e não deixa tocar num mês que não existe', () => {
    render(<Tela inicial={{ de: '2026-04', ate: '2026-06' }} />)
    abrir()
    expect(['-03', '-04', '-05', '-06'].map(m => mes(m, '2026').getAttribute('aria-pressed'))).toEqual(['false', 'true', 'true', 'true'])
    expect(mes('-01', '2026').disabled).toBe(true)
    expect(mes('-12', '2025').disabled).toBe(false)
  })

  it('tocar duas vezes no mesmo mês, ou fechar depois do primeiro toque, fica com um mês só', () => {
    render(<Tela inicial={{ de: '2026-03', ate: '2026-06' }} />)
    abrir()
    fireEvent.click(mes('-04', '2026'))
    fireEvent.click(mes('-04', '2026'))
    expect(escolhido()).toBe('2026-04')
    abrir()
    fireEvent.click(mes('-05', '2026'))
    abrir()   // o mesmo botão fecha
    expect(grade()).toBeNull()
    abrir()
    fireEvent.click(mes('-12', '2025'))   // um primeiro toque de novo, não o segundo do período de antes
    expect(escolhido()).toBe('2025-12')
  })

  it('sem vários meses, um toque escolhe o mês e fecha', () => {
    render(<Tela inicial={umMes('2026-06')} varios={false} />)
    abrir()
    fireEvent.click(mes('-04', '2026'))
    expect(escolhido()).toBe('2026-04')
    expect(grade()).toBeNull()
  })

  it('deslizar sobre a linha anda um mês só para o vizinho', () => {
    render(<Tela inicial={umMes('2026-05')} />)
    deslizar(60)
    expect(escolhido()).toBe('2026-04')
    deslizar(-60)
    deslizar(-60)
    expect(escolhido()).toBe('2026-06')
    deslizar(-60)   // não há mês depois
    expect(escolhido()).toBe('2026-06')
    deslizar(-10)
    deslizar(60, 50)
    expect(escolhido()).toBe('2026-06')
  })

  it('com um período, deslizar e as setas só aumentam: para trás o inicial, para a frente o final', () => {
    render(<Tela inicial={{ de: '2026-04', ate: '2026-05' }} />)
    deslizar(60)
    expect(escolhido()).toBe('2026-03/2026-05')
    deslizar(-60)
    expect(escolhido()).toBe('2026-03/2026-06')
    fireEvent.click(screen.getByRole('button', { name: 'Mês anterior' }))
    expect(escolhido()).toBe('2025-12/2026-06')
    expect(screen.getByRole<HTMLButtonElement>('button', { name: 'Mês anterior' }).disabled).toBe(true)
    expect(screen.getByRole<HTMLButtonElement>('button', { name: 'Próximo mês' }).disabled).toBe(true)
  })

  it('sem a lista de meses mostra o período sem grade, e as setas andam pelo calendário', () => {
    const escolhas: Periodo[] = []
    render(<SeletorDeMes periodo={umMes('2026-01')} meses={null} varios aoEscolher={p => escolhas.push(p)} />)
    expect(screen.getByText('janeiro de 2026').tagName).toBe('SPAN')
    fireEvent.click(screen.getByRole('button', { name: 'Mês anterior' }))
    expect(escolhas).toEqual([umMes('2025-12')])
  })
})
