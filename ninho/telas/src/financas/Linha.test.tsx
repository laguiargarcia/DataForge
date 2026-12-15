// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import type { Categoria, Correcao, Transacao } from './api'
import { falta, Linha } from './Linha'

const t = (subcategoria: string, corrigida: boolean): Transacao => ({
  id: 'a', date: '2026-06-30', anomes_key: 202606, description_normalized: 'Mercado Central',
  amount_signed: -10, account_type: 'Conta', categoria: 'Essencial', subcategoria, corrigida, banco: null, revisado: true,
})

describe('falta', () => {
  it('uma correção ainda não publicada mostra a categoria nova', () => {
    expect(falta(t('Mercado', false), { transacao_id: 'a', subcategoria: 'Saúde' })).toBe('Saúde')
    // A mesma categoria que as regras já dão ainda tem de ser aplicada para virar corrigida.
    expect(falta(t('Mercado', false), { transacao_id: 'a', subcategoria: 'Mercado' })).toBe('Mercado')
  })

  it('uma correção publicada não falta', () => {
    expect(falta(t('Saúde', true), { transacao_id: 'a', subcategoria: 'Saúde' })).toBeNull()
    expect(falta(t('Mercado', false), undefined)).toBeNull()
  })

  it('uma correção desfeita falta até o aplicar', () => {
    expect(falta(t('Saúde', true), undefined)).toBe('volta à categoria das regras')
  })
})

const categorias: Categoria[] = [
  { subcategoria: 'Mercado', categoria: 'Essencial', tipo: 'saida' },
  { subcategoria: 'Saúde', categoria: 'Essencial', tipo: 'saida' },
]

function servidor(resposta: Response) {
  const f = vi.fn(async (_url: string, _opcoes?: RequestInit) => resposta)
  vi.stubGlobal('fetch', f)
  return f
}

function abrir(correcao?: Correcao) {
  const gravado = vi.fn()
  render(<Linha transacao={t('Mercado', false)} correcao={correcao} categorias={categorias} soLeitura={false}
    aberta alternar={() => {}} gravado={gravado} revisar={() => Promise.resolve()} comMarca />)
  return gravado
}

afterEach(() => { cleanup(); vi.unstubAllGlobals() })

describe('Linha', () => {
  it('salvar grava a categoria escolhida e avisa quem mostra a lista', async () => {
    const f = servidor(Response.json({ transacao_id: 'a', subcategoria: 'Saúde' }))
    const gravado = abrir()
    const salvar = screen.getByRole('button', { name: 'Salvar' })
    expect(salvar).toHaveProperty('disabled', true)   // a categoria de agora não é mudança
    fireEvent.change(screen.getByRole('combobox', { name: 'Categoria' }), { target: { value: 'Saúde' } })
    fireEvent.click(salvar)
    await vi.waitFor(() => expect(gravado).toHaveBeenCalledOnce())
    expect(f).toHaveBeenCalledWith('api/financas/correcoes',
      expect.objectContaining({ method: 'PUT', body: JSON.stringify({ transacao_id: 'a', subcategoria: 'Saúde' }) }))
  })

  it('a gravação recusada mostra o motivo e não avisa a lista', async () => {
    servidor(Response.json({ detail: 'Categoria desconhecida' }, { status: 422 }))
    const gravado = abrir()
    fireEvent.change(screen.getByRole('combobox', { name: 'Categoria' }), { target: { value: 'Saúde' } })
    fireEvent.click(screen.getByRole('button', { name: 'Salvar' }))
    expect((await screen.findByRole('alert')).textContent).toBe('Categoria desconhecida')
    expect(gravado).not.toHaveBeenCalled()
    expect(screen.getByRole('button', { name: 'Salvar' })).toHaveProperty('disabled', false)
  })

  it('desfazer apaga a correção da transação', async () => {
    const f = servidor(new Response(null, { status: 204 }))
    const gravado = abrir({ transacao_id: 'a', subcategoria: 'Saúde' })
    expect(screen.getByText('→ Saúde (falta aplicar)')).toBeTruthy()
    fireEvent.click(screen.getByRole('button', { name: 'Desfazer correção' }))
    await vi.waitFor(() => expect(gravado).toHaveBeenCalledOnce())
    expect(f).toHaveBeenCalledWith('api/financas/correcoes',
      expect.objectContaining({ method: 'DELETE', body: JSON.stringify({ transacao_id: 'a' }) }))
  })

  it('sem correção, não oferece desfazer', () => {
    abrir()
    expect(screen.queryByRole('button', { name: 'Desfazer correção' })).toBeNull()
  })

  it('só leitura, a linha não abre', () => {
    render(<Linha transacao={t('Mercado', false)} correcao={undefined} categorias={categorias} soLeitura
      aberta alternar={() => {}} gravado={() => {}} revisar={() => Promise.resolve()} comMarca />)
    expect(screen.queryByRole('button')).toBeNull()
    expect(screen.queryByRole('combobox')).toBeNull()
  })
})
