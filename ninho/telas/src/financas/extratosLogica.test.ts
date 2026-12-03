import { describe, expect, it, vi } from 'vitest'
import { ErroPedido } from '../pedido'
import { type Aceite, type Execucao } from './api'
import { enviarExtrato, jobDe, rotuloGuardado, rotuloPeriodo, rotuloTamanho, textoEnvio, textoJob } from './extratosLogica'

const PDF = new Blob(['%PDF-falso'], { type: 'application/pdf' })
const periodo = { de: '2026-05-31', ate: '2026-06-05' }
const exec = (state: string, extra: Partial<Execucao> = {}): Execucao => ({ run_id: 'r1', state, finished_at: null, ...extra })
const aceite = (extra: Partial<Aceite> = {}): Aceite =>
  ({ arquivo: 'extrato-1.pdf', tamanho: 2048, enviado_em: '2026-06-05T13:00:00+00:00', periodo, execucao: exec('pending'), aviso: null, ...extra })

describe('rotuloPeriodo', () => {
  it('mostra os dois dias com o ano', () => {
    expect(rotuloPeriodo(periodo)).toBe('31/05/2026 a 05/06/2026')
  })
})

describe('rotuloTamanho', () => {
  it('KB até o milhar de KB, depois MB com vírgula; nunca zero KB', () => {
    expect(rotuloTamanho(10)).toBe('1 KB')
    expect(rotuloTamanho(2048)).toBe('2 KB')
    expect(rotuloTamanho(1023 * 1024)).toBe('1023 KB')
    expect(rotuloTamanho(1.5 * 2 ** 20)).toBe('1,5 MB')
  })
})

describe('rotuloGuardado', () => {
  it('põe o período em cima e o arquivo, o tamanho e a hora de Brasília embaixo', () => {
    expect(rotuloGuardado(aceite())).toEqual({
      periodo: '31/05/2026 a 05/06/2026',
      detalhe: 'extrato-1.pdf · 2 KB · enviado em 05/06/2026 10:00',
    })
  })
})

describe('enviarExtrato', () => {
  it('aceito: o período em palavras e a execução que o servidor pediu', async () => {
    const enviar = vi.fn(async () => aceite())
    expect(await enviarExtrato(PDF, 'extrato-1.pdf', enviar)).toEqual({
      fase: 'aceito', arquivo: 'extrato-1.pdf', periodo: '31/05/2026 a 05/06/2026', aviso: null, execucao: exec('pending'),
    })
    expect(enviar).toHaveBeenCalledWith(PDF, 'extrato-1.pdf')
  })

  it('aceito sem execução: outro job segura o workspace, e o aviso do servidor vem junto', async () => {
    const r = await enviarExtrato(PDF, 'a.pdf', async () => aceite({ execucao: null, aviso: 'o job x está rodando' }))
    expect(r).toMatchObject({ fase: 'aceito', execucao: null, aviso: 'o job x está rodando' })
  })

  it.each([409, 413, 415, 422])('um %i é recusa, com o texto do servidor', async status => {
    const r = await enviarExtrato(PDF, 'a.pdf', async () => { throw new ErroPedido('o motivo', status) })
    expect(r).toEqual({ fase: 'recusado', motivo: 'o motivo' })
  })

  it('um 502 diz que o PDF foi guardado', async () => {
    const r = await enviarExtrato(PDF, 'a.pdf', async () => { throw new ErroPedido('o PDF foi guardado como a.pdf, mas…', 502) })
    expect(r).toEqual({ fase: 'guardado', motivo: 'o PDF foi guardado como a.pdf, mas…' })
  })

  it.each([[new ErroPedido('quebrou', 500)], [new TypeError('Failed to fetch')]])('outra falha é erro, sem dizer que foi aceito: %s', async e => {
    const r = await enviarExtrato(PDF, 'a.pdf', async () => { throw e })
    expect(r).toEqual({ fase: 'erro', motivo: e.message })
  })
})

describe('textoEnvio', () => {
  it('cada fase tem o seu texto', () => {
    expect(textoEnvio({ fase: 'enviando' })).toBe('Enviando o extrato…')
    expect(textoEnvio({ fase: 'aceito', arquivo: 'a.pdf', periodo: '31/05/2026 a 05/06/2026', aviso: null, execucao: null }))
      .toBe('Extrato aceito: 31/05/2026 a 05/06/2026.')
    expect(textoEnvio({ fase: 'recusado', motivo: 'este arquivo já está guardado' })).toBe('Extrato recusado: este arquivo já está guardado')
    expect(textoEnvio({ fase: 'guardado', motivo: 'o PDF foi guardado' })).toBe('O PDF foi guardado')
    expect(textoEnvio({ fase: 'erro', motivo: 'sem rede' })).toBe('Não foi possível enviar o extrato: sem rede')
  })
})

describe('jobDe e textoJob', () => {
  it('sem hora do fim ainda anda, na fila ou rodando', () => {
    expect(textoJob(jobDe(exec('pending')))).toBe('Na fila: o job extrato vai começar…')
    expect(textoJob(jobDe(exec('running')))).toBe('Refazendo o veredito…')
  })

  it('o fim com sucesso refaz o veredito', () => {
    expect(jobDe(exec('success', { finished_at: '2026-06-05T13:01:00' }))).toEqual({ fase: 'concluido' })
    expect(textoJob({ fase: 'concluido' })).toBe('Veredito refeito: a Conferência já mostra este extrato.')
  })

  it('o fim sem sucesso diz a tarefa e o motivo, e que o PDF continua guardado', () => {
    const falha = jobDe(exec('failed', { finished_at: 'x', failed_task: 'extrato', reason: 'PDF ruim' }))
    expect(textoJob(falha)).toBe('O job extrato falhou na tarefa extrato: PDF ruim. O PDF continua guardado.')
    expect(textoJob(jobDe(exec('failed', { finished_at: 'x' })))).toBe('O job extrato falhou. O PDF continua guardado.')
  })
})
