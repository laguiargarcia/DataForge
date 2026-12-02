import { ErroPedido } from '../pedido'
import { type Aceite, type Execucao, type ExtratoGuardado } from './api'
import { rotuloDia, rotuloInstante } from './conferencia'

// Os textos e as regras da parte Extratos (df-8x0m.23.19.9), do app do PC (extratos.ts): o envio do PDF e
// o que dizer de cada resposta, a linha de um extrato guardado e o andamento do job `extrato`. A tela
// do ninho não repete a contagem de lançamentos que o PC mostra: a lista do servidor não a traz.

/** O que a pessoa vê do envio de um PDF. */
export type Envio =
  | { fase: 'enviando' }
  /** `execucao` é null quando outro job segura o workspace: o PDF está guardado e o `aviso` diz por quê. */
  | { fase: 'aceito'; arquivo: string; periodo: string; aviso: string | null; execucao: Execucao | null }
  | { fase: 'recusado'; motivo: string }   // 409, 413, 415, 422: nada foi guardado
  | { fase: 'guardado'; motivo: string }   // 502: o PDF foi guardado, mas o job não foi pedido
  | { fase: 'erro'; motivo: string }       // outra falha (rede, 500): não se sabe se o envio foi aceito

/** O job extrato pedido pelo envio, da fila até o fim. */
export type Job =
  | { fase: 'rodando'; estado: string }
  | { fase: 'concluido' }
  | { fase: 'falhou'; motivo: string }

const RECUSAS = new Set([409, 413, 415, 422])

export const rotuloPeriodo = (p: { de: string; ate: string }) => `${rotuloDia(p.de)} a ${rotuloDia(p.ate)}`

/** O tamanho em KB ou MB, com vírgula decimal; o servidor limita o PDF a 20 MB. */
export function rotuloTamanho(bytes: number): string {
  const kb = Math.max(1, Math.round(bytes / 1024))
  if (kb < 1024) return `${kb} KB`
  return `${(bytes / 2 ** 20).toFixed(1).replace('.', ',')} MB`
}

/** A linha de um extrato guardado: o período do PDF e, embaixo, o arquivo, o tamanho e quando subiu. */
export const rotuloGuardado = (g: ExtratoGuardado) => ({
  periodo: rotuloPeriodo(g.periodo),
  detalhe: `${g.arquivo} · ${rotuloTamanho(g.tamanho)} · enviado em ${rotuloInstante(g.enviado_em)}`,
})

/** O que o servidor respondeu ao envio: aceito (201) ou um erro, em palavras da tela. */
export async function enviarExtrato(pdf: Blob, nome: string, enviar: (p: Blob, n: string) => Promise<Aceite>): Promise<Envio> {
  try {
    const r = await enviar(pdf, nome)
    return { fase: 'aceito', arquivo: r.arquivo, periodo: rotuloPeriodo(r.periodo), aviso: r.aviso, execucao: r.execucao }
  } catch (e) {
    const motivo = e instanceof Error ? e.message : String(e)
    if (e instanceof ErroPedido && RECUSAS.has(e.status)) return { fase: 'recusado', motivo }
    if (e instanceof ErroPedido && e.status === 502) return { fase: 'guardado', motivo }
    return { fase: 'erro', motivo }
  }
}

export function textoEnvio(envio: Envio): string {
  switch (envio.fase) {
    case 'enviando': return 'Enviando o extrato…'
    case 'aceito': return `Extrato aceito: ${envio.periodo}.`
    case 'recusado': return `Extrato recusado: ${envio.motivo}`
    case 'guardado': return envio.motivo.charAt(0).toUpperCase() + envio.motivo.slice(1)
    case 'erro': return `Não foi possível enviar o extrato: ${envio.motivo}`
  }
}

/** O estado do job a partir da execução que o motor responde (a hora do fim marca o fim). */
export function jobDe(e: Execucao): Job {
  if (e.finished_at == null) return { fase: 'rodando', estado: e.state }
  if (e.state === 'success') return { fase: 'concluido' }
  const onde = e.failed_task ? ` na tarefa ${e.failed_task}` : ''
  const porque = e.reason ? `: ${e.reason}` : ''
  return { fase: 'falhou', motivo: `falhou${onde}${porque}` }
}

export function textoJob(job: Job): string {
  switch (job.fase) {
    case 'rodando': return job.estado === 'running' ? 'Refazendo o veredito…' : 'Na fila: o job extrato vai começar…'
    case 'concluido': return 'Veredito refeito: a Conferência já mostra este extrato.'
    case 'falhou': return `O job extrato ${job.motivo}. O PDF continua guardado.`
  }
}
