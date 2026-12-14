import { describe, expect, it } from 'vitest'
import { DIAS_SEM_BACKUP, linhaBackup, linhaDeploy, type Deploy } from './saudeLogica'

const AGORA = new Date('2026-12-13T15:00:00Z')
const antes = (horas: number) => new Date(AGORA.getTime() - horas * 3600_000).toISOString()
// O dia e a hora no fuso de quem roda o teste, como a frase mostra.
const diaHora = (iso: string) => {
  const d = new Date(iso)
  const dois = (n: number) => String(n).padStart(2, '0')
  return `${dois(d.getDate())}/${dois(d.getMonth() + 1)} às ${dois(d.getHours())}:${dois(d.getMinutes())}`
}
const SHA = 'abcdef1234567890abcdef1234567890abcdef12'
const OUTRO = '1234567abcdef1234567abcdef1234567abcdef1'

describe('linhaBackup', () => {
  it('um sucesso da semana diz quando e o tamanho, sem pendência', () => {
    const quando = antes(3 * 24)
    expect(linhaBackup({ ultimo_sucesso: { em: quando, bytes: 12_345_678 }, falha: null }, AGORA))
      .toEqual({ texto: `Último backup em ${diaHora(quando)}, 12,3 MB.`, pendencia: false })
    expect(linhaBackup({ ultimo_sucesso: { em: antes(1), bytes: null }, falha: null }, AGORA).texto)
      .toBe(`Último backup em ${diaHora(antes(1))}.`)
  })
  it('a falha fica como pendência e diz o último sucesso', () => {
    const falhou = antes(2)
    const sucesso = antes(7 * 24 + 2)
    expect(linhaBackup({ ultimo_sucesso: { em: sucesso, bytes: 1 }, falha: { em: falhou } }, AGORA))
      .toEqual({ texto: `O backup falhou em ${diaHora(falhou)}; o último com sucesso foi em ${diaHora(sucesso)}.`, pendencia: true })
    expect(linhaBackup({ ultimo_sucesso: null, falha: { em: antes(30) } }, AGORA).texto)
      .toBe(`O backup falhou em ${diaHora(antes(30))}; nenhum backup com sucesso registrado.`)
  })
  it('um sucesso de mais de uma semana e um dia é pendência; até lá, não', () => {
    const limite = DIAS_SEM_BACKUP * 24
    expect(linhaBackup({ ultimo_sucesso: { em: antes(limite), bytes: 1 }, falha: null }, AGORA).pendencia).toBe(false)
    const velho = linhaBackup({ ultimo_sucesso: { em: antes(limite + 1), bytes: 1 }, falha: null }, AGORA)
    expect(velho).toEqual({ texto: `O último backup com sucesso foi em ${diaHora(antes(limite + 1))}: o semanal não rodou.`, pendencia: true })
  })
  it('nenhum sucesso registrado é pendência, e um instante que não é data vale o mesmo', () => {
    expect(linhaBackup({ ultimo_sucesso: null, falha: null }, AGORA)).toEqual({ texto: 'Nenhum backup com sucesso registrado.', pendencia: true })
    expect(linhaBackup({ ultimo_sucesso: { em: 'ontem', bytes: 1 }, falha: { em: 'ontem' } }, AGORA).texto)
      .toBe('Nenhum backup com sucesso registrado.')
  })
})

const DEPLOY: Deploy = { sucesso: { sha: SHA, em: antes(50) }, tentativa: { sha: SHA, codigo: 0, em: antes(50) }, falha: null, pendente_desde: null }

describe('linhaDeploy', () => {
  it('sem o arquivo nada se cobra', () => {
    expect(linhaDeploy(null, AGORA)).toEqual({ texto: 'Sem registro de deploy.', pendencia: false })
  })
  it('o último que passou diz quando e o commit', () => {
    expect(linhaDeploy(DEPLOY, AGORA)).toEqual({ texto: `Último deploy em ${diaHora(antes(50))}, abcdef1.`, pendencia: false })
  })
  it('um deploy que falhou é pendência até outro passar', () => {
    const tentativa = { sha: OUTRO, codigo: 6, em: antes(1) }
    const falho = { ...DEPLOY, tentativa, falha: tentativa, pendente_desde: antes(1) }
    expect(linhaDeploy(falho, AGORA)).toEqual({
      texto: `O deploy de 1234567 falhou (código 6) e não é tentado de novo; o último que passou foi em ${diaHora(antes(50))}, abcdef1.`,
      pendencia: true,
    })
  })
  it('a prod parada atrás da main por mais de 2 h é pendência; uma recusa recente, não', () => {
    const recusado = { ...DEPLOY, tentativa: { sha: OUTRO, codigo: 3, em: antes(1) } }
    expect(linhaDeploy({ ...recusado, pendente_desde: antes(2) }, AGORA).pendencia).toBe(false)
    expect(linhaDeploy({ ...recusado, pendente_desde: antes(5) }, AGORA))
      .toEqual({ texto: `A prod não segue a main desde ${diaHora(antes(5))}; o último que passou foi em ${diaHora(antes(50))}, abcdef1.`, pendencia: true })
  })
  it('um deploy que roda agora não tem código e não é falha', () => {
    const rodando = { sucesso: null, tentativa: { sha: SHA, codigo: null, em: antes(0) }, falha: null, pendente_desde: antes(0) }
    expect(linhaDeploy(rodando, AGORA)).toEqual({ texto: 'Nenhum deploy com sucesso registrado.', pendencia: false })
  })
  it('a falha fica enquanto outra tentativa roda, e diz o commit que falhou, não o da tentativa', () => {
    const falha = { sha: OUTRO, codigo: 1, em: antes(1) }
    const rodando = { sucesso: null, tentativa: { sha: SHA, codigo: null, em: antes(0) }, falha, pendente_desde: antes(1) }
    expect(linhaDeploy(rodando, AGORA)).toEqual({ texto: 'O deploy de 1234567 falhou (código 1) e não é tentado de novo; nenhum deploy com sucesso registrado.', pendencia: true })
  })
})

